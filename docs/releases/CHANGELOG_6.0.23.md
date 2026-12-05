# DataDash 6.0.24 — Question relevance and evidence linking

## Fixed
- Unit-of-analysis questions now answer from the analyst-supplied row grain and validate the matching key where possible. Repeated IDs are explicitly surfaced.
- Questions asking about a named metric's fall, rise, decline or trend now reuse only the matching precomputed period-change finding, keeping Q&A aligned with Insights and preserving period, denominator, average and partial-period caveats.
- Unrelated findings remain excluded; questions without defensible evidence still report the limitation.

## Verification
- Backend test suite: 163 passed.
- Frontend test suite: 41 passed.
- Added regression tests for analyst-defined row grain, repeated identifier validation, matching period-change evidence, and rejection of unrelated metric findings.
- Tested the two reported InsuranceData questions against the supplied 10,004-row dataset.
