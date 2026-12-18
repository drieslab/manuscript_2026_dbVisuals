#!/usr/bin/env Rscript

suppressPackageStartupMessages({
  library(cowplot)
  library(DBI)
  library(dplyr)
  library(duckdb)
  library(ggplot2)
  library(grid)
  library(jsonlite)
  library(magick)
  library(readr)
  library(scales)
})

# cowplot sizes legends on its null device (PDF, Helvetica metrics by default),
# but ragg draws them with the system sans font. Where that font is wider, the
# legend columns come out too narrow and labels run into the next key
# (Figure 1D, Startup). Measure with ragg so the layout matches the drawing.
cowplot::set_null_device("agg")

cmd_args <- commandArgs(trailingOnly = FALSE)
file_arg <- cmd_args[startsWith(cmd_args, "--file=")]
script_dir <- if (length(file_arg) > 0L) {
  dirname(normalizePath(sub("^--file=", "", file_arg[[1]], perl = TRUE)))
} else {
  normalizePath("paper/scripts")
}

paper_dir <- normalizePath(file.path(script_dir, ".."))
fig_dir <- file.path(paper_dir, "Fig")
panel_dir <- file.path(paper_dir, "outputs/examples/panels")
dir.create(fig_dir, recursive = TRUE, showWarnings = FALSE)
dir.create(panel_dir, recursive = TRUE, showWarnings = FALSE)

theme_panel <- function(base_size = 14) {
  theme_minimal(base_size = base_size) +
    theme(
      plot.title = element_text(face = "bold", size = base_size + 1, margin = margin(b = 3)),
      plot.subtitle = element_text(size = base_size - 1, color = "grey30", margin = margin(b = 4)),
      axis.title = element_text(size = base_size - 1),
      axis.text = element_text(size = base_size - 2),
      legend.title = element_text(size = base_size - 2),
      legend.text = element_text(size = base_size - 2),
      panel.grid.minor = element_blank(),
      plot.margin = margin(6, 6, 6, 6)
    )
}

mosaic_data <- function(sample_n = 3500) {
  snapshot <- file.path(paper_dir, "outputs/examples/panel_b_points.csv")
  if (file.exists(snapshot)) return(readr::read_csv(snapshot, show_col_types = FALSE))
  con <- DBI::dbConnect(
    duckdb::duckdb(),
    dbdir = file.path(paper_dir, "outputs/examples/giottodb_vizgen_panels.duckdb"),
    read_only = TRUE
  )
  on.exit(try(DBI::dbDisconnect(con, shutdown = TRUE), silent = TRUE), add = TRUE)

  data <- DBI::dbGetQuery(
    con,
    sprintf(
      "SELECT x, y_inverted AS y, feat_ID
       FROM features
       ORDER BY hash(x, y_inverted, feat_ID) LIMIT %d",
      as.integer(sample_n)
    )
  ) %>%
    mutate(feat_ID = as.character(feat_ID))
  readr::write_csv(data, snapshot)
  data
}

`%||%` <- function(a, b) if (is.null(a)) b else a

save_canvas_dashboard <- function() {
  input <- file.path(panel_dir, "canvas_dashboard_runtime.png")
  m <- jsonlite::read_json(file.path(panel_dir, "canvas_dashboard_runtime.json"), simplifyVector = TRUE)
  stopifnot(identical(m$screenshotMd5, unname(tools::md5sum(input))),
            identical(m$inputMd5, unname(tools::md5sum(file.path(paper_dir, "outputs/examples/panel_b_points.csv")))),
            grepl("^[a-f0-9]{40}$", m$applicationCommit),
            identical(m$mode, "standalone DuckDB-WASM; no AI"),
            m$sourceRows == m$selectedRowsBefore,
            m$selectedRowsAfter > 0, m$selectedRowsAfter < m$sourceRows,
            m$observedHistogramTotal == m$selectedRowsAfter,
            m$deviceScaleFactor >= 2, m$pixels$gold > 0, m$pixels$grey > 0,
            length(m$errors) == 0L, length(m$failedResponses) == 0L, length(m$aiRequests) == 0L)
  input
}

