#!/usr/bin/env Rscript
# Evaluate forecast accuracy for gbqr vs gbqr_weather models
#
# This script uses hubEvals (v0.1.0+) to compute:
# - WIS (Weighted Interval Score)
# - MAE (Absolute Error of median)
# - 50% and 95% prediction interval coverage
#
# Metrics are computed on both natural and log scales using
# hubEvals::log_shift transformation (handles zeros gracefully).
#
# Usage:
#   Rscript analyses/evaluate_forecast_accuracy.R

library(dplyr)
library(tidyr)
library(readr)
library(hubEvals)
library(hubData)
library(ggplot2)

# Configuration
repo_root <- here::here()
target_data_url <- "https://raw.githubusercontent.com/reichlab/flu-metrocast/refs/heads/main/target-data/latest-data.csv"

# Models to compare
models <- c("gbqr", "gbqr_weather")

cat("Loading target data...\n")
target_data <- read_csv(target_data_url, show_col_types = FALSE) |>
  mutate(target_end_date = as.Date(target_end_date)) |>
  rename(observed = observation)

cat(sprintf("  Loaded %d observations\n", nrow(target_data)))

# Load all model outputs
cat("\nLoading model outputs...\n")
all_forecasts <- list()

for (model in models) {
  model_dir <- file.path(repo_root, "model-output", paste0("UMass-", model))
  files <- list.files(model_dir, pattern = "\\.csv$", full.names = TRUE)
  # Exclude feature importance files
  files <- files[!grepl("feature_importance", files)]

  cat(sprintf("  %s: %d files\n", model, length(files)))

  model_forecasts <- lapply(files, function(f) {
    read_csv(f, show_col_types = FALSE) |>
      mutate(
        model_id = paste0("UMass-", model),
        reference_date = as.Date(reference_date),
        target_end_date = as.Date(target_end_date),
        output_type_id = as.character(output_type_id)
      )
  }) |> bind_rows()

  all_forecasts[[model]] <- model_forecasts
}

forecasts <- bind_rows(all_forecasts)
cat(sprintf("\nTotal forecasts: %d rows\n", nrow(forecasts)))

# Merge with target data to get observations
cat("\nMerging forecasts with observations...\n")
forecasts_with_obs <- forecasts |>
  left_join(
    target_data |> select(location, target, target_end_date, observed),
    by = c("location", "target", "target_end_date")
  )

# Check for missing observations
missing_obs <- sum(is.na(forecasts_with_obs$observed))
cat(sprintf("  Forecasts with missing observations: %d (%.1f%%)\n",
            missing_obs, 100 * missing_obs / nrow(forecasts_with_obs)))

# Remove forecasts without observations (future dates)
forecasts_with_obs <- forecasts_with_obs |>
  filter(!is.na(observed))

cat(sprintf("  Forecasts with observations: %d\n", nrow(forecasts_with_obs)))

# Get unique reference dates with observations for both models
dates_with_data <- forecasts_with_obs |>
  group_by(reference_date, model_id) |>
  summarize(n = n(), .groups = "drop") |>
  pivot_wider(names_from = model_id, values_from = n) |>
  filter(!is.na(`UMass-gbqr`) & !is.na(`UMass-gbqr_weather`))

cat(sprintf("\nReference dates with data for both models: %d\n", nrow(dates_with_data)))
print(dates_with_data)

# Define metrics
quantile_metrics <- c("wis", "ae_median", "interval_coverage_50", "interval_coverage_95")

# Function to score forecasts (with optional log transformation)
score_forecasts <- function(data, use_log_transform = FALSE) {
  cat("\nScoring forecasts...\n")

  # Prepare model output table for hubEvals
  model_out_tbl <- data |>
    select(model_id, location, reference_date, horizon, target_end_date,
           target, output_type, output_type_id, value) |>
    as_model_out_tbl()

  # Prepare oracle (observed) output - needs specific format
  oracle_output <- data |>
    select(location, target_end_date, target, output_type, observed) |>
    distinct() |>
    mutate(output_type_id = NA_character_) |>
    rename(oracle_value = observed)

  # Score with optional log transformation
  # Note: use summarize = FALSE to preserve scale column, then summarize manually
  if (use_log_transform) {
    cat("  Computing scores on both natural and log scales...\n")
    scores <- score_model_out(
      model_out_tbl = model_out_tbl,
      oracle_output = oracle_output,
      metrics = quantile_metrics,
      by = c("model_id", "reference_date", "horizon", "location"),
      summarize = FALSE,
      transform = scoringutils::log_shift,
      transform_append = TRUE,
      transform_label = "log",
      offset = 1  # Handle zeros in data
    )
  } else {
    cat("  Computing scores on natural scale only...\n")
    scores <- score_model_out(
      model_out_tbl = model_out_tbl,
      oracle_output = oracle_output,
      metrics = quantile_metrics,
      by = c("model_id", "reference_date", "horizon", "location"),
      summarize = FALSE
    )
    scores$scale <- "natural"
  }

  return(scores)
}

