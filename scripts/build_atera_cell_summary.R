#!/usr/bin/env Rscript
# Per-cell transcript summary for the Figure 1C colour scale, computed once from
# the public 10x Atera transcript parquet with the same filters the in-situ
# example applies (qv >= 20, is_gene, assigned to a cell). Output is a small
# parquet keyed by cell_id plus a JSON provenance record; no simulation.
suppressPackageStartupMessages({library(DBI); library(duckdb)})
args <- commandArgs(TRUE)
transcripts <- if (length(args) >= 1L) args[[1]] else Sys.getenv("DBLENS_TRANSCRIPT_FILE")
out_dir <- if (length(args) >= 2L) args[[2]] else "outputs/examples/atera_cell_summary"
stopifnot(file.exists(transcripts))
dir.create(out_dir, recursive = TRUE, showWarnings = FALSE)
con <- dbConnect(duckdb())
dbExecute(con, "SET memory_limit='4GB'"); dbExecute(con, "SET threads=6")
dbExecute(con, sprintf("SET temp_directory='%s'", file.path(normalizePath(out_dir), "tmp")))
t0 <- Sys.time()
sql <- sprintf(
  "COPY (
     SELECT cell_id,
            COUNT(*)                          AS n_transcripts,
            approx_count_distinct(feature_name) AS n_genes_approx,
            SUM(CASE WHEN overlaps_nucleus = 1 THEN 1 ELSE 0 END) AS n_nuclear
     FROM read_parquet(%s)
     WHERE cell_id IS NOT NULL AND cell_id <> 'UNASSIGNED'
       AND qv >= 20 AND is_gene
     GROUP BY cell_id
   ) TO %s (FORMAT PARQUET)",
  dbQuoteString(con, normalizePath(transcripts)),
  dbQuoteString(con, file.path(normalizePath(out_dir), "atera_cell_transcript_summary.parquet")))
dbExecute(con, sql)
elapsed <- as.numeric(difftime(Sys.time(), t0, units = "secs"))
out <- file.path(out_dir, "atera_cell_transcript_summary.parquet")
stats <- dbGetQuery(con, sprintf(
  "SELECT COUNT(*) AS cells, SUM(n_transcripts) AS transcripts, MIN(n_transcripts) AS min_n,
          MEDIAN(n_transcripts) AS median_n, MAX(n_transcripts) AS max_n FROM read_parquet(%s)",
  dbQuoteString(con, normalizePath(out))))
print(stats)
jsonlite::write_json(list(
  source = normalizePath(transcripts), source_bytes = file.size(transcripts),
  source_mtime = format(file.info(transcripts)$mtime, "%Y-%m-%dT%H:%M:%S%z"),
  filters = "cell_id IS NOT NULL AND cell_id <> 'UNASSIGNED' AND qv >= 20 AND is_gene",
  duckdb_version = as.character(packageVersion("duckdb")), elapsed_s = elapsed,
  output = basename(out), output_md5 = unname(tools::md5sum(out)),
  cells = stats$cells, transcripts = stats$transcripts,
  n_transcripts_min = stats$min_n, n_transcripts_median = stats$median_n, n_transcripts_max = stats$max_n,
  created_utc = format(Sys.time(), tz = "UTC", "%Y-%m-%dT%H:%M:%SZ")),
  file.path(out_dir, "atera_cell_transcript_summary.json"), auto_unbox = TRUE, pretty = TRUE, digits = NA)
unlink(file.path(out_dir, "tmp"), recursive = TRUE)
cat(sprintf("DONE %.1fs -> %s\n", elapsed, out))
