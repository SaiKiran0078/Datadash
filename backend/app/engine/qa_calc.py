"""Dataset-agnostic, calculation-backed question answering.

Pipeline (see docs/QA_ENGINE.md):
    question -> intent -> column/value resolution -> filters -> calculation
             -> validation -> structured answer (with the exact calculation shown)

Nothing here knows about any particular industry or column name. Columns are
resolved purely by matching the words in the question to the words in the
column names, and values by matching the question against the distinct values
of categorical columns. Every number in an answer is computed from the frame;
if no defensible calculation exists, ``answer_question`` returns ``None`` so the
caller can say so honestly instead of guessing.
"""
from __future__ import annotations

import math
import re

import numpy as np
import pandas as pd

MAX_CATEGORICAL_UNIQUE = 200
_FILLER = {
    "the", "a", "an", "of", "in", "on", "for", "by", "per", "to", "is", "are", "was", "were", "what", "which",
    "how", "many", "much", "and", "or", "with", "from", "that", "this", "me", "show", "tell", "give", "dataset",
    "data", "records", "record", "rows", "row", "value", "values", "all", "each", "every", "than", "over", "under",
}
_AGG_WORDS = [
    ("median", "median"), ("average", "mean"), ("avg", "mean"), ("mean", "mean"), ("typical", "median"),
    ("total", "sum"), ("sum", "sum"), ("maximum", "max"), ("highest", "max"), ("largest", "max"),
    ("biggest", "max"), ("max", "max"), ("minimum", "min"), ("lowest", "min"), ("smallest", "min"), ("min", "min"),
]
_AGG_LABEL = {"mean": "Average", "median": "Median", "sum": "Total", "max": "Maximum", "min": "Minimum", "count": "Count"}


# ----------------------------------------------------------------- text helpers
def _words(text: str) -> list[str]:
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(text))
    out = []
    for w in re.findall(r"[A-Za-z0-9]+", text):
        w = w.lower()
        if len(w) > 3 and w.endswith("ies"):
            w = w[:-3] + "y"
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(text).lower())


def _fmt(x) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "n/a"
    x = float(x)
    if abs(x) >= 1000 or x == int(x):
        return f"{x:,.0f}" if x == int(x) else f"{x:,.2f}"
    return f"{x:.4g}"


# ----------------------------------------------------------- column classification
def classify_columns(frame: pd.DataFrame) -> dict[str, list[str]]:
    kinds = {"numeric": [], "categorical": [], "datetime": [], "other": []}
    n = len(frame)
    for col in frame.columns:
        s = frame[col]
        if pd.api.types.is_bool_dtype(s.dtype):
            kinds["categorical"].append(col)
        elif pd.api.types.is_datetime64_any_dtype(s.dtype):
            kinds["datetime"].append(col)
        elif pd.api.types.is_numeric_dtype(s.dtype):
            looks_like_id = n > 1 and s.nunique(dropna=True) == s.notna().sum() and "id" in _words(col)
            kinds["other" if looks_like_id else "numeric"].append(col)
        else:
            nun = s.nunique(dropna=True)
            (kinds["categorical"] if 1 <= nun <= MAX_CATEGORICAL_UNIQUE and nun < max(n, 2) else kinds["other"]).append(col)
    return kinds


def _match_columns(question: str, columns: list[str]) -> list[tuple[str, int, int]]:
    """Columns whose words all appear in the question: (column, specificity, position)."""
    qwords = _words(question)
    qnorm = _norm(question)
    hits = []
    for col in columns:
        cw = [w for w in _words(col)]
        if not cw:
            continue
        if all(w in qwords for w in cw) or (len(_norm(col)) >= 4 and _norm(col) in qnorm):
            positions = [qwords.index(w) for w in cw if w in qwords]
            hits.append((col, len(_norm(col)), min(positions) if positions else 0))
    # Prefer the most specific names; drop a column whose words are a subset of a longer matched column.
    hits.sort(key=lambda h: (-h[1], h[2]))
    kept = []
    for h in hits:
        if not any(set(_words(h[0])) < set(_words(k[0])) for k in kept):
            kept.append(h)
    return sorted(kept, key=lambda h: h[2])


