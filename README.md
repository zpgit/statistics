# Public statistics

A small Python tool that collects public statistics into a SQLite database and publishes them as a static, bilingual (English/Chinese) ECharts site on GitHub Pages. Datasets are defined in YAML, so adding an indicator usually needs no code. Current datasets: China consumer price index (CPI), China population, births and deaths, and the SSE Composite Index. A scheduled GitHub Actions workflow refreshes the data daily and redeploys the site.

## Data sources

| Dataset | Provider | Source | Frequency | Coverage notes |
|---|---|---|---|---|
| `china_cpi` | `eastmoney` | National Bureau of Statistics of China (NBS), republished by the Eastmoney data center (report `RPT_ECONOMY_CPI`) | Monthly | 2008-01 onward. National, urban and rural year-on-year change; national month-on-month change; two index series. |
| `sse_composite` | `tencent_kline` (fallback `eastmoney_kline`) | Shanghai Stock Exchange (SSE) Composite Index, via Tencent Finance K-line data (symbol `sh000001`); Eastmoney (secid `1.000001`) is the fallback | Monthly | 1990-12 onward. Month-end close, monthly high and low, trading volume (100 million shares), and monthly change (derived from close). The latest month is month-to-date. |
| `china_population` | `nbs` (fallback `worldbank`) | National Bureau of Statistics of China data portal; World Bank World Development Indicators if NBS is unreachable | Annual | 1949 onward. Year-end population, birth rate, death rate and natural growth rate. Births, deaths and natural increase are estimates: rate × average of current and previous year-end population. |

NBS retired its legacy query API. Population comes from the new NBS data portal (an undocumented API used by its web pages, so it may change). CPI is fetched from Eastmoney, which republishes the NBS figures. Every page of the site shows the source and a link for each dataset.

## Quick start

Requires Python 3.11 or later.

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Then:

```bash
stats update                      # fetch all datasets into data/stats.db
stats list                        # datasets, latest period, last update time
stats show china_cpi -n 6         # last 6 periods as a table
stats serve                       # build the site and serve it
```

Open http://127.0.0.1:8000. The server binds to loopback only.

## CLI reference

Global options go before the command, for example `stats --db other.db update`.

| Option | Description |
|---|---|
| `--db PATH` | SQLite database file. Default `data/stats.db`. Environment variable: `STATS_DB`. |
| `--datasets-dir PATH` | Directory with dataset YAML files. Default: the bundled `statapp/datasets`. |

| Command | Key options | Description |
|---|---|---|
| `stats list` | | List datasets with frequency, provider, series count, latest period and last update time. |
| `stats update [ID...]` | `--full` | Fetch new data for the given datasets (default: all). `--full` re-fetches the full history. Exits with code 1 if any dataset failed. |
| `stats show ID` | `-s/--series` (repeatable), `-n/--last N` (default 12), `--all` | Print a dataset as a table with periods as rows. |
| `stats export ID` | `-f/--format csv\|json`, `-o/--output FILE` | Export a dataset as wide CSV or JSON. Writes to stdout without `-o`. |
| `stats build-site` | `--out DIR` (default `site`), `--no-db` | Build the static site. `--no-db` leaves `stats.db` out of the output. |
| `stats serve` | `--out DIR`, `--port N` (default 8000), `--build/--no-build` | Build (by default) and serve the site on 127.0.0.1. |

`python -m statapp` is equivalent to `stats`.

## How it works

```
YAML datasets ─► providers ─► updater ─► SQLite ─► sitebuild ─► static web (ECharts)
                (eastmoney,    (fetch,    (data/     (JSON, CSV,   (site/)
                 worldbank)     derive)    stats.db)  db copy)
```

- **Providers** (`statapp/providers/`) know how to talk to one remote service. What to fetch comes from the dataset YAML.
- **Incremental updates.** After the first run, `stats update` fetches only periods since the latest stored period, minus an overlap that catches revisions: 12 months, 4 quarters or 3 years, depending on the dataset frequency. `--full` re-fetches everything.
- **Fallback.** A dataset can name a second provider. If the primary fetch fails, the updater uses the fallback for the series it covers. Its optional `scale` per series converts units (for example persons to 10,000 persons is `0.0001`). The fallback is noted in the update log and in the command output.
- **Derived series** are recomputed from the full stored history after every update, in dependency order. They are never fetched.
- **Transactions and logging.** Observations and derived values are written in one transaction, so a failed update leaves the database unchanged. Each run is recorded in the `update_log` table (status, rows written, message).
- **Site build** exports a JSON and a CSV file per dataset, a catalog, and a copy of the database, then copies the static frontend from `statapp/web/`.

## Adding a dataset

### A. YAML only, with an existing provider

Create a file in `statapp/datasets/` (or in a directory passed with `--datasets-dir`). The loader rejects unknown keys and reports the file and key at fault. This example uses every supported key:

