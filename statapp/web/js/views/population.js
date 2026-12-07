// Custom view for the population dataset: births vs deaths, natural increase, rates, total.
import { h, statTile, pageHead, Explorer } from '../ui.js';
import { t, loc, isZh } from '../i18n.js';
import { findSeries, latestPoint, negativeRunStart } from '../data.js';
import { themeColors, lineOption, barOption, ariaFor } from '../charts.js';

export const requiredSeries = ['total_pop', 'birth_rate', 'death_rate', 'births', 'deaths', 'net_increase'];

export function render(root, { entry, doc }) {
  const colors = themeColors();
  const ex = new Explorer({ entry, doc });
  const freq = ex.freq;
  const S = (id) => findSeries(entry, id);
  const name = (id) => loc(S(id), 'name');
  const spark = (id) => doc.series[id].slice(-30);

  root.append(pageHead({
    name: loc(entry, 'name'),
    description: isZh() ? (entry.description_zh || '') : entry.description,
  }));

  const net = latestPoint(doc, 'net_increase');
  root.append(h('div', { class: 'stats has-hero', role: 'group', 'aria-label': t('latest') },
    statTile({ label: t('popTitleHero'), point: net, unit: 'persons', freq, hero: true, spark: spark('net_increase'), sparkLabel: name('net_increase') }),
    statTile({ label: t('popTotal'), point: latestPoint(doc, 'total_pop'), unit: 'persons', freq }),
    statTile({ label: name('births'), point: latestPoint(doc, 'births'), unit: 'persons', freq }),
    statTile({ label: name('deaths'), point: latestPoint(doc, 'deaths'), unit: 'persons', freq })));

  root.append(ex.filterRow());
  const stack = h('div', { class: 'stack' });
  root.append(stack);

  // Births vs deaths (estimated persons)
  const bd = [
    { id: 'births', color: colors.series[0], endLabel: true, labelName: true },
    { id: 'deaths', color: colors.series[1], endLabel: true, labelName: true },
  ];
  ex.addCard(stack, {
    title: t('popBirthsDeaths'), sub: t('popBirthsDeathsSub'), estimated: true, tall: true,
    legend: bd.map((l) => ({ label: name(l.id), color: l.color })),
    note: t('popNoteEstimated'),
    aria: ariaFor('chartFor', bd.map((l) => name(l.id)), doc.periods, ex.range, freq),
    columns: bd.map((l) => ({ id: l.id, label: name(l.id), unit: 'persons' })),
    build: (range, interval, width) => lineOption({
      periods: doc.periods, freq, unit: 'persons', colors, range, interval, width, slider: true,
      series: bd.map((l) => ({ name: name(l.id), color: l.color, data: doc.series[l.id], endLabel: l.endLabel, labelName: l.labelName })),
    }),
  });

  // Natural increase (diverging bars)
  const negStart = negativeRunStart(doc.series.net_increase);
  ex.addCard(stack, {
    title: t('popNetTitle'), sub: t('popNetSub'), estimated: true,
    callout: negStart >= 0 ? t('popNegSince', { year: doc.periods[negStart] }) : null,
    legend: [{ label: t('growKey'), color: colors.pos }, { label: t('declineKey'), color: colors.neg }],
    aria: ariaFor('barChartFor', [name('net_increase')], doc.periods, ex.range, freq),
    columns: [{ id: 'net_increase', label: name('net_increase'), unit: 'persons' }],
    build: (range, interval, width) => barOption({
      periods: doc.periods, freq, unit: 'persons', colors, range, interval, width, name: name('net_increase'),
      data: doc.series.net_increase, shadeFrom: negStart,
    }),
  });

  // Rates (own chart, own unit)
  const rates = [
    { id: 'birth_rate', color: colors.series[0] },
    { id: 'death_rate', color: colors.series[1] },
  ];
  const rateLast = S('birth_rate').last, popLast = S('total_pop').last;
  ex.addCard(stack, {
    title: t('popRatesTitle'), sub: t('popRatesSub'),
    legend: rates.map((l) => ({ label: name(l.id), color: l.color })),
    note: rateLast && popLast && rateLast !== popLast ? t('popNoteLag', { rateLast, popLast }) : null,
    aria: ariaFor('chartFor', rates.map((l) => name(l.id)), doc.periods, ex.range, freq),
    columns: rates.map((l) => ({ id: l.id, label: name(l.id), unit: 'per mille' })),
    build: (range, interval, width) => lineOption({
      periods: doc.periods, freq, unit: 'per mille', colors, range, interval, width,
      series: rates.map((l) => ({ name: name(l.id), color: l.color, data: doc.series[l.id] })),
    }),
  });

  // Total population (single series, no dual axis)
  ex.addCard(stack, {
    title: t('popTotalTitle'), sub: t('popTotalSub'),
    aria: ariaFor('chartFor', [name('total_pop')], doc.periods, ex.range, freq),
    columns: [{ id: 'total_pop', label: name('total_pop'), unit: 'persons' }],
    build: (range, interval, width) => lineOption({
      periods: doc.periods, freq, unit: 'persons', colors, range, interval, width,
      series: [{ name: name('total_pop'), color: colors.series[2], data: doc.series.total_pop, endLabel: true }],
    }),
  });
}
