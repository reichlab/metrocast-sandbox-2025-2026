#!/usr/bin/env Rscript
# Plot wastewater Influenza A time series for MetroCast HSA locations
# Groups all locations by state on each page (similar to forecast plots)
# Usage: Rscript plot_wastewater_timeseries.R

library(dplyr)
library(tidyr)
library(ggplot2)
library(readr)
library(lubridate)

# Determine script directory
script_dir <- tryCatch(
  {
    dirname(normalizePath(sub(
      "--file=",
      "",
      grep("--file=", commandArgs(FALSE), value = TRUE)
    )))
  },
  error = function(e) getwd()
)

# Paths
wastewater_file <- file.path(script_dir, "wastewater_by_hsa.csv")
repo_root <- normalizePath(file.path(script_dir, "../.."))
locations_file <- file.path(repo_root, "auxiliary-data", "locations.csv")
output_dir <- script_dir

cat("Loading data...\n")
cat(sprintf("  Wastewater file: %s\n", wastewater_file))
cat(sprintf("  Locations file: %s\n", locations_file))

# Load data
locations <- read_csv(locations_file, show_col_types = FALSE)

wastewater <- read_csv(wastewater_file, show_col_types = FALSE) |>
  mutate(week_end_date = as.Date(week_end_date))

cat(sprintf("Loaded %d wastewater observations for %d locations\n",
            nrow(wastewater), n_distinct(wastewater$location)))

# Get date range
min_date <- min(wastewater$week_end_date)
max_date <- max(wastewater$week_end_date)
cat(sprintf("Date range: %s to %s\n", min_date, max_date))

# Function to plot all locations for a state on one page
plot_state_wastewater <- function(state_name, ww_df, locations_df) {

  # Get locations for this state that have wastewater data
  state_locs <- locations_df |>
    filter(state == state_name, location %in% unique(ww_df$location)) |>
    select(location, state, state_abb, location_name, original_location_code) |>
    # Put state-level first (original_location_code == "All"), then alphabetically
    arrange(desc(original_location_code == "All"), location_name)

  if (nrow(state_locs) == 0) {
    return(NULL)
  }

  loc_list <- state_locs$location
  n_locs <- length(loc_list)
  state_abb <- state_locs$state_abb[1]

  # Prepare wastewater data
  state_ww <- ww_df |>
    filter(location %in% loc_list) |>
    # location_name already in ww_df, just convert to factor with correct ordering
    mutate(
      location_name = factor(location_name, levels = state_locs$location_name)
    )

  # Determine grid layout
  ncol <- if (n_locs <= 2) {
    1
  } else if (n_locs <= 6) {
    2
  } else {
    3
  }

  # Build plot
  p <- ggplot(state_ww, aes(x = week_end_date, y = flu_ww_conc)) +
    # Area under curve for visual weight
    geom_area(fill = "steelblue", alpha = 0.2) +
    # Line
    geom_line(color = "steelblue", linewidth = 0.6) +
    # Points
    geom_point(color = "steelblue", size = 0.8, alpha = 0.6) +
    # Facet by location
    facet_wrap(~location_name, scales = "free_y", ncol = ncol) +
    # Labels
    labs(
      title = sprintf(
        "%s (%s) - Influenza A Wastewater Concentrations",
        state_name,
        state_abb
      ),
      subtitle = sprintf(
        "CDC NWSS Data | %d location%s",
        n_locs,
        if (n_locs > 1) "s" else ""
      ),
      x = "Date",
      y = "Flu A concentration (copies/L)",
      caption = "Data: CDC National Wastewater Surveillance System (NWSS) | Aggregated to HSA level by population-weighted mean"
    ) +
    theme_minimal() +
    theme(
      plot.title = element_text(face = "bold", size = 14),
      plot.subtitle = element_text(size = 10, color = "gray40"),
      strip.text = element_text(face = "bold", size = 9),
      axis.text.x = element_text(angle = 45, hjust = 1, size = 7),
      axis.text.y = element_text(size = 7),
      plot.caption = element_text(size = 8, color = "gray50")
    ) +
    scale_x_date(date_labels = "%b %Y", date_breaks = "3 months") +
    scale_y_continuous(labels = scales::comma)

  return(p)
}

