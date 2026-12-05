# DataDash 6.0.28 — Report accuracy, dark theme and print fixes

Found by reviewing a real Telco-churn run (screenshots, automated report PDF, dashboard PDF).

## Dark theme
- **"Ask about this dataset" answers were invisible** (white text on a light gradient). The answer card, prompt chips, pivot result, guidance notes, pills, badges and several other light-only components now have proper dark-theme styles; form labels and the disabled "Add question" button have readable contrast; the dark theme now sets `color-scheme: dark` (no white scrollbars).

## Ask panel
- It now calls the calculation-backed `/ask` endpoint (every figure is computed from the stored rows) and shows the supporting evidence; the old keyword heuristic is only the fallback.
- Suggested prompts no longer propose nonsense such as "distribution of customerID"; the pivot builder no longer starts with a 0/1 flag (SeniorCitizen) summed as a measure.

## Business-question answers
- "what is the totalcharges?" now returns the measure summary (total, average, median, range, completeness) instead of an unrelated churn comparison.
- "Churn risk is elevated for Fiber optic" now answers with that category's churn rate versus everyone else and the dataset-wide rate (it previously reported "insufficient evidence" although the report already held the evidence).
- "what is the churn rate?" is answered; "total X by Y" is no longer hijacked by the outcome-rate path; reworded duplicate questions are dropped (backend and UI); "one represents customerID" reads "one customerID".

## Insights and data quality
- Finding titles name the field ("MultipleLines = Yes", "Fiber optic (InternetService)") instead of an ambiguous bare "Yes"/"No"; weak gaps under 5 points are no longer reported as "elevated risk".
- The outcome bar chart labels the other outcome "False" instead of "Other outcome".
- Missing-value advice detects structural gaps: when every blank TotalCharges belongs to a customer with tenure = 0, DataDash says so and no longer recommends a median fill.
- Binary 0/1 columns are no longer charted as averages ("Average SeniorCitizen = 0.2") or 10-bin histograms; durations such as tenure are averaged, never summed; auto-built pivot summaries now pick the splits that actually differ, with headline measures first.
- Scatter notes no longer claim "6,043 excluded because a required field is missing" when those points were merely not drawn (sampling); chart value labels keep precision (0.16, not 0.2) and show % on rates.

## PDF / print
- Pie charts printed as ovals and chart text was squashed: charts are now frozen into undistorted images when printing (verified in Chromium print emulation).
- Pivot summary tables were clipped on the right: they now span the page width and wrap headers.
- Sections no longer force a page break each, which left most pages almost empty; the Performance page no longer repeats the Overview charts.
- "1 recommendations" → "1 recommendation" (and similar plurals).

Tests: 14 new backend tests and 6 new frontend tests.