save_deckgl_hierarchical_panel <- function() {
  # Panel C: 10x Atera WTA FFPE breast cancer preview, served from GiottoDB.
  #
  # Required source is the transcript-level interactive render produced by
  # dbVisuals' examples/06_in_situ_zoom_overlay_transcripts_interactive.R
  # (cell polygons + centroids + per-transcript dots, ROI and detail insets).
  # The figure draws a second screenshot of that same page in which the inset
  # frames are thin grey and the red ROI rectangles are retained.
  input_png <- file.path(panel_dir, "deckgl_atera_transcripts.png")
  if (!file.exists(input_png)) {
    stop("Required transcript viewer capture is missing: ", input_png)
  }
  manifest <- jsonlite::read_json(file.path(panel_dir, "deckgl_atera_transcripts.json"), simplifyVector = TRUE)
  if (!identical(manifest$dbVisuals_version, "0.1.0")) stop("dbVisuals capture runtime mismatch")
  # The publication scene must carry the measured per-cell colour scale, hide
  # the interactive controls, and be captured at 2x or more.
  stopifnot(identical(manifest$screenshot_md5, unname(tools::md5sum(input_png))),
            isTRUE(manifest$cachedArrowMatchesIPC), length(manifest$browser_errors) == 0L,
            manifest$expected$centroids > 0, manifest$expected$transcripts > 0,
            identical(manifest$expected$color_by, "log10 transcripts per cell"),
            manifest$expected$distinct_cell_colors >= 64,
            isTRUE(manifest$expected$hide_controls),
            identical(as.integer(manifest$state$controls$visible), 0L),
            manifest$device_scale_factor >= 2,
            identical(manifest$cell_summary$md5, unname(tools::md5sum(file.path(paper_dir,
              "outputs/examples/atera_cell_summary/atera_cell_transcript_summary.parquet")))))
  # The checks above cannot tell whether the picture reads correctly, which is
  # why the capture records its own visual review. A promoted build must not
  # ship a panel whose manifest still says that review has not happened.
  review <- if (is.null(manifest$visual_review)) "" else as.character(manifest$visual_review)
  if (!nzchar(review) || review %in% c("pending", "missing", "none")) {
    unreviewed <- paste0("panel C manifest records visual_review = '", review, "'.\n",
                         "  Look at ", input_png, " and record the outcome in ",
                         file.path(panel_dir, "deckgl_atera_transcripts.json"),
                         " before building the figure.")
    # Local layout iteration may need a figure while the panel is being
    # recaptured; rebuild_package_paper.py clears this variable so that a
    # promoted build can never inherit it from the environment.
    if (identical(Sys.getenv("PAPER_FIGURE_ALLOW_UNREVIEWED"), "1")) {
      warning("PAPER_FIGURE_ALLOW_UNREVIEWED=1, building anyway. ", unreviewed, call. = FALSE)
    } else {
      stop(unreviewed)
    }
  }
  message("panel C source: ", basename(input_png), " (visual review: ", review, ")")
  clean <- file.path(panel_dir, manifest$clean$file %||% "")
  clean_review <- manifest$clean_visual_review %||% ""
  # Panel C draws the grey-restyled screenshot of the same page: it must be the
  # recorded image and have the reviewed capture's exact size, or the recorded
  # deck positions no longer describe it.
  stopifnot(file.exists(clean), identical(manifest$clean$md5, unname(tools::md5sum(clean))),
            identical(dim(png::readPNG(clean))[1:2], dim(png::readPNG(input_png))[1:2]))
  if (!nzchar(clean_review) || identical(clean_review, "pending")) {
    if (identical(Sys.getenv("PAPER_FIGURE_ALLOW_UNREVIEWED"), "1")) {
      warning("panel C grey-restyled screenshot is not yet visually reviewed", call. = FALSE)
    } else {
      stop("panel C manifest records clean_visual_review = '", clean_review, "'; look at the image first")
    }
  }
  clean
}

trimmed_image_plot <- function(path, fuzz = 4, resize = NULL, label = NULL, label_x = 0.03, label_y = 0.96) {
  img <- image_read(path) %>%
    image_trim(fuzz = fuzz)
  if (!is.null(resize)) {
    img <- image_resize(img, resize)
  }

  tmp_path <- tempfile(fileext = tools::file_ext(path) |> paste0("."))
  image_write(img, tmp_path)

  p <- ggdraw() +
    draw_image(tmp_path, x = 0.02, y = 0.02, width = 0.96, height = 0.96)

  if (!is.null(label)) {
    p <- p + draw_label(
      label,
      x = label_x,
      y = label_y,
      hjust = 0,
      vjust = 1,
      size = 8,
      fontface = "bold"
    )
  }

  p
}

