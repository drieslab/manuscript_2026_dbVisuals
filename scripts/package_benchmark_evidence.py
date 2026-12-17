#!/usr/bin/env python3
"""Generate/check manuscript numbers directly from complete, checksummed runs.

No hand-maintained numeric literals, discarded replicates, or extrapolated limits.
Uses only Python's standard library so the paper checkout can verify itself.
"""
import argparse
import csv
import hashlib
import json
import math
import re
import statistics as st
from collections import defaultdict
from datetime import date
from pathlib import Path

PAPER = Path(__file__).resolve().parents[1]
ROOT = PAPER / 'outputs/package_benchmarks'
OUT = PAPER / 'outputs/verification'
RUNS = {'points':'figures', 'points_5m':'figures', 'geometry':'geometry', 'payload':'payload',
        'memory':'memory', 'geometry_static':'geometry_static'}
# A run above 5,000,000 points is optional: it is consumed when present and gated like the others.
# So is the linked-selection stage, which run sets before October 2026 lack;
# the manuscript prints a visible placeholder for its numbers until it exists.
OPTIONAL_RUNS = {'points_large':'figures', 'linked_selection':'linked_selection'}
CAPS = dict(ggplot2=5000000, plotly_svg=50000, plotly_webgl=1000000,
            mosaic_svg=50000, mosaic_raster=500000, rdeckgl=5000000,
            rdeckgl_arrow=20000000, dbvisuals=20000000)
GPU_METHODS = ('ggplot2', 'plotly_webgl', 'rdeckgl', 'rdeckgl_arrow', 'dbvisuals', 'vitessce')
ROW_COUNT_METHODS = ('rdeckgl', 'rdeckgl_arrow', 'dbvisuals', 'mosaic_svg', 'plotly_svg', 'plotly_webgl', 'vitessce')
# Linked-selection workflows and their macro names; the first two draw a map.
LINKED_WORKFLOWS = {'dbvisuals':'Dbvis', 'shiny_ggplot':'Shiny', 'rmosaic_wasm':'MosaicWasm', 'rmosaic_native':'MosaicNative'}
LINKED_MAPS = ('dbvisuals', 'shiny_ggplot')
MEMORY_METHODS = ('ggplot2', 'plotly_webgl', 'rdeckgl_json', 'rdeckgl_arrow_file',
                  'dbvisuals_arrow_file', 'rmosaic_native', 'rmosaic_native_copy')
MEMORY_LIMIT_OUTCOMES = ('memory_guard', 'swap_guard', 'wall_timeout')
# Workflows whose rows pass through R; a linear fit through their completed
# sizes is extended to the machine's memory and always labelled as a fit.
R_HYDRATING_METHODS = ('ggplot2', 'plotly_webgl', 'rdeckgl_json')
# Drawn in panel D: the two R-hydrating comparators and dbVisuals. rDeckgl's and
# rMosaic's footprints stay in the text, the supplement and the evidence file.
MEMORY_PANEL_METHODS = ('ggplot2', 'plotly_webgl', 'dbvisuals_arrow_file')
MACHINE_MEMORY_BYTES = 16 * 1024 ** 3
GEOMETRY = {
    'deckgl_query_direct_custom_decoder':'Query: internal DuckDB geometry',
    'deckgl_query_st_aswkb':r'Query: \texttt{ST\_AsWKB}',
    'deckgl_arrow_file_geoarrow':'R-written Arrow IPC, inline',
    'deckgl_geoparquet_file':'R-written Parquet (WKB), inline',
    'deckgl_geoarrow_wkb':'ADBC: DuckDB geometry',
    'deckgl_geoarrow_polygon2d':'ADBC: Polygon2D',
    'deckgl_geoarrow_wkb_direct':'ADBC: WKB',
}


# Patch identities a patched build carries in its DESCRIPTION, and the patch
# file each one hashes. The patches stay in the tree after a run measured the
# CRAN release, so only the installed identity says which kind of build it was.
PACKAGE_PATCHES={'rDeckgl':{'BenchmarkPatch':'patches/rdeckgl-polygon-batches.patch',
                            'BenchmarkExportPatch':'patches/rdeckgl-json-export.patch',
                            'BenchmarkTransportPatch':'patches/rdeckgl-arrow-transport.patch'},
                 'rMosaic':{'BenchmarkRowsPatch':'patches/rmosaic-row-conversion.patch',
                            'BenchmarkConPatch':'patches/rmosaic-con-reuse.patch'}}


def check_package_identity(package, identity, source_files):
    """A run measured either a patched CRAN build or a plain CRAN release."""
    patches=PACKAGE_PATCHES[package]
    if identity['Repository']=='Local-patched-CRAN' or any(field in identity for field in patches):
        assert identity['Repository']=='Local-patched-CRAN', f'{package} patched runtime repository mismatch'
        # The patches the run's tree carried and the ones its build names must
        # be the same set, with matching checksums.
        for field,path in patches.items():
            assert (field in identity)==(path in source_files), f'{package} {field} identity mismatch'
            if field in identity:
                assert identity[field]==source_files[path], f'{package} {field} identity mismatch'
        return
    assert identity['Repository']=='CRAN', f'{package}: a runtime without patch identity must be the CRAN release'
    # A development build stripped of its patch fields would still be numbered
    # x.y.z.9000 and up; a CRAN version never is.
    assert re.fullmatch(r'\d+\.\d+(\.\d+)?', identity['Version']), \
        f'{package}: {identity["Version"]} is not a released version'


def quantile(values, p):
    x=sorted(values); h=(len(x)-1)*p; i=math.floor(h)
    return x[i] if i==len(x)-1 else x[i]+(h-i)*(x[i+1]-x[i])


