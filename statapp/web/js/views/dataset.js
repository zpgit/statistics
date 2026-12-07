// Generic dataset view: pick series, one chart per unit (small multiples), table view, CSV.
import { h, pageHead, Explorer } from '../ui.js';
import { t, loc, unitLabel, isZh } from '../i18n.js';
import { themeColors, lineOption, slotColor, ariaFor } from '../charts.js';

export const requiredSeries = [];
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

export function render(root, { entry, doc }) {
  const colors = themeColors();
  const ex = new Explorer({ entry, doc });
  const freq = ex.freq;
  const usable = entry.series.filter((s) => s.count > 0 && doc.series[s.id]);

  root.append(pageHead({
    name: loc(entry, 'name'),
    description: isZh() ? (entry.description_zh || '') : entry.description,
  }));

  const selected = new Set(usable.slice(0, 3).map((s) => s.id));
  const picker = h('fieldset', { class: 'series-picker' }, h('legend', { text: t('series') }),
    usable.map((s) => {
      const input = h('input', { type: 'checkbox', value: s.id, checked: selected.has(s.id) });
      input.addEventListener('change', () => {
        input.checked ? selected.add(s.id) : selected.delete(s.id);
        draw();
      });
      const color = slotColor(colors, entry.series.indexOf(s));
      return h('label', {}, input, h('span', { class: 'swatch', style: `background:${color}` }),
        h('span', { text: loc(s, 'name') }),
        s.derived ? h('span', { class: 'chip', text: t('seriesDerived') }) : null);
    }));
  root.append(picker);
  root.append(ex.filterRow());
  const stack = h('div', { class: 'stack' });
  root.append(stack);

  function draw() {
    ex.clearCards();
    stack.replaceChildren();
    const chosen = usable.filter((s) => selected.has(s.id));
    if (!chosen.length) { stack.append(h('p', { class: 'card muted', text: t('noSeries') })); return; }
    const byUnit = new Map();
    for (const s of chosen) {
      if (!byUnit.has(s.unit)) byUnit.set(s.unit, []);
      byUnit.get(s.unit).push(s);
    }
    let first = true;
    for (const [unit, list] of byUnit) {
      const lines = list.map((s) => ({
        id: s.id, name: loc(s, 'name'), color: slotColor(colors, entry.series.indexOf(s)),
      }));
      const single = lines.length === 1;
      const isFirst = first;
      ex.addCard(stack, {
        title: single ? lines[0].name : cap(unitLabel(unit)), sub: single ? unitLabel(unit) : null,
        legend: single ? null : lines.map((l) => ({ label: l.name, color: l.color })),
        note: list.some((s) => s.derived) ? list.filter((s) => s.derived).map((s) => s.description).filter(Boolean).join(' ') || null : null,
        aria: ariaFor('chartFor', lines.map((l) => l.name), doc.periods, ex.range, freq),
        columns: lines.map((l) => ({ id: l.id, label: l.name, unit })),
        build: (range, interval, width) => lineOption({
          periods: doc.periods, freq, unit, colors, range, interval, width, slider: isFirst,
          series: lines.map((l) => ({ name: l.name, color: l.color, data: doc.series[l.id] })),
        }),
      });
      first = false;
    }
  }
  draw();
}
