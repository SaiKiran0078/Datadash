import test from "node:test";
import assert from "node:assert/strict";
import { segmentExtremes, trendPeriodValue } from "../src/utils/dashboardAnalytics.js";

test("latest-period display uses the same mean or sum aggregation as its trend chart", () => {
  const period = { sum: 18174446.79, mean: 57880.4 };
  assert.equal(trendPeriodValue(period, "mean"), 57880.4);
  assert.equal(trendPeriodValue(period, "sum"), 18174446.79);
  assert.equal(trendPeriodValue(null, "sum"), null);
});

test("highest and lowest observed groups fall back to supported segment data", () => {
  const groups = [
    { value: "Female", count: 5001, sum: 301634406.4, mean: 60314.82 },
    { value: "Male", count: 5003, sum: 298917091.27, mean: 59747.57 },
  ];
  const averages = segmentExtremes(groups, "mean");
  assert.equal(averages.best.value, "Female");
  assert.equal(averages.best.displayValue, 60314.82);
  assert.equal(averages.worst.value, "Male");
  assert.equal(averages.worst.displayValue, 59747.57);
  const totals = segmentExtremes(groups, "sum");
  assert.equal(totals.best.value, "Female");
  assert.equal(totals.worst.value, "Male");
});

test("semantic aggregation matches whole words so CoverageAmount is not mistaken for Age", async () => {
  const { inferAggregation } = await import("../src/utils/dashboardAnalytics.js");
  assert.equal(inferAggregation("CoverageAmount"), "mean");
  assert.equal(inferAggregation("PremiumAmount"), "sum");
  assert.equal(inferAggregation("Age"), "mean");
  assert.equal(inferAggregation("OrderQuantity"), "sum");
});


test("financial PDF pages prioritise revenue and profit over cost-only saved visuals", async () => {
  const { reportWidgetsForPage } = await import("../src/utils/dashboardAnalytics.js");
  const widgets = [
    { id: "revenue", page: "Trends", title: "Total revenue_inr over time", spec: { y: "revenue_inr" } },
    { id: "cost", page: "Trends", title: "Total cost_inr over time", spec: { y: "cost_inr" } },
    { id: "unit-cost", page: "Overview", title: "Total unit_cost_inr over time", spec: { y: "unit_cost_inr" } },
    { id: "profit", page: "Trends", title: "Total profit_inr over time", spec: { y: "profit_inr" } },
  ];
  assert.deepEqual(reportWidgetsForPage(widgets, "Trends", { salesFinancials: true }).map((item) => item.id), ["revenue", "profit"]);
  assert.deepEqual(reportWidgetsForPage(widgets, "Overview", { salesFinancials: true }).map((item) => item.id), []);
});

test("insurance PDF Trends excludes demographic age visuals when premium/claim measures exist", async () => {
  const { reportWidgetsForPage } = await import("../src/utils/dashboardAnalytics.js");
  const widgets = [
    { id: "age", page: "Trends", title: "Average Age over time", spec: { y: "Age" } },
    { id: "premium", page: "Trends", title: "Total PremiumAmount over time", spec: { y: "PremiumAmount" } },
    { id: "claim", page: "Trends", title: "Total ClaimAmount over time", spec: { y: "ClaimAmount" } },
  ];
  assert.deepEqual(reportWidgetsForPage(widgets, "Trends", { insuranceMeasures: true }).map((item) => item.id), ["premium", "claim"]);
});
