// Fetch and cache the catalog and per-dataset documents. All URLs are relative.
let catalogPromise = null;
const datasetPromises = new Map();

async function getJson(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`);
  return res.json();
}

export function loadCatalog() {
  if (!catalogPromise) {
    catalogPromise = getJson('data/catalog.json').catch((e) => { catalogPromise = null; throw e; });
  }
  return catalogPromise;
}

export function loadDataset(entry) {
  if (!datasetPromises.has(entry.id)) {
    datasetPromises.set(entry.id, getJson(entry.file).catch((e) => { datasetPromises.delete(entry.id); throw e; }));
  }
  return datasetPromises.get(entry.id);
}

export const findDataset = (catalog, id) => catalog.datasets.find((d) => d.id === id);
export const findSeries = (entry, sid) => entry.series.find((s) => s.id === sid);

/**
 * Latest non-null observation of a series plus the one before it.
 * Returns { index, period, value, prevPeriod, prev, values } or null.
 */
export function latestPoint(doc, sid, offsetBack = 0) {
  const values = doc.series[sid];
  if (!values) return null;
  const idx = [];
  for (let i = values.length - 1; i >= 0 && idx.length < 2; i--) if (values[i] != null) idx.push(i);
  if (!idx.length) return null;
  const [i, j] = idx;
  return {
    index: i, period: doc.periods[i], value: values[i],
    prevPeriod: j != null ? doc.periods[j] : null, prev: j != null ? values[j] : null,
    values,
  };
}

/** Index of the first period of the trailing run of negative values, or -1. */
export function negativeRunStart(values) {
  let last = -1;
  for (let i = values.length - 1; i >= 0; i--) if (values[i] != null) { last = i; break; }
  if (last < 0 || values[last] >= 0) return -1;
  let start = last;
  for (let i = last - 1; i >= 0; i--) {
    if (values[i] == null) continue;
    if (values[i] < 0) start = i; else break;
  }
  return start;
}
