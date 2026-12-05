function formatValue(value) {
  if (value == null || !Number.isFinite(Number(value))) return "—";
  return Number(value).toLocaleString("en-IN", { maximumFractionDigits: 2 });
}

/** Resolve finance KPIs from the same filter-scoped calculation used by insights. */
export function resolveFinancialKpi(metric, summary) {
  const financial = summary?.financial_summary;
  if (!financial || !metric?.id) return null;

  const records = Number(financial.records_total || 0);
  const invalid = Number(financial.invalid_records || 0);
  const scope = `${formatValue(records)} valid financial records${invalid ? ` · ${formatValue(invalid)} excluded because required revenue/profit inputs are missing` : ""}`;
  const shared = { validRecords: records, missing: invalid };
  const values = {
    "kpi-records": {
      value: records,
      aggregation: "count",
      detail: scope,
      ...shared,
    },
    "kpi-revenue": {
      value: financial.revenue_total,
      aggregation: "sum",
      detail: scope,
      ...shared,
    },
    "kpi-profit": {
      value: financial.profit_total,
      aggregation: "sum",
      detail: `${financial.profit_method === "reported" ? `Source-reported profit (${financial.formula || "source field"})` : (financial.formula || "Formula-derived profit")} · ${scope}${financial.calculated_profit_total != null && financial.profit_method === "reported" ? ` · formula-derived comparison: ${formatValue(financial.calculated_profit_total)}` : ""}${financial.cost_mismatches ? ` · recorded ${financial.recorded_cost_column || "cost"} differs from quantity × unit cost in ${formatValue(financial.cost_mismatches)} row(s)` : ""}`,
      ...shared,
    },
    "kpi-margin": {
      value: financial.margin_pct,
      aggregation: "rate",
      detail: `Weighted profit margin · ${scope}`,
      validRecords: records,
      missing: 0,
    },
    "kpi-units": financial.units_total == null ? null : {
      value: financial.units_total,
      aggregation: "sum",
      detail: `${formatValue(financial.units_valid_records)} valid quantity records · ${formatValue(financial.units_missing)} missing`,
      validRecords: Number(financial.units_valid_records || 0),
      missing: Number(financial.units_missing || 0),
    },
  };

  return Object.prototype.hasOwnProperty.call(values, metric.id) ? values[metric.id] : null;
}
