# Dataset Intelligence (6.0.15)

DataDash now attaches an explainable semantic profile to every ingested dataset.

## What it infers
- Column roles: identifier, date, dimension, outcome/flag, measure candidate.
- Domain hypotheses: credit risk, customer churn, insurance, retail sales, lead funnel,
  HR, marketing, operations, or general descriptive analysis.
- Candidate measures, aggregation suggestions, outcome candidates and possible
  identifier overlaps across columns.
- Warnings for binary flags and uncertain domain semantics.

## Safety and accuracy rules
- Inferred domain labels are hypotheses, not verified business definitions.
- Identifier-like columns are excluded from KPI ranking.
- Binary numeric flags are not treated as continuous outlier distributions.
- Rate/score/age/duration-like fields default to averages, not totals.
- Relationship candidates are never automatically joined; table grain and cardinality
  must be checked first.
- Unknown datasets fall back to general descriptive analysis rather than fabricated
  business KPIs.
- Source values are not imputed, deduplicated, or overwritten by semantic profiling.

## Current limitation
This is a deterministic semantic/rule engine, not model fine-tuning. It improves
adaptation through reusable rules and regression examples. A user-confirmed semantic
mapping and join review workflow is the next step for higher-confidence analysis.

## Upload limits
The standard ingestion limits are 50 MB, 500,000 rows and 200 columns. Administrators should tune these limits to the deployment's memory and request-size budget.
