"""Compare forecasts from different GBQR model variants for 2025-12-20."""

import pandas as pd
import numpy as np
from pathlib import Path
from itertools import combinations

# Load all forecast files
model_output_dir = Path(__file__).parent.parent / "model-output"
ref_date = "2025-12-20"

# Only these 3 models completed successfully for this date
# (gbqr_nhsn, gbqr_nssp, gbqr_5src failed due to data availability issues)
models = ["gbqr", "gbqr_ili", "gbqr_flusurv"]

# Load all forecasts
forecasts = {}
for model in models:
    file_path = model_output_dir / f"UMass-{model}" / f"{ref_date}-UMass-{model}.csv"
    if file_path.exists():
        df = pd.read_csv(file_path)
        forecasts[model] = df
        print(f"Loaded {model}: {len(df)} rows, {df['location'].nunique()} locations")

print("\n" + "="*80)
print(f"FORECAST COMPARISON ANALYSIS - Reference Date: {ref_date}")
print("="*80)
print("\nNote: gbqr_nhsn, gbqr_nssp, and gbqr_5src failed due to data availability issues")

# Extract median forecasts (quantile 0.5) for comparison
medians = {}
for model, df in forecasts.items():
    median_df = df[df['output_type_id'] == 0.5].copy()
    median_df = median_df[['location', 'horizon', 'target_end_date', 'value']]
    median_df = median_df.rename(columns={'value': model})
    medians[model] = median_df

# Merge all medians into one dataframe
merged = medians[models[0]].copy()
for model in models[1:]:
    merged = merged.merge(medians[model], on=['location', 'horizon', 'target_end_date'], how='outer')

print(f"\n1. MERGED DATASET: {len(merged)} location-horizon combinations")
print(f"   Locations: {merged['location'].nunique()}")
print(f"   Horizons: {sorted(merged['horizon'].unique())}")

# Correlation matrix
print("\n2. CORRELATION MATRIX (median predictions)")
print("-" * 60)
corr_matrix = merged[models].corr()
print(corr_matrix.round(4).to_string())

# Mean Absolute Differences between model pairs
print("\n3. MEAN ABSOLUTE DIFFERENCE (MAD) BETWEEN MODEL PAIRS")
print("-" * 60)
mad_results = []
for m1, m2 in combinations(models, 2):
    mad = np.abs(merged[m1] - merged[m2]).mean()
    mad_results.append({'Model 1': m1, 'Model 2': m2, 'MAD': mad})
mad_df = pd.DataFrame(mad_results).sort_values('MAD')
print(mad_df.to_string(index=False))

# Root Mean Square Difference
print("\n4. ROOT MEAN SQUARE DIFFERENCE (RMSD) BETWEEN MODEL PAIRS")
print("-" * 60)
rmsd_results = []
for m1, m2 in combinations(models, 2):
    rmsd = np.sqrt(((merged[m1] - merged[m2])**2).mean())
    rmsd_results.append({'Model 1': m1, 'Model 2': m2, 'RMSD': rmsd})
rmsd_df = pd.DataFrame(rmsd_results).sort_values('RMSD')
print(rmsd_df.to_string(index=False))

# Summary statistics per model
print("\n5. SUMMARY STATISTICS (median predictions)")
print("-" * 60)
summary_stats = merged[models].agg(['mean', 'std', 'min', 'max', 'median']).T
summary_stats.columns = ['Mean', 'Std', 'Min', 'Max', 'Median']
print(summary_stats.round(4).to_string())

# Differences by horizon
print("\n6. MEAN PREDICTIONS BY HORIZON")
print("-" * 60)
horizon_means = merged.groupby('horizon')[models].mean()
print(horizon_means.round(4).to_string())

# Standard deviation of predictions across models (measure of disagreement)
print("\n7. MODEL DISAGREEMENT (std across models per prediction)")
print("-" * 60)
merged['model_std'] = merged[models].std(axis=1)
merged['model_range'] = merged[models].max(axis=1) - merged[models].min(axis=1)
print(f"Mean std across models: {merged['model_std'].mean():.4f}")
print(f"Max std across models:  {merged['model_std'].max():.4f}")
print(f"Mean range across models: {merged['model_range'].mean():.4f}")
print(f"Max range across models:  {merged['model_range'].max():.4f}")

