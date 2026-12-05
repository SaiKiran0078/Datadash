# Q&A engine

Questions are answered by **calculation on the dataset**, never by searching insight titles.

```
question → intent → column resolution → value/numeric filters → calculation → validation → structured answer
```

Implemented in `backend/app/engine/qa_calc.py`; `question_analysis.analyze_business_questions` calls it
after its specialised paths (declared row grain, period findings, category counts, outcome rates) and before
reporting "insufficient evidence". Exposed interactively at `POST /api/datasets/{id}/ask`.

| Intent | Example | Calculation |
|---|---|---|
| Dataset description | "What does this dataset contain?" | rows, columns, type/missing/distinct per column |
| Row count (+ filters) | "How many records have Carrier Slow?" | count, with the matched filter and share of all rows |
| Numeric condition | "How many have weight_kg greater than 20?" | count with `>`, `<`, `≥`, `≤` |
| Aggregate | "What is the average Cost?" | mean / median / sum / min / max of a numeric column |
| Grouped ranking / top-N | "Top 3 Warehouse by Cost" | group → aggregate → sort, with n and contribution % |
| Frequency | "Which Carrier is most common?" | value counts, share of recorded values |
| Distribution | "Distribution of weight_kg" | median, mean, range, std, quartiles, IQR outliers, skew |
| Correlation | "Relationship between A and B" | Pearson r, Spearman ρ, n, approx. 95% CI |
| Trend | "How did Cost change over time?" | period aggregate, first→last % change, peak/trough |
| Missing / distinct | "How many unique Warehouse?" | null / distinct counts |

## Rules the engine follows
* Columns are matched from the words in their names; values from the distinct values of categorical columns. No column name, industry or target is hard-coded.
* Every answer states the **calculation**, **sample size**, excluded (missing) rows, and limitations.
* "highest/lowest" in a grouped question ranks groups (it does not take a row maximum); if no aggregation is named, the default used is disclosed.
* A change/trend question with **no date column returns no answer** rather than a substitute aggregate.
* If nothing defensible can be computed the function returns `None` and the report says so.
* Correlation answers always carry the "association, not causation" limitation.

## Known limits
Single-column filters per category, one measure per question, no multi-condition `or`, no joins, English only.
Percent change is relative to the first period; percentage-point changes are not mixed with it.


## 6.0.29 — question planning layer (`engine/qa_plan.py`)

Resolution
- Columns are matched by stem, so "rejection" finds *Rejected*, "smokers" finds *Smoker*, "claims" finds *Claim…* fields.
  A partial name ("premium" → PremiumAmount) resolves only when exactly one column owns the distinctive word; a word shared
  by several columns ("claim") resolves to the single numeric one only when the question asks for an amount.
  Aggregator words ("total of monthly charges") never pull in a column such as TotalCharges.
- Category values named in the question (stem-aware, several per column) become filters or comparison groups.

Handlers (first that applies wins; every figure is computed from the frame)
1. period ranking — "which month had the highest revenue?"
2. rate / share of a category — overall, inside a filtered scope, or by a named / banded ("age group") / auto-chosen segment
3. comparison of named categories — "compare claim amount for settled and rejected claims"
4. measure by segment — "average premium by region", "which channel brings the most premium"
5. yes/no and 0/1 fields — "how many smokers", "what percentage are senior citizens"

Guard rails
- A split the dataset does not contain ("top 3 products") is never replaced by a different one.
- An automatically chosen segment is disclosed, and rankings whose groups differ by under 5% (3 points for rates) are labelled noise.
- Causal questions ("why", "what caused") are answered with what the data can show, never a causal claim.

When nothing can be computed the answer names the exact terms the dataset lacks, the closest outcome field, what the
dataset contains and up to four questions it *can* answer (`missing_terms`, `suggested_questions`).
`tests/test_qa_accuracy.py` checks 19 question shapes on three datasets against independent pandas calculations.
