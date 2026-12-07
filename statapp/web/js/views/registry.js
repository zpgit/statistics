// Maps dataset ids to custom views and headline series. Anything not listed here
// (including datasets added later in YAML) automatically gets the generic view.
import * as cpi from './cpi.js';
import * as population from './population.js';
import * as sse from './sse.js';
import * as generic from './dataset.js';

const ENTRIES = {
  china_cpi: { headline: 'cpi_yoy', view: cpi },
  china_population: { headline: 'net_increase', view: population },
  sse_composite: { headline: 'close', view: sse },
};

/** Series id shown on the home card: the configured one if present, else the first series with data. */
export function headlineSeriesId(entry) {
  const configured = ENTRIES[entry.id]?.headline;
  if (configured && entry.series.some((s) => s.id === configured)) return configured;
  return (entry.series.find((s) => s.count > 0) || entry.series[0])?.id;
}

/** Custom view if one is registered and the dataset has the series it needs; else generic. */
export function viewFor(entry, { forceGeneric = false } = {}) {
  const custom = ENTRIES[entry.id]?.view;
  if (!forceGeneric && custom) {
    const have = new Set(entry.series.map((s) => s.id));
    if ((custom.requiredSeries || []).every((id) => have.has(id))) return custom;
  }
  return generic;
}
