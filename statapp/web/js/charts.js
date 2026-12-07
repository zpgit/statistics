// ECharts option builders. Colors come from the CSS custom properties so light, dark and the
// theme toggle all flow through one place (styles.css).
import { formatTick, formatValue, formatPeriod, escapeHtml } from './format.js';
import { t } from './i18n.js';

const echarts = window.echarts;
const live = new Set();

export function themeColors() {
  const cs = getComputedStyle(document.documentElement);
  const v = (n) => cs.getPropertyValue(n).trim();
  return {
    surface: v('--surface-1'), text: v('--text-primary'), textSecondary: v('--text-secondary'),
    grid: v('--grid'), axis: v('--axis'), hover: v('--hover'), font: v('--font'),
    series: [1, 2, 3, 4, 5, 6, 7, 8].map((i) => v(`--series-${i}`)),
    pos: v('--pole-pos'), neg: v('--pole-neg'),
  };
}

/** Categorical slot by index; never cycles — past eight, fall back to neutral. */
export const slotColor = (colors, index) => (index >= 0 && index < 8 ? colors.series[index] : colors.textSecondary);

export function mountChart(el, option, { aria } = {}) {
  if (!echarts) { el.textContent = 'ECharts failed to load.'; return null; }
  if (aria) { el.setAttribute('role', 'img'); el.setAttribute('aria-label', aria); }
  const chart = echarts.init(el, null, { renderer: 'canvas' });
  chart.setOption(option);
  const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => chart.resize()) : null;
  if (ro) ro.observe(el);
  const handle = { chart, el, ro };
  live.add(handle);
  return handle;
}

export function disposeChart(handle) {
  if (!handle || !live.has(handle)) return;
  if (handle.ro) handle.ro.disconnect();
  handle.chart.dispose();
  live.delete(handle);
}

export function disposeAll() { [...live].forEach(disposeChart); }
window.addEventListener('resize', () => live.forEach((h) => h.chart.resize()));

function tooltipFor({ periods, freq, unit, colors }) {
  return (items) => {
    const list = (Array.isArray(items) ? items : [items]).filter((p) => p.value != null && !Number.isNaN(p.value));
    if (!list.length) return '';
    const head = `<div style="color:${colors.textSecondary};font-size:12px;margin-bottom:4px">${escapeHtml(formatPeriod(periods[list[0].dataIndex], freq))}</div>`;
    const rows = list.map((p) => {
      const val = Array.isArray(p.value) ? p.value[p.value.length - 1] : p.value;
      return `<div style="display:flex;align-items:center;gap:8px;line-height:1.6">`
        + `<span style="display:inline-block;width:12px;height:3px;border-radius:2px;background:${p.color}"></span>`
        + `<strong style="font-weight:600">${escapeHtml(formatValue(val, unit))}</strong>`
        + `<span style="color:${colors.textSecondary}">${escapeHtml(p.seriesName)}</span></div>`;
    }).join('');
    return head + rows;
  };
}

function baseOption({ periods, freq, unit, colors, range, slider, scale, bar, formatter, interval }) {
  const dz = { xAxisIndex: 0, filterMode: 'filter', startValue: range[0], endValue: range[1] };
  const dataZoom = [{ type: 'inside', ...dz, zoomOnMouseWheel: 'ctrl', moveOnMouseMove: false,
    moveOnMouseWheel: false, preventDefaultMouseMove: false }];
  if (slider) {
    dataZoom.push({
      type: 'slider', ...dz, height: 24, bottom: 4, showDetail: false, brushSelect: false,
      borderColor: 'transparent', backgroundColor: 'transparent', fillerColor: colors.hover,
      handleSize: 18, handleStyle: { color: colors.surface, borderColor: colors.axis, borderWidth: 1 },
      moveHandleStyle: { color: colors.axis },
      dataBackground: { lineStyle: { color: colors.grid }, areaStyle: { color: colors.grid, opacity: 0.6 } },
      selectedDataBackground: { lineStyle: { color: colors.axis }, areaStyle: { color: colors.axis, opacity: 0.3 } },
    });
  }
  return {
    animation: false,
    backgroundColor: 'transparent',
    textStyle: { fontFamily: colors.font, color: colors.textSecondary },
    grid: { left: 4, right: 16, top: 16, bottom: slider ? 40 : 4, containLabel: true },
    tooltip: {
      trigger: 'axis', confine: true, backgroundColor: colors.surface, borderColor: colors.axis, borderWidth: 1,
      padding: [8, 12], textStyle: { color: colors.text, fontSize: 13 }, extraCssText: 'box-shadow:none;',
      axisPointer: bar
        ? { type: 'shadow', shadowStyle: { color: colors.hover } }
        : { type: 'line', lineStyle: { color: colors.axis, width: 1, type: 'solid' } },
      formatter: formatter || tooltipFor({ periods, freq, unit, colors }),
    },
    xAxis: {
      type: 'category', data: periods, boundaryGap: !!bar,
      axisLine: { show: true, onZero: false, lineStyle: { color: colors.axis, width: 1 } },
      axisTick: { show: false },
      axisLabel: {
        color: colors.textSecondary, hideOverlap: true, margin: 10, interval: interval ?? 'auto',
        formatter: freq === 'M' ? (p) => (p.endsWith('-01') ? p.slice(0, 4) : p) : undefined,
      },
      axisPointer: { snap: true },
    },
    yAxis: {
      type: 'value', scale: !!scale, splitNumber: 4,
      axisLine: { show: false }, axisTick: { show: false },
      axisLabel: { color: colors.textSecondary, formatter: (v) => formatTick(v, unit) },
      splitLine: { lineStyle: { color: colors.grid, width: 1, type: 'solid' } },
    },
    dataZoom,
  };
}