def load_linked(name):
    """Linked-selection stage: complete grid, settled brushes, verified counts."""
    root=ROOT/name
    m=json.loads((root/'manifest.json').read_text())
    assert m['status']=='publication_candidate', f'{name}: not a publication candidate'
    for field in ('started_utc','created_utc','packages','source_files','hardware','browser_version','browser_renderer'):
        assert m.get(field), f'{name}: missing {field}'
    assert sum(entry['name']=='linked_selection_raw.csv' for entry in m['files'])==1, f'{name}: raw CSV needs exactly one checksum entry'
    for entry in m['files']:
        data=(root/entry['name']).read_bytes()
        assert hashlib.md5(data).hexdigest()==entry['md5'] and len(data)==entry['bytes'], f'{name}: checksum mismatch: {entry["name"]}'
    for package in PACKAGE_PATCHES:
        check_package_identity(package, m['packages'][package], m['source_files'])
    m['_gen2']='benchmarks/lib/browser_launch.mjs' in m['source_files']
    assert not str(m.get('browser_extra_args') or '').strip(), f'{name}: measured with extra Chromium switches'
    with (root/'linked_selection_raw.csv').open() as stream:
        rows=list(csv.DictReader(stream))
    sizes=[int(float(n.strip())) for n in m['n_points'].split(',')]
    reps=int(m['replicates']); brushes=int(m['brushes'])
    assert reps>=2 and brushes>=2, f'{name}: repeated observations required'
    caps={k:int(float(v)) for k,v in (pair.split(':') for pair in m['workflow_caps'].split(','))}
    workflows=[w.strip() for w in m['workflows'].split(',')]
    assert set(workflows)==set(LINKED_WORKFLOWS), f'{name}: unexpected workflows {workflows}'
    expected={(w,n,r,b,e) for w in workflows for n in sizes if n<=caps[w] for r in range(1,reps+1)
              for b in range(1,brushes+1) for e in (('hist','map') if w in LINKED_MAPS else ('hist',))}
    seen=set()
    for row in rows:
        assert row['endpoint'] not in ('','NA'), f'{name}: unmeasured workflow {row["workflow"]} n={row["n_points"]}: {row.get("error")}'
        key=(row['workflow'],int(float(row['n_points'])),int(row['replicate']),int(row['brush']),row['endpoint'])
        assert key not in seen, f'duplicate {key}'
        seen.add(key)
        assert row['ok'].lower()=='true', f'{name}: failed {key}: {row.get("error")}'
        assert math.isfinite(float(row['latency_ms'])) and float(row['latency_ms'])>0, f'{key}: invalid latency'
        # Maps and the Shiny baseline must match the DuckDB count exactly; a
        # Mosaic histogram must lie between the counts of the selection with
        # each brush edge moved two pixels inward and outward.
        exact=row['endpoint']=='map' or row['workflow']=='shiny_ggplot'
        exact_count=float(row['expected'])
        low,high=(exact_count,exact_count) if exact else (float(row['expected_low']),float(row['expected_high']))
        assert low<=exact_count<=high and low<=float(row['observed'])<=high, f'{key}: count mismatch'
        assert row.get('load_mode')=='http', f'{key}: not loaded over local HTTP'
        assert row.get('webgl_renderer')==m['browser_renderer'], f'{key}: renderer differs from the manifest'
    assert seen==expected, f'{name}: {len(expected-seen)} missing; {len(seen-expected)} extra observations'
    return rows,m


def load_run(name, kind):
    if kind=='linked_selection':
        return load_linked(name)
    root=ROOT/name
    m=json.loads((root/'manifest.json').read_text())
    assert m['status']=='publication_candidate', f'{name}: not a publication candidate'
    for field in ('started_utc','created_utc','packages','source_files','hardware','browser_version'):
        assert m.get(field), f'{name}: missing {field}'
    raw_name=f'{kind}_raw.csv'
    assert sum(entry['name']==raw_name for entry in m['files'])==1, f'{name}: raw CSV needs exactly one checksum entry'
    for entry in m['files']:
        data=(root/entry['name']).read_bytes()
        assert hashlib.md5(data).hexdigest()==entry['md5'], f'{name}: checksum mismatch: {entry["name"]}'
        assert len(data)==entry['bytes']
    for package in PACKAGE_PATCHES:
        check_package_identity(package, m['packages'][package], m['source_files'])
    # Second-generation harness (benchmarks/lib/browser_launch.mjs in the checksum
    # set): the browser's WebGL renderer, the graphics device of the static path
    # and the memory high-water mark are recorded, and a publication candidate
    # must have run without extra Chromium switches.
    gen2='benchmarks/lib/browser_launch.mjs' in m['source_files']
    m['_gen2']=gen2
    if gen2:
        assert m.get('browser_renderer'), f'{name}: WebGL renderer not recorded'
        assert not str(m.get('browser_extra_args') or '').strip(), f'{name}: measured with extra Chromium switches: {m["browser_extra_args"]}'
        if kind in ('figures','memory','geometry_static'):
            assert m.get('ggplot_device')=='ragg::agg_png', f'{name}: static path device is {m.get("ggplot_device")!r}, not ragg::agg_png'
        if kind=='geometry':
            assert m.get('view_fit') and m.get('view_zoom'), f'{name}: geometry view not fitted/recorded'
        if kind=='figures':
            assert m.get('canvas_px')=='1280x720' and m.get('point_diameter_px') and m.get('duckdb_memory_limit'), f'{name}: scene parameters not recorded'
    if kind in ('figures','geometry'):
        assert m['html_selfcontained']=='FALSE', 'Do not mix single-file export with dependency-directory results'
    with (root/raw_name).open() as stream:
        rows=list(csv.DictReader(stream))
    sizes=[int(float(n.strip())) for n in m['n_polygons' if kind in ('geometry','geometry_static') else 'n_points'].split(',')]
    reps=int(m['replicates'])
    assert reps >= 2, f'{name}: repeated observations required'
    if kind=='geometry':
        methods=dict.fromkeys(GEOMETRY,max(sizes))
    elif kind=='geometry_static':
        methods={'ggplot2_static':max(sizes)}
    elif kind=='payload':
        methods=dict.fromkeys(('ggplot2','plotly_svg','plotly_webgl','rdeckgl','mosaic_native'),max(sizes))
    elif kind=='memory':
        methods=dict.fromkeys(m['methods'].split(','),max(sizes))
        assert set(methods)<=set(MEMORY_METHODS), f'{name}: unknown memory methods'
    else:
        # Newer runs record their planned upper bounds; older runs fall back to CAPS.
        methods=dict(CAPS)
        if m.get('backend_caps'):
            methods={k:int(v) for k,v in (pair.split(':') for pair in m['backend_caps'].split(','))}
        if m.get('figure')=='gpu':
            methods={k:v for k,v in methods.items() if k in GPU_METHODS}
    if kind=='figures' or kind=='memory':
        assert 'dbVisuals' in m['packages'] or not any(method.startswith('dbvisuals') for method in methods), f'{name}: dbVisuals identity missing'
    expected={(method,n,rep) for method,cap in methods.items() for n in sizes
              if n<=cap for rep in range(1,reps+1)}
    seen=set()
    for row in rows:
        key=(row.get('method',row.get('approach')),int(row.get('n_points',row.get('n_polygons'))),int(row['replicate']))
        assert key not in seen, f'duplicate {key}'
        seen.add(key)
        if kind=='memory':
            # A run stopped by the external guard is a valid observation of a
            # limit; any other failure is a broken measurement.
            assert row['ok'].lower()=='true' or row['outcome'] in MEMORY_LIMIT_OUTCOMES, f'{name}: failed {key}: {row.get("error")}'
            assert float(row['r_peak_bytes'])>0 and float(row['group_peak_bytes'])>=float(row['r_peak_bytes']), f'{key}: invalid footprint'
            if gen2 and row['ok'].lower()=='true':
                # The kernel's lifetime maximum is read from the exited R process
                # after its last sample, so it bounds the sampled peak from above.
                assert float(row['r_peak_hwm_bytes'])>=float(row['r_peak_bytes']), f'{key}: high-water mark below sampled peak'
                assert float(row['realised_interval_s'])>0, f'{key}: realised sampling period missing'
                if row.get('render_ms') not in (None,''):
                    assert row.get('load_mode')=='http', f'{key}: widget not loaded over local HTTP ({row.get("load_mode")})'
                    assert row.get('webgl_renderer')==m['browser_renderer'], f'{key}: renderer differs from the manifest'
            if row['ok'].lower()=='true':
                assert math.isfinite(float(row['build_ms'])) and float(row['build_ms'])>=0, f'{key}: invalid build time'
                if row['rows']:
                    assert float(row['rows'])==key[1], f'{key}: row mismatch'
            continue
        assert row['ok'].lower()=='true', f'{name}: failed {key}: {row.get("error")}'
        if gen2 and kind in ('figures','geometry') and key[0]!='ggplot2':
            assert row.get('load_mode')=='http', f'{key}: widget not loaded over local HTTP ({row.get("load_mode")})'
            assert row.get('webgl_renderer')==m['browser_renderer'], f'{key}: renderer differs from the manifest'
        if kind=='geometry_static':
            phases=['query_or_export_ms','build_ms','save_ms']
            assert all(math.isfinite(float(row[p])) and float(row[p])>=0 for p in phases), f'{key}: invalid phase timing'
            assert math.isclose(sum(float(row[p]) for p in phases),float(row['total_ms']),abs_tol=.01), f'{key}: phase sum mismatch'
            assert float(row['observed_rows'])==key[1], f'{key}: polygon count mismatch'
        elif kind!='payload':
            phases=['query_or_export_ms','transport_ms','build_ms','save_ms','browser_first_frame_ms'] if kind=='geometry' else ['build_ms','render_ms']+([] if key[0]=='ggplot2' else ['save_ms'])
            assert all(math.isfinite(float(row[p])) and float(row[p])>=0 for p in phases), f'{key}: invalid phase timing'
            assert math.isfinite(float(row['total_ms'])) and float(row['total_ms'])>0, f'{key}: invalid total'
            assert math.isclose(sum(float(row[p]) for p in phases),float(row['total_ms']),abs_tol=.01), f'{key}: phase sum mismatch'
            if kind=='geometry' or key[0] in ROW_COUNT_METHODS:
                assert float(row['observed_rows'])==key[1], f'{key}: incomplete layer'
        else:
            assert math.isfinite(float(row['payload_bytes'])) and float(row['payload_bytes'])>0, f'{key}: invalid size'
    assert seen==expected, f'{name}: {len(expected-seen)} missing; {len(seen-expected)} extra observations'
    if kind=='figures':
        assert m.get('process_isolation')=='size-replicate', 'point isolation policy must be size-replicate'
        assert sum(e['name']=='figures_shards.json' for e in m['files'])==1, 'isolated child provenance needs exactly one checksum entry'
        shards=json.loads((root/'figures_shards.json').read_text())
        planned={(n,r) for n in sizes for r in range(1,reps+1)}
        assert len(shards)==len(planned) and {(s['n_points'],s['replicate']) for s in shards}==planned, 'incomplete isolated child grid'
        pids=[s['manifest']['r_pid'] for s in shards]
        assert len(set(pids))==len(pids) and m['r_pid'] not in pids, 'isolated children reused an R process'
        for s in shards:
            child=s['manifest']
            assert child['replicate_id']==str(s['replicate']) and child['n_points']==str(s['n_points'])
            for field in ('source_files','packages','r_gc_mem_grow','r_version','node_version','playwright_version','browser_version','hardware'):
                assert child[field]==m[field], 'isolated child runtime mismatch: '+field
    return rows,m


