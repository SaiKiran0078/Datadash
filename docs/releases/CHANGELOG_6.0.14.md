# DataDash 6.0.14

## Export consistency improvements
- Insurance export KPI cards and summaries now prioritize premium and claim outcomes.
- Age-only trend visuals are suppressed in insurance exports; monthly premium and claim trends are generated from valid date fields where absent.
- PowerPoint executive KPI selection uses business outcomes rather than the first numeric field.
- Excel exports now include native editable financial trend charts and preserve numeric cell types instead of coercing numeric values to text.
- Tableau and Power BI starter exports share the curated visual definitions.
- Added export regression tests for KPI semantics, generated trend data and Excel chart/numeric output.
