"use client";

import { THEME_KEY } from "@/lib/theme";

function choose(theme: string) {
  if (theme === "light" || theme === "dark") {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem(THEME_KEY, theme);
  } else {
    delete document.documentElement.dataset.theme;
    localStorage.removeItem(THEME_KEY);
  }
}

function showSaved(el: HTMLSelectElement | null) {
  if (el) el.value = document.documentElement.dataset.theme ?? "system";
}

export function ThemeSelect() {
  return (
    <select aria-label="Theme" defaultValue="system" ref={showSaved} onChange={(e) => choose(e.target.value)}>
      <option value="system">System theme</option>
      <option value="light">Light</option>
      <option value="dark">Dark</option>
    </select>
  );
}
