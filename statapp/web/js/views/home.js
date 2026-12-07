// Home: one card per dataset with a headline value, change vs previous period, and a sparkline.
import { h, sparkline, deltaNode } from '../ui.js';
import { t, loc, freqLabel } from '../i18n.js';
import { loadDataset, latestPoint, findSeries } from '../data.js';
import { formatValue, formatPeriod } from '../format.js';
import { headlineSeriesId } from './registry.js';

function card(entry, doc) {
  const sid = headlineSeriesId(entry);
  const s = sid ? findSeries(entry, sid) : null;
  const point = doc && s ? latestPoint(doc, sid) : null;
  const link = `#/d/${encodeURIComponent(entry.id)}`;
  const body = [
    h('div', {}, h('h2', {}, h('a', { href: link, text: loc(entry, 'name') })),
      h('div', { class: 'meta' }, h('span', { class: 'chip', text: freqLabel(entry.frequency) }))),
  ];
  if (point && s) {
    const spark = doc.series[sid].slice(-(entry.frequency === 'A' ? 30 : 36));
    body.push(h('div', {},
      h('div', { class: 'stat__label', text: loc(s, 'name') }),
      h('div', { class: 'headline' },
        h('div', { class: 'stat__value', text: formatValue(point.value, s.unit) }),
        sparkline(spark, { label: loc(s, 'name') })),
      h('div', { class: 'stat__meta' }, formatPeriod(point.period, entry.frequency),
        deltaNode(point, s.unit, entry.frequency) ? [' · ', deltaNode(point, s.unit, entry.frequency)] : null)));
  }
  body.push(h('p', { class: 'src' }, `${t('source')}: `,
    entry.source_url ? h('a', { href: entry.source_url, rel: 'noopener', text: entry.source }) : entry.source));
  body.push(h('div', {}, h('a', { class: 'btn', href: link, text: t('viewData') })));
  return h('article', { class: 'card ds-card' }, body);
}

export async function render(root, { catalog }) {
  root.append(h('div', { class: 'page-head' },
    h('h1', { id: 'page-title', tabindex: '-1', text: t('homeTitle') }), h('p', { text: t('homeIntro') })));
  const grid = h('div', { class: 'grid' });
  root.append(grid);
  const docs = await Promise.all(catalog.datasets.map((d) => loadDataset(d).catch(() => null)));
  catalog.datasets.forEach((d, i) => grid.append(card(d, docs[i])));
}