```yaml
id: china_example               # required; lowercase letters, digits, underscores; starts with a letter
name: China example indicator   # required
name_zh: 中国示例指标             # optional Chinese name
description: Short description  # optional
provider: worldbank             # required; a registered provider (eastmoney, eastmoney_kline, nbs, tencent_kline, worldbank)
frequency: A                    # required; M (monthly), Q (quarterly) or A (annual)
source: World Bank, WDI         # attribution shown on every page
source_url: https://data.worldbank.org/country/china
params: { country: CHN }        # provider-specific options (see below)
series:
  - id: gdp                     # required; same id rules as the dataset id
    code: NY.GDP.MKTP.CD        # provider code; exactly one of code or derived
    name: GDP                   # required
    name_zh: 国内生产总值
    unit: USD                   # required
    description: Optional text
    scale: 1.0                  # optional; multiplies fetched values (e.g. 10000 for 10k persons -> persons)
  - id: gdp_growth
    name: GDP growth
    unit: "%"
    derived: "(gdp / lag(gdp, 1) - 1) * 100"   # expression over other series
fallback:                       # optional; used when the primary provider fails
  provider: worldbank
  params: { country: CHN }
  series:
    - { id: gdp, code: NY.GDP.MKTP.CD, scale: 1.0 }   # scale is optional, non-zero
```

Provider `params`:

| Provider | Key | Description |
|---|---|---|
| `eastmoney` | `report` (required) | Report name, for example `RPT_ECONOMY_CPI`. Series `code` values are column names of the report. |
| `eastmoney` | `date_column` | Date column. Default `REPORT_DATE`. |
| `eastmoney_kline` | `secid` (required) | Eastmoney security id, for example `1.000001` (SSE Composite Index). Series `code` values are bar fields: `open`, `close`, `high`, `low`, `volume`, `amount`, `amplitude`, `change_pct`, `change`, `turnover`. |
| `eastmoney_kline` | `adjust` | Price adjustment (`fqt`): 0 none (default), 1 forward, 2 backward. |
| `tencent_kline` | `symbol` (required) | Tencent symbol, for example `sh000001` (SSE Composite Index) or `sz399001`. Monthly (`M`) data only. Series `code` values are bar fields: `open`, `close`, `high`, `low`, `volume` (lots of 100 shares). |
| `tencent_kline` | `adjust` | Price adjustment: empty (none, default), `qfq` forward, `hfq` backward. |
| `tencent_kline` | `start` | First period to keep (`YYYY-MM`); earlier bars are dropped. |
| `worldbank` | `country` | Country code. Default `CHN`. Series `code` values are indicator codes. |
| `nbs` | `region`, `region_name` | Region code and name. Default `000000000000` / 全国 (national). Series `code` values are `<catalog_id>/<indicator_id>`; find them with `python -X utf8 -m statapp.providers.nbs tree` and `... indicators <catalog_id>`. |
| `nbs` | `start`, `root_id` | Earliest period to request (default 1949 annual, 1992 quarterly, 1990 monthly) and the tree root override. Monthly and quarterly NBS catalogs are often split by era, such as 2021–2025 and 2026 onward. |

Derived expression grammar (evaluated safely, never with `eval`):

- Numbers, series ids from the same dataset, and parentheses.
- Operators `+`, `-`, `*`, `/` and unary `-`.
- `lag(x, n)`: series `x` shifted forward by `n` periods, so `lag(x, 1)` is the previous period's value. `n` must be an integer literal.
- `avg(a, b, ...)` and `sum(a, b, ...)`: at least one argument. The result is missing if any argument is missing.
- `abs(x)`.
- A derived series can use other derived series. Cycles and unknown ids are rejected on load.
- Missing values propagate. NaN and infinite results (such as division by zero) are dropped.

Check the result:

```bash
stats list
stats update china_example
stats show china_example
```

### B. Adding a provider

1. Create `statapp/providers/<name>.py` with a class that subclasses `Provider`, sets `name`, and is decorated with `@register_provider`.
2. Import the module in `statapp/providers/__init__.py` so it self-registers.
3. Fetch with `statapp.providers.http.get_json(client, url, params)`. It sets browser-like headers, retries transient failures (429 and 5xx) with backoff, and raises `ProviderError` on anything else. For POST APIs use `post_json(client, url, json_body)`, which behaves the same way.

The `fetch` contract:

```python
@register_provider
class MyProvider(Provider):
    name = "myprovider"

    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or make_client()

    def fetch(self, codes, frequency, params, since=None) -> pd.DataFrame:
        ...
```

- `codes`: mapping of series id to provider code.
- `frequency`: `"M"`, `"Q"` or `"A"`.
- `params`: options from the dataset YAML.
- `since`: canonical period; return only periods greater than or equal to it. `None` means full history.
- Return a DataFrame with exactly the columns `series_id`, `period`, `value`. Periods use the canonical format (`YYYY-MM`, `YYYY-Qn`, `YYYY`), values are floats, and rows with missing values are omitted.
- Raise `ProviderError` when data cannot be fetched or parsed. The updater validates the columns, series ids and period formats of whatever you return.

