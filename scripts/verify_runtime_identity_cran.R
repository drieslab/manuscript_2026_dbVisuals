#!/usr/bin/env Rscript
# Prove that the rDeckgl, rMosaic and dbVisuals packages installed in the benchmark
# library are the released sources the manuscript cites: rDeckgl and rMosaic
# against the CRAN tarballs pinned by sha256 in the harness installer
# (benchmarks/setup_cran_packages.R), dbVisuals against the git tag named in the
# manuscript. Every function in R/ is compared by formals and deparsed body (as in
# verify_runtime_source.R), every inst/htmlwidgets asset and the NAMESPACE by
# sha256, and the DESCRIPTION version by value. Nothing under the library, the
# harness or the dbVisuals2 checkout is modified; git is used read-only.
#
# Usage:
#   Rscript scripts/verify_runtime_identity_cran.R \
#     --library ../geometry-benchmark-repro/.benchmark-library \
#     --pins ../geometry-benchmark-repro/benchmarks/setup_cran_packages.R \
#     --dbvisuals-repo ../dbVisuals/dbVisuals2 --dbvisuals-ref paper-measured-2026-09-20 \
#     --out outputs/verification/runtime_identity_cran_0.2.0.json
#
# Exit status is non-zero if any package differs from its reference.
args <- commandArgs(TRUE)
opt <- function(name, default = NULL) {
  i <- match(paste0("--", name), args)
  if (is.na(i)) { if (is.null(default)) stop("missing --", name); return(default) }
  args[[i + 1L]]
}
private_lib <- normalizePath(opt("library"), mustWork = TRUE)
pins_path <- normalizePath(opt("pins"), mustWork = TRUE)
dbvis_repo <- normalizePath(opt("dbvisuals-repo"), mustWork = TRUE)
dbvis_ref <- opt("dbvisuals-ref", "paper-measured-2026-09-20")
out_path <- opt("out")
.libPaths(c(private_lib, .libPaths()))

sha256 <- function(f) digest::digest(file = f, algo = "sha256")

# --- references -----------------------------------------------------------------
# The pins are read from the installer the runs used, so this script cannot drift
# from it: `rDeckgl = list(version = "0.2.0", sha256 = "...")`.
pins_text <- paste(readLines(pins_path, warn = FALSE), collapse = "\n")
pin_for <- function(pkg) {
  m <- regmatches(pins_text, regexec(sprintf(
    '%s = list\\(version = "([^"]+)",\\s*sha256 = "([0-9a-f]{64})"\\)', pkg), pins_text))[[1]]
  stopifnot(length(m) == 3L)
  list(version = m[[2]], sha256 = m[[3]])
}
work <- tempfile("runtime_identity_"); dir.create(work)

fetch_cran_source <- function(pkg) {
  pin <- pin_for(pkg)
  archive <- file.path(work, sprintf("%s_%s.tar.gz", pkg, pin$version))
  urls <- c(sprintf("https://cran.r-project.org/src/contrib/%s_%s.tar.gz", pkg, pin$version),
            sprintf("https://cran.r-project.org/src/contrib/Archive/%s/%s_%s.tar.gz", pkg, pkg, pin$version))
  used <- NA_character_
  for (url in urls) {
    ok <- tryCatch(suppressWarnings(utils::download.file(url, archive, mode = "wb", quiet = TRUE)) == 0L,
                   error = function(e) FALSE)
    if (ok && file.exists(archive)) { used <- url; break }
  }
  stopifnot(!is.na(used))
  digest <- unname(sha256(archive))
  stopifnot(identical(digest, pin$sha256))
  utils::untar(archive, exdir = file.path(work, pkg))
  list(root = file.path(work, pkg, pkg), reference = list(kind = "cran_tarball", url = used,
       pinned_version = pin$version, pinned_sha256 = pin$sha256, tarball_sha256 = digest,
       pins_file = pins_path))
}

fetch_dbvisuals_source <- function() {
  commit <- system2("git", c("-C", shQuote(dbvis_repo), "rev-parse", paste0(dbvis_ref, "^{commit}")),
                    stdout = TRUE, stderr = FALSE)
  stopifnot(length(commit) == 1L, nchar(commit) == 40L)
  dest <- file.path(work, "dbVisuals"); dir.create(dest)
  status <- system(sprintf("git -C %s archive %s r-package | tar -x -C %s",
                           shQuote(dbvis_repo), shQuote(dbvis_ref), shQuote(dest)))
  stopifnot(status == 0L, file.exists(file.path(dest, "r-package", "DESCRIPTION")))
  list(root = file.path(dest, "r-package"),
       reference = list(kind = "git_tag", repository = dbvis_repo, ref = dbvis_ref, commit = commit))
}

