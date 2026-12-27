import json
import platform
from pathlib import Path
from statistics import median
from time import perf_counter

import django
from django.core.management.base import BaseCommand, CommandError
from django.core.paginator import Paginator
from django.db import connection

from bench.models import Event
from cursorpages import CursorPaginator
from cursorpages.cursors import decode

RESULTS = Path(__file__).resolve().parents[2] / "results"


class Command(BaseCommand):
    help = "Compare Paginator, CursorPaginator and COUNT(*) at three depths."

    def add_arguments(self, parser):
        parser.add_argument("--per-page", type=int, default=50)
        parser.add_argument("--repeats", type=int, default=5)
        parser.add_argument("--output", type=Path, default=RESULTS)

    def handle(self, *, per_page, repeats, output, **options):
        rows = Event.objects.count()
        if not rows:
            raise CommandError("No events. Run generate_data first.")
        # The same total ordering for both paginators, so the pages are equal.
        self.events = Event.objects.order_by("-created", "-id")
        self.per_page = per_page
        self.repeats = repeats
        last = (rows + per_page - 1) // per_page

        measurements = []
        for position, number in [
            ("first", 1),
            ("middle", (last + 1) // 2),
            ("last", last),
        ]:
            measurements += self.measure(position, number)

        report = {
            "database": connection.vendor,
            "database_version": ".".join(map(str, connection.get_database_version())),
            "django": django.get_version(),
            "python": platform.python_version(),
            "rows": rows,
            "distinct_created": Event.objects.values("created").distinct().count(),
            "per_page": per_page,
            "repeats": repeats,
            "ordering": ["-created", "-id"],
            "measurements": measurements,
        }
        output.mkdir(parents=True, exist_ok=True)
        path = output / f"{connection.vendor}-{rows}"
        path.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")
        markdown = render_markdown(report)
        path.with_suffix(".md").write_text(markdown)
        self.stdout.write(markdown)

    def measure(self, position, number):
        offset = (number - 1) * self.per_page
        expected = list(self.events[offset : offset + self.per_page])
        page_of_events = self.events[offset : offset + self.per_page]
        count_plan = explain_count(self.events)

        def offset_page():
            return list(Paginator(self.events, self.per_page).page(number))

        yield {
            "position": position,
            "page": number,
            "method": "Paginator",
            "median_ms": self.time(offset_page, expected),
            "plans": [count_plan, explain(page_of_events)],
        }
        for style in ("row", "or"):
            paginator = CursorPaginator(self.events, self.per_page, filter_style=style)
            cursor = None
            if offset:
                cursor = paginator.cursor_for(self.events[offset - 1])
            decoded = decode(paginator.terms, cursor) if cursor else None
            yield {
                "position": position,
                "page": number,
                "method": f"CursorPaginator ({style})",
                "median_ms": self.time(
                    lambda: list(paginator.page(after=cursor)), expected
                ),
                "plans": [explain(paginator.page_queryset(decoded))],
            }
        yield {
            "position": position,
            "page": number,
            "method": "count() alone",
            "median_ms": self.time(self.events.count, None),
            "plans": [count_plan],
        }

    def time(self, function, expected):
        """Median in milliseconds, after one unmeasured call to warm the cache."""
        result = function()
        if expected is not None and result != expected:
            raise CommandError("The paginators returned different rows.")
        timings = []
        for _ in range(self.repeats):
            start = perf_counter()
            function()
            timings.append((perf_counter() - start) * 1000)
        return round(median(timings), 3)


def explain_options():
    if connection.vendor == "postgresql":
        return {"analyze": True, "buffers": True}
    return {}


def explain(queryset):
    return queryset.explain(**explain_options())


def explain_count(queryset):
    """count() returns a number, not a queryset, so explain the SQL it runs."""
    queries = []

    def record(execute, sql, params, many, context):
        queries.append((sql, params))
        return execute(sql, params, many, context)

    with connection.execute_wrapper(record):
        queryset.count()
    [(sql, params)] = queries
    prefix = connection.ops.explain_query_prefix(**explain_options())
    with connection.cursor() as cursor:
        cursor.execute(f"{prefix} {sql}", params)
        return "\n".join(" ".join(map(str, row)) for row in cursor.fetchall())


def render_markdown(report):
    measurements = report["measurements"]
    positions = list(dict.fromkeys(m["position"] for m in measurements))
    methods = list(dict.fromkeys(m["method"] for m in measurements))
    cells = {(m["method"], m["position"]): m for m in measurements}
    pages = {m["position"]: m["page"] for m in measurements}
    lines = [
        f"# {report['database']} {report['database_version']}, {report['rows']:,} rows",
        "",
        f"{report['distinct_created']} distinct `created` values, "
        f"{report['per_page']} rows per page, "
        f"ordering `{', '.join(report['ordering'])}`. "
        f"Median of {report['repeats']} runs in milliseconds. "
        f"Django {report['django']}, Python {report['python']}.",
        "",
        "| Method | "
        + " | ".join(f"{p.title()} (page {pages[p]:,})" for p in positions)
        + " |",
        "| --- |" + " ---: |" * len(positions),
    ]
    for method in methods:
        times = [f"{cells[method, p]['median_ms']:.2f}" for p in positions]
        lines.append(f"| {method} | {' | '.join(times)} |")
    lines += ["", "## Query plans"]
    for method in methods:
        for position in positions:
            plans = "\n\n".join(cells[method, position]["plans"])
            lines += ["", f"### {method}, {position} page", "", "```", plans, "```"]
    return "\n".join(lines) + "\n"
