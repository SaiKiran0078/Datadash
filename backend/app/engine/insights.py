"""Dataset-agnostic analyst insight generation.

Only emit comparisons that are interpretable from the available data. Identifiers,
binary flags and low-support segments are not treated as headline measures.
"""
from __future__ import annotations

import re

import pandas as pd

ID_HINT = re.compile(r"(^|[^a-z])(id|uuid|guid|key|code|index|serial|customerid|userid|accountid|transactionid|orderid)([^a-z]|$)", re.I)
OUTCOME_HINT = re.compile(r"(churn|attrition|returned|return|conversion|converted|default|fraud|late|delay|delayed|cancel|cancelled|approved|success|failed|failure|complaint|satisfied|response|target|outcome|status|retention|renewal|defect|incident|loss)", re.I)
ADVERSE_OUTCOME_HINT = re.compile(r"(churn|attrition|return|default|fraud|late|delayed|cancel|failed|failure|complaint|defect|incident|loss)", re.I)
FAVOURABLE_OUTCOME_HINT = re.compile(r"(conversion|converted|approv|success|satisfied|retention|retained|renewal)", re.I)
RATE_HINT = re.compile(r"\b(rate|ratio|percent|pct|margin|score|rating|satisfaction|nps|price|average|avg|duration|age|tenure|coverage)\b", re.I)
VALUE_HINT = re.compile(r"(revenue|sales|turnover|gmv|income|profit|loss|earnings|premium|claim|cost|expense|spend|amount|value|balance|totalcharges|total_charges)", re.I)
COUNT_HINT = re.compile(r"(qty|quantity|units|orders|transactions|visits|clicks|views|count|volume)", re.I)