Testing:

1. Record real responses with `python scripts/capture_fixtures.py {worldbank,eastmoney,eastmoney_kline,tencent_kline,nbs,all}`. Add a capture function for your provider to the script. Fixtures go to `tests/fixtures/<provider>/`.
2. Write offline tests that pass an `httpx.Client(transport=httpx.MockTransport(handler))` to your provider and serve the fixtures. See `tests/test_eastmoney.py` and `tests/test_worldbank.py`.
3. Mark any test that calls a live API with `@pytest.mark.network`.

### C. Custom web view (optional)

A dataset without a custom view automatically gets the generic explorer. To add one, write a module in `statapp/web/js/views/` that exports `requiredSeries` (an array of series ids) and `render(root, { entry, doc })`, then register it in `statapp/web/js/views/registry.js`:

```js
import * as gdp from './gdp.js';

const ENTRIES = {
  // ...
  china_example: { headline: 'gdp', view: gdp },
};
```

`headline` is the series shown on the home card. If a required series is missing from the data, the generic view is used instead.

## Static site

`stats build-site` writes this layout (default `site/`, which is git-ignored):

```
site/
├── index.html, styles.css, js/, vendor/   # frontend
├── .nojekyll
└── data/
    ├── catalog.json        # all datasets, series metadata, first/last/count, generated_at
    ├── <id>.json           # one dataset, columnar
    ├── <id>.csv            # same data as wide CSV (UTF-8 with BOM)
    └── stats.db            # copy of the SQLite database (omit with --no-db)
```

`data/<id>.json` has this shape. Each series array lines up with `periods`, with `null` where there is no value:

```json
{
  "version": 1,
  "id": "china_cpi",
  "frequency": "M",
  "periods": ["2008-01", "2008-02"],
  "series": { "cpi_yoy": [7.0781, 8.7443], "cpi_mom": [1.2, 2.6] }
}
```

Query flags:

| Flag | Values | Effect |
|---|---|---|
| `?lang=` | `zh`, `en` | Interface language. |
| `?theme=` | `light`, `dark` | Color theme. The default follows the system setting. |
| `?view=generic` | | Use the generic explorer instead of a custom view. |

Flags can be combined, for example `?lang=en&theme=dark`.

## Deployment on GitHub Pages

1. Push the repository to GitHub.
2. Go to **Settings > Pages** and set **Source** to **GitHub Actions**.
3. Two workflows in `.github/workflows/` do the rest:
   - `ci.yml` runs `pytest` on every push and pull request.
   - `pages.yml` updates the data, builds the site and deploys it to GitHub Pages. It runs daily on a schedule and can be started manually. It commits `data/stats.db` only when data values changed, so the history stays clean.

To run an update by hand, open the **Actions** tab, choose **Update data and deploy site**, and click **Run workflow**. Inputs:

| Input | Description |
|---|---|
| `datasets` | Datasets to update, by id. Leave empty for all. |
| `full` | Re-fetch the full history instead of an incremental update. |

If any dataset fails to update, a final job fails the run, so GitHub emails the repository owner. Datasets that did succeed are still committed and deployed.

In public repositories, GitHub disables scheduled workflows after 60 days without repository activity. Data commits happen only when values change (about monthly, when new CPI figures are released), which normally keeps the repository active. If the schedule stops, re-enable it from the Actions tab or push a commit.

## Development

```bash
pytest                    # offline tests (live API tests are excluded)
pytest -m network         # tests that call the live APIs
```

Project layout:

```
.
├── pyproject.toml
├── data/stats.db                 # committed SQLite database
├── scripts/capture_fixtures.py   # record provider responses for tests
├── statapp/
│   ├── cli.py                    # `stats` commands
│   ├── models.py                 # DatasetDef, SeriesDef, FallbackDef, period formats
│   ├── loader.py                 # YAML loading and validation
│   ├── derive.py                 # derived-series expression evaluator
│   ├── periods.py                # period parsing and shifting
│   ├── db.py                     # SQLite schema and queries
│   ├── updater.py                # incremental update, fallback, derived recompute
│   ├── sitebuild.py              # static site export
│   ├── datasets/*.yaml           # dataset definitions
│   ├── providers/                # base, http, eastmoney, eastmoney_kline, nbs, tencent_kline, worldbank
│   └── web/                      # static frontend (js/, views/, vendor/echarts)
├── tests/                        # pytest suite and recorded fixtures
└── .github/workflows/            # ci.yml, pages.yml
```

## Licenses and attribution

- Code license: TODO — choose a license and add a `LICENSE` file.
- Apache ECharts 6.1.0 is vendored in `statapp/web/vendor/` under the Apache-2.0 license (`LICENSE` and `NOTICE` included), so the site works offline and without a CDN.
- The data belongs to its sources (NBS, Eastmoney, the World Bank). This project only collects and redisplays it. Check each source's terms of use before reusing the data, especially for commercial purposes.
