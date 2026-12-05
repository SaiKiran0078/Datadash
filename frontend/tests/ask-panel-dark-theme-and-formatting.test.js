import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { plural, formatChartValue, isPercentLabel } from "../src/utils.js";

const css = await readFile(new URL("../src/styles/index.css", import.meta.url), "utf8");
const workbench = await readFile(new URL("../src/components/ModelingWorkbench.jsx", import.meta.url), "utf8");

test("every light-only on-screen component has an aurora (dark) override", () => {
  for (const cls of [".assistant-answer", ".prompt-chip", ".pivot-result", ".count-pill", ".pivot-field-chip", ".pivot-guidance.warning", ".dashboard-generate", ".quality-card", ".step-index", ".icon-button"]) {
    assert.ok(css.includes(`:root[data-theme="aurora"] ${cls}`), `missing dark-theme rule for ${cls}`);
  }
});

test("the Ask answer card keeps readable light text on its dark background", () => {
  const rule = css.match(/:root\[data-theme="aurora"\] \.assistant-answer\s*\{([^}]*)\}/)?.[1] || "";
  assert.match(rule, /color:\s*#e8effc/i);
  assert.doesNotMatch(rule, /background:[^;]*#f/i, "answer card must not use a light background in the dark theme");
  assert.match(css, /:root\[data-theme="aurora"\]\s*\{\s*color-scheme:\s*dark/);
});

test("Ask panel uses the calculation-backed /ask endpoint and skips ID columns in suggestions", () => {
  assert.match(workbench, /api\.post\(`\/datasets\/\$\{dataset\.id\}\/ask`/);
  assert.match(workbench, /promptCategory/);
  assert.match(workbench, /ID_LIKE/);
});

test("plural() uses singular for exactly one item", () => {
  assert.equal(plural(1, "recommendation"), "1 recommendation");
  assert.equal(plural(0, "recommendation"), "0 recommendations");
  assert.equal(plural(6, "priority insight"), "6 priority insights");
});

test("chart values keep precision for small numbers and add % for rates", () => {
  assert.equal(formatChartValue(0.1623), "0.162");
  assert.equal(formatChartValue(0.16), "0.16");
  assert.equal(formatChartValue(42.7, { percent: true }), "42.7%");
  assert.equal(formatChartValue(1869), "1,869");
  assert.equal(formatChartValue(null), "");
  assert.equal(isPercentLabel("Churn rate (%)"), true);
  assert.equal(isPercentLabel("Records"), false);
});

test("print styles replace canvases with undistorted images and stop clipping pivot tables", () => {
  assert.match(css, /\.chart-box canvas\.has-print-image\s*\{\s*display:\s*none/);
  assert.match(css, /object-fit:\s*contain/);
  assert.match(css, /\.dashboard-pdf-report \.dashboard-pivot-card\s*\{\s*grid-column:\s*1 \/ -1/);
});

test("question cards explain unanswerable questions and offer answerable ones", async () => {
  const workflow = await readFile(new URL("../src/pages/AnalystWorkflow.jsx", import.meta.url), "utf8");
  assert.match(workflow, /Not in this dataset/);
  assert.match(workflow, /Questions this dataset can answer/);
  assert.match(workflow, /function cleanQuestion/);
  assert.match(workbench, /Not answerable from this dataset/);
});
