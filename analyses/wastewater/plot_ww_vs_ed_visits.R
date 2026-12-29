#!/usr/bin/env Rscript
# Plot wastewater data overlaid with flu ED visit data
# Both series are min-max rescaled to [0,1] for comparison

library(dplyr)
library(tidyr)
library(ggplot2)
library(readr)
library(lubridate)

# Paths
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

wastewater_file <- file.path(script_dir, "wastewater_by_hsa.csv")
repo_root <- normalizePath(file.path(script_dir, "../.."))
target_data_url <- "https://raw.githubusercontent.com/reichlab/flu-metrocast/refs/heads/main/target-data/latest-data.csv"
locations_file <- file.path(repo_root, "auxiliary-data", "locations.csv")
output_dir <- script_dir

cat("Loading data...\n")

# Load locations
locations <- read_csv(locations_file, show_col_types = FALSE)

# Load wastewater data
wastewater <- read_csv(wastewater_file, show_col_types = FALSE) |>
  mutate(week_end_date = as.Date(week_end_date)) |>
  select(location, week_end_date, flu_ww_conc, location_name, state_abb)

cat(sprintf("  Wastewater: %d obs for %d locations\n",
            nrow(wastewater), n_distinct(wastewater$location)))

# Load ED visit target data
target_data <- read_csv(target_data_url, show_col_types = FALSE) |>
  mutate(target_end_date = as.Date(target_end_date)) |>
  filter(grepl("Flu", target)) |>  # Filter to flu targets
  select(location, target_end_date, observation) |>
  rename(week_end_date = target_end_date, ed_visits_pct = observation)

cat(sprintf("  ED visits: %d obs for %d locations\n",
            nrow(target_data), n_distinct(target_data$location)))

# Find locations with both data sources
ww_locations <- unique(wastewater$location)
ed_locations <- unique(target_data$location)
common_locations <- intersect(ww_locations, ed_locations)

cat(sprintf("  Locations with both data: %d\n", length(common_locations)))

# Merge the datasets
combined <- wastewater |>
  inner_join(target_data, by = c("location", "week_end_date")) |>
  filter(!is.na(flu_ww_conc), !is.na(ed_visits_pct))

cat(sprintf("  Combined observations: %d\n", nrow(combined)))

# Min-max rescale function
rescale_01 <- function(x) {
  if (all(is.na(x))) return(x)
  rng <- range(x, na.rm = TRUE)
  if (rng[1] == rng[2]) return(rep(0.5, length(x)))
  (x - rng[1]) / (rng[2] - rng[1])
}

# Rescale within each location
combined_scaled <- combined |>
  group_by(location) |>
  mutate(
    ww_scaled = rescale_01(flu_ww_conc),
    ed_scaled = rescale_01(ed_visits_pct)
  ) |>
  ungroup()

# Pivot to long format for plotting
combined_long <- combined_scaled |>
  select(location, location_name, state_abb, week_end_date, ww_scaled, ed_scaled) |>
  pivot_longer(
    cols = c(ww_scaled, ed_scaled),
    names_to = "source",
    values_to = "value_scaled"
  ) |>
  mutate(
    source = case_when(
      source == "ww_scaled" ~ "Wastewater (Flu A)",
      source == "ed_scaled" ~ "ED Visits (%)",
      TRUE ~ source
    )
  )

