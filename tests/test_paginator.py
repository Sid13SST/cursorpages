from datetime import datetime, timedelta, timezone

from django.core import signing
from django.core.paginator import InvalidPage
from django.db import NotSupportedError
from django.test import TestCase, override_settings

from bench.models import Event
from cursorpages import (
    CursorPaginator,
    InvalidCursor,
    UnsupportedOrdering,
    UnsupportedQuerySet,
)

START = datetime(2026, 1, 1, 12, 30, 15, 123456, tzinfo=timezone.utc)


def create_events(count, distinct=1, kinds=("a",)):
    return Event.objects.bulk_create(
        Event(
            created=START + timedelta(microseconds=i % distinct),
            kind=kinds[i % len(kinds)],
            payload=str(i),
        )
        for i in range(count)
    )


def walk_forward(paginator):
    pages = [paginator.page()]
    while page := pages[-1].next_page():
        pages.append(page)
    return pages


def walk_backward(page):
    pages = [page]
    while page := pages[-1].previous_page():
        pages.append(page)
    return pages


def ids(pages):
    return [event.pk for page in pages for event in page]


class WalkTests(TestCase):
    def assertWalks(self, paginator, *order_by):
        """Both directions return every row once, in the expected order."""
        expected = list(
            paginator.queryset.order_by(*order_by).values_list("pk", flat=True)
        )
        forward = walk_forward(paginator)
        self.assertEqual(ids(forward), expected)
        backward = walk_backward(forward[-1])
        self.assertEqual(ids(reversed(backward)), expected)
        self.assertEqual(ids(backward[-1:]), ids(forward[:1]))
        self.assertFalse(backward[-1].has_previous)
        self.assertIsNone(backward[-1].previous_cursor)

    def test_ties(self):
        create_events(100, distinct=3)
        for style in ("auto", "row", "or"):
            for ordering, order_by in [
                ("created", ("created", "id")),
                ("-created", ("-created", "-id")),
            ]:
                with self.subTest(style=style, ordering=ordering):
                    paginator = CursorPaginator(
                        Event.objects.all(), 7, ordering=ordering, filter_style=style
                    )
                    self.assertWalks(paginator, *order_by)

    def test_all_rows_tied(self):
        create_events(50)
        self.assertWalks(
            CursorPaginator(Event.objects.all(), 7, ordering="-created"), "-id"
        )

    def test_mixed_directions(self):
        create_events(100, distinct=4, kinds="abc")
        for ordering, order_by in [
            (("kind", "-created"), ("kind", "-created", "-id")),
            (("-kind", "created"), ("-kind", "created", "id")),
            (("-created", "id"), ("-created", "id")),
        ]:
            with self.subTest(ordering=ordering):
                paginator = CursorPaginator(Event.objects.all(), 7, ordering=ordering)
                self.assertEqual(paginator.filter_style, "or")
                self.assertWalks(paginator, *order_by)

    def test_primary_key_only(self):
        create_events(20)
        for style in ("row", "or"):
            with self.subTest(style=style):
                self.assertWalks(
                    CursorPaginator(Event.objects.all(), 6, filter_style=style), "id"
                )

    def test_reversed_queryset(self):
        create_events(20, distinct=3)
        queryset = Event.objects.order_by("created").reverse()
        paginator = CursorPaginator(queryset, 6)
        self.assertEqual(paginator.ordering, ("-created", "-id"))
        # order_by() on a reversed queryset is itself reversed.
        expected = Event.objects.order_by("-created", "-id")
        self.assertEqual(ids(walk_forward(paginator)), [e.pk for e in expected])

    def test_filtered_queryset(self):
        create_events(60, distinct=3, kinds="ab")
        self.assertWalks(
            CursorPaginator(Event.objects.filter(kind="a"), 7, ordering="created"),
            "created",
            "id",
        )

    def test_exact_multiple_of_per_page(self):
        create_events(20, distinct=3)
        pages = walk_forward(CursorPaginator(Event.objects.all(), 10))
        self.assertEqual([len(page) for page in pages], [10, 10])
        self.assertTrue(pages[0].has_next)
        self.assertFalse(pages[1].has_next)
        self.assertIsNone(pages[1].next_cursor)
        self.assertIsNone(pages[1].next_page())

    def test_empty_queryset(self):
        page = CursorPaginator(Event.objects.all(), 10).page()
        self.assertEqual(list(page), [])
        self.assertFalse(page.has_next)
        self.assertFalse(page.has_previous)
        self.assertIsNone(page.next_cursor)
        self.assertIsNone(page.previous_cursor)


class ChangingDataTests(TestCase):
    def setUp(self):
        self.events = create_events(40, distinct=4)
        self.paginator = CursorPaginator(Event.objects.all(), 7, ordering="-created")

    def test_inserts_between_pages(self):
        existing = {event.pk for event in self.events}
        page = self.paginator.page()
        seen = ids([page])
        while page.has_next:
            # Lands before, among and after the rows already seen.
            create_events(4, distinct=4)
            page = page.next_page()
            seen += ids([page])
        self.assertEqual(len(seen), len(set(seen)))
        self.assertLessEqual(existing, set(seen))

    def test_deletes_between_pages(self):
        first = self.paginator.page()
        expected = ids(walk_forward(self.paginator))[7:]
        # Includes the row the cursor points at, and the one after it.
        gone = {first[-1].pk, first[0].pk, expected[0]}
        Event.objects.filter(pk__in=gone).delete()
        rest = [first.next_page()]
        while page := rest[-1].next_page():
            rest.append(page)
        self.assertEqual(ids(rest), expected[1:])

    def test_everything_after_the_cursor_deleted(self):
        first = self.paginator.page()
        Event.objects.exclude(pk__in=ids([first])).delete()
        empty = first.next_page()
        self.assertEqual(len(empty), 0)
        self.assertFalse(empty.has_next)
        # Going back must not lose the row the cursor points at.
        self.assertEqual(ids([empty.previous_page()]), ids([first]))

    def test_everything_before_the_cursor_deleted(self):
        second = self.paginator.page().next_page()
        Event.objects.exclude(pk__in=ids([second])).delete()
        empty = second.previous_page()
        self.assertEqual(len(empty), 0)
        self.assertFalse(empty.has_previous)
        self.assertEqual(ids([empty.next_page()]), ids([second]))


class PageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        create_events(25, distinct=3)

    def test_sequence_behaviour(self):
        page = CursorPaginator(Event.objects.all(), 10).page()
        self.assertEqual(len(page), 10)
        self.assertEqual(list(page), page.object_list)
        self.assertEqual(page[0], page.object_list[0])
        self.assertEqual(page[2:4], page.object_list[2:4])

    def test_one_query_per_page_and_no_count(self):
        paginator = CursorPaginator(Event.objects.all(), 10, ordering="created")
        with self.assertNumQueries(2) as context:
            paginator.page().next_page()
        for query in context.captured_queries:
            self.assertNotIn("COUNT", query["sql"])
            self.assertNotIn("OFFSET", query["sql"])
            self.assertIn("LIMIT 11", query["sql"])

    def test_no_random_access(self):
        paginator = CursorPaginator(Event.objects.all(), 10)
        for argument in (2, "2"):
            with self.subTest(argument=argument), self.assertRaises(InvalidCursor):
                paginator.page(argument)
        for name in ("num_pages", "page_range", "get_page"):
            self.assertFalse(hasattr(paginator, name))

    def test_after_and_before(self):
        paginator = CursorPaginator(Event.objects.all(), 10)
        cursor = paginator.page().next_cursor
        with self.assertRaises(ValueError):
            paginator.page(after=cursor, before=cursor)

    def test_count(self):
        with self.assertRaisesMessage(NotSupportedError, "count=True"):
            CursorPaginator(Event.objects.all(), 10).count()
        paginator = CursorPaginator(Event.objects.all(), 10, count=True)
        with self.assertNumQueries(1):
            self.assertEqual(paginator.count(), 25)

    def test_invalid_arguments(self):
        with self.assertRaises(ValueError):
            CursorPaginator(Event.objects.all(), 0)
        with self.assertRaises(ValueError):
            CursorPaginator(Event.objects.all(), 10, filter_style="other")
        with self.assertRaises(UnsupportedOrdering):
            CursorPaginator(
                Event.objects.all(),
                10,
                ordering=("kind", "-created"),
                filter_style="row",
            )

    def test_unsupported_querysets(self):
        events = Event.objects.all()
        for name, queryset in {
            "sliced": events[:5],
            "values": events.values("id"),
            "values_list": events.values_list("id"),
            "distinct": events.distinct(),
            "union": events.union(events),
            "list": list(events),
        }.items():
            with self.subTest(name), self.assertRaises(UnsupportedQuerySet):
                CursorPaginator(queryset, 10)


class CursorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        create_events(6, distinct=6, kinds=("a|b", "a", "a|c", "é\"'%,", "|", ""))

    def test_datetime_keeps_microseconds(self):
        paginator = CursorPaginator(Event.objects.all(), 2, ordering="created")
        self.assertEqual([len(page) for page in walk_forward(paginator)], [2, 2, 2])

    def test_string_values(self):
        paginator = CursorPaginator(Event.objects.all(), 1, ordering="kind")
        expected = Event.objects.order_by("kind", "id").values_list("pk", flat=True)
        pages = walk_forward(paginator)
        self.assertEqual(ids(pages), list(expected))
        self.assertEqual(ids(reversed(walk_backward(pages[-1]))), list(expected))

    def test_url_safe(self):
        paginator = CursorPaginator(Event.objects.all(), 1, ordering="kind")
        for page in walk_forward(paginator)[:-1]:
            self.assertRegex(page.next_cursor, r"\A[A-Za-z0-9_.-]+\Z")

    def test_tampered(self):
        paginator = CursorPaginator(Event.objects.all(), 2)
        cursor = paginator.page().next_cursor
        payload, signature = cursor.split(".")
        forged = signing.b64_encode(
            signing.b64_decode(payload.encode()).replace(b'"v":["', b'"v":["9')
        ).decode()
        self.assertNotEqual(forged, payload)
        for bad in (
            f"{forged}.{signature}",
            f"{payload}.{signature[:-1]}",
            payload,
            "",
            "é",
            "not a cursor",
        ):
            with self.subTest(bad), self.assertRaises(InvalidCursor):
                paginator.page(after=bad)

    def test_secret_key_rotation(self):
        paginator = CursorPaginator(Event.objects.all(), 2)
        with override_settings(SECRET_KEY="old"):
            cursor = paginator.page().next_cursor
        with override_settings(SECRET_KEY="new"), self.assertRaises(InvalidCursor):
            paginator.page(after=cursor)
        with override_settings(SECRET_KEY="new", SECRET_KEY_FALLBACKS=["old"]):
            self.assertEqual(len(paginator.page(after=cursor)), 2)

    def test_other_ordering(self):
        cursor = CursorPaginator(Event.objects.all(), 2).page().next_cursor
        for ordering in ("-id", "created", ("kind", "id")):
            paginator = CursorPaginator(Event.objects.all(), 2, ordering=ordering)
            with self.subTest(ordering), self.assertRaises(InvalidCursor):
                paginator.page(after=cursor)

    def test_invalid_cursor_is_an_invalid_page(self):
        self.assertTrue(issubclass(InvalidCursor, InvalidPage))
