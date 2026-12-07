// Number, period and date formatting. Chinese uses 万/亿, English uses K/M/B.
import { getLang } from './i18n.js';

const MINUS = '−';

function trim(x, digits) {
  // Drop trailing zeros only when the value is exact at fewer digits (axis ticks
  // like 1.4 -> "1.4"); otherwise keep them so 1.4049 reads "1.40", not "1.4".
  const fixed = x.toFixed(digits);
  return Math.abs(Number(fixed) - x) < 1e-9 ? Number(fixed).toString() : fixed;
}

/** Compact magnitude: 1.41亿 / 1.41B. Keeps ~3 significant digits. */
export function compact(v) {
  if (v == null || Number.isNaN(v)) return '—';
  const zh = getLang() === 'zh';
  const abs = Math.abs(v);
  const sign = v < 0 ? MINUS : '';
  const steps = zh
    ? [[1e8, '亿'], [1e4, '万']]
    : [[1e9, 'B'], [1e6, 'M'], [1e3, 'K']];
  for (const [size, suffix] of steps) {
    if (abs >= size) {
      const n = abs / size;
      return sign + trim(n, n < 10 ? 2 : n < 100 ? 1 : 0) + suffix;
    }
  }
  return sign + trim(abs, abs < 10 ? 2 : abs < 100 ? 1 : 0);
}

export function plain(v, digits = 2) {
  if (v == null || Number.isNaN(v)) return '—';
  return (v < 0 ? MINUS : '') + Math.abs(v).toLocaleString(getLang() === 'zh' ? 'zh-CN' : 'en-US',
    { minimumFractionDigits: 0, maximumFractionDigits: digits });
}

/** Format a value by unit for display (tiles, tooltips). */
export function formatValue(v, unit) {
  if (v == null || Number.isNaN(v)) return '—';
  switch (unit) {
    case '%': return plain(v, 2) + '%';
    case 'per mille': return plain(v, 2) + '‰';
    case 'persons': return compact(v);
    case '100 million shares': return plain(v, 0);
    default: return plain(v, 2);
  }
}

/** Format a value for table cells: full precision where it helps, grouping for large numbers. */
export function formatCell(v, unit) {
  if (v == null || Number.isNaN(v)) return '—';
  if (unit === 'persons' || unit === '100 million shares') return plain(Math.round(v), 0);
  return plain(v, 4);
}

/** Axis tick label. */
export function formatTick(v, unit) {
  switch (unit) {
    case '%': return plain(v, 1) + '%';
    case 'per mille': return plain(v, 1);
    case 'persons': return compact(v);
    default: return plain(v, 1);
  }
}

/** Signed change between two values. `pp` is the localized percentage-point label. */
export function formatDelta(d, unit, ppLabel) {
  if (d == null || Number.isNaN(d)) return '—';
  const sign = d > 0 ? '+' : d < 0 ? MINUS : '';
  const abs = Math.abs(d);
  switch (unit) {
    case '%': return `${sign}${plain(abs, 2)} ${ppLabel}`;
    case 'per mille': return `${sign}${plain(abs, 2)}‰`;
    case 'persons': return sign + compact(abs);
    default: return sign + plain(abs, 2);
  }
}

/** "2026-10" -> "Oct 2026" / "2026年10月". Falls back to the raw period. */
export function formatPeriod(p, freq) {
  if (!p) return '—';
  const zh = getLang() === 'zh';
  let m = /^(\d{4})-(\d{2})$/.exec(p);
  if (m && freq !== 'Q') {
    const mo = Number(m[2]);
    if (zh) return `${m[1]}年${mo}月`;
    return `${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][mo - 1]} ${m[1]}`;
  }
  m = /^(\d{4})-?Q([1-4])$/i.exec(p);
  if (m) return zh ? `${m[1]}年第${m[2]}季度` : `Q${m[2]} ${m[1]}`;
  if (/^\d{4}$/.test(p)) return zh ? `${p}年` : p;
  return p;
}

const locale = () => (getLang() === 'zh' ? 'zh-CN' : 'en-GB');

export function formatDate(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return new Intl.DateTimeFormat(locale(), { year: 'numeric', month: 'short', day: 'numeric' }).format(d);
}

export function formatDateTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return new Intl.DateTimeFormat(locale(), { year: 'numeric', month: 'short', day: 'numeric',
    hour: '2-digit', minute: '2-digit' }).format(d);
}

export function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
