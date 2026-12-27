# postgresql 16.16, 1,000,000 rows

200 distinct `created` values, 50 rows per page, ordering `-created, -id`. Median of 5 runs in milliseconds. Django 6.1.4, Python 3.13.18.

| Method | First (page 1) | Middle (page 10,000) | Last (page 20,000) |
| --- | ---: | ---: | ---: |
| Paginator | 30.71 | 481.01 | 885.77 |
| CursorPaginator (row) | 0.74 | 1.03 | 1.04 |
| CursorPaginator (or) | 0.70 | 1.32 | 1.32 |
| count() alone | 32.24 | 27.66 | 35.74 |

## Query plans

### Paginator, first page

```
Finalize Aggregate  (cost=22188.97..22188.98 rows=1 width=8) (actual time=49.351..51.939 rows=1 loops=1)
  Buffers: shared hit=2738
  ->  Gather  (cost=22188.76..22188.97 rows=2 width=8) (actual time=49.226..51.931 rows=3 loops=1)
        Workers Planned: 2
        Workers Launched: 2
        Buffers: shared hit=2738
        ->  Partial Aggregate  (cost=21188.76..21188.77 rows=1 width=8) (actual time=47.078..47.079 rows=1 loops=3)
              Buffers: shared hit=2738
              ->  Parallel Index Only Scan using bench_event_pkey on bench_event  (cost=0.42..20147.09 rows=416667 width=0) (actual time=0.026..29.274 rows=333333 loops=3)
                    Heap Fetches: 0
                    Buffers: shared hit=2738
Planning Time: 0.070 ms
Execution Time: 51.969 ms

Limit  (cost=0.42..5.89 rows=50 width=124) (actual time=0.007..0.026 rows=50 loops=1)
  Buffers: shared hit=48
  ->  Index Scan Backward using event_created_id on bench_event  (cost=0.42..109256.40 rows=1000000 width=124) (actual time=0.007..0.021 rows=50 loops=1)
        Buffers: shared hit=48
Planning Time: 0.028 ms
Execution Time: 0.034 ms
```

### Paginator, middle page

```
Finalize Aggregate  (cost=22188.97..22188.98 rows=1 width=8) (actual time=50.486..53.130 rows=1 loops=1)
  Buffers: shared hit=2738
  ->  Gather  (cost=22188.76..22188.97 rows=2 width=8) (actual time=50.385..53.121 rows=3 loops=1)
        Workers Planned: 2
        Workers Launched: 2
        Buffers: shared hit=2738
        ->  Partial Aggregate  (cost=21188.76..21188.77 rows=1 width=8) (actual time=48.534..48.535 rows=1 loops=3)
              Buffers: shared hit=2738
              ->  Parallel Index Only Scan using bench_event_pkey on bench_event  (cost=0.42..20147.09 rows=416667 width=0) (actual time=0.036..31.059 rows=333333 loops=3)
                    Heap Fetches: 0
                    Buffers: shared hit=2738
Planning Time: 0.067 ms
Execution Time: 53.158 ms

Limit  (cost=54622.95..54628.41 rows=50 width=124) (actual time=475.957..476.005 rows=50 loops=1)
  Buffers: shared hit=362789 read=83258
  ->  Index Scan Backward using event_created_id on bench_event  (cost=0.42..109256.40 rows=1000000 width=124) (actual time=0.025..454.034 rows=500000 loops=1)
        Buffers: shared hit=362789 read=83258
Planning Time: 0.076 ms
Execution Time: 476.025 ms
```

### Paginator, last page

```
Finalize Aggregate  (cost=22188.97..22188.98 rows=1 width=8) (actual time=51.244..54.658 rows=1 loops=1)
  Buffers: shared hit=2738
  ->  Gather  (cost=22188.76..22188.97 rows=2 width=8) (actual time=51.165..54.636 rows=3 loops=1)
        Workers Planned: 2
        Workers Launched: 2
        Buffers: shared hit=2738
        ->  Partial Aggregate  (cost=21188.76..21188.77 rows=1 width=8) (actual time=43.162..43.163 rows=1 loops=3)
              Buffers: shared hit=2738
              ->  Parallel Index Only Scan using bench_event_pkey on bench_event  (cost=0.42..20147.09 rows=416667 width=0) (actual time=0.020..27.395 rows=333333 loops=3)
                    Heap Fetches: 0
                    Buffers: shared hit=2738
Planning Time: 0.068 ms
Execution Time: 54.680 ms

Limit  (cost=109250.94..109256.40 rows=50 width=124) (actual time=905.475..905.523 rows=50 loops=1)
  Buffers: shared hit=724921 read=166523
  ->  Index Scan Backward using event_created_id on bench_event  (cost=0.42..109256.40 rows=1000000 width=124) (actual time=0.027..866.150 rows=1000000 loops=1)
        Buffers: shared hit=724921 read=166523
Planning Time: 0.073 ms
JIT:
  Functions: 2
  Options: Inlining false, Optimization false, Expressions true, Deforming true
  Timing: Generation 0.115 ms, Inlining 0.000 ms, Optimization 0.115 ms, Emission 0.898 ms, Total 1.128 ms
Execution Time: 905.706 ms
```

