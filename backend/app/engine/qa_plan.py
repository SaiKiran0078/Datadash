"""Dataset-agnostic question planning: resolve what the question talks about, then calculate it.

``qa_calc`` answers questions whose column names appear verbatim. Real questions are looser ("claim rejection rate",
"average premium by region", "how many smokers", "which age group files the largest claims"). This module adds:

* ``resolve_columns`` / ``resolve_values`` - stem-aware matching of the question to column names and category values,
  including partial names ("premium" -> PremiumAmount) when that is unambiguous.
* handlers for the question shapes that need more than a plain aggregate:
  rate / share of a category (overall, by segment, within a filtered scope), comparisons between named categories,
  measure-by-segment rankings (with the segment chosen automatically only when the question asks for "segment"),
  and counts / shares of yes-no fields.
* ``diagnose_unanswerable`` - when nothing can be computed, say exactly which terms do not exist in this dataset,
  what the dataset does contain, and which questions it can answer.

Every number comes from the frame. Nothing is guessed: ambiguous matches are dropped rather than picked.
"""
from __future__ import annotations

import difflib
import math
import re
from collections import Counter

import numpy as np
import pandas as pd

from app.engine.qa_calc import _AGG_LABEL, _fmt, _pick_group_agg, _result, _table, _top_n, classify_columns

# Words that describe a kind of field rather than a business concept; matching on them alone is never enough.
GENERIC_COLUMN_WORDS = {
    "amount", "date", "time", "type", "status", "code", "number", "num", "count", "value", "name", "total", "id", "flag",
    "level", "category", "group", "rate", "key", "ref", "text", "desc", "description", "year", "month", "day",
}
STATUS_NAME_WORDS = ("status", "outcome", "result", "decision", "state", "stage", "churn", "disposition", "resolution", "flag")
YES_VALUES = {"yes", "y", "true", "t", "1"}
NO_VALUES = {"no", "n", "false", "f", "0"}
GENERIC_VALUES = YES_VALUES | NO_VALUES | {"none", "other", "unknown", "n/a", "na", "null", "nan", "all"}

RATE_RE = re.compile(r"\b(rates?|percent\w*|percentage|proportion|share|ratio|fraction|likelihood|probability|chance|risk)\b|%")
COUNT_RE = re.compile(r"\b(how many|number of|count of|count)\b")
COMPARE_RE = re.compile(r"\b(compare\w*|versus|vs|differ\w*|difference|between)\b")
RANK_HIGH_RE = re.compile(r"\b(highest|largest|biggest|most|top|best|greatest|maximum|max|more)\b")
RANK_LOW_RE = re.compile(r"\b(lowest|smallest|least|bottom|worst|minimum|min|fewest|less)\b")
SEGMENT_RE = re.compile(r"\b(segments?|groups?|categor(?:y|ies)|kinds?|classes|class|types?|bands?|brackets?|buckets?|ranges?)\b")
BIN_RE = re.compile(r"\b(groups?|bands?|brackets?|buckets?|ranges?|cohorts?)\b")
MEASURE_CONTEXT_RE = re.compile(r"\b(total|sum|average|avg|mean|median|largest|biggest|highest|lowest|smallest|maximum|minimum|top|bottom|amount|size|worth|value)\b")
VOCABULARY = {
    "which", "what", "who", "whom", "whose", "when", "where", "why", "how", "many", "much", "is", "are", "was", "were", "be", "been",
    "the", "a", "an", "of", "for", "to", "in", "on", "at", "by", "per", "with", "without", "from", "and", "or", "that", "this", "these",
    "those", "there", "their", "has", "have", "had", "do", "does", "did", "me", "my", "our", "us", "we", "you", "it", "its", "than",
    "over", "under", "across", "each", "every", "all", "any", "some", "show", "tell", "give", "find", "list", "get", "make", "can",
    "could", "would", "should", "will", "about", "between", "among", "into", "as", "if", "then", "not", "no", "more", "less", "most",
    "least", "highest", "lowest", "largest", "smallest", "biggest", "top", "bottom", "best", "worst", "average", "mean", "median",
    "total", "sum", "number", "count", "rate", "percent", "percentage", "proportion", "share", "ratio", "overall", "compare",
    "comparison", "difference", "versus", "vs", "segment", "segments", "group", "groups", "category", "categories", "type", "types",
    "dataset", "data", "record", "records", "row", "rows", "value", "values", "high", "low", "risk", "elevated", "bring", "brings",
    "file", "files", "come", "comes", "contribute", "contributes", "generate", "generates", "driven", "drive", "drives", "look",
    "looks", "far", "now", "currently", "current", "overall",
}


# --------------------------------------------------------------------------- text helpers
def _split_words(text) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(text))
    return [w.lower() for w in re.findall(r"[A-Za-z0-9]+", spaced)]


_SUFFIXES = ("ations", "ation", "ments", "ment", "ings", "ing", "ions", "ion", "ers", "er", "ies", "ied", "ed", "es", "s")


def stem(word: str) -> str:
    w = str(word).lower()
    for suffix in _SUFFIXES:
        if w.endswith(suffix) and len(w) - len(suffix) >= 3:
            return w[: -len(suffix)] + ("y" if suffix in ("ies", "ied") else "")
    return w