# Get unique states from wastewater data
ww_locations <- unique(wastewater$location)
states <- locations |>
  filter(location %in% ww_locations) |>
  pull(state) |>
  unique() |>
  sort()

cat(sprintf("\nFound %d states with wastewater data\n", length(states)))

# Generate PDF with one page per state
cat("\nGenerating state-grouped PDF...\n")
pdf_file <- file.path(output_dir, "wastewater_by_hsa_timeseries.pdf")
pdf(pdf_file, width = 14, height = 10)

for (state_name in states) {
  cat(sprintf("  %s\n", state_name))
  p <- plot_state_wastewater(state_name, wastewater, locations)
  if (!is.null(p)) {
    print(p)
  }
}

dev.off()
cat(sprintf("\nSaved: %s\n", pdf_file))

# Create summary plot with coverage information
cat("\nGenerating coverage summary plot...\n")

# Calculate coverage stats by location
coverage_stats <- wastewater |>
  group_by(location, location_name, state_abb) |>
  summarize(
    n_weeks = n(),
    mean_coverage_pct = mean(coverage_pct, na.rm = TRUE),
    mean_conc = mean(flu_ww_conc, na.rm = TRUE),
    max_conc = max(flu_ww_conc, na.rm = TRUE),
    min_date = min(week_end_date),
    max_date = max(week_end_date),
    .groups = "drop"
  ) |>
  arrange(state_abb, desc(mean_coverage_pct))

# Bar plot of coverage by location
p_coverage <- ggplot(coverage_stats, aes(x = reorder(location_name, mean_coverage_pct), y = mean_coverage_pct)) +
  geom_col(fill = "steelblue", alpha = 0.7) +
  geom_hline(yintercept = 50, linetype = "dashed", color = "red", alpha = 0.5) +
  coord_flip() +
  facet_wrap(~state_abb, scales = "free_y", ncol = 3) +
  labs(
    title = "Wastewater Population Coverage by HSA Location",
    subtitle = "Mean % of HSA population served by wastewater sampling sites",
    x = NULL,
    y = "Mean coverage (%)",
    caption = "Red dashed line = 50% coverage threshold"
  ) +
  theme_minimal() +
  theme(
    plot.title = element_text(face = "bold", size = 14),
    strip.text = element_text(face = "bold", size = 9),
    axis.text.y = element_text(size = 6)
  )

coverage_file <- file.path(output_dir, "wastewater_coverage_summary.png")
ggsave(coverage_file, p_coverage, width = 16, height = 12, dpi = 150)
cat(sprintf("Saved: %s\n", coverage_file))

# Print summary statistics
cat("\n")
cat("=" |> rep(60) |> paste(collapse = ""))
cat("\nSUMMARY STATISTICS\n")
cat("=" |> rep(60) |> paste(collapse = ""))
cat("\n")

cat(sprintf("Total HSAs with wastewater data: %d\n", n_distinct(wastewater$location)))
cat(sprintf("Total observations: %d\n", nrow(wastewater)))
cat(sprintf("Date range: %s to %s\n", min_date, max_date))

cat("\nBy state:\n")
state_summary <- wastewater |>
  group_by(state_abb) |>
  summarize(
    n_hsas = n_distinct(location),
    n_obs = n(),
    mean_cov = mean(coverage_pct, na.rm = TRUE),
    .groups = "drop"
  ) |>
  arrange(desc(n_hsas))

for (i in 1:nrow(state_summary)) {
  row <- state_summary[i, ]
  cat(sprintf("  %s: %d HSAs, %d obs, %.1f%% mean coverage\n",
              row$state_abb, row$n_hsas, row$n_obs, row$mean_cov))
}

cat("\nDone!\n")
