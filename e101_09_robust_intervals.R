#!/usr/bin/env Rscript
# =====================================================================
# e101_09_robust_intervals.R
# ---------------------------------------------------------------------
# Section 101 paper, outside review R1 point C. Reports the robust
# confidence interval itself at Mbar = 1, for every cell, so the paper can
# state what range of effects the data allow instead of calling a cell
# that fails the threshold a null.
#
# LOCKED DESIGN DECISIONS
#  1. Same restriction, target and inputs as e101_08: relative magnitudes,
#     post-period average (l_vec = 1/numPost), the betahat and sigma files
#     in the three e101_honestdid folders. Mbar = 1, the paper's threshold.
#  2. The package's default search grid is centred on zero at plus and
#     minus 20 standard deviations, which truncates the far end of an
#     interval when the estimate is far from zero (E101_PASS7_RECORD).
#     That does not matter for a zero test and does matter for reporting
#     an interval. So the grid here is centred on zero with half-width
#     |estimate| + 40 standard deviations, and is doubled (up to three
#     times) while either end of the interval sits on the grid edge.
#  3. If the installed HonestDiD does not accept grid.lb and grid.ub, the
#     default grid is used and every row is marked grid = "default". No
#     silent substitution.
#  4. Validation first: the cornerstone (examiner, 2019-01-07, software)
#     must exclude zero at Mbar = 1, because its breakdown is 1.06.
#  5. Resumable: one row per finished cell; finished cells are skipped.
#  6. The equivalence margin for the filing margin is NOT set here. It is
#     fixed in claude/E101_REVIEW_TRIAGE_R1.md before this script is run.
#
# USAGE (from the repository root):  Rscript e101_09_robust_intervals.R
# OUTPUT: e101_robust_intervals.csv
# ASCII only.
# =====================================================================

suppressMessages(library(HonestDiD))

Mbar    <- 1
out_csv <- "e101_robust_intervals.csv"
folders <- c(oa = "e101_honestdid_oa", filing = "e101_honestdid",
             incumbent = "e101_honestdid_incumbent")
for (d in folders) if (!dir.exists(d)) stop(sprintf("folder not found: %s", d))

has_grid <- all(c("grid.lb", "grid.ub") %in%
                names(formals(createSensitivityResults_relativeMagnitudes)))
cat(sprintf("HonestDiD %s, Mbar = %g, custom grid supported: %s\n",
            as.character(packageVersion("HonestDiD")), Mbar, has_grid))

done <- character(0)
if (file.exists(out_csv)) {
  prev <- read.csv(out_csv, stringsAsFactors = FALSE)
  done <- paste(prev$margin, prev$tag, sep = "|")
  cat(sprintf("resuming: %d cells already done\n", length(done)))
}

work <- data.frame()
for (m in names(folders)) {
  bf <- list.files(folders[[m]], pattern = "^betahat_.*\\.csv$", full.names = TRUE)
  tags <- sub("^betahat_", "", sub("\\.csv$", "", basename(bf)))
  work <- rbind(work, data.frame(margin = m, tag = tags, bf = bf, stringsAsFactors = FALSE))
}
corner <- work$margin == "oa" & work$tag == "2019-01-07_software"
if (!any(corner)) stop("cornerstone cell not found")
work <- rbind(work[corner, ], work[!corner, ])
cat(sprintf("%d cells in the work list\n\n", nrow(work)))

