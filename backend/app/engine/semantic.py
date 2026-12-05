"""Dataset-adaptive semantic profiling.

Deterministic, explainable heuristics: this module does not train an opaque model or
claim business meaning that cannot be supported by the uploaded data.
"""
from __future__ import annotations

import re
from collections import Counter

import pandas as pd

ID_TOKENS = {"id", "key", "uuid", "guid", "code", "number", "no", "reference", "ref", "postal", "zip", "pincode", "phone", "mobile"}
DATE_TOKENS = {"date", "time", "timestamp", "month", "year"}
DOMAIN_PATTERNS = {
    "credit_risk": r"\b(loan|default|credit.?score|debt.?to.?income|dti|borrower|interest.?rate)\b",
    "customer_churn": r"\b(churn|attrition|tenure|contract|retention|monthly.?charges)\b",
    "insurance": r"\b(policy|premium|claim|coverage|claim.?status|underwriting)\b",
    "retail_sales": r"\b(sales|revenue|profit|order|product|quantity|discount|shipping)\b",
    "lead_funnel": r"\b(lead|prospect|opportunity|conversion|pipeline|stage)\b",
    "human_resources": r"\b(employee|salary|compensation|department|hire|termination|attrition)\b",
    "marketing": r"\b(campaign|impression|click|ad.?spend|roas|engagement|channel)\b",
    "operations": r"\b(shipment|delivery|inventory|warehouse|production|defect|downtime)\b",
}
MEASURE_PATTERNS = {
    "revenue": r"\b(revenue|sales|gmv|turnover|total.?charges)\b",
    "profit": r"\b(profit|earnings|net.?income|gross.?margin)\b",
    "cost": r"\b(cost|expense|spend|cogs|shipping.?cost)\b",
    "premium": r"\b(premium)\b",
    "claim_amount": r"\b(claim.?amount|claim.?value)\b",
    "loan_amount": r"\b(loan.?amount|principal|funded.?amount)\b",
    "balance": r"\b(balance|outstanding|amount.?due)\b",
    "rate": r"\b(rate|ratio|percent|pct|margin|discount|interest)\b",
    "count": r"\b(quantity|qty|units|count|volume|visits|clicks|orders)\b",
    "score": r"\b(score|rating|satisfaction|nps)\b",
    "age": r"\b(age)\b",
    "duration": r"\b(tenure|duration|days|months|years)\b",
}
OUTCOME_PATTERNS = {
    "churn": r"\b(churn|attrition|left|retained|retention)\b",
    "default": r"\b(default|delinquen|loan.?status)\b",
    "conversion": r"\b(convert|conversion|won|closed.?won)\b",
    "return": r"\b(returned|return|refund)\b",
    "fraud": r"\b(fraud|fraudulent)\b",
    "claim_status": r"\b(claim.?status|claim.?outcome)\b",
    "status": r"\b(status|outcome|result|approved|rejected|success|failed)\b",
}
BINARY_LABELS = {"true", "false", "yes", "no", "y", "n", "1", "0", "1.0", "0.0"}


def _norm(value: str) -> str:
    value = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(value))
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _match(name: str, patterns: dict[str, str]) -> list[str]:
    n = _norm(name)
    return [key for key, pattern in patterns.items() if re.search(pattern, n, re.I)]


def _is_binary(series: pd.Series) -> bool:
    vals = series.dropna()
    if vals.empty or vals.nunique() != 2:
        return False
    return set(vals.astype(str).str.strip().str.lower().unique()).issubset(BINARY_LABELS)


def _is_id(name: str, series: pd.Series) -> bool:
    tokens = _norm(name).split()
    unique_ratio = series.nunique(dropna=True) / max(1, series.notna().sum())
    named = bool(set(tokens) & ID_TOKENS) or any(t.endswith("id") for t in tokens)
    return named and unique_ratio >= 0.5


