#!/usr/bin/env Rscript
# Validate model output files using hubValidations
#
# Usage:
#   Rscript src/validate-forecast.R <file_path> [<file_path2> ...]
#
# Arguments:
#   file_path: Path relative to model-output/ directory
#              e.g., UMass-gbqr/2026-01-18-UMass-gbqr.csv
#
# Examples:
#   # Validate a single file
#   Rscript src/validate-forecast.R UMass-gbqr_weather/2025-12-13-UMass-gbqr_weather.csv
#
#   # Validate multiple files
#   Rscript src/validate-forecast.R \
#     UMass-gbqr/2026-01-18-UMass-gbqr.csv \
#     UMass-gbqr_weather/2026-01-18-UMass-gbqr_weather.csv
#
#   # Validate all files for a model
#   ls model-output/UMass-gbqr_weather/ | \
#     xargs -I{} Rscript src/validate-forecast.R UMass-gbqr_weather/{}
#
# Exit codes:
#   0 = all validations passed
#   1 = one or more validations failed
#
# Requires: hubValidations R package
#   install.packages("hubValidations",
#     repos = c("https://hubverse-org.r-universe.dev",
#               "https://cloud.r-project.org"))

library(hubValidations)

args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 1) {
  cat("Usage: Rscript src/validate-forecast.R <file_path> [<file_path2> ...]\n")
  cat("  file_path: relative to model-output/ directory\n")
  cat("  Example: Rscript src/validate-forecast.R UMass-gbqr/2026-01-18-UMass-gbqr.csv\n")
  quit(status = 1)
}

# Hub root is the repository root (run this script from repo root)
hub_path <- "."

any_failed <- FALSE

for (file_path in args) {
  cat(sprintf("\n=== Validating: %s ===\n\n", file_path))

  v <- validate_submission(
    hub_path = hub_path,
    file_path = file_path,
    skip_submit_window_check = TRUE
  )

  print(v)

  result <- tryCatch(
    {
      check_for_errors(v)
      cat(sprintf("\n  PASSED: %s\n", file_path))
      TRUE
    },
    error = function(e) {
      cat(sprintf("\n  FAILED: %s\n", file_path))
      FALSE
    }
  )

  if (!isTRUE(result)) {
    any_failed <- TRUE
  }
}

if (any_failed) {
  cat("\nSome validations failed.\n")
  quit(status = 1)
} else {
  cat("\nAll validations passed.\n")
  quit(status = 0)
}
