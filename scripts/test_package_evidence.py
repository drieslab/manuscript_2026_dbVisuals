#!/usr/bin/env python3
"""Negative gates exercised against copies of the actual measured geometry run."""
import json
import copy
import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import package_benchmark_evidence as evidence


class EvidenceGate(unittest.TestCase):
    def test_patched_mosaic_requires_matching_patch_identity(self):
        source = evidence.ROOT / 'geometry'
        for mode in ('valid', 'missing_metadata', 'wrong_checksum', 'missing_source', 'wrong_repository'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp:
                target = Path(temp) / 'geometry'
                shutil.copytree(source, target)
                path = target / 'manifest.json'
                manifest = json.loads(path.read_text())
                identity = manifest['packages']['rMosaic']
                # A patched build names every rMosaic patch its tree carries, so
                # the fixture starts from a coherent one whatever the promoted
                # run happens to be (it is a CRAN release since 2026-09-20).
                identity.update(Version='0.1.3.9000', Repository='Local-patched-CRAN', BenchmarkRowsPatch='a'*32)
                manifest['source_files']['patches/rmosaic-row-conversion.patch'] = 'a'*32
                identity['BenchmarkConPatch'] = manifest['source_files']['patches/rmosaic-con-reuse.patch']
                if mode == 'missing_metadata':
                    del identity['BenchmarkRowsPatch']
                elif mode == 'wrong_checksum':
                    identity['BenchmarkRowsPatch'] = 'b'*32
                elif mode == 'missing_source':
                    del manifest['source_files']['patches/rmosaic-row-conversion.patch']
                elif mode == 'wrong_repository':
                    identity['Repository'] = 'CRAN'
                path.write_text(json.dumps(manifest))
                with patch.object(evidence, 'ROOT', Path(temp)):
                    if mode == 'valid':
                        rows, _ = evidence.load_run('geometry', 'geometry')
                        self.assertTrue(rows)
                    else:
                        with self.assertRaisesRegex(AssertionError, 'Mosaic'):
                            evidence.load_run('geometry', 'geometry')

    def test_identity_accepts_a_cran_release_and_rejects_a_disguised_build(self):
        _, base = evidence.load_run('geometry', 'geometry')
        sources = base['source_files']
        released = {'Version': '0.2.0', 'Repository': 'CRAN'}
        for package in evidence.PACKAGE_PATCHES:
            evidence.check_package_identity(package, dict(released), sources)
            with self.subTest(package=package, case='development version'):
                with self.assertRaisesRegex(AssertionError, 'not a released version'):
                    evidence.check_package_identity(package, {'Version': '0.2.0.9000', 'Repository': 'CRAN'}, sources)
            with self.subTest(package=package, case='patched build claiming CRAN'):
                field = next(iter(evidence.PACKAGE_PATCHES[package]))
                with self.assertRaisesRegex(AssertionError, 'repository mismatch'):
                    evidence.check_package_identity(package, dict(released, **{field: 'a' * 32}), sources)

    def test_run_set_requires_shared_runtime_and_point_replicates(self):
        _, base = evidence.load_run('geometry', 'geometry')
        manifests = {name: copy.deepcopy(base) for name in evidence.RUNS}
        manifests['points'].update(process_isolation='size-replicate', n_points='1000,5000,10000,50000,100000,250000,500000,1000000')
        manifests['points_5m'].update(process_isolation='size-replicate', n_points='2000000,5000000')
        evidence.validate_run_set(manifests)
        for field in ('packages', 'browser_version', 'r_version', 'source_files'):
            altered = copy.deepcopy(manifests)
            altered['points_5m'][field] = {'different': 'runtime'}
            with self.subTest(field=field), self.assertRaises(AssertionError):
                evidence.validate_run_set(altered)
        altered = copy.deepcopy(manifests)
        altered['points_5m']['replicates'] = '1'
        with self.assertRaisesRegex(AssertionError, 'replicates'):
            evidence.validate_run_set(altered)
        altered = copy.deepcopy(manifests)
        altered['points_5m']['r_gc_mem_grow'] = 'changed'
        with self.assertRaisesRegex(AssertionError, 'GC policy'):
            evidence.validate_run_set(altered)
        altered = copy.deepcopy(manifests)
        altered['points_5m']['process_isolation'] = 'changed'
        with self.assertRaisesRegex(AssertionError, 'isolation policy'):
            evidence.validate_run_set(altered)
        altered = copy.deepcopy(manifests)
        altered['points']['n_points'] += ',2000000'
        with self.assertRaisesRegex(AssertionError, 'overlap'):
            evidence.validate_run_set(altered)

    def test_memory_rerun_may_change_only_memory_harness_and_must_keep_caps(self):
        _, base = evidence.load_run('geometry', 'geometry')
        manifests = {name: copy.deepcopy(base) for name in evidence.RUNS}
        manifests['points'].update(process_isolation='size-replicate', n_points='1000,5000,10000,50000,100000,250000,500000,1000000',
                                   backend_caps='ggplot2:20000000,plotly_webgl:10000000,rdeckgl:5000000,rdeckgl_arrow:20000000,dbvisuals:20000000')
        manifests['points_5m'].update(process_isolation='size-replicate', n_points='2000000,5000000',
                                      backend_caps=manifests['points']['backend_caps'])
        manifests['memory']['source_files'] = dict(base['source_files'], **{'benchmarks/memory/measure_workflow.R': 'remeasured'})
        memory_rows, _ = evidence.load_run('memory', 'memory')
        evidence.validate_run_set(manifests, memory_rows)
        altered = copy.deepcopy(manifests)
        altered['memory']['source_files']['benchmarks/point_backends/benchmark_figures.R'] = 'changed'
        with self.assertRaisesRegex(AssertionError, 'source_files'):
            evidence.validate_run_set(altered, memory_rows)
        altered = copy.deepcopy(manifests)
        altered['points']['backend_caps'] = altered['points']['backend_caps'].replace('rdeckgl:5000000', 'rdeckgl:10000000')
        with self.assertRaisesRegex(AssertionError, 'caps'):
            evidence.validate_run_set(altered, memory_rows)
        altered = copy.deepcopy(manifests)
        del altered['points_5m']['backend_caps']
        with self.assertRaisesRegex(AssertionError, 'backend_caps'):
            evidence.validate_run_set(altered, memory_rows)

    def test_reinstall_record_only_excuses_an_install_time_change(self):
        record = json.loads((evidence.OUT / 'source_identity_reinstalls.json').read_text())[0]
        _, base = evidence.load_run('geometry', 'geometry')
        manifests = {name: copy.deepcopy(base) for name in evidence.RUNS}
        manifests['points'].update(process_isolation='size-replicate', n_points='1000,5000,10000,50000,100000,250000,500000,1000000')
        manifests['points_5m'].update(process_isolation='size-replicate', n_points='2000000,5000000')
        for m in manifests.values():
            m['packages']['dbVisuals']['source_identity_md5'] = record['md5_then']
        manifests['memory']['packages']['dbVisuals']['source_identity_md5'] = record['md5_now']
        evidence.validate_run_set(manifests)
        with tempfile.TemporaryDirectory() as temp:
            tampered = Path(temp) / 'reinstalls.json'
            tampered.write_text(json.dumps([dict(record, identity_json=record['identity_json'].replace('"R/spec.R": "3', '"R/spec.R": "4'))]))
            with self.assertRaisesRegex(AssertionError, 'md5_now'):
                evidence.reinstalled_identities(tampered)
        altered = copy.deepcopy(manifests)
        altered['memory']['packages']['dbVisuals']['source_identity_md5'] = 'unexplained'
        with self.assertRaisesRegex(AssertionError, 'packages'):
            evidence.validate_run_set(altered)

    def test_point_isolation_requires_complete_child_provenance(self):
        source = evidence.PAPER / 'outputs/verification/isolation_regression_9002'
        for mode in ('none', 'unlisted', 'missing', 'pid', 'runtime'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp:
                target = Path(temp) / 'points_5m'
                shutil.copytree(source, target)
                manifest_path = target / 'manifest.json'
                m = json.loads(manifest_path.read_text())
                path = target / 'figures_shards.json'
                shards = json.loads(path.read_text())
                if mode == 'none':
                    m['process_isolation'] = 'none'
                elif mode == 'unlisted':
                    m['files'] = [f for f in m['files'] if f['name'] != path.name]
                elif mode == 'missing':
                    shards.pop()
                elif mode == 'pid':
                    shards[1]['manifest']['r_pid'] = shards[0]['manifest']['r_pid']
                else:
                    shards[1]['manifest']['packages'] = {'changed': 'runtime'}
                path.write_text(json.dumps(shards))
                for entry in m['files']:
                    if entry['name'] == path.name:
                        entry.update(md5=hashlib.md5(path.read_bytes()).hexdigest(), bytes=path.stat().st_size)
                manifest_path.write_text(json.dumps(m))
                with patch.object(evidence, 'ROOT', Path(temp)):
                    with self.assertRaises(AssertionError):
                        evidence.load_run('points_5m', 'figures')

    def test_raw_csv_must_have_exactly_one_checksum_entry(self):
        source = evidence.ROOT / 'geometry'
        evidence.load_run('geometry', 'geometry')
        for mode in ('omitted', 'duplicate'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temp:
                target = Path(temp) / 'geometry'
                shutil.copytree(source, target)
                path = target / 'manifest.json'
                manifest = json.loads(path.read_text())
                raw = next(f for f in manifest['files'] if f['name'] == 'geometry_raw.csv')
                manifest['files'] = [f for f in manifest['files'] if f['name'] != raw['name']]
                if mode == 'duplicate':
                    manifest['files'].extend([raw, raw])
                path.write_text(json.dumps(manifest))
                with patch.object(evidence, 'ROOT', Path(temp)):
                    with self.assertRaisesRegex(AssertionError, 'exactly one checksum'):
                        evidence.load_run('geometry', 'geometry')


if __name__ == '__main__':
    unittest.main()
