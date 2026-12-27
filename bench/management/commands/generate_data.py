import random
from datetime import datetime, timedelta, timezone

from django.core.management.base import BaseCommand
from django.core.management.color import no_style
from django.db import connection

from bench.models import Event

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
KINDS = ["login", "purchase", "refund", "signup"]
BATCH = 5_000


class Command(BaseCommand):
    help = "Replace all events with a deterministic data set."

    def add_arguments(self, parser):
        parser.add_argument("--rows", type=int, default=200_000)
        parser.add_argument("--seed", type=int, default=1)
        parser.add_argument(
            "--distinct",
            type=int,
            default=200,
            help="Number of distinct created values; fewer means more ties.",
        )

    def handle(self, *, rows, seed, distinct, **options):
        # Resetting the sequence too makes the ids reproducible.
        connection.ops.execute_sql_flush(
            connection.ops.sql_flush(
                no_style(), [Event._meta.db_table], reset_sequences=True
            )
        )
        rng = random.Random(seed)
        for start in range(0, rows, BATCH):
            Event.objects.bulk_create(
                Event(
                    created=START + timedelta(hours=rng.randrange(distinct)),
                    kind=rng.choice(KINDS),
                    payload=rng.randbytes(50).hex(),
                )
                for _ in range(min(BATCH, rows - start))
            )
        self.refresh_statistics()
        self.stdout.write(f"Created {rows} events on {connection.vendor}.")

    def refresh_statistics(self):
        # VACUUM lets PostgreSQL count from the index alone, as it would on a
        # table that autovacuum has visited, but can't run in a transaction.
        vacuum = connection.vendor == "postgresql" and not connection.in_atomic_block
        with connection.cursor() as cursor:
            cursor.execute("VACUUM ANALYZE" if vacuum else "ANALYZE")
