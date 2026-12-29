#!/usr/bin/env Rscript
# Compare gbqr and gbqr_weather model forecasts

library(dplyr)
library(tidyr)
library(ggplot2)
library(readr)
library(lubridate)

# Paths
repo_root <- normalizePath("..")
ref_date <- as.Date("2026-02-07")

# Load forecasts
gbqr_file <- file.path(repo_root, "model-output/UMass-gbqr/2026-02-07-UMass-gbqr.csv")
gbqr_weather_file <- file.path(repo_root, "model-output/UMass-gbqr_weather/2026-02-07-UMass-gbqr_weather.csv")

cat("Loading forecasts...\n")
gbqr <- read_csv(gbqr_file, show_col_types = FALSE) |>
  mutate(model = "gbqr")
gbqr_weather <- read_csv(gbqr_weather_file, show_col_types = FALSE) |>
  mutate(model = "gbqr_weather")

# Combine
forecasts <- bind_rows(gbqr, gbqr_weather) |>
  mutate(
    reference_date = as.Date(reference_date),
    target_end_date = as.Date(target_end_date),
    output_type_id = as.numeric(output_type_id)
  )

# Pivot wider for each model
forecasts_wide <- forecasts |>
  pivot_wider(
    names_from = output_type_id,
    values_from = value,
    names_prefix = "q"
  )

# Load target data
target_data_url <- "https://raw.githubusercontent.com/reichlab/flu-metrocast/refs/heads/main/target-data/latest-data.csv"
target_data <- read_csv(target_data_url, show_col_types = FALSE) |>
  mutate(target_end_date = as.Date(target_end_date))

# Load locations
locations_file <- file.path(repo_root, "auxiliary-data/locations.csv")
locations <- read_csv(locations_file, show_col_types = FALSE)

# Select locations for comparison
summary_locs <- c(
  "boston", "denver", "houston", "minneapolis",
  "nyc", "clt-area", "massachusetts", "colorado"
)
summary_locs <- summary_locs[summary_locs %in% unique(forecasts_wide$location)]

# Filter data
comparison_forecasts <- forecasts_wide |>
  filter(location %in% summary_locs) |>
  left_join(locations |> select(location, location_name), by = "location") |>
  mutate(location_name = coalesce(location_name, location))

comparison_targets <- target_data |>
  filter(location %in% summary_locs) |>
  left_join(locations |> select(location, location_name), by = "location") |>
  mutate(location_name = coalesce(location_name, location))

# Date range
min_date <- min(comparison_forecasts$target_end_date) - 56
max_date <- max(comparison_forecasts$target_end_date)

comparison_targets_filtered <- comparison_targets |>
  filter(target_end_date >= min_date, target_end_date <= max_date)

# Create comparison plot
p <- ggplot() +
  # Observed data (black)
  geom_line(
    data = comparison_targets_filtered,
    aes(x = target_end_date, y = observation),
    color = "black", linewidth = 0.5
  ) +
  geom_point(
    data = comparison_targets_filtered,
    aes(x = target_end_date, y = observation),
    color = "black", size = 0.8
  ) +
  # 95% prediction interval
  geom_ribbon(
    data = comparison_forecasts,
    aes(x = target_end_date, ymin = q0.025, ymax = q0.975, fill = model),
    alpha = 0.15
  ) +
  # Median forecast line
  geom_line(
    data = comparison_forecasts,
    aes(x = target_end_date, y = q0.5, color = model),
    linewidth = 0.8
  ) +
  geom_point(
    data = comparison_forecasts,
    aes(x = target_end_date, y = q0.5, color = model),
    size = 2
  ) +
  # Reference date line
  geom_vline(
    xintercept = as.numeric(ref_date),
    linetype = "dashed", color = "gray50", alpha = 0.5
  ) +
  facet_wrap(~location_name, scales = "free_y", ncol = 2) +
  scale_color_manual(
    values = c("gbqr" = "steelblue", "gbqr_weather" = "darkorange"),
    labels = c("gbqr" = "GBQR (baseline)", "gbqr_weather" = "GBQR + Weather")
  ) +
  scale_fill_manual(
    values = c("gbqr" = "steelblue", "gbqr_weather" = "darkorange"),
    labels = c("gbqr" = "GBQR (baseline)", "gbqr_weather" = "GBQR + Weather")
  ) +
  labs(
    title = "Model Comparison: GBQR vs GBQR + Weather",
    subtitle = sprintf("Reference date: %s | Black = observed, colored = forecast (95%% CI)", ref_date),
    x = "Date",
    y = "ED visits (%)",
    color = "Model",
    fill = "Model"
  ) +
  theme_minimal() +
  theme(
    plot.title = element_text(face = "bold", size = 14),
    plot.subtitle = element_text(size = 10, color = "gray40"),
    strip.text = element_text(face = "bold", size = 10),
    axis.text.x = element_text(angle = 45, hjust = 1, size = 8),
    legend.position = "bottom"
  ) +
  scale_x_date(date_labels = "%b %d", date_breaks = "2 weeks")