summarise_fps <- function(raw_path) {
  fps_raw <- readr::read_csv(raw_path, show_col_types = FALSE) %>%
    filter(ok)

  fps_col <- if ("mean_fps" %in% names(fps_raw)) "mean_fps" else "median_fps"

  fps_raw %>%
    mutate(fps = .data[[fps_col]]) %>%
    group_by(method, n_points) %>%
    summarise(
      n = dplyr::n(),
      mean_fps = mean(fps, na.rm = TRUE),
      sd_fps = sd(fps, na.rm = TRUE),
      ci_lo = mean_fps - qt(0.975, df = pmax(1, n - 1)) * sd_fps / sqrt(n),
      ci_hi = mean_fps + qt(0.975, df = pmax(1, n - 1)) * sd_fps / sqrt(n),
      .groups = "drop"
    )
}

make_benchmark_plot <- function(paths, measure, method_map, y_label, x_ticks, y_ticks) {
  labels <- unname(method_map)
  color_map <- c("ggplot2 PNG" = "#D55E00", "plotly WebGL" = "#8C6D31", "vitessceR (startup only)" = "#CC79A7",
                 "rDeckgl (JSON rows)" = "#0072B2", "rDeckgl (Arrow file)" = "#0072B2",
                 "dbVisuals (R widget)" = "#009E73")
  linetypes <- setNames(ifelse(labels == "rDeckgl (JSON rows)", "22", "solid"), labels)
  plot_df <- bind_rows(lapply(paths, readr::read_csv, show_col_types = FALSE)) %>%
    filter(ok, method %in% names(method_map)) %>%
    mutate(label = factor(method_map[method], levels = labels), value = {{ measure }}) %>%
    group_by(label, n_points) %>%
    summarise(mid = median(value), lo = quantile(value, .25), hi = quantile(value, .75),
              .groups = "drop")

  ggplot(plot_df, aes(n_points, mid, color = label, fill = label)) +
    geom_ribbon(aes(ymin = lo, ymax = hi), alpha = 0.3, linewidth = 0, show.legend = FALSE) +
    geom_line(aes(linetype = label), linewidth = 0.6) +
    geom_point(size = 1.9, show.legend = FALSE) +
    scale_x_log10(breaks = x_ticks,
                  labels = label_number(scale_cut = cut_short_scale())) +
    # Without a little extra room the lowest marker is cut flat by the panel floor.
    scale_y_log10(breaks = y_ticks, labels = label_number(), expand = expansion(mult = 0.075)) +
    scale_color_manual(values = color_map, drop = FALSE) +
    scale_fill_manual(values = color_map, drop = FALSE) +
    # Same name and labels as the colour scale, so the two merge into one key
    # that shows the dashed series as dashed.
    scale_linetype_manual(values = linetypes, drop = FALSE) +
    labs(
      x = "Number of points",
      y = y_label,
      color = NULL,
      linetype = NULL
    ) +
    guides(color = guide_legend(nrow = 1), linetype = guide_legend(nrow = 1)) +
    theme_panel() +
    theme(legend.position = "none", legend.text = element_text(size = 10.5),
          legend.key.width = unit(16, "pt"), legend.key.spacing.x = unit(6, "pt"))
}