def analyze_semantics(frame: pd.DataFrame, schema: list[dict]) -> dict:
    """Return explainable roles, domain hypotheses, safe measures, relationships and caveats."""
    columns = []
    domain_votes: Counter[str] = Counter()
    outcomes = []
    for item in schema:
        name, kind = item["name"], item["kind"]
        series = frame[name]
        semantic_hits = _match(name, MEASURE_PATTERNS)
        outcome_hits = _match(name, OUTCOME_PATTERNS)
        if _is_id(name, series):
            role = "identifier"
            reason = "Identifier-like name and high uniqueness; excluded from KPI ranking."
        elif kind == "datetime":
            role = "date"
            reason = "Parsed as a date/time field."
        elif outcome_hits or _is_binary(series):
            role = "outcome_or_flag"
            reason = "Outcome/flag candidate; use counts or an explicitly defined rate, not a numeric sum."
        elif kind in {"categorical", "boolean", "text"}:
            role = "dimension"
            reason = "Categorical field suitable for supported group comparisons."
        elif kind == "numeric":
            if semantic_hits:
                role = "measure"
                reason = f"Measure candidate based on field name: {', '.join(semantic_hits)}."
            else:
                role = "numeric_measure_candidate"
                reason = "Numeric field; meaning and aggregation require analyst confirmation."
        else:
            role = "other"
            reason = "No reliable semantic role inferred."
        columns.append({
            "name": name, "kind": kind, "role": role,
            "semantic_concepts": semantic_hits + outcome_hits,
            "missing": int(series.isna().sum()),
            "unique": int(series.nunique(dropna=True)),
            "reason": reason,
        })
        for domain, pattern in DOMAIN_PATTERNS.items():
            if re.search(pattern, _norm(name), re.I):
                domain_votes[domain] += 1
        if outcome_hits:
            outcomes.append({"column": name, "concepts": outcome_hits,
                             "values": [str(v) for v in series.dropna().unique()[:12]]})

    domains = [{"domain": k, "evidence_fields": v, "confidence": round(v / max(1, sum(domain_votes.values())), 2)}
               for k, v in domain_votes.most_common()]
    top = domains[0] if domains else None
    measures = []
    for c in columns:
        if c["role"] not in {"measure", "numeric_measure_candidate"}:
            continue
        name = c["name"]
        s = pd.to_numeric(frame[name], errors="coerce")
        concepts = c["semantic_concepts"]
        # Conservative aggregation: totals only for explicit additive measures.
        average = bool(_match(name, {"rate": MEASURE_PATTERNS["rate"], "score": MEASURE_PATTERNS["score"],
                                     "age": MEASURE_PATTERNS["age"], "duration": MEASURE_PATTERNS["duration"]}))
        aggregation = "mean" if average else ("sum" if concepts else "mean")
        score = (10 if concepts else 1) + (3 if aggregation == "sum" else 0)
        if s.nunique(dropna=True) <= 1:
            score -= 4
        measures.append({"column": name, "aggregation": aggregation, "semantic_concepts": concepts,
                         "priority": score, "valid_records": int(s.notna().sum()),
                         "missing": int(s.isna().sum())})
    measures.sort(key=lambda x: (-x["priority"], x["column"].lower()))

    # Discover possible foreign-key relationships only when the values overlap strongly.
    ids = [c for c in columns if c["role"] == "identifier"]
    relationships = []
    for left in ids:
        ls = set(frame[left["name"]].dropna().astype(str).unique())
        for right in ids:
            if left["name"] >= right["name"]:
                continue
            rs = set(frame[right["name"]].dropna().astype(str).unique())
            smaller = min(len(ls), len(rs))
            overlap = len(ls & rs) / smaller if smaller else 0
            if overlap >= 0.8:
                relationships.append({"left": left["name"], "right": right["name"],
                                      "value_overlap": round(overlap, 3),
                                      "status": "candidate_only",
                                      "warning": "Validate table grain and cardinality before joining."})

    warnings = []
    for c in columns:
        if c["role"] == "outcome_or_flag" and c["kind"] == "numeric" and _is_binary(frame[c["name"]]):
            warnings.append(f"{c['name']} is binary; do not use its sum as a headline KPI without defining the positive class and denominator.")
        if c["role"] == "identifier":
            warnings.append(f"{c['name']} appears identifier-like and is excluded from metric ranking.")
    if not top or top["confidence"] < 0.35:
        warnings.append("No strong business-domain match; results should remain descriptive and avoid domain-specific claims.")
    return {
        "engine": "semantic-profile-v1",
        "domain_hypotheses": domains[:5],
        "primary_domain": top["domain"] if top and top["confidence"] >= 0.35 else "general",
        "domain_confidence": top["confidence"] if top else 0.0,
        "columns": columns,
        "measure_candidates": measures[:12],
        "outcome_candidates": outcomes,
        "relationship_candidates": relationships[:50],
        "interpretation_warnings": list(dict.fromkeys(warnings))[:50],
        "disclaimer": "Inferred semantics are hypotheses, not verified business definitions. Confirm row grain, units, outcome polarity and join cardinality before decisions.",
    }
