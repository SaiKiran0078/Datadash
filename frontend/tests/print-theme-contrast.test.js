import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const css = await readFile(new URL("../src/styles/index.css", import.meta.url), "utf8");
const dashboardPage = await readFile(new URL("../src/pages/DashboardPage.jsx", import.meta.url), "utf8");
const analyticalDashboard = await readFile(new URL("../src/components/AnalyticalDashboard.jsx", import.meta.url), "utf8");
const chartView = await readFile(new URL("../src/components/ChartView.jsx", import.meta.url), "utf8");

test("print styles force opaque light surfaces for pivot tables", () => {
  assert.match(css, /\.dashboard-print-all \.dashboard-pivot-scroll,\s*\n\s*\.dashboard-print-all \.dashboard-pivot-scroll\.table-wrap,\s*\n\s*\.dashboard-print-all \.table-wrap\s*\{[\s\S]*?background:\s*#ffffff\s*!important/);
  assert.match(css, /\.dashboard-print-all \.dashboard-pivot-scroll th\s*\{[\s\S]*?background:\s*#edf2f8\s*!important/);
  assert.match(css, /\.dashboard-print-all \.dashboard-pivot-scroll tbody tr:nth-child\(even\)\s*\{[\s\S]*?background:\s*#f7f9fc\s*!important/);
  assert.match(css, /\.dashboard-print-all \.dashboard-pivot-scroll\s*\{[\s\S]*?overflow:\s*visible\s*!important/);
});

test("light-theme authentication submit button keeps a high-contrast visible state", () => {
  assert.match(css, /:root\[data-theme="light"\] \.auth-layout \.auth-form button\.auth-submit[\s\S]*?color:\s*#ffffff\s*!important/);
  assert.match(css, /:root\[data-theme="light"\] \.auth-layout \.auth-form button\.auth-submit:disabled[\s\S]*?opacity:\s*\.82\s*!important/);
  assert.match(css, /:root\[data-theme="light"\] \.auth-layout \.auth-form button\.auth-submit:focus-visible[\s\S]*?outline:/);
});

test("print stylesheet neutralises dark KPI cards and analyst summary panels", () => {
  assert.match(css, /\.dashboard-kpis-premium \.kpi-card,[\s\S]*?background:\s*#ffffff\s*!important/);
  assert.match(css, /\.dashboard-kpis-premium \.kpi-card > strong\s*\{[\s\S]*?color:\s*#172033\s*!important/);
  assert.match(css, /\.dashboard-findings,[\s\S]*?background:\s*#ffffff\s*!important/);
  assert.match(css, /\.dashboard-finding-grid article,[\s\S]*?background:\s*#f8faff\s*!important/);
});

test("print stylesheet removes the orphaned auto-visual heading when its charts are duplicated", () => {
  assert.match(css, /\.dashboard-visual-heading-duplicated\s*\{\s*display:\s*none\s*!important/);
});


test("full PDF export uses a dedicated report tree instead of printing the active dashboard tab", () => {
  assert.match(dashboardPage, /className="dashboard-live-view"/);
  assert.match(dashboardPage, /className="dashboard-pdf-report"/);
  assert.match(dashboardPage, /reportMode/);
  assert.match(css, /body:has\(\.dashboard-pdf-report\) \.dashboard-live-view\s*\{\s*display:\s*none\s*!important/);
  assert.match(css, /body:has\(\.dashboard-pdf-report\) \.dashboard-pdf-report\s*\{[\s\S]*?display:\s*block\s*!important/);
  assert.match(css, /\.dashboard-pdf-report\s*\{[\s\S]*?left:\s*-10000px[\s\S]*?visibility:\s*hidden/);
  assert.match(css, /body:has\(\.dashboard-pdf-report\) \.dashboard-pdf-report\s*\{[\s\S]*?visibility:\s*visible\s*!important/);
});

test("full PDF report renders Overview, Performance, Trends, Insights and every saved visual page", () => {
  for (const page of ["Overview", "Performance", "Trends", "Insights"]) {
    assert.ok(analyticalDashboard.includes(`reportMode || page === "${page}"`), `missing ${page} print section`);
  }
  assert.match(analyticalDashboard, /reportMode && savedVisualPages\.map/);
  assert.match(analyticalDashboard, /reportWidgetsForPage\(savedWidgets, savedPageName/);
});

test("PDF report forces readable paper surfaces for dark-theme cards and insight panels", () => {
  assert.match(css, /\.dashboard-pdf-report \.analytical-insight-cards article,[\s\S]*?background:\s*#f8faff\s*!important/);
  assert.match(css, /\.dashboard-pdf-report \.analytical-recommendations article[\s\S]*?background:\s*#f8faff\s*!important/);
  assert.match(css, /\.dashboard-pdf-report \.analytical-kpi\s*\{[\s\S]*?background:\s*#ffffff\s*!important/);
  assert.match(css, /\.dashboard-pdf-report th\s*\{[\s\S]*?background:\s*#edf2f8\s*!important/);
});

test("report charts are rendered without animation and with explicit print text colors", () => {
  assert.match(analyticalDashboard, /printMode=\{reportMode\}/);
  assert.match(chartView, /const reportTextColor = printMode \? "#34445c"/);
  assert.match(chartView, /animation: \{ duration: printMode \? 0 : 500 \}/);
});


test("PDF chart canvases fit their print containers without clipping axes or pie charts", () => {
  assert.match(css, /\.dashboard-pdf-report \.chart-box\s*\{[\s\S]*?height:\s*270px\s*!important/);
  assert.match(css, /\.dashboard-pdf-report \.chart-box canvas\s*\{[\s\S]*?min-height:\s*0\s*!important[\s\S]*?max-height:\s*none\s*!important/);
  assert.match(css, /\.dashboard-pdf-report \.chart-box canvas\s*\{[\s\S]*?height:\s*100%\s*!important/);
});

test("PDF overview starts on a fresh page and long insight cards can flow across pages", () => {
  assert.match(css, /\.dashboard-pdf-report \.analytical-dashboard-report > \.dashboard-report-overview\s*\{[\s\S]*?break-before:\s*page\s*!important/);
  assert.match(css, /\.dashboard-pdf-report \.dashboard-report-insights > \.card\s*\{[\s\S]*?break-inside:\s*auto\s*!important/);
  assert.match(css, /\.dashboard-pdf-report \.dashboard-report-insights \.analytical-insight-cards > article,[\s\S]*?break-inside:\s*avoid\s*!important/);
});

test("PDF cover includes an executive financial snapshot and report contents", () => {
  assert.match(dashboardPage, /dashboard-report-snapshot/);
  assert.match(dashboardPage, /reportFinancialSummary\.revenue_total/);
  assert.match(dashboardPage, /reportFinancialSummary\.profit_total/);
  assert.match(dashboardPage, /Included:<\/strong>/);
  assert.match(css, /\.dashboard-report-snapshot-grid\s*\{[\s\S]*?grid-template-columns:\s*repeat\(3/);
});

test("single-chart and single-table report pages use the available printable width", () => {
  assert.match(css, /\.dashboard-report-page \.grid\.charts > :only-child\s*\{[\s\S]*?grid-column:\s*1 \/ -1/);
  assert.match(css, /\.dashboard-report-page \.grid\.charts > :only-child\.chart-card \.chart-box\s*\{[\s\S]*?height:\s*330px/);
});

test("chart quality notes print as compact footnotes rather than bordered callouts", () => {
  assert.match(css, /\.dashboard-pdf-report \.chart-quality-note\s*\{[\s\S]*?border:\s*0\s*!important/);
  assert.match(css, /\.dashboard-pdf-report \.chart-quality-note\s*\{[\s\S]*?background:\s*transparent\s*!important/);
});


test("PDF cover discloses rows where recorded cost differs from the selected profit formula", () => {
  assert.match(dashboardPage, /dashboard-report-cost-warning/);
  assert.match(dashboardPage, /reportFinancialSummary\?\.cost_mismatches/);
  assert.match(css, /dashboard-report-cost-warning[\s\S]*?background:\s*#fff8ed/);
});


test("numeric distribution histograms use readable horizontal category labels", async () => {
  const source = await readFile(new URL("../src/components/ChartView.jsx", import.meta.url), "utf8");
  assert.match(source, /horizontalHistogram = type === "histogram"/);
  assert.match(source, /indexAxis: "y"/);
  assert.match(source, /autoSkip: false/);
});

test("dashboard overview exposes data-quality counts and the first supported quality issues", () => {
  assert.match(analyticalDashboard, /analytical-data-quality/);
  assert.match(analyticalDashboard, /missingCells/);
  assert.match(analyticalDashboard, /duplicateRows/);
  assert.match(analyticalDashboard, /qualityIssues\.slice\(0, 6\)/);
  assert.match(analyticalDashboard, /Review flagged records/);
  assert.match(analyticalDashboard, /datasets\/\$\{datasetInfo\.id\}\/outliers/);
  assert.match(analyticalDashboard, /missingness_context/);
});
