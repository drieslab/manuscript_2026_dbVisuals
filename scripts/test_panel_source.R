#!/usr/bin/env Rscript
# Extract only the source-selection helper; do not build the full figure.
expressions <- parse("scripts/generate_summary_figure.R")
helper <- Filter(function(e) is.call(e) && identical(e[[1]], as.name("<-")) &&
  identical(e[[2]], as.name("save_deckgl_hierarchical_panel")), as.list(expressions))
stopifnot(length(helper) == 1L)
panel_dir <- tempfile("panel-source-")
dir.create(panel_dir)
file.create(file.path(panel_dir, "deckgl_atera_breast.png"))
eval(helper[[1]])
message <- tryCatch({save_deckgl_hierarchical_panel(); "accepted fallback"},
                    error = conditionMessage)
stopifnot(grepl("transcript viewer capture", message, fixed = TRUE))
cat("PASS: missing transcript capture fails before image processing\n")
unlink(panel_dir, recursive = TRUE)

real_panels <- normalizePath("outputs/examples/panels")
paper_dir <- normalizePath(".")
helper_b <- Filter(function(e) is.call(e) && identical(e[[1]], as.name("<-")) &&
  identical(e[[2]], as.name("save_canvas_dashboard")), as.list(expressions))
eval(helper_b[[1]])
panel_dir <- real_panels
stopifnot(file.exists(save_canvas_dashboard()))
panel_dir <- tempfile("panel-provenance-")
dir.create(panel_dir)
for (name in c("canvas_dashboard_runtime.png", "canvas_dashboard_runtime.json")) {
  stopifnot(file.copy(file.path(real_panels, name), file.path(panel_dir, name)))
}
mf <- file.path(panel_dir, "canvas_dashboard_runtime.json")
m <- jsonlite::read_json(mf, simplifyVector = TRUE)
m$screenshotMd5 <- "invalid"
jsonlite::write_json(m, mf, auto_unbox = TRUE)
rejected <- tryCatch({save_canvas_dashboard(); FALSE}, error = function(e) TRUE)
stopifnot(rejected)
unlink(panel_dir, recursive = TRUE)
cat("PASS: real Canvas capture accepted; altered provenance rejected\n")
