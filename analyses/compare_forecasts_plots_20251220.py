"""Generate visualizations comparing forecasts from different GBQR model variants for 2025-12-20."""

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from pathlib import Path
from itertools import combinations

# Setup
model_output_dir = Path(__file__).parent.parent / "model-output"
plot_dir = Path(__file__).parent / "plots"
plot_dir.mkdir(exist_ok=True)
ref_date = "2025-12-20"

# Only these 3 models completed successfully
models = ["gbqr", "gbqr_ili", "gbqr_flusurv"]
model_labels = {
    "gbqr": "MCHub only",
    "gbqr_ili": "MCHub+ILI",
    "gbqr_flusurv": "MCHub+FluSurv"
}

# Load all forecasts
forecasts = {}
for model in models:
    file_path = model_output_dir / f"UMass-{model}" / f"{ref_date}-UMass-{model}.csv"
    if file_path.exists():
        forecasts[model] = pd.read_csv(file_path)

# Extract median forecasts
medians = {}
for model, df in forecasts.items():
    median_df = df[df['output_type_id'] == 0.5].copy()
    median_df = median_df[['location', 'horizon', 'target_end_date', 'value']]
    median_df = median_df.rename(columns={'value': model})
    medians[model] = median_df

merged = medians[models[0]].copy()
for model in models[1:]:
    merged = merged.merge(medians[model], on=['location', 'horizon', 'target_end_date'], how='outer')

# Set style
plt.style.use('seaborn-v0_8-whitegrid')

# Figure 1: Correlation heatmap
fig, ax = plt.subplots(figsize=(8, 6))
corr_matrix = merged[models].corr()
sns.heatmap(corr_matrix, annot=True, fmt='.3f', cmap='RdYlGn', vmin=0.9, vmax=1.0,
            square=True, ax=ax, xticklabels=[model_labels[m] for m in models],
            yticklabels=[model_labels[m] for m in models])
ax.set_title(f'Correlation Between Model Median Predictions\n({ref_date})', fontsize=14, fontweight='bold')
plt.tight_layout()
plt.savefig(plot_dir / f'{ref_date}-correlation_heatmap.png', dpi=150, bbox_inches='tight')
plt.close()
print(f"Saved {ref_date}-correlation_heatmap.png")

# Figure 2: Pairwise scatter plots
fig, axes = plt.subplots(1, 3, figsize=(15, 5))
comparisons = [
    ('gbqr', 'gbqr_flusurv'),
    ('gbqr', 'gbqr_ili'),
    ('gbqr_ili', 'gbqr_flusurv')
]

for ax, (m1, m2) in zip(axes.flat, comparisons):
    ax.scatter(merged[m1], merged[m2], alpha=0.5, s=20)
    max_val = max(merged[m1].max(), merged[m2].max())
    ax.plot([0, max_val], [0, max_val], 'r--', alpha=0.7, label='y=x')
    ax.set_xlabel(model_labels[m1], fontsize=10)
    ax.set_ylabel(model_labels[m2], fontsize=10)
    corr = merged[m1].corr(merged[m2])
    ax.set_title(f'r = {corr:.3f}', fontsize=11)
    ax.set_xlim(0, max_val * 1.05)
    ax.set_ylim(0, max_val * 1.05)

plt.suptitle(f'Pairwise Comparison of Median Predictions ({ref_date})', fontsize=14, fontweight='bold', y=1.02)
plt.tight_layout()
plt.savefig(plot_dir / f'{ref_date}-pairwise_scatter.png', dpi=150, bbox_inches='tight')
plt.close()
print(f"Saved {ref_date}-pairwise_scatter.png")

# Figure 3: Model predictions by horizon (boxplots)
fig, axes = plt.subplots(1, 4, figsize=(16, 5), sharey=True)
horizons = sorted(merged['horizon'].unique())
for i, horizon in enumerate(horizons):
    horizon_data = merged[merged['horizon'] == horizon][models]
    horizon_data.columns = [model_labels[m] for m in models]
    horizon_data_melted = horizon_data.melt(var_name='Model', value_name='Prediction')
    sns.boxplot(data=horizon_data_melted, x='Model', y='Prediction', ax=axes[i], palette='Set2')
    axes[i].set_title(f'Horizon {horizon}', fontsize=12, fontweight='bold')
    axes[i].tick_params(axis='x', rotation=45)
    if i > 0:
        axes[i].set_ylabel('')

plt.suptitle(f'Distribution of Median Predictions by Horizon ({ref_date})', fontsize=14, fontweight='bold', y=1.02)
plt.tight_layout()
plt.savefig(plot_dir / f'{ref_date}-predictions_by_horizon.png', dpi=150, bbox_inches='tight')
plt.close()
print(f"Saved {ref_date}-predictions_by_horizon.png")

# Figure 4: Model disagreement by location
merged['model_std'] = merged[models].std(axis=1)
loc_disagreement = merged.groupby('location')['model_std'].mean().sort_values(ascending=False)

