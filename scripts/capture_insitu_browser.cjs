// Publication capture of the exported in-situ dbVisuals viewer.
// Usage: node scripts/capture_insitu_browser.cjs /absolute/export-directory
// Requires insitu.html and insitu-expected.json written by
// dbVisuals2/scripts/export-paper-example.R. Serves the directory over local
// HTTP, verifies every layer against the R-side expectations, checks that the
// interactive controls are hidden and that polygons carry a real per-cell
// colour scale, then screenshots the widget at DBVIZ_DEVICE_SCALE (default 2).
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const http = require('node:http');
const benchmarkRepo = path.resolve(__dirname, '../../geometry-benchmark-repro');
const viewerSource = path.resolve(__dirname, '../../dbVisuals/dbVisuals2/r-package/inst/viewer-src');
const {chromium} = require(require.resolve('playwright', {paths: [benchmarkRepo]}));
const {tableFromIPC} = require(require.resolve('apache-arrow', {paths: [viewerSource]}));

// Second screenshot of the same widget for the figure's panel C. The red ROI
// rectangles and connector lines that show where each view comes from are
// kept, the lines thinned; the heavy red borders around the two inset views
// become hairline grey frames. The borders are made transparent rather than
// removed, and the frame is an outline, so the layout stays exactly that of
// the screenshot above.
async function captureClean(page, widget, root) {
  await page.evaluate(() => {
    const grey = '#6b7280';
    document.querySelectorAll('.mosaic_gl-root svg line').forEach(l => { l.style.strokeWidth = '1.5'; });
    document.querySelectorAll('.mosaic_gl-root .mosaic_gl-deckgl-slot').forEach(s => {
      if (getComputedStyle(s).borderTopWidth === '0px') return;
      s.style.borderColor = 'transparent';
      s.style.outline = '0.5px solid ' + grey;
      s.style.outlineOffset = '-1px';
    });
  });
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  const file = 'insitu-clean.png';
  await widget.screenshot({path: path.join(root, file)});
  return file;
}