# Score on both natural and log scales
cat("\n" , paste(rep("=", 60), collapse = ""))
cat("\nSCORING FORECASTS")
cat("\n", paste(rep("=", 60), collapse = ""), "\n")

all_scores <- tryCatch({
  score_forecasts(forecasts_with_obs, use_log_transform = TRUE)
}, error = function(e) {
  cat("Error scoring:\n")
  cat(e$message, "\n")
  print(e)
  NULL
})

if (is.null(all_scores)) {
  cat("No scores computed. Exiting.\n")
  quit(status = 1)
}

# Summary statistics
cat("\n", paste(rep("=", 60), collapse = ""))
cat("\nOVERALL SUMMARY BY MODEL")
cat("\n", paste(rep("=", 60), collapse = ""), "\n")

summary_by_model <- all_scores |>
  group_by(model_id, scale) |>
  summarize(
    mean_wis = mean(wis, na.rm = TRUE),
    median_wis = median(wis, na.rm = TRUE),
    mean_ae = mean(ae_median, na.rm = TRUE),
    median_ae = median(ae_median, na.rm = TRUE),
    coverage_50 = mean(interval_coverage_50, na.rm = TRUE) * 100,
    coverage_95 = mean(interval_coverage_95, na.rm = TRUE) * 100,
    n = n(),
    .groups = "drop"
  )

print(summary_by_model)

# Summary by horizon (both scales)
cat("\n", paste(rep("=", 60), collapse = ""))
cat("\nSUMMARY BY HORIZON")
cat("\n", paste(rep("=", 60), collapse = ""), "\n")

summary_by_horizon <- all_scores |>
  group_by(model_id, horizon, scale) |>
  summarize(
    mean_wis = mean(wis, na.rm = TRUE),
    mean_ae = mean(ae_median, na.rm = TRUE),
    coverage_50 = mean(interval_coverage_50, na.rm = TRUE) * 100,
    coverage_95 = mean(interval_coverage_95, na.rm = TRUE) * 100,
    .groups = "drop"
  ) |>
  arrange(scale, horizon, model_id)

print(summary_by_horizon)

# Summary by reference date (both scales)
cat("\n", paste(rep("=", 60), collapse = ""))
cat("\nSUMMARY BY REFERENCE DATE")
cat("\n", paste(rep("=", 60), collapse = ""), "\n")

summary_by_date <- all_scores |>
  group_by(model_id, reference_date, scale) |>
  summarize(
    mean_wis = mean(wis, na.rm = TRUE),
    mean_ae = mean(ae_median, na.rm = TRUE),
    coverage_50 = mean(interval_coverage_50, na.rm = TRUE) * 100,
    coverage_95 = mean(interval_coverage_95, na.rm = TRUE) * 100,
    .groups = "drop"
  ) |>
  arrange(scale, reference_date, model_id)

print(summary_by_date)

# Relative comparison
cat("\n", paste(rep("=", 60), collapse = ""))
cat("\nRELATIVE PERFORMANCE (gbqr_weather vs gbqr)")
cat("\n", paste(rep("=", 60), collapse = ""), "\n")

comparison <- summary_by_model |>
  pivot_wider(
    names_from = model_id,
    values_from = c(mean_wis, median_wis, mean_ae, median_ae, coverage_50, coverage_95, n)
  ) |>
  mutate(
    wis_pct_diff = (`mean_wis_UMass-gbqr_weather` - `mean_wis_UMass-gbqr`) / `mean_wis_UMass-gbqr` * 100,
    ae_pct_diff = (`mean_ae_UMass-gbqr_weather` - `mean_ae_UMass-gbqr`) / `mean_ae_UMass-gbqr` * 100
  )

cat("\nWIS percent difference (negative = weather is better):\n")
for (i in 1:nrow(comparison)) {
  cat(sprintf("  %s scale: %.1f%%\n", comparison$scale[i], comparison$wis_pct_diff[i]))
}

cat("\nMAE percent difference (negative = weather is better):\n")
for (i in 1:nrow(comparison)) {
  cat(sprintf("  %s scale: %.1f%%\n", comparison$scale[i], comparison$ae_pct_diff[i]))
}

# Save results
output_dir <- file.path(repo_root, "analyses")
scores_file <- file.path(output_dir, "forecast_evaluation_scores.csv")
summary_file <- file.path(output_dir, "forecast_evaluation_summary.csv")

write_csv(all_scores, scores_file)
write_csv(summary_by_model, summary_file)

cat(sprintf("\nSaved detailed scores to: %s\n", scores_file))
cat(sprintf("Saved summary to: %s\n", summary_file))

cat("\nDone!\n")
