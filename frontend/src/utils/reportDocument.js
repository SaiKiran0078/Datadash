const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]));

const textWithBreaks = (value) => escapeHtml(value).replace(/\r?\n/g, "<br>");

/**
 * Build the single canonical analysis-report document used by HTML export and PDF printing.
 * Keeping both actions on this function prevents printing the surrounding workspace by mistake.
 */
export function buildAnalysisReportHtml({
  title,
  datasetName,
  audience,
  rowGrain,
  businessQuestion,
  executiveSummary,
  findings = [],
  questionAnswers = [],
  recommendations = [],
  dataQuality = null,
  datasetStats = null,
  generatedAt = new Date(),
  autoPrint = false,
} = {}) {
  const dateLabel = generatedAt instanceof Date
    ? generatedAt.toLocaleString()
    : String(generatedAt ?? "");
  const qaItems = questionAnswers.length ? questionAnswers : findings.filter((item) => item.kind === "question_answer");
  const businessFindings = findings.filter((item) => item.kind !== "question_answer");
  const questionMarkup = qaItems.map((item, index) => `
    <article class="question-answer">
      <div class="item-index">QUESTION ${String(index + 1).padStart(2, "0")} · ${escapeHtml(item.status === "evidence_available" ? "EVIDENCE AVAILABLE" : "INSUFFICIENT EVIDENCE")}</div>
      <h3>${escapeHtml(item.question || item.title || "Business question")}</h3>
      <p class="answer">${textWithBreaks(item.answer || item.evidence || "No answer was generated.")}</p>
      ${Array.isArray(item.evidence_items) && item.evidence_items.length ? `<h4>Evidence</h4><ul>${item.evidence_items.map((line) => `<li>${textWithBreaks(line)}</li>`).join("")}</ul>` : (item.evidence ? `<p>${textWithBreaks(item.evidence)}</p>` : "")}
      ${item.interpretation ? `<p>${textWithBreaks(item.interpretation)}</p>` : ""}
      ${(item.limitations || []).length ? `<p><strong>Limitations:</strong> ${textWithBreaks(item.limitations.join(" "))}</p>` : ""}
      ${item.recommendation ? `<p class="next-step"><strong>Suggested next step:</strong> ${textWithBreaks(item.recommendation)}</p>` : ""}
    </article>`).join("");

  const findingMarkup = businessFindings.map((finding, index) => `
    <article class="finding">
      <div class="item-index">FINDING ${String(index + 1).padStart(2, "0")}</div>
      <h3>${escapeHtml(finding.title || "Untitled finding")}</h3>
      ${finding.evidence ? `<p class="evidence">${textWithBreaks(finding.evidence)}</p>` : ""}
      ${finding.impact || finding.interpretation ? `<p>${textWithBreaks(finding.impact || finding.interpretation)}</p>` : ""}
      ${finding.action ? `<p class="next-step"><strong>Next step:</strong> ${textWithBreaks(finding.action)}</p>` : ""}
    </article>`).join("");

  const recommendationMarkup = recommendations.map((recommendation, index) => `
    <article class="recommendation">
      <div class="recommendation-top"><span class="item-index">ACTION ${String(index + 1).padStart(2, "0")}</span>
      <span class="priority priority-${escapeHtml(recommendation.priority || "medium")}">${escapeHtml(recommendation.priority || "medium")} priority</span></div>
      <h3>${escapeHtml(recommendation.title || "Untitled recommendation")}</h3>
      <p>${textWithBreaks(recommendation.action)}</p>
    </article>`).join("");

  const qualityRows = dataQuality?.missing_by_column || [];
  const qualityMarkup = `<section><h2>Data quality and preparation status</h2><div class="quality-grid">
    <div><strong>${escapeHtml(datasetStats?.rows ?? dataQuality?.rows_scanned ?? "Not available")}</strong><span>Rows in current dataset</span></div>
    <div><strong>${escapeHtml(datasetStats?.missing_cells ?? "Not available")}</strong><span>Missing cells</span></div>
    <div><strong>${escapeHtml(datasetStats?.duplicate_rows ?? "Not assessed")}</strong><span>Exact duplicate rows</span></div>
  </div><p><strong>Preparation status:</strong> Original dataset snapshot. No imputation or row deletion is performed by report generation; any earlier cleaning operations should be reviewed in the preparation history.</p>
  ${qualityRows.length ? `<table><thead><tr><th>Field</th><th>Missing values</th><th>Share of rows</th></tr></thead><tbody>${qualityRows.map((row) => `<tr><td>${escapeHtml(row.column)}</td><td>${escapeHtml(row.missing)}</td><td>${escapeHtml(row.pct)}%</td></tr>`).join("")}</tbody></table>` : "<p>No missing-value fields were reported by the analysis service.</p>"}
  <p class="muted">Missing values and potential duplicates are disclosed, not silently imputed or removed. Individual calculations may exclude rows only when a required value is unavailable; those exclusions should be stated with the relevant metric.</p></section>`;

  const autoPrintScript = autoPrint
    ? `<script>window.addEventListener("load",function(){window.focus();window.setTimeout(function(){window.print();},350);});<\/script>`
    : "";

  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>${escapeHtml(title || "Analysis report")}</title>
<style>
:root{color-scheme:light;--ink:#172033;--muted:#64748b;--accent:#655be0;--line:#dfe4ee;--soft:#f5f7fc}
*{box-sizing:border-box}
html{background:#eef1f7}
body{font:15px/1.65 Inter,"Segoe UI",Arial,sans-serif;max-width:960px;margin:32px auto;padding:0 28px 48px;color:var(--ink);background:#fff}
.report-header{padding:34px 38px 30px;background:linear-gradient(125deg,#172b4d,#243c68 68%,#1b5960);color:#fff;border-radius:18px;margin:0 0 24px}
.brand{font-size:11px;letter-spacing:.2em;font-weight:800;color:#c8c5ff;text-transform:uppercase}
h1{font-size:32px;line-height:1.2;margin:12px 0}
.subtitle{color:#e1e8f5;margin:0}
.meta-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:20px 0 0}
.meta-cell{border:1px solid #ffffff35;border-radius:9px;padding:9px 11px;min-width:0}
.meta-cell span{display:block;color:#cbd5e1;font-size:10px;text-transform:uppercase;letter-spacing:.1em}
.meta-cell strong{display:block;font-size:13px;overflow-wrap:anywhere}
section{margin:26px 0}
h2{font-size:19px;color:#27265a;margin:0 0 12px;padding-bottom:8px;border-bottom:1px solid var(--line)}
h3{font-size:16px;line-height:1.4;margin:5px 0 8px}
p{margin:7px 0}
.summary{background:var(--soft);border-left:4px solid var(--accent);padding:16px 18px;border-radius:0 10px 10px 0}
.question{padding:12px 15px;background:#fafbfe;border:1px solid var(--line);border-radius:10px}.question-answer{padding:16px;margin:12px 0;border:1px solid var(--line);border-radius:10px;background:#fafbfe;break-inside:avoid}.question-answer .answer{font-weight:600}.question-answer h4{margin:10px 0 4px;color:#3c4260}.question-answer ul{margin:4px 0;padding-left:22px}
.finding,.recommendation{padding:16px 0;border-bottom:1px solid var(--line);break-inside:avoid;page-break-inside:avoid}
.item-index{font-size:10px;letter-spacing:.13em;color:var(--accent);font-weight:800}
.evidence{font-weight:600}
.next-step{background:#f5f4ff;padding:10px 12px;border-radius:8px}
.recommendation-top{display:flex;justify-content:space-between;align-items:center;gap:12px}
.priority{font-size:10px;text-transform:uppercase;letter-spacing:.08em;font-weight:800;border-radius:20px;padding:4px 9px;background:#eef2ff;color:#4f46a5}
.priority-high{background:#fff0ee;color:#b42318}
.priority-low{background:#eef8f1;color:#18734a}
.empty{color:var(--muted);font-style:italic}.quality-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}.quality-grid div{padding:12px;border:1px solid var(--line);border-radius:9px;background:var(--soft)}.quality-grid strong,.quality-grid span{display:block}.quality-grid span{font-size:11px;color:var(--muted)}table{width:100%;border-collapse:collapse;margin:12px 0;font-size:13px}th,td{text-align:left;border-bottom:1px solid var(--line);padding:8px}.muted{color:var(--muted)} .muted{color:var(--muted)}
footer{border-top:1px solid var(--line);margin-top:34px;padding-top:14px;color:var(--muted);font-size:11px}
@page{size:A4;margin:16mm 15mm 17mm}
@media print{
  html,body{background:#fff!important}
  body{max-width:none;margin:0;padding:0;color:#172033;-webkit-print-color-adjust:exact;print-color-adjust:exact}
  .report-header{border-radius:0;margin:0 0 18px;break-inside:avoid;page-break-inside:avoid}
  h2{break-after:avoid;page-break-after:avoid}
  a{color:inherit;text-decoration:none}
  .finding,.recommendation{orphans:3;widows:3}
  footer{position:static}
}
@media screen and (max-width:640px){body{margin:0;padding:14px}.report-header{padding:24px 20px}.meta-grid{grid-template-columns:1fr}h1{font-size:26px}}
</style>
</head>
<body>
<header class="report-header">
  <div class="brand">DataDash · Insight Studio · Analyst report</div>
  <h1>${escapeHtml(title || "Analysis report")}</h1>
  <p class="subtitle">Evidence-led analysis for decision-making</p>
  <div class="meta-grid">
    <div class="meta-cell"><span>Dataset</span><strong>${escapeHtml(datasetName || "Not specified")}</strong></div>
    <div class="meta-cell"><span>Audience</span><strong>${escapeHtml(audience || "Not specified")}</strong></div>
    <div class="meta-cell"><span>Unit of analysis</span><strong>${escapeHtml(rowGrain || "Not specified")}</strong></div>
  </div>
</header>
<section><h2>Business questions</h2><div class="question">${textWithBreaks(businessQuestion || "Not provided — this report is exploratory. No business objective was supplied by the analyst.")}</div></section>
<section><h2>Executive summary</h2><div class="summary">${textWithBreaks(executiveSummary || "No executive summary provided.")}</div></section>
${qualityMarkup}
${qaItems.length ? `<section><h2>Business questions &amp; evidence-based answers</h2>${questionMarkup}</section>` : ""}
<section><h2>Key findings</h2>${findingMarkup || '<p class="empty">No findings have been added to this report.</p>'}</section>
<section><h2>Recommendations</h2>${recommendationMarkup || '<p class="empty">No recommendations have been added to this report.</p>'}</section>
<footer>Generated in DataDash Insight Studio · ${escapeHtml(dateLabel)}<br>Findings are descriptive. Validate business definitions, data quality, assumptions and operational context before acting. Correlation does not establish causation.</footer>
${autoPrintScript}
</body></html>`;
}

export function downloadAnalysisReport(html, filename = "analysis-report.html") {
  const blob = new Blob([html], { type: "text/html;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