t_start <- Sys.time()
for (i in seq_len(nrow(work))) {
  m <- work$margin[i]; tag <- work$tag[i]
  key <- paste(m, tag, sep = "|")
  is_corner <- (m == "oa" && tag == "2019-01-07_software")
  if (key %in% done) next
  cat(sprintf("[%d/%d] %-9s %-32s ", i, nrow(work), m, tag)); flush.console()

  row <- tryCatch({
    bd      <- read.csv(work$bf[i])
    sigma   <- as.matrix(read.csv(file.path(folders[[m]], paste0("sigma_", tag, ".csv"))))
    colnames(sigma) <- NULL
    betahat <- bd$beta
    numPre  <- sum(bd$rel <  0)
    numPost <- sum(bd$rel >= 0)
    l_vec   <- rep(1 / numPost, numPost)
    post    <- (numPre + 1):(numPre + numPost)
    theta   <- sum(l_vec * betahat[post])
    sdev    <- sqrt(as.numeric(t(l_vec) %*% sigma[post, post] %*% l_vec))
    half    <- abs(theta) + 40 * sdev
    tries   <- 0; open <- TRUE; lb <- NA; ub <- NA
    while (open && tries < 4) {
      tries <- tries + 1
      set.seed(20261117)
      r <- suppressWarnings(
        if (has_grid) createSensitivityResults_relativeMagnitudes(
               betahat = betahat, sigma = sigma, numPrePeriods = numPre,
               numPostPeriods = numPost, l_vec = l_vec, Mbarvec = c(Mbar),
               grid.lb = -half, grid.ub = half)
        else createSensitivityResults_relativeMagnitudes(
               betahat = betahat, sigma = sigma, numPrePeriods = numPre,
               numPostPeriods = numPost, l_vec = l_vec, Mbarvec = c(Mbar)))
      lb <- r$lb[1]; ub <- r$ub[1]
      edge <- if (has_grid) half else 20 * sdev
      step <- 2 * edge / 1000
      open <- (lb <= -edge + 1.5 * step) || (ub >= edge - 1.5 * step)
      if (open && has_grid) half <- half * 2 else if (!has_grid) break
    }
    data.frame(margin = m, tag = tag,
               date = strsplit(tag, "_")[[1]][1],
               arm  = paste(strsplit(tag, "_")[[1]][-1], collapse = "_"),
               Mbar = Mbar, theta = round(theta, 5), sd = round(sdev, 5),
               lb = round(lb, 5), ub = round(ub, 5),
               att_pct = round((exp(theta) - 1) * 100, 1),
               lb_pct = round((exp(lb) - 1) * 100, 1),
               ub_pct = round((exp(ub) - 1) * 100, 1),
               excludes_zero = (lb > 0) | (ub < 0),
               grid = ifelse(has_grid, "wide", "default"),
               grid_half = round(ifelse(has_grid, half, 20 * sdev), 5),
               open_at_edge = open, tries = tries, status = "ok",
               stringsAsFactors = FALSE)
  }, error = function(e) {
    data.frame(margin = m, tag = tag, date = NA, arm = NA, Mbar = Mbar, theta = NA,
               sd = NA, lb = NA, ub = NA, att_pct = NA, lb_pct = NA, ub_pct = NA,
               excludes_zero = NA, grid = NA, grid_half = NA, open_at_edge = NA,
               tries = NA,
               status = paste0("error: ", gsub("[\r\n,]", " ", conditionMessage(e))),
               stringsAsFactors = FALSE)
  })

  if (row$status == "ok") {
    cat(sprintf("%+.1f%%  [%+.1f%%, %+.1f%%]%s\n", row$att_pct, row$lb_pct, row$ub_pct,
                ifelse(row$open_at_edge, "  OPEN AT GRID EDGE", "")))
  } else cat(row$status, "\n")

  if (is_corner) {
    ok <- (row$status == "ok") && isTRUE(row$ub < 0)
    cat(sprintf("VALIDATION (cornerstone must exclude zero at Mbar = 1): %s\n\n",
                ifelse(ok, "PASS", "FAIL")))
    if (!ok) stop("validation failed; nothing further was run. Report this output.")
  }
  write.table(row, out_csv, sep = ",", row.names = FALSE,
              col.names = !file.exists(out_csv), append = file.exists(out_csv),
              qmethod = "double")
}
mins <- as.numeric(difftime(Sys.time(), t_start, units = "mins"))
cat(sprintf("\nFINISHED in %.0f minutes. Wrote %s\n", mins, out_csv))