def _has_rate_hint(name: str) -> bool:
    """Match semantic words, not accidental substrings (e.g. 'age' in 'coverage')."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(name))
    normalized = re.sub(r"[^a-z0-9]+", " ", spaced.lower()).strip()
    return bool(RATE_HINT.search(normalized))

def _is_identifier(name: str) -> bool:
    n = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
    compact = n.replace(" ", "")
    return bool(ID_HINT.search(n)) or compact.endswith(("customerid", "userid", "accountid", "transactionid", "orderid")) or compact in {"id", "uuid", "guid", "index", "rownumber", "rownumber"}


def _is_binary(series: pd.Series) -> bool:
    values = series.dropna().unique()
    return len(values) <= 2 and len(values) > 0


def _label(value, column: str | None = None) -> str:
    if pd.isna(value):
        return "(Not recorded)"
    normalized_column = re.sub(r"[^a-z0-9]+", "", str(column or "").lower())
    if normalized_column in {"seniorcitizen", "isseniorcitizen", "seniorflag"}:
        try:
            numeric_value = float(value)
            if numeric_value in (0.0, 1.0):
                return "Senior citizen" if numeric_value == 1.0 else "Non-senior citizen"
        except (TypeError, ValueError):
            pass
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _group_phrase(group: str, dimension: str) -> str:
    """Name a segment unambiguously: 'Yes' alone means nothing, 'MultipleLines = Yes' does."""
    group, dimension = str(group), str(dimension)
    norm = lambda text: re.sub(r"[^a-z0-9]+", "", text.lower())
    if group.strip().lower() in {"yes", "no", "true", "false", "none", "other", "n/a"} or len(norm(group)) <= 2:
        return f"{dimension} = {group}"
    if norm(dimension) and norm(dimension) in norm(group):
        return group
    return f"{group} ({dimension})"


def _fmt(value: float) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def calculate_financial_metrics(frame: pd.DataFrame) -> dict | None:
    """Calculate financial totals from every row in the supplied frame.

    Exact duplicate rows are intentionally retained: a repeated transaction row
    may be legitimate, and duplicate removal must be an explicit Prepare action.
    This helper is shared by dataset insights and filtered dashboard queries so
    both views use the same revenue, profit and weighted-margin definitions.
    """
    def semantic_column(patterns):
        for col in frame.columns:
            compact = re.sub(r"[^a-z0-9]+", "", col.lower())
            if any(re.fullmatch(pattern, compact) for pattern in patterns):
                return col
        return None

    revenue_col = semantic_column([r"(net)?revenue(inr|usd|eur|gbp)?", r"(net)?sales(inr|usd|eur|gbp)?", r"gmv"])
    profit_col = semantic_column([r"(gross|net)?profit(inr|usd|eur|gbp)?", r"earnings(inr|usd|eur|gbp)?"])
    cost_col = semantic_column([r"(total)?cost(inr|usd|eur|gbp)?", r"cogs(inr|usd|eur|gbp)?"])
    quantity_col = semantic_column([r"quantity", r"qty", r"units"])
    unit_cost_col = semantic_column([r"unitcost(inr|usd|eur|gbp)?", r"costperunit(inr|usd|eur|gbp)?"])
    financial_mode = bool(revenue_col and (profit_col or cost_col or (quantity_col and unit_cost_col)))
    if not financial_mode:
        return None

    raw_revenue = pd.to_numeric(frame[revenue_col], errors="coerce")
    cost_mismatches = 0
    calculated_profit = None
    if quantity_col and unit_cost_col:
        quantity_values = pd.to_numeric(frame[quantity_col], errors="coerce")
        unit_cost_values = pd.to_numeric(frame[unit_cost_col], errors="coerce")
        expected_cost = quantity_values * unit_cost_values
        calculated_profit = raw_revenue - expected_cost
        if cost_col:
            recorded_cost = pd.to_numeric(frame[cost_col], errors="coerce")
            tolerance = expected_cost.abs().clip(lower=1) * 0.005
            cost_mismatches = int(((recorded_cost - expected_cost).abs() > tolerance).fillna(False).sum())
    else:
        quantity_values = pd.to_numeric(frame[quantity_col], errors="coerce") if quantity_col else None

    # A source-provided profit measure is authoritative for reported financial
    # performance. Formula-derived profit remains available as a reconciliation
    # comparison and must never silently replace the source measure.
    if profit_col:
        raw_profit = pd.to_numeric(frame[profit_col], errors="coerce")
        formula = f"reported field {profit_col}"
        profit_method = "reported"
    elif calculated_profit is not None:
        raw_profit = calculated_profit
        formula = f"{revenue_col} − ({quantity_col} × {unit_cost_col})"
        profit_method = "calculated"
    else:
        raw_cost = pd.to_numeric(frame[cost_col], errors="coerce")
        raw_profit = raw_revenue - raw_cost
        formula = f"{revenue_col} − {cost_col}"
        profit_method = "calculated"
        quantity_values = pd.to_numeric(frame[quantity_col], errors="coerce") if quantity_col else None

    valid = raw_revenue.notna() & raw_profit.notna()
    revenue_values = raw_revenue.where(valid)
    profit_values = raw_profit.where(valid)
    records_total = int(valid.sum())
    revenue_total = float(revenue_values.sum())
    profit_total = float(profit_values.sum())
    margin_total = profit_total / revenue_total * 100 if revenue_total else 0.0
    units_values = quantity_values if quantity_col else None

    return {
        "revenue_column": revenue_col,
        "profit_column": profit_col,
        "cost_column": cost_col,
        "quantity_column": quantity_col,
        "unit_cost_column": unit_cost_col,
        "revenue_values": revenue_values,
        "profit_values": profit_values,
        "calculated_profit_total": float(calculated_profit.where(valid).sum()) if calculated_profit is not None else None,
        "calculated_profit_values": calculated_profit.where(valid) if calculated_profit is not None else None,
        "valid_mask": valid,
        "records_total": records_total,
        "invalid_records": int(len(frame) - records_total),
        "revenue_total": revenue_total,
        "profit_total": profit_total,
        "margin_pct": margin_total,
        "formula": formula,
        "profit_method": profit_method,
        "cost_mismatches": cost_mismatches,
        "units_values": units_values,
        "units_total": float(units_values.sum()) if units_values is not None else None,
        "units_valid_records": int(units_values.notna().sum()) if units_values is not None else 0,
        "units_missing": int(units_values.isna().sum()) if units_values is not None else 0,
    }


def build_analyst_insights(*, frame, schema, numeric_summary, category_summary, segment_analysis, time_series, correlations, rows):
    kinds = {c["name"]: c.get("kind") for c in schema}
    numeric = [c for c, k in kinds.items() if k == "numeric" and not _is_identifier(c)]
    categorical = [c for c, k in kinds.items() if k in {"categorical", "boolean", "text"} and frame[c].nunique(dropna=True) > 1]
    # Numeric flags with two values are dimensions, not additive KPI measures.
    dimensions = [c for c in categorical if not _is_identifier(c) and frame[c].nunique(dropna=True) <= 30]
    for col in numeric:
        if _is_binary(frame[col]) and frame[col].nunique(dropna=True) <= 2:
            dimensions.append(col)
    dimensions = list(dict.fromkeys(dimensions))

    stats = {item["column"]: item for item in numeric_summary}
    metric_candidates = []
    for position, col in enumerate(numeric):
        values = frame[col].dropna()
        if len(values) < 2 or values.nunique(dropna=True) <= 1 or (_is_binary(values) and set(values.unique()).issubset({0, 1, False, True})):
            continue
        rate_like = _has_rate_hint(col)
        value_like = bool(VALUE_HINT.search(col))
        count_like = bool(COUNT_HINT.search(col))
        aggregation = "sum" if (value_like or count_like) and not rate_like else "mean"
        # Rate/average semantics override generic "amount" suffixes. For
        # example CoverageAmount is a per-policy coverage level, not a value
        # that should be summed or selected ahead of PremiumAmount/ClaimAmount.
        score = (8 if value_like and not rate_like else 0) + (5 if count_like and not rate_like else 0) + (3 if rate_like else 0) + (2 if col.lower() in {"amount", "revenue", "sales", "profit"} and not rate_like else 0)
        stat = stats.get(col) or {
            "column": col, "count": int(values.count()), "missing": int(frame[col].isna().sum()),
            "sum": float(values.sum()), "mean": float(values.mean()), "median": float(values.median()),
            "min": float(values.min()), "max": float(values.max()),
        }
        metric_candidates.append({**stat, "suggested_aggregation": aggregation, "semantic_score": score, "position": position})
    metric_candidates.sort(key=lambda x: (-x["semantic_score"], x["position"]))
    for item in metric_candidates:
        item.pop("position", None)

    kpis = [{"id": f"kpi-{m['column']}", "label": ("Total " if m["suggested_aggregation"] == "sum" else "Average ") + m["column"],
             "column": m["column"], "aggregation": m["suggested_aggregation"],
             "value": m["sum"] if m["suggested_aggregation"] == "sum" else m["mean"],
             "valid_records": m["count"], "missing": m["missing"]}
            for m in metric_candidates[:4]]
    if rows:
        kpis.insert(0, {"id": "kpi-records", "label": "Records analysed", "column": None, "aggregation": "count", "value": int(rows), "valid_records": int(rows), "missing": 0})
    kpis = kpis[:5]


    business_insights, recommendations, suggested_visuals = [], [], []

    # Transactional datasets need financial analysis, not arbitrary averages of
    # currency columns across every dimension. The same helper is used by
    # filtered dashboard queries; source rows are never deduplicated implicitly.
    financial_metrics = calculate_financial_metrics(frame)
    financial_mode = financial_metrics is not None
    financial_frame = frame
    cost_mismatches = financial_metrics["cost_mismatches"] if financial_mode else 0

    if financial_mode:
        # The headline trend/segment defaults must follow the same financial
        # semantics as the KPI cards. Otherwise a schema-order currency field
        # (for example unit_cost_inr) can displace revenue as the main story.
        financial_priority = {
            financial_metrics.get("revenue_column"): 0,
            financial_metrics.get("profit_column"): 1,
            financial_metrics.get("cost_column"): 2,
            financial_metrics.get("quantity_column"): 3,
            financial_metrics.get("unit_cost_column"): 4,
        }
        metric_candidates.sort(key=lambda item: (
            financial_priority.get(item.get("column"), 10),
            -int(item.get("semantic_score", 0)),
            str(item.get("column", "")).lower(),
        ))

    if financial_mode:
        revenue_col = financial_metrics["revenue_column"]
        profit_col = financial_metrics["profit_column"]
        cost_col = financial_metrics["cost_column"]
        quantity_col = financial_metrics["quantity_column"]
        unit_cost_col = financial_metrics["unit_cost_column"]
        revenue_values = financial_metrics["revenue_values"]
        profit_values = financial_metrics["profit_values"]
        valid = financial_metrics["valid_mask"]
        revenue_total = financial_metrics["revenue_total"]
        profit_total = financial_metrics["profit_total"]
        margin_total = financial_metrics["margin_pct"]
        records_total = financial_metrics["records_total"]

        # Use source-reported profit when present; expose formula-derived profit
        # separately as a reconciliation check rather than silently substituting it.
        kpis = [
            {"id": "kpi-records", "label": "Records analysed", "column": None,
             "aggregation": "count", "value": records_total, "valid_records": records_total, "missing": financial_metrics["invalid_records"]},
            {"id": "kpi-revenue", "label": "Total revenue", "column": revenue_col,
             "aggregation": "sum", "value": round(revenue_total, 2), "valid_records": records_total, "missing": financial_metrics["invalid_records"]},
            {"id": "kpi-profit", "label": "Calculated profit" if financial_metrics["profit_method"] == "calculated" else "Reported profit", "column": None,
             "aggregation": "sum", "value": round(profit_total, 2), "valid_records": records_total,
             "missing": financial_metrics["invalid_records"], "formula": financial_metrics["formula"]},
            {"id": "kpi-margin", "label": "Profit margin", "column": None,
             "aggregation": "rate", "value": round(margin_total, 2), "valid_records": records_total, "missing": 0},
        ]
        if financial_metrics.get("calculated_profit_total") is not None and financial_metrics["profit_method"] == "reported":
            kpis.append({"id": "kpi-calculated-profit", "label": "Calculated profit (unit cost formula)", "column": None,
                         "aggregation": "sum", "value": round(financial_metrics["calculated_profit_total"], 2),
                         "valid_records": records_total, "missing": financial_metrics["invalid_records"],
                         "formula": f"{revenue_col} − ({quantity_col} × {unit_cost_col})"})
        if quantity_col:
            units = financial_metrics["units_values"]
            kpis.append({"id": "kpi-units", "label": "Units sold", "column": quantity_col,
                         "aggregation": "sum", "value": round(float(financial_metrics["units_total"] or 0), 2),
                         "valid_records": financial_metrics["units_valid_records"], "missing": financial_metrics["units_missing"]})

        profit_descriptor = "calculated" if financial_metrics["profit_method"] == "calculated" else "reported"
        profit_explanation = (
            f"Profit is calculated using {financial_metrics['formula']}."
            if financial_metrics["profit_method"] == "calculated"
            else f"Profit uses the source field {profit_col}; verify its definition before comparing it with other datasets."
        )
        business_insights.append({
            "id": "financial-overview", "type": "financial_overview",
            "title": f"Sales generated a {margin_total:.1f}% {profit_descriptor} profit margin",
            "evidence": f"{records_total:,} records with valid financial inputs generated {_fmt(revenue_total)} revenue and {_fmt(profit_total)} {profit_descriptor} profit; weighted margin: {margin_total:.1f}%.",
            "impact": f"This is the overall performance baseline. {profit_explanation}",
            "action": "Use this weighted margin as the baseline for product, category and channel decisions.",
            "severity": "info", "measure": revenue_col, "margin_pct": round(margin_total, 2),
            "revenue_total": round(revenue_total, 2), "profit_total": round(profit_total, 2),
            "profit_formula": financial_metrics["formula"]
        })

        # Ensure the dashboard scorecard has financial segment groups even
        # when the generic precomputed segment list was limited to the first
        # three schema-order numeric columns. Include revenue and reported
        # profit using the same valid-row mask as the executive KPIs.
        for dimension in dimensions:
            if not re.search(r"product|category|channel|region|segment|customer|store|branch|state|territory", dimension, re.I) or _is_identifier(dimension):
                continue
            grouped_segment = financial_frame.assign(
                _metric_revenue=revenue_values,
                _metric_profit=profit_values,
                _group=financial_frame[dimension].map(_label),
            )
            grouped_segment = grouped_segment[grouped_segment["_metric_revenue"].notna() & grouped_segment["_metric_profit"].notna()]
            for measure_name, metric_column in ((revenue_col, "_metric_revenue"), (profit_col, "_metric_profit")):
                if not measure_name:
                    continue
                grouped = grouped_segment.groupby("_group", dropna=False)[metric_column].agg(["count", "sum", "mean"]).reset_index()
                minimum = max(5, int(records_total * 0.03))
                grouped = grouped[grouped["count"] >= minimum]
                if len(grouped) < 2:
                    continue
                segment_key = (dimension, measure_name)
                if not any(item.get("category") == dimension and item.get("measure") == measure_name for item in segment_analysis):
                    segment_analysis.append({
                        "category": dimension,
                        "measure": measure_name,
                        "groups": [{
                            "value": str(row["_group"]),
                            "count": int(row["count"]),
                            "sum": float(row["sum"]),
                            "mean": float(row["mean"]),
                        } for _, row in grouped.iterrows()],
                    })

        # Prefer commercial dimensions. Summaries use sums and weighted margin,
        # never averages of currency columns or unweighted average margins.
        commercial_dims = [c for c in dimensions if re.search(
            r"product|category|channel|region|segment|customer|store|branch|state|territory",
            c, re.I) and not _is_identifier(c)]
        commercial_dims.sort(key=lambda c: 0 if "category" in c.lower() else 1 if "product" in c.lower() else 2 if "channel" in c.lower() else 3)
        for dimension in commercial_dims:
            grouped_frame = financial_frame.assign(
                _rev=revenue_values, _profit=profit_values, _group=financial_frame[dimension].map(_label))
            grouped = grouped_frame.groupby("_group", dropna=False).agg(
                records=("_rev", "count"), revenue=("_rev", "sum"), profit=("_profit", "sum")
            ).reset_index()
            grouped = grouped[grouped["records"] >= max(5, int(records_total * 0.03))]
            if len(grouped) < 2:
                continue
            grouped["margin"] = grouped["profit"] / grouped["revenue"].replace(0, pd.NA) * 100
            grouped["share"] = grouped["revenue"] / revenue_total * 100 if revenue_total else 0

            if "category" in dimension.lower():
                chart_groups = grouped.sort_values("revenue", ascending=False)
                suggested_visuals.append({
                    "id": f"financial-revenue-by-{dimension}", "title": f"Revenue contribution by {dimension}",
                    "reason": "Compares total revenue and share of revenue across categories.",
                    "spec": {"type": "bar", "x": dimension, "metric": "sum", "y": revenue_col},
                    "data": {"labels": [str(v) for v in chart_groups["_group"].tolist()],
                             "datasets": [{"label": "Revenue", "data": [round(float(v), 2) for v in chart_groups["revenue"].tolist()]}],
                             "meta": {"x": dimension, "measure": revenue_col, "aggregation": "sum",
                                      "group_counts": [int(v) for v in chart_groups["records"].tolist()],
                                      "revenue_share_pct": [round(float(v), 2) for v in chart_groups["share"].tolist()]}}
                })
                lead = grouped.sort_values("revenue", ascending=False).iloc[0]
                if float(lead["share"]) >= 20:
                    business_insights.append({
                        "id": "financial-category-mix", "type": "revenue_contribution",
                        "title": f"{lead['_group']} contributes {float(lead['share']):.1f}% of revenue",
                        "evidence": f"{lead['_group']}: {_fmt(float(lead['revenue']))} revenue across {int(lead['records']):,} records ({float(lead['share']):.1f}% of total), with a {float(lead['margin']):.1f}% {profit_descriptor} margin.",
                        "impact": "This category has a material influence on total sales and profitability.",
                        "action": f"Protect availability and monitor the cost and pricing drivers for {lead['_group']}.",
                        "severity": "info", "dimension": dimension, "revenue_share_pct": round(float(lead["share"]), 2)
                    })
            material = grouped[grouped["share"] >= 8].sort_values("margin")
            if not material.empty and not any(x.get("dimension") == dimension and x.get("type") == "margin_opportunity" for x in business_insights):
                low = material.iloc[0]
                gap = margin_total - float(low["margin"])
                if gap >= 3:
                    business_insights.append({
                        "id": f"financial-margin-{dimension}", "type": "margin_opportunity",
                        "title": f"{low['_group']} has a {float(low['margin']):.1f}% margin on {float(low['share']):.1f}% of revenue",
                        "evidence": f"{low['_group']}: {_fmt(float(low['revenue']))} revenue across {int(low['records']):,} records; margin {float(low['margin']):.1f}% versus {margin_total:.1f}% overall ({gap:.1f} percentage points lower).",
                        "impact": "A margin gap in a material revenue segment can affect total profitability.",
                        "action": f"Review unit costs, discounting and pricing for {low['_group']} before changing its sales mix.",
                        "severity": "medium", "dimension": dimension, "gap_pp": round(gap, 2),
                        "revenue_share_pct": round(float(low["share"]), 2)
                    })
            if "channel" in dimension.lower():
                lead = grouped.sort_values("revenue", ascending=False).iloc[0]
                business_insights.append({
                    "id": "financial-channel-mix", "type": "channel_mix",
                    "title": f"{lead['_group']} is the largest revenue channel",
                    "evidence": f"{lead['_group']} contributes {_fmt(float(lead['revenue']))} ({float(lead['share']):.1f}% of revenue) across {int(lead['records']):,} records, at a {float(lead['margin']):.1f}% {profit_descriptor} margin.",
                    "impact": "The largest channel is a major source of revenue exposure; monitor its margin alongside its sales share.",
                    "action": f"Track revenue and margin together for {lead['_group']}; compare acquisition or servicing costs if available.",
                    "severity": "info", "dimension": dimension, "revenue_share_pct": round(float(lead["share"]), 2)
                })
            if len(business_insights) >= 6:
                break

        # Compare the latest month with the previous month on revenue, profit
        # and weighted margin rather than emitting an isolated quantity change.
        date_col = next((c["name"] for c in schema if c.get("kind") == "datetime"), None)
        if date_col:
            dated = financial_frame[[date_col]].copy()
            dated["_revenue"] = revenue_values
            dated["_profit"] = profit_values
            dated["_period"] = pd.to_datetime(dated[date_col], errors="coerce").dt.to_period("M")
            monthly = dated.dropna(subset=["_period"]).groupby("_period").agg(
                records=("_revenue", "count"), revenue=("_revenue", "sum"), profit=("_profit", "sum")
            ).sort_index()
            if len(monthly) >= 2:
                prior, latest = monthly.iloc[-2], monthly.iloc[-1]
                if float(prior["revenue"]) > 0:
                    rev_change = (float(latest["revenue"]) - float(prior["revenue"])) / float(prior["revenue"]) * 100
                    prior_margin = float(prior["profit"]) / float(prior["revenue"]) * 100
                    latest_margin = float(latest["profit"]) / float(latest["revenue"]) * 100 if latest["revenue"] else 0
                    suggested_visuals.append({
                        "id": "financial-monthly-revenue", "title": f"Monthly revenue and {profit_descriptor} profit",
                        "reason": "Shows monthly revenue and calculated profit over the available reporting period.",
                        "spec": {"type": "line", "x": "period", "y": revenue_col},
                        "data": {"labels": [str(v) for v in monthly.index.tolist()],
                                 "datasets": [
                                     {"label": "Revenue", "data": [round(float(v), 2) for v in monthly["revenue"].tolist()]},
                                     {"label": f"{profit_descriptor.title()} profit", "data": [round(float(v), 2) for v in monthly["profit"].tolist()]}
                                 ],
                                 "meta": {"aggregation": "sum", "measure": revenue_col,
                                          "record_counts": [int(v) for v in monthly["records"].tolist()]}}
                    })
                    if abs(rev_change) >= 8:
                        business_insights.append({
                            "id": "financial-monthly-change", "type": "financial_period_change",
                            "title": f"Revenue changed {rev_change:+.1f}% in the latest month",
                            "evidence": f"{str(monthly.index[-1])}: {_fmt(float(latest['revenue']))} revenue and {_fmt(float(latest['profit']))} {profit_descriptor} profit across {int(latest['records']):,} records; prior month {str(monthly.index[-2])}: {_fmt(float(prior['revenue']))} revenue and {_fmt(float(prior['profit']))} profit. Margin moved from {prior_margin:.1f}% to {latest_margin:.1f}%.",
                            "impact": "The change in revenue and margin shows whether sales growth translated into stronger profitability.",
                            "action": "Break down the latest month's revenue and margin by product and channel to identify the segments contributing to the movement.",
                            "severity": "medium", "change_pct": round(rev_change, 2),
                            "margin_change_pp": round(latest_margin - prior_margin, 2)
                        })

        # Build recommendations from the actual material findings instead of
        # returning one generic finance action for every transactional dataset.
        for finding in business_insights:
            if finding.get("type") == "margin_opportunity":
                recommendations.append({
                    "id": f"action-{finding['id']}",
                    "title": f"Investigate the margin gap in {finding.get('title', 'this segment').split(' has ')[0]}",
                    "action": finding.get("action") or "Review the segment's pricing, discounting and cost drivers.",
                    "priority": "high" if float(finding.get("revenue_share_pct", 0)) >= 20 else "medium",
                })
            elif finding.get("type") == "revenue_contribution":
                recommendations.append({
                    "id": f"action-{finding['id']}",
                    "title": f"Monitor the contribution from {finding.get('title', 'the leading category').split(' contributes ')[0]}",
                    "action": finding.get("action") or "Monitor revenue share and reported margin together.",
                    "priority": "medium",
                })
            elif finding.get("type") == "channel_mix":
                recommendations.append({
                    "id": f"action-{finding['id']}",
                    "title": "Monitor channel revenue and margin together",
                    "action": finding.get("action") or "Compare channel contribution with its reported margin and servicing costs.",
                    "priority": "medium",
                })
            elif finding.get("type") == "financial_period_change":
                recommendations.append({
                    "id": f"action-{finding['id']}",
                    "title": "Investigate the latest revenue movement",
                    "action": finding.get("action") or "Compare the latest period with record volume, margin and segment mix.",
                    "priority": "medium",
                })
        recommendations.append({
            "id": "financial-review", "title": "Protect profit while growing sales",
            "action": "Prioritise high-revenue segments with below-baseline margins. Review pricing, discounting and unit costs before changing the sales mix.",
            "priority": "medium"
        })

    used = set()

    # Detect outcome-like fields. Binary fields can support a rate only when their
    # positive/negative meaning is recognisable; multi-class statuses are reported
    # as distributions without inventing a favourable/adverse polarity.
    outcome_cols = [c for c in dimensions if OUTCOME_HINT.search(c)]
    binary_outcome_cols = []
    for outcome in outcome_cols[:3]:
        vals = frame[outcome].dropna().unique().tolist()
        if len(vals) > 2:
            counts = frame[outcome].astype("string").fillna("(Not recorded)").value_counts()
            valid_count = int(frame[outcome].notna().sum())
            if valid_count and len(counts) >= 3:
                labels = [str(v) for v in counts.index.tolist()[:8]]
                values = [int(v) for v in counts.iloc[:8].tolist()]
                shares = [round(v / valid_count * 100, 1) for v in values]
                leading = counts.index[0]
                business_insights.append({
                    "id": f"categorical-outcome-mix-{outcome}",
                    "type": "categorical_outcome_mix",
                    "title": f"{outcome} is led by {leading}",
                    "evidence": "; ".join(f"{label}: {count:,} ({share:.1f}%)" for label, count, share in zip(labels, values, shares)) + f". {valid_count:,} records have a recorded {outcome}.",
                    "impact": f"The {outcome} mix describes the current portfolio of outcomes; category labels alone do not establish whether one status is desirable.",
                    "action": f"Review the {outcome} distribution with the business definition and compare status mix across relevant policy or customer segments.",
                    "severity": "info", "dimension": outcome, "measure": outcome,
                })
                suggested_visuals.append({
                    "id": f"visual-outcome-mix-{outcome}",
                    "title": f"{outcome} distribution",
                    "reason": f"Shows counts and shares for each recorded {outcome}; missing outcomes are excluded.",
                    "spec": {"type": "bar", "x": outcome, "metric": "outcome_count"},
                    "data": {"labels": labels, "datasets": [{"label": "Records", "data": values}],
                             "meta": {"measure": outcome, "valid_records": valid_count,
                                      "missing_records": int(frame[outcome].isna().sum()),
                                      "shares_pct": shares, "aggregation": "count"}},
                })
                recommendations.append({
                    "id": f"review-outcome-mix-{outcome}",
                    "title": f"Review the {outcome} mix by business segment",
                    "action": f"Compare {outcome} counts and rates across relevant policy, product or customer segments. Confirm the meaning and desired direction of each status before treating any category as good or bad.",
                    "priority": "medium",
                })
            continue
        if len(vals) != 2:
            continue
        binary_outcome_cols.append(outcome)
        direction = "adverse" if ADVERSE_OUTCOME_HINT.search(outcome) else "favourable" if FAVOURABLE_OUTCOME_HINT.search(outcome) else "unknown"
        adverse_labels = {"churn", "churned", "returned", "fraud", "late", "delay", "delayed", "cancelled", "canceled", "default", "failed", "failure", "complaint", "loss", "defect", "incident"}
        favourable_labels = {"converted", "approved", "success", "satisfied", "retained", "renewed"}
        neutral_event_labels = {"yes", "true", "1"}
        observed_labels = {_label(v).strip().lower() for v in vals}
        if direction == "unknown" and observed_labels & adverse_labels and observed_labels & favourable_labels:
            # A generic status field containing both a favourable and adverse event
            # has no declared polarity; choosing either would manufacture a rate.
            continue
        recognised = adverse_labels if direction == "adverse" else favourable_labels if direction == "favourable" else adverse_labels | favourable_labels
        positive = next((v for v in vals if _label(v).strip().lower() in recognised | neutral_event_labels), None)
        if positive is None:
            # A known negative label does not make its arbitrary counterpart positive.
            # Require an explicitly recognised event label before calculating an outcome rate.
            continue
        valid_outcome = frame[outcome].notna()
        outcome_mask = frame[outcome].eq(positive) & valid_outcome
        valid_count = int(valid_outcome.sum())
        overall = float(outcome_mask.sum() / valid_count * 100) if valid_count else None
        if overall is None:
            continue
        kpis.append({"id": f"kpi-rate-{outcome}", "label": f"{outcome} rate", "column": outcome,
                     "aggregation": "rate", "value": round(overall, 2),
                     "valid_records": valid_count, "missing": int(frame[outcome].isna().sum())})
        if direction == "adverse":
            overview_impact = f"This is the baseline adverse {outcome} rate; higher segment rates warrant investigation."
            overview_action = f"Use the {overall:.1f}% baseline to identify segments with materially higher adverse {outcome} rates."
        elif direction == "favourable":
            overview_impact = f"This is the baseline favourable {outcome} rate; higher segment rates indicate stronger observed results."
            overview_action = f"Compare segments with this {overall:.1f}% baseline and learn from groups with stronger {outcome} rates."
        else:
            overview_impact = f"This establishes the observed {outcome} baseline, but the field name does not establish whether a higher rate is desirable."
            overview_action = f"Confirm what a positive {outcome} represents before prioritising groups with higher rates."
        business_insights.append({"id": f"outcome-overall-{outcome}", "type": "outcome_overview",
            "title": f"Overall {outcome} rate", "evidence": f"{int(outcome_mask.sum()):,} of {valid_count:,} records with a recorded {outcome} ({overall:.1f}%) are marked {positive}.",
            "impact": overview_impact, "action": overview_action,
            "severity": "high" if direction == "adverse" and overall >= 25 else "positive" if direction == "favourable" and overall >= 50 else "info", "measure": outcome, "rate_pct": round(overall, 2), "outcome_direction": direction})
        other_count = valid_count - int(outcome_mask.sum())
        other_values = [v for v in vals if v != positive]
        other_label = _label(other_values[0], outcome) if len(other_values) == 1 else "Other outcome"
        suggested_visuals.append({
            "id": f"visual-outcome-overall-{outcome}",
            "title": f"{outcome} outcome breakdown",
            "reason": f"Shows the recorded {outcome} outcome counts; {int(frame[outcome].isna().sum()):,} missing outcomes are excluded.",
            "spec": {"type": "bar", "x": outcome, "metric": "outcome_count"},
            "data": {
                "labels": [str(positive), other_label],
                "datasets": [{"label": "Records", "data": [int(outcome_mask.sum()), int(other_count)]}],
                "meta": {"measure": outcome, "positive_label": str(positive), "valid_records": valid_count,
                         "missing_records": int(frame[outcome].isna().sum()), "aggregation": "count"}
            }
        })
        for dimension in dimensions:
            if dimension == outcome:
                continue
            grouped_frame = frame.assign(_group=frame[dimension].map(lambda value: _label(value, dimension)), _positive=outcome_mask.astype(float).where(valid_outcome))
            grouped = grouped_frame.groupby("_group", dropna=False)["_positive"].agg(["count", "mean"]).reset_index()
            minimum_group = max(3, int(len(frame) * 0.01)) if len(frame) < 30 else max(10, int(len(frame) * 0.01))
            grouped = grouped[grouped["count"] >= minimum_group]
            if len(grouped) < 2:
                continue
            grouped = grouped.sort_values("mean", ascending=False)
            high, low = grouped.iloc[0], grouped.iloc[-1]
            gap = (float(high["mean"]) - float(low["mean"])) * 100
            if gap < 5 or high["_group"] == low["_group"]:
                continue
            key = (outcome, dimension)
            if key in used:
                continue
            used.add(key)
            high_rate, low_rate = float(high["mean"]) * 100, float(low["mean"]) * 100
            high_name, low_name = _group_phrase(high["_group"], dimension), _group_phrase(low["_group"], dimension)
            title = (f"{outcome} risk is elevated for {high_name}" if direction == "adverse"
                     else f"{outcome} performance is strongest for {high_name}" if direction == "favourable"
                     else f"{outcome} differs across {dimension}")
            if direction == "adverse":
                impact = f"The {high_name} group has a {gap:.1f}-percentage-point higher observed adverse {outcome} rate than {low_name}. This is an association, not proof of cause."
                action = f"Investigate the {high_name} segment's experience and compare relevant drivers before testing a targeted intervention."
                severity = "high" if gap >= 15 else "medium"
            elif direction == "favourable":
                impact = f"The {high_name} group has a {gap:.1f}-percentage-point higher observed favourable {outcome} rate than {low_name}. This is an association, not proof of cause."
                action = f"Understand what contributes to the stronger {high_name} result and test whether those practices can be reproduced."
                severity = "positive"
            else:
                impact = f"The {high_name} group has a {gap:.1f}-percentage-point higher observed {outcome} rate than {low_name}; the field name does not establish whether this is desirable."
                action = f"Confirm what a positive {outcome} represents, then investigate differences between {high_name} and {low_name}."
                severity = "info"
            business_insights.append({"id": f"outcome-{outcome}-{dimension}", "type": "outcome_segment",
                "title": title, "evidence": f"{high_name}: {int(round(float(high['mean']) * int(high['count']))):,} of {int(high['count']):,} ({high_rate:.1f}%); {low_name}: {int(round(float(low['mean']) * int(low['count']))):,} of {int(low['count']):,} ({low_rate:.1f}%). Overall: {overall:.1f}%. Gap: {gap:.1f} percentage points.",
                "impact": impact, "action": action, "severity": severity, "dimension": dimension, "measure": outcome,
                "aggregation": "rate", "outcome_direction": direction,
                "high_group": {"value": str(high["_group"]), "count": int(high["count"]), "rate_pct": round(high_rate, 2)},
                "low_group": {"value": str(low["_group"]), "count": int(low["count"]), "rate_pct": round(low_rate, 2)},
                "overall_rate_pct": round(overall, 2), "gap_pp": round(gap, 2)})
            rate_groups = grouped_frame.groupby("_group", dropna=False)["_positive"].agg(["count", "mean"]).reset_index()
            rate_groups = rate_groups[rate_groups["count"] >= minimum_group].sort_values("mean", ascending=False)
            suggested_visuals.append({"id": f"visual-{outcome}-{dimension}", "title": f"{outcome} rate by {dimension}",
                "reason": f"Shows the percentage of records marked {positive}; groups with missing {outcome} values are excluded from each rate.",
                "spec": {"type": "bar", "x": dimension, "metric": "rate"},
                "data": {"labels": [str(v) for v in rate_groups["_group"].tolist()],
                         "datasets": [{"label": f"{outcome} rate (%)", "data": [round(float(v) * 100, 2) for v in rate_groups["mean"].tolist()]}],
                         "meta": {"x": dimension, "measure": outcome, "aggregation": "rate", "denominator": "non-missing outcome records", "group_counts": [int(v) for v in rate_groups["count"].tolist()], "positive_counts": [int(round(float(v) * int(n))) for v, n in zip(rate_groups["mean"].tolist(), rate_groups["count"].tolist())]}}})
        if outcome_cols:
            if direction == "adverse":
                rec_title = f"Investigate high-{outcome}-rate segments"
                rec_action = f"Review the segments with the highest {outcome} rates, validate sample sizes and investigate potential drivers before testing an intervention."
                rec_priority = "high"
            elif direction == "favourable":
                rec_title = f"Learn from high-{outcome}-rate segments"
                rec_action = f"Compare the highest-{outcome}-rate segments and test whether their successful practices can be reproduced."
                rec_priority = "medium"
            else:
                rec_title = f"Validate the meaning of {outcome}"
                rec_action = f"Confirm whether a higher {outcome} rate is desirable before prioritising segments or recommending an intervention."
                rec_priority = "medium"
            recommendations.append({"id": f"action-{outcome}", "title": rec_title,
                "action": rec_action, "priority": rec_priority})

    # Missingness can itself be an important data-quality signal. Report it without
    # assuming it is an error; where possible, show whether it is concentrated in a
    # business status group (for example, claim dates absent for rejected claims).
    minimum_missing = max(10, int(len(frame) * 0.05))
    for column in frame.columns:
        missing_mask = frame[column].isna()
        missing_count = int(missing_mask.sum())
        if missing_count < minimum_missing:
            continue
        missing_pct = missing_count / max(len(frame), 1) * 100
        group_evidence = []
        for dimension in outcome_cols[:3]:
            if dimension == column:
                continue
            grouped_missing = frame.assign(_group=frame[dimension].map(_label), _missing=missing_mask.astype(int)).groupby("_group", dropna=False)["_missing"].agg(["sum", "count"])
            for label, row in grouped_missing.sort_values("sum", ascending=False).head(2).iterrows():
                if int(row["sum"]) > 0:
                    group_pct = float(row["sum"]) / max(int(row["count"]), 1) * 100
                    group_evidence.append(f"{label}: {int(row['sum']):,}/{int(row['count']):,} ({group_pct:.1f}%)")
            if group_evidence:
                break
        evidence = f"{missing_count:,} of {len(frame):,} records ({missing_pct:.1f}%) have no {column}."
        if group_evidence:
            evidence += " Missingness by status: " + "; ".join(group_evidence) + "."
        business_insights.append({
            "id": f"data-integrity-missing-{column}", "type": "data_integrity",
            "title": f"{column} is missing in {missing_count:,} records ({missing_pct:.1f}%)",
            "evidence": evidence,
            "impact": "Missing values can affect completeness and segment comparisons. The pattern may be expected for some business outcomes, so confirm the field's meaning before treating it as an error.",
            "action": f"Confirm when {column} is expected to be populated; document structural missingness separately from records that should contain a value.",
            "severity": "high" if missing_pct >= 20 else "medium",
            "dimension": column, "missing_count": missing_count, "missing_pct": round(missing_pct, 2),
        })
        recommendations.append({
            "id": f"missingness-context-{column}",
            "title": f"Validate when {column} should be recorded",
            "action": f"Compare missing {column} values with outcome or status fields. Separate expected structural blanks from records where the value should have been captured; do not impute until the business rule is confirmed.",
            "priority": "high" if missing_pct >= 20 else "medium",
        })

    # Compare meaningful measures using averages/rates, not raw totals alone. Exclude IDs and binary flags.
    # Numeric comparison visuals can support exploration, but generic metric gaps are not
    # promoted to executive findings when a clear business outcome is available.
    for measure in ([] if financial_mode else numeric):
        if measure not in {m["column"] for m in metric_candidates}:
            continue
        rate_like = _has_rate_hint(measure)
        for dimension in dimensions:
            if dimension in binary_outcome_cols:
                continue
            series = frame.assign(_group=frame[dimension].map(_label)).groupby("_group")[measure].agg(["count", "mean", "sum"]).reset_index()
            minimum_group = max(3, int(len(frame) * 0.01)) if len(frame) < 30 else max(10, int(len(frame) * 0.01))
            series = series[series["count"] >= minimum_group]
            if len(series) < 2:
                continue
            # For comparisons, mean is the fair default; totals are only described as volume when appropriate.
            ranked = series.sort_values("mean", ascending=False)
            high, low = ranked.iloc[0], ranked.iloc[-1]
            if pd.isna(high["mean"]) or pd.isna(low["mean"]):
                continue
            difference = float(high["mean"] - low["mean"])
            baseline = abs(float(low["mean"]))
            # Relative change is unstable around a zero baseline; omit rather than
            # manufacture an enormous percentage from a negligible denominator.
            if baseline < 1e-9 or abs(difference) < 1e-9:
                continue
            relative = abs(difference) / baseline * 100
            if relative < 15:
                continue
            if not binary_outcome_cols:
                title = f"{measure} averages differ across {dimension}"
                business_insights.append({"id": f"measure-{measure}-{dimension}", "type": "segment_comparison",
                    "title": title,
                    "evidence": f"{high['_group']} averages {_fmt(float(high['mean']))} across {int(high['count']):,} records; {low['_group']} averages {_fmt(float(low['mean']))} across {int(low['count']):,} records ({relative:.1f}% difference).",
                    "impact": "Average values help control for unequal group sizes; check the measure definition and distribution before interpreting the gap.",
                    "action": f"Investigate what distinguishes {high['_group']} from {low['_group']} and confirm whether the difference is operationally meaningful.",
                    "severity": "medium", "dimension": dimension, "measure": measure, "aggregation": "mean",
                    "high_group": {"value": str(high["_group"]), "count": int(high["count"]), "mean": float(high["mean"])},
                    "low_group": {"value": str(low["_group"]), "count": int(low["count"]), "mean": float(low["mean"])},
                    "relative_difference_pct": round(relative, 2)})
    
            suggested_visuals.append({"id": f"visual-{measure}-{dimension}", "title": f"Average {measure} by {dimension}",
                "reason": f"Compares average {measure} across groups; use the displayed sample counts when interpreting differences.",
                "spec": {"type": "bar", "x": dimension, "y": measure, "agg": "mean", "top_n": 50},
                "data": {"labels": [str(v) for v in ranked["_group"].tolist()],
                         "datasets": [{"label": f"Average {measure}", "data": [round(float(v), 2) for v in ranked["mean"].tolist()]}],
                         "meta": {"x": dimension, "measure": measure, "aggregation": "mean",
                                  "group_counts": [int(v) for v in ranked["count"].tolist()]}}})

    for series in ([] if financial_mode else time_series):
        periods = series.get("periods", [])
        if len(periods) < 3:
            continue
        measure = series["measure"]
        measure_metric = next((item for item in metric_candidates if item["column"] == measure), None)
        aggregation = measure_metric["suggested_aggregation"] if measure_metric else ("mean" if _has_rate_hint(measure) else "sum")
        vals = [p["mean"] if aggregation == "mean" else p["sum"] for p in periods]
        valid = [(p, v) for p, v in zip(periods, vals) if v is not None and pd.notna(v) and int(p.get("count", 0)) > 0]
        if len(valid) < 3:
            continue
        prior, current = valid[-2], valid[-1]
        before, after = float(prior[1]), float(current[1])
        if before == 0:
            continue
        change = (after - before) / abs(before) * 100
        prior_count = int(prior[0].get("count", 0))
        current_count = int(current[0].get("count", 0))
        count_change = ((current_count - prior_count) / prior_count * 100) if prior_count else None
        prior_mean = prior[0].get("mean")
        current_mean = current[0].get("mean")
        mean_change = None
        if prior_mean is not None and current_mean is not None and abs(float(prior_mean)) > 1e-12:
            mean_change = (float(current_mean) - float(prior_mean)) / abs(float(prior_mean)) * 100
        partial_note = ""
        observed_days = days_in_current = None
        start_date = current[0].get("start_date")
        end_date = current[0].get("end_date")
        if end_date:
            try:
                end = pd.Timestamp(end_date)
                start = pd.Timestamp(start_date) if start_date else end
                days_in_month = int(end.days_in_month)
                if start.day > 1 or end.day < days_in_month:
                    observed_days, days_in_current = (end - start).days + 1, days_in_month
                    partial_note = f" The latest period is partial: observed dates run from {start.date().isoformat()} to {end.date().isoformat()} ({(end - start).days + 1} calendar days of {days_in_month})."
            except (TypeError, ValueError):
                partial_note = ""
        if abs(change) >= 10:
            evidence = f"{current[0]['period']}: {_fmt(after)} versus {_fmt(before)} in {prior[0]['period']} ({change:+.1f}%)."
            if prior_count and current_count:
                evidence += f" Record volume changed from {prior_count:,} to {current_count:,} ({count_change:+.1f}%)."
            if mean_change is not None and aggregation == "sum":
                evidence += f" Average {measure} per record changed from {_fmt(float(prior_mean))} to {_fmt(float(current_mean))} ({mean_change:+.1f}%)."
            evidence += partial_note
            pace_change = None
            if partial_note and aggregation == "sum" and observed_days:
                # A part-month total cannot be compared with a full month; compare the per-day pace instead.
                prior_end = prior[0].get("end_date")
                prior_days = int(pd.Timestamp(prior_end).days_in_month) if prior_end else 30
                pace_now, pace_before = after / observed_days, before / max(prior_days, 1)
                if abs(pace_before) > 1e-12:
                    pace_change = (pace_now - pace_before) / abs(pace_before) * 100
                    evidence += (f" Per observed day, {measure} ran at {_fmt(pace_now)} in {current[0]['period']} versus {_fmt(pace_before)} in {prior[0]['period']} "
                                 f"({pace_change:+.1f}%), which is the like-for-like comparison.")
            if aggregation == "sum" and count_change is not None and abs(count_change) >= 10 and mean_change is not None and abs(mean_change) < 5:
                impact = "The total movement is largely consistent with a change in record volume; the average value per record is comparatively stable. Check period completeness before interpreting it as a change in underlying performance."
                action = f"Compare a full-period equivalent and review the {current[0]['period']} record volume before attributing the total movement to business performance."
            else:
                impact = "A period-to-period movement is a signal to investigate; compare record volume, average value and period completeness before calling it growth or decline."
                action = f"Break down {measure} in {current[0]['period']} by relevant segments and compare both totals and per-record averages."
            volume_led = (aggregation == "sum" and count_change is not None and abs(count_change) >= 10
                          and mean_change is not None and abs(mean_change) < 5)
            change_word = "rose" if change >= 0 else "fell"
            title = f"Total {measure} {change_word} {abs(change):.1f}%"
            if volume_led:
                title += " as record volume shifted"
            if partial_note:
                if pace_change is not None:
                    title = (f"{measure} in {current[0]['period']}: raw total {change_word} {abs(change):.1f}%, but only {observed_days} of {days_in_current} days observed; "
                             f"per-day pace {'up' if pace_change >= 0 else 'down'} {abs(pace_change):.1f}%")
                    if volume_led:
                        title += " as record volume shifted"
                title += " (partial period)"
                impact = ("The raw total compares a partial period with a full one, so most of the gap is missing days rather than performance. "
                          + (f"On a per-day basis the movement is {pace_change:+.1f}%. " if pace_change is not None else "") + "Confirm with a full period before acting.")
            business_insights.append({"id": f"period-{measure}-{series['date_column']}", "type": "period_change",
                "title": title,
                "evidence": evidence,
                "impact": impact,
                "action": action,
                "severity": "low" if (partial_note and pace_change is not None and abs(pace_change) < 10) else "medium", "measure": measure, "aggregation": aggregation, "change_pct": round(change, 2),
                "pace_change_pct": round(pace_change, 2) if pace_change is not None else None,
                "record_count_change_pct": round(count_change, 2) if count_change is not None else None,
                "average_change_pct": round(mean_change, 2) if mean_change is not None else None,
                "partial_period": bool(partial_note)})
            if volume_led or partial_note:
                recommendations.append({
                    "id": f"period-review-{measure}-{series['date_column']}",
                    "title": f"Validate the latest {measure} period before comparing totals",
                    "action": f"Compare a full-period equivalent and review record volume and per-record averages for {current[0]['period']} before attributing the total movement to underlying performance.",
                    "priority": "medium",
                })

    if not business_insights:
        business_insights.append({"id": "no-material-patterns", "type": "data_observation",
            "title": "No material segment differences detected",
            "evidence": "The available fields did not produce a sufficiently supported outcome, segment gap or period movement using the current conservative thresholds.",
            "impact": "Avoiding weak comparisons is preferable to presenting arbitrary highest/lowest rankings as business insights.",
            "action": "Confirm the dataset's row meaning and identify the business outcome or decision this analysis should support.",
            "severity": "info"})
    # Executive reporting: keep one overall outcome baseline, then select a small,
    # diverse set of decision-relevant findings. Related dimensions (such as optional
    # service add-ons) are supporting evidence, not separate headline stories.
    business_insights.sort(key=lambda item: (
        0 if item.get("type") in {"outcome_overview", "financial_overview"} else
        1 if item.get("type") == "data_integrity" else
        2 if item.get("type") in {"margin_opportunity", "financial_period_change"} else 3,
        -float(item.get("revenue_share_pct", item.get("gap_pp", abs(item.get("change_pct", 0))))),
        -int((item.get("high_group") or {}).get("count", 0)),
    ))
    def _insight_family(item):
        dimension = str(item.get("dimension", "")).lower()
        if re.search(r"security|support|backup|protect|stream|internet|service", dimension):
            return "service_adoption"
        if re.search(r"payment|billing|invoice|method", dimension):
            return "payment_billing"
        if re.search(r"contract|plan|subscription|term", dimension):
            return "contract_plan"
        if re.search(r"senior|age|gender|partner|depend|marital", dimension):
            return "customer_profile"
        return dimension or item.get("type", "other")
    selected, families = [], set()
    for item in business_insights:
        if item.get("type") in {"outcome_overview", "financial_overview"}:
            selected.append(item)
            continue
        family = _insight_family(item)
        if family in families:
            continue
        selected.append(item)
        families.add(family)
        if len(selected) >= 7:
            break
    business_insights = selected[:7]
    # Keep the chart for the strongest displayed segment finding near the front,
    # so the UI can always pair a headline insight with its matching visual.
    insight_order = {}
    for index, item in enumerate(business_insights):
        if item.get("measure") and item.get("dimension"):
            insight_order.setdefault((item["measure"], item["dimension"]), index)
    def _visual_order(item):
        meta = (item.get("data") or {}).get("meta") or {}
        spec = item.get("spec") or {}
        if spec.get("metric") == "outcome_count":
            return -1
        measure = meta.get("measure") or spec.get("y")
        dimension = spec.get("x")
        return insight_order.get((measure, dimension), len(business_insights))
    suggested_visuals.sort(key=_visual_order)
    suggested_visuals = suggested_visuals[:8]
    if not recommendations:
        recommendations.append({"id": "metric-review", "title": "Confirm the primary measure",
            "action": "Define the decision and primary outcome, then compare supported segments using appropriate averages, rates or totals.",
            "priority": "medium"})
    # Preserve distinct, evidence-linked next steps and avoid repeated generic
    # recommendations when several findings describe the same dimension.
    recommendation_priority = {"high": 0, "medium": 1, "low": 2}
    unique_recommendations = {}
    for recommendation in recommendations:
        unique_recommendations.setdefault(recommendation.get("id") or recommendation.get("title"), recommendation)
    recommendations = sorted(unique_recommendations.values(), key=lambda item: (
        recommendation_priority.get(item.get("priority", "medium"), 1),
        item.get("title", "").lower(),
    ))
    # Put dataset size and detected outcome rate ahead of supporting numeric measures.
    kpis.sort(key=lambda item: 0 if item["aggregation"] == "count" else 1 if item["aggregation"] == "rate" else 2)
    return {"business_insights": business_insights, "recommendations": recommendations[:6],
            "metric_candidates": metric_candidates, "suggested_visuals": suggested_visuals, "kpis": kpis[:5]}