# Harness files only the memory stage executes. A memory run may be remeasured
# after these change without rerunning the timing stages, which never load
# them; every other harness file must still be identical across the set.
MEMORY_ONLY_SOURCES='benchmarks/memory/'
# Memory-matrix method -> timing backend whose size cap it sets (the same map as
# caps_from_memory in the harness's run_release_matrix.sh).
MEMORY_CAP_BACKENDS={'ggplot2':'ggplot2','plotly_webgl':'plotly_webgl','rdeckgl_json':'rdeckgl',
                     'rdeckgl_arrow_file':'rdeckgl_arrow','dbvisuals_arrow_file':'dbvisuals'}


def reinstalled_identities(path=OUT/'source_identity_reinstalls.json'):
    """Old -> new hash of a dbVisuals identity file that differs only in its install time.

    Each record carries the identity file itself, so the equivalence is recomputed
    here rather than trusted: the stored text must hash to the new value, and the
    same text with only installed_utc replaced must hash to the old one.
    """
    if not path.exists():
        return {}
    same={}
    for record in json.loads(path.read_text()):
        text=record['identity_json']
        installed=json.loads(text)['installed_utc']
        then=text.replace(f'"installed_utc": "{installed}"',f'"installed_utc": "{record["installed_utc_then"]}"')
        assert hashlib.md5(text.encode()).hexdigest()==record['md5_now'], 'reinstall record: identity text does not match md5_now'
        assert then!=text and hashlib.md5(then.encode()).hexdigest()==record['md5_then'], 'reinstall record: md5_then is not the same identity at another install time'
        same[record['md5_then']]=record['md5_now']
    return same


def memory_caps(memory_rows):
    """Largest size up to which every replicate of a method completed."""
    outcomes=defaultdict(lambda: defaultdict(list))
    for r in memory_rows:
        outcomes[r['method']][int(float(r['n_points']))].append(r['ok'].strip().lower()=='true')
    caps={}
    for method,backend in MEMORY_CAP_BACKENDS.items():
        cap=0
        for n in sorted(outcomes[method]):
            if all(outcomes[method][n]): cap=n
            else: break
        caps[backend]=cap
    return caps


def validate_run_set(manifests,memory_rows=None):
    baseline=manifests['points']
    for field in ('source_files','packages','r_version','node_version',
                  'playwright_version','browser_version','hardware'):
        assert baseline.get(field), f'missing runtime identity: {field}'
    shared=lambda m:{f:s for f,s in m['source_files'].items() if not f.startswith(MEMORY_ONLY_SOURCES)}
    assert all(shared(m)==shared(baseline) for m in manifests.values()), 'source_files changed between runs'
    same_install=reinstalled_identities()
    def packages(m):
        p=json.loads(json.dumps(m['packages']))
        if 'source_identity_md5' in p.get('dbVisuals',{}):
            p['dbVisuals']['source_identity_md5']=same_install.get(p['dbVisuals']['source_identity_md5'],p['dbVisuals']['source_identity_md5'])
        return p
    assert all(packages(m)==packages(baseline) for m in manifests.values()), 'packages changed between runs'
    for field in ('r_version','node_version','playwright_version','browser_version','hardware'):
        assert all(m.get(field)==baseline[field] for m in manifests.values()), f'{field} changed between runs'
    if baseline.get('_gen2'):
        assert all(m.get('_gen2') for m in manifests.values()), 'harness generation differs between runs'
        # Every run records the renderer; only the runs with a static path
        # record the graphics device, and those must agree.
        for field,required in (('browser_renderer',True),('ggplot_device',False)):
            values={m.get(field) for m in manifests.values() if m.get(field)}
            assert len(values)<=1 and (values or not required), f'{field} differs between runs: {values}'
    # The timing stages take their size caps from the memory matrix, so a memory
    # run is only consistent with them if it implies exactly the caps they ran under.
    if memory_rows is not None:
        implied=memory_caps(memory_rows)
        for name in ('points','points_5m','points_large'):
            if name in manifests:
                assert manifests[name].get('backend_caps'), f'{name} records no backend_caps to check against the memory run'
                recorded=dict((b,int(float(c))) for b,c in (p.split(':') for p in manifests[name]['backend_caps'].split(',')))
                assert all(recorded[b]==implied[b] for b in implied), f'{name} ran under caps {recorded}, memory implies {implied}'
    assert int(manifests['points']['replicates'])==int(manifests['points_5m']['replicates']), 'point replicates differ between runs'
    assert all(manifests[name].get('process_isolation')=='size-replicate' for name in ('points','points_5m')), 'point isolation policy must be size-replicate'
    assert all(m.get('r_gc_mem_grow','default')==baseline.get('r_gc_mem_grow','default') for m in manifests.values()), 'GC policy changed between runs'
    point_runs=[name for name in ('points','points_5m','points_large') if name in manifests]
    sizes={name:{int(float(n.strip())) for n in manifests[name]['n_points'].split(',')} for name in point_runs}
    for a in point_runs:
        for b in point_runs:
            assert a==b or not sizes[a].intersection(sizes[b]), 'overlapping point grids would duplicate replicates'
    # The small grid must contain the sizes the manuscript macros quote; a finer
    # grid (75K, 150K, 350K were added to sharpen the crossovers) is accepted.
    assert {1000,5000,10000,50000,100000,250000,500000,1000000}<=sizes['points']<=set(range(1000,1000001)), 'unexpected small point-size set'
    assert sizes['points_5m']=={2000000,5000000}, 'unexpected mid point-size set'
    if 'points_large' in sizes:
        assert min(sizes['points_large'])>5000000, 'the large run must extend beyond five million points'