fig, ax = plt.subplots(figsize=(14, 8))
colors = ['#e74c3c' if v > 0.4 else '#3498db' for v in loc_disagreement.values]
bars = ax.barh(range(len(loc_disagreement)), loc_disagreement.values, color=colors)
ax.set_yticks(range(len(loc_disagreement)))
ax.set_yticklabels(loc_disagreement.index, fontsize=8)
ax.set_xlabel('Mean Std Deviation Across Models', fontsize=11)
ax.set_title(f'Model Disagreement by Location ({ref_date})\n(Higher = more disagreement between models)', fontsize=13, fontweight='bold')
ax.axvline(x=0.4, color='gray', linestyle='--', alpha=0.7, label='High disagreement threshold')
ax.invert_yaxis()
plt.tight_layout()
plt.savefig(plot_dir / f'{ref_date}-disagreement_by_location.png', dpi=150, bbox_inches='tight')
plt.close()
print(f"Saved {ref_date}-disagreement_by_location.png")

# Figure 5: Mean predictions by model (bar chart)
fig, ax = plt.subplots(figsize=(8, 6))
means = merged[models].mean()
stds = merged[models].std()
x = range(len(models))
bars = ax.bar(x, means.values, yerr=stds.values, capsize=5, color='steelblue', alpha=0.8)
ax.set_xticks(x)
ax.set_xticklabels([model_labels[m] for m in models], rotation=45, ha='right')
ax.set_ylabel('Mean Median Prediction (± std)', fontsize=11)
ax.set_title(f'Mean Predictions Across All Locations and Horizons ({ref_date})', fontsize=13, fontweight='bold')
for i, (mean, std) in enumerate(zip(means.values, stds.values)):
    ax.annotate(f'{mean:.2f}', xy=(i, mean + std + 0.1), ha='center', fontsize=9)
plt.tight_layout()
plt.savefig(plot_dir / f'{ref_date}-mean_predictions_by_model.png', dpi=150, bbox_inches='tight')
plt.close()
print(f"Saved {ref_date}-mean_predictions_by_model.png")

# Figure 6: Prediction interval widths
fig, axes = plt.subplots(1, 2, figsize=(12, 5))

# 95% PI
pi95_widths = {}
for model, df in forecasts.items():
    lower = df[df['output_type_id'] == 0.025][['location', 'horizon', 'value']].rename(columns={'value': 'lower'})
    upper = df[df['output_type_id'] == 0.975][['location', 'horizon', 'value']].rename(columns={'value': 'upper'})
    pi_df = lower.merge(upper, on=['location', 'horizon'])
    pi95_widths[model] = pi_df['upper'] - pi_df['lower']

pi95_df = pd.DataFrame(pi95_widths)
pi95_df.columns = [model_labels[m] for m in models]
pi95_melted = pi95_df.melt(var_name='Model', value_name='Width')
sns.boxplot(data=pi95_melted, x='Model', y='Width', ax=axes[0], palette='Set3')
axes[0].set_title('95% Prediction Interval Width', fontsize=12, fontweight='bold')
axes[0].tick_params(axis='x', rotation=45)

# 50% PI
pi50_widths = {}
for model, df in forecasts.items():
    lower = df[df['output_type_id'] == 0.25][['location', 'horizon', 'value']].rename(columns={'value': 'lower'})
    upper = df[df['output_type_id'] == 0.75][['location', 'horizon', 'value']].rename(columns={'value': 'upper'})
    pi_df = lower.merge(upper, on=['location', 'horizon'])
    pi50_widths[model] = pi_df['upper'] - pi_df['lower']

pi50_df = pd.DataFrame(pi50_widths)
pi50_df.columns = [model_labels[m] for m in models]
pi50_melted = pi50_df.melt(var_name='Model', value_name='Width')
sns.boxplot(data=pi50_melted, x='Model', y='Width', ax=axes[1], palette='Set3')
axes[1].set_title('50% Prediction Interval Width', fontsize=12, fontweight='bold')
axes[1].tick_params(axis='x', rotation=45)

plt.suptitle(f'Uncertainty Comparison Across Models ({ref_date})', fontsize=14, fontweight='bold', y=1.02)
plt.tight_layout()
plt.savefig(plot_dir / f'{ref_date}-prediction_interval_widths.png', dpi=150, bbox_inches='tight')
plt.close()
print(f"Saved {ref_date}-prediction_interval_widths.png")

# Figure 7: Difference from MCHub-only model
fig, axes = plt.subplots(1, 2, figsize=(12, 5))
other_models = [m for m in models if m != 'gbqr']

for ax, model in zip(axes.flat, other_models):
    diff = merged[model] - merged['gbqr']
    ax.hist(diff, bins=50, alpha=0.7, color='steelblue', edgecolor='black')
    ax.axvline(x=0, color='red', linestyle='--', alpha=0.7)
    ax.axvline(x=diff.mean(), color='green', linestyle='-', alpha=0.7, label=f'Mean: {diff.mean():.3f}')
    ax.set_xlabel('Difference from MCHub-only', fontsize=10)
    ax.set_ylabel('Frequency', fontsize=10)
    ax.set_title(f'{model_labels[model]} - MCHub only', fontsize=11, fontweight='bold')
    ax.legend(fontsize=8)

plt.suptitle(f'Difference in Predictions Relative to MCHub-only Model ({ref_date})', fontsize=14, fontweight='bold', y=1.02)
plt.tight_layout()
plt.savefig(plot_dir / f'{ref_date}-differences_from_gbqr.png', dpi=150, bbox_inches='tight')
plt.close()
print(f"Saved {ref_date}-differences_from_gbqr.png")

print(f"\nAll plots saved to {plot_dir}")
