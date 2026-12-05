"""Question-led, evidence-first descriptive answers for analyst workflows."""
from __future__ import annotations

import re
import pandas as pd

from app.engine.qa_calc import answer_question
from app.engine.qa_plan import diagnose_unanswerable, names_missing_dimension, plan_answer, resolve_values
from app.engine.recommend import AVERAGE_NAMES


STOP = {"which","what","where","when","does","do","did","are","is","the","and","for","with","from","that","this","their","there","could","would","should","customer","customers","business","data","dataset","most","how","many","much","between","about","who","will","can","have","has","been","than","over","under","per","into","across","groups","group","types","type"}
OUTCOME_TERMS = ("churn", "attrition", "default", "fraud", "conversion", "outcome", "status", "target", "response", "claim", "cancel", "renew")


def _norm(value):
    return re.sub(r"[^a-z0-9]+", "", str(value).lower())


def _find_outcome(frame):
    cols = list(frame.columns)
    # Prefer well-known binary outcome fields and avoid arbitrary two-value dimensions.
    for term in OUTCOME_TERMS:
        for col in cols:
            n = _norm(col)
            if term in n and frame[col].dropna().nunique() == 2:
                return col
    for col in cols:
        n = _norm(col)
        if n in {"churn","attrition","defaulted","isfraud","converted","conversionstatus","target","outcome"} and frame[col].dropna().nunique() <= 2:
            return col
    return None


def _positive_mask(series):
    vals = series.astype("string").str.strip().str.lower()
    positives = {"yes","true","1","churned","churn","left","attrited","default","defaulted","fraud","converted","positive","y"}
    uniques = set(vals.dropna().unique().tolist())
    chosen = [v for v in uniques if v in positives]
    if not chosen and len(uniques) == 2:
        # For numeric 0/1, use 1; for other labels avoid guessing.
        if uniques <= {"0","1"}:
            chosen = ["1"]
    return vals.isin(chosen), chosen


def _fmt_pct(x):
    return f"{x:.1f}%"


_LEAD_WORDS = {"what", "which", "who", "whom", "whose", "is", "are", "was", "were", "the", "a", "an", "of", "for", "to", "does", "do", "did", "there", "that", "this", "me", "show", "tell", "please", "how"}
_COMPARE_TERMS = ("differ", "compare", "comparison", "versus", " vs", "between", "relationship", "associated", "correlat", "impact", "affect", "influence", "driver")


def question_key(question):
    """Order-insensitive fingerprint so 'what is X?' and 'X' count as the same question."""
    words = [w for w in re.findall(r"[a-z0-9]+", str(question).lower()) if w not in _LEAD_WORDS]
    return " ".join(sorted(set(words)))


def clean_question(text):
    """Trim a typed question: surrounding space, a leading 'Q1.' label or stray punctuation ('. which ...')."""
    return re.sub(r"^(?:q\s*\d+\s*[.):\-–]\s*)?[^A-Za-z0-9]*", "", str(text).strip(), flags=re.I).strip()


def dedupe_questions(questions):
    """Drop repeated questions (case, punctuation and filler-word insensitive), keeping the first wording."""
    seen, out = set(), []
    for item in questions or []:
        text = clean_question(item)
        key = question_key(text)
        if not text or key in seen:
            continue
        seen.add(key)
        out.append(text)
    return out


def _category_mentions(frame, question_norm, columns):
    """(column, value) pairs whose full category label is named in the question (longest labels first)."""
    found = []
    for col in columns:
        try:
            values = frame[col].dropna().astype("string").str.strip().unique().tolist()
        except Exception:
            continue
        for value in values:
            vn = _norm(value)
            if len(vn) < 4 or vn in {"true", "false", "none", "unknown", "other", "nophoneservice"}:
                continue
            if vn in question_norm and _norm(col) != vn:
                found.append((col, str(value)))
    found.sort(key=lambda item: -len(_norm(item[1])))
    return found


def _segment_rates(frame, outcome, dimension, positive):
    valid = frame[[outcome, dimension]].dropna()
    if valid.empty:
        return []
    mask, labels = _positive_mask(valid[outcome])
    if not labels:
        return []
    rows = []
    for value, group in valid.groupby(dimension, dropna=False, sort=False):
        gmask = mask.loc[group.index]
        n = len(group)
        positives = int(gmask.sum())
        rows.append({"segment": str(value), "records": n, "positive": positives, "rate": positives / n * 100 if n else 0})
    return sorted(rows, key=lambda x: (-x["rate"], -x["records"]))


