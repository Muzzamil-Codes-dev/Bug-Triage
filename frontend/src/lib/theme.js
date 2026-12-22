const KEY = "bug-triage-theme";

const systemTheme = () =>
  window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";

function savedTheme() {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export const currentTheme = () =>
  document.documentElement.dataset.theme ?? systemTheme();

/** With no saved choice the page simply follows the system setting. */
export function applySavedTheme() {
  const theme = savedTheme();
  if (theme === "light" || theme === "dark") {
    document.documentElement.dataset.theme = theme;
  }
}

export function chooseTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    // Private windows can refuse storage. The choice still holds for this page.
  }
}
