/** Return the same aggregate that the trend chart uses for a period. */
export function trendPeriodValue(period, aggregation) {
  if (!period) return null;
  const value = aggregation === "mean" ? period.mean : period.sum;
  return value == null || !Number.isFinite(Number(value)) ? null : Number(value);
}

/** Rank segment groups using the chosen aggregation, retaining the displayed value. */
export function segmentExtremes(groups = [], aggregation = "sum") {
  const valueFor = (group) => aggregation === "mean" ? group?.mean : group?.sum;
  const ranked = groups
    .filter((group) => valueFor(group) != null && Number.isFinite(Number(valueFor(group))))
    .slice()
    .sort((a, b) => Number(valueFor(b)) - Number(valueFor(a)));
  const decorate = (group) => group ? { ...group, displayValue: Number(valueFor(group)) } : null;
  return { best: decorate(ranked[0]), worst: decorate(ranked[ranked.length - 1]) };
}


/** Infer a useful default aggregation without matching accidental substrings. */
export function inferAggregation(column) {
  const spaced = String(column || "").replace(/([a-z0-9])([A-Z])/g, "$1 $2");
  const tokens = spaced.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim().split(/\s+/).filter(Boolean);
  const averageTokens = new Set(["coverage", "age", "price", "rate", "ratio", "percent", "pct", "margin", "score", "rating", "satisfaction", "nps", "duration", "tenure", "average", "avg"]);
  if (tokens.some((token) => averageTokens.has(token))) return "mean";
  const sumTokens = new Set(["revenue", "sales", "turnover", "gmv", "income", "profit", "loss", "earnings", "premium", "claim", "cost", "expense", "spend", "amount", "value", "qty", "quantity", "units", "orders", "transactions", "visits", "clicks", "views", "count", "volume"]);
  if (tokens.some((token) => sumTokens.has(token))) return "sum";
  return "mean";
}

/** Curate saved report visuals so financial dashboards lead with business outcomes. */
export function reportWidgetsForPage(widgets = [], page, { salesFinancials = false, insuranceMeasures = false } = {}) {
  return widgets.filter((widget) => {
    if ((widget.page || "Overview") !== page) return false;
    const fields = [widget.spec?.y, widget.spec?.metric, ...(widget.table_columns || [])].filter(Boolean).join(" ").toLowerCase();
    const title = String(widget.title || "").toLowerCase();
    const searchable = `${fields} ${title}`;
    if (salesFinancials) {
      if (["Overview", "Segments", "Trends"].includes(page) && /unit[_ ]?cost|\bcost_inr\b/.test(searchable)) return false;
      if (page === "Trends" && !/revenue|sales|profit|margin/.test(searchable)) return false;
    }
    if (insuranceMeasures && page === "Trends" && /average age|\bage\b/.test(searchable) && !/premium|claim/.test(searchable)) return false;
    return true;
  });
}