def _lcp(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def stems_match(a: str, b: str) -> bool:
    if a == b:
        return True
    shortest = min(len(a), len(b))
    return shortest >= 4 and _lcp(a, b) >= max(4, math.ceil(0.8 * shortest))


def question_stems(question: str) -> list[str]:
    return [stem(w) for w in _split_words(question)]


def _in_question(word_stem: str, qstems: list[str]) -> int | None:
    for i, q in enumerate(qstems):
        if stems_match(word_stem, q):
            return i
    return None


def _is_binary_yes_no(series: pd.Series) -> str | None:
    """Return the label that means 'yes' when the column only holds yes/no-like values."""
    values = series.dropna().astype("string").str.strip().unique().tolist()
    lowered = {str(v).lower() for v in values}
    if len(lowered) == 2 and lowered <= (YES_VALUES | NO_VALUES) and lowered & YES_VALUES and lowered & NO_VALUES:
        return next(v for v in values if str(v).lower() in YES_VALUES)
    return None


# --------------------------------------------------------------------------- resolution
def resolve_columns(frame: pd.DataFrame, question: str) -> list[dict]:
    """Columns the question refers to, in the order mentioned.

    ``how`` is ``full`` (every word of the name is in the question), ``partial`` (a distinctive word that belongs to
    exactly one column), or ``numeric_hint`` (a word shared by several columns, resolved to the only numeric one
    because the question asks for an amount-like figure). Anything ambiguous is dropped.
    """
    qstems = question_stems(question)
    low = question.lower()
    kinds = classify_columns(frame)
    word_columns: Counter = Counter()
    col_words: dict[str, list[str]] = {}
    for col in frame.columns:
        words = [stem(w) for w in _split_words(col)]
        col_words[col] = words
        for w in set(words):
            word_columns[w] += 1
    found: dict[str, dict] = {}
    for col, words in col_words.items():
        if not words:
            continue
        positions = [_in_question(w, qstems) for w in words]
        if all(p is not None for p in positions):
            found[col] = {"col": col, "how": "full", "pos": min(positions), "words": set(words)}
    covered = {w for info in found.values() for w in info["words"]}
    for col, words in col_words.items():
        if col in found or not words:
            continue
        hits = [(w, _in_question(w, qstems)) for w in words if _in_question(w, qstems) is not None]
        distinctive = [(w, p) for w, p in hits if w not in GENERIC_COLUMN_WORDS and len(w) >= 3 and w not in covered]
        unique = [(w, p) for w, p in distinctive if word_columns[w] == 1]
        if unique:
            found[col] = {"col": col, "how": "partial", "pos": min(p for _, p in unique), "words": {w for w, _ in unique}}
    # A word shared by several columns ("claim" in ClaimDate / ClaimAmount / ClaimStatus) -> the numeric one,
    # but only when the question is asking for an amount-like figure and nothing else claimed that word.
    wants_measure = bool(MEASURE_CONTEXT_RE.search(low)) and not (COUNT_RE.search(low) or RATE_RE.search(low))
    if wants_measure:
        already = {w for info in found.values() for w in info["words"]}
        shared = {}
        for col, words in col_words.items():
            for w in words:
                if w not in GENERIC_COLUMN_WORDS and len(w) >= 3 and word_columns[w] > 1 and w not in already:
                    p = _in_question(w, qstems)
                    if p is not None:
                        shared.setdefault(w, []).append((col, p))
        for w, items in shared.items():
            numeric = [(c, p) for c, p in items if c in kinds["numeric"]]
            if len(numeric) == 1 and numeric[0][0] not in found and not any(c in found for c, _ in items):
                found[numeric[0][0]] = {"col": numeric[0][0], "how": "numeric_hint", "pos": numeric[0][1], "words": {w}}
    # Drop a column whose words are a strict subset of another matched column's words. Aggregator words
    # ("total", "average") that merely phrase the question do not count: "total of monthly charges" is MonthlyCharges,
    # not TotalCharges.
    cols = list(found.values())
    agg_words = {stem(w) for w in ("total", "average", "avg", "mean", "median", "sum", "maximum", "minimum", "max", "min")}
    core = lambda info: info["words"] - agg_words or info["words"]
    cols = [c for c in cols if not any(core(c) < core(o) for o in cols if o is not c)]
    return sorted(cols, key=lambda c: c["pos"])


def resolve_values(frame: pd.DataFrame, question: str, categorical: list[str], skip_columns: set[str] | None = None) -> list[dict]:
    """Category values named in the question: ``{col, value, pos}`` (stem-aware: 'rejection' -> 'Rejected')."""
    qstems = question_stems(question)
    skip_columns = skip_columns or set()
    out = []
    for col in categorical:
        if col in skip_columns:
            continue
        series = frame[col].dropna()
        if series.empty or series.nunique() > 200:
            continue
        if _is_binary_yes_no(series):
            continue   # handled as a yes/no field, not a value mention
        matches = []
        for value in series.astype("string").str.strip().unique().tolist():
            if str(value).lower() in GENERIC_VALUES:
                continue
            tokens = [stem(w) for w in _split_words(value)]
            if not tokens or all(len(t) < 3 for t in tokens):
                continue
            positions = [_in_question(t, qstems) for t in tokens if len(t) >= 2]
            if positions and all(p is not None for p in positions):
                matches.append(((len(tokens), sum(len(t) for t in tokens)), value, min(positions)))
        # drop a value whose words are only part of a longer matched value ("One year" inside "Two year" is not)
        for score, value, pos in sorted(matches, key=lambda m: -m[0][1]):
            vt = {stem(w) for w in _split_words(value)}
            if any(vt < {stem(w) for w in _split_words(o["value"])} for o in out if o["col"] == col):
                continue
            out.append({"col": col, "value": str(value), "pos": pos})
    return sorted(out, key=lambda v: v["pos"])


def _one_per_column(values: list[dict]) -> list[dict]:
    seen, out = set(), []
    for v in sorted(values, key=lambda v: v["pos"]):
        if v["col"] not in seen:
            seen.add(v["col"])
            out.append(v)
    return out


# --------------------------------------------------------------------------- calculation helpers
def _binned(series: pd.Series) -> pd.Series:
    """Quantile bands with readable labels ('18–34') for a numeric column used as a segment."""
    s = pd.to_numeric(series, errors="coerce")
    if s.nunique(dropna=True) <= 8:
        return s.astype("string")
    try:
        _, edges = pd.qcut(s.dropna(), q=5, retbins=True, duplicates="drop")
    except ValueError:
        return s.astype("string")
    edges = np.unique(np.round(edges).astype(int)) if (s.dropna() % 1 == 0).all() else np.unique(np.round(edges, 2))
    if len(edges) < 3:
        return s.astype("string")
    labels = []
    for i in range(len(edges) - 1):
        lo = edges[i] if i == 0 else edges[i] + (1 if (s.dropna() % 1 == 0).all() else 0)
        labels.append(f"{_fmt(lo)}–{_fmt(edges[i + 1])}")
    return pd.cut(s, bins=edges, labels=labels, include_lowest=True).astype("string")


def _apply_value_filters(frame: pd.DataFrame, filters: list[tuple[str, str]]):
    out, described = frame, []
    for col, value in filters:
        out = out[out[col].astype("string").str.strip() == value]
        described.append(f"{col} = {value}")
    return out, described


def _min_group(n: int) -> int:
    return max(5, int(n * 0.005))


def _status_score(col: str, nunique: int) -> tuple:
    named = any(w in col.lower() for w in STATUS_NAME_WORDS)
    return (1 if named else 0, -nunique)


def _auto_dimensions(frame: pd.DataFrame, kinds: dict, exclude: set[str]) -> list[str]:
    out = []
    for col in kinds["categorical"]:
        if col in exclude:
            continue
        n = frame[col].nunique(dropna=True)
        if 2 <= n <= 30:
            out.append(col)
    return out


_TIME_WORDS = {"month", "year", "quarter", "week", "weekday", "day", "date", "time", "period"}


def _names_missing_dimension(low: str, frame: pd.DataFrame, cols: list[dict], values: list[dict]) -> str | None:
    """If the question says 'by <thing>' / 'which <thing>' and <thing> is not in this dataset, return it.

    The planner must never swap in a different split (e.g. Category for 'products') and present it as the answer.
    """
    resolved = {s for c in cols for s in c["words"]} | {stem(w) for v in values for w in _split_words(v["value"])}
    generic = {stem(w) for w in VOCABULARY} | {stem(w) for w in _TIME_WORDS} | {stem(w) for w in ("customer", "client", "person", "people", "item", "order", "policy", "claim", "record")}
    all_column_stems = {stem(w) for col in frame.columns for w in _split_words(col)}
    patterns = (r"\b(?:by|per|across|for each|each)\s+(?:the\s+)?([a-z][a-z\-]+)", r"\bwhich\s+([a-z][a-z\-]+)",
                r"\b(?:top|bottom|best|worst)\s+(?:\d+\s+)?([a-z][a-z\-]+)")
    for pattern in patterns:
        for m in re.finditer(pattern, low):
            word = m.group(1)
            st = stem(word)
            if st in generic or st in resolved or word in VOCABULARY:
                continue
            if any(stems_match(st, cs) for cs in all_column_stems):
                continue
            return word
    return None


def names_missing_dimension(frame: pd.DataFrame, question: str) -> str | None:
    """Public check: does the question ask to split/rank by something this dataset does not contain?"""
    kinds = classify_columns(frame)
    cols = resolve_columns(frame, question)
    values = resolve_values(frame, question, kinds["categorical"])
    return _names_missing_dimension(str(question).lower(), frame, cols, values)


def _wants_lowest(low: str) -> bool:
    return bool(RANK_LOW_RE.search(low)) and not RANK_HIGH_RE.search(low)


# --------------------------------------------------------------------------- handlers
def _rate_answer(frame, q, low, kinds, cols, values, n_total):
    """'What is the rejection rate by policy type?', 'settlement rate for auto policies', 'what % of claims are rejected?'"""
    if not RATE_RE.search(low) or COUNT_RE.search(low) and not re.search(r"\b(percent\w*|percentage|rate|share|proportion)\b", low):
        return None
    cat_cols = [c["col"] for c in cols if c["col"] in kinds["categorical"]]
    # Event = the category whose rate is asked for. Prefer status-like columns, then the one with fewest values.
    event = None
    values = _one_per_column(values)
    for c in cat_cols:                       # "return rate in the North region": the yes/no field is the event
        yes = _is_binary_yes_no(frame[c].dropna())
        if yes:
            event = (c, yes, "yes")
            break
    if event is None and values:
        ranked = sorted(values, key=lambda v: _status_score(v["col"], frame[v["col"]].nunique()), reverse=True)
        event = (ranked[0]["col"], ranked[0]["value"], "value")
    if event is None:
        return None
    ev_col, ev_val, ev_kind = event
    filters = [(v["col"], v["value"]) for v in values if v["col"] != ev_col]
    scope, filter_desc = _apply_value_filters(frame, filters)
    scope = scope[scope[ev_col].notna()]
    if scope.empty:
        return None
    ev_mask = scope[ev_col].astype("string").str.strip() == ev_val
    n_scope, n_event = len(scope), int(ev_mask.sum())
    overall = n_event / n_scope * 100
    label = f"{ev_col} = {ev_val}"
    where = f" where {' and '.join(filter_desc)}" if filter_desc else ""
    # Dimension to split by: named column, banded numeric ("age group"), or the best split when asked for a "segment".
    named_dims = [c["col"] for c in cols if c["col"] in kinds["categorical"] and c["col"] != ev_col and c["col"] not in {f[0] for f in filters}]
    numeric_dims = [c["col"] for c in cols if c["col"] in kinds["numeric"] and BIN_RE.search(low)]
    wants_split = bool(named_dims or numeric_dims or SEGMENT_RE.search(low) or RANK_HIGH_RE.search(low) or RANK_LOW_RE.search(low) or re.search(r"\b(by|per|across|for each)\b", low))
    base_ev = [f"Event: {label}{where}.", f"Records in scope with a recorded {ev_col}: {n_scope:,}.", f"Matching records: {n_event:,} ({overall:.1f}%)."]
    missing = int(frame[ev_col].isna().sum())
    limitations = [f"{missing:,} rows with no recorded {ev_col} are excluded."] if missing else []
    if not wants_split:
        return _result(q, f"{label} for {overall:.1f}% of records{where} ({n_event:,} of {n_scope:,} with a recorded {ev_col}).", base_ev,
                       f"share of rows with {label}{where}, among rows with a recorded {ev_col}", "A descriptive share of the recorded values.", limitations,
                       [_table(f"{ev_col} breakdown{where}", [ev_col, "Records", "Share (%)"],
                               [{ev_col: str(k), "Records": int(v), "Share (%)": round(int(v) / n_scope * 100, 2)} for k, v in scope[ev_col].astype("string").str.strip().value_counts().items()])],
                       method="category_share", sample=n_scope, recommendation="Break this share down by the segments that matter to see where it concentrates.")
    candidates: list[tuple[str, pd.Series]] = [(d, scope[d].astype("string").str.strip()) for d in named_dims[:1]] or \
        [(d, _binned(scope[d])) for d in numeric_dims[:1]]
    auto = False
    if not candidates:
        if _names_missing_dimension(low, frame, cols, values):
            return None
        auto = True
        exclude = {ev_col} | {f[0] for f in filters}
        scored = []
        for d in _auto_dimensions(scope, kinds, exclude):
            g = pd.DataFrame({"d": scope[d].astype("string").str.strip(), "e": ev_mask}).dropna().groupby("d")["e"].agg(["sum", "count"])
            g = g[g["count"] >= _min_group(n_scope)]
            if len(g) >= 2:
                rates = g["sum"] / g["count"] * 100
                scored.append((float(rates.max() - rates.min()), d))
        if not scored:
            return None
        scored.sort(reverse=True)
        candidates = [(scored[0][1], scope[scored[0][1]].astype("string").str.strip())]
        others = [f"{d} (spread {s:.1f} pts)" for s, d in scored[1:4]]
        if others:
            base_ev.append("Other splits checked, ranked by how much the rate differs between groups: " + "; ".join(others) + ".")
    dim, dim_series = candidates[0]
    work = pd.DataFrame({"d": dim_series, "e": ev_mask}).dropna()
    g = work.groupby("d")["e"].agg(["sum", "count"])
    minimum = _min_group(n_scope)
    small = int((g["count"] < minimum).sum())
    g = g[g["count"] >= minimum]
    if len(g) < 2:
        return None
    g["rate"] = g["sum"] / g["count"] * 100
    ordered = g.sort_values(["rate", "count"], ascending=[_wants_lowest(low), False])
    lead_name, lead = ordered.index[0], ordered.iloc[0]
    other_name, other = ordered.index[-1], ordered.iloc[-1]
    top_n, _ = _top_n(q)
    word = "lowest" if _wants_lowest(low) else "highest"
    answer = (f"By {dim}, {lead_name} has the {word} {label} rate{where}: {lead['rate']:.1f}% ({int(lead['sum']):,}/{int(lead['count']):,}); "
              f"{other_name} has the {'highest' if word == 'lowest' else 'lowest'} at {other['rate']:.1f}% ({int(other['sum']):,}/{int(other['count']):,}). "
              f"Overall: {overall:.1f}% ({n_event:,}/{n_scope:,}).")
    ev = base_ev + [f"{i + 1}. {k}: {r['rate']:.1f}% ({int(r['sum']):,}/{int(r['count']):,})" for i, (k, r) in enumerate(ordered.head(top_n or 10).iterrows())]
    if auto:
        limitations.append(f"You asked about a segment without naming one, so the {dim} split with the widest spread was used.")
        if float(g["rate"].max() - g["rate"].min()) < 3:
            answer += f" Note: rates differ by only {float(g['rate'].max() - g['rate'].min()):.1f} points across {dim}, so no group really stands out."
    if small:
        limitations.append(f"{small} {dim} group(s) with fewer than {minimum} records were left out because their rates are unstable.")
    limitations.append("Rates describe observed groups and do not show that the group causes the outcome.")
    return _result(q, answer, ev, f"share of rows with {label}{where} within each {dim}, among rows with a recorded {ev_col}",
                   "Observed rate differences between groups; the gap is descriptive, not causal.", limitations,
                   [{"type": "bar", "dimension": dim, "metric": f"{label} rate (%)"},
                    _table(f"{label} rate by {dim}", [dim, "Matching records", "Records", "Rate (%)"],
                           [{dim: str(k), "Matching records": int(r["sum"]), "Records": int(r["count"]), "Rate (%)": round(float(r["rate"]), 2)} for k, r in ordered.iterrows()])],
                   method="category_rate_by_segment", sample=n_scope,
                   recommendation=f"Investigate the {lead_name} group and compare relevant drivers before testing an intervention." if word == "highest" else f"Compare what {lead_name} does differently from higher-rate groups.")


def _compare_answer(frame, q, low, kinds, cols, values, n_total):
    """'Compare claim amount for settled and rejected claims' -> the measure for each named category side by side."""
    measures = [c["col"] for c in cols if c["col"] in kinds["numeric"]]
    if not measures:
        return None
    by_col: dict[str, list[str]] = {}
    for v in values:
        by_col.setdefault(v["col"], [])
        if v["value"] not in by_col[v["col"]]:
            by_col[v["col"]].append(v["value"])
    # all named values of one column, or one value against the rest when the question compares
    target = next((c for c, vals in by_col.items() if len(vals) >= 2), None)
    if target is None:
        target = next((c for c, vals in by_col.items() if COMPARE_RE.search(low)), None)
        if target is None:
            return None
    measure = measures[0]
    agg, explicit = _pick_group_agg(q, "mean")
    work = frame[[target, measure]].copy()
    work[measure] = pd.to_numeric(work[measure], errors="coerce")
    work[target] = work[target].astype("string").str.strip()
    work = work.dropna()
    names = by_col[target]
    if len(names) >= 2:
        groups = {n: work.loc[work[target] == n, measure] for n in names}
    else:
        groups = {names[0]: work.loc[work[target] == names[0], measure], f"All other {target} values": work.loc[work[target] != names[0], measure]}
    groups = {k: v for k, v in groups.items() if len(v)}
    if len(groups) < 2:
        return None
    stats = {k: (float(getattr(v, agg)()), float(v.median()), int(len(v))) for k, v in groups.items()}
    keys = list(stats)
    a, b = keys[0], keys[1]
    diff = stats[a][0] - stats[b][0]
    pct = None if stats[b][0] == 0 else diff / abs(stats[b][0]) * 100
    label = f"{_AGG_LABEL[agg]} {measure}"
    answer = f"{label} by {target}: " + "; ".join(f"{k} {_fmt(s[0])} (n = {s[2]:,})" for k, s in stats.items()) + f". {a} is {_fmt(abs(diff))} {'higher' if diff > 0 else 'lower' if diff < 0 else 'equal'} than {b}" + (f" ({pct:+.1f}%)." if pct is not None else ".")
    ev = [f"{k}: {_AGG_LABEL[agg].lower()} {measure} {_fmt(s[0])}, median {_fmt(s[1])}, n = {s[2]:,}" for k, s in stats.items()]
    lim = [f"{len(frame) - len(work):,} rows with a missing {target} or {measure} were excluded."] if len(frame) - len(work) else []
    if not explicit:
        lim.append("No aggregation was named, so the average was used.")
    lim.append("A difference between groups does not show that one group causes the other.")
    return _result(q, answer, ev, f"{agg} of {measure} for each named {target} group", "Descriptive comparison of observed groups.", lim,
                   [_table(f"{label} by {target}", [target, label, f"Median {measure}", "Records"],
                           [{target: k, label: round(s[0], 4), f"Median {measure}": round(s[1], 4), "Records": s[2]} for k, s in stats.items()])],
                   method="group_comparison", sample=int(sum(s[2] for s in stats.values())))


def _measure_by_segment(frame, q, low, kinds, cols, values, n_total):
    """'average premium by region', 'which channel brings the most premium', 'which age group files the largest claims'."""
    numeric_in_cols = [c for c in cols if c["col"] in kinds["numeric"]]
    filter_cols = {v["col"] for v in values}     # "for Two year contracts": a filter on Contract, not a split by it
    cat_dims = [c["col"] for c in cols if c["col"] in kinds["categorical"] and c["col"] not in filter_cols]
    measures = [c["col"] for c in numeric_in_cols]
    band_dim = None
    if BIN_RE.search(low) and numeric_in_cols:
        if len(numeric_in_cols) < 2:
            return None          # a band of a single numeric column with no measure is not a segment ranking
        band_dim, measures = numeric_in_cols[0]["col"], [numeric_in_cols[1]["col"]]   # "age group ... claims"
    if not measures:
        return None
    measure = measures[0]
    filters = [(v["col"], v["value"]) for v in _one_per_column(values) if v["col"] not in cat_dims]
    scope, filter_desc = _apply_value_filters(frame, filters)
    where = f" where {' and '.join(filter_desc)}" if filter_desc else ""
    if filters and not (cat_dims or band_dim or re.search(r"\b(by|per|across|for each)\b", low)):
        return None          # a filtered single aggregate is answered by the generic calculation path
    asks_split = bool(cat_dims or band_dim or SEGMENT_RE.search(low) or re.search(r"\b(by|per|across|for each)\b", low))
    wants_ranking = bool(RANK_HIGH_RE.search(low) or RANK_LOW_RE.search(low))
    if not asks_split:
        return None
    auto = False
    if band_dim:
        dim, dim_series = band_dim, _binned(scope[band_dim])
    elif cat_dims:
        dim, dim_series = cat_dims[0], scope[cat_dims[0]].astype("string").str.strip()
    elif SEGMENT_RE.search(low) or wants_ranking:
        if _names_missing_dimension(low, frame, cols, values):
            return None
        auto = True
        best = None
        values_num = pd.to_numeric(scope[measure], errors="coerce")
        for d in _auto_dimensions(scope, kinds, {measure} | {f[0] for f in filters}):
            g = pd.DataFrame({"d": scope[d].astype("string").str.strip(), "v": values_num}).dropna().groupby("d")["v"].agg(["mean", "count"])
            g = g[g["count"] >= _min_group(len(scope))]
            if len(g) >= 2 and abs(g["mean"].mean()) > 0:
                spread = float((g["mean"].max() - g["mean"].min()) / abs(g["mean"].mean()))
                if best is None or spread > best[0]:
                    best = (spread, d)
        if best is None:
            return None
        dim, dim_series = best[1], scope[best[1]].astype("string").str.strip()
    else:
        return None
    work = pd.DataFrame({"d": dim_series, "v": pd.to_numeric(scope[measure], errors="coerce")}).dropna()
    if work.empty:
        return None
    default_agg = "mean" if auto or re.search(r"\b(rate|price|score|rating|age|ratio|margin|discount|tenure|duration)\b", " ".join(_split_words(measure))) else "sum"
    agg, explicit = _pick_group_agg(q, default_agg)
    g = work.groupby("d")["v"].agg(["sum", "mean", "median", "count"])
    minimum = _min_group(len(work)) if auto else 1
    g = g[g["count"] >= minimum]
    if g.empty:
        return None
    main = {"sum": "sum", "mean": "mean", "median": "median", "max": "mean", "min": "mean"}[agg]
    ordered = g.sort_values(main, ascending=_wants_lowest(low))
    label = f"{_AGG_LABEL[agg if agg in ('sum', 'mean', 'median') else 'mean']} {measure}"
    label_text = label[0].lower() + label[1:] if label[:1].isupper() and label.split()[0] in _AGG_LABEL.values() else label
    lead, tail = ordered.index[0], ordered.index[-1]
    word = "lowest" if _wants_lowest(low) else "highest"
    if wants_ranking:
        answer = f"By {dim}, {lead} has the {word} {label_text}{where}: {_fmt(ordered.iloc[0][main])} (n = {int(ordered.iloc[0]['count']):,})."
    else:
        answer = (f"{label} by {dim}{where}: {lead} is {'lowest' if _wants_lowest(low) else 'highest'} at {_fmt(ordered.iloc[0][main])} "
                  f"and {tail} is {'highest' if _wants_lowest(low) else 'lowest'} at {_fmt(ordered.iloc[-1][main])} ({len(ordered)} groups).")
    top_n, _ = _top_n(q)
    ev = [f"{i + 1}. {k}: {_fmt(r[main])} (total {_fmt(r['sum'])}, average {_fmt(r['mean'])}, n = {int(r['count']):,})" for i, (k, r) in enumerate(ordered.head(top_n or 10).iterrows())]
    if main == "sum" and (work["v"] >= 0).all() and g["sum"].sum() > 0:
        ev.append(f"{lead} contributes {float(ordered.iloc[0]['sum']) / float(g['sum'].sum()) * 100:.1f}% of the total {measure}.")
    lim = []
    alt = "mean" if main == "sum" else "sum"
    alt_lead = g.sort_values(alt, ascending=_wants_lowest(low)).index[0]
    if alt_lead != lead and main in ("sum", "mean"):
        ev.append(f"Ranked by {'average' if alt == 'mean' else 'total'} instead, {alt_lead} leads ({_fmt(g.loc[alt_lead, alt])}): the order depends on whether volume or per-record size matters.")
    if auto:
        lim.append(f"You asked about a segment without naming one, so the {dim} split with the widest spread was used and groups are compared on their average.")
    if not explicit and not auto:
        lim.append(f"No aggregation was named, so the {'total' if main == 'sum' else 'average'} was used.")
    dropped = len(scope) - len(work)
    if dropped:
        lim.append(f"{dropped:,} rows with a missing {dim} or {measure} were excluded.")
    if int(ordered.iloc[0]["count"]) < 10:
        lim.append(f"The leading group has only {int(ordered.iloc[0]['count'])} rows, so its figure may be unstable.")
    means = g["mean"]
    rel_spread = float((means.max() - means.min()) / abs(means.mean())) if len(means) > 1 and means.mean() else 0.0
    if auto and rel_spread < 0.05:
        answer += f" Note: the groups' averages differ by only {rel_spread * 100:.1f}%, so no {dim} group really stands out."
        lim.insert(0, f"Average {measure} varies by under 5% across {dim} groups; treat this ranking as noise rather than a finding.")
    lim.append("Observed group-level aggregates; they describe the data and do not explain causes.")
    return _result(q, answer, ev, f"{agg if agg in ('sum', 'mean', 'median') else 'mean'} of {measure} grouped by {dim}{where}",
                   "Observed group-level aggregates; they describe the data and do not explain causes.", lim,
                   [{"type": "bar", "dimension": dim, "metric": label},
                    _table(f"{label} by {dim}", [dim, f"Total {measure}", f"Average {measure}", "Records"],
                           [{dim: str(k), f"Total {measure}": round(float(r["sum"]), 4), f"Average {measure}": round(float(r["mean"]), 4), "Records": int(r["count"])} for k, r in ordered.head(50).iterrows()])],
                   method="measure_by_segment", sample=len(work),
                   recommendation=f"Check whether the {dim} differences persist after allowing for volume and period.")


def _yes_no_count(frame, q, low, kinds, cols, values, n_total):
    """'How many smokers are there?', 'what share of customers are smokers?' - a yes/no field named in the question."""
    if not (COUNT_RE.search(low) or RATE_RE.search(low) or re.search(r"\bwhich\b.*\b(are|have|has|is|were|use|uses)\b", low)):
        return None
    for c in cols:
        col = c["col"]
        yes = _is_binary_yes_no(frame[col].dropna()) if col in kinds["categorical"] else None
        if not yes and col in kinds["numeric"]:
            from app.engine.recommend import is_binary_flag
            if is_binary_flag(frame[col]):
                yes = "1"
        if not yes:
            continue
        negated = bool(re.search(r"\b(non|not|without|no)\b[-\s]*" + re.escape(_split_words(col)[0][:4]), low))
        series = frame[col].dropna().astype("string").str.strip()
        n = len(series)
        if not n:
            return None
        yes_n = int((series.str.lower().isin(YES_VALUES | {"1.0"})).sum())
        count = n - yes_n if negated else yes_n
        label = f"{col} = {'No' if negated else yes}"
        miss = int(frame[col].isna().sum())
        return _result(q, f"{count:,} of {n:,} records with a recorded {col} have {label} ({count / n * 100:.1f}%).",
                       [f"Matching records: {count:,}.", f"Records with a recorded {col}: {n:,}.", f"Share: {count / n * 100:.1f}%."],
                       f"count of rows with {label}", "Counts of recorded values; rows with no value are excluded from the percentage.",
                       [f"{miss:,} rows with no recorded {col} are excluded."] if miss else [], method="yes_no_count", sample=n)
    return None


def _period_ranking(frame, q, low, kinds, cols, values, n_total):
    """'Which month had the highest revenue?', 'which year has the most orders?' - rank calendar periods."""
    m = re.search(r"\b(?:which|what)\s+(month|year|quarter|week|weekday|day of the week|day)\b", low)
    if not m or not (RANK_HIGH_RE.search(low) or RANK_LOW_RE.search(low)):
        return None
    unit = m.group(1)
    dates = [c["col"] for c in cols if c["col"] in kinds["datetime"]] or kinds["datetime"][:1]
    if not dates:
        return None
    date_col = dates[0]
    measures = [c["col"] for c in cols if c["col"] in kinds["numeric"]]
    filters = [(v["col"], v["value"]) for v in _one_per_column(values)]
    scope, filter_desc = _apply_value_filters(frame, filters)
    where = f" where {' and '.join(filter_desc)}" if filter_desc else ""
    stamp = pd.to_datetime(scope[date_col], errors="coerce")
    keys = {"month": stamp.dt.strftime("%Y-%m"), "year": stamp.dt.strftime("%Y"), "quarter": stamp.dt.to_period("Q").astype("string"),
            "week": stamp.dt.to_period("W").astype("string"), "weekday": stamp.dt.day_name(), "day of the week": stamp.dt.day_name(), "day": stamp.dt.strftime("%Y-%m-%d")}[unit]
    if measures:
        measure = measures[0]
        default_agg = "mean" if re.search(r"\b(rate|price|score|rating|age|ratio|margin|discount)\b", " ".join(_split_words(measure))) else "sum"
        agg, explicit = _pick_group_agg(q, default_agg)
        work = pd.DataFrame({"k": keys, "v": pd.to_numeric(scope[measure], errors="coerce")}).dropna()
        main = agg if agg in ("sum", "mean", "median") else "mean"
        g = work.groupby("k")["v"].agg(["sum", "mean", "median", "count"])
        label = f"{_AGG_LABEL[main]} {measure}"
    else:
        work = pd.DataFrame({"k": keys}).dropna()
        g = work.groupby("k").size().to_frame("count")
        g["sum"] = g["count"]
        main, label, explicit = "sum", "Records", True
    if len(g) < 2:
        return None
    ordered = g.sort_values(main, ascending=_wants_lowest(low))
    lead, last = ordered.index[0], ordered.index[-1]
    word = "lowest" if _wants_lowest(low) else "highest"
    lim = [f"{len(scope) - len(work):,} rows with a missing {date_col} or value were excluded."] if len(scope) - len(work) else []
    if unit in ("month", "year", "quarter", "week") and len(g) > 2:
        counts = g["count"]
        edge_low = [p for p in (g.index[0], g.index[-1]) if counts[p] < counts.median() * 0.6]
        if edge_low:
            lim.append(f"Period(s) {', '.join(map(str, edge_low))} hold far fewer records than typical and may be incomplete, which can distort a total.")
    if not explicit:
        lim.append(f"No aggregation was named, so the {'total' if main == 'sum' else 'average'} was used.")
    answer = f"{lead} has the {word} {label[0].lower() + label[1:] if label.split()[0] in _AGG_LABEL.values() else label}{where}: {_fmt(ordered.iloc[0][main])} (n = {int(ordered.iloc[0]['count']):,}); {last} has the {'highest' if word == 'lowest' else 'lowest'} at {_fmt(ordered.iloc[-1][main])}."
    ev = [f"{i + 1}. {k}: {_fmt(r[main])} (n = {int(r['count']):,})" for i, (k, r) in enumerate(ordered.head(10).iterrows())]
    return _result(q, answer, ev, f"{main} of {measures[0] if measures else 'rows'} grouped by {date_col} ({unit}){where}", "Observed totals per calendar period; seasonal or partial-period effects are not adjusted for.", lim,
                   [_table(f"{label} by {unit}", [unit.capitalize(), label, "Records"], [{unit.capitalize(): str(k), label: round(float(r[main]), 4), "Records": int(r["count"])} for k, r in g.sort_index().iterrows()][:200])],
                   method="period_ranking", sample=len(work))


HANDLERS = (_period_ranking, _rate_answer, _compare_answer, _measure_by_segment, _yes_no_count)


def plan_answer(frame: pd.DataFrame, question: str) -> dict | None:
    """Answer with the first handler whose preconditions hold; ``None`` when the question needs something else."""
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return None
    q = str(question).strip()
    low = q.lower()
    kinds = classify_columns(frame)
    cols = resolve_columns(frame, q)
    values = resolve_values(frame, q, kinds["categorical"])
    # A value that is really just a word of a resolved column name ("type", "region") is not a category mention.
    values = [v for v in values if not any(stems_match(stem(v["value"].lower()), stem(w)) for c in cols for w in _split_words(c["col"]) if c["col"] == v["col"])]
    for handler in HANDLERS:
        try:
            result = handler(frame, q, low, kinds, cols, values, len(frame))
        except Exception:   # a handler must never take the whole report down
            result = None
        if result:
            return result
    return None


# --------------------------------------------------------------------------- diagnostics
def _unresolved_terms(frame: pd.DataFrame, question: str, cols: list[dict], values: list[dict]) -> list[str]:
    covered = {s for c in cols for s in c["words"]}
    value_stems = {stem(w) for v in values for w in _split_words(v["value"])}
    all_column_stems = {stem(w) for col in frame.columns for w in _split_words(col)}
    vocabulary = {stem(w) for w in VOCABULARY}
    seen, out, run = set(), [], []

    def flush():
        if run:
            out.append(" ".join(run))
            run.clear()

    for raw in re.findall(r"[A-Za-z][A-Za-z0-9\-]*", question):
        word = raw.lower().strip("-")
        st = stem(word)
        unresolved = not (len(word) < 3 or word in VOCABULARY or st in vocabulary or st in covered or st in value_stems
                          or any(stems_match(st, cs) for cs in all_column_stems))
        if unresolved and st not in seen:
            seen.add(st)
            run.append(raw)
        else:
            flush()
    flush()
    return out


def diagnose_unanswerable(frame: pd.DataFrame, question: str) -> dict:
    """Explain precisely why a question cannot be answered from this dataset and what can be asked instead."""
    q = str(question).strip()
    kinds = classify_columns(frame)
    cols = resolve_columns(frame, q)
    values = resolve_values(frame, q, kinds["categorical"])
    missing_terms = _unresolved_terms(frame, q, cols, values)
    absent = _names_missing_dimension(q.lower(), frame, cols, values)
    if absent and not any(absent in t.lower() for t in missing_terms):
        missing_terms.insert(0, absent)
    norm_columns = {re.sub(r"[^a-z0-9]", "", c.lower()): c for c in frame.columns}
    did_you_mean = {}
    for term in missing_terms:
        match = difflib.get_close_matches(re.sub(r"[^a-z0-9]", "", term), list(norm_columns), n=1, cutoff=0.78)
        if match:
            did_you_mean[term] = norm_columns[match[0]]
    numeric = [c for c in kinds["numeric"]][:6]
    categorical = [c for c in kinds["categorical"] if 2 <= frame[c].nunique(dropna=True) <= 12][:8]
    dates = kinds["datetime"][:3]
    status_cols = [c for c in categorical if any(w in c.lower() for w in STATUS_NAME_WORDS)]
    suggestions: list[str] = []
    if numeric:
        suggestions.append(f"What is the total {numeric[0]}?")
    if numeric and categorical:
        dim = next((c for c in categorical if c not in status_cols), categorical[0])
        suggestions.append(f"Which {dim} has the highest average {numeric[0]}?")
    for sc in status_cols[:1]:
        top_value = frame[sc].dropna().astype("string").str.strip().value_counts().index[0]
        other = next((c for c in categorical if c != sc), None)
        suggestions.append(f"What percentage of records have {sc} {top_value}?")
        if other:
            suggestions.append(f"Which {other} has the highest {top_value} rate?")
    if dates and numeric:
        suggestions.append(f"How has {numeric[0]} changed over time?")
    parts = []
    if re.search(r"\b(cause[ds]?|why|reason|because|due to|responsible|root cause)\b", q.lower()):
        parts.append("This asks for a cause. A dataset of observed records can show which groups differ (associations), but not why; "
                     "no causal claim has been made.")
    elif missing_terms:
        shown = ", ".join(f"“{t}”" for t in missing_terms[:4])
        parts.append(f"This dataset has no field or category value matching {shown}.")
    elif not missing_terms:
        parts.append("The question could not be matched to a calculation the dataset supports (the fields it names were found, but not a defined way to combine them).")
    for term, col in did_you_mean.items():
        parts.append(f"“{term}” looks similar to the field {col}.")
    related = ""
    if status_cols and re.search(r"\b(rate|risk|churn|highest|lowest|segment|likely|percent\w*|share)\b", q.lower()):
        sc = status_cols[0]
        vc = frame[sc].dropna().astype("string").str.strip().value_counts()
        related = f" The closest outcome field is {sc} ({', '.join(f'{k} {int(v) / int(vc.sum()) * 100:.1f}%' for k, v in vc.head(4).items())}); ask about one of those values if that is what you meant."
    parts.append("Nothing has been inferred or substituted." + related)
    inventory = []
    if numeric:
        inventory.append("Numeric fields: " + ", ".join(numeric))
    for c in (status_cols + [c for c in categorical if c not in status_cols])[:5]:
        vc = frame[c].dropna().astype("string").str.strip().value_counts()
        inventory.append(f"{c}: " + ", ".join(f"{k} {int(v) / int(vc.sum()) * 100:.1f}%" for k, v in vc.head(4).items()))
    if dates:
        inventory.append("Date fields: " + ", ".join(dates))
    return {
        "answer": " ".join(parts), "missing_terms": missing_terms, "did_you_mean": did_you_mean,
        "evidence": inventory, "suggested_questions": suggestions[:4],
        "recommendation": ("Try asking: " + " · ".join(suggestions[:3])) if suggestions else "Review the field inventory and specify the outcome, measure and comparison dimension needed to answer this question.",
    }
