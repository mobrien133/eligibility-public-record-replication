#!/usr/bin/env Rscript
# =====================================================================
# e101_21_honestdid_checks.R
# ---------------------------------------------------------------------
# Section 101 paper, the KSR checks (2026-12-15). Sensitivity analysis for
# the five paths that e101_20_six_checks.py exported to e101_honestdid_checks/:
#   peg_from_2017Q1               the paper's eight-quarter window (cornerstone)
#   berkheimer_memo               Memorandum, 2018Q2, post 2018Q2 to 2018Q4
#   berkheimer_decision_and_memo  decision and Memorandum, post 2018Q1 to 2018Q4
#   peg_from_2014Q3               2019 PEG, lead window opened after Alice
#   peg_full_2012                 2019 PEG, lead window from 2012Q1 (28 leads)
#
# LOCKED DESIGN DECISIONS
#  1. Same restriction, target and conventions as e101_08, e101_09 and
#     e101_15: relative magnitudes, post-period average, breakdown = smallest
#     Mbar at which the robust set admits zero, bisection to 0.01, cap 4;
#     robust interval at Mbar = 1 on a widening grid.
#  2. Validation first: peg_from_2017Q1 reproduces the recorded path to
#     2e-10 (checked in the cloud) and must break down in (1.05, 1.10].
#  3. Order: cornerstone, the two short Berkheimer paths, then the longer
#     windows, longest last. Each cell prints its own run time, so the
#     cost of the 28-lead cell can be judged from the 18-lead one.
#  4. Resumable: one row per finished cell; finished cells are skipped.
#
# USAGE in RStudio:
#   setwd("E:/Github/Dissertation/dissertation"); source("e101_21_honestdid_checks.R")
# OUTPUT: e101_checks_honestdid.csv
# ASCII only.
# =====================================================================

suppressMessages(library(HonestDiD))
tol <- 0.01; cap <- 4; folder <- "e101_honestdid_checks"; out_csv <- "e101_checks_honestdid.csv"
if (!dir.exists(folder)) stop("folder e101_honestdid_checks not found; run git pull, then set the working directory to the repository root")
has_grid <- all(c("grid.lb", "grid.ub") %in% names(formals(createSensitivityResults_relativeMagnitudes)))
cat(sprintf("HonestDiD %s, custom grid supported: %s\n", as.character(packageVersion("HonestDiD")), has_grid))

tags <- sub("^betahat_", "", sub("\\.csv$", "", list.files(folder, pattern = "^betahat_.*\\.csv$")))
order_want <- c("peg_from_2017Q1", "berkheimer_memo", "berkheimer_decision_and_memo", "peg_from_2014Q3", "peg_full_2012")
if (!setequal(tags, order_want)) stop("unexpected set of exports in e101_honestdid_checks")
tags <- order_want
done <- character(0)
if (file.exists(out_csv)) done <- read.csv(out_csv, stringsAsFactors = FALSE)$tag
cat(sprintf("%d cells, %d already done\n\n", length(tags), length(done)))

t_start <- Sys.time()
for (i in seq_along(tags)) {
  tag <- tags[i]
  if (tag %in% done) next
  t_cell <- Sys.time()
  cat(sprintf("[%d/%d] %-30s ", i, length(tags), tag)); flush.console()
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
  cat(sprintf("    %d leads, %.1f minutes for this cell\n", numPre, as.numeric(difftime(Sys.time(), t_cell, units = "mins"))))

  if (tag == "peg_from_2017Q1") {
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
