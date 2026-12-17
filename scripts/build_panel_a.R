#!/usr/bin/env Rscript

# Builds Figure 1A: the dbVisuals architecture panel.
#
# Layout follows the left-to-right dataflow sketch from E.C.R. (2026-08):
#   Input data  ->  dbVisuals  ->  Visualizations
# Logo tiles come from Fig/assets/; updated vector originals are in assets/src/.
#
#   Rscript paper/scripts/build_panel_a.R [--include-llm]
#
# --include-llm adds the agent-assisted authoring row to the dbVisuals box. It
# is OFF by default: per the 2026-08-20 project meeting the Application Note
# describes the current released workspace, and agent-assisted chart authoring
# is future work.

suppressPackageStartupMessages({
  library(cowplot)
  library(ggplot2)
  library(grid)
  library(magick)
})

args <- commandArgs(trailingOnly = TRUE)
include_llm <- "--include-llm" %in% args

cmd_args <- commandArgs(trailingOnly = FALSE)
file_arg <- cmd_args[startsWith(cmd_args, "--file=")]
script_dir <- if (length(file_arg) > 0L) {
  dirname(normalizePath(sub("^--file=", "", file_arg[[1]], perl = TRUE)))
} else {
  normalizePath("paper/scripts")
}
paper_dir <- normalizePath(file.path(script_dir, ".."))
fig_dir <- file.path(paper_dir, "Fig")
asset_dir <- file.path(fig_dir, "assets")

for (name in c("dbverse", "parquet")) {
  image <- image_read(file.path(asset_dir, "src", paste0(name, "-logo.svg")), density = 300)
  image_write(image_resize(image_trim(image_transparent(image, "white")), "1200x1200"),
              file.path(asset_dir, paste0("logo_", name, ".png")), format = "png")
}

logo <- function(name) {
  path <- file.path(asset_dir, sprintf("logo_%s.png", name))
  if (!file.exists(path)) {
    stop("missing logo tile: ", path, "\nRun scripts/extract_panel_a_logos.R first.")
  }
  path
}

# ---------------------------------------------------------------- style ----

ink <- "#1F2430"
muted <- "#5B6472"
group_line <- c(input = "#2F5D8A", app = "#8A5A2F", viz = "#3E6B4A")
group_fill <- c(input = "#F2F7FC", app = "#FDF6EF", viz = "#F2F8F3")

round_box <- function(x, y, width, height, col, fill, lwd = 2.4) {
  draw_grob(roundrectGrob(
    x = x, y = y, width = width, height = height,
    just = c("left", "bottom"),
    r = unit(0.035, "snpc"),
    gp = gpar(col = col, fill = fill, lwd = lwd)
  ))
}

flow_arrow <- function(x0, x1, y = 0.5) {
  draw_grob(linesGrob(
    x = unit(c(x0, x1), "npc"), y = unit(c(y, y), "npc"),
    arrow = arrow(type = "closed", length = unit(0.055, "npc"), angle = 22),
    gp = gpar(col = ink, lwd = 5, fill = ink, lineend = "butt")
  ))
}

# Draw a logo centred at (cx, cy) inside a (bw, bh) npc box. grid::rasterGrob
# letterboxes the raster inside its viewport, so the tile's aspect ratio is
# preserved and only the box needs to be specified.
place_logo <- function(name, cx, cy, bw, bh, image = logo(name)) {
  draw_image(
    image,
    x = cx - bw / 2, y = cy - bh / 2, width = bw, height = bh
  )
}

# The rDeckgl tile's chip icon has "CPU" printed inside it, beside the tile's
# "GPU" label; blank the chip's interior with the tile fill, as on rMosaic's.
rdeckgl_tile <- image_composite(image_read(logo("rdeckgl_hex")),
                                image_blank(28, 14, "#FAE1B5"), offset = "+59+162")

# ---------------------------------------------------------------- canvas ---

canvas_w <- 13.0
canvas_h <- 4.6
canvas_aspect <- canvas_h / canvas_w

p <- ggdraw() +
  draw_grob(rectGrob(gp = gpar(col = NA, fill = "white")))

