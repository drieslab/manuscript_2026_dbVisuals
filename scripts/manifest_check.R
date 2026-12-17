# Gate for benchmark results entering the manuscript (PROV-01, PROV-03).
#
# A number may only reach the paper from a result set that declares itself a
# publication candidate and still matches the checksum recorded by the run that
# produced it. A stale CSV, a hand-edited one, or one carried over from a smoke
# run stops here rather than becoming a sentence.

require_publication_candidate <- function(manifest_path, data_path) {
  if (!file.exists(manifest_path)) {
    stop("missing manifest: ", manifest_path,
         "\n  re-run the benchmark with --status=publication_candidate and copy its manifest.json",
         call. = FALSE)
  }
  m <- jsonlite::fromJSON(manifest_path, simplifyVector = TRUE)
  if (!identical(m$status, "publication_candidate")) {
    stop("refusing ", basename(data_path), ": manifest status is '", m$status,
         "', not 'publication_candidate' (", manifest_path, ")", call. = FALSE)
  }
  entry <- m$files[m$files$name == basename(data_path), , drop = FALSE]
  if (nrow(entry) != 1L) {
    stop("manifest ", manifest_path, " does not list ", basename(data_path), call. = FALSE)
  }
  actual <- unname(tools::md5sum(data_path))
  if (!identical(actual, entry$md5[[1]])) {
    stop("checksum mismatch for ", data_path,
         "\n  manifest: ", entry$md5[[1]], "\n  actual:   ", actual,
         "\n  the file changed after the run that produced it", call. = FALSE)
  }
  invisible(TRUE)
}

# Two payload CSVs are produced by generate_summary_figure.R rather than by a
# benchmark run, so nothing upstream stamps them. They were the only numbers in
# the manuscript not covered by a manifest. This writes one in the same shape
# require_publication_candidate() reads, so they are gated like everything else.
write_local_manifest <- function(manifest_path, status, data_paths, script) {
  entries <- vapply(data_paths, function(p) {
    sprintf('    {"name": "%s", "md5": "%s", "bytes": %d}',
            basename(p), unname(tools::md5sum(p)), file.info(p)$size)
  }, character(1))
  writeLines(c(
    "{",
    sprintf('  "status": "%s",', status),
    sprintf('  "script": "%s",', basename(script)),
    sprintf('  "created_utc": "%s",', format(Sys.time(), tz = "UTC", "%Y-%m-%dT%H:%M:%SZ")),
    sprintf('  "r_version": "%s",', R.version.string),
    '  "files": [',
    paste(entries, collapse = ",\n"),
    "  ]",
    "}"
  ), manifest_path)
  invisible(manifest_path)
}
