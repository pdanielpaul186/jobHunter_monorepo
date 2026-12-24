(function () {
  const root = document.querySelector("[data-preview-tabs]");
  if (!root) return;
  const tabs = Array.from(root.querySelectorAll("[role='tab']"));
  const panels = Array.from(root.querySelectorAll("[data-panel]"));

  function activate(id) {
    tabs.forEach((tab) => {
      const on = tab.getAttribute("data-tab") === id;
      tab.setAttribute("aria-selected", on ? "true" : "false");
    });
    panels.forEach((panel) => {
      panel.hidden = panel.getAttribute("data-panel") !== id;
    });
  }

  tabs.forEach((tab) => {
    tab.addEventListener("click", () => activate(tab.getAttribute("data-tab")));
  });
})();
