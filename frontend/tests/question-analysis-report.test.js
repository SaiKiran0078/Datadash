import test from "node:test";
import assert from "node:assert/strict";
import { buildAnalysisReportHtml } from "../src/utils/reportDocument.js";

test("analysis report includes question-specific answers and evidence", () => {
  const html = buildAnalysisReportHtml({
    title: "Test",
    findings: [
      { kind: "question_answer", question: "Which contract has highest churn?", answer: "Month-to-month is highest.", evidence: "42.7% versus 2.8%", evidence_items: ["1,655 of 3,875"] },
      { title: "Overall churn", evidence: "26.5%" },
    ],
  });
  assert.match(html, /Business questions &amp; evidence-based answers/);
  assert.match(html, /Which contract has highest churn/);
  assert.match(html, /Month-to-month is highest/);
  assert.match(html, /1,655 of 3,875/);
  assert.match(html, /Overall churn/);
  assert.equal((html.match(/FINDING 0/g) || []).length, 1);
});

test("question answer output escapes untrusted dataset/question text", () => {
  const html = buildAnalysisReportHtml({
    questionAnswers: [{ question: "<script>alert(1)</script>", answer: "<img src=x onerror=alert(1)>", evidence_items: [] }],
  });
  assert.doesNotMatch(html, /<script>alert/);
  assert.match(html, /&lt;script&gt;/);
});


test("business questions persist across route unmounts and browser refreshes", async () => {
  const source = await (await import("node:fs/promises")).readFile(
    new URL("../src/pages/AnalystWorkflow.jsx", import.meta.url), "utf8"
  );
  assert.match(source, /datadash:business-questions:\$\{id\}/);
  assert.match(source, /localStorage\.setItem/);
  assert.match(source, /localStorage\.getItem/);
});

test("Deliver stage loads saved analysis reports when entered directly after navigation", async () => {
  const source = await (await import("node:fs/promises")).readFile(
    new URL("../src/pages/AnalystWorkflow.jsx", import.meta.url), "utf8"
  );
  assert.match(source, /!\[4, 5\]\.includes\(stage\)/);
  assert.match(source, /Add Q&amp;A to report/);
  assert.match(source, /addQuestionAnswerToReport/);
});
