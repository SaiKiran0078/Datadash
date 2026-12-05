# DataDash 6.0.29 — Accurate, evidence-backed answers for any dataset

Triggered by an insurance-claims dataset asked three telecom questions (churn, TotalCharges, Fiber optic): all three
returned the same canned "insufficient evidence" paragraph, and a test battery on that dataset showed deeper problems.

## Question answering (new `engine/qa_plan.py`)
- **Wrong answers removed.** "Which age group files the largest claims?" returned "the highest Age is 79"; "which channel
  brings the most premium?" returned a row count; "compare claim amount for settled and rejected claims" reported only
  one group; "return rate in the North region" used Region as the event; "which month had the highest revenue?" returned
  one maximum row; "top 3 products by revenue" silently used Category; "total of monthly charges for Two year contracts"
  used TotalCharges and treated "monthly" as a trend; "which payment method has the most customers?" returned churn rates.
- **New capabilities:** rates and shares of any category (overall, filtered, by named/banded/auto segment), comparisons of
  named categories, measure-by-segment with partial column names, period rankings, yes/no and 0/1 field shares.
- **Honest refusals with detail:** unanswerable questions now list the terms the dataset lacks, the closest outcome field,
  an inventory of the data, and up to four answerable questions (clickable in the UI). Causal questions get a
  "descriptive data cannot show why" answer. Noise guards flag rankings that are statistically flat.
- Generic engine now uses stem-aware, partial-name column matching and no longer mistakes column words for trend words.

## Reports
- Partial-period findings compare the **per-day pace** instead of headlining "fell 74%": e.g. an 8-day July versus a full June.
- Question cards show the supporting evidence, a "Not in this dataset" badge and suggested questions; the Ask panel shows
  the same diagnosis instead of a keyword guess.
- Typed noise such as ". which …" or "Q1." is stripped (fixes "Q1. . which customer…"); reworded duplicates are dropped.

Tests: +20 backend (19 oracle-based accuracy tests, question cleaning), +1 frontend; the question engine also survived
447 malformed/random questions across three datasets.
