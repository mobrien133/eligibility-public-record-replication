#!/usr/bin/env Rscript
# =====================================================================
# e101_03_honestdid.R
# ---------------------------------------------------------------------
# Relative-magnitudes (Mbar) sensitivity for every event x arm event-study
# path exported by e101_03_estimate.py into e101_honestdid/.
#
# For each betahat/sigma pair this reports:
#   att_pct        average-post-period ATT (percent, from the fepois log coefs)
#   orig_lb/ub     the original 95% CI (no parallel-trends restriction)
#   breakdown_Mbar the LARGEST relative-magnitudes violation of parallel trends
#                  the effect survives before its robust CI includes zero
#
# Reading the breakdown, which IS the result for the trend-exposed cells:
#   NA           not distinguishable from zero even at Mbar = 0 (a clean null)
#   near 0        significant only if you assume ~no differential trend -> fragile
#   ~1           survives a violation the size of the observed pre-trend
#   > 1          survives a violation LARGER than the pre-trend -> credible effect
#
# Primary sensitivity is relative magnitudes (Mbar), matching the prior essays.
#
# Usage:  Rscript e101_03_honestdid.R  [path-to-e101_honestdid]
# =====================================================================

suppressMessages(library(HonestDiD))

args   <- commandArgs(trailingOnly = TRUE)
hd_dir <- if (length(args) >= 1) args[1] else "e101_honestdid"
Mbarvec <- c(0, 0.5, 1, 1.5, 2)              # coarse grid: locate the breakdown band fast

beta_files <- list.files(hd_dir, pattern = "^betahat_.*\\.csv$", full.names = TRUE)
if (length(beta_files) == 0) stop(sprintf("no betahat_*.csv in %s", hd_dir))
cat(sprintf("HonestDiD relative-magnitudes on %d event x arm cells...\n", length(beta_files)))

out <- data.frame()
for (bf in beta_files) {
  tag <- sub("^betahat_", "", sub("\\.csv$", "", basename(bf)))
  cat(sprintf("  %-28s ... ", tag)); flush.console()
  sf  <- file.path(hd_dir, paste0("sigma_", tag, ".csv"))
  if (!file.exists(sf)) { cat("no sigma\n"); next }
  
  bd    <- read.csv(bf)                       # rel, beta ; ascending rel, -1 omitted
  sigma <- as.matrix(read.csv(sf)); colnames(sigma) <- NULL
  betahat <- bd$beta
  numPre  <- sum(bd$rel <  0)
  numPost <- sum(bd$rel >= 0)
  if (numPre < 1 || numPost < 1 || nrow(sigma) != length(betahat)) next
  
  l_vec   <- rep(1 / numPost, numPost)        # average-post-period target
  att_log <- sum(l_vec * betahat[bd$rel >= 0])
  att_pct <- (exp(att_log) - 1) * 100
  
  res <- tryCatch(
    createSensitivityResults_relativeMagnitudes(
      betahat = betahat, sigma = sigma,
      numPrePeriods = numPre, numPostPeriods = numPost,
      l_vec = l_vec, Mbarvec = Mbarvec),
    error = function(e) NULL)
  orig <- tryCatch(
    constructOriginalCS(
      betahat = betahat, sigma = sigma,
      numPrePeriods = numPre, numPostPeriods = numPost, l_vec = l_vec),
    error = function(e) NULL)
  
  if (is.null(res) || is.null(orig)) {
    cat("skip (HonestDiD error; e.g. single-unit business arm)\n")
    next
  }
  
  excl <- (res$lb > 0) | (res$ub < 0)         # robust CI excludes zero
  breakdown <- if (any(excl)) max(res$Mbar[excl]) else NA
  cat(sprintf("att %+.1f%%  breakdown Mbar %s\n", att_pct,
              ifelse(is.na(breakdown), "NA", sprintf("%.2f", breakdown))))
  
  parts <- strsplit(tag, "_")[[1]]
  out <- rbind(out, data.frame(
    date           = parts[1],
    arm            = paste(parts[-1], collapse = "_"),
    att_pct        = round(att_pct, 1),
    orig_lb        = round((exp(orig$lb) - 1) * 100, 1),
    orig_ub        = round((exp(orig$ub) - 1) * 100, 1),
    breakdown_Mbar = breakdown,
    numPre = numPre, numPost = numPost,
    stringsAsFactors = FALSE))
}

out <- out[order(out$arm, out$date), ]
write.csv(out, file.path(hd_dir, "..", "e101_honestdid_results.csv"), row.names = FALSE)

cat("\n== Relative-magnitudes (Mbar) sensitivity ==\n")
cat("breakdown_Mbar = largest pre-trend violation the effect survives",
    "(NA = not significant even at Mbar=0)\n\n")
print(out, row.names = FALSE)
cat("\nInterpret: breakdown >= 1 means the effect survives a violation the size",
    "of the observed pre-trend.\nA court placebo should be NA or near 0.",
    "A real guidance effect should reach >= ~1.\n")