#!/usr/bin/env Rscript

# Produces the logo tiles used by Figure 1A into Fig/assets/, so that panel A
# can be rebuilt from a script instead of shipping one flat raster. Run once;
# the tiles are committed and consumed by scripts/build_panel_a.R.
#
#   Rscript paper/scripts/extract_panel_a_logos.R
#
# Most tiles are cut out of the original hand-composed `package_design.png`.
# Three come from elsewhere because the composed diagram is unusable for them:
#   * GiottoDB  - its hexagon is clipped at the left edge in package_design.png,
#                 so the upstream package logo is used instead.
#   * R / RStudio, React - not present in the original diagram at all.
#                 The RStudio wordmark source lives in Fig/assets/src/.

suppressPackageStartupMessages(library(magick))

cmd_args <- commandArgs(trailingOnly = FALSE)
file_arg <- cmd_args[startsWith(cmd_args, "--file=")]
script_dir <- if (length(file_arg) > 0L) {
  dirname(normalizePath(sub("^--file=", "", file_arg[[1]], perl = TRUE)))
} else {
  normalizePath("paper/scripts")
}
paper_dir <- normalizePath(file.path(script_dir, ".."))
asset_dir <- file.path(paper_dir, "Fig", "assets")
dir.create(asset_dir, recursive = TRUE, showWarnings = FALSE)

source_png <- file.path(paper_dir, "package_design.png")
stopifnot(file.exists(source_png))
src <- image_read(source_png)

# Pixel boxes into the 1693 x 929 source. Kept explicit so a reviewer can check
# each tile against the original image.
boxes <- list(
  mosaic      = c(x = 20,   y = 325, w = 252, h = 74),
  deckgl      = c(x = 15,   y = 495, w = 262, h = 84),
  rmosaic_hex = c(x = 400,  y = 196, w = 225, h = 274),
  rdeckgl_hex = c(x = 400,  y = 487, w = 225, h = 285),
  arrow       = c(x = 746,  y = 202, w = 140, h = 196),
  geoarrow    = c(x = 746,  y = 502, w = 140, h = 206),
  sqlrooms    = c(x = 998,  y = 396, w = 280, h = 88),
  dbverse     = c(x = 1432, y = 488, w = 184, h = 198)
)

crop_tile <- function(box) {
  geom <- sprintf("%dx%d+%d+%d", box[["w"]], box[["h"]], box[["x"]], box[["y"]])
  tile <- image_crop(src, geom)
  info <- image_info(tile)
  # The source panels sit on tinted backgrounds (grey / pale blue / pale pink).
  # Flood-fill the tint away from each corner rather than globally keying the
  # colour out, so white areas *inside* a logo (e.g. the GeoArrow disc) survive.
  corners <- sprintf(
    "+%d+%d",
    c(1L, info$width - 2L, 1L, info$width - 2L),
    c(1L, 1L, info$height - 2L, info$height - 2L)
  )
  for (pt in corners) {
    tile <- image_fill(tile, color = "transparent", point = pt, fuzz = 18)
  }
  image_trim(tile, fuzz = 2)
}

for (nm in names(boxes)) {
  out <- file.path(asset_dir, paste0("logo_", nm, ".png"))
  tile <- crop_tile(boxes[[nm]])
  image_write(tile, out)
  info <- image_info(tile)
  cat(sprintf("wrote %-28s %4d x %4d\n", basename(out), info$width, info$height))
}

# ---------------------------------------------------------------------------
# Normalise the two package hexagons.
#
# In the source diagram they are drawn at slightly different sizes: both are
# 217 px wide, but rMosaic's hexagon is 266 px tall against rDeckgl's 277 px.
# Two different aspect ratios letterboxed into equal layout boxes render at
# visibly different sizes, so both tiles are forced onto one common canvas
# (the mean of the two, so neither is distorted by more than ~2%). The two
# hexagons then draw at exactly the same size in panel A.
hex_files <- file.path(asset_dir, c("logo_rmosaic_hex.png", "logo_rdeckgl_hex.png"))
hex <- lapply(hex_files, image_read)
canvas_w <- round(mean(vapply(hex, function(i) image_info(i)$width, integer(1))))
canvas_h <- round(mean(vapply(hex, function(i) image_info(i)$height, integer(1))))
for (i in seq_along(hex)) {
  before <- image_info(hex[[i]])
  resized <- image_resize(hex[[i]], sprintf("%dx%d!", canvas_w, canvas_h))
  image_write(resized, hex_files[[i]])
  cat(sprintf("normalised %-24s %4d x %4d -> %4d x %4d\n",
              basename(hex_files[[i]]), before$width, before$height, canvas_w, canvas_h))
}

