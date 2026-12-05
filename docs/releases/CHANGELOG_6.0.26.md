# DataDash 6.0.26 - audit release

## Data correctness
- Decimal-comma numbers (`1,5`, `1.234,50`) are parsed correctly; previously `1,5` became `15`.
- CSV rows with a trailing delimiter no longer shift column 1 into the index.
- 16+ digit identifiers (card/account numbers) stay text instead of losing precision as floats.
- `-`, `--`, `?`, `nil`, `n.a.` are treated as missing values; blank headers become `column_N`.
- The day-first date conflict warning now works (its regex had doubled backslashes).

## Crashes fixed
- `inf`, `Infinity`, `1e999`, huge constant columns, and `x / 0` / `log(0)` formulas no longer break profiling.
- List or timezone-aware values in datetime filters, a non-numeric outlier factor and `replace_value` without a
  search value return clear 4xx errors. Malformed CSVs report the offending line.
- Pivot input is validated and capped at 250,000 dimension combinations.

## Persistence and PostgreSQL
- Auto-build now saves its question-evidence tables (capped at 20 widgets so the dashboard can be re-saved).
- Generated dashboard/report/combined-dataset names are truncated to their column lengths.
- Snapshot files are removed only after the cleaning transaction commits.
- Duplicate simultaneous sign-ups return 409; `postgres://` URLs are accepted.

## Exports, performance, security
- Excel export no longer contains an empty first sheet; export filenames carry their extension; DAX measure names are unique.
- Dataset cache hits no longer re-read the CSV from the database; filesystem writes are atomic.
- Rate limiter forgets idle clients; API responses send `Cache-Control: no-store`; nginx adds basic security headers.
- Frontend: a temporarily unreachable API no longer logs the user out; `.env.example` fixed.
