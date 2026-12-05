/**
 * Chart.js draws onto a canvas whose bitmap is sized for the *screen* layout. When the browser prints, the
 * canvas is stretched to the print layout, which turns pie charts into ovals and squashes text. Replacing each
 * canvas with an <img> of its own pixels (object-fit: contain) keeps the aspect ratio exactly.
 */
const MARK = "data-print-image";

export function freezeCharts(root = document) {
  root.querySelectorAll(".chart-box canvas").forEach((canvas) => {
    if (!canvas.width || !canvas.height) return;
    const existing = canvas.nextElementSibling;
    if (existing?.hasAttribute?.(MARK)) { existing.src = canvas.toDataURL("image/png"); canvas.classList.add("has-print-image"); return; }
    try {
      const image = new Image();
      image.setAttribute(MARK, "1");
      image.className = "print-chart-img";
      image.alt = canvas.getAttribute("aria-label") || "Chart";
      image.src = canvas.toDataURL("image/png");
      canvas.classList.add("has-print-image");
      canvas.insertAdjacentElement("afterend", image);
    } catch {
      // A tainted or zero-sized canvas simply prints as before.
    }
  });
}

export function unfreezeCharts(root = document) {
  root.querySelectorAll(`img[${MARK}]`).forEach((image) => image.remove());
  root.querySelectorAll("canvas.has-print-image").forEach((canvas) => canvas.classList.remove("has-print-image"));
}

let installed = false;
/** Registers global print hooks once (Ctrl+P, the Print button and the PDF export all fire them). */
export function installPrintChartHooks() {
  if (installed || typeof window === "undefined") return;
  installed = true;
  window.addEventListener("beforeprint", () => freezeCharts());
  window.addEventListener("afterprint", () => unfreezeCharts());
}
