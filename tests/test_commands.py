import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase

from bench.models import Event
from lab.databases import database_from_env


class CommandTests(TestCase):
    def generate(self, **options):
        call_command("generate_data", stdout=StringIO(), **options)
        return list(Event.objects.order_by("id").values_list())

    def test_generate_data_is_deterministic(self):
        first = self.generate(rows=300, seed=7, distinct=5)
        self.assertEqual(len(first), 300)
        self.assertEqual(len({created for _, created, _, _ in first}), 5)
        self.assertEqual(self.generate(rows=300, seed=7, distinct=5), first)
        self.assertNotEqual(self.generate(rows=300, seed=8, distinct=5), first)

    def test_run_benchmark(self):
        self.generate(rows=300, seed=1, distinct=5)
        with TemporaryDirectory() as directory:
            call_command(
                "run_benchmark",
                per_page=10,
                repeats=1,
                output=Path(directory),
                stdout=StringIO(),
            )
            name = f"{connection.vendor}-300"
            report = json.loads((Path(directory) / f"{name}.json").read_text())
            markdown = (Path(directory) / f"{name}.md").read_text()
        self.assertEqual(len(report["measurements"]), 3 * 4)
        for measurement in report["measurements"]:
            self.assertGreater(measurement["median_ms"], 0)
            self.assertTrue(all(measurement["plans"]))
        self.assertIn("| Paginator |", markdown)


class DatabaseFromEnvTests(SimpleTestCase):
    def test_switch(self):
        self.assertIn("sqlite3", database_from_env({})["ENGINE"])
        self.assertIn(
            "postgresql", database_from_env({"DJANGO_DB": "postgres"})["ENGINE"]
        )
        with self.assertRaises(ValueError):
            database_from_env({"DJANGO_DB": "oracle"})

    def test_url(self):
        config = database_from_env(
            {"DATABASE_URL": "postgres://me:p%40ss@db:5433/lab?sslmode=require"}
        )
        self.assertEqual(
            (config["USER"], config["PASSWORD"], config["HOST"], config["PORT"]),
            ("me", "p@ss", "db", "5433"),
        )
        self.assertEqual(config["NAME"], "lab")
        self.assertEqual(config["OPTIONS"], {"sslmode": "require"})
        sqlite = database_from_env({"DATABASE_URL": "sqlite:////tmp/lab.sqlite3"})
        self.assertEqual(sqlite["NAME"], "/tmp/lab.sqlite3")