# ---------------------------------------------------------------------------
# Tiles that do not come from package_design.png.

# GiottoDB: the hexagon is clipped at the left edge of the composed diagram, so
# take the upstream package logo, which is complete and already transparent.
giottodb_src <- file.path(
  paper_dir, "..", "GiottoDB", "man", "figures", "logo.png"
)
if (file.exists(giottodb_src)) {
  out <- file.path(asset_dir, "logo_giottodb.png")
  image_write(image_trim(image_read(giottodb_src), fuzz = 2), out)
  info <- image_info(image_read(out))
  cat(sprintf("wrote %-28s %4d x %4d  (upstream GiottoDB logo)\n",
              basename(out), info$width, info$height))
} else {
  warning("GiottoDB logo not found at ", giottodb_src,
          "; Fig/assets/logo_giottodb.png left untouched.")
}

# R: the logo ships with every R installation.
rlogo_src <- file.path(R.home("doc"), "html", "Rlogo.svg")
rsvg_bin <- Sys.which("rsvg-convert")
out <- file.path(asset_dir, "logo_r.png")
if (file.exists(rlogo_src) && nzchar(rsvg_bin)) {
  system2(rsvg_bin, c("-w", "600", shQuote(rlogo_src), "-o", shQuote(out)))
  info <- image_info(image_read(out))
  cat(sprintf("wrote %-28s %4d x %4d  (R installation)\n",
              basename(out), info$width, info$height))
} else {
  warning("Could not render ", rlogo_src, " (needs rsvg-convert); ",
          basename(out), " left untouched.")
}

# RStudio: the full wordmark, so the tile is wider than the bare app icon and
# balances the React + SQLRooms row above it. The source ships in the repo, so
# this does not depend on RStudio being installed.
rstudio_src <- file.path(asset_dir, "src", "rstudio-wordmark.png")
out <- file.path(asset_dir, "logo_rstudio.png")
if (file.exists(rstudio_src)) {
  tile <- image_read(rstudio_src)
  info <- image_info(tile)
  # Flood-fill the white ground away from each corner rather than keying white
  # out globally, so the white "R" inside the blue disc survives.
  corners <- sprintf(
    "+%d+%d",
    c(1L, info$width - 2L, 1L, info$width - 2L),
    c(1L, 1L, info$height - 2L, info$height - 2L)
  )
  for (pt in corners) {
    tile <- image_fill(tile, color = "transparent", point = pt, fuzz = 12)
  }
  image_write(image_trim(tile, fuzz = 2), out)
  info <- image_info(image_read(out))
  cat(sprintf("wrote %-28s %4d x %4d  (RStudio wordmark)\n",
              basename(out), info$width, info$height))
} else {
  warning("Missing ", rstudio_src, "; ", basename(out), " left untouched.")
}

# React: drawn from its published geometry (nucleus + three orbits) rather than
# downloaded, so the tile is reproducible offline.
out <- file.path(asset_dir, "logo_react.png")
if (nzchar(rsvg_bin)) {
  svg <- tempfile(fileext = ".svg")
  writeLines(c(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-11.5 -10.23174 23 20.46348">',
    '  <circle r="2.05" fill="#61dafb"/>',
    '  <g stroke="#61dafb" stroke-width="1" fill="none">',
    '    <ellipse rx="11" ry="4.2"/>',
    '    <ellipse rx="11" ry="4.2" transform="rotate(60)"/>',
    '    <ellipse rx="11" ry="4.2" transform="rotate(120)"/>',
    '  </g>',
    '</svg>'
  ), svg)
  system2(rsvg_bin, c("-w", "600", shQuote(svg), "-o", shQuote(out)))
  info <- image_info(image_read(out))
  cat(sprintf("wrote %-28s %4d x %4d  (drawn)\n", basename(out), info$width, info$height))
} else {
  warning("rsvg-convert not available; ", basename(out), " left untouched.")
}