const zeroLine = (colors) => ({
  silent: true, symbol: 'none', animation: false, label: { show: false },
  lineStyle: { color: colors.axis, width: 1, type: 'solid' }, data: [{ yAxis: 0 }],
});

function lastIndex(values) {
  for (let i = values.length - 1; i >= 0; i--) if (values[i] != null) return i;
  return -1;
}

let measureCtx = null;
function textWidth(text, font, size = 12) {
  measureCtx = measureCtx || document.createElement('canvas').getContext('2d');
  measureCtx.font = `${size}px ${font}`;
  return Math.ceil(measureCtx.measureText(text).width);
}

/**
 * Multi-series line chart. series: [{name, color, data, endLabel?: bool, labelName?: bool}]
 * End labels sit to the right of the last point (value, plus name when there is room);
 * overlapping labels are hidden rather than nudged, since the legend and tooltip carry them.
 * The legend is rendered as HTML by the card, so the chart itself carries none.
 */
export function lineOption({ periods, freq, unit, series, colors, range, slider, refZero, interval, width = 0 }) {
  const opt = baseOption({ periods, freq, unit, colors, range, slider, scale: !refZero, interval });
  let pad = 0;
  opt.series = series.map((s, i) => {
    const last = lastIndex(s.data);
    const out = {
      type: 'line', name: s.name, data: s.data, showSymbol: true, symbol: 'circle',
      symbolSize: (_v, p) => (p.dataIndex === last ? 8 : 0), connectNulls: false,
      lineStyle: { width: 2, color: s.color, cap: 'round', join: 'round' },
      itemStyle: { color: s.color, borderColor: colors.surface, borderWidth: 2 },
      emphasis: { disabled: false, scale: 1.5 }, z: 3 + i,
    };
    if (s.endLabel && last >= 0) {
      const withName = s.labelName && width >= 640;
      const text = (v) => (withName ? `${s.name}  ${formatValue(v, unit)}` : formatValue(v, unit));
      pad = Math.max(pad, textWidth(text(s.data[last]), colors.font) + 16);
      out.endLabel = {
        show: true, color: colors.textSecondary, fontSize: 12, distance: 8,
        formatter: (p) => text(Array.isArray(p.value) ? p.value[p.value.length - 1] : p.value),
      };
      out.labelLayout = { hideOverlap: true };
    }
    if (refZero && i === 0) out.markLine = zeroLine(colors);
    return out;
  });
  opt.grid.right = 16 + pad;
  return opt;
}

/** Single-series bar chart, colored by sign (diverging poles) or by one fixed `color`. negFrom marks a shaded negative era. */
export function barOption({ periods, freq, unit, name, data, colors, range, slider, shadeFrom, interval, color }) {
  const opt = baseOption({ periods, freq, unit, colors, range, slider, scale: false, bar: true, interval });
  opt.series = [{
    type: 'bar', name, barMaxWidth: 24, barCategoryGap: '30%',
    data: data.map((v) => (v == null ? null : {
      value: v,
      itemStyle: { color: color || (v >= 0 ? colors.pos : colors.neg), borderRadius: v >= 0 ? [4, 4, 0, 0] : [0, 0, 4, 4] },
    })),
    emphasis: { itemStyle: { borderColor: colors.text, borderWidth: 1 } },
    markLine: zeroLine(colors),
  }];
  if (shadeFrom != null && shadeFrom >= 0) {
    opt.series[0].markArea = {
      silent: true, itemStyle: { color: colors.neg, opacity: 0.08 }, label: { show: false },
      data: [[{ xAxis: periods[shadeFrom] }, { xAxis: periods[periods.length - 1] }]],
    };
  }
  return opt;
}

