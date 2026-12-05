# DataDash 6.0.19 — Question-led analysis workflow

## Added
- Multiple analyst business questions can be added, reviewed, and removed in the Understand stage.
- Suggested analyst questions can be added directly from the generated question prompts.
- Preliminary evidence matching shows related existing findings or clearly marks a question as needing targeted analysis.
- The complete analysis pipeline stores question-specific evidence responses as report findings.
- Chart recommendations are prioritised using field/title overlap with the analyst's questions.
- Analysis HTML/PDF reports include a data-quality and preparation-status section with missing-value breakdowns.

## Changed
- Removed the redundant Review preparation action from the decision-context card; the Prepare workflow remains accessible through the main stage navigation and data-quality review action.
- Automatic full-pipeline runs no longer apply text trimming by default. Cleaning remains an explicit analyst decision.
- Missing values and duplicate counts are disclosed; report generation does not impute or delete source records.
- Reports explicitly distinguish exploratory analysis from analysis with analyst-supplied business questions and confirmed row grain.

## Validation
- Backend test suite: 155 passed.
- Frontend Node test suite: 37 passed.
- Python compileall: passed.
- Vite production build was not run in the packaging environment because npm dependencies could not be fully installed; run `npm ci` and `npm run build` on the target machine.
