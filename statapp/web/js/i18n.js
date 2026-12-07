// Language state and UI strings (English and Chinese). All copy is sentence case.
const STORE = 'stats.lang';
const SUPPORTED = ['en', 'zh'];

const STRINGS = {
  en: {
    siteTitle: 'China public statistics',
    skip: 'Skip to content',
    language: 'Language',
    theme: 'Theme',
    themeSystem: 'System',
    themeLight: 'Light',
    themeDark: 'Dark',
    homeTitle: 'Datasets',
    homeIntro: 'Public data on China’s economy and society. Each dataset names its source.',
    freqM: 'Monthly', freqQ: 'Quarterly', freqA: 'Annual',
    vsPrevM: 'vs previous month', vsPrevQ: 'vs previous quarter', vsPrevA: 'vs previous year',
    latest: 'Latest',
    viewData: 'View data',
    allDatasets: 'All datasets',
    source: 'Source',
    sources: 'Sources',
    lastUpdated: 'Last updated',
    generatedAt: 'Data generated',
    downloads: 'Downloads',
    downloadCsv: 'Download CSV',
    downloadCatalog: 'Catalog (JSON)',
    downloadDb: 'SQLite database',
    notFoundTitle: 'Page not found',
    notFoundText: 'We could not find that page or dataset.',
    backHome: 'Back to all datasets',
    loadError: 'Could not load data',
    loadErrorText: 'Check your connection and try again.',
    retry: 'Try again',
    timeRange: 'Time range',
    showing: 'Showing',
    presetAll: 'All',
    presetY: '{n}Y',
    tableView: 'Table view',
    chartView: 'Chart view',
    period: 'Period',
    estimated: 'Estimated',
    series: 'Series',
    noSeries: 'Select at least one series to draw a chart.',
    noData: 'No data in this range.',
    pp: 'pp',
    up: 'up', down: 'down',
    unit_persons: 'persons', 'unit_per mille': 'per mille', unit_index: 'index', 'unit_%': '%', 'unit_100 million shares': '100 million shares',
    chartFor: 'Line chart of {names}, {from} to {to}. Values are listed in the table view.',
    barChartFor: 'Bar chart of {names}, {from} to {to}, colored by sign. Values are listed in the table view.',
    cpiNational: 'National', cpiUrban: 'Urban', cpiRural: 'Rural',
    riseKey: 'Rise', fallKey: 'Fall', growKey: 'Growth', declineKey: 'Decline',
    // CPI
    cpiHero: 'Consumer price index, year-on-year',
    cpiMomTile: 'Month-on-month',
    cpiUrbanTile: 'Urban, year-on-year',
    cpiRuralTile: 'Rural, year-on-year',
    cpiYoyTitle: 'Year-on-year change',
    cpiYoySub: 'National, urban and rural, % change vs same month a year earlier',
    cpiMomTitle: 'Month-on-month change',
    cpiMomSub: 'National, % change vs previous month; blue is a rise, red a fall',
    // Population
    popTitleHero: 'Natural increase (estimated)',
    popTotal: 'Total population',
    popBirthsDeaths: 'Births and deaths',
    popBirthsDeathsSub: 'Estimated, persons per year',
    popNetTitle: 'Natural increase',
    popNetSub: 'Estimated births minus deaths, persons per year; blue is growth, red is decline',
    popNegSince: 'Natural increase has been negative since {year}.',
    popRatesTitle: 'Birth and death rates',
    popRatesSub: 'Per 1,000 people per year',
    popTotalTitle: 'Total population',
    popTotalSub: 'Persons, at year end',
    popNoteEstimated: 'Births, deaths and natural increase are estimates: the rate times the average of the current and previous year’s population.',
    popNoteLag: 'Rates lag population by a year: rates run to {rateLast}, total population to {popLast}.',
    // SSE composite
    sseHero: 'Month-end close', sseMonthTile: 'Monthly change', sseYtdTile: 'Year to date', sse12mTile: '12-month change',
    sseMtd: 'Month to date',
    sseLog: 'Log scale',
    sseClose: 'Close', sseHigh: 'High', sseLow: 'Low', sseRange: 'Monthly high–low range',
    sseIndexTitle: 'Index level', sseIndexSub: 'Month-end close with the monthly high–low range',
    sseChangeTitle: 'Monthly change', sseChangeSub: 'Change in the close vs previous month, %; blue is a rise, red a fall',
    sseVolTitle: 'Trading volume', sseVolSub: 'Shares traded per month, 100 million shares',
    sseAnnualTitle: 'Annual change', sseAnnualSub: 'Year-end close vs previous year-end, %; blue is a rise, red a fall',
    sseYtdLabel: '{year} (YTD)',
    seriesDerived: 'derived',
  },
  zh: {
    siteTitle: '中国公开统计数据',
    skip: '跳到主要内容',
    language: '语言',
    theme: '主题',
    themeSystem: '跟随系统',
    themeLight: '浅色',
    themeDark: '深色',
    homeTitle: '数据集',
    homeIntro: '中国经济与社会公开数据，每个数据集均注明来源。',
    freqM: '月度', freqQ: '季度', freqA: '年度',
    vsPrevM: '较上月', vsPrevQ: '较上季度', vsPrevA: '较上年',
    latest: '最新',
    viewData: '查看数据',
    allDatasets: '全部数据集',
    source: '来源',
    sources: '数据来源',
    lastUpdated: '最近更新',
    generatedAt: '数据生成时间',
    downloads: '下载',
    downloadCsv: '下载 CSV',
    downloadCatalog: '数据目录 (JSON)',
    downloadDb: 'SQLite 数据库',
    notFoundTitle: '页面未找到',
    notFoundText: '找不到该页面或数据集。',
    backHome: '返回全部数据集',
    loadError: '无法加载数据',
    loadErrorText: '请检查网络连接后重试。',
    retry: '重试',
    timeRange: '时间范围',
    showing: '当前显示',
    presetAll: '全部',
    presetY: '{n}年',
    tableView: '表格视图',
    chartView: '图表视图',
    period: '期间',
    estimated: '估算',
    series: '数据系列',
    noSeries: '请至少选择一个数据系列以绘制图表。',
    noData: '该范围内没有数据。',
    pp: '个百分点',
    up: '上升', down: '下降',
    unit_persons: '人', 'unit_per mille': '‰', unit_index: '指数', 'unit_%': '%', 'unit_100 million shares': '亿股',
    chartFor: '{names}折线图，{from}至{to}。具体数值见表格视图。',
    barChartFor: '{names}柱状图，{from}至{to}，按正负着色。具体数值见表格视图。',
    cpiNational: '全国', cpiUrban: '城市', cpiRural: '农村',
    riseKey: '上涨', fallKey: '下降', growKey: '增长', declineKey: '减少',
    cpiHero: '居民消费价格指数，同比',
    cpiMomTile: '环比',
    cpiUrbanTile: '城市，同比',
    cpiRuralTile: '农村，同比',
    cpiYoyTitle: '同比变化',
    cpiYoySub: '全国、城市和农村，较上年同月的变化（%）',
    cpiMomTitle: '环比变化',
    cpiMomSub: '全国，较上月的变化（%）；蓝色为上涨，红色为下降',
    popTitleHero: '自然增长人口（估算）',
    popTotal: '总人口',
    popBirthsDeaths: '出生与死亡人口',
    popBirthsDeathsSub: '估算值，每年人数',
    popNetTitle: '自然增长人口',
    popNetSub: '估算出生人口减死亡人口，每年人数；蓝色为增长，红色为减少',
    popNegSince: '自然增长人口自{year}年起为负。',
    popRatesTitle: '出生率与死亡率',
    popRatesSub: '每年每千人',
    popTotalTitle: '总人口',
    popTotalSub: '人，年末数',
    popNoteEstimated: '出生人口、死亡人口和自然增长人口为估算值：比率乘以当年与上一年人口的平均数。',
    popNoteLag: '比率比总人口滞后一年：比率至{rateLast}年，总人口至{popLast}年。',
    sseHero: '月末收盘', sseMonthTile: '月涨跌幅', sseYtdTile: '年初至今', sse12mTile: '近12个月涨跌幅',
    sseMtd: '本月至今',
    sseLog: '对数坐标',
    sseClose: '收盘', sseHigh: '最高', sseLow: '最低', sseRange: '月内最高最低区间',
    sseIndexTitle: '指数走势', sseIndexSub: '月末收盘及月内最高最低区间',
    sseChangeTitle: '月涨跌幅', sseChangeSub: '收盘较上月的变化（%）；蓝色为上涨，红色为下跌',
    sseVolTitle: '成交量', sseVolSub: '每月成交股数，亿股',
    sseAnnualTitle: '年度涨跌幅', sseAnnualSub: '年末收盘较上年末的变化（%）；蓝色为上涨，红色为下跌',
    sseYtdLabel: '{year}（年初至今）',
    seriesDerived: '衍生',
  },
};

