#!/usr/bin/env python3
"""Check every quantitative claim in application_note_draft.tex against the data.

Every measured quantity enters the PDF through a macro in
outputs/verification/package_numbers.tex, which
scripts/package_benchmark_evidence.py derives from the promoted run set. So the
check that matters is the evidence gate itself, and this script is the entry
point that runs it with the figure checks enabled:

    python3 paper/scripts/check_paper_numbers.py

It exits non-zero when a run is incomplete, when the runs in the set do not
share one runtime identity, when a macro the manuscript uses cannot be derived,
or when the figure or its inputs do not match their recorded checksums.

What it does not cover: the manuscript still states some experimental settings
as literals rather than macros -- the 150 dpi of the static path, the 2 GB
DuckDB memory limit, the workload ranges and the SVG/raster size caps -- and
those would not fail here if the run set changed. They are checked by reading
the manifests, which is why the figure and evidence gates assert the manifest
values they depend on.

Until 2026-09-15 this file also held a literal checklist of claims from the
export-era runs (git history has it). Those claims were retired when the
manuscript switched to generated macros, and the checklist could no longer fail
usefully, so it was removed rather than left to look like a second gate.
"""
import sys

from package_benchmark_evidence import main as check_package_evidence

if __name__ == "__main__":
    sys.argv = [sys.argv[0], "--check", "--check-figure"]
    sys.exit(check_package_evidence())