def memory_fit(points):
    """Least-squares line through (n, peak bytes); used only to say where a
    measured growth would meet the machine's memory, labelled as a fit."""
    if len(points)<2: return None
    xs=[p[0] for p in points]; ys=[p[1] for p in points]
    mx=st.mean(xs); my=st.mean(ys)
    sxx=sum((x-mx)**2 for x in xs)
    if sxx==0: return None
    slope=sum((x-mx)*(y-my) for x,y in zip(xs,ys))/sxx
    intercept=my-slope*mx
    if slope<=0: return None
    return dict(slope_bytes_per_point=slope,intercept_bytes=intercept,
                machine_limit_points=(MACHINE_MEMORY_BYTES-intercept)/slope,fitted_sizes=sorted(xs))


def derive():
    loaded={name:load_run(name,kind) for name,kind in RUNS.items()}
    for name,kind in OPTIONAL_RUNS.items():
        if (ROOT/name/'manifest.json').exists():
            loaded[name]=load_run(name,kind)
    manifests=[v[1] for v in loaded.values()]
    validate_run_set({name:value[1] for name,value in loaded.items()},loaded['memory'][0])
    points=loaded['points'][0]+loaded['points_5m'][0]+(loaded['points_large'][0] if 'points_large' in loaded else [])
    geometry=loaded['geometry'][0]; payload=loaded['payload'][0]
    memory=loaded['memory'][0]; geometry_static=loaded['geometry_static'][0]
    groups=defaultdict(list)
    report={'runs':{name:dict(rows=len(rows),replicates=int(m['replicates']),started=m['started_utc'],finished=m['created_utc']) for name,(rows,m) in loaded.items()},'conditions':[]}
    # The memory matrix writes its manifest from a separate R process after the
    # last observation, so the manifest's started_utc is the write time. The
    # measurement window is the span of the monitored runs themselves.
    memory_runs=json.loads((ROOT/'memory/runs.json').read_text())
    starts=[r['monitor']['started_utc'] for r in memory_runs if r.get('monitor')]
    ends=[r['monitor'].get('finished_utc') for r in memory_runs if r.get('monitor',{}).get('finished_utc')]
    if starts and ends:
        report['runs']['memory'].update(started=min(starts), finished=max(ends),
                                        window_source='runs.json monitor timestamps')
    report['runs']['memory']['slept_retries']=sum(int(r.get('slept_retries') or 0) for r in memory)
    # Measurements the system slept inside are redone; none may survive into a
    # promoted run set.
    for name,(rows,_m) in loaded.items():
        slept=[r for r in rows if str(r.get('status','')).lower()=='slept'
               or str(r.get('outcome','')).lower()=='slept']
        assert not slept, f'{name}: {len(slept)} observation(s) still marked slept'
    for kind,rows in [('points',points),('geometry',geometry),('payload',payload),('geometry_static',geometry_static)]:
        for row in rows:
            groups[(kind,row.get('method',row.get('approach')),int(row.get('n_points',row.get('n_polygons'))))].append(row)
    for (kind,method,n),rows in sorted(groups.items()):
        vals=[float(r['payload_bytes' if kind=='payload' else 'total_ms']) for r in rows]
        item=dict(kind=kind,method=method,n=n,replicates=len(rows),median=st.median(vals),q1=quantile(vals,.25),q3=quantile(vals,.75),mean=st.mean(vals),min=min(vals),max=max(vals),spread=max(vals)/min(vals))
        if kind!='payload':
            by_rep=sorted(rows,key=lambda r:int(r['replicate'])); split=len(rows)//2
            item['first_half_median']=st.median(float(r['total_ms']) for r in by_rep[:split])
            item['last_half_median']=st.median(float(r['total_ms']) for r in by_rep[split:])
        report['conditions'].append(item)
    # Memory: peak physical footprint per (method, n); guard-stopped runs are
    # reported as limits, never averaged into a peak.
    memory_groups=defaultdict(list)
    for row in memory:
        memory_groups[(row['method'],int(row['n_points']))].append(row)
    report['memory']=[]
    memory_limits={}
    memory_limit_outcomes={}
    for (method,n),rows in sorted(memory_groups.items()):
        completed=[r for r in rows if r['ok'].lower()=='true']
        stopped=[r for r in rows if r['ok'].lower()!='true']
        item=dict(method=method,n=n,replicates=len(rows),completed=len(completed),stopped=len(stopped),
                  outcomes=sorted({r['outcome'] for r in rows}))
        if completed:
            # The R peak the manuscript quotes is the kernel's lifetime maximum
            # physical footprint (rusage_info_v4) when the harness recorded it;
            # the sampled maximum is kept beside it. Browser peaks stay sampled:
            # the per-process lifetime maxima of sequential browser processes
            # sum to an upper bound, not a peak.
            hwm=[float(r['r_peak_hwm_bytes']) for r in completed if r.get('r_peak_hwm_bytes')]
            sampled=[float(r['r_peak_bytes']) for r in completed]
            r_peaks=hwm if len(hwm)==len(completed) else sampled
            browser_peaks=[float(r['browser_peak_bytes']) for r in completed]
            item.update(r_peak_median=st.median(r_peaks),r_peak_min=min(r_peaks),r_peak_max=max(r_peaks),
                        r_peak_metric='kernel high-water mark' if r_peaks is hwm else 'sampled maximum',
                        r_peak_sampled_median=st.median(sampled),
                        browser_peak_median=st.median(browser_peaks),
                        build_ms_median=st.median(float(r['build_ms']) for r in completed))
        if stopped:
            item['stopped_peak_max']=max(float(r['group_peak_bytes']) for r in stopped)
            item['stopped_r_peak_median']=st.median(float(r['r_peak_bytes']) for r in stopped)
            memory_limit_outcomes.setdefault(method,set()).update(r['outcome'] for r in stopped)
            memory_limits.setdefault(method,n)
            memory_limits[method]=min(memory_limits[method],n)
        report['memory'].append(item)
    report['memory_limits']=memory_limits
    report['memory_limit_outcomes']={m:sorted(v) for m,v in memory_limit_outcomes.items()}
    report['memory_fits']={}
    for method in sorted({m for m,_ in memory_groups}):
        measured=[(item['n'],item['r_peak_median']) for item in report['memory'] if item['method']==method and item.get('r_peak_median') and item['n']>=1000000]
        fit=memory_fit(measured)
        if fit and method in R_HYDRATING_METHODS:
            report['memory_fits'][method]=fit
    assert set(report['memory_fits'])==set(R_HYDRATING_METHODS), f'memory fits missing for {set(R_HYDRATING_METHODS)-set(report["memory_fits"])}'
    macros={}
    def metric(kind,method,n,col): return st.median(float(r[col]) for r in groups[(kind,method,n)])
    for name,method in [('Deck','rdeckgl'),('Static','ggplot2'),('Plotly','plotly_webgl'),('PlotlySvg','plotly_svg'),('Raster','mosaic_raster'),('DeckArrow','rdeckgl_arrow'),('Dbvis','dbvisuals'),('Vitessce','vitessce')]:
        for size,n in [('Small',1000),('FiftyThousand',50000),('Million',1000000),('TwoMillion',2000000),('FiveMillion',5000000),('HalfMillion',500000),('TenMillion',10000000),('TwentyMillion',20000000)]:
            if ('points',method,n) not in groups: continue
            for phase,col in [('Total','total_ms'),('Build','build_ms'),('Browser','render_ms'),('Save','save_ms')]:
                if method=='ggplot2' and phase=='Save':continue
                # ggplot2 has no browser phase: its render_ms is ggsave() time.
                macros[name+size+('Export' if method=='ggplot2' and phase=='Browser' else phase)]=f'{metric("points",method,n,col)/1000:.2f}'
    # Crossover: the smallest measured size from which a browser workflow's median
    # stage sum stays below ggplot2's at every larger measured size.
    def crossover(method):
        sizes=sorted({n for (kind,m,n) in groups if kind=='points' and m==method and ('points','ggplot2',n) in groups})
        for i,n in enumerate(sizes):
            if all(metric('points',method,m,'total_ms')<metric('points','ggplot2',m,'total_ms') for m in sizes[i:]):
                return n
        return None
    for name,method in [('DeckArrow','rdeckgl_arrow'),('Dbvis','dbvisuals'),('Deck','rdeckgl'),('Plotly','plotly_webgl'),('Vitessce','vitessce')]:
        if not any(kind=='points' and m==method for (kind,m,_n) in groups): continue
        n=crossover(method)
        macros[name+'Crossover']=(f'{n:,}'.replace(',','{,}') if n else 'none')
        for size,n2 in [('Million',1000000),('TwoMillion',2000000),('FiveMillion',5000000),('TenMillion',10000000),('TwentyMillion',20000000)]:
            if ('points',method,n2) in groups and ('points','ggplot2',n2) in groups:
                macros[name+size+'Ratio']=f'{metric("points","ggplot2",n2,"total_ms")/metric("points",method,n2,"total_ms"):.1f}'
    # The measured point grid, so the supplement never types the sizes by hand.
    point_sizes=sorted({n for (kind,m,n) in groups if kind=='points'})
    macros['PointSizesTested']=', '.join(f'{n:,}'.replace(',','{,}') for n in point_sizes)
    memory_names={'ggplot2':'Static','plotly_webgl':'Plotly','rdeckgl_json':'DeckJson','rdeckgl_arrow_file':'DeckArrow',
                  'dbvisuals_arrow_file':'Dbvis','rmosaic_native':'MosaicNative','rmosaic_native_copy':'MosaicCopy'}
    size_names={1000000:'Million',2000000:'TwoMillion',5000000:'FiveMillion',10000000:'TenMillion',20000000:'TwentyMillion',50000000:'FiftyMillion'}
    for item in report['memory']:
        if item.get('r_peak_median') and item['n'] in size_names:
            macros['Mem'+memory_names[item['method']]+size_names[item['n']]]=f'{item["r_peak_median"]/1e9:.2f}'
            macros['MemBrowser'+memory_names[item['method']]+size_names[item['n']]]=f'{item["browser_peak_median"]/1e9:.2f}'
            # Replicate range, for conditions whose sampled peak is dominated by
            # short-lived allocations and therefore varies between replicates.
            macros['Mem'+memory_names[item['method']]+size_names[item['n']]+'Min']=f'{item["r_peak_min"]/1e9:.2f}'
            macros['Mem'+memory_names[item['method']]+size_names[item['n']]+'Max']=f'{item["r_peak_max"]/1e9:.2f}'
    for method,n in memory_limits.items():
        macros['MemLimit'+memory_names[method]]=f'{n/1e6:g}'
    for method,fit in report['memory_fits'].items():
        macros['MemFit'+memory_names[method]+'Sixteen']=f'{fit["machine_limit_points"]/1e6:.0f}'
    # One generated sentence about guard-stopped workflows, so the manuscript
    # never states a limit or an extrapolation the data does not contain.
    labels={'ggplot2':r'\texttt{ggplot2}','plotly_webgl':r'\texttt{plotly} WebGL','rdeckgl_json':'JSON row hydration',
            'rdeckgl_arrow_file':r'the Arrow-file \texttt{rDeckgl} workflow','dbvisuals_arrow_file':r'\texttt{dbVisuals}',
            'rmosaic_native':r'native \texttt{rMosaic}','rmosaic_native_copy':r'\texttt{rMosaic} with a copied table'}
    largest=max(int(r['n_points']) for r in memory)
    # Guard-stopped workflows first, deadline-only ones after, so the sentence
    # opens with the memory limits it exists to report.
    stopped=sorted((m for m in memory_names if m in memory_limits),
                   key=lambda m: set(report['memory_limit_outcomes'][m])=={'wall_timeout'})
    stopper={'memory_guard':'the memory guard','swap_guard':'the swap guard'}
    # A wall-clock stop is not a memory limit: the R and browser footprints of the
    # stopped plotly runs were flat for most of the deadline, so it is reported
    # as an incomplete browser phase (ggplot2 has no browser phase).
    def limit_clause(m,outcomes):
        guards=[o for o in outcomes if o!='wall_timeout']
        clauses=[]
        if guards:
            clauses.append(' and '.join(stopper[o] for o in guards)+f' stopped {labels[m]} from {memory_limits[m]/1e6:g} million points')
        if 'wall_timeout' in outcomes:
            phase='the browser phase' if m!='ggplot2' else 'its export'
            clauses.append((labels[m] if not guards else 'it')+f' did not complete {phase} within the '+r'\MemoryWallSeconds~s'+f' deadline from {memory_limits[m]/1e6:g} million points')
        return ', and '.join(clauses)
    if stopped:
        parts=[]
        for m in stopped:
            outcomes=report['memory_limit_outcomes'][m]
            assert all(o in stopper or o=='wall_timeout' for o in outcomes), (m,outcomes)
            parts.append(limit_clause(m,outcomes))
        sentence=('; '.join(parts)).capitalize()[:1]+('; '.join(parts))[1:]+'; every database-backed workflow completed all sizes through '+f'{largest/1e6:g}'+' million points.'
    else:
        sentence=f'No workflow reached the guard through {largest/1e6:g} million points.'
    fit_parts=[f'{fit["machine_limit_points"]/1e6:.0f} million points for {labels[m]}'
               for m,fit in sorted(report['memory_fits'].items(),key=lambda kv:kv[1]['machine_limit_points'])]
    sentence+=(' A linear fit through the completed sizes of each workflow that hydrates rows in R meets the installed 16~GiB near '
               +', '.join(fit_parts[:-1])+' and '+fit_parts[-1]
               +'; these intercepts are extrapolations of measured growth, not measurements.')
    macros['MemoryLimitSentence']=sentence
    for m in ('rdeckgl_arrow_file','dbvisuals_arrow_file'):
        assert m not in memory_limits, f'{m} was stopped by the guard; the manuscript sentence assumes it completed'
    macros['MemoryReplicates']=str(int(loaded['memory'][1]['replicates']))
    macros['MemoryGuardGiB']=f'{float(loaded["memory"][1]["memory_gib"]):g}'
    macros['MemoryWallSeconds']=f'{float(loaded["memory"][1]["wall_seconds"]):g}'
    # The configured --interval is only the sleep at the bottom of the monitor's
    # loop; each iteration also walks the process table and reads every member's
    # footprint. The period the manuscript quotes is the one actually achieved,
    # derived from each run's own sample count and elapsed time.
    periods=[float(r['elapsed_s'])/int(r['monitor_samples'])
             for r in memory if r.get('monitor_samples') and int(r['monitor_samples'])>0]
    assert periods, 'no run recorded its sample count'
    achieved=st.median(periods)
    configured=float(loaded['memory'][1].get('sample_interval_s',0.25))
    # A fixed-tick monitor can land a hair under its configured period; a
    # sleep-between-passes monitor can only be slower than it.
    assert achieved>=configured*0.9, 'the achieved sampling period cannot be shorter than the configured period'
    metrics={item['r_peak_metric'] for item in report['memory'] if item.get('r_peak_metric')}
    assert len(metrics)==1, f'mixed memory metrics: {metrics}'
    report['memory_metric']=next(iter(metrics))
    assert (report['memory_metric']=='kernel high-water mark')==bool(loaded['memory'][1].get('_gen2')), 'memory metric does not match the harness generation'
    macros['MemoryPeakMetric']=report['memory_metric']
    macros['MemorySampleSeconds']=f'{achieved:.2f}'
    macros['MemorySampleConfigured']=f'{configured:g}'
    macros['MemorySampleSlowest']=f'{max(periods):.2f}'
    report['memory_sampling']=dict(configured_interval_s=configured,
                                   achieved_median_s=round(achieved,4),
                                   achieved_max_s=round(max(periods),4),
                                   runs=len(periods))
    macros['MemoryLargestMillion']=f'{largest/1e6:g}'
    # Scene and runtime identity recorded by the second-generation harness.
    pm=loaded['points'][1]
    if pm.get('_gen2'):
        latex=lambda t: re.sub(r'([_%&#])',r'\\\1',str(t))
        macros['BrowserRenderer']=latex(pm['browser_renderer'])
        macros['GgplotDevice']=r'\texttt{'+latex(pm['ggplot_device'])+'}'
        macros['RaggVersion']=latex(pm['packages'].get('ragg',{}).get('Version') or pm.get('ragg_version'))
        diam={k:v for k,v in (pair.split(':',1) for pair in pm['point_diameter_px'].split(','))}
        # Raster bins and Vitessce's own radius rule are not fixed-pixel marks.
        px={re.match(r'\d+',v).group(0) for k,v in diam.items() if k not in ('mosaic_raster','vitessce')}
        assert len(px)==1, f'point diameters differ between backends: {diam}'
        macros['PointDiameterPx']=next(iter(px))
        macros['CanvasPx']=pm['canvas_px'].replace('x',r'$\times$')
        macros['DuckdbMemoryLimit']=latex(pm['duckdb_memory_limit'])
        report['scene']=dict(canvas_px=pm['canvas_px'],point_diameter_px=diam,ggplot_device=pm['ggplot_device'],
                             browser_renderer=pm['browser_renderer'],duckdb_memory_limit=pm['duckdb_memory_limit'])
    # Runs promoted together may come from different sessions; the supplement
    # names each run's date from its own manifest.
    run_names={'points':'Points','points_5m':'PointsFiveMillion','points_large':'PointsLarge','memory':'Memory',
               'geometry':'Geometry','geometry_static':'GeometryStatic','payload':'Payload','linked_selection':'LinkedSelection'}
    written=lambda d: f'{d.day} {d:%B %Y}'
    dates={run:date.fromisoformat(m['started_utc'][:10]) for run,(_rows,m) in loaded.items()}
    for run,started in dates.items():
        macros['RunDate'+run_names[run]]=written(started)
    # One sentence either way: a set measured in one session, or the date of each
    # group of runs when it was not.
    if len(set(dates.values()))==1:
        macros['RunSessionSentence']=f'Every run was measured in one session on {written(next(iter(dates.values())))}.'
    else:
        # Not `groups`: that name holds the measurement groups used below.
        sessions=defaultdict(list)
        for run,started in sorted(dates.items()):
            sessions[started].append(run.replace('_',' '))
        macros['RunSessionSentence']=('The runs come from more than one session: '
            +'; '.join(f'{", ".join(runs)} on {written(started)}' for started,runs in sorted(sessions.items()))+'.')
    # DuckDB runs inside the R process and keeps the table blocks it scanned, so
    # the part of each footprint that grows with the table is measured, not
    # argued: every workflow reads all rows and should hold about the file size.
    # Run sets older than this column carry no such macros.
    if all(r.get('duckdb_base_table_bytes') not in (None,'','NA') for r in memory if r['ok'].lower()=='true'):
        smallest=min(int(r['n_points']) for r in memory)
        report['duckdb_table_cache']={}
        for n in sorted({int(r['n_points']) for r in memory}):
            rows=[r for r in memory if int(r['n_points'])==n and r['ok'].lower()=='true']
            per_method={m:st.median(float(r['duckdb_base_table_bytes']) for r in rows if r['method']==m)
                        for m in sorted({r['method'] for r in rows})}
            db_bytes=st.median(float(r['db_bytes']) for r in rows)
            cache=st.median(per_method.values())
            assert max(abs(v/db_bytes-1) for v in per_method.values())<0.05, f'table cache differs from the file at {n}: {per_method}'
            report['duckdb_table_cache'][n]=dict(per_method=per_method,db_bytes=db_bytes)
            if n in size_names:
                macros['MemTableCache'+size_names[n]]=f'{cache/1e9:.2f}'
                macros['MemDbFile'+size_names[n]]=f'{db_bytes/1e9:.2f}'
                bins=[int(float(r['raster_bins'])) for r in rows if r['method']=='rmosaic_native']
                if bins: macros['MosaicRasterBins'+size_names[n]]=f'{int(st.median(bins)):,}'.replace(',','{,}')
        cache=lambda method,n: report['duckdb_table_cache'][n]['per_method'].get(method)
        for method,name in memory_names.items():
            peaks={item['n']:item.get('r_peak_median') for item in report['memory'] if item['method']==method}
            if peaks.get(smallest) and peaks.get(largest):
                macros['MemGrowth'+name]=f'{(peaks[largest]-peaks[smallest])/1e9:.2f}'
            if cache(method,smallest) is not None and cache(method,largest) is not None:
                macros['MemTableCacheGrowth'+name]=f'{(cache(method,largest)-cache(method,smallest))/1e9:.2f}'
    # Replicate dispersion of the point-timing conditions is reported, never filtered.
    point_conditions=[c for c in report['conditions'] if c['kind']=='points']
    macros['PointConditionsTotal']=str(len(point_conditions))
    macros['PointConditionsOverTwoX']=str(sum(1 for c in point_conditions if c['spread']>2))
    # Two decimals, so a maximum just below a round value is not rounded onto it.
    macros['PointSpreadMax']=f'{max(c["spread"] for c in point_conditions):.2f}'
    # How wide the figure's quartile ribbons are, as a share of the median. At
    # the printed panel size most are thinner than the line drawn over them,
    # which the caption states instead of promising visible shading.
    macros['PointIqrMaxPercent']=f'{100*max((c["q3"]-c["q1"])/c["median"] for c in point_conditions):.0f}'
    # The geometry run has its own dispersion flags, which the manuscript stated
    # for the point run only. One generated sentence, so the numbers stay here.
    geometry_conditions=[c for c in report['conditions'] if c['kind']=='geometry']
    over_two=[c for c in geometry_conditions if c['spread']>2]
    macros['GeometryConditionsTotal']=str(len(geometry_conditions))
    macros['GeometryConditionsOverTwoX']=str(len(over_two))
    if over_two:
        paths=sorted({c['method'] for c in over_two})
        sizes=[f'{c["n"]:,}'.replace(',','{,}') for c in sorted(over_two,key=lambda c:c['n'])]
        listed=' and '.join(filter(None,[', '.join(sizes[:-1]),sizes[-1]]))
        worst=f'{max(c["spread"] for c in over_two):.1f}'
        if len(paths)==1:
            sentence=(f'All {len(over_two)} of the {len(geometry_conditions)} geometry conditions that span more than a factor of '
                      f'two between their fastest and slowest replicate belong to the ``{GEOMETRY[paths[0]]}\'\' path, at {listed} '
                      f'polygons, reaching {worst}$\\times$')
            largest_same=[c for c in geometry_conditions if c['method']==paths[0] and c['n']==max(c2['n'] for c2 in geometry_conditions)]
            if largest_same:
                sentence+=(f'; at {largest_same[0]["n"]:,}'.replace(',','{,}')
                           +f' polygons that path spans {largest_same[0]["spread"]:.2f}$\\times$')
        else:
            sentence=(f'{len(over_two)} of the {len(geometry_conditions)} geometry conditions span more than a factor of two between '
                      f'their fastest and slowest replicate, over {len(paths)} paths at {listed} polygons, reaching {worst}$\\times$')
        macros['GeometryDispersionSentence']=sentence+'.'
    else:
        macros['GeometryDispersionSentence']=(f'None of the {len(geometry_conditions)} geometry conditions spans more than a '
                                              'factor of two between its fastest and slowest replicate.')
    # vitessceR's largest timed size (its cap is an experimental choice the run
    # records, like the Mosaic and plotly caps), so the text never types it.
    vitessce_sizes=[n for (kind,m,n) in groups if kind=='points' and m=='vitessce']
    if vitessce_sizes:
        macros['VitessceLargestMillion']=f'{max(vitessce_sizes)/1e6:g}'
        vitessce_identity=loaded['points'][1]['packages'].get('vitessceR',{})
        assert vitessce_identity.get('content_sha256'), 'vitessceR timed without a pinned source identity'
        macros['VitessceJsVersion']=vitessce_identity['vitessce_js_default']
    # Linked selection: medians over brushes after the first (the first brush
    # also builds Mosaic's crossfilter index and is reported separately), in ms.
    if 'linked_selection' in loaded:
        rows,lm=loaded['linked_selection']
        macros['LinkedReplicates']=str(int(lm['replicates']))
        macros['LinkedSizesTested']=', '.join(f'{int(float(n)):,}'.replace(',','{,}') for n in lm['n_points'].split(','))
        macros['LinkedBrushes']=str(int(lm['brushes']))
        steady=defaultdict(list); first=defaultdict(list); per_brush=defaultdict(dict)
        for r in rows:
            key=(r['workflow'],int(float(r['n_points'])),r['endpoint'])
            is_first=r['first_brush'].upper()=='TRUE'
            (first if is_first else steady)[key].append(float(r['latency_ms']))
            if not is_first:
                per_brush[(r['workflow'],int(float(r['n_points'])),r['replicate'],r['brush'])][r['endpoint']]=float(r['latency_ms'])
        ms=lambda v: f'{v:,.0f}'.replace(',','{,}')
        linked_sizes={100000:'HundredThousand',1000000:'Million',5000000:'FiveMillion',20000000:'TwentyMillion'}
        report['linked_selection']=[]
        for (w,n,e),vals in sorted(steady.items()):
            item=dict(workflow=w,n=n,endpoint=e,brushes=len(vals),median_ms=st.median(vals),
                      q1_ms=quantile(vals,.25),q3_ms=quantile(vals,.75),first_median_ms=st.median(first[(w,n,e)]))
            report['linked_selection'].append(item)
            if n in linked_sizes:
                stem='Linked'+LINKED_WORKFLOWS[w]+e.capitalize()
                macros[stem+linked_sizes[n]]=ms(item['median_ms'])
                macros[stem+'First'+linked_sizes[n]]=ms(item['first_median_ms'])
        # Both linked views of a workflow that has a map: each brush counts when
        # the later of the two arrived.
        both=defaultdict(list)
        for (w,n,_rep,_b),ends in per_brush.items():
            if set(ends)=={'hist','map'}: both[(w,n)].append(max(ends.values()))
        for (w,n),vals in both.items():
            if n in linked_sizes: macros['Linked'+LINKED_WORKFLOWS[w]+'Both'+linked_sizes[n]]=ms(st.median(vals))
    # The Atera example's size, from the capture's own provenance record.
    atera=json.loads((PAPER/'outputs/examples/panels/deckgl_atera_transcripts.json').read_text())
    polys=next(l for l in atera['state']['decks'][0]['layers'] if l['id']=='polys__binary')
    assert polys['geometryFeatures']==atera['state']['data']['polys'], 'Atera polygon layer does not hold every cell'
    macros['AteraCells']=f'{int(atera["state"]["data"]["polys"]):,}'.replace(',','{,}')
    macros['AteraPolygonVertices']=f'{polys["count"]/1e6:.1f} million'
    macros['AteraTranscripts']=f'{atera["cell_summary"]["provenance"]["transcripts"]/1e6:.0f} million'
    macros['AteraRoiTranscripts']=f'{int(atera["state"]["data"]["transcripts"]):,}'.replace(',','{,}')
    panel_b=json.loads((PAPER/'outputs/examples/panels/canvas_dashboard_runtime.json').read_text())
    macros['PanelBRows']=f'{int(panel_b["sourceRows"]):,}'.replace(',','{,}')
    macros['PanelBSelected']=f'{int(panel_b["selectedRowsAfter"]):,}'.replace(',','{,}')
    if ('geometry_static','ggplot2_static',100000) in groups:
        macros['StaticGeometryHundredK']=f'{metric("geometry_static","ggplot2_static",100000,"total_ms")/1000:.2f}'
    macros['StaticGeometryReplicates']=str(int(loaded['geometry_static'][1]['replicates']))
    macros['DeckPayloadSmall']=f'{metric("payload","rdeckgl",1000,"payload_bytes")/1000:.1f}'
    macros['DeckPayloadMillion']=f'{metric("payload","rdeckgl",1000000,"payload_bytes")/1e6:.2f}'
    macros['StaticPayloadMillion']=f'{metric("payload","ggplot2",1000000,"payload_bytes")/1e6:.1f}'
    native=[int(r['payload_bytes']) for r in payload if r['method']=='mosaic_native']
    assert len(set(native))==1, 'native spec no longer constant'
    macros['NativePayloadBytes']=f'{native[0]:,}'.replace(',','{,}')
    macros['PointReplicates']=str(int(manifests[0]['replicates']))
    macros['GeometryReplicates']=str(int(loaded['geometry'][1]['replicates']))
    macros['PayloadReplicates']=str(int(loaded['payload'][1]['replicates']))
    macros['DeckVersion']=manifests[0]['packages']['rDeckgl']['Version']
    macros['MosaicVersion']=manifests[0]['packages']['rMosaic']['Version']
    if 'dbVisuals' in manifests[0]['packages']:
        macros['DbvisVersion']=manifests[0]['packages']['dbVisuals']['Version']
    # The CRAN releases that carry the evaluated sources, so the manuscript
    # cites a version it does not have to hand-type (verify_cran_release.py).
    release_path=OUT/'cran_release_identity.json'
    if release_path.exists():
        for package,entry in json.loads(release_path.read_text())['packages'].items():
            macros[{'rDeckgl':'Deck','rMosaic':'Mosaic'}[package]+'CranVersion']=entry['cran_version']
    # Range of the package geometry paths at 100,000 polygons, for the main text;
    # the per-path table itself is Supplementary Table S1.
    hundred_k=[c['median'] for c in report['conditions'] if c['kind']=='geometry' and c['n']==100000]
    macros['GeometryFastestHundredK']=f'{min(hundred_k)/1000:.2f}'
    macros['GeometrySlowestHundredK']=f'{max(hundred_k)/1000:.2f}'
    tex='% Generated from raw observations. Do not edit numeric values here.\n'+''.join('\\newcommand{\\'+k+'}{'+v+'}\n' for k,v in sorted(macros.items()))
    selected=[c for c in report['conditions'] if c['kind']=='geometry' and c['n']==100000]
    # The column holds the quartile bounds, not their difference.
    table='\\begin{tabular}{lrr}\n\\hline\nPath & Median (s) & Q1--Q3 (s) \\\\\n\\hline\n'
    for c in sorted(selected,key=lambda c:c['median']):
        table+=f'{GEOMETRY[c["method"]]} & {c["median"]/1000:.2f} & {c["q1"]/1000:.2f}--{c["q3"]/1000:.2f} '+r'\\'+'\n'
    static=[c for c in report['conditions'] if c['kind']=='geometry_static' and c['n']==100000]
    if static:
        c=static[0]
        table+='\\hline\n'+f'Static \\texttt{{ggplot2}} polygons (PNG) & {c["median"]/1000:.2f} & {c["q1"]/1000:.2f}--{c["q3"]/1000:.2f} '+r'\\'+'\n'
    table+='\\hline\n\\end{tabular}\n'
    report['over_2x_spread']=[c for c in report['conditions'] if c['spread']>2]
    return tex,table,report


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--check',action='store_true')
    parser.add_argument('--check-figure',action='store_true');args=parser.parse_args()
    tex,table,report=derive()
    artifacts={'package_numbers.tex':tex,'geometry_table.tex':table,'package_evidence.json':json.dumps(report,indent=2)+'\n'}
    if args.check:
        for name,expected in artifacts.items():
            assert (OUT/name).read_text()==expected, f'stale {name}; regenerate evidence'
        # The protocol detail and the geometry table live in the supplement, which
        # quotes the same generated macros and is held to the same checks.
        sources={name:(PAPER/name).read_text() for name in ('application_note_draft.tex','supplementary.tex')}
        for text in sources.values():
            assert r'\input{outputs/verification/package_numbers.tex}' in text
        assert r'\input{outputs/verification/geometry_table.tex}' in sources['supplementary.tex']
        # The manuscript cites the CRAN releases for builds measured before they
        # were released, so that equivalence is checked, not taken on trust.
        release=json.loads((OUT/'cran_release_identity.json').read_text())
        manifests={path.parent.name:json.loads(path.read_text()) for path in sorted(ROOT.glob('*/manifest.json'))}
        for package,entry in release['packages'].items():
            assert entry['identical'] and entry['checkout_sources_clean'], f'{package}: CRAN release is not the evaluated source'
            assert all(m['packages'][package]['Version']==entry['evaluated_version'] for m in manifests.values()), \
                f'{package}: run manifests do not record the evaluated version {entry["evaluated_version"]}'
        for name,text in sources.items():
            for banned in ('the cost paid in RStudio', 'statistically indistinguishable', '21 million points', 'dbverse-org/dbVisuals2'):
                assert banned not in text, f'{name}: retired claim: {banned}'
    else:
        OUT.mkdir(parents=True,exist_ok=True)
        for name,content in artifacts.items():(OUT/name).write_text(content)
    if args.check_figure:
        figure=json.loads((PAPER/'Fig/fig1_manifest.json').read_text())
        assert hashlib.md5((PAPER/'Fig/fig1_application_overview.png').read_bytes()).hexdigest()==figure['figure_md5']
        assert hashlib.md5((PAPER/'scripts/generate_summary_figure.R').read_bytes()).hexdigest()==figure['source_md5'], 'figure generator changed; rebuild'
        for name,digest in figure['inputs'].items():
            assert hashlib.md5((PAPER/name).read_bytes()).hexdigest()==digest, 'stale figure input: '+name
    print(json.dumps({'verified_runs':report['runs'],'dispersion_flags':len(report['over_2x_spread']),'statistic':'all replicates retained; median and quartile bounds; dispersion is reported, not filtered'},indent=2))


if __name__=='__main__': main()
