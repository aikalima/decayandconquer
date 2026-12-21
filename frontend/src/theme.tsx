import { useCallback, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { ThemeContext } from "./themeContext";
import type { Theme, ThemeContextValue } from "./themeContext";

const THEME_KEY = "decay_theme";

function getInitialTheme(): Theme {
  if (typeof window === "undefined") return "dark";
  const saved = window.localStorage.getItem(THEME_KEY);
  if (saved === "dark" || saved === "light") return saved;
  return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

const initialTheme = getInitialTheme();

if (typeof document !== "undefined") {
  document.documentElement.dataset.theme = initialTheme;
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, updateTheme] = useState<Theme>(initialTheme);

  const setTheme = useCallback((next: Theme) => {
    // Canvas charts read CSS tokens during render, so update the DOM first.
    document.documentElement.dataset.theme = next;
    window.localStorage.setItem(THEME_KEY, next);
    updateTheme(next);
  }, []);

  const value = useMemo<ThemeContextValue>(
    () => ({
      theme,
      setTheme,
      toggleTheme: () => setTheme(theme === "dark" ? "light" : "dark"),
    }),
    [theme, setTheme],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}
