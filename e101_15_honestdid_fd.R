#!/usr/bin/env Rscript
# =====================================================================
# e101_15_honestdid_fd.R
# ---------------------------------------------------------------------
# Section 101 paper, outside review R3 (sections 4.1 and 4.3). Sensitivity
# analysis for eleven cells in e101_honestdid_fd/ (written by e101_14):
#   fd_uncond, fd_allow, fd_cond   the first-disposition outcomes
#   loo_none                       the cornerstone, nothing dropped
#   loo_<SUB> (seven)              the cornerstone with one software subclass dropped
#
# LOCKED DESIGN DECISIONS
#  1. Same restriction, target and conventions as e101_08 and e101_09:
#     relative magnitudes, post-period average, breakdown = smallest Mbar at
#     which the robust set admits zero, by bisection to 0.01, cap 4; robust
#     interval at Mbar = 1 on a grid of half-width |estimate| + 40 sd,
#     doubled up to three times while an end sits on the grid edge.
#  2. Validation first: loo_none is the cornerstone and must break down in
#     (1.05, 1.10], as it did on 2026-10-28 and 2026-11-15. Otherwise stop.
#  3. Resumable: one row per finished cell; finished cells are skipped.
#  4. For fd_allow the estimate is positive; "admits zero" is tested the
#     same way (lb <= 0 <= ub), so no change is needed.
#
# USAGE (repository root):  Rscript e101_15_honestdid_fd.R
#        or in RStudio:     setwd("E:/Github/Dissertation/dissertation"); source("e101_15_honestdid_fd.R")
# OUTPUT: e101_fd_honestdid.csv
# ASCII only.
# =====================================================================

suppressMessages(library(HonestDiD))
tol <- 0.01; cap <- 4; folder <- "e101_honestdid_fd"; out_csv <- "e101_fd_honestdid.csv"
if (!dir.exists(folder)) stop("folder e101_honestdid_fd not found; set the working directory to the repository root")
has_grid <- all(c("grid.lb", "grid.ub") %in% names(formals(createSensitivityResults_relativeMagnitudes)))
cat(sprintf("HonestDiD %s, custom grid supported: %s\n", as.character(packageVersion("HonestDiD")), has_grid))

tags <- sub("^betahat_", "", sub("\\.csv$", "", list.files(folder, pattern = "^betahat_.*\\.csv$")))
tags <- c("loo_none", setdiff(tags, "loo_none"))
done <- character(0)
if (file.exists(out_csv)) done <- read.csv(out_csv, stringsAsFactors = FALSE)$tag
cat(sprintf("%d cells, %d already done\n\n", length(tags), length(done)))

t_start <- Sys.time()
for (i in seq_along(tags)) {
  tag <- tags[i]
  if (tag %in% done) next
  cat(sprintf("[%d/%d] %-10s ", i, length(tags), tag)); flush.console()
  bd      <- read.csv(file.path(folder, paste0("betahat_", tag, ".csv")))
  sigma   <- as.matrix(read.csv(file.path(folder, paste0("sigma_", tag, ".csv")))); colnames(sigma) <- NULL
  betahat <- bd$beta
  numPre  <- sum(bd$rel < 0); numPost <- sum(bd$rel >= 0)
  l_vec   <- rep(1 / numPost, numPost)
  post    <- (numPre + 1):(numPre + numPost)
  theta   <- sum(l_vec * betahat[post])
  sdev    <- sqrt(as.numeric(t(l_vec) %*% sigma[post, post] %*% l_vec))
  evals   <- 0

  run <- function(M, half = NULL) {
    set.seed(20261120); evals <<- evals + 1
    suppressWarnings(
      if (!is.null(half) && has_grid) createSensitivityResults_relativeMagnitudes(
            betahat = betahat, sigma = sigma, numPrePeriods = numPre, numPostPeriods = numPost,
            l_vec = l_vec, Mbarvec = c(M), grid.lb = -half, grid.ub = half)
      else createSensitivityResults_relativeMagnitudes(
            betahat = betahat, sigma = sigma, numPrePeriods = numPre, numPostPeriods = numPost,
            l_vec = l_vec, Mbarvec = c(M)))
  }
  admits <- function(M) { r <- run(M); !((r$lb[1] > 0) | (r$ub[1] < 0)) }

  # breakdown by bisection (e101_08 convention)
  status <- "value"; lo <- NA; hi <- NA
  if (admits(0)) { status <- "NA" } else {
    lo <- 0; hi <- 0.5
    while (!admits(hi)) { lo <- hi; hi <- hi * 2; if (hi > cap) { status <- "above_cap"; break } }
    if (status == "value") while ((hi - lo) > tol) { mid <- (lo + hi) / 2; if (admits(mid)) hi <- mid else lo <- mid }
  }
  bd2 <- if (status == "value") ceiling(hi * 100 - 1e-9) / 100 else NA

  # robust interval at Mbar = 1 (e101_09 convention)
  half <- abs(theta) + 40 * sdev; tries <- 0; open <- TRUE; lb <- NA; ub <- NA
  while (open && tries < 4) {
    tries <- tries + 1
    r <- run(1, half); lb <- r$lb[1]; ub <- r$ub[1]
    edge <- if (has_grid) half else 20 * sdev; step <- 2 * edge / 1000
    open <- (lb <= -edge + 1.5 * step) || (ub >= edge - 1.5 * step)
    if (open && has_grid) half <- half * 2 else if (!has_grid) break
  }
  pc <- function(x) round((exp(x) - 1) * 100, 1)
  cat(sprintf("est %+.1f%%  breakdown %s  interval at Mbar=1 [%+.1f%%, %+.1f%%]%s  (%d evals)\n",
              pc(theta), ifelse(is.na(bd2), status, sprintf("%.2f", bd2)), pc(lb), pc(ub),
              ifelse(open, "  OPEN AT GRID EDGE", ""), evals))

  if (tag == "loo_none") {
    ok <- (status == "value") && (hi > 1.05) && (hi <= 1.10 + 1e-9)
    cat(sprintf("VALIDATION (cornerstone must fall in (1.05, 1.10]): %s\n\n", ifelse(ok, "PASS", "FAIL")))
    if (!ok) stop("validation failed; nothing further was run. Report this output.")
  }
  row <- data.frame(tag = tag, att_pct = pc(theta), status = status, breakdown = bd2,
                    lo_excludes = ifelse(is.na(lo), NA, round(lo, 4)),
                    hi_admits = ifelse(is.na(hi) || status != "value", NA, round(hi, 4)),
                    lb_pct_M1 = pc(lb), ub_pct_M1 = pc(ub), excludes_zero_M1 = (lb > 0) | (ub < 0),
                    open_at_edge = open, evals = evals, stringsAsFactors = FALSE)
  write.table(row, out_csv, sep = ",", row.names = FALSE, col.names = !file.exists(out_csv),
              append = file.exists(out_csv), qmethod = "double")
}
cat(sprintf("\nFINISHED in %.0f minutes. Wrote %s\n", as.numeric(difftime(Sys.time(), t_start, units = "mins")), out_csv))