# Supplementary Figure S1: peak physical memory of each workflow's R process
# (kernel high-water mark) and of the browser (sampled maximum), medians over
# replicates. Runs stopped by a guard are crosses at the R footprint reached.
# No fitted extrapolation is drawn.
make_memory_supplement_plot <- function(raw_path) {
  labels <- c(ggplot2 = "ggplot2 PNG", plotly_webgl = "plotly WebGL", rdeckgl_json = "rDeckgl (JSON rows)",
              rdeckgl_arrow_file = "rDeckgl (Arrow file)", dbvisuals_arrow_file = "dbVisuals R viewer",
              rmosaic_native = "rMosaic (R DuckDB)")
  colours <- c("ggplot2 PNG" = "#D55E00", "plotly WebGL" = "#8C6D31", "rDeckgl (JSON rows)" = "#0072B2",
               "rDeckgl (Arrow file)" = "#0072B2", "dbVisuals R viewer" = "#009E73", "rMosaic (R DuckDB)" = "#56B4E9")
  raw <- readr::read_csv(raw_path, show_col_types = FALSE) %>%
    filter(method %in% names(labels)) %>%
    mutate(label = factor(unname(labels[method]), levels = unname(labels)))
  if (!"r_peak_hwm_bytes" %in% names(raw)) raw$r_peak_hwm_bytes <- NA_real_
  medians <- raw %>% filter(ok) %>%
    group_by(label, n_points) %>%
    summarise(r = median(dplyr::coalesce(r_peak_hwm_bytes, r_peak_bytes)),
              browser = median(browser_peak_bytes), .groups = "drop")
  completed <- dplyr::bind_rows(
      dplyr::transmute(medians, label, n_points, process = "R process", peak = r),
      dplyr::transmute(medians, label, n_points, process = "Browser", peak = browser)) %>%
    filter(peak > 0) %>%
    mutate(process = factor(process, levels = c("R process", "Browser")))
  stopped <- raw %>% filter(!ok) %>%
    group_by(label, n_points) %>%
    summarise(peak = median(r_peak_bytes), .groups = "drop") %>%
    mutate(process = factor("R process", levels = c("R process", "Browser")))
  ggplot(completed, aes(n_points, peak / 1e9, colour = label)) +
    geom_line(aes(linetype = label), linewidth = 0.7) +
    geom_point(size = 1.7, show.legend = FALSE) +
    geom_point(data = stopped, shape = 4, size = 2.8, stroke = 1.1, show.legend = FALSE) +
    facet_wrap(~process, nrow = 1) +
    scale_x_log10(breaks = sort(unique(raw$n_points)), labels = label_number(scale_cut = cut_short_scale())) +
    scale_y_log10(labels = label_number(accuracy = 0.1), breaks = c(0.1, 0.3, 1, 3, 10)) +
    scale_colour_manual(values = colours) +
    scale_linetype_manual(values = c("ggplot2 PNG" = "solid", "plotly WebGL" = "solid", "rDeckgl (JSON rows)" = "22",
                                     "rDeckgl (Arrow file)" = "solid", "dbVisuals R viewer" = "solid",
                                     "rMosaic (R DuckDB)" = "solid")) +
    labs(x = "Number of points", y = "Peak GB (log)", colour = NULL, linetype = NULL) +
    guides(colour = guide_legend(nrow = 2, byrow = TRUE)) +
    theme_panel() +
    theme(legend.position = "bottom", strip.text = element_text(face = "bold", size = 13))
}

make_fps_plot <- function(summary_df, method_map, color_map, title, subtitle) {
  plot_df <- summary_df %>%
    filter(method %in% names(method_map)) %>%
    mutate(
      label = recode(method, !!!method_map),
      label = factor(label, levels = unname(unlist(method_map)))
    )

  max_points <- max(plot_df$n_points, na.rm = TRUE)
  y_max <- max(c(65, plot_df$mean_fps), na.rm = TRUE) * 1.05

  ggplot(plot_df, aes(n_points, mean_fps, color = label, fill = label)) +
    geom_ribbon(
      aes(ymin = pmax(0, ci_lo), ymax = ci_hi),
      alpha = 0.22,
      linewidth = 0,
      show.legend = FALSE
    ) +
    geom_hline(yintercept = 10, color = "grey55", linewidth = 0.5, linetype = "22") +
    geom_line(linewidth = 0.85) +
    geom_point(size = 1.9, show.legend = FALSE) +
    annotate(
      "text",
      x = min(plot_df$n_points, na.rm = TRUE),
      y = 9.2,
      label = "10 FPS",
      hjust = 0,
      vjust = 1,
      size = 2.5,
      color = "grey35"
    ) +
    scale_x_log10(
      labels = label_number(scale_cut = cut_short_scale()),
      limits = c(min(plot_df$n_points, na.rm = TRUE), max_points)
    ) +
    scale_y_continuous(limits = c(0, y_max), breaks = scales::pretty_breaks(n = 6)) +
    scale_color_manual(values = color_map, drop = FALSE) +
    scale_fill_manual(values = color_map, drop = FALSE) +
    labs(
      title = title,
      subtitle = subtitle,
      x = "Number of points",
      y = "Mean FPS during forced pan/zoom",
      color = NULL
    ) +
    theme_panel() +
    theme(
      legend.position = "bottom",
      legend.box.spacing = unit(0, "pt")
    )
}

