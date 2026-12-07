// Entry point: hash routing, header/footer chrome, language and theme toggles.
import { initLang, setLang, getLang, t, loc, SUPPORTED_LANGS } from './i18n.js';
import { initTheme, setTheme, getTheme, THEME_MODES, onSystemThemeChange } from './theme.js';
import { loadCatalog, loadDataset, findDataset } from './data.js';
import { disposeAll } from './charts.js';
import { h } from './ui.js';
import { formatDate, formatDateTime } from './format.js';
import { viewFor } from './views/registry.js';
import * as home from './views/home.js';

const params = new URLSearchParams(location.search);
initLang(params.get('lang'));
initTheme(params.get('theme'));
const forceGeneric = params.get('view') === 'generic';

const header = document.getElementById('site-header');
const main = document.getElementById('app');
const footer = document.getElementById('site-footer');
let renderToken = 0;
let firstRender = true;

function route() {
  const hash = location.hash.replace(/^#/, '') || '/';
  const m = /^\/d\/([^/?#]+)\/?$/.exec(hash);
  if (m) return { name: 'dataset', id: decodeURIComponent(m[1]) };
  if (hash === '/' || hash === '') return { name: 'home' };
  return { name: 'notfound' };
}

function seg(label, items, current, onPick) {
  return h('div', { class: 'seg', role: 'group', 'aria-label': label },
    items.map(([value, text, lang]) => h('button', {
      type: 'button', 'aria-pressed': String(value === current), lang, text, onclick: () => onPick(value),
    })));
}

function renderHeader() {
  document.title = t('siteTitle');
  document.getElementById('skip-link').textContent = t('skip');
  const themeText = { system: t('themeSystem'), light: t('themeLight'), dark: t('themeDark') };
  header.replaceChildren(
    h('a', { class: 'site-title', href: '#/', text: t('siteTitle') }),
    h('div', { class: 'controls' },
      seg(t('language'), [['en', 'English', 'en'], ['zh', '中文', 'zh-CN']], getLang(), (v) => { setLang(v); draw(); }),
      seg(t('theme'), THEME_MODES.map((m) => [m, themeText[m]]), getTheme(), (v) => { setTheme(v); draw(); })));
}

function renderFooter(catalog, entry) {
  const list = entry ? [entry] : catalog.datasets;
  const updated = list.map((d) => d.last_updated).filter(Boolean).sort().pop();
  const sources = h('ul', {}, list.map((d) => h('li', {},
    entry ? '' : `${loc(d, 'name')}: `,
    d.source_url ? h('a', { href: d.source_url, rel: 'noopener', text: d.source }) : d.source)));
  footer.replaceChildren(
    h('div', {}, h('strong', { text: `${list.length > 1 ? t('sources') : t('source')}` }), sources),
    h('p', {}, `${t('lastUpdated')}: ${formatDate(updated)}`),
    h('p', {}, `${t('generatedAt')}: ${formatDateTime(catalog.generated_at)}`),
    h('div', { class: 'links' }, h('strong', { text: `${t('downloads')}:` }),
      entry ? h('a', { href: entry.csv, download: '', text: t('downloadCsv') }) : null,
      h('a', { href: 'data/catalog.json', download: '', text: t('downloadCatalog') }),
      h('a', { href: 'data/stats.db', download: '', text: t('downloadDb') })));
}

function message(title, text, withRetry) {
  main.replaceChildren(h('div', { class: 'card error stack' },
    h('h1', { id: 'page-title', tabindex: '-1', text: title }), h('p', { class: 'muted', text }),
    withRetry
      ? h('div', {}, h('button', { class: 'btn', type: 'button', text: t('retry'), onclick: () => draw() }))
      : h('div', {}, h('a', { class: 'btn', href: '#/', text: t('backHome') }))));
}

async function draw() {
  const token = ++renderToken;
  disposeAll();
  renderHeader();
  const r = route();
  let catalog;
  try { catalog = await loadCatalog(); } catch {
    main.replaceChildren(); footer.replaceChildren();
    message(t('loadError'), t('loadErrorText'), true);
    return;
  }
  if (token !== renderToken) return;
  const entry = r.name === 'dataset' ? findDataset(catalog, r.id) : null;
  main.replaceChildren();
  try {
    if (r.name === 'home') {
      document.title = t('siteTitle');
      await home.render(main, { catalog });
    } else if (entry) {
      document.title = `${loc(entry, 'name')} | ${t('siteTitle')}`;
      const doc = await loadDataset(entry);
      if (token !== renderToken) return;
      viewFor(entry, { forceGeneric }).render(main, { entry, doc });
    } else {
      document.title = `${t('notFoundTitle')} | ${t('siteTitle')}`;
      message(t('notFoundTitle'), t('notFoundText'), false);
    }
  } catch (e) {
    console.error(e);
    if (token === renderToken) message(t('loadError'), t('loadErrorText'), true);
  }
  if (token !== renderToken) return;
  renderFooter(catalog, entry);
  if (!firstRender && window.__routeChanged) {
    document.getElementById('page-title')?.focus({ preventScroll: true });
  }
  window.__routeChanged = false;
  firstRender = false;
}

window.addEventListener('hashchange', () => { window.__routeChanged = true; window.scrollTo(0, 0); draw(); });
onSystemThemeChange(draw);
draw();
