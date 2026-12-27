# Design

`Paginator` runs `COUNT(*)` and then `LIMIT n OFFSET m`. Both grow with the table:
the count reads every matching row, and the offset reads and discards every row
before the page. A cursor paginator remembers the last row of the page and asks for
the rows after it, which an index can answer directly.

That changes the interface. `page(n)` can't be answered without counting rows, so
this is a separate class and not an option on `Paginator`.

Background: [#37220](https://code.djangoproject.com/ticket/37220),
[#26451](https://code.djangoproject.com/ticket/26451) and the
[forum thread](https://forum.djangoproject.com/t/gsoc-2027-scalable-pagination-for-large-querysets/46758).

## Supported

- Querysets of model instances, including filters, `select_related()`,
  `prefetch_related()`, `annotate()` and `reverse()`.
- Ordering by one or more non-null columns of the model, in any mix of directions.
- Composite primary keys, both in the ordering and as the tie-breaker.
- SQLite and PostgreSQL. Other databases are untested.

## Not supported

| Rejected | Why |
| --- | --- |
| `page(n)`, page count, jump to last | They need a count or an offset. To start from the end, paginate the opposite ordering. |
| Random ordering (`?`) | A row has no stable position. |
| Expressions, annotations | The cursor stores field values and restores them with the field's `to_python()`. An expression has no such field. |
| Related lookups (`author__name`) | The value belongs to another row, no single index covers the comparison, and multi-valued relations repeat rows. |
| Relations (`author`) | Django orders these by the related model's `Meta.ordering`. `author_id` works. |
| Nullable fields | `NULL < x` is neither true nor false, so those rows would silently vanish. Databases also disagree on where NULLs sort. |
| Sliced querysets | They can't be filtered further. |
| `values()`, `values_list()` | The ordering columns may be missing from the result. |
| `distinct()` | Uniqueness then depends on the selected columns, not the primary key. |
| `union()` and other combinators | They can't be filtered afterwards. |

These raise `UnsupportedOrdering` or `UnsupportedQuerySet` when the paginator is
created, not when a page is fetched.

Two cases can't be detected and are up to the caller:

- A filter across a multi-valued relation can return the same row twice, and then
  the primary key is no longer unique in the result. Use an `Exists()` subquery.
- Window functions are computed after the page filter, so their values depend on
  the page.

## Tie-breaking

Paging by `created` alone skips rows as soon as two of them share a value across a
page boundary. The ordering has to be total, so the primary key is appended unless
it is already there. It takes the direction of the last term, which lets a single
index scan serve the whole ordering and keeps the row-value form available.

`tiebreaker="slug"` uses another field, which must be unique and non-null. If the
ordering already contains a unique field, naming it as the tie-breaker avoids a
redundant primary key term.

## The page filter

For `-created, -id`, the rows after a cursor are, as a row value:

```sql
WHERE (created, id) < (%s, %s)
```

This needs every term to run in the same direction. The general form is a chain:

```sql
WHERE created < %s OR (created = %s AND id < %s)
```

On its own the chain gives the planner no range on the index, so the scan starts at
the first row and filters. Adding a redundant condition on the first column fixes
that:

```sql
WHERE created <= %s AND (created < %s OR (created = %s AND id < %s))
```

`filter_style="auto"` uses the row value when the directions agree and the database
supports it, and the prefixed chain otherwise.

The prefixed chain still starts at the beginning of the group of rows tied on the
first column, and reads through it. The time for a cursor near the end of a tied
group in the middle of the benchmark data:

| Filter | SQLite, 200k rows, 941 tied | PostgreSQL, 1M rows, 4,923 tied |
| --- | ---: | ---: |
| Row value | 0.76 ms | 0.94 ms |
| Prefixed chain | 0.88 ms | 2.79 ms |
| Plain chain | 15.47 ms | 416.00 ms |

When few rows are left, as on the last page, PostgreSQL may run the prefixed chain as
a `BitmapOr` followed by a sort. That is the planner's choice: the prefix is already
a top-level condition, and moving it to a separate `.filter()` gives the same SQL.
Writing the filter as `created <= x AND NOT (created = x AND id >= y)` does force an
index scan, but it reads the whole tied group and was slower there, about 2.5 ms
against 0.9 ms.

### SQLite and integer primary keys

PostgreSQL seeks on both columns: `Index Cond: (ROW(created, id) < ROW(...))`.
SQLite does so only if the tie-breaker is an ordinary column. An `INTEGER PRIMARY
KEY`, Django's default `id`, is an alias for the rowid, and the plan then shows
`created<?` alone, for the row value as well as the chain. With 200,000 rows tied on
one value and the cursor near the end of them, SQLite 3.55.0 took:

| Index | Row value | Prefixed chain | Plan for the row value |
| --- | ---: | ---: | --- |
| `(created, id)`, `id` the primary key | 11.50 ms | 12.25 ms | `SEARCH ... (created<?)` |
| `(created, u)`, `u` a plain integer | 0.03 ms | 12.47 ms | `SEARCH ... ((created,u)<(?,?))` |

So on SQLite with a default primary key, the cost of a page is bounded by the size
of a tied group, not constant.

## Mixed ordering

`("kind", "-created")` can't be a row value, so it uses the prefixed chain. Each term
compares in its own direction. An index has to match the directions, up to reversing
all of them, for the database to avoid a sort:
`Index(F("kind").asc(), F("created").desc(), F("id").desc(), name="...")`.

A first term with few distinct values, such as `kind`, makes large tied groups, and
the range on it narrows little.

## Cursors

A cursor is `base64url(JSON) + "." + HMAC`, made by `django.core.signing`. The JSON
holds a fingerprint of the model and total ordering, and the ordering values of one
row. Values are written with `Field.value_to_string()` and read with `to_python()`,
the pair Django's serializers use, so microseconds, decimals and strings containing
any character survive.

The signature stops a client from seeking to arbitrary values. It is not encryption:
**the ordering values can be read by whoever holds the cursor.** Cursors don't
expire, and survive a change of `SECRET_KEY` while the old key is in
`SECRET_KEY_FALLBACKS`.

The fingerprint doesn't cover the queryset's filters. A cursor used with another
filter is still a valid position in the same ordering, so nothing leaks past the
filter, but the walk is no longer the one it started as.

## Changing direction

`page(before=cursor)` runs the query with every direction reversed and then flips
the rows, so a page always reads in the paginator's ordering. A cursor is only a
position, and works as either `after` or `before`.

The extra row settles whether there is more in the direction of travel. The other
side is assumed: after following a cursor, `has_previous` is true because there was
a row there when the cursor was issued. If all those rows have since been deleted,
going back gives an empty page. Checking would cost a second query on every page.

An empty page has no rows to make a cursor from. It reuses the cursor that led to
it, marked inclusive, so that turning around returns the row at that position too.

## Changing data

Rows inserted or deleted between requests never cause a row that already existed to
be skipped or repeated, because a position is a value and not a count. A new row
appears if it sorts after the cursor. If an ordering value is updated during a walk,
the row moves, and it can then be seen twice or not at all. Order by columns that
don't change.

## `.count()`

It raises `NotSupportedError` unless the paginator was made with `count=True`, and
then runs `queryset.count()` on each call. It is the number of rows in the queryset
at that moment, unrelated to the current page, and `page()` never calls it.

The reason for refusing by default is that the count costs more than the page:
about
30 ms against 1 ms on PostgreSQL with a million rows. It should be a visible
decision. There is no estimate, since each database provides one differently and it
can be far off once the queryset is filtered.

## Comparison

### Django REST framework 3.18.3, `CursorPagination`

- The cursor stores only the first ordering field. Tied rows are handled with an
  offset, capped at `offset_cutoff = 1000`. With 3,000 rows in groups of 2,000 tied
  rows and pages of 50, the walk kept returning the same page and never reached the
  end. Groups of 1,000 or fewer finished.
- It doesn't add a tie-breaker.
- It is coupled to DRF's request and response, so a plain Django view can't use it.
- It can't order on related fields: a string containing `__` is rejected. The check
  misses tuples, so `("author__name",)` fails later with `AttributeError`, though a
  related field after the first one does work.
- Its source notes a "paging artifact" when changing direction inside a tied group.

### django-cursor-pagination 0.3.0

- No automatic tie-breaker. Ordering by `-created` alone, with 100 rows in groups of
  10 and pages of 7, returned 70 rows.
- Cursor values are joined with `|`. Ordering by a string column whose values contain
  `|`, the walk never got past the second page.
- The filter is an OR chain with `IS NULL` checks and no range on the first column.
  SQLite scans the index from the start (`SCAN ... USING INDEX`).
- Values are compared as text. On SQLite with `USE_TZ = True`, ordering by
  `-created, -id` also got stuck, because the stored text has no UTC offset.
- It does support nullable ordering columns and has an async `apage()`. This package
  has neither.
- The cursor isn't signed.
