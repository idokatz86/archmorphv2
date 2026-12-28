export type Theme = "light" | "dark";

const key = "archmorph-theme";

// Light is the default for everyone, also on a dark device. Dark is a choice kept in this browser.
export function savedTheme(): Theme {
  try {
    return window.localStorage.getItem(key) === "dark" ? "dark" : "light";
  } catch {
    return "light";
  }
}

export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme;
  try {
    window.localStorage.setItem(key, theme);
  } catch {
    // Storage can be blocked; the choice then lasts until the page is closed.
  }
}
