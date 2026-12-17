#!/usr/bin/env python3
"""Export, verify and record the Figure 1C in-situ capture end to end.

Usage: python3 scripts/capture_insitu_panel.py <private-library> <workspace> [expected-dbVisuals-version]

Steps: (1) run dbVisuals2/scripts/export-paper-example.R insitu under the
benchmark memory/deadline guard with the publication DBLENS_* settings,
(2) run capture_insitu_browser.cjs under the guard, (3) prove the installed
packages match the source checkouts, (4) write the panel image and its
provenance JSON into outputs/examples/panels/. Nothing is committed.

DBVIZ_REUSE_EXPORT=1 reruns only the browser step on the export already in the
workspace and refreshes the grey-restyled screenshot in the existing provenance. It is
accepted only if that export and the composite screenshot it yields are
byte-identical to the recorded ones, so no source identity needs re-proving.
"""
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from measure_centroid_pixels import centroid_pixel_summary

paper = Path(__file__).resolve().parents[1]
dbviz = paper.parent
library = Path(sys.argv[1]).resolve()
workspace = Path(sys.argv[2]).resolve()
expected_version = sys.argv[3] if len(sys.argv) > 3 else '0.1.0.9003'
repo = dbviz / 'dbVisuals/dbVisuals2'
benchmark = dbviz / 'geometry-benchmark-repro'
panels = paper / 'outputs/examples/panels'
workspace.mkdir(parents=True, exist_ok=True)
export = workspace / 'export'
reuse_export = os.environ.get('DBVIZ_REUSE_EXPORT') == '1'
if export.exists() and not reuse_export:
    shutil.rmtree(export)