evidence_status <- system2("python3", c(shQuote(file.path(script_dir, "package_benchmark_evidence.py")), "--check"))
if (evidence_status != 0L) stop("Package evidence validation failed")
canvas_png <- save_canvas_dashboard()
deckgl_hierarchical_png <- save_deckgl_hierarchical_panel()

panel_a_png <- file.path(fig_dir, "panelA_architecture.png")
panel_b <- tempfile(fileext = ".png")
panel_c <- tempfile(fileext = ".png")
panel_d <- tempfile(fileext = ".png")

# Panel B pairs the recorded Canvas capture with a schematic of its workflow.
image <- image_read(canvas_png)
info <- image_info(image)
ink <- "#182638"
muted <- "#526477"
blue <- "#2463A4"

# ragg draws the same on every platform; base png(type = "cairo") needs X11
# libraries that a stock macOS R does not have.
ragg::agg_png(panel_b, width = 12, height = 4.2, units = "in", res = 300, background = "white")
grid.newpage()
box <- function(x, y, w, h, fill = "#F5F8FC", border = "#D7E0EA", dashed = FALSE) {
  grid.roundrect(x, y, w, h, just = c("left", "bottom"),
    r = unit(0.08, "in"), gp = gpar(fill = fill, col = border,
    lwd = 1, lty = if (dashed) "dashed" else "solid"))
}
text <- function(label, x, y, size = 13, color = ink, bold = FALSE, just = "left") {
  grid.text(label, x, y, just = just,
    gp = gpar(fontsize = size, col = color, fontface = if (bold) "bold" else "plain", lineheight = 1.2))
}
heading <- function(number, title, x, y) {
  grid.circle(x + 0.01, y, r = unit(0.12, "in"), gp = gpar(fill = blue, col = NA))
  text(number, x + 0.01, y, 11, "white", TRUE, "centre")
  text(title, x + 0.032, y, 15, bold = TRUE)
}

text("B", 0.015, 0.951, 15, bold = TRUE)

image_width <- 0.650
image_height <- image_width * 12 / (info$width / info$height) / 4.2
grid.raster(as.raster(image), x = 0.025, y = 0.035, width = image_width,
  height = image_height, just = c("left", "bottom"), interpolate = TRUE)

box(0.727, 0.650, 0.248, 0.230)
heading("1", "Import data", 0.742, 0.842)
box(0.742, 0.743, 0.218, 0.065, "white", "#92ABC5", TRUE)
text("Drag & drop", 0.851, 0.7755, 14, blue, TRUE, "centre")
text("DuckDB / Parquet / Arrow", 0.851, 0.712, 11, muted, just = "centre")
text("CSV / TSV / JSON", 0.851, 0.668, 11, muted, just = "centre")

box(0.727, 0.260, 0.248, 0.370)
heading("2", "Add views", 0.742, 0.598)
text("deck.gl + Mosaic", 0.851, 0.545, 11.5, muted, just = "centre")
choices <- c("Spatial Map", "Table", "Histogram", "Count Plot",
             "Line Chart", "Heatmap", "Bubble Chart", "Custom...")
for (i in seq_along(choices)) {
  x <- 0.742 + ((i - 1) %% 2) * 0.114
  y <- 0.470 - ((i - 1) %/% 2) * 0.068
  box(x, y, 0.104, 0.047, "white")
  text(choices[i], x + 0.052, y + 0.0235, 12, just = "centre")
}

box(0.727, 0.068, 0.248, 0.184)
heading("3", "Link views", 0.742, 0.212)
box(0.745, 0.098, 0.079, 0.074, "white")
grid.rect(0.786, 0.139, width = 0.037, height = 0.044,
          gp = gpar(fill = NA, col = "#09B8E5", lwd = 1.4))
grid.points(c(0.756, 0.770, 0.780, 0.792, 0.801, 0.813),
            c(0.111, 0.130, 0.151, 0.125, 0.144, 0.158), pch = 16,
            default.units = "npc", size = unit(0.06, "in"),
            gp = gpar(col = c(muted, rep("#F5C52F", 4), muted)))