# ------------------------------------------------------------------ filters
def _value_filters(frame: pd.DataFrame, question: str, categorical: list[str], skip: set[str]):
    """Categorical value mentions -> equality filters, e.g. 'Rejected', 'Month-to-month'."""
    qnorm_spaced = " " + " ".join(_words(question)) + " "
    qlower = " " + re.sub(r"[^a-z0-9]+", " ", question.lower()) + " "
    found = []
    for col in categorical:
        if col in skip:
            continue
        s = frame[col].dropna().astype("string").str.strip()
        for value in s.unique():
            v = re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()
            if len(v) < 2 or v in _FILLER:
                continue
            if f" {v} " in qlower or f" {' '.join(_words(value))} " in qnorm_spaced:
                found.append((col, value))
    # keep the longest match per column
    best = {}
    for col, value in found:
        if col not in best or len(value) > len(best[col]):
            best[col] = value
    return [(c, v) for c, v in best.items()]


_NUM = r"(-?\d[\d,]*\.?\d*)"
_COND = [
    (rf"(?:greater than|more than|above|over|exceed(?:s|ing)?|higher than|at least|>=?)\s*{_NUM}", ">"),
    (rf"(?:less than|fewer than|below|under|lower than|at most|<=?)\s*{_NUM}", "<"),
]


def _numeric_condition(question: str):
    low = question.lower()
    for pattern, op in _COND:
        m = re.search(pattern, low)
        if m:
            try:
                value = float(m.group(1).replace(",", ""))
            except ValueError:
                continue
            inclusive = "at least" in m.group(0) or "at most" in m.group(0) or ">=" in m.group(0) or "<=" in m.group(0)
            return op, value, inclusive
    return None


def _apply(frame, filters, numeric_filter):
    desc, out = [], frame
    for col, value in filters:
        out = out[out[col].astype("string").str.strip() == value]
        desc.append(f"{col} = {value}")
    if numeric_filter:
        col, op, value, inclusive = numeric_filter
        s = pd.to_numeric(out[col], errors="coerce")
        mask = (s >= value if inclusive else s > value) if op == ">" else (s <= value if inclusive else s < value)
        out = out[mask.fillna(False)]
        sym = {(">", False): ">", (">", True): "≥", ("<", False): "<", ("<", True): "≤"}[(op, inclusive)]
        desc.append(f"{col} {sym} {_fmt(value)}")
    return out, desc


# ------------------------------------------------------------------ result shape
def _result(question, answer, evidence, calculation, interpretation, limitations, visuals=None, method="", sample=0,
            recommendation=""):
    return {
        "question": question, "status": "evidence_available", "answer": answer,
        "evidence": [f"Calculation: {calculation}"] + evidence, "calculation": calculation, "method": method,
        "sample_size": int(sample), "interpretation": interpretation, "limitations": limitations,
        "visuals": visuals or [], "recommendation": recommendation,
    }


def _table(title, columns, rows):
    return {"type": "table", "title": title, "columns": columns, "rows": rows}


def _pick_agg(question: str, default: str):
    low = question.lower()
    for word, agg in _AGG_WORDS:
        if re.search(rf"\b{word}\b", low):
            return agg, True
    return default, False



def _norm_words(text: str) -> str:
    return " ".join(_words(text))


def _pick_group_agg(question: str, default: str):
    """Aggregation for grouped questions: 'highest/lowest' rank the groups, they don't pick max/min."""
    low = question.lower()
    for word, agg in (("median", "median"), ("average", "mean"), ("avg", "mean"), ("mean", "mean"), ("total", "sum"),
                      ("sum", "sum"), ("maximum", "max"), ("minimum", "min")):
        if re.search(rf"\b{word}\b", low):
            return agg, True
    return default, False


