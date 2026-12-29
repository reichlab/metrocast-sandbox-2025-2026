#!/usr/bin/env python3
"""
Plot data availability for each data source.

Creates PDF files showing time series of all available data for each location,
organized by data source. Each PDF has 5 rows per page, one location per row.
"""

import datetime
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np
import pandas as pd

# Add the src directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from iddata.loader import DiseaseDataLoader


def load_mchub_data(hub_root: Path) -> pd.DataFrame:
    """Load MCHub target data from local file."""
    df = pd.read_csv(hub_root / "target-data" / "latest-data.csv")
    df["wk_end_date"] = pd.to_datetime(df["target_end_date"])
    df = df.rename(columns={"observation": "inc"})
    df["source"] = "mchub"

    # Get location info
    locations_df = pd.read_csv(hub_root / "auxiliary-data" / "locations.csv", dtype=str)

    # Determine geo_type
    loc_cols = locations_df[["location", "location_type"]].copy()
    loc_cols["geo_type"] = loc_cols["location_type"].map({
        "hsa_nci_id": "hsa",
        "nc_flu_region_id": "nc_region"
    })
    state_locs = locations_df[locations_df["original_location_code"] == "All"]["location"].tolist()
    loc_cols.loc[loc_cols["location"].isin(state_locs), "geo_type"] = "state"

    df = df.merge(loc_cols[["location", "geo_type"]], on="location", how="left")

    return df[["location", "geo_type", "wk_end_date", "inc", "target"]].drop_duplicates()


def load_ilinet_data() -> pd.DataFrame:
    """Load ILINet data."""
    loader = DiseaseDataLoader()
    df = loader.load_ilinet(scale_to_positive=False, drop_pandemic_seasons=False)
    df["geo_type"] = df["agg_level"]
    return df[["location", "geo_type", "wk_end_date", "inc", "season"]].drop_duplicates()


def load_flusurvnet_data() -> pd.DataFrame:
    """Load FluSurvNet data."""
    loader = DiseaseDataLoader()
    df = loader.load_flusurv_rates(burden_adj=False)
    df["geo_type"] = df["agg_level"]
    return df[["location", "geo_type", "wk_end_date", "inc", "season"]].drop_duplicates()


def load_nhsn_data() -> pd.DataFrame:
    """Load NHSN data."""
    loader = DiseaseDataLoader()
    df = loader.load_nhsn(disease="flu", drop_pandemic_seasons=False)
    df["geo_type"] = df["agg_level"]
    return df[["location", "geo_type", "wk_end_date", "inc", "season"]].drop_duplicates()


def load_nssp_data() -> pd.DataFrame:
    """Load NSSP data."""
    loader = DiseaseDataLoader()
    df = loader.load_nssp(disease="flu", drop_pandemic_seasons=False)
    df["geo_type"] = df["agg_level"]
    return df[["location", "geo_type", "wk_end_date", "inc", "season"]].drop_duplicates()


def plot_location_timeseries(ax, df_loc: pd.DataFrame, location: str, geo_type: str):
    """Plot time series for a single location."""
    df_loc = df_loc.sort_values("wk_end_date")

    # Filter to non-null values for plotting
    df_valid = df_loc.dropna(subset=["inc"])
    n_total = len(df_loc)
    n_valid = len(df_valid)

    if n_valid == 0:
        # No valid data - show message
        ax.text(0.5, 0.5, "NO VALID DATA\n(all values are NaN)",
                ha='center', va='center', fontsize=12, color='gray',
                transform=ax.transAxes)
        ax.set_title(f"{location} ({geo_type}) — 0/{n_total} valid obs",
                     fontsize=9, loc='left', color='red')
        ax.set_xticks([])
        ax.set_yticks([])
        return

    # Plot the time series
    ax.plot(df_valid["wk_end_date"], df_valid["inc"],
            linewidth=0.8, color="steelblue", alpha=0.8)
    ax.scatter(df_valid["wk_end_date"], df_valid["inc"],
               s=3, color="steelblue", alpha=0.6)

    # Format
    ax.set_ylabel("Value", fontsize=8)
    ax.tick_params(axis='both', labelsize=7)

    # Title with location info
    date_range = f"{df_valid['wk_end_date'].min().strftime('%Y-%m')}" \
                 f" to {df_valid['wk_end_date'].max().strftime('%Y-%m')}"
    obs_str = f"{n_valid} obs" if n_valid == n_total else f"{n_valid}/{n_total} valid obs"
    ax.set_title(f"{location} ({geo_type}) — {obs_str}, {date_range}",
                 fontsize=9, loc='left')

    # X-axis date formatting
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y'))
    ax.xaxis.set_minor_locator(mdates.MonthLocator(bymonth=[1, 4, 7, 10]))

    # Grid
    ax.grid(True, alpha=0.3, linestyle='-', linewidth=0.5)
    ax.set_axisbelow(True)


