# DataDash 6.0.27 — Hybrid release (merge of the 6.0.26 Final and 6.0.26 Audited builds)

The two 6.0.26 builds fixed different things. This release keeps the union of their fixes, and corrects three
problems that appeared when the audited build was compared with the final build:

- **Boolean custom fill** accepts `yes`/`no`/`true`/`false` again (the audited build routed booleans into the numeric branch).
- **Date-format conflict diagnostics carry row numbers**, and the analysis route tolerates diagnostics without one
  (the audited build raised `KeyError: 'row'` as soon as the day-first check, which it had repaired, fired).
- **A stale dashboard chart** (no saved spec, or a column removed by undo) is reported on that widget only, instead of failing the dashboard.
- Pandas errors raised inside the cleaning studio are always reported as clear 422 messages.
- **Auto-build saves its dashboard once, after every widget exists.** Re-assigning an already-flushed JSON list is not
  detected as a change by SQLAlchemy when the old list was edited in place, so the evidence tables could be dropped.

Everything from `CHANGELOG_6.0.26.md` (decimal-comma numbers, trailing delimiters, long identifiers, `inf` handling,
PostgreSQL name limits and `postgres://` URLs, atomic snapshot writes, cache and rate-limiter hygiene, Excel/DAX export
fixes, auth cold-start behaviour, nginx headers) is included.

Tests from both builds are merged (156 runnable without the web stack).
