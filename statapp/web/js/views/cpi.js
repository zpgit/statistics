// Custom view for the consumer price index dataset.
import { h, statTile, pageHead, Explorer } from '../ui.js';
import { t, loc, isZh } from '../i18n.js';
import { findSeries, latestPoint } from '../data.js';
import { themeColors, lineOption, barOption, ariaFor } from '../charts.js';

export const requiredSeries = ['cpi_yoy', 'cpi_mom', 'cpi_urban_yoy', 'cpi_rural_yoy'];

export function render(root, { entry, doc }) {
  const colors = themeColors();
  const ex = new Explorer({ entry, doc });
  const freq = ex.freq;
  const S = (id) => findSeries(entry, id);
  const name = (id) => loc(S(id), 'name');
  const tail = (id) => doc.series[id].slice(-24);

  root.append(pageHead({
    name: loc(entry, 'name'),
    description: isZh() ? (entry.description_zh || '') : entry.description,
  }));

  const yoy = latestPoint(doc, 'cpi_yoy');
  const mom = latestPoint(doc, 'cpi_mom');
  const urban = latestPoint(doc, 'cpi_urban_yoy');
  const rural = latestPoint(doc, 'cpi_rural_yoy');
  root.append(h('div', { class: 'stats has-hero', role: 'group', 'aria-label': t('latest') },
    statTile({ label: t('cpiHero'), point: yoy, unit: '%', freq, hero: true, spark: tail('cpi_yoy'), sparkLabel: name('cpi_yoy') }),
    statTile({ label: t('cpiMomTile'), point: mom, unit: '%', freq }),
    statTile({ label: t('cpiUrbanTile'), point: urban, unit: '%', freq }),
    statTile({ label: t('cpiRuralTile'), point: rural, unit: '%', freq })));

  root.append(ex.filterRow());
  const stack = h('div', { class: 'stack' });
  root.append(stack);

  const lines = [
    { id: 'cpi_yoy', short: t('cpiNational'), color: colors.series[0], endLabel: true },
    { id: 'cpi_urban_yoy', short: t('cpiUrban'), color: colors.series[1] },
    { id: 'cpi_rural_yoy', short: t('cpiRural'), color: colors.series[2] },
  ];
  ex.addCard(stack, {
    title: t('cpiYoyTitle'), sub: t('cpiYoySub'), tall: true,
    legend: lines.map((l) => ({ label: l.short, color: l.color })),
    aria: ariaFor('chartFor', lines.map((l) => l.short), doc.periods, ex.range, freq),
    columns: lines.map((l) => ({ id: l.id, label: name(l.id), unit: '%' })),
    build: (range, interval, width) => lineOption({
      periods: doc.periods, freq, unit: '%', colors, range, interval, width, slider: true, refZero: true,
      series: lines.map((l) => ({ name: l.short, color: l.color, data: doc.series[l.id], endLabel: l.endLabel })),
    }),
  });

  ex.addCard(stack, {
    title: t('cpiMomTitle'), sub: t('cpiMomSub'),
    legend: [{ label: t('riseKey'), color: colors.pos }, { label: t('fallKey'), color: colors.neg }],
    aria: ariaFor('barChartFor', [name('cpi_mom')], doc.periods, ex.range, freq),
    columns: [{ id: 'cpi_mom', label: name('cpi_mom'), unit: '%' }],
    build: (range, interval, width) => barOption({
      periods: doc.periods, freq, unit: '%', colors, range, interval, width, name: name('cpi_mom'), data: doc.series.cpi_mom,
    }),
  });
}