def create_source_pdf(df: pd.DataFrame, source_name: str, output_path: Path):
    """Create a PDF with time series plots for all locations in a data source."""

    # Get unique location+geo_type combinations sorted by geo_type then location name
    locations = df.groupby(["location", "geo_type"]).size().reset_index(name="n")
    # Sort geo_type alphabetically, then location (try numeric sort for HSA IDs)
    locations["loc_sort"] = pd.to_numeric(locations["location"], errors="coerce")
    locations["loc_sort"] = locations["loc_sort"].fillna(float("inf"))
    locations = locations.sort_values(["geo_type", "loc_sort", "location"])
    locations = locations.drop(columns=["loc_sort"])

    n_locations = len(locations)
    rows_per_page = 5
    n_pages = (n_locations + rows_per_page - 1) // rows_per_page

    print(f"  Creating PDF for {source_name}: {n_locations} locations, {n_pages} pages")

    with PdfPages(output_path) as pdf:
        for page in range(n_pages):
            start_idx = page * rows_per_page
            end_idx = min(start_idx + rows_per_page, n_locations)
            page_locations = locations.iloc[start_idx:end_idx]

            n_rows = len(page_locations)
            fig, axes = plt.subplots(n_rows, 1, figsize=(11, 2.0 * n_rows), squeeze=False)

            for i, (_, row) in enumerate(page_locations.iterrows()):
                loc = row["location"]
                geo = row["geo_type"]
                # Filter by BOTH location AND geo_type to handle naming collisions
                df_loc = df[(df["location"] == loc) & (df["geo_type"] == geo)].copy()

                plot_location_timeseries(axes[i, 0], df_loc, loc, geo)

            # Page title
            fig.suptitle(f"{source_name} Data — Page {page + 1}/{n_pages}",
                        fontsize=12, fontweight='bold', y=0.995)

            plt.tight_layout(rect=[0, 0, 1, 0.98])
            pdf.savefig(fig, dpi=150)
            plt.close(fig)


def main():
    """Main function to generate all data availability PDFs."""

    # Paths
    hub_root = Path(__file__).parent.parent
    output_dir = Path(__file__).parent

    print("Loading data sources...")

    # Load and plot each source
    sources = {}

    # MCHub
    print("  Loading MCHub data...")
    sources["mchub"] = load_mchub_data(hub_root)

    # ILINet
    print("  Loading ILINet data...")
    sources["ilinet"] = load_ilinet_data()

    # FluSurvNet
    print("  Loading FluSurvNet data...")
    sources["flusurvnet"] = load_flusurvnet_data()

    # NHSN
    print("  Loading NHSN data...")
    sources["nhsn"] = load_nhsn_data()

    # NSSP
    print("  Loading NSSP data...")
    sources["nssp"] = load_nssp_data()

    print("\nGenerating PDFs...")

    for source_name, df in sources.items():
        output_path = output_dir / f"data_availability_{source_name}.pdf"
        create_source_pdf(df, source_name.upper(), output_path)
        print(f"  Saved: {output_path}")

    # Print summary
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)
    for source_name, df in sources.items():
        n_locs = df["location"].nunique()
        n_obs = len(df)
        n_valid = df["inc"].notna().sum()
        n_empty_locs = df.groupby("location")["inc"].apply(lambda x: x.notna().sum() == 0).sum()
        date_min = df["wk_end_date"].min().strftime("%Y-%m-%d")
        date_max = df["wk_end_date"].max().strftime("%Y-%m-%d")
        empty_str = f" ({n_empty_locs} empty)" if n_empty_locs > 0 else ""
        print(f"{source_name:12s}: {n_locs:4d} locations{empty_str}, {n_valid:7d} valid obs, {date_min} to {date_max}")

    print("\nDone!")


if __name__ == "__main__":
    main()
