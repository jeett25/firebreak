import { createContext, useCallback, useContext, useEffect, useState } from 'react';

const KEY = 'firebreak-theme';
const ThemeContext = createContext({ theme: 'dark', toggle: () => {} });
export const useTheme = () => useContext(ThemeContext);

// Guarded so the component can also be rendered outside a browser (a render check, or
// a future prerender). Storage also throws outright in a locked-down private window.
const read = () => {
  try {
    return localStorage.getItem(KEY) ?? 'dark';
  } catch {
    return 'dark';
  }
};

export function ThemeProvider({ children }) {
  const [theme, setTheme] = useState(read);

  useEffect(() => {
    const root = document.documentElement;
    // Suppress transitions for one frame: without this, flipping the theme animates
    // every colour on the page at once, which looks like a bug rather than a change.
    root.setAttribute('data-theme-switching', '');
    root.setAttribute('data-theme', theme);
    try {
      localStorage.setItem(KEY, theme);
    } catch {
      // A theme that cannot be remembered is still worth applying for this session.
    }
    const frame = requestAnimationFrame(() => root.removeAttribute('data-theme-switching'));
    return () => cancelAnimationFrame(frame);
  }, [theme]);

  const toggle = useCallback(() => setTheme((t) => (t === 'dark' ? 'light' : 'dark')), []);

  return <ThemeContext.Provider value={{ theme, toggle }}>{children}</ThemeContext.Provider>;
}
