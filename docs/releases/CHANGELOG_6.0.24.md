# DataDash 6.0.24 — Categorical count question answers

- Added direct evidence-based answers for natural-language category count questions, such as “how many ClaimStatus are Rejected?”.
- Answers report the exact category count, non-missing denominator, percentage, and missing-value caveat when applicable.
- Added regression tests for category matching, exact counts, and denominator handling.
- Verified against the supplied InsuranceData dataset: 4,355 Rejected records out of 10,004 recorded ClaimStatus values (43.5%).