def analyze_business_questions(
    frame: pd.DataFrame,
    questions: list[str],
    row_grain: str = "",
    existing_findings: list[dict] | None = None,
) -> list[dict]:
    """Answer each question from direct calculations and already-computed analysis evidence.

    Existing findings are only linked when the question explicitly names their measure and
    asks about the same kind of period movement. Unrelated findings are never reused.
    """
    if not isinstance(frame, pd.DataFrame):
        return []
    outcome = _find_outcome(frame)
    answers = []
    numeric = [c for c in frame.select_dtypes(include="number").columns if c != outcome]
    categorical = [
        c for c in frame.columns
        if c != outcome
        and (
            pd.api.types.is_object_dtype(frame[c].dtype)
            or pd.api.types.is_string_dtype(frame[c].dtype)
            or isinstance(frame[c].dtype, pd.CategoricalDtype)
            or pd.api.types.is_bool_dtype(frame[c].dtype)
        )
        and 2 <= frame[c].nunique(dropna=True) <= 30
    ]
    # Direct category-count questions can target high-cardinality text fields too;
    # keep the low-cardinality restriction for segment analysis, not counting.
    count_dimensions = [
        c for c in frame.columns
        if c != outcome
        and (
            pd.api.types.is_object_dtype(frame[c].dtype)
            or pd.api.types.is_string_dtype(frame[c].dtype)
            or isinstance(frame[c].dtype, pd.CategoricalDtype)
            or pd.api.types.is_bool_dtype(frame[c].dtype)
        )
        and frame[c].nunique(dropna=True) >= 1
    ]
    for idx, question in enumerate(questions, 1):
        q = str(question).strip()
        qn = _norm(q)
        tokens = [t for t in re.findall(r"[a-z][a-z0-9_]{2,}", q.lower()) if t not in STOP]
        chosen_dimension = next((c for c in categorical if _norm(c) in qn or any(_norm(c) in _norm(tok) or _norm(tok) in _norm(c) for tok in tokens if len(tok) > 3)), None)
        lower = q.lower()
        asks_category_count = any(phrase in lower for phrase in ("how many", "number of", "count of", "count how many", "how much")) or bool(re.search(r"\b(count|number)\b", lower))
        if chosen_dimension is None and asks_category_count:
            chosen_dimension = next((c for c in count_dimensions if _norm(c) in qn or any(_norm(c) in _norm(tok) or _norm(tok) in _norm(c) for tok in tokens if len(tok) > 3)), None)
        if chosen_dimension is None and any(word in lower for word in ("segment", "segments", "group", "groups", "factor", "factors")):
            candidates = []
            if outcome:
                for col in categorical:
                    grouped = _segment_rates(frame.loc[frame[outcome].notna()], outcome, col, None)
                    if len(grouped) >= 2:
                        candidates.append((grouped[0]["rate"] - grouped[-1]["rate"], col))
            if candidates:
                chosen_dimension = max(candidates, key=lambda item: item[0])[1]
        matched_measures = [c for c in numeric if _norm(c) in qn]
        chosen_measure = matched_measures[0] if matched_measures else None
        qa = {"id": f"question-{idx}", "question": q, "status": "insufficient_evidence", "answer": "", "evidence": [], "interpretation": "", "limitations": [], "visuals": [], "recommendation": ""}

        # Unit-of-analysis questions must use the analyst's declared row grain rather
        # than trying to infer a measure/dimension match from question keywords.
        asks_grain = any(term in lower for term in ("unit of analysis", "one row", "each row", "row represent", "row represents", "grain"))
        if asks_grain and str(row_grain or "").strip():
            declared = str(row_grain).strip()
            grain_label = re.sub(r"^(?:(?:one|each|a)\s+row\s+)?(?:represents?|is|per)\s+", "", declared, flags=re.I).strip(" .,:;-") or declared
            grain_label = re.sub(r"^(?:the|a|an)\s+", "", grain_label, flags=re.I).strip() or declared
            grain_norm = _norm(grain_label)
            grain_col = next((c for c in frame.columns if _norm(c) and (_norm(c) in grain_norm or grain_norm in _norm(c))), None)
            evidence = [f"Analyst-declared row grain: {grain_label}.", f"Dataset rows: {len(frame):,}."]
            limitations = []
            if grain_col:
                distinct = int(frame[grain_col].nunique(dropna=True))
                non_null = int(frame[grain_col].notna().sum())
                repeated_excess = max(0, non_null - distinct)
                evidence.extend([f"Identifier field: {grain_col}.", f"Distinct non-missing {grain_col} values: {distinct:,} of {non_null:,} non-missing rows."])
                if repeated_excess:
                    limitations.append(f"There are {repeated_excess:,} rows beyond the distinct {grain_col} count; inspect repeated identifiers before treating the data as strictly one row per {grain_label}.")
                answer_text = f"The analyst-defined unit of analysis is one {grain_label}. The dataset contains {len(frame):,} rows and {distinct:,} distinct non-missing {grain_col} values."
                if repeated_excess:
                    answer_text += f" That is {repeated_excess:,} more rows than distinct identifiers, so the declared grain is not strictly one row per {grain_label} until repeated identifiers are explained."
            else:
                answer_text = f"The analyst supplied the unit of analysis as: {declared}. The dataset contains {len(frame):,} rows. The field inventory does not identify a matching key to independently validate uniqueness, so this remains an analyst-provided definition."
                limitations.append("No matching identifier column was found to validate the declared grain.")
            qa.update(status="evidence_available", answer=answer_text, evidence=evidence,
                      interpretation="The row grain is reported from analyst-provided context and checked against a matching identifier when one is available; it is not silently inferred.",
                      limitations=limitations or ["The identifier check does not establish whether repeated identifiers are valid multiple records or data errors."],
                      recommendation="Confirm the business key and decide whether repeated identifiers represent legitimate multiple records or duplicates.")

        # Reuse a precomputed period finding only when the question names its exact
        # measure and asks about a decline/increase/trend. This keeps Q&A consistent
        # with the same date field, aggregation, and partial-period caveats as Insights.
        asks_period_change = any(term in lower for term in ("fell", "fall", "dropped", "drop", "decreased", "decrease", "declined", "decline", "increased", "increase", "rose", "trend", "over time", "change"))
        if qa["status"] != "evidence_available" and asks_period_change:
            matched_period = next((item for item in (existing_findings or [])
                                   if item.get("type") == "period_change"
                                   and item.get("measure")
                                   and _norm(item.get("measure")) in qn), None)
            if matched_period:
                title = str(matched_period.get("title") or "")
                detail = str(matched_period.get("evidence") or "")
                impact = str(matched_period.get("impact") or "")
                answer_text = f"{title}. {detail}"
                if impact:
                    answer_text += f" {impact}"
                qa.update(status="evidence_available", answer=answer_text,
                          evidence=[title, detail, impact] if impact else [title, detail],
                          interpretation="This answer uses the same precomputed period comparison as the report's Insights section, including its date field, aggregation and completeness caveats.",
                          limitations=["The latest period may be incomplete; use the period coverage and record-volume comparison before interpreting the change as underlying business performance."],
                          recommendation=str(matched_period.get("action") or f"Review the period-level {matched_period.get('measure')} values and compare a complete equivalent period."))

        # Count questions about a named category must be answered from the
        # categorical distribution itself (not the binary-outcome/segment-rate
        # path below). Example: "how many ClaimStatus are Rejected?".
        asks_category_count = any(phrase in lower for phrase in (
            "how many", "number of", "count of", "count how many", "how much"
        )) or bool(re.search(r"\b(count|number)\b", lower))
        if qa["status"] != "evidence_available" and asks_category_count and chosen_dimension:
            series = frame[chosen_dimension]
            non_null = series.dropna()
            value_counts = non_null.astype("string").str.strip().value_counts(dropna=False)
            question_norm = _norm(q)
            matched_category = next(
                (str(value) for value in sorted(value_counts.index.astype(str), key=len, reverse=True)
                 if _norm(value) and _norm(value) in question_norm),
                None,
            )
            if matched_category is not None:
                count = int(value_counts.get(matched_category, 0))
                denominator = int(len(non_null))
                share = (count / denominator * 100) if denominator else 0.0
                missing = int(series.isna().sum())
                answer_text = (
                    f"{count:,} records have {chosen_dimension} = {matched_category} "
                    f"out of {denominator:,} records with a recorded {chosen_dimension} "
                    f"({share:.1f}%)."
                )
                evidence = [
                    f"Category: {chosen_dimension} = {matched_category}.",
                    f"Matching records: {count:,}.",
                    f"Records with a recorded {chosen_dimension}: {denominator:,}.",
                    f"Share of recorded {chosen_dimension} values: {share:.1f}%.",
                ]
                if missing:
                    evidence.append(f"Missing {chosen_dimension} values excluded from denominator: {missing:,}.")
                qa.update(
                    status="evidence_available",
                    answer=answer_text,
                    evidence=evidence,
                    interpretation=(
                        f"This is a direct count of the requested category in {chosen_dimension}; "
                        "the percentage uses non-missing values in that field as its denominator."
                    ),
                    limitations=([
                        f"Missing {chosen_dimension} values excluded from the denominator: {missing:,} rows."
                    ] if missing else []),
                    visuals=[{
                        "type": "table",
                        "title": f"{chosen_dimension} category count",
                        "columns": [chosen_dimension, "Records", "Share of recorded values (%)"],
                        "rows": [
                            {chosen_dimension: str(value), "Records": int(value_counts[value]),
                             "Share of recorded values (%)": round(int(value_counts[value]) / denominator * 100, 2) if denominator else 0}
                            for value in value_counts.index
                        ],
                    }],
                    recommendation=(
                        f"Review the {matched_category} records in {chosen_dimension} and compare their "
                        "characteristics with the other recorded categories to understand the operational context."
                    ),
                )

        # "Churn risk is elevated for Fiber optic": a named category plus the outcome field -> that category's rate
        # against everyone else and against the dataset-wide rate.
        other_value_mentions = resolve_values(frame, q, categorical, skip_columns={outcome} if outcome else None)
        outcome_named = bool(outcome) and (_norm(outcome) in qn or any(term in lower for term in OUTCOME_TERMS if term in _norm(outcome)))
        if qa["status"] != "evidence_available" and outcome and outcome_named and not asks_category_count:
            mention = next(iter(_category_mentions(frame.loc[frame[outcome].notna()], qn, categorical)), None)
            if mention:
                dim, category = mention
                valid = frame.loc[frame[outcome].notna() & frame[dim].notna(), [outcome, dim]]
                positive_mask, labels = _positive_mask(valid[outcome])
                if labels and len(valid):
                    in_group = valid[dim].astype("string").str.strip().eq(category)
                    n_in, n_out = int(in_group.sum()), int((~in_group).sum())
                    pos_in, pos_out = int((positive_mask & in_group).sum()), int((positive_mask & ~in_group).sum())
                    if n_in and n_out:
                        rate_in, rate_out = pos_in / n_in * 100, pos_out / n_out * 100
                        overall_n, overall_pos = len(valid), pos_in + pos_out
                        overall_rate = overall_pos / overall_n * 100
                        diff = rate_in - overall_rate
                        direction = "higher than" if diff > 0.05 else "lower than" if diff < -0.05 else "in line with"
                        rows = _segment_rates(valid, outcome, dim, None)
                        answer_text = (f"{dim} = {category}: the observed {outcome} rate is {rate_in:.1f}% ({pos_in:,}/{n_in:,}), "
                                       f"{direction} the dataset-wide rate of {overall_rate:.1f}% ({overall_pos:,}/{overall_n:,})"
                                       + (f" — a gap of {abs(diff):.1f} percentage points" if direction != "in line with" else "")
                                       + f". All other {dim} values combined: {rate_out:.1f}% ({pos_out:,}/{n_out:,}).")
                        qa.update(status="evidence_available", answer=answer_text,
                                  evidence=[f"Outcome field: {outcome}; positive values treated as {', '.join(labels)}.",
                                            f"{dim} = {category}: {pos_in:,}/{n_in:,} ({rate_in:.1f}%).",
                                            f"Other {dim} values: {pos_out:,}/{n_out:,} ({rate_out:.1f}%).",
                                            f"Dataset-wide: {overall_pos:,}/{overall_n:,} ({overall_rate:.1f}%)."],
                                  interpretation="This is a descriptive comparison of observed groups; it does not show that the category causes the outcome.",
                                  limitations=[f"Rows with a missing {outcome} or {dim} are excluded.", "Small groups can produce unstable rates; check the record counts."],
                                  visuals=[{"type": "table", "title": f"{outcome} rate by {dim}", "columns": [dim, "Positive outcomes", "Valid records", f"{outcome} rate (%)"],
                                            "rows": [{dim: r["segment"], "Positive outcomes": r["positive"], "Valid records": r["records"], f"{outcome} rate (%)": round(r["rate"], 2)} for r in rows]}],
                                  recommendation=f"Investigate the {category} group's experience and compare relevant drivers before testing a targeted intervention." if diff > 0.05 else f"Use the {category} group as a comparison point when investigating higher-{outcome} segments.")

        if qa["status"] != "evidence_available" and outcome:
            valid_outcome = frame[outcome].notna()
            positive, positive_labels = _positive_mask(frame.loc[valid_outcome, outcome])
            if positive_labels:
                base_n = int(valid_outcome.sum())
                base_pos = int(positive.sum())
                base_rate = base_pos / base_n * 100 if base_n else 0
                if chosen_dimension and outcome_named and any(w in lower for w in ("segment","group","category","highest","lowest","compare","which","type","where","rate","risk")):
                    rows = _segment_rates(frame.loc[valid_outcome], outcome, chosen_dimension, positive)
                    if rows:
                        high, low = rows[0], rows[-1]
                        high_segment, low_segment = high["segment"], low["segment"]
                        high_rate, low_rate = high["rate"], low["rate"]
                        high_positive, high_records = high["positive"], high["records"]
                        low_positive, low_records = low["positive"], low["records"]
                        evidence = [
                            f"Outcome field: {outcome}; positive values treated as {', '.join(positive_labels)}.",
                            f"Overall observed rate: {base_pos:,}/{base_n:,} ({_fmt_pct(base_rate)}).",
                            f"Highest observed {chosen_dimension} rate: {high_segment} — {high_positive:,}/{high_records:,} ({_fmt_pct(high_rate)}).",
                            f"Lowest observed {chosen_dimension} rate: {low_segment} — {low_positive:,}/{low_records:,} ({_fmt_pct(low_rate)}).",
                        ]
                        answer_text = "Among records with a recorded {}, {} has the highest observed outcome rate ({:.1f}%, {:,}/{:,}); {} has the lowest ({:.1f}%, {:,}/{:,}). The dataset-wide rate is {:.1f}% ({:,}/{:,}).".format(outcome, high_segment, high_rate, high_positive, high_records, low_segment, low_rate, low_positive, low_records, base_rate, base_pos, base_n)
                        if re.search(r"\b(lowest|least|smallest|fewest|best)\b", lower) and not re.search(r"\b(highest|most|largest|worst)\b", lower):
                            answer_text = "Among records with a recorded {}, {} has the lowest observed outcome rate ({:.1f}%, {:,}/{:,}); {} has the highest ({:.1f}%, {:,}/{:,}). The dataset-wide rate is {:.1f}% ({:,}/{:,}).".format(outcome, low_segment, low_rate, low_positive, low_records, high_segment, high_rate, high_positive, high_records, base_rate, base_pos, base_n)
                        next_step = "Investigate the {} segment's customer experience and test a targeted retention intervention against a comparable control group.".format(high_segment)
                        qa.update(status="evidence_available", answer=answer_text, evidence=evidence, interpretation="These are descriptive differences between observed groups, not causal effects or individual-level predictions.", limitations=["Rows with missing outcome or segment values are excluded from this comparison.", "Small groups can produce unstable rates; validate sample sizes and business context."], visuals=[{"type":"table","title":outcome + " rate by " + chosen_dimension,"columns":[chosen_dimension,"Positive outcomes","Valid records",outcome + " rate (%)"],"rows":[{chosen_dimension:row["segment"],"Positive outcomes":row["positive"],"Valid records":row["records"],outcome + " rate (%)":round(row["rate"],2)} for row in rows]}], recommendation=next_step)
                        if chosen_measure and (outcome_named or (any(t in lower for t in _COMPARE_TERMS) and not other_value_mentions)):
                            subset = frame.loc[valid_outcome, [outcome, chosen_measure]].copy()
                            subset[chosen_measure] = pd.to_numeric(subset[chosen_measure], errors="coerce")
                            groups = []
                            for label, g in subset.groupby(outcome):
                                vals = g[chosen_measure].dropna()
                                if len(vals):
                                    groups.append((str(label), len(vals), float(vals.mean()), float(vals.median())))
                            if len(groups) == 2:
                                evidence2 = [f"{label}: n={n:,}, mean={mean:,.2f}, median={med:,.2f}" for label,n,mean,med in groups]
                                qa.update(status="evidence_available", answer=f"For {chosen_measure}, the outcome groups have the following descriptive statistics: " + "; ".join(evidence2) + ". This compares observed values and does not show that the measure causes the outcome.", evidence=evidence2, interpretation="Mean and median are reported to show both average level and skew-sensitive central tendency.", limitations=["Only rows with both a recorded outcome and numeric value are included."], visuals=[{"type":"bar","dimension":outcome,"metric":f"Mean {chosen_measure}"}], recommendation=f"Review the {chosen_measure} distribution by {outcome} and test whether pricing or tenure interventions improve the outcome.")
                elif matched_measures and (outcome_named or (any(t in lower for t in _COMPARE_TERMS) and not other_value_mentions)):
                    comparisons = []
                    evidence = []
                    for measure in matched_measures:
                        subset = frame.loc[valid_outcome, [outcome, measure]].copy()
                        subset[measure] = pd.to_numeric(subset[measure], errors="coerce")
                        stats = []
                        for label, group in subset.groupby(outcome):
                            values = group[measure].dropna()
                            if len(values):
                                stats.append((str(label), len(values), float(values.mean()), float(values.median())))
                        if len(stats) == 2:
                            comparisons.append(f"{measure}: " + "; ".join(f"{label} n={n:,}, mean={mean:,.2f}, median={median:,.2f}" for label,n,mean,median in stats))
                            evidence.extend([f"{measure} — {label}: n={n:,}, mean={mean:,.2f}, median={median:,.2f}" for label,n,mean,median in stats])
                    if comparisons:
                        qa.update(status="evidence_available", answer="Descriptive comparison by recorded outcome: " + " | ".join(comparisons) + ". These are observed group differences, not proof that the measures cause the outcome.", evidence=evidence, interpretation="Each measure is compared independently using records with both a recorded outcome and a valid numeric value.", limitations=["Missing outcome and measure values are excluded separately for each measure.", "Group differences do not establish causation."], visuals=[{"type":"table","title":f"Outcome comparison — {measure}","columns":[outcome,"Valid records","Mean " + measure,"Median " + measure],"rows":[{outcome:label,"Valid records":n,"Mean " + measure:round(mean,2),"Median " + measure:round(median,2)} for label,n,mean,median in stats]} for measure in matched_measures], recommendation="Review these distributions alongside service usage, contract and customer-experience evidence before testing targeted interventions.")
        # "What is the churn rate?": the overall observed rate of the outcome field.
        if qa["status"] == "insufficient_evidence" and outcome and outcome_named and not chosen_dimension and re.search(r"\b(rate|percent\w*|proportion|share|how many|overall|what is|how much|total)\b", lower):
            valid = frame[outcome].notna()
            pos_mask, pos_labels = _positive_mask(frame.loc[valid, outcome])
            if pos_labels and int(valid.sum()):
                n_valid, n_pos = int(valid.sum()), int(pos_mask.sum())
                qa.update(status="evidence_available",
                          answer=f"The overall observed {outcome} rate is {n_pos / n_valid * 100:.1f}% ({n_pos:,} of {n_valid:,} records with a recorded {outcome}).",
                          evidence=[f"Outcome field: {outcome}; positive values treated as {', '.join(pos_labels)}.", f"Records with a recorded {outcome}: {n_valid:,}.", f"Positive records: {n_pos:,}."],
                          interpretation="This is the dataset-wide baseline against which segment rates should be compared.",
                          limitations=([f"{int((~valid).sum()):,} records with no recorded {outcome} are excluded."] if int((~valid).sum()) else []),
                          recommendation=f"Break the {outcome} rate down by the segments that matter to find where it is highest.")

        # Rates, comparisons, rankings and yes/no counts that need looser column/value matching than the legacy paths.
        if qa["status"] == "insufficient_evidence":
            try:
                planned = plan_answer(frame, q)
            except Exception:
                planned = None
            if planned:
                planned["id"] = qa["id"]
                qa = {**qa, **planned}

        # "What is the TotalCharges?": a bare question about one measure gets its full descriptive summary
        # (total where summing makes sense, average, median, range, completeness) rather than a guess.
        # If the question splits or ranks by something this dataset does not have ("top 3 products"), never answer
        # with a different split or an unrelated aggregate; fall through to the explanation.
        try:
            absent_dimension = names_missing_dimension(frame, q) if qa["status"] == "insufficient_evidence" else None
        except Exception:
            absent_dimension = None

        if qa["status"] == "insufficient_evidence" and not absent_dimension and len(matched_measures) == 1 and not chosen_dimension:
            measure = matched_measures[0]
            stripped = lower
            for name in {measure, re.sub(r"(?<=[a-z])(?=[A-Z])", " ", measure)}:
                stripped = stripped.replace(name.lower(), " ")
            explicit_aggregate = re.search(r"\b(total|sum|average|mean|median|max|maximum|min|minimum|highest|lowest|top|bottom|trend|growth|correlat\w*|by|per|each|fell|fall\w*|drop\w*|decreas\w*|declin\w*|increas\w*|rose|rise|change\w*|grow\w*|why|how much)\b", stripped)
            if not explicit_aggregate:
                values = pd.to_numeric(frame[measure], errors="coerce").dropna()
                if len(values):
                    additive = not AVERAGE_NAMES.search(measure)
                    missing = int(len(frame) - len(values))
                    lines = ([f"Total: {values.sum():,.2f}"] if additive else []) + [
                        f"Average: {values.mean():,.2f}", f"Median: {values.median():,.2f}",
                        f"Range: {values.min():,.2f} to {values.max():,.2f}", f"Valid records: {len(values):,} of {len(frame):,}"]
                    lead = (f"{measure} totals {values.sum():,.2f} across {len(values):,} records, averaging {values.mean():,.2f} (median {values.median():,.2f})."
                            if additive else f"{measure} averages {values.mean():,.2f} (median {values.median():,.2f}) across {len(values):,} records.")
                    qa.update(status="evidence_available", answer=lead, evidence=lines,
                              interpretation="Descriptive summary of the field over all records with a valid numeric value.",
                              limitations=([f"{missing:,} records have no valid {measure} and are excluded."] if missing else []),
                              recommendation=f"Compare {measure} across the segments that matter to the business to see where it is concentrated.")
        if qa["status"] == "insufficient_evidence" and not absent_dimension:
            # Generic, dataset-agnostic calculation path (counts, aggregates, rankings, trends, correlation).
            try:
                generic = answer_question(frame, q)
            except Exception:  # never let one question break the whole report
                generic = None
            if generic:
                generic["id"] = qa["id"]
                qa = {**qa, **generic}
        if qa["status"] == "insufficient_evidence":
            try:
                diag = diagnose_unanswerable(frame, q)
            except Exception:
                diag = None
            if diag:
                qa["answer"] = diag["answer"]
                qa["evidence"] = [f"Available in this dataset — {line}" for line in diag["evidence"]]
                qa["missing_terms"] = diag["missing_terms"]
                qa["suggested_questions"] = diag["suggested_questions"]
                qa["recommendation"] = diag["recommendation"]
            else:
                qa["answer"] = "This question cannot be answered reliably from the current automated evidence. No matching field/metric combination or defensible calculation was identified. Choose the relevant fields and build a targeted analysis rather than treating an unrelated finding as an answer."
                qa["recommendation"] = "Review the field inventory and specify the outcome, measure and comparison dimension needed to answer this question."
            qa["interpretation"] = "No answer has been inferred. The analyst should confirm field definitions, filters and the required comparison."
            qa["limitations"] = ["The question names something this dataset does not contain, or asks for a calculation it cannot support; no unrelated figure has been substituted."]
        answers.append(qa)
    return answers
