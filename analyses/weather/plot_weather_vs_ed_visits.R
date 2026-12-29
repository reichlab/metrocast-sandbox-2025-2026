#!/usr/bin/env Rscript
# Plot weather data overlaid with flu ED visit data
# All series are min-max rescaled to [0,1] for comparison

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

weather_file <- file.path(script_dir, "weather_by_hsa.csv")
repo_root <- normalizePath(file.path(script_dir, "../.."))
target_data_url <- "https://raw.githubusercontent.com/reichlab/flu-metrocast/refs/heads/main/target-data/latest-data.csv"
locations_file <- file.path(repo_root, "auxiliary-data", "locations.csv")
output_dir <- script_dir

cat("Loading data...\n")

# Load locations
locations <- read_csv(locations_file, show_col_types = FALSE)

# Load weather data
weather <- read_csv(weather_file, show_col_types = FALSE) |>
  mutate(week_end_date = as.Date(week_end_date)) |>
  select(location, week_end_date, temp_avg_f, humidity_abs_gm3, location_name, state_abb)

cat(sprintf("  Weather: %d obs for %d locations\n",
            nrow(weather), n_distinct(weather$location)))

# Load ED visit target data
target_data <- read_csv(target_data_url, show_col_types = FALSE) |>
  mutate(target_end_date = as.Date(target_end_date)) |>
  filter(grepl("Flu", target)) |>
  select(location, target_end_date, observation) |>
  rename(week_end_date = target_end_date, ed_visits_pct = observation)

cat(sprintf("  ED visits: %d obs for %d locations\n",
            nrow(target_data), n_distinct(target_data$location)))

# Find locations with both data sources
weather_locations <- unique(weather$location)
ed_locations <- unique(target_data$location)
common_locations <- intersect(weather_locations, ed_locations)

cat(sprintf("  Locations with both data: %d\n", length(common_locations)))

# Merge the datasets
combined <- weather |>
  inner_join(target_data, by = c("location", "week_end_date")) |>
  filter(!is.na(temp_avg_f), !is.na(ed_visits_pct))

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
    temp_scaled = rescale_01(temp_avg_f),
    humidity_scaled = rescale_01(humidity_abs_gm3),
    ed_scaled = rescale_01(ed_visits_pct),
    # Invert temperature (lower temp = higher flu risk)
    temp_inverted = 1 - temp_scaled
  ) |>
  ungroup()

# Pivot to long format for plotting
combined_long <- combined_scaled |>
  select(location, location_name, state_abb, week_end_date,
         temp_inverted, humidity_scaled, ed_scaled) |>
  pivot_longer(
    cols = c(temp_inverted, humidity_scaled, ed_scaled),
    names_to = "source",
    values_to = "value_scaled"
  ) |>
  mutate(
    source = case_when(
      source == "temp_inverted" ~ "Temperature (inverted)",
      source == "humidity_scaled" ~ "Abs. Humidity",
      source == "ed_scaled" ~ "ED Visits (%)",
      TRUE ~ source
    ),
    source = factor(source, levels = c("ED Visits (%)", "Temperature (inverted)", "Abs. Humidity"))
  )

