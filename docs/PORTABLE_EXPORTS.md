# DataDash 5.3 — Portable dashboard exports

DataDash can export the current saved dashboard and its source dataset for use in other analytics tools.

## PDF
Use **Export full PDF** on a dashboard. The print view includes the KPI snapshot, automatic overview visuals, analyst findings, and every saved dashboard page (not only the currently selected tab).

## Power BI Project (PBIP)
The **Export to Power BI (.pbip)** action creates a PBIP/PBIR project ZIP scaffold containing:
- `Data.csv` — the current stored dataset snapshot
- `Field_Dictionary.csv` — inferred types, missing counts, unique counts and example values
- an embedded Power Query M data expression using the dataset snapshot (no machine-specific file path)
- `DAX_Measures.dax` — starter record-count, sum, average and median measures for numeric fields
- `Dashboard_Model.json` — dashboard page names, widget specifications and filters
- `Visual_Data/` — chart-ready data extracts for saved visuals

This is an editable project scaffold, not a `.pbix` binary and not a guarantee of full native visual fidelity. The model query embeds the CSV snapshot and avoids a machine-specific source path. The generated semantic-model and PBIR definitions are structurally checked by automated tests, but native Desktop parsing, refresh and visual rendering are not run in this Linux build environment. Open the `.pbip` in a recent Power BI Desktop, refresh it, and validate each visual and measure before production use.

## Tableau packaged workbook
The Tableau `.twbx` package contains a `.twb` workbook scaffold, its packaged `Data/Data.csv` source, field dictionary and chart-ready visual extracts. It is a portable starting point, not a guarantee that every generated worksheet will render identically in every Tableau version. Automated checks validate the package, XML and embedded files; native Tableau open, refresh and worksheet-render validation must be completed in Tableau Desktop or Tableau Reader before publication.

## PowerPoint executive report
The `.pptx` contains editable executive slides, KPI/summary text, chart objects where supported, descriptive numeric/category findings, and data-quality considerations. It reflects the current dataset snapshot at export time. Validate chart labels and slide layout in PowerPoint or a compatible renderer before external distribution.

## Excel workbook
The `.xlsx` workbook includes `Data`, `Field Dictionary`, `KPI Summary`, `Dashboard Pages`, and one chart-ready sheet per saved dashboard visual. It is a data-and-analysis workbook; it does not claim to reproduce every interactive DataDash filter or chart as an Excel-native dashboard.

## Data and security
Exports are authenticated and owner-scoped. They use the current stored dataset snapshot and saved dashboard definition. Dashboard filters are applied to exported visual summaries; the packaged `Data.csv`/Excel `Data` sheet contains the full current dataset snapshot so downstream tools can create their own slicers and filters. Export files are generated on request and are not stored on the server. Visual semantics and KPI definitions are aligned with DataDash, but platform renderers may differ in styling and layout; Power BI Desktop and Tableau Desktop native-open tests are not available in the Linux build environment.