### CursorPaginator (row), first page

```
Limit  (cost=0.42..6.00 rows=51 width=124) (actual time=0.012..0.047 rows=51 loops=1)
  Buffers: shared hit=49
  ->  Index Scan Backward using event_created_id on bench_event  (cost=0.42..109256.40 rows=1000000 width=124) (actual time=0.011..0.043 rows=51 loops=1)
        Buffers: shared hit=49
Planning Time: 0.048 ms
Execution Time: 0.057 ms
```

### CursorPaginator (row), middle page

```
Limit  (cost=0.42..10.23 rows=51 width=124) (actual time=0.008..0.023 rows=51 loops=1)
  Buffers: shared hit=49
  ->  Index Scan Backward using event_created_id on bench_event  (cost=0.42..93949.75 rows=488763 width=124) (actual time=0.007..0.019 rows=51 loops=1)
        Index Cond: (ROW(created, id) < ROW('2026-01-05 03:00:00+00'::timestamp with time zone, 989595))
        Buffers: shared hit=49
Planning Time: 0.031 ms
Execution Time: 0.032 ms
```

### CursorPaginator (row), last page

```
Limit  (cost=0.42..8.44 rows=1 width=124) (actual time=0.005..0.020 rows=50 loops=1)
  Buffers: shared hit=47
  ->  Index Scan Backward using event_created_id on bench_event  (cost=0.42..8.44 rows=1 width=124) (actual time=0.004..0.016 rows=50 loops=1)
        Index Cond: (ROW(created, id) < ROW('2026-01-01 00:00:00+00'::timestamp with time zone, 9420))
        Buffers: shared hit=47
Planning:
  Buffers: shared hit=4
Planning Time: 0.048 ms
Execution Time: 0.028 ms
```

### CursorPaginator (or), first page

```
Limit  (cost=0.42..6.00 rows=51 width=124) (actual time=0.012..0.046 rows=51 loops=1)
  Buffers: shared hit=49
  ->  Index Scan Backward using event_created_id on bench_event  (cost=0.42..109256.40 rows=1000000 width=124) (actual time=0.011..0.039 rows=51 loops=1)
        Buffers: shared hit=49
Planning Time: 0.050 ms
Execution Time: 0.057 ms
```

### CursorPaginator (or), middle page

```
Limit  (cost=0.42..20.99 rows=51 width=124) (actual time=0.016..0.034 rows=51 loops=1)
  Buffers: shared hit=93
  ->  Index Scan Backward using event_created_id on bench_event  (cost=0.42..97828.15 rows=242572 width=124) (actual time=0.016..0.030 rows=51 loops=1)
        Index Cond: (created <= '2026-01-05 03:00:00+00'::timestamp with time zone)
        Filter: ((created < '2026-01-05 03:00:00+00'::timestamp with time zone) OR ((created = '2026-01-05 03:00:00+00'::timestamp with time zone) AND (id < 989595)))
        Rows Removed by Filter: 51
        Buffers: shared hit=93
Planning:
  Buffers: shared hit=4
Planning Time: 0.059 ms
Execution Time: 0.043 ms
```

### CursorPaginator (or), last page