def _top_n(question: str):
    m = re.search(r"\b(?:top|first|best|bottom|worst)\s+(\d{1,3})\b", question.lower())
    return (int(m.group(1)), bool(re.search(r"\b(bottom|worst)\b", question.lower()))) if m else (None, False)


# ------------------------------------------------------------------ main entry
def answer_question(frame: pd.DataFrame, question: str) -> dict | None:
    """Return a structured, calculation-backed answer or ``None`` if the question isn't computable."""
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return None
    q = str(question).strip()
    low = q.lower()
    kinds = classify_columns(frame)
    numeric, categorical, dates = kinds["numeric"], kinds["categorical"], kinds["datetime"]
    try:   # stem-aware, partial-name aware resolution; fall back to the strict matcher on any surprise
        from app.engine.qa_plan import resolve_columns
        matched = [(c["col"], len(_norm(c["col"])), c["pos"]) for c in resolve_columns(frame, q)]
    except Exception:
        matched = _match_columns(q, list(frame.columns))
    m_num = [c for c, *_ in matched if c in numeric]
    m_cat = [c for c, *_ in matched if c in categorical]
    m_date = [c for c, *_ in matched if c in dates]
    n_total = len(frame)

    # --- dataset description
    if re.search(r"\b(what does|describe|overview of|summar\w+ of|what is in|what's in)\b.*\b(dataset|data|table|file)\b", low) \
            or re.search(r"\bwhat (columns|fields|variables)\b", low):
        rows = [{"Column": c, "Type": next(k for k, v in kinds.items() if c in v), "Missing": int(frame[c].isna().sum()),
                 "Distinct": int(frame[c].nunique(dropna=True))} for c in frame.columns]
        return _result(q, f"The dataset has {n_total:,} rows and {frame.shape[1]:,} columns: "
                          f"{len(numeric)} numeric, {len(categorical)} categorical, {len(dates)} date/time, "
                          f"{len(kinds['other'])} identifier/free-text.",
                       [f"Rows: {n_total:,}", f"Columns: {frame.shape[1]:,}"], "count of rows and columns; type from stored dtypes",
                       "Types come from the schema detected at upload (see Datasets).", [], [_table("Column inventory", ["Column", "Type", "Missing", "Distinct"], rows)],
                       method="dataset_description", sample=n_total)

    # --- relationship between two numeric columns
    if re.search(r"\b(correlat\w*|relationship|related|associat\w*|relate)\b", low) and len(m_num) >= 2:
        a, b = m_num[0], m_num[1]
        pair = frame[[a, b]].apply(pd.to_numeric, errors="coerce").dropna()
        n = len(pair)
        if n < 5 or pair[a].nunique() < 2 or pair[b].nunique() < 2:
            return None
        r = float(pair[a].corr(pair[b]))
        rho = float(pair[a].rank().corr(pair[b].rank()))
        ci = None
        if n > 3 and abs(r) < 1:
            z, se = math.atanh(r), 1 / math.sqrt(n - 3)
            ci = (math.tanh(z - 1.96 * se), math.tanh(z + 1.96 * se))
        strength = "very weak" if abs(r) < .2 else "weak" if abs(r) < .4 else "moderate" if abs(r) < .6 else "strong" if abs(r) < .8 else "very strong"
        direction = "positive" if r > 0 else "negative"
        ev = [f"Pairs used: {n:,} of {n_total:,} rows (rows missing either value excluded).", f"Pearson r = {r:.3f}; Spearman ρ = {rho:.3f}."]
        if ci:
            ev.append(f"Approximate 95% CI for r: {ci[0]:.3f} to {ci[1]:.3f}.")
        lim = ["Correlation measures association, not causation.", "Pearson r only captures linear association; outliers can distort it."]
        if abs(r - rho) > 0.2:
            lim.append("Pearson and Spearman differ noticeably, which suggests outliers or a non-linear relationship.")
        return _result(q, f"{a} and {b} have a {strength} {direction} correlation (Pearson r = {r:.2f}, n = {n:,}).", ev,
                       f"Pearson and Spearman correlation of {a} vs {b} over rows with both values",
                       "Descriptive association between the two columns; it does not show that either drives the other.", lim,
                       [{"type": "scatter", "x": a, "y": b}], method="correlation", sample=n,
                       recommendation=f"Plot {a} against {b} and check for outliers or subgroups before relying on the relationship.")

    # --- trend over time
    # Words that belong to a matched column name ("monthly charges") must not be read as "monthly trend".
    trend_low = low
    for _col, *_ in matched:
        for _w in re.findall(r"[A-Za-z]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(_col))):
            trend_low = re.sub(rf"\b{re.escape(_w.lower())}\w*", " ", trend_low)
    trend_pattern = r"\b(over time|trend|by (month|year|quarter|week|day)|monthly|yearly|quarterly|weekly|daily|change[d]?|grew|growth|increase[d]?|decrease[d]?|declin\w+|rose|fell|fall|dropped)\b"
    if re.search(trend_pattern, trend_low) and not dates:
        # A change-over-time question needs a date field. Never substitute a static aggregate for it.
        return None
    if dates or m_date:
        wants_trend = re.search(r"\b(over time|trend|by (month|year|quarter|week|day)|monthly|yearly|quarterly|weekly|daily|change[d]?|grew|growth|increase[d]?|decrease[d]?|declin\w+|rose|fell|dropped)\b", trend_low)
        date_col = (m_date or dates)[0]
        if wants_trend and (m_num or numeric):
            measure = (m_num or numeric)[0]
            unit = next((u for u, pat in (("Y", r"year|yearly|annual"), ("Q", r"quarter"), ("W", r"week"), ("D", r"daily|by day")) if re.search(pat, low)), "M")
            agg, explicit = _pick_agg(q, "sum")
            work = frame[[date_col, measure]].copy()
            work[measure] = pd.to_numeric(work[measure], errors="coerce")
            work = work.dropna()
            if len(work) < 2:
                return None
            work["period"] = work[date_col].dt.to_period(unit)
            grouped = work.groupby("period")[measure].agg(agg if agg != "mean" else "mean")
            counts = work.groupby("period").size()
            if len(grouped) < 2:
                return None
            first_p, last_p = grouped.index[0], grouped.index[-1]
            first_v, last_v = float(grouped.iloc[0]), float(grouped.iloc[-1])
            pct = None if first_v == 0 else (last_v - first_v) / abs(first_v) * 100
            label = _AGG_LABEL[agg].lower()
            ans = f"{label.capitalize()} {measure} went from {_fmt(first_v)} in {first_p} to {_fmt(last_v)} in {last_p}"
            ans += f" ({pct:+.1f}%)." if pct is not None else " (percentage change undefined because the starting value is 0)."
            peak, trough = grouped.idxmax(), grouped.idxmin()
            ev = [f"Periods compared: {first_p} → {last_p} ({len(grouped)} periods, {len(work):,} rows).",
                  f"Highest period: {peak} ({_fmt(grouped.max())}); lowest: {trough} ({_fmt(grouped.min())})."]
            lim = ["The first and last periods may be partial; compare complete periods before drawing conclusions."]
            if counts.iloc[-1] < counts.median() * 0.6 or counts.iloc[0] < counts.median() * 0.6:
                lim.insert(0, f"Record volume in an end period is well below typical ({counts.iloc[-1]:,} rows in {last_p} vs median {int(counts.median()):,}), so the change may reflect an incomplete period.")
            rows = [{"Period": str(p), f"{_AGG_LABEL[agg]} {measure}": round(float(v), 4), "Records": int(counts[p])} for p, v in grouped.items()]
            return _result(q, ans, ev, f"{agg} of {measure} grouped by {date_col} ({ {'Y':'year','Q':'quarter','M':'month','W':'week','D':'day'}[unit] })",
                           "Observed movement between the first and last period; intermediate swings are in the table.", lim,
                           [{"type": "line", "x": date_col, "y": measure}, _table(f"{_AGG_LABEL[agg]} {measure} by period", ["Period", f"{_AGG_LABEL[agg]} {measure}", "Records"], rows[:200])],
                           method="period_trend", sample=len(work), recommendation="Compare against an equivalent complete period and look at the highest/lowest periods for drivers.")

    # --- filters shared by the remaining intents
    skip_cols = set(m_cat) if re.search(r"\b(by|per|each|across|for each|top|bottom)\b", low) else set()
    filters = _value_filters(frame, q, categorical, skip_cols)
    num_cond = _numeric_condition(q)
    numeric_filter = None
    if num_cond and m_num and not re.search(r"over time", low):
        numeric_filter = (m_num[0], *num_cond)
    sub, filter_desc = _apply(frame, filters, numeric_filter)
    filter_text = f" where {' and '.join(filter_desc)}" if filter_desc else ""

    # --- missing values
    if re.search(r"\b(missing|null|blank|empty)\b", low) and matched:
        col = matched[0][0]
        miss = int(frame[col].isna().sum())
        return _result(q, f"{col} has {miss:,} missing values out of {n_total:,} rows ({miss / n_total * 100:.1f}%).",
                       [f"Non-missing: {n_total - miss:,}"], f"count of null values in {col}", "Missing means no recorded value after upload normalisation.",
                       [], method="missing_count", sample=n_total)

    # --- distinct counts
    if re.search(r"\b(unique|distinct|different)\b", low) and matched:
        col = matched[0][0]
        nun = int(sub[col].nunique(dropna=True))
        return _result(q, f"{col} has {nun:,} distinct values{filter_text}.", [f"Rows considered: {len(sub):,}"],
                       f"count of distinct non-missing {col}{filter_text}", "Distinct values are compared after whitespace trimming only.",
                       [], method="distinct_count", sample=len(sub))

    # --- how many rows
    if re.search(r"\bhow many\b|\bnumber of\b|\bcount\b", low) and not (m_num and not filters and not numeric_filter and re.search(r"\b(sum|total|average|mean)\b", low)):
        if numeric_filter or filters or re.search(r"\b(records?|rows?|entries|observations?)\b", low) or not m_cat:
            share = len(sub) / n_total * 100 if n_total else 0
            ans = f"{len(sub):,} of {n_total:,} records match{filter_text} ({share:.1f}%)." if filter_desc else f"The dataset has {n_total:,} records."
            return _result(q, ans, [f"Matching records: {len(sub):,}", f"All records: {n_total:,}"],
                           f"count of rows{filter_text}", "Counts include every row, including rows with missing values in other columns.", [],
                           method="row_count", sample=len(sub))

    # --- aggregate / ranking by dimension
    top_n, ascending = _top_n(q)
    group_words = bool(re.search(r"\b(by|per|each|across|for each|which|what)\b", low)) or top_n
    dim_candidates = [c for c in m_cat if c not in {f[0] for f in filters}]
    measure = m_num[0] if m_num else None

    if dim_candidates and group_words and (measure or re.search(r"\b(most|least|common|frequent|distribution)\b", low) or top_n):
        dim = dim_candidates[0]
        ranking_word = re.search(r"\b(highest|largest|biggest|most|top|best|lowest|smallest|least|bottom|worst)\b", low)
        if measure:
            default_agg = "mean" if re.search(r"\b(rate|price|score|rating|age|ratio)\b", _norm_words(measure)) else "sum"
            agg, explicit = _pick_group_agg(q, default_agg)
            work = sub[[dim, measure]].copy()
            work[measure] = pd.to_numeric(work[measure], errors="coerce")
            work = work.dropna()
            if work.empty:
                return None
            g = work.groupby(dim)[measure].agg(agg)
            cnt = work.groupby(dim).size()
            asc = ascending or bool(re.search(r"\b(lowest|smallest|least)\b", low) and not re.search(r"\b(highest|most)\b", low))
            g = g.sort_values(ascending=asc)
            limit = top_n or 10
            shown = g.head(limit)
            label = f"{_AGG_LABEL[agg]} {measure}"
            lead = shown.index[0]
            ans = f"By {dim}, {lead} has the {'lowest' if asc else 'highest'} {label.lower()}{filter_text}: {_fmt(shown.iloc[0])} (n = {int(cnt[lead]):,})."
            ev = [f"{i + 1}. {k}: {_fmt(v)} (n = {int(cnt[k]):,})" for i, (k, v) in enumerate(shown.items())]
            if agg == "sum" and (work[measure] >= 0).all() and g.sum() > 0:
                ev.append(f"{lead} contributes {float(shown.iloc[0]) / float(g.sum()) * 100:.1f}% of the total {measure}.")
            lim = [f"{len(g) - len(shown)} further {dim} groups not shown."] if len(g) > len(shown) else []
            if int(cnt[lead]) < 10:
                lim.append(f"The leading group has only {int(cnt[lead])} rows, so its figure may be unstable.")
            if not explicit:
                lim.append(f"No aggregation was named, so {agg} was used for this ranking question.")
            dropped = len(sub) - len(work)
            if dropped:
                lim.append(f"{dropped:,} rows with missing {dim} or {measure} were excluded.")
            return _result(q, ans, ev, f"{agg} of {measure} grouped by {dim}{filter_text}, sorted {'ascending' if asc else 'descending'}",
                           "Observed group-level aggregates; they describe the data and do not explain causes.", lim,
                           [{"type": "bar", "dimension": dim, "metric": label},
                            _table(f"{label} by {dim}", [dim, label, "Records"], [{dim: str(k), label: round(float(v), 4), "Records": int(cnt[k])} for k, v in g.head(50).items()])],
                           method="grouped_aggregate", sample=len(work), recommendation=f"Check whether differences in {dim} persist after controlling for volume and period.")
        # no measure: rank categories by frequency
        vc = sub[dim].dropna().astype("string").str.strip().value_counts()
        if vc.empty:
            return None
        asc = ascending or bool(re.search(r"\b(least|lowest|rarest|fewest)\b", low))
        vc = vc.sort_values(ascending=asc, kind="stable")
        shown = vc.head(top_n or 10)
        total = int(vc.sum())
        ev = [f"{i + 1}. {k}: {int(v):,} ({int(v) / total * 100:.1f}%)" for i, (k, v) in enumerate(shown.items())]
        miss = int(sub[dim].isna().sum())
        return _result(q, f"The {'least' if asc else 'most'} common {dim} is {shown.index[0]} with {int(shown.iloc[0]):,} records ({int(shown.iloc[0]) / total * 100:.1f}% of {total:,} recorded values){filter_text}.",
                       ev, f"frequency count of {dim}{filter_text}", "Frequencies of recorded values; missing values are excluded from the percentages.",
                       [f"{miss:,} rows with missing {dim} were excluded."] if miss else [],
                       [{"type": "bar", "dimension": dim, "metric": "Records"}, _table(f"{dim} frequency", [dim, "Records", "Share (%)"], [{dim: str(k), "Records": int(v), "Share (%)": round(int(v) / total * 100, 2)} for k, v in vc.head(50).items()])],
                       method="frequency", sample=total)

    # --- single-measure statistics / distribution
    if measure:
        agg, explicit = _pick_agg(q, "mean")
        series = pd.to_numeric(sub[measure], errors="coerce").dropna()
        if series.empty:
            return None
        if re.search(r"\b(distribution|spread|describe|summary|statistics|range)\b", low):
            q1, med, q3 = (float(series.quantile(p)) for p in (.25, .5, .75))
            ans = f"{measure}: median {_fmt(med)}, mean {_fmt(series.mean())}, range {_fmt(series.min())} to {_fmt(series.max())}, std dev {_fmt(series.std())} (n = {len(series):,}){filter_text}."
            iqr = q3 - q1
            outl = int(((series < q1 - 1.5 * iqr) | (series > q3 + 1.5 * iqr)).sum()) if iqr > 0 else 0
            ev = [f"Quartiles: {_fmt(q1)} / {_fmt(med)} / {_fmt(q3)}.", f"IQR outliers (1.5×IQR rule): {outl:,}."]
            if len(series) > 2 and series.std() > 0:
                ev.append(f"Skewness: {float(series.skew()):.2f}.")
            return _result(q, ans, ev, f"descriptive statistics of {measure}{filter_text}", "Mean far from the median indicates skew or outliers.",
                           [f"{len(sub) - len(series):,} rows with missing/non-numeric {measure} excluded."] if len(sub) - len(series) else [],
                           [{"type": "histogram", "x": measure}], method="distribution", sample=len(series))
        if re.search(r"\b(highest|maximum|max|largest|biggest|lowest|minimum|min|smallest)\b", low) and agg in ("max", "min"):
            idx = series.idxmax() if agg == "max" else series.idxmin()
            row = sub.loc[idx]
            context = ", ".join(f"{c} = {row[c]}" for c in list(frame.columns)[:6] if c != measure and pd.notna(row[c]))
            return _result(q, f"The {'highest' if agg == 'max' else 'lowest'} {measure} is {_fmt(series.loc[idx])}{filter_text}.",
                           [f"Row context: {context}" if context else "Row context unavailable", f"Rows considered: {len(series):,}"],
                           f"{agg} of {measure}{filter_text}", "Single extreme value; check it is not a data-entry error.",
                           ["Extreme values can be outliers; see the distribution before relying on them."], method="extreme_value", sample=len(series))
        value = float(getattr(series, agg)())
        lim = [f"{len(sub) - len(series):,} rows with missing/non-numeric {measure} excluded."] if len(sub) - len(series) else []
        if not explicit:
            lim.append("No aggregation was named, so the average was used.")
        if agg == "mean" and len(series) > 3 and abs(series.mean() - series.median()) > 0.25 * (series.std() or 1):
            lim.append(f"Mean ({_fmt(series.mean())}) and median ({_fmt(series.median())}) differ, so the data is skewed.")
        return _result(q, f"{_AGG_LABEL[agg]} {measure}{filter_text}: {_fmt(value)} (n = {len(series):,}).", [f"Rows considered: {len(series):,} of {n_total:,}"],
                       f"{agg} of {measure}{filter_text}", "A single summary value; see the distribution for spread.", lim,
                       [{"type": "histogram", "x": measure}], method="aggregate", sample=len(series))

    # --- distribution of a single categorical column
    if m_cat and re.search(r"\b(distribution|breakdown|split|proportion|share|percent\w*)\b", low):
        dim = m_cat[0]
        vc = sub[dim].dropna().astype("string").str.strip().value_counts()
        if vc.empty:
            return None
        total = int(vc.sum())
        return _result(q, f"{dim} has {len(vc)} distinct values; the largest is {vc.index[0]} ({int(vc.iloc[0]) / total * 100:.1f}%){filter_text}.",
                       [f"{k}: {int(v):,} ({int(v) / total * 100:.1f}%)" for k, v in vc.head(10).items()], f"frequency distribution of {dim}{filter_text}",
                       "Shares are of recorded (non-missing) values.", [], [{"type": "bar", "dimension": dim, "metric": "Records"}],
                       method="category_distribution", sample=total)
    return None
