# DataDash 6.0.21 — pandas string dtype compatibility

## Fixed
- Question-led categorical dimension discovery now supports pandas object, nullable string, inferred string/`str`, category and boolean dtypes.
- This fixes contract/segment questions incorrectly returning `insufficient_evidence` when a text column is not represented as `object`.
- Added a regression test for string-typed `Contract` and `Churn` columns.
- Aligned frontend, backend API metadata, lockfile and root release version to 6.0.21.

## Verification
- Backend: 160 tests passed.
- Frontend: 39 tests passed.
- Production build could not be run in this packaging environment because the Vite executable was unavailable after dependency installation timed out.
