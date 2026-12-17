// Figure evidence only: start the standalone app and set DBVISUALS_APP to its checkout.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {dirname, resolve} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const app = process.env.DBVISUALS_APP;
assert.ok(app, 'Set DBVISUALS_APP to the tested application checkout.');
const applicationCommit = execFileSync('git', ['-C', app, 'rev-parse', 'HEAD'], {encoding: 'utf8'}).trim();
const dependency = name => pathToFileURL(resolve(app, 'frontend/sqlrooms-ai/node_modules', name)).href;
const {chromium} = await import(dependency('playwright/index.mjs'));
const {OrthographicViewport} = await import(dependency('@deck.gl/core/dist/index.js'));
const input = resolve(root, 'outputs/examples/panel_b_points.csv');
const output = resolve(root, 'outputs/examples/panels/canvas_dashboard_runtime');
const csv = readFileSync(input);
const rows = csv.toString().trim().split(/\r?\n/).slice(1).map(line => {
  const [x, y] = line.split(',').map(Number);
  return {x, y};
});
assert.equal(rows.length, 3500);
mkdirSync(dirname(output), {recursive: true});
const url = process.env.CANVAS_URL || 'http://127.0.0.1:5187/';
assert.ok(!new URL(url).searchParams.has('r_port'), 'Capture uses standalone WASM, not native R.');
const viewport = {width: 1080, height: 900}, deviceScaleFactor = 2;
const browser = await chromium.launch({executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH, headless: true, args: ['--enable-unsafe-swiftshader']});
const page = await browser.newPage({viewport, deviceScaleFactor});
page.setDefaultTimeout(90000);
const errors = [], aiRequests = [], failedResponses = [];
page.on('pageerror', error => errors.push(error.message));
page.on('response', response => {if (response.status() >= 400 && !response.url().endsWith('/favicon.ico')) failedResponses.push(response.status() + ' ' + response.url());});
page.on('request', request => {
  if (/api\.(openai|anthropic|deepseek)\.com|generativelanguage\.googleapis\.com/.test(request.url())) aiRequests.push(request.url());
});
const map = page.locator('[data-map-row-count]');
const dialog = page.getByRole('dialog');
async function addChart(stack, kind, configure) {
  await page.getByRole('button', {name: /Add chart/i}).nth(stack).click();
  await dialog.getByText(kind, {exact: true}).click();
  await configure();
  await dialog.getByRole('button', {name: 'Create', exact: true}).click();
  await dialog.waitFor({state: 'hidden'});
}
async function histogramCount() {
  return page.evaluate(() => {
    const ticks = [...document.querySelectorAll('[aria-label="y-axis tick label"] text')];
    if (ticks.length < 2) return null;
    const y = text => text.transform.baseVal.consolidate().matrix.f;
    const scale = (Number(ticks[1].textContent) - Number(ticks[0].textContent)) / (y(ticks[0]) - y(ticks[1]));
    return [...document.querySelectorAll('g[aria-label="rect"][data-index="1"] rect')]
      .reduce((sum, bar) => sum + Math.round((Number(bar.getAttribute('height')) + 1) * scale), 0);
  });
}
try {
  await page.goto(url);
  await page.getByRole('button', {name: 'Start exploring'}).click();
  await page.getByRole('combobox', {name: 'Chart source table'}).first().waitFor();
  assert.equal(await page.getByRole('button', {name: /^Chat$/i}).count(), 0);
  await page.locator('input[type="file"]').setInputFiles(input);
  await page.getByText(/panel_b_points.*created|File panel_b_points.csv loaded/).first().waitFor();
  for (const stack of [0, 1]) {
    await page.getByRole('combobox', {name: 'Chart source table'}).nth(stack).click();
    await page.getByRole('option').filter({hasText: /panel_b_points/}).click();
  }
  await addChart(0, 'Spatial Map', async () => {
    for (const [index, axis] of ['x', 'y'].entries()) {
      await dialog.getByRole('combobox').nth(index + 1).click();
      await page.getByRole('option').filter({hasText: new RegExp('^' + axis + '(DOUBLE|BIGINT|INTEGER)')}).last().click();
    }
  });
  await addChart(1, 'Histogram', async () => {
    await dialog.getByRole('combobox').click();
    await page.getByRole('option').filter({hasText: /^x(DOUBLE|BIGINT|INTEGER)/}).click();
  });
  for (const slot of ['A3', 'A2', 'B3', 'B2', 'C3', 'C2', 'C1'])
    await page.getByRole('button', {name: 'Remove ' + slot + ' panel', exact: true}).click();
  await page.getByRole('button', {name: 'Close panel "Data"', exact: true}).click();
  const split = await page.locator('[role="separator"][aria-controls="canvas-a-stack"]').boundingBox();
  await page.mouse.move(split.x, split.y + 20);
  await page.mouse.down();
  await page.mouse.move(640, split.y + 20, {steps: 10});
  await page.mouse.up();
  // Resize the existing chart cards with their native drag handles, not CSS overrides.
  for (const card of await page.locator('section.resize-y').all()) {
    const rect = await card.boundingBox();
    await page.mouse.move(rect.x + rect.width - 3, rect.y + rect.height - 3);
    await page.mouse.down();
    await page.mouse.move(rect.x + rect.width - 3, rect.y + 415, {steps: 10});
    await page.mouse.up();
  }
  // A normal spec-editor operation changes display height only.
  await page.getByRole('button', {name: 'Edit B1 spec', exact: true}).click();
  const histogram = JSON.parse(await dialog.locator('textarea').inputValue());
  histogram.height = 370;
  await dialog.locator('textarea').fill(JSON.stringify(histogram));
  await dialog.getByRole('button', {name: 'Apply', exact: true}).click();
  await dialog.waitFor({state: 'hidden'});
  await page.waitForFunction(() => document.querySelector('[data-map-row-count]')?.dataset.mapRowCount === '3500');
  await page.waitForFunction(() => document.querySelectorAll('g[aria-label="rect"][data-index="1"] rect').length > 0);
  assert.equal(await histogramCount(), rows.length, 'Initial histogram must account for every input row.');
  const box = await page.locator('canvas').first().boundingBox();
  const extent = axis => [Math.min(...rows.map(row => row[axis])), Math.max(...rows.map(row => row[axis]))];
  const center = axis => extent(axis).reduce((a, b) => a + b) / 2;
  const zoom = Number(await map.getAttribute('data-map-zoom'));
  const projection = new OrthographicViewport({width: box.width, height: box.height, target: [center('x'), center('y'), 0], zoom});
  const from = [Math.round(box.width * .32), Math.round(box.height * .28)];
  const to = [Math.round(box.width * .60), Math.round(box.height * .72)];
  const [x0, y0] = projection.unproject(from), [x1, y1] = projection.unproject(to);
  const bounds = {minX: Math.min(x0,x1), maxX: Math.max(x0,x1), minY: Math.min(y0,y1), maxY: Math.max(y0,y1)};
  const selected = rows.filter(row => row.x >= bounds.minX && row.x <= bounds.maxX && row.y >= bounds.minY && row.y <= bounds.maxY).length;
  assert.ok(selected > 0 && selected < rows.length);
  await map.getByRole('button', {name: 'Select', exact: true}).click();
  await page.mouse.move(box.x + from[0], box.y + from[1]);
  await page.mouse.down();
  await page.mouse.move(box.x + to[0], box.y + to[1], {steps: 20});
  await page.mouse.up();
  await page.getByRole('img', {name: 'Map selection', exact: true}).waitFor();
  await page.waitForTimeout(1000);
  const outline = await page.getByRole('img', {name: 'Map selection', exact: true}).boundingBox();
  assert.ok(Math.abs(outline.width - to[0] + from[0]) < 2, 'Selection outline persists after dragging.');
  assert.equal(await histogramCount(), selected, 'Linked histogram must match independently selected CSV rows.');
  assert.equal(Number(await map.getAttribute('data-map-row-count')), rows.length, 'Map retains grey unselected context.');
  const pixels = await page.evaluate(async bytes => {
    const bitmap = await createImageBitmap(new Blob([new Uint8Array(bytes)], {type: 'image/png'}));
    const canvas = document.createElement('canvas');
    canvas.width = bitmap.width; canvas.height = bitmap.height;
    const ctx = canvas.getContext('2d'); ctx.drawImage(bitmap, 0, 0);
    const rgba = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    let gold = 0, grey = 0;
    for (let i = 0; i < rgba.length; i += 4) {
      const [r,g,b] = rgba.subarray(i, i + 3);
      if (r > 150 && g > 120 && b < 100) gold++;
      if (r >= 18 && r < 65 && g > r + 2 && b > g + 2 && b < 80) grey++;
    }
    return {gold, grey};
  }, [...await page.locator('canvas').first().screenshot()]);
  assert.ok(pixels.gold > 20 && pixels.grey > 20, 'Both highlighted points and grey context must render.');
  assert.deepEqual(errors, []);
  assert.deepEqual(failedResponses, []);
  assert.deepEqual(aiRequests, []);
  const a = await page.locator('section.resize-y').first().boundingBox();
  const b = await page.locator('section.resize-y').last().boundingBox();
  const clip = {x: a.x - 9, y: a.y - 46, width: b.x + b.width - a.x + 18, height: Math.max(a.height,b.height) + 48};
  await page.screenshot({path: output + '.png', clip});
  const md5 = buffer => createHash('md5').update(buffer).digest('hex');
  writeFileSync(output + '.json', JSON.stringify({
    applicationCommit, capturedUtc: new Date().toISOString(),
    mode: 'standalone DuckDB-WASM; no AI', browser: browser.version(), url,
    input: 'outputs/examples/panel_b_points.csv', inputMd5: md5(csv), sourceRows: rows.length,
    selectedRowsBefore: rows.length, selectedRowsAfter: selected, observedHistogramTotal: await histogramCount(),
    independentSelectionBounds: bounds, histogramHeight: histogram.height,
    viewport, deviceScaleFactor, clip, pixels, errors, failedResponses, aiRequests,
    screenshot: 'canvas_dashboard_runtime.png', screenshotMd5: md5(readFileSync(output + '.png')),
  }, null, 2) + '\n');
  console.log(JSON.stringify({selected, box, errors}));
} finally { await browser.close(); }