grid.lines(c(0.835, 0.867), c(0.135, 0.135),
  arrow = arrow(ends = "both", type = "closed", length = unit(0.055, "in")),
  gp = gpar(col = blue, fill = blue, lwd = 1.5))
box(0.878, 0.098, 0.079, 0.074, "white")
for (i in 1:4) {
  x <- 0.887 + (i - 1) * 0.017
  grid.rect(x, 0.105, 0.012, c(0.038, 0.054, 0.045, 0.028)[i],
    just = c("left", "bottom"), gp = gpar(fill = "#D7E0EA", col = NA))
  grid.rect(x, 0.105, 0.012, c(0.010, 0.035, 0.021, 0.006)[i],
    just = c("left", "bottom"), gp = gpar(fill = "#2864D7", col = NA))
}
dev.off()

scene <- image_read(deckgl_hierarchical_png)

# Use the recorded deck bounds to crop three views from the same capture.
capture <- jsonlite::read_json(file.path(panel_dir, "deckgl_atera_transcripts.json"), simplifyVector = TRUE)
deck <- capture$state$decks$box
left <- deck$x - deck$x[1]
top <- deck$y - deck$y[1]
# The same rule the viewer example applies to the same summary: a viridis ramp
# over log10 transcripts per cell, clipped at the 2nd and 98th percentiles.
con <- dbConnect(duckdb())
cell_counts <- dbGetQuery(con, sprintf("SELECT n_transcripts FROM read_parquet('%s') WHERE n_transcripts > 0",
  file.path(paper_dir, "outputs/examples/atera_cell_summary/atera_cell_transcript_summary.parquet")))[[1]]
dbDisconnect(con, shutdown = TRUE)
fill_range <- stats::quantile(log10(cell_counts), c(0.02, 0.98), names = FALSE)

inch <- function(x) unit(x, "in")
ragg::agg_png(panel_c, width = 12, height = 3.8167, units = "in", res = 300, background = "white")
grid.newpage()
grid.text("C", x = 0.015, y = unit(1, "npc") - inch(0.06), just = c("left", "top"), gp = gpar(fontsize = 15, fontface = "bold"))
view <- function(label, x, width, height, x0, y0, pixels) {
  crop <- round(c(pixels, pixels * height / width, x0, y0) * capture$device_scale_factor)
  tile <- image_crop(scene, geometry_area(crop[1], crop[2], crop[3], crop[4]), repage = TRUE)
  grid.text(label, inch(x), inch(3.57), gp = gpar(fontsize = 14, fontface = "bold", col = muted))
  grid.raster(as.raster(tile), inch(x), inch(3.4), inch(width), inch(height), just = c("centre", "top"))
  grid.rect(inch(x), inch(3.4), inch(width), inch(height), just = c("centre", "top"),
            gp = gpar(fill = NA, col = "#9FAAB5"))
}
view("Tissue", 2.475, 4.35, 3.34, 46, 222, left[2] - 50)
view("Region", 6.825, 4.05, 3.34, left[2], top[2] + 72, deck$width[2])
view("Detail", 10.35, 2.7, 2.7, left[3], top[3], deck$width[3])
# Join each red square's right corners to the next crop's left corners, in inches.
connect <- function(x, y, next_x, next_bottom) {
  grid.segments(inch(x), inch(y), inch(next_x), inch(c(3.4, next_bottom)),
                gp = gpar(col = "#DC1C1C", lwd = 1))
}
connect(3.155, c(1.73, 1.67), 4.8, 0.06)
connect(6.99, c(2.24, 0.975), 9, 0.7)
grid.text("Transcripts per cell (log\u2081\u2080)", inch(10.35), inch(0.55), gp = gpar(fontsize = 12, col = muted))
grid.raster(matrix(grDevices::hcl.colors(256, "viridis"), nrow = 1), inch(10.35), inch(0.34),
            inch(2.7), inch(0.13), interpolate = FALSE)
grid.text(sprintf(c("\u2264 %.2f", "\u2265 %.2f"), fill_range), inch(c(9.26, 11.44)), inch(0.13),
          gp = gpar(fontsize = 11, col = muted))
dev.off()

source(file.path(script_dir, "manifest_check.R"))

