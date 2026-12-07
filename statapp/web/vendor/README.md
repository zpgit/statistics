# Vendored libraries

## Apache ECharts 6.1.0

- File: `echarts.min.js` (from `dist/echarts.min.js` of the npm package `echarts@6.1.0`)
- Project: https://echarts.apache.org
- License: Apache-2.0 (see `LICENSE`/`NOTICE` upstream; `NOTICE` is included here)

Vendored so the site works offline and without a CDN (CDNs can be unreliable in mainland China).
To upgrade: `npm pack echarts@<version>`, extract `package/dist/echarts.min.js`, and update this file.