# Disagreement by horizon
print("\nDisagreement by horizon:")
print(merged.groupby('horizon')[['model_std', 'model_range']].mean().round(4).to_string())

# Top 10 locations with highest disagreement
print("\n8. LOCATIONS WITH HIGHEST MODEL DISAGREEMENT")
print("-" * 60)
loc_disagreement = merged.groupby('location')[['model_std', 'model_range']].mean().sort_values('model_std', ascending=False)
print("Top 10 locations by mean std across models:")
print(loc_disagreement.head(10).round(4).to_string())

# Compare uncertainty intervals (95% PI width)
print("\n9. PREDICTION INTERVAL WIDTH COMPARISON (95% PI)")
print("-" * 60)
pi_widths = {}
for model, df in forecasts.items():
    lower = df[df['output_type_id'] == 0.025][['location', 'horizon', 'value']].rename(columns={'value': 'lower'})
    upper = df[df['output_type_id'] == 0.975][['location', 'horizon', 'value']].rename(columns={'value': 'upper'})
    pi_df = lower.merge(upper, on=['location', 'horizon'])
    pi_df['width'] = pi_df['upper'] - pi_df['lower']
    pi_widths[model] = pi_df['width'].mean()

print("Mean 95% PI width by model:")
for model, width in sorted(pi_widths.items(), key=lambda x: x[1]):
    print(f"  {model:15s}: {width:.4f}")

# Compare 50% PI width
print("\n10. PREDICTION INTERVAL WIDTH COMPARISON (50% PI)")
print("-" * 60)
pi50_widths = {}
for model, df in forecasts.items():
    lower = df[df['output_type_id'] == 0.25][['location', 'horizon', 'value']].rename(columns={'value': 'lower'})
    upper = df[df['output_type_id'] == 0.75][['location', 'horizon', 'value']].rename(columns={'value': 'upper'})
    pi_df = lower.merge(upper, on=['location', 'horizon'])
    pi_df['width'] = pi_df['upper'] - pi_df['lower']
    pi50_widths[model] = pi_df['width'].mean()

print("Mean 50% PI width by model:")
for model, width in sorted(pi50_widths.items(), key=lambda x: x[1]):
    print(f"  {model:15s}: {width:.4f}")

# Pairwise agreement: % of predictions within 10% of each other
print("\n11. PAIRWISE AGREEMENT (% predictions within 10% relative difference)")
print("-" * 60)
agreement_results = []
for m1, m2 in combinations(models, 2):
    # Relative difference where both are non-zero
    mask = (merged[m1] != 0) & (merged[m2] != 0)
    rel_diff = np.abs(merged.loc[mask, m1] - merged.loc[mask, m2]) / ((merged.loc[mask, m1] + merged.loc[mask, m2]) / 2)
    pct_within_10 = (rel_diff < 0.1).mean() * 100
    pct_within_20 = (rel_diff < 0.2).mean() * 100
    agreement_results.append({'Model 1': m1, 'Model 2': m2, 'Within 10%': pct_within_10, 'Within 20%': pct_within_20})
agreement_df = pd.DataFrame(agreement_results).sort_values('Within 10%', ascending=False)
print(agreement_df.to_string(index=False))

# Model rankings by location (which model predicts highest/lowest)
print("\n12. MODEL TENDENCY (how often each model predicts highest/lowest)")
print("-" * 60)
model_cols = models
highest_counts = merged[model_cols].idxmax(axis=1).value_counts()
lowest_counts = merged[model_cols].idxmin(axis=1).value_counts()
tendency_df = pd.DataFrame({
    'Highest': highest_counts,
    'Lowest': lowest_counts
}).fillna(0).astype(int)
print(tendency_df.to_string())

print("\n" + "="*80)
print("END OF ANALYSIS")
print("="*80)
