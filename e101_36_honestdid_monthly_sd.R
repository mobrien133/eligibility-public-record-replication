#!/usr/bin/env Rscript
# =====================================================================
# e101_36_honestdid_monthly_sd.R
# ---------------------------------------------------------------------
# Section 101 paper, outside review R2 (Major 2), 2026-12-16. A second
# restriction for the dated step, suited to a short-run discontinuity:
# smoothness (Rambachan and Roth's Delta^SD), which bounds how much the slope
# of the differential trend may change from one month to the next. Fixed by
# Michael's decision of 2026-12-16 before any result; reported whatever it shows.
#
# LOCKED DESIGN DECISIONS
#  1. Paths and target as e101_35: the two monthly paths in
#     e101_honestdid_monthly/ (m1 the paper's specification, m2 within filing
#     cohort), target the February to May 2019 average (weight column w).
#  2. Restriction: Delta^SD, HonestDiD's default confidence interval for it.
#     M is in log points per month: the largest change in the slope of the
#     differential trend between consecutive months.
#  3. Breakdown: the smallest M at which the interval admits zero, by
#     bisection to 0.001, cap 1. If the interval admits zero at M = 0
#     (a linear extrapolation of the leads), the cell reports NA.
#  4. Benchmark, computed from the leads before this script was run: the
#     largest absolute second difference among the eleven leads and the
#     December reference, 0.1504 (m1) and 0.1370 (m2) log points. Reported:
#     the breakdown, the breakdown as a multiple of the benchmark, and the
#     interval at M equal to the benchmark.
#  5. Validation first: each target must equal e101_35's estimate (-23.4% and
#     -19.4%) to 0.05 points, or the script stops.
#
# USAGE in RStudio:
#   setwd("E:/Github/Dissertation/dissertation"); source("e101_36_honestdid_monthly_sd.R")
# OUTPUT: e101_monthly_sd_honestdid.csv
# ASCII only.
# =====================================================================

suppressMessages(library(HonestDiD))
folder <- "e101_honestdid_monthly"; out_csv <- "e101_monthly_sd_honestdid.csv"
tol <- 0.001; cap <- 1
if (!dir.exists(folder)) stop("folder e101_honestdid_monthly not found; run git pull, then set the working directory to the repository root")
tags <- c("monthly_m1_febmay", "monthly_m2_febmay")
expect <- c(monthly_m1_febmay = -23.4, monthly_m2_febmay = -19.4)
bench  <- c(monthly_m1_febmay = 0.1504, monthly_m2_febmay = 0.1370)
pc <- function(x) round((exp(x) - 1) * 100, 1)
if (file.exists(out_csv)) file.remove(out_csv)
cat(sprintf("HonestDiD %s\n\n", as.character(packageVersion("HonestDiD"))))
t_start <- Sys.time()
for (i in seq_along(tags)) {
  tag <- tags[i]; t_cell <- Sys.time()
  cat(sprintf("[%d/%d] %-20s ", i, length(tags), tag)); flush.console()
  bd      <- read.csv(file.path(folder, paste0("betahat_", tag, ".csv")))
  sigma   <- as.matrix(read.csv(file.path(folder, paste0("sigma_", tag, ".csv")))); colnames(sigma) <- NULL
  betahat <- bd$beta
  numPre  <- sum(bd$rel < 0); numPost <- sum(bd$rel >= 0)
  l_vec   <- bd$w[bd$rel >= 0]
  if (abs(sum(l_vec) - 1) > 1e-12) stop("target weights do not sum to one")
  theta   <- sum(l_vec * betahat[bd$rel >= 0])
  if (abs(pc(theta) - expect[[tag]]) > 0.05) stop("validation failed: target does not equal e101_35's estimate")
  run <- function(M) suppressWarnings(createSensitivityResults(
    betahat = betahat, sigma = sigma, numPrePeriods = numPre, numPostPeriods = numPost,
    l_vec = l_vec, Mvec = c(M)))
  admits <- function(M) { r <- run(M); !((r$lb[1] > 0) | (r$ub[1] < 0)) }
  status <- "value"; lo <- NA; hi <- NA
  if (admits(0)) { status <- "NA" } else {
    lo <- 0; hi <- 0.05
    while (!admits(hi)) { lo <- hi; hi <- hi * 2; if (hi > cap) { status <- "above_cap"; break } }
    if (status == "value") while ((hi - lo) > tol) { mid <- (lo + hi) / 2; if (admits(mid)) hi <- mid else lo <- mid }
  }
  bdM <- if (status == "value") ceiling(hi * 1000 - 1e-9) / 1000 else NA
  rb  <- run(bench[[tag]])
  cat(sprintf("est %+.1f%%  breakdown M %s log points (%s x benchmark %.4f)  interval at benchmark [%+.1f%%, %+.1f%%]\n",
              pc(theta), ifelse(is.na(bdM), status, sprintf("%.3f", bdM)),
              ifelse(is.na(bdM), "-", sprintf("%.2f", bdM / bench[[tag]])), bench[[tag]], pc(rb$lb[1]), pc(rb$ub[1])))
  cat(sprintf("    VALIDATION PASS; %.1f minutes for this cell\n\n", as.numeric(difftime(Sys.time(), t_cell, units = "mins"))))
  row <- data.frame(tag = tag, att_pct = pc(theta), status = status, breakdown_M = bdM,
                    benchmark_M = bench[[tag]], breakdown_ratio = ifelse(is.na(bdM), NA, round(bdM / bench[[tag]], 2)),
                    lb_pct_bench = pc(rb$lb[1]), ub_pct_bench = pc(rb$ub[1]), stringsAsFactors = FALSE)
  write.table(row, out_csv, sep = ",", row.names = FALSE, col.names = !file.exists(out_csv),
              append = file.exists(out_csv), qmethod = "double")
}
cat(sprintf("FINISHED in %.0f minutes. Wrote %s\n", as.numeric(difftime(Sys.time(), t_start, units = "mins")), out_csv))
