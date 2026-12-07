// Custom view for the SSE Composite Index: level with high-low band, monthly change,
// trading volume, and per-year change (its own year-based card, not tied to the monthly range).
import { h, statTile, pageHead, Explorer } from '../ui.js';
import { t, loc, isZh } from '../i18n.js';
import { findSeries, latestPoint } from '../data.js';
import { themeColors, bandLineOption, barOption, ariaFor } from '../charts.js';

export const requiredSeries = ['close', 'change_pct', 'high', 'low', 'volume'];

const pct = (now, base) => (now == null || base == null || base <= 0 ? null : (now / base - 1) * 100);

/** Period "YYYY-MM" shifted by `months` (negative = earlier). */
function shiftPeriod(p, months) {
  const [y, m] = p.split('-').map(Number);
  const k = y * 12 + (m - 1) + months;
  return `${Math.floor(k / 12)}-${String((k % 12) + 1).padStart(2, '0')}`;
}

/** Per-year change from each year's last available close; the newest year is marked when incomplete. */
export function annualChanges(periods, close) {
  const lastOfYear = new Map(); // year -> { period, value }
  periods.forEach((p, i) => { if (close[i] != null) lastOfYear.set(Number(p.slice(0, 4)), { period: p, value: close[i] }); });
  const years = [...lastOfYear.keys()].sort((a, b) => a - b);
  const labels = [], values = [];
  for (let i = 1; i < years.length; i++) {
    const cur = lastOfYear.get(years[i]);
    const complete = i < years.length - 1 || cur.period.endsWith('-12');
    labels.push(complete ? String(years[i]) : t('sseYtdLabel', { year: years[i] }));
    values.push(pct(cur.value, lastOfYear.get(years[i - 1]).value));
  }
  return { labels, values };
}

export function render(root, { entry, doc }) {
  const colors = themeColors();
  const ex = new Explorer({ entry, doc });
  const freq = ex.freq;
  const name = (id) => loc(findSeries(entry, id), 'name');

  root.append(pageHead({
    name: loc(entry, 'name'),
    description: isZh() ? (entry.description_zh || '') : entry.description,
  }));

  // Tiles
  const close = latestPoint(doc, 'close');
  const mom = latestPoint(doc, 'change_pct');
  let ytd = null, y12 = null, mtd = false;
  if (close) {
    const at = new Map(doc.periods.map((p, i) => [p, doc.series.close[i]]));
    const decPrev = at.get(`${Number(close.period.slice(0, 4)) - 1}-12`);
    const ytdV = pct(close.value, decPrev), y12V = pct(close.value, at.get(shiftPeriod(close.period, -12)));
    if (ytdV != null) ytd = { period: close.period, value: ytdV, prev: null };
    if (y12V != null) y12 = { period: close.period, value: y12V, prev: null };
    const now = new Date();
    mtd = close.period === `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
  }
  root.append(h('div', { class: 'stats has-hero', role: 'group', 'aria-label': t('latest') },
    statTile({ label: t('sseHero'), point: close, unit: 'index', freq, hero: true, note: mtd ? t('sseMtd') : null,
      spark: doc.series.close.slice(-24), sparkLabel: name('close') }),
    statTile({ label: t('sseMonthTile'), point: mom && { ...mom, prev: null }, unit: '%', freq }),
    statTile({ label: t('sseYtdTile'), point: ytd, unit: '%', freq }),
    statTile({ label: t('sse12mTile'), point: y12, unit: '%', freq })));

  // Filters, with the log-scale toggle for the index chart only
  let log = false, indexCard = null;
  const logBtn = h('button', { type: 'button', class: 'btn', 'aria-pressed': 'false', text: t('sseLog') });
  logBtn.addEventListener('click', () => {
    log = !log;
    logBtn.setAttribute('aria-pressed', String(log));
    if (indexCard?.handle) {
      indexCard.handle.chart.setOption(
        indexCard.spec.build(ex.range, ex.labelInterval(), indexCard.chartEl.clientWidth), { notMerge: true });
    }
  });
  root.append(ex.filterRow(logBtn));
  const stack = h('div', { class: 'stack' });
  root.append(stack);

  const color = colors.series[0];
  const labels = { close: t('sseClose'), band: t('sseRange'), high: t('sseHigh'), low: t('sseLow') };
  indexCard = ex.addCard(stack, {
    title: t('sseIndexTitle'), sub: t('sseIndexSub'), tall: true,
    legend: [{ label: labels.close, color }, { label: labels.band, color: `color-mix(in srgb, ${color} 25%, transparent)` }],
    aria: ariaFor('chartFor', [labels.close, labels.band], doc.periods, ex.range, freq),
    columns: ['close', 'high', 'low'].map((id) => ({ id, label: name(id), unit: 'index' })),
    build: (range, interval, width) => bandLineOption({
      periods: doc.periods, freq, unit: 'index', colors, range, interval, width, slider: true, log, color, labels,
      close: doc.series.close, high: doc.series.high, low: doc.series.low,
    }),
  });

  ex.addCard(stack, {
    title: t('sseChangeTitle'), sub: t('sseChangeSub'),
    legend: [{ label: t('riseKey'), color: colors.pos }, { label: t('fallKey'), color: colors.neg }],
    aria: ariaFor('barChartFor', [name('change_pct')], doc.periods, ex.range, freq),
    columns: [{ id: 'change_pct', label: name('change_pct'), unit: '%' }],
    build: (range, interval, width) => barOption({
      periods: doc.periods, freq, unit: '%', colors, range, interval, width, name: name('change_pct'), data: doc.series.change_pct,
    }),
  });

  ex.addCard(stack, {
    title: t('sseVolTitle'), sub: t('sseVolSub'),
    aria: ariaFor('chartFor', [name('volume')], doc.periods, ex.range, freq),
    columns: [{ id: 'volume', label: name('volume'), unit: '100 million shares' }],
    build: (range, interval, width) => barOption({
      periods: doc.periods, freq, unit: '100 million shares', colors, range, interval, width, name: name('volume'),
      data: doc.series.volume, color: colors.series[0],
    }),
  });

  // Annual change: its own year-based explorer, so the monthly range does not apply.
  const annual = annualChanges(doc.periods, doc.series.close);
  if (annual.labels.length) {
    const yearDoc = { periods: annual.labels, frequency: 'A', series: { annual: annual.values } };
    const yex = new Explorer({ entry, doc: yearDoc });
    yex.addCard(stack, {
      title: t('sseAnnualTitle'), sub: t('sseAnnualSub'),
      legend: [{ label: t('riseKey'), color: colors.pos }, { label: t('fallKey'), color: colors.neg }],
      aria: ariaFor('barChartFor', [t('sseAnnualTitle')], yearDoc.periods, yex.range, 'A'),
      columns: [{ id: 'annual', label: t('sseAnnualTitle'), unit: '%' }],
      build: (range, interval, width) => barOption({
        periods: yearDoc.periods, freq: 'A', unit: '%', colors, range, interval, width, name: t('sseAnnualTitle'), data: annual.values,
      }),
    });
  }
}