async function main() {
  assert(process.argv[2], 'Pass the export directory');
  const root = await fs.realpath(process.argv[2]);
  const scale = Number(process.env.DBVIZ_DEVICE_SCALE || 2);
  const mode = process.env.DBVIZ_BROWSER_MODE || 'swiftshader';
  const expected = JSON.parse(await fs.readFile(path.join(root, 'insitu-expected.json'), 'utf8'));
  const mime = {'.html':'text/html', '.js':'text/javascript', '.css':'text/css', '.wasm':'application/wasm', '.json':'application/json'};
  const server = http.createServer(async (req, res) => {
    try {
      const file = await fs.realpath(path.resolve(root, '.' + decodeURIComponent(new URL(req.url, 'http://localhost').pathname)));
      if (!file.startsWith(root + path.sep)) { res.writeHead(403); res.end(); return; }
      const bytes = await fs.readFile(file);
      res.setHeader('Content-Type', mime[path.extname(file)] || 'application/octet-stream');
      res.end(bytes);
    } catch { res.writeHead(404); res.end(); }
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  let browser;
  try {
    browser = await chromium.launch({headless: mode !== 'headed', args: mode === 'swiftshader'
      ? ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader']
      : ['--enable-unsafe-webgpu', '--ignore-gpu-blocklist']});
    const width = expected.main_panel_px + expected.detail_panel_px + 160;
    const height = Math.max(expected.main_panel_px + 80, expected.detail_panel_px + 240);
    const context = await browser.newContext({viewport: {width, height}, deviceScaleFactor: scale});
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(String(e)));
    page.on('requestfailed', r => errors.push(r.url() + ': ' + r.failure()?.errorText));
    page.on('console', m => {if (m.type() === 'error' && !m.text().includes('404')) errors.push(m.text());});
    await page.goto(`http://127.0.0.1:${server.address().port}/insitu.html`, {waitUntil: 'load', timeout: 180000});
    await page.waitForFunction(expected => {
      const inst = Object.values(window.__mosaic_glInstances || {})[0];
      const decks = [...document.querySelectorAll('canvas')].map(c => c.__deckInstance).filter(Boolean);
      if (!inst || decks.length !== 3) return false;
      if (inst.data.cells?.arrowTable?.numRows !== expected.centroids) return false;
      return decks.every(d => d.props.layers.length && d.props.layers.every(l => l.isLoaded && l.getNumInstances() > 0));
    }, expected, {timeout: 180000});
    // The example's onRender callback appends the ROI overlay and the two
    // controls once every deck.gl slot exists; wait for them explicitly.
    await page.waitForFunction(() => [...document.querySelectorAll('button')]
      .filter(b => ['select', 'detail'].includes(b.textContent.trim())).length === 2, null, {timeout: 60000})
      .catch(() => {});
    if (errors.length) throw new Error('browser errors before capture: ' + errors.join(' | '));
    // Let the overlay rectangles and the software renderer settle.
    await page.waitForTimeout(1500);
    const state = await page.evaluate(expected => {
      const inst = Object.values(window.__mosaic_glInstances)[0];
      const decks = [...document.querySelectorAll('canvas')].map(c => c.__deckInstance).filter(Boolean);
      const distinct = buffer => {
        const seen = new Set();
        for (let i = 0; i < buffer.length; i += 4) seen.add((buffer[i] << 16) | (buffer[i + 1] << 8) | buffer[i + 2]);
        return seen.size;
      };
      const buttons = [...document.querySelectorAll('button')].filter(b => ['select', 'detail'].includes(b.textContent.trim()));
      return {
        data: Object.fromEntries(Object.entries(inst.data).map(([k, v]) => [k, v.arrowTable?.numRows ?? v.nrow ?? v.rows?.length])),
        controls: {found: buttons.length, visible: buttons.filter(b => getComputedStyle(b).display !== 'none').length},
        decks: decks.map(d => ({box: d.getCanvas().getBoundingClientRect().toJSON(), layers: d.props.layers.map(l => {
          const positions = l.props.data?.attributes?.getPosition?.value || l.props.data?.attributes?.getPolygon?.value;
          const colors = l.props.data?.attributes?.getFillColor?.value;
          return {id: l.id, count: l.getNumInstances(), loaded: l.isLoaded,
            geometryFeatures: l.props.data?.attributes?.getPolygon ? l.props.data.length : null,
            coordinateScalars: positions?.length ?? null,
            finitePositions: positions ? positions.every(Number.isFinite) : null,
            distinctFillColors: colors ? distinct(colors) : null};
        })}))
      };
    }, expected);
    // Cached Arrow scalars must equal an independent decode of the shipped IPC.
    const html = await fs.readFile(path.join(root, 'insitu.html'), 'utf8');
    const payload = JSON.parse(html.match(/<script type="application\/json"[^>]*>(.*?)<\/script>/s)[1]).x;
    const cachedScalars = await page.evaluate(() => Object.fromEntries(
      Object.entries(Object.values(window.__mosaic_glInstances)[0].data)
        .filter(([, v]) => v.encoding === 'arrow' && v.arrowTable)
        .map(([name, v]) => [name, v.arrowTable.schema.fields.map(f => ({name: f.name, values: Array.from(v.arrowTable.getChild(f.name))}))])));
    let scalarsCompared = 0;
    for (const env of payload.dataEnv.filter(e => e.encoding === 'arrow' && e.bytes)) {
      const table = tableFromIPC(Buffer.from(env.bytes, 'base64'));
      const reference = table.schema.fields.map(f => ({name: f.name, values: Array.from(table.getChild(f.name))}));
      assert.deepEqual(cachedScalars[env.name], reference, env.name + ': cached Arrow must retain all original values');
      scalarsCompared += reference.reduce((n, f) => n + f.values.length, 0);
    }
    state.cachedArrowMatchesIPC = true;
    state.cachedArrowScalarCounts = Object.fromEntries(Object.entries(cachedScalars).map(([name, fields]) => [name, fields.reduce((n, f) => n + f.values.length, 0)]));
    state.arrowScalarsCompared = scalarsCompared;
    assert.equal(state.data.polys, expected.centroids);
    assert.equal(state.data.transcripts, expected.transcripts);
    for (const d of state.decks) {
      const geometry = d.layers.find(l => l.id === 'polys__binary');
      assert(geometry && geometry.loaded && geometry.finitePositions === true, 'polygon geometry must be loaded and finite');
      assert.equal(geometry.geometryFeatures, expected.centroids);
      assert(geometry.distinctFillColors >= Math.min(expected.distinct_cell_colors, 64),
        `polygons must carry the per-cell colour scale (${geometry.distinctFillColors} distinct colours)`);
    }
    assert(state.decks.flatMap(d => d.layers).some(l => l.id === 'centroids' && l.count === expected.centroids));
    // Centroids must carry the per-cell colour too. They were previously filled
    // with one dark constant in the overview deck and outlined so heavily in the
    // insets that they read as black dots, which the figure caption contradicted.
    for (const d of state.decks) {
      const centroids = d.layers.find(l => l.id === 'centroids');
      if (!centroids) continue;
      // The fill is a darkened copy of the cell colour, so the count of distinct
      // values is close to, but need not equal, the polygon count.
      assert(centroids.distinctFillColors >= 32,
        `centroids must carry the per-cell colour scale (${centroids.distinctFillColors} distinct colours)`);
    }
    assert(state.decks.flatMap(d => d.layers).some(l => l.id === 'transcripts' && l.count === expected.transcripts));
    assert.equal(state.controls.found, 2, 'both interactive controls exist in the DOM');
    assert.equal(state.controls.visible, expected.hide_controls ? 0 : 2, 'control visibility must follow DBLENS_HIDE_CONTROLS');
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    // Where each centroid of the two insets lands in the screenshot (widget CSS
    // pixels), so its drawn colour is measured on the saved PNG itself: the layer
    // buffer alone cannot show how a dot reads over its polygon and transcripts.
    const centroidPixels = await page.evaluate(() => {
      const root = document.querySelector('.mosaic_gl-root').getBoundingClientRect();
      const decks = [...document.querySelectorAll('canvas')].map(c => c.__deckInstance).filter(Boolean);
      return decks.filter(d => d.props.layers.some(l => l.id.endsWith('transcripts'))).map(d => {
        const box = d.getCanvas().getBoundingClientRect();
        const layer = d.props.layers.find(l => l.id === 'centroids');
        const positions = layer.props.data.attributes.getPosition.value;
        const colors = layer.props.data.attributes.getFillColor.value;
        const radius = layer.props.getRadius;
        const viewport = d.getViewports()[0];
        const dots = [];
        for (let i = 0; i < layer.getNumInstances(); i++) {
          const [x, y] = viewport.project([positions[3 * i], positions[3 * i + 1], 0]);
          if (x < radius || y < radius || x > box.width - radius || y > box.height - radius) continue;
          dots.push({x: box.left - root.left + x, y: box.top - root.top + y, fill: Array.from(colors.subarray(4 * i, 4 * i + 3))});
        }
        return {inset: d.props.layers.find(l => l.id.endsWith('transcripts')).id, radius, dots};
      });
    });
    const widget = page.locator('.mosaic_gl-root').first();
    const png = path.join(root, 'insitu-verified-' + mode + '.png');
    await widget.screenshot({path: png});
    const clean = await captureClean(page, widget, root);
    assert.deepEqual(errors, [], 'browser errors');
    const report = {label: 'insitu', expected, state, errors, browser: browser.version(), device_scale_factor: scale,
      viewport: {width, height}, renderer: mode, screenshot: path.basename(png), centroid_pixels: centroidPixels, clean_screenshot: clean};
    await fs.writeFile(path.join(root, 'browser-verification-' + mode + '.json'), JSON.stringify(report, null, 2) + '\n');
    await context.close();
    console.log(JSON.stringify({pass: true, centroids: expected.centroids, transcripts: expected.transcripts,
      distinct_polygon_colors: state.decks[0].layers.find(l => l.id === 'polys__binary').distinctFillColors,
      distinct_centroid_colors: Math.min(...state.decks
        .map(d => d.layers.find(l => l.id === 'centroids'))
        .filter(Boolean).map(l => l.distinctFillColors)),
      controls_visible: state.controls.visible, arrow_scalars_compared: scalarsCompared, screenshot: png}));
  } finally {
    if (browser) await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
}
main().catch(e => {console.error(e); process.exitCode = 1;});
