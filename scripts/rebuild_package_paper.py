#!/usr/bin/env python3
"""Validate and mirror a complete run set, then rebuild the actual PDF.

Run from a paper checkout. No network writes, commits, or pushes are performed.
Existing evidence is archived before promotion; failed validation changes none.
"""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
import package_benchmark_evidence as evidence

PAPER = Path(__file__).resolve().parents[1]

def run(*args):
    # A promoted build never inherits the figure script's local-iteration
    # override for an unreviewed panel capture.
    env = {k: v for k, v in os.environ.items() if k != 'PAPER_FIGURE_ALLOW_UNREVIEWED'}
    subprocess.run(args, cwd=PAPER, check=True, env=env)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--benchmark-root', type=Path)
    parser.add_argument('--tag', help='Output directory prefix, e.g. outputs_package_release_9004_20260913')
    parser.add_argument('--memory-tag', help='Take the memory run from this tag instead; the evidence gate '
                        'accepts it only if it differs from the other runs in memory-stage harness files alone '
                        'and implies the size caps the timing runs used')
    parser.add_argument('--points-tag', help='Take the 1,000-1,000,000 point run from this tag instead; the gate '
                        'still requires the same harness and runtime as every other run')
    args = parser.parse_args()
    if bool(args.benchmark_root) != bool(args.tag):
        parser.error('--benchmark-root and --tag must be supplied together')
    if (args.memory_tag or args.points_tag) and not args.tag:
        parser.error('--memory-tag and --points-tag need --tag')
    if args.tag:
        for tag in (args.tag, args.memory_tag or args.tag, args.points_tag or args.tag):
            if Path(tag).name != tag:
                parser.error('tags must be directory basenames')
        root = args.benchmark_root.resolve()
        sources = {
            'geometry':root/'benchmarks/geometry_geoarrow'/args.tag,
            'geometry_static':root/'benchmarks/geometry_geoarrow'/(args.tag+'_static'),
            'points':root/'benchmarks/point_backends'/((args.points_tag or args.tag)+'_1m'),
            'points_5m':root/'benchmarks/point_backends'/(args.tag+'_5m'),
            'payload':root/'benchmarks/point_backends'/(args.tag+'_payload'),
            'memory':root/'benchmarks/memory'/(args.memory_tag or args.tag),
        }
        large = root/'benchmarks/point_backends'/(args.tag+'_large')
        if large.exists():
            sources['points_large'] = large
        linked = root/'benchmarks/linked_selection'/args.tag
        if linked.exists():
            sources['linked_selection'] = linked
        target = PAPER/'outputs/package_benchmarks'
        staging = Path(tempfile.mkdtemp(prefix='.package-evidence-', dir=target.parent))
        original_root = evidence.ROOT
        try:
            for name, source in sources.items():
                manifest = json.loads((source/'manifest.json').read_text())
                dest = staging/name
                dest.mkdir()
                for filename in ['manifest.json']+[entry['name'] for entry in manifest['files']]:
                    assert Path(filename).name == filename, 'Unsafe evidence filename'
                    shutil.copy2(source/filename, dest/filename)
            evidence.ROOT = staging
            evidence.derive()  # Complete grids, checksums, runtime and isolation.
            if target.exists():
                archive = PAPER/'outputs/verification'/('archived-evidence-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
                target.rename(archive)
            staging.rename(target)
        finally:
            evidence.ROOT = original_root
            if staging.exists():
                shutil.rmtree(staging)  # Only this invocation's private staging.
    run(sys.executable, 'scripts/test_package_evidence.py')
    run('Rscript', 'scripts/test_panel_source.R')
    run('Rscript', 'scripts/test_capture_runtime.R')
    run(sys.executable, 'scripts/package_benchmark_evidence.py')
    run('Rscript', 'scripts/generate_summary_figure.R')
    run(sys.executable, 'scripts/package_benchmark_evidence.py', '--check', '--check-figure')
    latexmk = shutil.which('latexmk') or '/Library/TeX/texbin/latexmk'
    # The bioRxiv preprint is the same text in a plain article layout,
    # regenerated from the manuscript on every build so the two cannot drift.
    run(sys.executable, 'scripts/make_preprint.py')
    for source in ('application_note_draft.tex', 'supplementary.tex', 'preprint.tex'):
        run(latexmk, '-pdf', '-interaction=nonstopmode', '-halt-on-error', source)
        log = (PAPER/source).with_suffix('.log').read_text(errors='replace')
        # A float taller than the page is silently truncated by LaTeX: the Figure 1
        # caption lost its whole panel-D half this way and the build still recorded
        # itself as clean.
        for error in ('Undefined control sequence', 'There were undefined references', 'There were undefined citations',
                      'Float too large for page'):
            assert error not in log, f'{source}: {error}'
    pdf = PAPER/'application_note_draft.pdf'
    assert pdf.is_file() and pdf.stat().st_size > 1000
    run('pdftotext', '-layout', str(pdf), str(PAPER/'outputs/verification/rebuilt-paper.txt'))
    body = ' '.join((PAPER/'outputs/verification/rebuilt-paper.txt').read_text().lower().split())
    required = ('introduction', 'implementation', 'startup', 'linked selection',
                'polygon geometry', 'biological use case', 'data availability', 'references')
    for heading in required:
        assert heading in body, f'PDF body is incomplete: missing {heading}'
    # The figure caption's own last sentence must reach the page. The overflow
    # check above catches the cause; this catches the symptom directly, since
    # only the text layer can show that the tail survived.
    caption = next((line for line in (PAPER/'application_note_draft.tex').read_text().splitlines()
                    if line.startswith('\\caption{') and 'Overview' in line), None)
    assert caption, 'Figure 1 caption not found in the manuscript source'
    sentences = [s for s in re.sub(r'\\[a-zA-Z]+|[{}~$\\]', ' ', caption).split('.') if s.split()]
    tail = ' '.join(sentences[-1].split()[-4:])
    squash = lambda text: re.sub(r'[^a-z0-9]', '', text.lower())
    assert len(tail.split()) >= 3 and squash(tail) in squash(body), \
        f'Figure 1 caption is truncated in the PDF: it should end with "{tail}"'
    def page_count(path):
        info = subprocess.check_output(['pdfinfo', str(path)], text=True)
        return int(next(line.split(':', 1)[1] for line in info.splitlines() if line.startswith('Pages:')))
    pages = page_count(pdf)
    # Bioinformatics Application Notes are limited to four pages; protocol detail
    # belongs in the supplement rather than in a longer manuscript.
    assert pages == 4, f'the application note is {pages} pages; the journal limit is 4'
    supplement = PAPER/'supplementary.pdf'
    record = {'built_utc':datetime.now(timezone.utc).isoformat(), 'pdf':pdf.name,
              'pages':pages, 'body_headings_verified':list(required),
              'pdf_sha256':hashlib.sha256(pdf.read_bytes()).hexdigest(),
              # The promoted runs may come from different sessions; say which.
              'run_started_utc':{m.parent.name:json.loads(m.read_text())['started_utc']
                                 for m in sorted((PAPER/'outputs/package_benchmarks').glob('*/manifest.json'))},
              'supplement':supplement.name, 'supplement_pages':page_count(supplement),
              'supplement_sha256':hashlib.sha256(supplement.read_bytes()).hexdigest(),
              'preprint':'preprint.pdf', 'preprint_pages':page_count(PAPER/'preprint.pdf'),
              'preprint_sha256':hashlib.sha256((PAPER/'preprint.pdf').read_bytes()).hexdigest(),
              'figure_md5':hashlib.md5((PAPER/'Fig/fig1_application_overview.png').read_bytes()).hexdigest(),
              'evidence_sha256':hashlib.sha256((PAPER/'outputs/verification/package_evidence.json').read_bytes()).hexdigest(),
              'visual_review':'required separately; not inferred from compilation'}
    (PAPER/'outputs/verification/PAPER_BUILD.json').write_text(json.dumps(record,indent=2)+'\n')
    print(json.dumps(record,indent=2))

if __name__ == '__main__':
    main()
