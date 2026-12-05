import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { buildAnalysisReportHtml } from "../src/utils/reportDocument.js";

const report = {
  title: "Telco — Analysis report",
  datasetName: "Telco-Customer-Churn",
  audience: "Business stakeholders",
  rowGrain: "One row per customer",
  businessQuestion: "Which customer groups have higher churn?",
  executiveSummary: "7,043 customers reviewed.\n11 missing TotalCharges values retained.",
  findings: [
    { title: "Overall churn rate", evidence: "1,869 of 7,043 customers (26.5%) churned.", impact: "This is a descriptive baseline." },
    { title: "Month-to-month churn", evidence: "42.7% churn rate.", action: "Review contract experience." },
  ],
  recommendations: [{ title: "Investigate high-churn segments", action: "Validate drivers before intervention.", priority: "high" }],
  generatedAt: "17/11/2026",
};

test("HTML report includes all authored report sections and findings", () => {
  const html = buildAnalysisReportHtml(report);
  for (const text of ["Business question", "Executive summary", "Key findings", "Recommendations",
    "Overall churn rate", "Month-to-month churn", "Investigate high-churn segments",
    "11 missing TotalCharges values retained.", "One row per customer"]) {
    assert.ok(html.includes(text), `Missing report content: ${text}`);
  }
});

test("print version is the same report document and adds print-on-load behaviour", () => {
  const html = buildAnalysisReportHtml({ ...report, autoPrint: true });
  assert.ok(html.includes("Overall churn rate"));
  assert.ok(html.includes("@page{size:A4"));
  assert.ok(html.includes('window.addEventListener("load"'));
  assert.ok(html.includes("window.print()"));
});

test("report values are HTML escaped", () => {
  const html = buildAnalysisReportHtml({ ...report, title: '<script>alert("x")</script>' });
  assert.ok(!html.includes('<h1><script>'));
  assert.ok(html.includes("&lt;script&gt;"));
});

test("Print/PDF action no longer prints the workspace page", async () => {
  const source = await readFile(new URL("../src/pages/AnalystWorkflow.jsx", import.meta.url), "utf8");
  assert.ok(source.includes("onClick={printReport}"));
  assert.ok(source.includes("buildAnalysisReportHtml"));
  assert.ok(!source.includes('onClick={() => window.print()}'));
});

test("analysis report documents data quality without implying data was cleaned", () => {
  const html = buildAnalysisReportHtml({ ...report, dataQuality: { rows_scanned: 7043, missing_by_column: [{ column: "TotalCharges", missing: 11, pct: 0.16 }] }, datasetStats: { rows: 7043, missing_cells: 11, duplicate_rows: 0 } });
  for (const text of ["Data quality and preparation status", "7,043", "11", "TotalCharges", "Original dataset snapshot", "not silently imputed or removed"]) assert.ok(html.includes(text));
});

test("question list is rendered as analyst context and multiple questions can be added", async () => {
  const source = await readFile(new URL("../src/pages/AnalystWorkflow.jsx", import.meta.url), "utf8");
  assert.ok(source.includes("businessQuestions"));
  assert.ok(source.includes("addBusinessQuestion"));
  assert.ok(source.includes("question-answer-card"));
  assert.ok(source.includes("business_questions: businessQuestions"));
  assert.ok(!source.includes("Review preparation →</button>"));
});
