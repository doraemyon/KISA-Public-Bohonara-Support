"use strict";
(() => {
  const key = "bohonara-tab-theme";
  const root = document.documentElement;
  let theme = "dark";
  try {
    if (sessionStorage.getItem(key) === "light") theme = "light";
  } catch { /* Storage can be disabled by the browser. */ }

  function apply() {
    root.dataset.theme = theme;
    const english = root.lang === "en";
    const label = theme === "dark"
      ? (english ? "Switch to light mode" : "라이트 모드로 전환")
      : (english ? "Switch to dark mode" : "다크 모드로 전환");
    document.querySelectorAll("[data-theme-toggle]").forEach(button => {
      button.hidden = false;
      button.setAttribute("aria-label", label);
      button.setAttribute("title", label);
    });
  }

  // Run in the head before painting; never infer the theme from the OS.
  apply();
  document.addEventListener("DOMContentLoaded", apply, { once: true });
  document.addEventListener("click", event => {
    if (!(event.target instanceof Element) || !event.target.closest("[data-theme-toggle]")) return;
    theme = theme === "dark" ? "light" : "dark";
    try { sessionStorage.setItem(key, theme); } catch { /* In-memory switching still works. */ }
    apply();
  });
})();