# Function to plot one state
plot_state_comparison <- function(state_name, data, locations_df) {

  state_data <- data |>
    filter(state_abb == substr(state_name, 1, 2) |
           location_name %in% locations_df$location_name[locations_df$state == state_name])

  if (nrow(state_data) == 0) return(NULL)

  state_abb <- unique(state_data$state_abb)[1]
  n_locs <- n_distinct(state_data$location)

  ncol <- if (n_locs <= 2) 1 else if (n_locs <= 6) 2 else 3

  p <- ggplot(state_data, aes(x = week_end_date, y = value_scaled, color = source)) +
    geom_line(linewidth = 0.7, alpha = 0.8) +
    facet_wrap(~location_name, scales = "free_x", ncol = ncol) +
    scale_color_manual(
      values = c(
        "ED Visits (%)" = "firebrick",
        "Temperature (inverted)" = "steelblue",
        "Abs. Humidity" = "forestgreen"
      ),
      name = "Data Source"
    ) +
    labs(
      title = sprintf("%s - ED Visits vs Weather Covariates", state_name),
      subtitle = sprintf("All series min-max scaled to [0,1] | Temperature inverted (low=high) | %d locations", n_locs),
      x = "Date",
      y = "Scaled Value (0-1)",
      caption = "Red: ED visits % | Blue: Temperature (inverted, so peaks = cold) | Green: Absolute humidity"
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
pdf_file <- file.path(output_dir, "weather_vs_ed_visits_comparison.pdf")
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

# Calculate correlations between ED visits and weather
cat("\nCalculating correlations...\n")

correlations <- combined_scaled |>
  group_by(location, location_name, state_abb) |>
  summarize(
    n_obs = n(),
    cor_temp = cor(ed_scaled, temp_inverted, use = "complete.obs"),
    cor_humidity = cor(ed_scaled, humidity_scaled, use = "complete.obs"),
    .groups = "drop"
  ) |>
  arrange(desc(cor_temp))

cat("\nCorrelation Summary (ED visits vs inverted temperature):\n")
cat(sprintf("  Mean correlation: %.3f\n", mean(correlations$cor_temp, na.rm = TRUE)))
cat(sprintf("  Median correlation: %.3f\n", median(correlations$cor_temp, na.rm = TRUE)))
cat(sprintf("  Range: %.3f to %.3f\n",
            min(correlations$cor_temp, na.rm = TRUE),
            max(correlations$cor_temp, na.rm = TRUE)))

cat("\nCorrelation Summary (ED visits vs absolute humidity):\n")
cat(sprintf("  Mean correlation: %.3f\n", mean(correlations$cor_humidity, na.rm = TRUE)))
cat(sprintf("  Median correlation: %.3f\n", median(correlations$cor_humidity, na.rm = TRUE)))
cat(sprintf("  Range: %.3f to %.3f\n",
            min(correlations$cor_humidity, na.rm = TRUE),
            max(correlations$cor_humidity, na.rm = TRUE)))

# Save correlations
corr_file <- file.path(output_dir, "weather_ed_correlations.csv")
write_csv(correlations, corr_file)
cat(sprintf("\nSaved correlations: %s\n", corr_file))

# Correlation bar plot
p_corr <- correlations |>
  pivot_longer(cols = c(cor_temp, cor_humidity),
               names_to = "weather_var", values_to = "correlation") |>
  mutate(weather_var = case_when(
    weather_var == "cor_temp" ~ "Temperature (inverted)",
    weather_var == "cor_humidity" ~ "Absolute Humidity"
  )) |>
  ggplot(aes(x = reorder(location_name, correlation), y = correlation, fill = weather_var)) +
  geom_col(position = "dodge") +
  geom_hline(yintercept = 0, linetype = "dashed", color = "gray50") +
  coord_flip() +
  labs(
    title = "Correlation: Weather Variables vs ED Visit Percentage",
    subtitle = "Pearson correlation of min-max scaled time series",
    x = NULL,
    y = "Correlation",
    fill = "Weather Variable"
  ) +
  theme_minimal() +
  theme(
    plot.title = element_text(face = "bold"),
    axis.text.y = element_text(size = 6)
  ) +
  scale_fill_manual(values = c("Temperature (inverted)" = "steelblue",
                                "Absolute Humidity" = "forestgreen"))

corr_plot_file <- file.path(output_dir, "weather_ed_correlation_summary.png")
ggsave(corr_plot_file, p_corr, width = 12, height = 14, dpi = 150)
cat(sprintf("Saved: %s\n", corr_plot_file))

cat("\nTop 10 correlations (temperature):\n")
print(head(correlations |> select(location_name, state_abb, n_obs, cor_temp), 10))

cat("\nDone!\n")
