import { forwardRef } from "react";
import { Bar, Line, Pie, Scatter } from "react-chartjs-2";
import { PALETTE, formatChartValue, isPercentLabel } from "../utils.js";

/**
 * Draws one chart from the API's response shape:
 *   bar/line/pie/histogram -> { labels, datasets: [{label, data}] }
 *   scatter                -> { points: [{x, y}], meta: {x, y} }
 * `ref` is the Chart.js instance, used for "Download PNG" (ref.current.toBase64Image()).
 */
const valueLabels = {
  id: "valueLabels",
  afterDatasetsDraw(chart) {
    if (chart.config.type !== "bar" || chart.data.labels.length > 16) return;
    const { ctx } = chart;
    const horizontal = chart.options.indexAxis === "y";
    ctx.save(); ctx.font = "600 10px DM Sans, sans-serif"; ctx.fillStyle = "#65718a"; ctx.textAlign = horizontal ? "left" : "center";
    chart.data.datasets.forEach((dataset, i) => {
      const meta = chart.getDatasetMeta(i);
      meta.data.forEach((element, index) => {
        const value = dataset.data[index];
        if (value == null || !Number.isFinite(Number(value))) return;
        const pos = element.tooltipPosition();
        ctx.fillText(formatChartValue(value, { percent: isPercentLabel(dataset.label) }), horizontal ? pos.x + 6 : pos.x, horizontal ? pos.y + 3 : pos.y - 7);
      });
    });
    ctx.restore();
  },
};

const ChartView = forwardRef(function ChartView({ type, data, printMode = false, onPointClick }, ref) {
  if (!data) return <p className="muted">Loading chart...</p>;
  if (data.error) return <p className="error" role="alert">{data.error}</p>;

  const reportTextColor = printMode ? "#34445c" : "#64748b";
  const base = { responsive: true, maintainAspectRatio: false, devicePixelRatio: Math.max(2, typeof window === "undefined" ? 1 : window.devicePixelRatio || 1), color: reportTextColor, animation: { duration: printMode ? 0 : 500 },
    interaction: { intersect: false, mode: "index" },
    onClick: (_event, elements, chart) => {
      if (!onPointClick || !elements?.length) return;
      const point = elements[0];
      const label = chart.data.labels?.[point.index];
      if (label != null) onPointClick(String(label));
    },
    plugins: { tooltip: { backgroundColor: "#172033", padding: 12, cornerRadius: 10, titleFont: { weight: "700" }, callbacks: { label: (ctx) => ` ${ctx.dataset.label || "Value"}: ${Number(ctx.parsed.y ?? ctx.parsed).toLocaleString("en-IN", { maximumFractionDigits: 2 })}` } } },
  };

  if (type === "scatter") {
    if (!data.points?.length) return <p className="muted">No data for this chart.</p>;
    const options = {
      ...base,
      plugins: { ...base.plugins, legend: { display: false } },
      scales: { x: { title: { display: true, text: data.meta.x, color: reportTextColor }, ticks: { color: reportTextColor }, grid: { display: false } }, y: { title: { display: true, text: data.meta.y, color: reportTextColor }, ticks: { color: reportTextColor }, grid: { color: "rgba(148,163,184,.16)" } } },
    };
    return (
      <div className="chart-box">
        <Scatter ref={ref} options={options}
          data={{ datasets: [{ label: `${data.meta.y} vs ${data.meta.x}`, data: data.points, backgroundColor: PALETTE[0] + "99" }] }} />
        {data.meta.correlation != null && (
          <p className="muted small">Correlation: {data.meta.correlation.toFixed(2)}{data.meta.sampled ? ` · showing an even sample of ${Number(data.meta.points_shown || 1000).toLocaleString("en-US")} of ${Number(data.meta.rows_used).toLocaleString("en-US")} points` : ""}</p>
        )}
        {data.meta?.rows_used != null && <p className="muted small chart-quality-note">Validated visual scope: {Number(data.meta.rows_used).toLocaleString("en-IN")} complete records · {Number(data.meta.rows_excluded_missing || 0).toLocaleString("en-IN")} excluded because a required field is missing.</p>}
      </div>
    );
  }

  if (!data.labels?.length) return <p className="muted">No data matches these settings.</p>;

  const datasets = data.datasets.map((d, i) => ({
    ...d,
    backgroundColor: type === "pie" ? data.labels.map((_, j) => PALETTE[j % PALETTE.length]) : PALETTE[i % PALETTE.length],
    borderColor: type === "line" ? PALETTE[i % PALETTE.length] : "#ffffff",
    borderWidth: type === "line" ? 2 : type === "pie" ? 1 : 0,
    tension: 0.25,
    pointRadius: type === "line" && data.labels.length > 40 ? 0 : 3,
  }));
  const multi = datasets.length > 1;
  const horizontalHistogram = type === "histogram";
  const options = {
    ...base,
    ...(horizontalHistogram ? { indexAxis: "y" } : {}),
    plugins: { ...base.plugins, legend: { display: multi || type === "pie", position: type === "pie" ? "right" : "top", labels: { color: reportTextColor, usePointStyle: true, boxWidth: 8, padding: 18 } } },
    ...(type === "pie" ? {} : { scales: horizontalHistogram ? {
      x: { beginAtZero: true, title: { display: true, text: "Records", color: reportTextColor }, grid: { color: "rgba(148,163,184,.16)" }, ticks: { color: reportTextColor, precision: 0 } },
      y: { grid: { display: false }, ticks: { color: reportTextColor, autoSkip: false, maxRotation: 0, minRotation: 0, font: { size: 10 } } },
    } : {
      x: { grid: { display: false }, ticks: { color: reportTextColor, autoSkip: true, maxTicksLimit: 10, maxRotation: 35, minRotation: 0 } },
      y: { beginAtZero: true, grid: { color: "rgba(148,163,184,.16)" }, ticks: { color: reportTextColor, callback: (v) => formatChartValue(v, { percent: isPercentLabel(data.datasets?.[0]?.label) }) } },
    } }),
  };
  const chartData = { labels: data.labels, datasets };
  const Component = { bar: Bar, histogram: Bar, line: Line, pie: Pie }[type] || Bar;

  return (
    <div className="chart-box">
      <Component ref={ref} data={chartData} options={options} plugins={[valueLabels]} />
      {data.meta?.truncated && <p className="muted small">Showing the top results only.</p>}
      {data.meta?.rows_used != null && <p className="muted small chart-quality-note">Validated visual scope: {Number(data.meta.rows_used).toLocaleString("en-IN")} records used{(data.meta.rows_excluded_missing || data.meta.rows_missing_measure) ? ` · ${Number((data.meta.rows_excluded_missing || 0) + (data.meta.rows_missing_measure || 0)).toLocaleString("en-IN")} excluded only where required values are missing` : ""}{data.meta.missing_category_policy === "label_as_not_recorded" ? " · unrecorded categories shown separately" : ""}.</p>}
    </div>
  );
});

export default ChartView;