export const SUPPORTED_LANGS = SUPPORTED;
let lang = 'en';

export function detectLang() {
  let saved = null;
  try { saved = localStorage.getItem(STORE); } catch { /* storage unavailable */ }
  if (SUPPORTED.includes(saved)) return saved;
  const nav = (navigator.languages && navigator.languages[0]) || navigator.language || 'en';
  return /^zh/i.test(nav) ? 'zh' : 'en';
}

export function initLang(override) {
  lang = SUPPORTED.includes(override) ? override : detectLang();
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
  return lang;
}

export function setLang(next) {
  if (!SUPPORTED.includes(next)) return;
  lang = next;
  try { localStorage.setItem(STORE, next); } catch { /* ignore */ }
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
}

export const getLang = () => lang;
export const isZh = () => lang === 'zh';

export function t(key, params = {}) {
  const s = STRINGS[lang][key] ?? STRINGS.en[key] ?? key;
  return s.replace(/\{(\w+)\}/g, (_, k) => (params[k] ?? ''));
}

/** Localized field of a catalog object: loc(ds, 'name') -> name_zh in Chinese when present. */
export function loc(obj, field) {
  if (!obj) return '';
  return (lang === 'zh' && obj[`${field}_zh`]) || obj[field] || '';
}

export const freqLabel = (f) => t(`freq${f}`);
export const unitLabel = (u) => {
  const k = `unit_${u}`;
  return STRINGS[lang][k] ?? STRINGS.en[k] ?? u;
};
