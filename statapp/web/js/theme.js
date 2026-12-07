// Theme preference: system (default), light or dark. The data-theme attribute on <html>
// drives the CSS custom properties; "system" removes the attribute so the OS preference applies.
const STORE = 'stats.theme';
const MODES = ['system', 'light', 'dark'];
let mode = 'system';

export function initTheme(override) {
  let saved = null;
  try { saved = localStorage.getItem(STORE); } catch { /* ignore */ }
  mode = MODES.includes(override) ? override : MODES.includes(saved) ? saved : 'system';
  apply();
  return mode;
}

function apply() {
  if (mode === 'system') document.documentElement.removeAttribute('data-theme');
  else document.documentElement.setAttribute('data-theme', mode);
}

export function setTheme(next) {
  if (!MODES.includes(next)) return;
  mode = next;
  try { localStorage.setItem(STORE, next); } catch { /* ignore */ }
  apply();
}

export const getTheme = () => mode;
export const THEME_MODES = MODES;

/** Call back when the OS color scheme changes (only matters in "system" mode). */
export function onSystemThemeChange(cb) {
  const mq = window.matchMedia('(prefers-color-scheme: dark)');
  const handler = () => { if (mode === 'system') cb(); };
  if (mq.addEventListener) mq.addEventListener('change', handler);
  else if (mq.addListener) mq.addListener(handler);
}
