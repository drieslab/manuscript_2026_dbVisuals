#!/usr/bin/env python3
"""Check that the package checkouts beside this repository are the code CRAN ships.

Usage: python3 scripts/verify_cran_release.py [--offline]

The promoted run set (outputs_package_release_9010_20260920 and later) was
measured with the CRAN releases themselves, installed by the harness's
benchmarks/setup_cran_packages.R from tarballs pinned by sha256; the install-time
identity of that library against the tarballs and the dbVisuals tag is recorded
by scripts/verify_runtime_identity_cran.R in
outputs/verification/runtime_identity_cran_0.2.0.json. This script answers the
complementary question: whether the source checkouts that the review material
cites by file:line are the released code. It downloads each CRAN source tarball
and compares its R/ and inst/ trees and its NAMESPACE, file by file, with the
checkout. Vignette output (inst/doc) is built by R CMD build and macOS .DS_Store
files are not package sources, so both are skipped. The result, including the
evaluated version each run manifest records, is written to
outputs/verification/cran_release_identity.json, which the evidence gate then
checks against the promoted runs. (Earlier run sets measured patched development
builds and used this record to tie them to the releases; that use is historical.)

--offline reuses tarballs already in the output directory instead of fetching.
"""
import argparse
import hashlib
import json
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

PAPER = Path(__file__).resolve().parents[1]
CHECKOUTS = {'rDeckgl': PAPER.parents[1] / 'deckgl/rDeckgl',
             'rMosaic': PAPER.parents[1] / 'Mosaic/rMosaic'}
MIRROR = 'https://cloud.r-project.org/src/contrib'
SKIPPED = {'doc', '.DS_Store'}


def fetch(url, destination=None):
    """curl, because this Python has no CA bundle for urllib."""
    command = ['curl', '-sSfL', url] + (['-o', str(destination)] if destination else [])
    return subprocess.run(command, check=True, capture_output=destination is None, text=destination is None).stdout


def cran_version(package):
    """Version and publication date from the DESCRIPTION CRAN publishes."""
    fields = dict(line.split(': ', 1) for line in
                  fetch(f'https://cloud.r-project.org/web/packages/{package}/DESCRIPTION').splitlines()
                  if ': ' in line and not line[0].isspace())
    return fields['Version'], fields['Date/Publication']


def source_files(root):
    """Package sources under R/ and inst/ plus NAMESPACE, excluding built vignettes and OS noise."""
    files = {}
    for directory in ('R', 'inst'):
        base = root / directory
        for path in sorted(base.rglob('*')) if base.is_dir() else []:
            relative = path.relative_to(root)
            if path.is_file() and not SKIPPED.intersection(relative.parts):
                files[str(relative)] = hashlib.sha256(path.read_bytes()).hexdigest()
    # NAMESPACE decides what the installed package exports and imports; a build
    # with identical R/ but a different NAMESPACE is not the released package.
    namespace = root / 'NAMESPACE'
    if namespace.is_file():
        files['NAMESPACE'] = hashlib.sha256(namespace.read_bytes()).hexdigest()
    return files


def compare(package, tarball, checkout):
    with tempfile.TemporaryDirectory() as temp:
        with tarfile.open(tarball) as archive:
            archive.extractall(temp, filter='data')
        released = source_files(Path(temp) / package)
    evaluated = source_files(checkout)
    differing = sorted(name for name in set(released) | set(evaluated)
                       if released.get(name) != evaluated.get(name))
    return {'files_compared': len(released), 'differing_files': differing,
            'identical': not differing and bool(released)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--offline', action='store_true')
    args = parser.parse_args()
    out = PAPER / 'outputs/verification'
    record = {'checked_utc': datetime.now(timezone.utc).isoformat(), 'packages': {}}
    manifests = {name: json.loads(path.read_text())['packages']
                 for name, path in ((p.parent.name, p) for p in
                                    sorted((PAPER / 'outputs/package_benchmarks').glob('*/manifest.json')))}
    for package, checkout in CHECKOUTS.items():
        version, published = cran_version(package)
        tarball = out / f'{package}_{version}.tar.gz'
        if not args.offline:
            fetch(f'{MIRROR}/{package}_{version}.tar.gz', tarball)
        evaluated = sorted({runtime[package]['Version'] for runtime in manifests.values()})
        assert len(evaluated) == 1, f'{package}: promoted runs disagree on the evaluated version: {evaluated}'
        entry = {'cran_version': version, 'cran_published': published,
                 'cran_tarball_sha256': hashlib.sha256(tarball.read_bytes()).hexdigest(),
                 'evaluated_version': evaluated[0],
                 'checkout_commit': subprocess.check_output(
                     ['git', '-C', str(checkout), 'rev-parse', 'HEAD'], text=True).strip(),
                 # Only a committed checkout can stand for the released code.
                 'checkout_sources_clean': not subprocess.check_output(
                     ['git', '-C', str(checkout), 'status', '--porcelain', '--', 'R', 'inst', 'DESCRIPTION'],
                     text=True).strip()}
        entry.update(compare(package, tarball, checkout))
        tarball.unlink()
        record['packages'][package] = entry
        print(f"{package}: CRAN {version} vs evaluated {entry['evaluated_version']}: "
              f"{entry['files_compared']} source files, "
              f"{'identical' if entry['identical'] else 'DIFFERING: ' + ', '.join(entry['differing_files'])}")
    (out / 'cran_release_identity.json').write_text(json.dumps(record, indent=2) + '\n')
    return 0 if all(p['identical'] for p in record['packages'].values()) else 1


if __name__ == '__main__':
    sys.exit(main())
