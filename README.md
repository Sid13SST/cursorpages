# cursorpages

Cursor (keyset) pagination for Django querysets, with a benchmark against
`Paginator`. It adds a separate `CursorPaginator`; `Paginator` is untouched.

- No `COUNT(*)` and no `OFFSET`: one query per page, for `per_page + 1` rows.
- The ordering is always made total with a unique tie-breaker, so rows that share
  a value are neither skipped nor repeated.
- Forward and backward navigation, but no `page(n)`.

[docs/design.md](docs/design.md) explains the decisions and the limits.

## Quickstart

Needs Python 3.10+ and Django 5.2+.

```python
from cursorpages import CursorPaginator, InvalidCursor

paginator = CursorPaginator(Event.objects.all(), per_page=50, ordering="-created")

page = paginator.page()
for event in page:
    ...

if page.has_next:
    page = paginator.page(after=page.next_cursor)  # or page.next_page()

page = paginator.page(before=page.previous_cursor)  # or page.previous_page()
```

`next_page()` and `previous_page()` return `None` when there is no such page. A
cursor that was tampered with or issued for another ordering raises
`InvalidCursor`, a subclass of `django.core.paginator.InvalidPage`.

| Argument | Meaning |
| --- | --- |
| `ordering` | Field name or list of names. Defaults to the queryset's `order_by()`, then `Meta.ordering`, then the primary key. |
| `tiebreaker` | A unique field to use instead of the primary key. |
| `count` | `True` lets `.count()` run a real `COUNT(*)`. Otherwise it raises `NotSupportedError`. |
| `filter_style` | `"auto"`, `"row"` or `"or"`: the SQL form of the page filter. |

For speed, index the ordering columns followed by the tie-breaker, for example
`Index(fields=["created", "id"])`.

## Setup

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
```

SQLite is the default. The database is chosen from the environment:

- `DATABASE_URL`, such as `postgres://user:password@host:5432/name` or
  `sqlite:///db.sqlite3`; or
- `DJANGO_DB=sqlite` or `DJANGO_DB=postgres`. The latter reads `PGHOST`, `PGPORT`,
  `PGUSER`, `PGPASSWORD` and `PGDATABASE`, defaulting to `localhost:5432` and
  `cursorpages` for the other three.

## Tests

```bash
python manage.py test
```

## Demo

```bash
python manage.py generate_data --rows 200000 --seed 1
python manage.py runserver
```

- <http://localhost:8000/events/>: HTML with previous and next links.
- <http://localhost:8000/events.json>: JSON with `next_cursor` and
  `previous_cursor`; pass them back as `?after=` or `?before=`.

## Benchmark

`generate_data` **replaces every row** in the events table. The same rows, seed and
`--distinct` (default 200 `created` values) always give the same data.

On SQLite:

```bash
python manage.py migrate
python manage.py generate_data --rows 200000 --seed 1
python manage.py run_benchmark --per-page 50 --repeats 5
```

On PostgreSQL, create a role and database first:

```bash
sudo -u postgres psql -c "CREATE ROLE cursorpages LOGIN CREATEDB PASSWORD 'cursorpages'" -c "CREATE DATABASE cursorpages OWNER cursorpages"
```

```bash
export DJANGO_DB=postgres
python manage.py migrate
python manage.py generate_data --rows 1000000 --seed 1
python manage.py run_benchmark --per-page 50 --repeats 5
```

Each run writes `bench/results/<database>-<rows>.json` and `.md`, including the
query plans. The timings cover the whole Python call, not just the SQL, with a warm
cache.

### Results

Median milliseconds, 50 rows per page, 200 distinct `created` values, ordering
`-created, -id`.

SQLite 3.55.0, 200,000 rows ([plans](bench/results/sqlite-200000.md)):

| Method | First (page 1) | Middle (page 2,000) | Last (page 4,000) |
| --- | ---: | ---: | ---: |
| Paginator | 1.85 | 3.97 | 6.42 |
| CursorPaginator (row) | 0.45 | 0.71 | 0.87 |
| CursorPaginator (or) | 0.42 | 0.81 | 1.04 |
| count() alone | 1.44 | 1.51 | 1.46 |

PostgreSQL 16.16, 1,000,000 rows ([plans](bench/results/postgresql-1000000.md)):

| Method | First (page 1) | Middle (page 10,000) | Last (page 20,000) |
| --- | ---: | ---: | ---: |
| Paginator | 30.71 | 481.01 | 885.77 |
| CursorPaginator (row) | 0.74 | 1.03 | 1.04 |
| CursorPaginator (or) | 0.70 | 1.32 | 1.32 |
| count() alone | 32.24 | 27.66 | 35.74 |
