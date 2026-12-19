(function () {
  const STORAGE_KEY = "jh_lp_theme";

  function readStoredTheme() {
    try {
      const stored = localStorage.getItem(STORAGE_KEY);
      return stored === "dark" || stored === "light" ? stored : "light";
    } catch {
      return "light";
    }
  }

  function writeStoredTheme(mode) {
    try {
      localStorage.setItem(STORAGE_KEY, mode);
    } catch {
      /* private mode / blocked storage */
    }
  }

  function applyTheme(mode) {
    const root = document.documentElement;
    const dark = mode === "dark";
    root.classList.toggle("dark", dark);
    root.style.colorScheme = dark ? "dark" : "light";
    const btn = document.getElementById("theme-toggle");
    if (btn) {
      btn.setAttribute("aria-pressed", dark ? "true" : "false");
      btn.title = dark ? "Switch to light mode" : "Switch to dark mode";
      btn.textContent = dark ? "Light" : "Dark";
    }
  }

  let theme = readStoredTheme();
  applyTheme(theme);

  document.addEventListener("DOMContentLoaded", () => {
    theme = readStoredTheme();
    applyTheme(theme);

    document.getElementById("theme-toggle")?.addEventListener("click", () => {
      theme = theme === "dark" ? "light" : "dark";
      writeStoredTheme(theme);
      applyTheme(theme);
    });
  });
})();