// Small DOM helpers and shared components: stat tiles, sparklines, chart cards, range row, tables.
import { t, unitLabel } from './i18n.js';
import { formatCell, formatDelta, formatPeriod, formatValue } from './format.js';
import { mountChart, disposeChart } from './charts.js';

export function h(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') node.className = v;
    else if (k === 'text') node.textContent = v;
    else if (k.startsWith('on') && typeof v === 'function') node.addEventListener(k.slice(2).toLowerCase(), v);
    else node.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat()) {
    if (kid == null || kid === false) continue;
    node.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return node;
}

const SVG = 'http://www.w3.org/2000/svg';

/** 12–36 point trend in the de-emphasis gray; the current point wears the accent. */
export function sparkline(values, { label } = {}) {
  const pts = values.map((v, i) => [i, v]).filter(([, v]) => v != null);
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('class', 'spark');
  svg.setAttribute('viewBox', '0 0 120 40');
  svg.setAttribute('preserveAspectRatio', 'none');
  if (label) { svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', label); }
  else svg.setAttribute('aria-hidden', 'true');
  if (pts.length < 2) return svg;
  const n = values.length - 1 || 1;
  const ys = pts.map(([, v]) => v);
  let min = Math.min(...ys), max = Math.max(...ys);
  const span = max - min || 1;
  const x = (i) => 4 + (i / n) * 108;
  const y = (v) => 36 - ((v - min) / span) * 32;
  if (min < 0 && max > 0) {
    const z = document.createElementNS(SVG, 'path');
    z.setAttribute('class', 'zero');
    z.setAttribute('d', `M4 ${y(0).toFixed(1)}H116`);
    svg.append(z);
  }
  const path = document.createElementNS(SVG, 'path');
  path.setAttribute('d', pts.map(([i, v], k) => `${k ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(''));
  svg.append(path);
  const [li, lv] = pts[pts.length - 1];
  const dot = document.createElementNS(SVG, 'circle');
  dot.setAttribute('cx', x(li).toFixed(1)); dot.setAttribute('cy', y(lv).toFixed(1)); dot.setAttribute('r', '4');
  svg.append(dot);
  return svg;
}

/** "▲ +0.20 pp vs previous month" — direction in glyph and words, never color alone. */
export function deltaNode(point, unit, freq) {
  if (!point || point.prev == null) return null;
  const d = point.value - point.prev;
  const glyph = d > 0 ? '▲' : d < 0 ? '▼' : '■';
  const word = d > 0 ? t('up') : d < 0 ? t('down') : '';
  return h('span', {},
    h('span', { class: 'delta' }, h('span', { 'aria-hidden': 'true' }, glyph + ' '),
      word ? h('span', { class: 'visually-hidden' }, word + ' ') : null, formatDelta(d, unit, t('pp'))),
    ' ', t(`vsPrev${freq === 'Q' ? 'Q' : freq === 'A' ? 'A' : 'M'}`));
}

export function statTile({ label, point, unit, freq, hero, spark, sparkLabel, note }) {
  const value = point ? formatValue(point.value, unit) : '—';
  const meta = h('div', { class: 'stat__meta' }, point ? formatPeriod(point.period, freq) : '');
  const delta = point ? deltaNode(point, unit, freq) : null;
  if (delta) meta.append(' · ', delta);
  if (note) meta.append(' · ', h('span', { class: 'chip', text: note }));
  const body = [h('div', { class: 'stat__label', text: label }),
    h('div', { class: 'stat__row' }, h('div', { class: 'stat__value', text: value }),
      spark ? sparkline(spark, { label: sparkLabel }) : null),
    meta];
  return h('div', { class: `card stat${hero ? ' stat--hero' : ''}` }, body);
}

export function legendRow(items) {
  return h('ul', { class: 'series-picker', style: 'padding:0;border:0;margin:0 0 8px;background:none;list-style:none' },
    items.map((it) => h('li', { style: 'display:inline-flex;align-items:center;gap:8px;font-size:0.875rem;color:var(--text-secondary)' },
      h('span', { class: 'swatch', style: `background:${it.color}` }), it.label)));
}

/**
 * Owns the shared time range for a set of chart cards and keeps charts, tables and the
 * filter row in sync. Charts are zoomed through dataZoom (presets, slider, inside zoom).
 */
export class Explorer {
  constructor({ entry, doc }) {
    this.entry = entry; this.doc = doc;
    this.periods = doc.periods; this.freq = doc.frequency || entry.frequency;
    this.range = [0, Math.max(0, this.periods.length - 1)];
    this.cards = [];
    this.syncing = false;
  }

  get perYear() { return this.freq === 'M' ? 12 : this.freq === 'Q' ? 4 : 1; }

  presets() {
    const years = this.freq === 'A' ? [10, 30] : [1, 5, 10];
    const out = years.filter((n) => n * this.perYear < this.periods.length - 1).map((n) => ({
      key: String(n), label: t('presetY', { n }), range: [Math.max(0, this.periods.length - n * this.perYear), this.periods.length - 1],
    }));
    out.push({ key: 'all', label: t('presetAll'), range: [0, Math.max(0, this.periods.length - 1)] });
    return out;
  }

  /** Axis label stride for monthly data so labels land on January/quarter starts, not arbitrary months. */
  labelInterval() {
    if (this.freq !== 'M') return 'auto';
    const n = this.range[1] - this.range[0] + 1;
    const months = n > 96 ? ['01'] : n > 48 ? ['01', '07'] : n > 18 ? ['01', '04', '07', '10'] : null;
    return months ? (_i, p) => months.includes(String(p).slice(5, 7)) : 0;
  }

  filterRow(extra) {
    const presets = this.presets();
    this.presetButtons = presets.map((p) => h('button', {
      type: 'button', 'data-key': p.key, 'aria-pressed': 'false', text: p.label,
      onclick: () => this.setRange(p.range[0], p.range[1]),
    }));
    this.rangeText = h('span', { class: 'range-text', 'aria-live': 'polite' });
    this.presetDefs = presets;
    const csv = h('a', { class: 'btn', href: this.entry.csv, download: '' }, t('downloadCsv'));
    const row = h('div', { class: 'filters', role: 'group', 'aria-label': t('timeRange') },
      h('span', { class: 'label', text: t('timeRange') }),
      h('div', { class: 'seg' }, this.presetButtons), this.rangeText,
      h('span', { class: 'spacer' }), extra || null, csv);
    this.updateFilterUi();
    return row;
  }

  updateFilterUi() {
    if (!this.presetButtons) return;
    const [s, e] = this.range;
    this.presetDefs.forEach((p, i) => {
      this.presetButtons[i].setAttribute('aria-pressed', String(p.range[0] === s && p.range[1] === e));
    });
    this.rangeText.textContent = `${t('showing')} ${this.periods[s]}–${this.periods[e]}`;
  }

  setRange(s, e, source) {
    const max = this.periods.length - 1;
    s = Math.max(0, Math.min(max, s)); e = Math.max(s, Math.min(max, e));
    this.range = [s, e];
    this.syncing = true;
    for (const c of this.cards) {
      if (!c.handle) continue;
      if (c.handle !== source) c.handle.chart.dispatchAction({ type: 'dataZoom', startValue: s, endValue: e });
      c.handle.chart.setOption({ xAxis: { axisLabel: { interval: this.labelInterval() } } });
    }
    this.syncing = false;
    this.updateFilterUi();
    this.cards.forEach((c) => { if (c.showingTable) this.renderTable(c); });
  }

  /**
   * spec: { title, sub, estimated, callout, legend, note, aria, unit, columns, tall,
   *         build(range) -> echarts option }
   */
  addCard(parent, spec) {
    const card = { spec, showingTable: false, handle: null };
    const chartEl = h('div', { class: `chart${spec.tall ? ' tall' : ''}` });
    const tableWrap = h('div', { class: 'table-wrap', hidden: true, tabindex: '0', role: 'region', 'aria-label': `${spec.title} — ${t('tableView')}` });
    const toggle = h('button', { type: 'button', class: 'btn', 'aria-pressed': 'false', text: t('tableView') });
    toggle.addEventListener('click', () => {
      card.showingTable = !card.showingTable;
      toggle.setAttribute('aria-pressed', String(card.showingTable));
      toggle.textContent = card.showingTable ? t('chartView') : t('tableView');
      chartEl.hidden = card.showingTable; tableWrap.hidden = !card.showingTable;
      if (card.showingTable) this.renderTable(card);
      else if (card.handle) { card.handle.chart.resize(); }
    });
    const head = h('div', { class: 'card-head' },
      h('div', {}, h('h2', { text: spec.title }), spec.sub ? h('p', { class: 'card-sub', text: spec.sub }) : null),
      h('div', { class: 'controls' }, spec.estimated ? h('span', { class: 'chip', text: t('estimated') }) : null, toggle));
    const el = h('section', { class: 'card', 'aria-label': spec.title },
      head, spec.callout ? h('p', { class: 'callout', text: spec.callout }) : null,
      spec.legend && spec.legend.length ? legendRow(spec.legend) : null,
      chartEl, tableWrap, spec.note ? h('p', { class: 'card-note', text: spec.note }) : null);
    parent.append(el);
    card.el = el; card.tableWrap = tableWrap; card.chartEl = chartEl;
    card.handle = mountChart(chartEl, spec.build(this.range, this.labelInterval(), chartEl.clientWidth), { aria: spec.aria });
    if (card.handle) {
      card.handle.chart.on('datazoom', () => {
        if (this.syncing) return;
        const dz = card.handle.chart.getOption().dataZoom[0];
        const max = this.periods.length - 1;
        const s = dz.startValue != null ? Math.round(dz.startValue) : Math.round((dz.start / 100) * max);
        const e = dz.endValue != null ? Math.round(dz.endValue) : Math.round((dz.end / 100) * max);
        this.setRange(s, e, card.handle);
      });
    }
    this.cards.push(card);
    return card;
  }

  renderTable(card) {
    const cols = card.spec.columns || [];
    const [s, e] = this.range;
    const thead = h('thead', {}, h('tr', {}, h('th', { scope: 'col', text: t('period') }),
      cols.map((c) => h('th', { scope: 'col', text: c.unit ? `${c.label} (${unitLabel(c.unit)})` : c.label }))));
    const rows = [];
    for (let i = e; i >= s; i--) {
      rows.push(h('tr', {}, h('th', { scope: 'row', text: this.periods[i] }),
        cols.map((c) => h('td', { text: formatCell(this.doc.series[c.id]?.[i], c.unit) }))));
    }
    card.tableWrap.replaceChildren(h('table', {}, h('caption', { class: 'visually-hidden', text: card.spec.title }), thead, h('tbody', {}, rows)));
  }

  clearCards() {
    this.cards.forEach((c) => { disposeChart(c.handle); c.el.remove(); });
    this.cards = [];
  }
}

export function pageHead(localized) {
  const { name, description } = localized;
  return h('div', { class: 'page-head' },
    h('a', { class: 'breadcrumb', href: '#/', text: `← ${t('allDatasets')}` }),
    h('h1', { id: 'page-title', tabindex: '-1', text: name }),
    description ? h('p', { text: description }) : null);
}
