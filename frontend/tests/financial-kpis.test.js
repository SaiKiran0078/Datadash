import test from "node:test";
import assert from "node:assert/strict";
import { resolveFinancialKpi } from "../src/utils/financialKpis.js";

const summary = {
  financial_summary: {
    records_total: 2,
    invalid_records: 0,
    revenue_total: 200,
    profit_total: 120,
    margin_pct: 60,
    formula: "revenue_inr − (quantity × unit_cost_inr)",
    profit_method: "calculated",
    cost_mismatches: 1,
    recorded_cost_column: "cost_inr",
    units_total: 4,
    units_valid_records: 2,
    units_missing: 0,
  },
};

test("financial KPI cards use the reconciled filter-scoped summary rather than raw column sums", () => {
  assert.equal(resolveFinancialKpi({ id: "kpi-revenue" }, summary).value, 200);
  assert.equal(resolveFinancialKpi({ id: "kpi-profit" }, summary).value, 120);
  assert.equal(resolveFinancialKpi({ id: "kpi-margin" }, summary).value, 60);
  assert.equal(resolveFinancialKpi({ id: "kpi-records" }, summary).value, 2);
  assert.equal(resolveFinancialKpi({ id: "kpi-units" }, summary).value, 4);
  assert.match(resolveFinancialKpi({ id: "kpi-profit" }, summary).detail, /quantity × unit_cost_inr/);
  assert.match(resolveFinancialKpi({ id: "kpi-profit" }, summary).detail, /cost_inr differs.*1 row/);
});

test("financial KPI resolver safely falls back for non-financial datasets", () => {
  assert.equal(resolveFinancialKpi({ id: "kpi-revenue" }, null), null);
  assert.equal(resolveFinancialKpi({ id: "kpi-custom" }, summary), null);
});
