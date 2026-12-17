#!/usr/bin/env Rscript
# =====================================================================
# e101_04_honestdid_incumbent.R
# ---------------------------------------------------------------------
# RStudio-friendly: just source() this. No command-line arguments.
# Runs relative-magnitudes (Mbar) sensitivity on the INCUMBENT/ENTRANT
# event-study paths in e101_honestdid_incumbent/ and writes
# e101_incumbent_honestdid_results.csv.
#
#   setwd("E:/Storage/Google Drive/Dissertation")
#   source("e101_04_honestdid_incumbent.R")
# =====================================================================

suppressMessages(library(HonestDiD))

hd_dir  <- "e101_honestdid_incumbent"        # <- the incumbent export folder
out_csv <- "e101_incumbent_honestdid_results.csv"
Mbarvec <- c(0, 0.5, 1, 1.5, 2)

beta_files <- list.files(hd_dir, pattern = "^betahat_.*\\.csv$", full.names = TRUE)
if (length(beta_files) == 0) stop(sprintf("no betahat_*.csv in %s", hd_dir))
cat(sprintf("HonestDiD (incumbent) on %d cells...\n", length(beta_files)))

out <- data.frame()
for (bf in beta_files) {
  tag <- sub("^betahat_", "", sub("\\.csv$", "", basename(bf)))
  cat(sprintf("  %-34s ... ", tag)); flush.console()
  sf <- file.path(hd_dir, paste0("sigma_", tag, ".csv"))
  if (!file.exists(sf)) { cat("no sigma\n"); next }

  bd    <- read.csv(bf)
  sigma <- as.matrix(read.csv(sf)); colnames(sigma) <- NULL
  betahat <- bd$beta
  numPre  <- sum(bd$rel <  0)
  numPost <- sum(bd$rel >= 0)
  if (numPre < 1 || numPost < 1 || nrow(sigma) != length(betahat)) { cat("shape\n"); next }

  l_vec   <- rep(1 / numPost, numPost)
  att_pct <- (exp(sum(l_vec * betahat[bd$rel >= 0])) - 1) * 100

  res  <- tryCatch(createSensitivityResults_relativeMagnitudes(
            betahat = betahat, sigma = sigma, numPrePeriods = numPre,
            numPostPeriods = numPost, l_vec = l_vec, Mbarvec = Mbarvec),
          error = function(e) NULL)
  orig <- tryCatch(constructOriginalCS(betahat = betahat, sigma = sigma,
            numPrePeriods = numPre, numPostPeriods = numPost, l_vec = l_vec),
          error = function(e) NULL)
  if (is.null(res) || is.null(orig)) { cat("skip (single-unit arm)\n"); next }

  excl <- (res$lb > 0) | (res$ub < 0)
  breakdown <- if (any(excl)) max(res$Mbar[excl]) else NA
  cat(sprintf("att %+.1f%%  breakdown %s\n", att_pct,
              ifelse(is.na(breakdown), "NA", sprintf("%.2f", breakdown))))

  parts <- strsplit(tag, "_")[[1]]             # date _ arm _ cohort
  out <- rbind(out, data.frame(
    date = parts[1], arm = parts[2], cohort = parts[3],
    att_pct = round(att_pct, 1),
    orig_lb = round((exp(orig$lb) - 1) * 100, 1),
    orig_ub = round((exp(orig$ub) - 1) * 100, 1),
    breakdown_Mbar = breakdown,
    stringsAsFactors = FALSE))
}

out <- out[order(out$arm, out$cohort, out$date), ]
write.csv(out, out_csv, row.names = FALSE)
cat("\n== Incumbent/entrant relative-magnitudes (Mbar) sensitivity ==\n\n")
print(out, row.names = FALSE)
cat(sprintf("\nwrote %s\n", out_csv))