```
Limit  (cost=12.90..12.91 rows=1 width=124) (actual time=0.058..0.065 rows=50 loops=1)
  Buffers: shared hit=49
  ->  Sort  (cost=12.90..12.91 rows=1 width=124) (actual time=0.058..0.061 rows=50 loops=1)
        Sort Key: created DESC, id DESC
        Sort Method: quicksort  Memory: 37kB
        Buffers: shared hit=49
        ->  Bitmap Heap Scan on bench_event  (cost=8.87..12.89 rows=1 width=124) (actual time=0.012..0.033 rows=50 loops=1)
              Recheck Cond: (((created < '2026-01-01 00:00:00+00'::timestamp with time zone) AND (created <= '2026-01-01 00:00:00+00'::timestamp with time zone)) OR ((created = '2026-01-01 00:00:00+00'::timestamp with time zone) AND (created <= '2026-01-01 00:00:00+00'::timestamp with time zone) AND (id < 9420)))
              Heap Blocks: exact=43
              Buffers: shared hit=49
              ->  BitmapOr  (cost=8.87..8.87 rows=1 width=0) (actual time=0.007..0.007 rows=0 loops=1)
                    Buffers: shared hit=6
                    ->  Bitmap Index Scan on event_created_id  (cost=0.00..4.43 rows=1 width=0) (actual time=0.001..0.001 rows=0 loops=1)
                          Index Cond: ((created < '2026-01-01 00:00:00+00'::timestamp with time zone) AND (created <= '2026-01-01 00:00:00+00'::timestamp with time zone))
                          Buffers: shared hit=3
                    ->  Bitmap Index Scan on event_created_id  (cost=0.00..4.44 rows=1 width=0) (actual time=0.005..0.005 rows=50 loops=1)
                          Index Cond: ((created = '2026-01-01 00:00:00+00'::timestamp with time zone) AND (created <= '2026-01-01 00:00:00+00'::timestamp with time zone) AND (id < 9420))
                          Buffers: shared hit=3
Planning:
  Buffers: shared hit=12
Planning Time: 0.080 ms
Execution Time: 0.104 ms
```

### count() alone, first page

```
Finalize Aggregate  (cost=22188.97..22188.98 rows=1 width=8) (actual time=49.351..51.939 rows=1 loops=1)
  Buffers: shared hit=2738
  ->  Gather  (cost=22188.76..22188.97 rows=2 width=8) (actual time=49.226..51.931 rows=3 loops=1)
        Workers Planned: 2
        Workers Launched: 2
        Buffers: shared hit=2738
        ->  Partial Aggregate  (cost=21188.76..21188.77 rows=1 width=8) (actual time=47.078..47.079 rows=1 loops=3)
              Buffers: shared hit=2738
              ->  Parallel Index Only Scan using bench_event_pkey on bench_event  (cost=0.42..20147.09 rows=416667 width=0) (actual time=0.026..29.274 rows=333333 loops=3)
                    Heap Fetches: 0
                    Buffers: shared hit=2738
Planning Time: 0.070 ms
Execution Time: 51.969 ms
```

### count() alone, middle page

```
Finalize Aggregate  (cost=22188.97..22188.98 rows=1 width=8) (actual time=50.486..53.130 rows=1 loops=1)
  Buffers: shared hit=2738
  ->  Gather  (cost=22188.76..22188.97 rows=2 width=8) (actual time=50.385..53.121 rows=3 loops=1)
        Workers Planned: 2
        Workers Launched: 2
        Buffers: shared hit=2738
        ->  Partial Aggregate  (cost=21188.76..21188.77 rows=1 width=8) (actual time=48.534..48.535 rows=1 loops=3)
              Buffers: shared hit=2738
              ->  Parallel Index Only Scan using bench_event_pkey on bench_event  (cost=0.42..20147.09 rows=416667 width=0) (actual time=0.036..31.059 rows=333333 loops=3)
                    Heap Fetches: 0
                    Buffers: shared hit=2738
Planning Time: 0.067 ms
Execution Time: 53.158 ms
```

### count() alone, last page

```
Finalize Aggregate  (cost=22188.97..22188.98 rows=1 width=8) (actual time=51.244..54.658 rows=1 loops=1)
  Buffers: shared hit=2738
  ->  Gather  (cost=22188.76..22188.97 rows=2 width=8) (actual time=51.165..54.636 rows=3 loops=1)
        Workers Planned: 2
        Workers Launched: 2
        Buffers: shared hit=2738
        ->  Partial Aggregate  (cost=21188.76..21188.77 rows=1 width=8) (actual time=43.162..43.163 rows=1 loops=3)
              Buffers: shared hit=2738
              ->  Parallel Index Only Scan using bench_event_pkey on bench_event  (cost=0.42..20147.09 rows=416667 width=0) (actual time=0.020..27.395 rows=333333 loops=3)
                    Heap Fetches: 0
                    Buffers: shared hit=2738
Planning Time: 0.068 ms
Execution Time: 54.680 ms
```
