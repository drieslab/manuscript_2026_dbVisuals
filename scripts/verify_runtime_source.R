#!/usr/bin/env Rscript
# Prove that the installed rDeckgl, rMosaic and dbVisuals packages in a private library
# are built from the current source checkouts: every function body and formals
# in R/ and every htmlwidgets asset must match. Writes a JSON identity record.
# Usage: Rscript scripts/verify_runtime_source.R <private-library> <out.json>
args <- commandArgs(TRUE)
stopifnot(length(args) == 2L)
private_lib <- normalizePath(args[[1]], mustWork = TRUE)
out_path <- args[[2]]
.libPaths(c(private_lib, .libPaths()))
# Rscript encodes spaces in --file paths as ~+~ on this platform; decode before
# deriving the source root, otherwise nothing is listed and nothing is checked.
script_path <- gsub("~+~", " ", sub("^--file=", "", grep("^--file=", commandArgs(FALSE), value = TRUE)[[1]]), fixed = TRUE)
packages_root <- normalizePath(file.path(dirname(dirname(normalizePath(script_path, mustWork = TRUE))), "..", ".."),
                               mustWork = TRUE)
stopifnot(dir.exists(file.path(packages_root, "deckgl/rDeckgl")))
roots <- c(
  rDeckgl = file.path(packages_root, "deckgl/rDeckgl"),
  rMosaic = file.path(packages_root, "Mosaic/rMosaic"),
  dbVisuals = file.path(packages_root, "DBviz/dbVisuals/dbVisuals2/r-package"))
result <- lapply(names(roots), function(pkg) {
  ns <- asNamespace(pkg)
  stopifnot(startsWith(normalizePath(find.package(pkg)), private_lib))
  e <- new.env(parent = ns)
  files <- list.files(file.path(roots[[pkg]], "R"), pattern = "\\.[Rr]$", full.names = TRUE)
  for (f in files) sys.source(f, envir = e, keep.source = FALSE)
  functions <- Filter(function(n) is.function(e[[n]]), ls(e, all.names = TRUE))
  stopifnot(length(files) > 0L, length(functions) > 0L)
  same_body <- function(n) exists(n, ns, inherits = FALSE) &&
    identical(formals(e[[n]]), formals(get(n, ns))) &&
    identical(paste(deparse(body(e[[n]])), collapse = "\n"), paste(deparse(body(get(n, ns))), collapse = "\n"))
  mismatches <- Filter(function(n) !same_body(n), functions)
  assets <- list.files(file.path(roots[[pkg]], "inst/htmlwidgets"), recursive = TRUE, full.names = TRUE)
  assets <- assets[!file.info(assets)$isdir]
  matches <- vapply(assets, function(f) {
    installed <- file.path(find.package(pkg), substring(f, nchar(file.path(roots[[pkg]], "inst/")) + 1))
    file.exists(installed) && identical(unname(tools::md5sum(f)), unname(tools::md5sum(installed)))
  }, logical(1))
  list(package = pkg, version = as.character(packageVersion(pkg)),
       library = normalizePath(find.package(pkg)), source_root = roots[[pkg]],
       functions_checked = length(functions), function_mismatches = mismatches,
       assets_checked = length(assets), asset_mismatches = assets[!matches],
       source_sha256 = as.list(setNames(vapply(c(files, assets), function(f)
         digest::digest(file = f, algo = "sha256"), character(1)), c(files, assets))))
})
jsonlite::write_json(result, out_path, auto_unbox = TRUE, pretty = TRUE)
ok <- vapply(result, function(x) length(x$function_mismatches) == 0 && length(x$asset_mismatches) == 0, logical(1))
print(lapply(result, function(x) x[c("package", "version", "functions_checked", "assets_checked",
                                      "function_mismatches", "asset_mismatches")]))
if (!all(ok)) stop("Installed packages do not match the source checkouts")