# Function to plot one state
plot_state_comparison <- function(state_name, data, locations_df) {

  state_data <- data |>
    filter(state_abb == substr(state_name, 1, 2) |
           location_name %in% locations_df$location_name[locations_df$state == state_name])

  if (nrow(state_data) == 0) return(NULL)

  # Get state abbreviation
  state_abb <- unique(state_data$state_abb)[1]
  n_locs <- n_distinct(state_data$location)

  # Determine layout
  ncol <- if (n_locs <= 2) 1 else if (n_locs <= 6) 2 else 3

  p <- ggplot(state_data, aes(x = week_end_date, y = value_scaled, color = source)) +
    geom_line(linewidth = 0.7, alpha = 0.8) +
    facet_wrap(~location_name, scales = "free_x", ncol = ncol) +
    scale_color_manual(
      values = c("Wastewater (Flu A)" = "steelblue", "ED Visits (%)" = "firebrick"),
      name = "Data Source"
    ) +
    labs(
      title = sprintf("%s - Wastewater vs ED Visits Comparison", state_name),
      subtitle = sprintf("Both series min-max scaled to [0,1] | %d locations", n_locs),
      x = "Date",
      y = "Scaled Value (0-1)",
      caption = "Blue: Wastewater Flu A concentration | Red: ED visits percentage"
    ) +
    theme_minimal() +
    theme(
      plot.title = element_text(face = "bold", size = 14),
      plot.subtitle = element_text(size = 10, color = "gray40"),
      strip.text = element_text(face = "bold", size = 9),
      axis.text.x = element_text(angle = 45, hjust = 1, size = 7),
      legend.position = "bottom",
      plot.caption = element_text(size = 8, color = "gray50")
    ) +
    scale_x_date(date_labels = "%b %Y", date_breaks = "3 months")

  return(p)
}

# Get unique states
states <- combined_long |>
  left_join(locations |> select(location, state), by = "location") |>
  pull(state) |>
  unique() |>
  na.omit() |>
  sort()

cat(sprintf("\nGenerating comparison plots for %d states...\n", length(states)))

# Generate PDF
pdf_file <- file.path(output_dir, "wastewater_vs_ed_visits_comparison.pdf")
pdf(pdf_file, width = 14, height = 10)

for (state_name in states) {
  cat(sprintf("  %s\n", state_name))
  p <- plot_state_comparison(state_name, combined_long, locations)
  if (!is.null(p)) {
    print(p)
  }
}

dev.off()
cat(sprintf("\nSaved: %s\n", pdf_file))

# Also create a summary correlation plot
cat("\nCalculating correlations...\n")

correlations <- combined_scaled |>
  group_by(location, location_name, state_abb) |>
  summarize(
    n_obs = n(),
    correlation = cor(ww_scaled, ed_scaled, use = "complete.obs"),
    .groups = "drop"
  ) |>
  arrange(desc(correlation))

cat("\nCorrelation Summary:\n")
cat(sprintf("  Mean correlation: %.3f\n", mean(correlations$correlation, na.rm = TRUE)))
cat(sprintf("  Median correlation: %.3f\n", median(correlations$correlation, na.rm = TRUE)))
cat(sprintf("  Range: %.3f to %.3f\n",
            min(correlations$correlation, na.rm = TRUE),
            max(correlations$correlation, na.rm = TRUE)))

# Save correlations
corr_file <- file.path(output_dir, "wastewater_ed_correlations.csv")
write_csv(correlations, corr_file)
cat(sprintf("\nSaved correlations: %s\n", corr_file))

# Correlation bar plot
p_corr <- ggplot(correlations, aes(x = reorder(location_name, correlation), y = correlation, fill = state_abb)) +
  geom_col() +
  geom_hline(yintercept = 0, linetype = "dashed", color = "gray50") +
  coord_flip() +
  labs(
    title = "Correlation: Wastewater Flu A vs ED Visit Percentage",
    subtitle = "Pearson correlation of min-max scaled time series",
    x = NULL,
    y = "Correlation",
    fill = "State"
  ) +
  theme_minimal() +
  theme(
    plot.title = element_text(face = "bold"),
    axis.text.y = element_text(size = 7)
  ) +
  scale_fill_viridis_d()

corr_plot_file <- file.path(output_dir, "wastewater_ed_correlation_summary.png")
ggsave(corr_plot_file, p_corr, width = 10, height = 12, dpi = 150)
cat(sprintf("Saved: %s\n", corr_plot_file))

cat("\nTop 10 correlations:\n")
print(head(correlations, 10))

cat("\nDone!\n")
