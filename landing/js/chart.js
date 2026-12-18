/** Illustrative horizontal bar chart with threshold line (percent axis 0–100). */
(function () {
  const jobs = [
    { label: "Senior Backend", score: 92 },
    { label: "Platform", score: 87 },
    { label: "Full-Stack", score: 74 },
    { label: "Java", score: 61 },
    { label: "DevOps Lead", score: 48 },
  ];
  const threshold = 70;

  const root = document.getElementById("match-chart");
  if (!root) return;

  const rows = jobs
    .map((j) => {
      const pct = Math.max(0, Math.min(100, j.score));
      return (
        `<div class="bar-row">` +
        `<span class="bar-row__label" title="${j.label}">${j.label}</span>` +
        `<div class="bar-row__track">` +
        `<div class="bar-row__threshold" style="left: ${threshold}%"></div>` +
        `<div class="bar-row__fill" style="width: ${pct}%"></div>` +
        `</div>` +
        `<span class="bar-row__value">${pct}%</span>` +
        `</div>`
      );
    })
    .join("");

  root.innerHTML =
    `<div class="bar-chart" role="img" aria-label="Example AI match scores with threshold at ${threshold} percent">` +
    rows +
    `</div>`;
})();