/**
 * Line (series[0], the close) over a light high-low band. The band is the stacked-area trick:
 * an invisible `low` area plus a `high - low` area on top; the tooltip reads real values from
 * the source arrays. `log` switches to a log axis (all values must be positive).
 * labels: { close, band, high, low }
 */
export function bandLineOption({ periods, freq, unit, colors, range, slider, interval, width = 0, log, close, high, low, color, labels }) {
  const opt = baseOption({
    periods, freq, unit, colors, range, slider, scale: true, interval,
    formatter: (items) => {
      const list = Array.isArray(items) ? items : [items];
      const i = list.length ? list[0].dataIndex : -1;
      if (i < 0 || close[i] == null) return '';
      const row = (sw, val, name) => `<div style="display:flex;align-items:center;gap:8px;line-height:1.6">${sw}`
        + `<strong style="font-weight:600">${escapeHtml(formatValue(val, unit))}</strong>`
        + `<span style="color:${colors.textSecondary}">${escapeHtml(name)}</span></div>`;
      const line = `<span style="display:inline-block;width:12px;height:3px;border-radius:2px;background:${color}"></span>`;
      const band = `<span style="display:inline-block;width:12px;height:8px;border-radius:2px;background:${color};opacity:0.3"></span>`;
      return `<div style="color:${colors.textSecondary};font-size:12px;margin-bottom:4px">${escapeHtml(formatPeriod(periods[i], freq))}</div>`
        + row(line, close[i], labels.close)
        + (high[i] != null ? row(band, high[i], labels.high) : '')
        + (low[i] != null ? row(band, low[i], labels.low) : '');
    },
  });
  const last = lastIndex(close);
  const text = (v) => formatValue(v, unit);
  const pad = last >= 0 ? textWidth(text(close[last]), colors.font) + 16 : 0;
  const bandBase = { type: 'line', stack: 'band', symbol: 'none', silent: true, tooltip: { show: false }, emphasis: { disabled: true } };
  opt.series = [
    {
      type: 'line', name: labels.close, data: close, showSymbol: true, symbol: 'circle', z: 3,
      symbolSize: (_v, p) => (p.dataIndex === last ? 8 : 0),
      lineStyle: { width: 2, color, cap: 'round', join: 'round' },
      itemStyle: { color, borderColor: colors.surface, borderWidth: 2 },
      endLabel: { show: true, color: colors.textSecondary, fontSize: 12, distance: 8,
        formatter: (p) => text(Array.isArray(p.value) ? p.value[p.value.length - 1] : p.value) },
      labelLayout: { hideOverlap: true },
    },
    { ...bandBase, name: labels.low, data: low, lineStyle: { opacity: 0 }, areaStyle: { opacity: 0 }, z: 1 },
    {
      ...bandBase, name: labels.band, z: 1, lineStyle: { opacity: 0, width: 0 }, areaStyle: { color, opacity: 0.22 },
      data: high.map((h, i) => (h == null || low[i] == null ? null : h - low[i])),
    },
  ];
  opt.grid.right = 16 + pad;
  if (log) { opt.yAxis.type = 'log'; opt.yAxis.logBase = 10; 
    // Round the extent to one significant digit so end ticks read 50 / 2,000, not 55.5 / 1,900.9.
    const lows = low.filter((v) => v != null && v > 0), highs = high.filter((v) => v != null && v > 0);
    const one = (v, fn) => { const p = 10 ** Math.floor(Math.log10(v)); return fn(v / p) * p; };
    if (lows.length) opt.yAxis.min = one(Math.min(...lows), Math.floor);
    if (highs.length) opt.yAxis.max = one(Math.max(...highs), Math.ceil);
    delete opt.yAxis.scale; }
  return opt;
}

export function ariaFor(key, names, periods, range, freq) {
  return t(key, {
    names: names.join(', '), from: formatPeriod(periods[range[0]], freq), to: formatPeriod(periods[range[1]], freq),
  });
}