SETTINGS = {
    'DBLENS_DEMO_DB': str(dbviz / 'GiottoDB/WTA_Preview_FFPE_Breast_Cancer_xenium.duckdb'),
    'DBLENS_TRANSCRIPT_FILE': str(dbviz / 'mosaicgl/transcripts.parquet'),
    'DBLENS_CELL_SUMMARY': str(paper / 'outputs/examples/atera_cell_summary/atera_cell_transcript_summary.parquet'),
    'DBLENS_ROI_CELL_ID': 'ecadncbn-1',   # densest interior 150-unit grid cell, see spec task-678
    'DBLENS_ROI_HALF_WIDTH': '40',
    'DBLENS_MAX_TRANSCRIPTS': '500000',
    'DBLENS_HIDE_CONTROLS': 'true',
    'DBLENS_MAIN_PANEL_PX': '1000',
    'DBLENS_ZOOM_PANEL_PX': '420',
    'DBLENS_DETAIL_PANEL_PX': '520',
    'DBLENS_DETAIL_TOP_PX': '160',
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def md5(path):
    return hashlib.md5(Path(path).read_bytes()).hexdigest()


def guarded(name, seconds, memory_gib, command, cwd, env=None):
    out = workspace / ('guard-' + name)
    if out.exists():
        shutil.rmtree(out)
    full = [sys.executable, str(benchmark / 'benchmarks/verify/run_guarded.py'), '--out', str(out),
            '--seconds', str(seconds), '--memory-gib', str(memory_gib), '--'] + command
    subprocess.run(full, cwd=cwd, env=env, check=True)
    record = json.loads((out / 'guard.json').read_text())
    assert record['exit_code'] == 0 and record['outcome'] == 'exited' and not record['remaining_group_pids'], name
    return record


env = dict(os.environ, R_LIBS=str(library), **SETTINGS)
guards = {}
if not reuse_export:
    guards['export'] = guarded('export', 600, 10,
        ['Rscript', '--vanilla', 'scripts/export-paper-example.R', 'insitu', str(export)], repo, env)
guards['browser'] = guarded('browser', 600, 8,
    ['node', str(paper / 'scripts/capture_insitu_browser.cjs'), str(export)], paper,
    dict(os.environ, DBVIZ_BROWSER_MODE='swiftshader', DBVIZ_DEVICE_SCALE=os.environ.get('DBVIZ_DEVICE_SCALE', '2')))


def promote_clean(check):
    """Copy the grey-restyled screenshot into the panel directory and describe it."""
    target = panels / 'deckgl_atera_transcripts_clean.png'
    shutil.copyfile(export / check['clean_screenshot'], target)
    return {'file': target.name, 'md5': md5(target)}


SCRIPTS = ['capture_insitu_browser.cjs', 'capture_insitu_panel.py', 'measure_centroid_pixels.py',
           'verify_runtime_source.R', 'build_atera_cell_summary.R']
panels.mkdir(parents=True, exist_ok=True)
if reuse_export:
    check = json.loads((export / 'browser-verification-swiftshader.json').read_text())
    manifest_path = panels / 'deckgl_atera_transcripts.json'
    provenance = json.loads(manifest_path.read_text())
    assert sha(export / 'insitu.html') == provenance['export_html_sha256'], 'the workspace export is not the recorded one'
    assert md5(export / check['screenshot']) == provenance['screenshot_md5'], 'the reused export no longer renders the recorded image'
    assert not check['errors'] and check['state']['controls']['visible'] == 0
    provenance['clean'] = promote_clean(check)
    provenance['clean_captured_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    provenance['clean_guard'] = guards['browser']
    provenance['clean_capture_scripts_sha256'] = {f: sha(paper / 'scripts' / f) for f in SCRIPTS[:2]}
    provenance['clean_visual_review'] = 'pending'
    manifest_path.write_text(json.dumps(provenance, indent=2) + '\n')
    print(json.dumps({'clean': provenance['clean']}, indent=2))
    sys.exit(0)
identity_path = workspace / 'runtime-source-verification.json'
subprocess.run(['Rscript', '--vanilla', str(paper / 'scripts/verify_runtime_source.R'), str(library), str(identity_path)],
               cwd=paper, check=True)
identities = {r['package']: r for r in json.loads(identity_path.read_text())}
assert identities['dbVisuals']['version'] == expected_version, identities['dbVisuals']['version']

check = json.loads((export / 'browser-verification-swiftshader.json').read_text())
assert check['state']['cachedArrowMatchesIPC'] and not check['errors']
assert check['state']['controls']['visible'] == 0
# The dots must read as coloured in the image itself, not only in the layer
# buffer: few near-black centre pixels, a clearly nonzero median chroma, and no
# dot that merges into the polygon and transcripts around it.
centroid_pixels = centroid_pixel_summary(check, export / check['screenshot'])
for inset in centroid_pixels:
    drawn = inset['drawn']
    assert inset['dots'] > 0, inset
    assert drawn['near_black_fraction'] <= 0.02 and drawn['median_chroma'] >= 25, inset
    assert drawn['min_delta_e_to_surround'] >= 10, inset
bundle = library / 'dbVisuals/htmlwidgets/lib/mosaic_gl/mosaic_gl-bundle.js'
export_bundles = list(export.rglob('mosaic_gl-bundle.js'))
assert export_bundles and all(sha(f) == sha(bundle) for f in export_bundles)
assert sha(bundle) == sha(repo / 'r-package/inst/htmlwidgets/lib/mosaic_gl/mosaic_gl-bundle.js')
shutil.copyfile(export / check['screenshot'], panels / 'deckgl_atera_transcripts.png')
summary_json = json.loads((paper / 'outputs/examples/atera_cell_summary/atera_cell_transcript_summary.json').read_text())
provenance = {
    'capture_kind': 'real full-tissue dbVisuals R viewer',
    'renderer': 'Chromium SwiftShader; static illustration, not a timing observation',
    'device_scale_factor': check['device_scale_factor'],
    'viewport': check['viewport'],
    'runtime_version': identities['dbVisuals']['version'],
    'dbVisuals_version': identities['dbVisuals']['version'],
    'runtime_library': str(library),
    'runtime_package': identities['dbVisuals']['library'],
    'screenshot_md5': md5(panels / 'deckgl_atera_transcripts.png'),
    'expected': check['expected'], 'browser': check['browser'], 'browser_errors': check['errors'],
    # Recorded so a promoted figure states, rather than implies, that both the
    # polygons and the centroids carry the per-cell colour scale.
    'distinct_polygon_colors': min(
        layer['distinctFillColors'] for deck in check['state']['decks']
        for layer in deck['layers'] if layer['id'] == 'polys__binary'),
    'distinct_centroid_colors': min(
        layer['distinctFillColors'] for deck in check['state']['decks']
        for layer in deck['layers'] if layer['id'] == 'centroids'),
    'centroid_pixels': centroid_pixels,
    'cachedArrowMatchesIPC': True, 'state': check['state'],
    'settings': SETTINGS,
    'cell_summary': {'path': SETTINGS['DBLENS_CELL_SUMMARY'], 'md5': md5(SETTINGS['DBLENS_CELL_SUMMARY']),
                     'provenance': summary_json},
    'source_sha256': {f: sha(repo / f) for f in [
        'r-package/examples/06_in_situ_zoom_overlay_transcripts_interactive.R',
        'r-package/inst/htmlwidgets/lib/mosaic_gl/mosaic_gl-bundle.js',
        'scripts/export-paper-example.R']},
    'capture_scripts_sha256': {f: sha(paper / 'scripts' / f) for f in SCRIPTS},
    'runtime_files_sha256': {str(f.relative_to(library / 'dbVisuals')): sha(f) for f in [
        library / 'dbVisuals/DESCRIPTION', library / 'dbVisuals/R/dbVisuals.rdb', library / 'dbVisuals/R/dbVisuals.rdx', bundle]},
    'runtime_source_identity': identities['dbVisuals'],
    'export_html_sha256': sha(export / 'insitu.html'),
    'export_bundle_sha256': {str(f.relative_to(export)): sha(f) for f in export_bundles},
    'data_source': '10x Genomics Atera WTA FFPE Human Breast Cancer preview; full GiottoDB and transcript parquet inputs supplied locally',
    'data_inputs': {p: {'bytes': Path(p).stat().st_size, 'mtime_ns': Path(p).stat().st_mtime_ns}
                    for p in [SETTINGS['DBLENS_DEMO_DB'], SETTINGS['DBLENS_TRANSCRIPT_FILE']]},
    'guards': guards,
    'captured_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'visual_review': 'pending',
    'clean': promote_clean(check),
    'clean_visual_review': 'pending',
}
(panels / 'deckgl_atera_transcripts.json').write_text(json.dumps(provenance, indent=2) + '\n')
print(json.dumps({'screenshot_md5': provenance['screenshot_md5'], 'centroids': check['expected']['centroids'],
                  'transcripts': check['expected']['transcripts'], 'distinct_cell_colors': check['expected']['distinct_cell_colors'],
                  'controls_visible': check['state']['controls']['visible'], 'centroid_pixels': centroid_pixels,
                  'workspace': str(workspace)}, indent=2))