# --- group 1: input data ---------------------------------------------------
p <- p +
  round_box(0.005, 0.045, 0.300, 0.910, group_line[["input"]], group_fill[["input"]]) +
  draw_label("Input data", x = 0.155, y = 0.905, size = 19, fontface = "bold", colour = ink) +
  place_logo("giottodb", cx = 0.085, cy = 0.605, bw = 0.110, bh = 0.340) +
  place_logo("dbverse",  cx = 0.230, cy = 0.635, bw = 0.125, bh = 0.250) +
  draw_label("dbverse", x = 0.230, y = 0.480, size = 13, fontface = "bold", colour = ink) +
  place_logo("arrow",    cx = 0.060, cy = 0.245, bw = 0.078, bh = 0.260) +
  place_logo("parquet",  cx = 0.155, cy = 0.245, bw = 0.078, bh = 0.260) +
  place_logo("geoarrow", cx = 0.250, cy = 0.245, bw = 0.078, bh = 0.260)

# --- group 2: dbVisuals ----------------------------------------------------
# Two ways in, each with its own caption directly beneath it: the
# React/SQLRooms browser workspace (no code), or an ordinary R session (code).
p <- p +
  round_box(0.355, 0.045, 0.255, 0.910, group_line[["app"]], group_fill[["app"]]) +
  draw_label("dbVisuals", x = 0.4825, y = 0.895, size = 19, fontface = "bold.italic", colour = ink) +
  place_logo("react",    cx = 0.408,  cy = 0.680, bw = 0.055, bh = 0.170) +
  place_logo("sqlrooms", cx = 0.517,  cy = 0.680, bw = 0.150, bh = 0.150) +
  draw_label("No-code visualization creation", x = 0.4825, y = 0.520, size = 12.5, colour = muted) +
  place_logo("rstudio",  cx = 0.4825, cy = 0.320, bw = 0.185, bh = 0.150) +
  draw_label("Code-based creation in R", x = 0.4825, y = 0.155, size = 12.5, colour = muted)

if (include_llm) {
  p <- p + draw_label(
    "agent-assisted chart authoring",
    x = 0.4825, y = 0.075, size = 12, colour = muted
  )
}

# --- group 3: visualizations ----------------------------------------------
p <- p +
  round_box(0.660, 0.045, 0.335, 0.910, group_line[["viz"]], group_fill[["viz"]]) +
  draw_label("Visualizations", x = 0.8275, y = 0.905, size = 19, fontface = "bold", colour = ink) +
  place_logo("mosaic", cx = 0.752, cy = 0.735, bw = 0.120, bh = 0.150) +
  draw_label("+", x = 0.8275, y = 0.735, size = 22, fontface = "bold", colour = ink) +
  place_logo("deckgl", cx = 0.903, cy = 0.735, bw = 0.120, bh = 0.150) +
  draw_grob(linesGrob(
    x = unit(c(0.690, 0.965), "npc"), y = unit(c(0.612, 0.612), "npc"),
    gp = gpar(col = group_line[["viz"]], lwd = 1.4, lty = "22")
  )) +
  # The hexes are standalone CRAN packages that dbVisuals builds on.
  draw_label("Companion CRAN packages", x = 0.8275, y = 0.535, size = 13.5, fontface = "bold", colour = ink) +
  place_logo("rmosaic_hex", cx = 0.755, cy = 0.285, bw = 0.120, bh = 0.375) +
  place_logo("rdeckgl_hex", cx = 0.900, cy = 0.285, bw = 0.120, bh = 0.375, image = rdeckgl_tile)

# --- flow arrows -----------------------------------------------------------
p <- p +
  flow_arrow(0.312, 0.348) +
  flow_arrow(0.617, 0.653)

out_path <- file.path(fig_dir, "panelA_architecture.png")
panel <- ggdraw() + draw_plot(p, x = 0, y = 0, width = 1, height = 0.94) +
  draw_label("A", x = 0.015, y = 0.99, hjust = 0, vjust = 1, size = 15, fontface = "bold")
ggsave(out_path, panel, width = 12, height = 3.2, dpi = 300, bg = "white")
cat("Saved ", out_path, if (include_llm) "  (with LLM row)" else "", "\n", sep = "")
