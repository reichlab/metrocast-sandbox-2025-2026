#!/usr/bin/env python3
"""
Plot transformed data with seasons overlaid for each data source.

Shows the effect of power transform and scale/center normalization,
with all seasons aligned by season_week for visual comparison.
"""

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# Add the src directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from iddata.loader import DiseaseDataLoader


def load_mchub_data(hub_root: Path) -> pd.DataFrame:
    """Load MCHub target data."""
    df = pd.read_csv(hub_root / "target-data" / "latest-data.csv")
    df["wk_end_date"] = pd.to_datetime(df["target_end_date"])
    df = df.rename(columns={"observation": "inc"})
    df["source"] = "MCHub"

    # Add season info using pymmwr
    import pymmwr
    def date_to_season(date):
        ew = pymmwr.date_to_epiweek(date)
        if ew.week >= 40:
            return f"{ew.year}/{str(ew.year + 1)[2:]}"
        else:
            return f"{ew.year - 1}/{str(ew.year)[2:]}"

    def date_to_season_week(date):
        ew = pymmwr.date_to_epiweek(date)
        if ew.week >= 40:
            return ew.week - 39
        else:
            return ew.week + 13

    df["season"] = df["wk_end_date"].apply(lambda x: date_to_season(x.date()))
    df["season_week"] = df["wk_end_date"].apply(lambda x: date_to_season_week(x.date()))

    return df[["location", "source", "wk_end_date", "season", "season_week", "inc"]].drop_duplicates()


def load_all_sources(hub_root: Path) -> dict:
    """Load data from all 5 sources."""
    sources = {}

    loader = DiseaseDataLoader()

    # MCHub
    print("  Loading MCHub...")
    df = load_mchub_data(hub_root)
    sources["MCHub"] = df

    # ILINet
    print("  Loading ILINet...")
    df = loader.load_ilinet(scale_to_positive=False, drop_pandemic_seasons=False)
    df["source"] = "ILINet"
    sources["ILINet"] = df[["location", "source", "wk_end_date", "season", "season_week", "inc"]].drop_duplicates()

    # FluSurvNet
    print("  Loading FluSurvNet...")
    df = loader.load_flusurv_rates(burden_adj=False)
    df["source"] = "FluSurvNet"
    sources["FluSurvNet"] = df[["location", "source", "wk_end_date", "season", "season_week", "inc"]].drop_duplicates()

    # NHSN
    print("  Loading NHSN...")
    df = loader.load_nhsn(disease="flu", drop_pandemic_seasons=False)
    df["source"] = "NHSN"
    sources["NHSN"] = df[["location", "source", "wk_end_date", "season", "season_week", "inc"]].drop_duplicates()

    # NSSP
    print("  Loading NSSP...")
    df = loader.load_nssp(disease="flu", drop_pandemic_seasons=False)
    df["source"] = "NSSP"
    sources["NSSP"] = df[["location", "source", "wk_end_date", "season", "season_week", "inc"]].drop_duplicates()

    return sources


def apply_transforms(df: pd.DataFrame) -> pd.DataFrame:
    """Apply power transform and scale/center normalization."""
    df = df.copy()

    # Drop rows with missing inc
    df = df.dropna(subset=["inc"])

    # Power transform (4th root)
    df["inc_trans"] = (df["inc"] + 0.01) ** 0.25

    # Compute scale factor (95th percentile of in-season values) per location
    df["in_season"] = (df["season_week"] >= 10) & (df["season_week"] <= 45)
    scale_factors = df[df["in_season"]].groupby("location")["inc_trans"].quantile(0.95)
    df["scale_factor"] = df["location"].map(scale_factors)

    # Apply scaling
    df["inc_scaled"] = df["inc_trans"] / (df["scale_factor"] + 0.01)

    # Compute center factor (mean of scaled in-season values) per location
    center_factors = df[df["in_season"]].groupby("location")["inc_scaled"].mean()
    df["center_factor"] = df["location"].map(center_factors)

    # Apply centering
    df["inc_trans_cs"] = df["inc_scaled"] - df["center_factor"]

    return df


def plot_source_seasons(ax, df: pd.DataFrame, source_name: str):
    """Plot transformed seasons overlaid for a data source (all curves)."""

    # Get unique seasons and locations
    seasons = sorted(df["season"].unique())
    locations = df["location"].unique()
    n_seasons = len(seasons)
    n_locations = len(locations)

    # Color map for seasons
    cmap = plt.cm.viridis
    colors = [cmap(i / max(n_seasons - 1, 1)) for i in range(n_seasons)]

    # Count total curves
    n_curves = 0

    # Plot each location-season combination
    for i, season in enumerate(seasons):
        season_data = df[df["season"] == season]

        for location in season_data["location"].unique():
            loc_season_data = season_data[season_data["location"] == location].sort_values("season_week")

            if len(loc_season_data) > 1:
                ax.plot(loc_season_data["season_week"], loc_season_data["inc_trans_cs"],
                       color=colors[i], alpha=0.15, linewidth=0.5)
                n_curves += 1

    # Formatting
    ax.set_xlabel("Season Week", fontsize=9)
    ax.set_ylabel("Transformed Value\n(scaled & centered)", fontsize=9)
    ax.set_title(f"{source_name} ({n_curves} curves: {n_seasons} seasons × {n_locations} locations)",
                fontsize=10, fontweight='bold')
    ax.axhline(0, color='black', linestyle='--', linewidth=0.5, alpha=0.5)
    ax.set_xlim(1, 52)
    ax.grid(True, alpha=0.3)

    # Add season week markers
    ax.axvline(10, color='gray', linestyle=':', linewidth=0.5, alpha=0.5)
    ax.axvline(45, color='gray', linestyle=':', linewidth=0.5, alpha=0.5)


def main():
    """Generate the combined plot."""
    hub_root = Path(__file__).parent.parent
    output_path = Path(__file__).parent / "transformed_seasons_by_source.pdf"

    print("Loading data sources...")
    sources = load_all_sources(hub_root)

    print("\nApplying transforms and creating plots...")

    # Create figure with 5 subplots
    fig, axes = plt.subplots(5, 1, figsize=(12, 14))

    source_order = ["MCHub", "ILINet", "FluSurvNet", "NHSN", "NSSP"]

    for i, source_name in enumerate(source_order):
        print(f"  Processing {source_name}...")
        df = sources[source_name]
        df_transformed = apply_transforms(df)
        plot_source_seasons(axes[i], df_transformed, source_name)

    # Add title
    fig.suptitle("Transformed Incidence by Season Week\n(Power transform + Scale/Center normalization, all location-season curves)",
                fontsize=12, fontweight='bold', y=0.995)

    plt.tight_layout(rect=[0, 0, 1, 0.98])

    # Save
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    print(f"\nSaved: {output_path}")

    plt.close()
    print("Done!")


if __name__ == "__main__":
    main()