point_dirs <- c("points", "points_5m")
if (file.exists(file.path(paper_dir, "outputs/package_benchmarks/points_large/manifest.json"))) {
  point_dirs <- c(point_dirs, "points_large")
}
point_runs <- file.path(paper_dir, "outputs/package_benchmarks", point_dirs, "figures_raw.csv")
point_manifests <- file.path(paper_dir, "outputs/package_benchmarks", point_dirs, "manifest.json")
for (i in seq_along(point_runs)) {
  require_publication_candidate(point_manifests[[i]], point_runs[[i]])
}
startup_map <- c(
  ggplot2 = "ggplot2 PNG",
  plotly_webgl = "plotly WebGL",
  vitessce = "vitessceR (startup only)",
  rdeckgl = "rDeckgl (JSON rows)",
  rdeckgl_arrow = "rDeckgl (Arrow file)",
  dbvisuals = "dbVisuals (R widget)"
)
panel_startup <- make_benchmark_plot(point_runs, total_ms / 1000, startup_map,
                                     "Startup time (s)", c(1e3, 1e4, 1e5, 1e6, 5e6, 2e7), c(0.1, 1, 10, 50))

memory_run <- file.path(paper_dir, "outputs/package_benchmarks/memory/memory_raw.csv")
memory_manifest <- jsonlite::read_json(file.path(dirname(memory_run), "manifest.json"), simplifyVector = TRUE)
require_publication_candidate(file.path(dirname(memory_run), "manifest.json"), memory_run)
stopifnot(identical(as.numeric(memory_manifest$hardware$memory_bytes), 16 * 1024^3))
# group_peak_bytes is the largest simultaneous sample, not a sum of separate peaks.
memory_map <- c(ggplot2 = "ggplot2 PNG", plotly_webgl = "plotly WebGL",
                rdeckgl_json = "rDeckgl (JSON rows)", rdeckgl_arrow_file = "rDeckgl (Arrow file)",
                dbvisuals_arrow_file = "dbVisuals (R widget)")
panel_memory <- make_benchmark_plot(memory_run, group_peak_bytes / 1e9, memory_map,
                                    "Total peak memory (GB)", c(1, 2, 5, 10, 20) * 1e6, c(0.5, 1, 2, 4, 8))
ggsave(file.path(fig_dir, "figS1_memory.png"), make_memory_supplement_plot(memory_run),
       width = 10, height = 4.6, dpi = 300, bg = "white")

legend <- get_legend(panel_startup + theme(legend.position = "bottom"))
benchmarks <- ggdraw() +
  draw_plot(plot_grid(panel_startup, panel_memory, nrow = 1),
            x = 0.015, y = 0.12, width = 0.97, height = 0.81) +
  draw_plot(legend, height = 0.12) +
  draw_label("D", x = 0.015, y = 0.99, hjust = 0, vjust = 1, size = 15, fontface = "bold")
ggsave(panel_d, benchmarks, width = 12, height = 4, dpi = 300, bg = "white")
out_path <- file.path(fig_dir, "fig1_application_overview.png")
image_write(image_append(image_read(c(panel_a_png, panel_b, panel_c, panel_d)), stack = TRUE), out_path)

cat("Saved ", out_path, "\n", sep = "")
inputs <- c(point_runs, memory_run,
  file.path(paper_dir, "outputs/examples/panel_b_points.csv"),
  file.path(paper_dir, "outputs/examples/atera_cell_summary/atera_cell_transcript_summary.parquet"),
  deckgl_hierarchical_png,
  file.path(panel_dir, c("deckgl_atera_transcripts.png", "deckgl_atera_transcripts.json",
                        "canvas_dashboard_runtime.png", "canvas_dashboard_runtime.json")),
  file.path(script_dir, c("capture_canvas_dashboard.mjs", "build_panel_a.R")), panel_a_png)
jsonlite::write_json(list(figure_md5 = unname(tools::md5sum(out_path)),
  source_md5 = unname(tools::md5sum(file.path(script_dir, "generate_summary_figure.R"))),
  inputs = as.list(setNames(unname(tools::md5sum(inputs)), substring(inputs, nchar(paper_dir) + 2L)))),
  file.path(fig_dir, "fig1_manifest.json"), pretty = TRUE, auto_unbox = TRUE)
