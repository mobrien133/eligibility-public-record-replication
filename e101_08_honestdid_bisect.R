#!/usr/bin/env Rscript
# =====================================================================
# e101_08_honestdid_bisect.R
# ---------------------------------------------------------------------
# Pass 7 instrument for the Section 101 paper. Replaces the coarse-grid
# breakdown values with bisected ones under the house convention.
#
# LOCKED DESIGN DECISIONS
#  1. Convention: the breakdown is the SMALLEST Mbar at which the robust
#     confidence set first admits zero (Rambachan and Roth 2023), found by
#     bisection to a tolerance of 0.01. The script records both bracket
#     ends: hi (smallest tested value admitting zero) and lo (largest
#     tested value still excluding zero). The paper reports hi.
#  2. Target: the post-period AVERAGE (l_vec = 1/numPost), the same target
#     as e101_03, e101_04 and e101_06. Not the on-impact coefficient.
#  3. Status codes, never a fallback zero:
#       value      a bisected breakdown
#       NA         the robust set at Mbar = 0 already includes zero
#       above_cap  still excludes zero at Mbar = 4
#       error      HonestDiD could not evaluate the cell (single-unit arm)
#  4. Inputs are read, never written: the betahat_*.csv and sigma_*.csv
#     pairs in e101_honestdid_oa, e101_honestdid, e101_honestdid_incumbent.
#  5. Validation first: the cornerstone cell (examiner margin, 2019-01-07,
#     software) runs before anything else. The record of 2026-10-28 has it
#     excluding zero at 1.05 and admitting zero at 1.10, so its bisected
#     breakdown must fall in (1.05, 1.10]. If it does not, the script stops.
#  5a. Warnings raised inside HonestDiD are collected, counted by message and
#     written to e101_breakdown_bisect_warnings.csv (added 2026-11-16, after
#     the first full run ended with unsaved warnings).
#  5b. Every evaluation is logged to e101_breakdown_bisect_evals.csv with the
#     robust interval's lb and ub at that Mbar (added 2026-11-16), so the
#     "CI is open at one of the endpoints" warning can be checked against
#     the endpoint that decides whether zero is admitted.
#  6. Resumable: one row is appended to the output per finished cell, and
#     finished cells are skipped on a rerun. Ctrl+C is safe.
#
# USAGE (from the repository or Dissertation root):
#   Rscript e101_08_honestdid_bisect.R
# OUTPUT: e101_breakdown_bisect.csv
# ASCII only.
# =====================================================================

suppressMessages(library(HonestDiD))

tol     <- 0.01
cap     <- 4
out_csv <- "e101_breakdown_bisect.csv"
evals_csv <- "e101_breakdown_bisect_evals.csv"
folders <- c(oa = "e101_honestdid_oa",
             filing = "e101_honestdid",
             incumbent = "e101_honestdid_incumbent")

for (d in folders) {
  if (!dir.exists(d)) stop(sprintf("folder not found: %s (run from the root)", d))
}
cat(sprintf("HonestDiD version %s, tolerance %.2f, cap %g\n",
            as.character(packageVersion("HonestDiD")), tol, cap))

done <- character(0)
if (file.exists(out_csv)) {
  prev <- read.csv(out_csv, stringsAsFactors = FALSE)
  done <- paste(prev$margin, prev$tag, sep = "|")
  cat(sprintf("resuming: %d cells already in %s\n", length(done), out_csv))
}

# Build the work list with the cornerstone cell first.
work <- data.frame()
for (m in names(folders)) {
  bf <- list.files(folders[[m]], pattern = "^betahat_.*\\.csv$", full.names = TRUE)
  if (length(bf) == 0) next
  tags <- sub("^betahat_", "", sub("\\.csv$", "", basename(bf)))
  work <- rbind(work, data.frame(margin = m, tag = tags, bf = bf,
                                 stringsAsFactors = FALSE))
}
corner <- work$margin == "oa" & work$tag == "2019-01-07_software"
if (!any(corner)) stop("cornerstone cell oa / 2019-01-07_software not found")
work <- rbind(work[corner, ], work[!corner, ])
cat(sprintf("%d cells in the work list\n\n", nrow(work)))

append_row <- function(row) {
  write.table(row, out_csv, sep = ",", row.names = FALSE,
              col.names = !file.exists(out_csv), append = file.exists(out_csv),
              qmethod = "double")
}

