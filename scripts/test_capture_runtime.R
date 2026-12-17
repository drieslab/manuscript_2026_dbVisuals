#!/usr/bin/env Rscript
# Runtime-identity gate only; actual image/browser checks run separately.
suppressPackageStartupMessages(library(magrittr))
expressions <- as.list(parse("scripts/generate_summary_figure.R"))
for (name in c("%||%", "save_deckgl_hierarchical_panel")) {
  definition <- Filter(function(e) is.call(e) && identical(e[[1]], as.name("<-")) &&
                         identical(e[[2]], as.name(name)), expressions)
  stopifnot(length(definition) == 1L)
  eval(definition[[1]])
}
paper_dir <- normalizePath(".")
original <- file.path(paper_dir, "outputs/examples/panels")
panel_dir <- tempfile("capture-runtime-"); dir.create(panel_dir)
# No image processing is needed to exercise metadata acceptance/rejection.
image_read <- function(path) path
image_trim <- function(x, ...) x
image_write <- function(x, ...) x
# Panel B is a Canvas capture identified by its application commit, which
# test_panel_source.R covers; only the R-viewer capture names a package runtime.
for (name in list.files(original, pattern = "^deckgl_atera_transcripts")) {
  stopifnot(file.copy(file.path(original, name), file.path(panel_dir, name)))
}
for (case in list(list(stem="deckgl_atera_transcripts", field="dbVisuals_version", version="0.1.0", old="0.1.0.9003", fn=save_deckgl_hierarchical_panel, error="dbVisuals capture runtime"))) {
  path <- file.path(panel_dir, paste0(case$stem, ".json"))
  m <- jsonlite::read_json(path, simplifyVector=TRUE)
  m[[case$field]] <- case$version
  jsonlite::write_json(m, path, auto_unbox=TRUE)
  stopifnot(is.character(case$fn()))
  for (value in list(case$old, NULL)) {
    m[[case$field]] <- value
    jsonlite::write_json(m, path, auto_unbox=TRUE)
    error <- tryCatch({case$fn(); "accepted stale runtime"}, error=conditionMessage)
    stopifnot(grepl(case$error, error, fixed=TRUE))
  }
}
unlink(panel_dir, recursive=TRUE)
cat("PASS: upgraded capture runtimes required; stale/missing identities rejected\n")