# Save
output_file <- file.path(repo_root, "analyses/model_comparison_2026-02-07.png")
ggsave(output_file, p, width = 12, height = 10, dpi = 150)
cat(sprintf("Saved: %s\n", output_file))

# Also save PDF with all locations
cat("\nGenerating full PDF comparison...\n")
all_forecasts <- forecasts_wide |>
  left_join(locations |> select(location, location_name, state), by = "location") |>
  mutate(location_name = coalesce(location_name, location))

all_targets <- target_data |>
  filter(location %in% unique(forecasts_wide$location)) |>
  left_join(locations |> select(location, location_name, state), by = "location") |>
  mutate(location_name = coalesce(location_name, location)) |>
  filter(target_end_date >= min_date, target_end_date <= max_date)

states <- unique(all_forecasts$state) |> na.omit() |> sort()

pdf_file <- file.path(repo_root, "analyses/model_comparison_2026-02-07.pdf")
pdf(pdf_file, width = 14, height = 10)

for (state_name in states) {
  state_forecasts <- all_forecasts |> filter(state == state_name)
  state_targets <- all_targets |> filter(state == state_name)

  if (nrow(state_forecasts) == 0) next

  p_state <- ggplot() +
    geom_line(
      data = state_targets,
      aes(x = target_end_date, y = observation),
      color = "black", linewidth = 0.5
    ) +
    geom_point(
      data = state_targets,
      aes(x = target_end_date, y = observation),
      color = "black", size = 0.8
    ) +
    geom_ribbon(
      data = state_forecasts,
      aes(x = target_end_date, ymin = q0.025, ymax = q0.975, fill = model),
      alpha = 0.15
    ) +
    geom_line(
      data = state_forecasts,
      aes(x = target_end_date, y = q0.5, color = model),
      linewidth = 0.8
    ) +
    geom_point(
      data = state_forecasts,
      aes(x = target_end_date, y = q0.5, color = model),
      size = 2
    ) +
    geom_vline(
      xintercept = as.numeric(ref_date),
      linetype = "dashed", color = "gray50", alpha = 0.5
    ) +
    facet_wrap(~location_name, scales = "free_y", ncol = 3) +
    scale_color_manual(
      values = c("gbqr" = "steelblue", "gbqr_weather" = "darkorange"),
      labels = c("gbqr" = "GBQR (baseline)", "gbqr_weather" = "GBQR + Weather")
    ) +
    scale_fill_manual(
      values = c("gbqr" = "steelblue", "gbqr_weather" = "darkorange"),
      labels = c("gbqr" = "GBQR (baseline)", "gbqr_weather" = "GBQR + Weather")
    ) +
    labs(
      title = sprintf("%s - Model Comparison", state_name),
      subtitle = sprintf("Reference date: %s | Black = observed | GBQR (blue) vs GBQR+Weather (orange)", ref_date),
      x = "Date",
      y = "ED visits (%)",
      color = "Model",
      fill = "Model"
    ) +
    theme_minimal() +
    theme(
      plot.title = element_text(face = "bold", size = 14),
      plot.subtitle = element_text(size = 10, color = "gray40"),
      strip.text = element_text(face = "bold", size = 9),
      axis.text.x = element_text(angle = 45, hjust = 1, size = 7),
      legend.position = "bottom"
    ) +
    scale_x_date(date_labels = "%b %d", date_breaks = "2 weeks")

  print(p_state)
  cat(sprintf("  %s\n", state_name))
}

dev.off()
cat(sprintf("\nSaved: %s\n", pdf_file))

cat("\nDone!\n")