warn_log <- character(0)
t_start <- Sys.time()
for (i in seq_len(nrow(work))) {
  m   <- work$margin[i]
  tag <- work$tag[i]
  key <- paste(m, tag, sep = "|")
  is_corner <- (m == "oa" && tag == "2019-01-07_software")
  if (key %in% done && !is_corner) next

  cat(sprintf("[%d/%d] %-9s %-32s ", i, nrow(work), m, tag)); flush.console()
  sf <- file.path(folders[[m]], paste0("sigma_", tag, ".csv"))
  status <- "value"; lo <- NA; hi <- NA; evals <- 0; att_pct <- NA

  result <- tryCatch({
    if (!file.exists(sf)) stop("no sigma file")
    bd      <- read.csv(work$bf[i])
    sigma   <- as.matrix(read.csv(sf)); colnames(sigma) <- NULL
    betahat <- bd$beta
    numPre  <- sum(bd$rel <  0)
    numPost <- sum(bd$rel >= 0)
    if (numPre < 1 || numPost < 1 || nrow(sigma) != length(betahat)) stop("shape")
    l_vec   <- rep(1 / numPost, numPost)
    att_pct <- (exp(sum(l_vec * betahat[bd$rel >= 0])) - 1) * 100

    admits <- function(M) {
      set.seed(20261115)
      r <- withCallingHandlers(
             createSensitivityResults_relativeMagnitudes(
               betahat = betahat, sigma = sigma, numPrePeriods = numPre,
               numPostPeriods = numPost, l_vec = l_vec, Mbarvec = c(M)),
             warning = function(w) {
               warn_log <<- c(warn_log, conditionMessage(w))
               invokeRestart("muffleWarning")
             })
      evals <<- evals + 1
      ans <- !((r$lb[1] > 0) | (r$ub[1] < 0))
      write.table(data.frame(margin = m, tag = tag, Mbar = M,
                             lb = r$lb[1], ub = r$ub[1], admits_zero = ans),
                  evals_csv, sep = ",", row.names = FALSE,
                  col.names = !file.exists(evals_csv),
                  append = file.exists(evals_csv), qmethod = "double")
      ans
    }

    if (admits(0)) {
      status <- "NA"
    } else {
      lo <- 0; hi <- 0.5
      while (!admits(hi)) {
        lo <- hi; hi <- hi * 2
        if (hi > cap) { status <- "above_cap"; break }
      }
      if (status == "value") {
        while ((hi - lo) > tol) {
          mid <- (lo + hi) / 2
          if (admits(mid)) hi <- mid else lo <- mid
        }
      }
    }
    "ok"
  }, error = function(e) {
    status <<- paste0("error: ", gsub("[\r\n,]", " ", conditionMessage(e)))
    "err"
  })

  bd2 <- if (status == "value") ceiling(hi * 100 - 1e-9) / 100 else NA
  if (status == "value") {
    cat(sprintf("breakdown %.2f  (excludes at %.4f, admits at %.4f, %d evals)\n",
                bd2, lo, hi, evals))
  } else {
    cat(status, "\n")
  }

  if (is_corner) {
    ok <- (status == "value") && (hi > 1.05) && (hi <= 1.10 + 1e-9)
    cat(sprintf("VALIDATION (cornerstone must fall in (1.05, 1.10]): %s\n\n",
                ifelse(ok, "PASS", "FAIL")))
    if (!ok) stop("validation failed; nothing further was run. Report this output.")
    if (key %in% done) next
  }

  append_row(data.frame(
    margin = m, tag = tag,
    date = strsplit(tag, "_")[[1]][1],
    arm  = paste(strsplit(tag, "_")[[1]][-1], collapse = "_"),
    att_pct = round(att_pct, 1),
    status = status,
    breakdown = bd2,
    lo_excludes = ifelse(is.na(lo), NA, round(lo, 4)),
    hi_admits   = ifelse(is.na(hi) || status != "value", NA, round(hi, 4)),
    evals = evals,
    stringsAsFactors = FALSE))
}

if (length(warn_log) > 0) {
  wt <- sort(table(warn_log), decreasing = TRUE)
  write.csv(data.frame(count = as.integer(wt), message = names(wt)),
            "e101_breakdown_bisect_warnings.csv", row.names = FALSE)
  cat(sprintf("\n%d warnings (%d distinct) saved to e101_breakdown_bisect_warnings.csv\n",
              length(warn_log), length(wt)))
}
mins <- as.numeric(difftime(Sys.time(), t_start, units = "mins"))
cat(sprintf("\nFINISHED in %.0f minutes. Wrote %s\n", mins, out_csv))
