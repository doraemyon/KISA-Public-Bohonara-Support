import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { describe, expect, it, vi } from "vitest";
import { renderSiteHeader, SITE_SHELL_STYLESHEET } from "../src/site-header";

const script = readFileSync(new URL("../public/assets/theme.js", import.meta.url), "utf8");

function page(saved = null, blocked = false, lang = "ko", { reduced = true, native = false, broken = false } = {}) {
  const values = new Map(saved ? [["bohonara-tab-theme", saved]] : []);
  const events = {};
  const attributes = {};
  const button = { hidden: true, setAttribute: (key, value) => { attributes[key] = value; } };
  const classes = new Set();
  const timers = new Map();
  let timerId = 0;
  const root = { dataset: {}, lang, classList: { add: name => classes.add(name), remove: name => classes.delete(name) } };
  const transitions = [];
  class Target { closest(selector) { return selector === "[data-theme-toggle]" ? button : null; } }
  const storage = {
    getItem: (key) => { if (blocked) throw new Error("disabled"); return values.get(key) ?? null; },
    setItem: (key, value) => { if (blocked) throw new Error("disabled"); values.set(key, value); },
  };
  const network = vi.fn(() => { throw new Error("Theme must not make network requests"); });
  const document = {
    documentElement: root,
    querySelectorAll: () => [button],
    addEventListener: (name, callback) => { events[name] = callback; },
    get cookie() { throw new Error("Theme must not read cookies"); },
    set cookie(_value) { throw new Error("Theme must not create cookies"); },
  };
  if (native) document.startViewTransition = vi.fn(update => {
    if (broken) throw new Error("Snapshots unavailable");
    const ready = Promise.resolve().then(update);
    let finish;
    const finished = new Promise(resolve => { finish = resolve; });
    const current = { ready, finished, skipTransition: vi.fn(finish), finish };
    transitions.push(current);
    return current;
  });
  runInNewContext(script, {
    document, sessionStorage: storage, Element: Target, fetch: network,
    get localStorage() { throw new Error("Theme must not persist across sessions"); },
    matchMedia: () => ({ matches: reduced }),
    setTimeout: callback => { timers.set(++timerId, callback); return timerId; },
    clearTimeout: id => timers.delete(id),
  });
  return { root, button, attributes, values, network, classes, timers, transitions, document, ready: () => events.DOMContentLoaded(), click: () => events.click({ target: new Target() }) };
}

describe("browser tab theme", () => {
  it("defaults to dark regardless of the system preference and writes no state", () => {
    const current = page();
    expect(current.root.dataset.theme).toBe("dark");
    expect(current.values.size).toBe(0);
    expect(current.network).not.toHaveBeenCalled();
  });

  it("keeps a choice in this tab across navigation, but starts a fresh session in dark", () => {
    const current = page();
    current.click();
    expect(current.root.dataset.theme).toBe("light");
    expect(page(current.values.get("bohonara-tab-theme")).root.dataset.theme).toBe("light");
    expect(page().root.dataset.theme).toBe("dark");
    current.click();
    expect(current.root.dataset.theme).toBe("dark");
  });

  it("falls back to dark for unexpected storage values", () => {
    expect(page("system").root.dataset.theme).toBe("dark");
    expect(page("<script>").root.dataset.theme).toBe("dark");
  });

  it("still switches when browser storage is disabled", () => {
    const current = page(null, true);
    current.click();
    expect(current.root.dataset.theme).toBe("light");
    expect(current.values.size).toBe(0);
  });

  it("labels the next action for keyboard and screen reader users", () => {
    const current = page();
    current.ready();
    expect(current.button.hidden).toBe(false);
    expect(current.attributes["aria-label"]).toBe("라이트 모드로 전환");
    current.click();
    expect(current.attributes["aria-label"]).toBe("다크 모드로 전환");
    expect(page(null, false, "en").attributes["aria-label"]).toBe("Switch to light mode");
  });

  it("crossfades with the native API and keeps the final theme after rapid clicks", async () => {
    const current = page(null, false, "ko", { reduced: false, native: true });
    expect(current.transitions).toHaveLength(0); // Initial rendering never animates.
    current.click();
    await current.transitions[0].ready;
    expect(current.root.dataset.theme).toBe("light");
    current.click();
    await current.transitions[1].ready;
    expect(current.transitions[0].skipTransition).toHaveBeenCalledOnce();
    expect(current.root.dataset.theme).toBe("dark");
    current.transitions[1].finish();
    await current.transitions[1].finished;
    expect(current.classes.size).toBe(0);
    expect(current.network).not.toHaveBeenCalled();
  });

  it("uses a temporary CSS fallback when native snapshots fail or are unavailable", () => {
    for (const native of [true, false]) {
      const current = page(null, false, "ko", { reduced: false, native, broken: true });
      current.click();
      expect(current.root.dataset.theme).toBe("light");
      expect(current.classes.has("theme-fading")).toBe(true);
      current.click();
      expect(current.root.dataset.theme).toBe("dark");
      expect(current.timers.size).toBe(1);
      [...current.timers.values()][0]();
      expect(current.classes.size).toBe(0);
    }
  });

  it("switches instantly when reduced motion is requested", () => {
    const current = page(null, false, "ko", { reduced: true, native: true });
    current.click();
    expect(current.root.dataset.theme).toBe("light");
    expect(current.document.startViewTransition).not.toHaveBeenCalled();
    expect(current.classes.size).toBe(0);
    expect(current.timers.size).toBe(0);
  });

  it("provides one shared control and loads its same-origin script before styles", () => {
    const header = renderSiteHeader("공지", "/notices/", { link: "subscribe" });
    expect(header.match(/data-theme-toggle/g)).toHaveLength(1);
    expect(header).toContain('href="/"');
    expect(SITE_SHELL_STYLESHEET.indexOf("theme.js")).toBeLessThan(SITE_SHELL_STYLESHEET.indexOf("site-shell.css"));
  });
});