# --- comparison ---------------------------------------------------------------
compare_package <- function(pkg, src) {
  root <- src$root
  ns <- asNamespace(pkg)
  installed_root <- normalizePath(find.package(pkg))
  stopifnot(startsWith(installed_root, private_lib))
  e <- new.env(parent = ns)
  # Honour the Collate field when present, as R CMD INSTALL does.
  desc <- read.dcf(file.path(root, "DESCRIPTION"))
  files <- list.files(file.path(root, "R"), pattern = "\\.[Rr]$", full.names = TRUE)
  if ("Collate" %in% colnames(desc)) {
    order <- scan(text = desc[1, "Collate"], what = "", quiet = TRUE)
    files <- c(file.path(root, "R", order), setdiff(files, file.path(root, "R", order)))
  }
  for (f in files) sys.source(f, envir = e, keep.source = FALSE)
  functions <- Filter(function(n) is.function(e[[n]]), ls(e, all.names = TRUE))
  stopifnot(length(files) > 0L, length(functions) > 0L)
  deparsed <- function(fn) paste(deparse(body(fn)), collapse = "\n")
  same_body <- function(n) exists(n, ns, inherits = FALSE) &&
    identical(formals(e[[n]]), formals(get(n, ns))) &&
    identical(deparsed(e[[n]]), deparsed(get(n, ns)))
  mismatches <- Filter(function(n) !same_body(n), functions)
  # Functions present in the installed namespace with no source counterpart would
  # mean code was installed that the reference never shipped.
  ns_functions <- Filter(function(n) is.function(get(n, ns, inherits = FALSE)), ls(ns, all.names = TRUE))
  only_installed <- setdiff(ns_functions, functions)

  assets <- list.files(file.path(root, "inst/htmlwidgets"), recursive = TRUE, full.names = TRUE)
  assets <- assets[!file.info(assets)$isdir]
  asset_rel <- substring(assets, nchar(file.path(root, "inst")) + 2L)  # "htmlwidgets/..."
  asset_match <- vapply(seq_along(assets), function(i) {
    installed <- file.path(installed_root, asset_rel[[i]])
    file.exists(installed) && identical(sha256(assets[[i]]), sha256(installed))
  }, logical(1))
  installed_assets <- list.files(file.path(installed_root, "htmlwidgets"), recursive = TRUE)
  assets_only_installed <- setdiff(file.path("htmlwidgets", installed_assets), asset_rel)

  namespace_src <- sha256(file.path(root, "NAMESPACE"))
  namespace_inst <- sha256(file.path(installed_root, "NAMESPACE"))

  list(package = pkg,
       installed_version = as.character(packageVersion(pkg)),
       source_version = unname(desc[1, "Version"]),
       version_identical = identical(as.character(packageVersion(pkg)), unname(desc[1, "Version"])),
       installed_built = unname(read.dcf(file.path(installed_root, "DESCRIPTION"))[1, "Built"]),
       library = installed_root,
       reference = src$reference,
       functions_checked = length(functions),
       function_mismatches = mismatches,
       functions_only_in_installed_namespace = only_installed,
       assets_checked = length(assets),
       asset_mismatches = asset_rel[!asset_match],
       assets_only_in_installed = assets_only_installed,
       namespace_sha256 = list(source = namespace_src, installed = namespace_inst),
       namespace_identical = identical(namespace_src, namespace_inst),
       source_sha256 = as.list(setNames(vapply(c(files, assets, file.path(root, "NAMESPACE")), sha256, character(1)),
                                        substring(c(files, assets, file.path(root, "NAMESPACE")), nchar(root) + 2L))))
}

sources <- list(rDeckgl = fetch_cran_source("rDeckgl"), rMosaic = fetch_cran_source("rMosaic"),
                dbVisuals = fetch_dbvisuals_source())
result <- lapply(names(sources), function(pkg) compare_package(pkg, sources[[pkg]]))
identical_pkg <- function(x) length(x$function_mismatches) == 0L && length(x$functions_only_in_installed_namespace) == 0L &&
  length(x$asset_mismatches) == 0L && length(x$assets_only_in_installed) == 0L && x$namespace_identical && x$version_identical
record <- list(checked_utc = format(Sys.time(), "%Y-%m-%dT%H:%M:%SZ", tz = "UTC"),
               r_version = R.version.string, library = private_lib,
               method = paste("Functions: formals and deparsed bodies of every function defined in R/ compared with the installed",
                              "namespace; assets: sha256 of every inst/htmlwidgets file against the installed copy;",
                              "NAMESPACE: sha256; DESCRIPTION Version by value."),
               all_identical = all(vapply(result, identical_pkg, logical(1))),
               packages = setNames(result, names(sources)))
dir.create(dirname(out_path), showWarnings = FALSE, recursive = TRUE)
jsonlite::write_json(record, out_path, auto_unbox = TRUE, pretty = TRUE)
for (x in result) cat(sprintf("%s %s: %d functions (%d mismatches, %d only installed), %d assets (%d mismatches), NAMESPACE %s, reference %s\n",
                              x$package, x$installed_version, x$functions_checked, length(x$function_mismatches),
                              length(x$functions_only_in_installed_namespace), x$assets_checked, length(x$asset_mismatches),
                              if (x$namespace_identical) "identical" else "DIFFERS",
                              if (x$reference$kind == "cran_tarball") x$reference$url else paste(x$reference$ref, x$reference$commit)))
unlink(work, recursive = TRUE)
if (!record$all_identical) stop("Installed packages do not match their released sources")
