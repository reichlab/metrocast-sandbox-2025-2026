#!/usr/bin/env python3
"""
Download CDC NWSS Influenza A wastewater data and aggregate to MetroCast HSA locations.

This script:
1. Downloads the full CDC NWSS Influenza A wastewater dataset
2. Maps wastewater sampling sites to MetroCast HSA locations via county matching
3. Aggregates weekly wastewater concentrations to HSA level (population-weighted)
4. Saves the aggregated data for use in forecasting models

Output: wastewater_by_hsa.csv with columns:
    - location: MetroCast HSA location ID
    - week_end_date: End date of the epidemiological week (Saturday)
    - flu_ww_conc: Population-weighted mean influenza A concentration (copies/L)
    - flu_ww_conc_log: Log10 of concentration (for visualization)
    - n_sites: Number of wastewater sites contributing to the estimate
    - pop_covered: Total population served by contributing sites
    - coverage_pct: Percent of HSA population covered by wastewater sites
"""

import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests


def download_cdc_wastewater_data(cache_path: Path | None = None) -> pd.DataFrame:
    """
    Download CDC NWSS Influenza A wastewater data.

    Uses the Socrata API to download the full dataset.
    Optionally caches to avoid repeated downloads.
    """
    if cache_path and cache_path.exists():
        # Check if cache is less than 1 day old
        cache_age = datetime.now() - datetime.fromtimestamp(cache_path.stat().st_mtime)
        if cache_age < timedelta(days=1):
            print(f"  Using cached data from {cache_path}")
            return pd.read_csv(cache_path)

    print("  Downloading from CDC data.cdc.gov...")

    # CDC NWSS Influenza A data endpoint
    # Dataset: ymmh-divb
    url = "https://data.cdc.gov/api/views/ymmh-divb/rows.csv?accessType=DOWNLOAD"

    response = requests.get(url, timeout=120)
    response.raise_for_status()

    # Parse CSV
    from io import StringIO
    df = pd.read_csv(StringIO(response.text))

    if cache_path:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(cache_path, index=False)
        print(f"  Cached to {cache_path}")

    return df


def load_metrocast_locations(hub_root: Path) -> pd.DataFrame:
    """Load MetroCast HSA locations with county information."""
    locations_path = hub_root / "auxiliary-data" / "locations.csv"
    df = pd.read_csv(locations_path, dtype=str)
    return df


def build_county_to_hsa_mapping(locations_df: pd.DataFrame) -> dict:
    """
    Build a mapping from (state_abbrev, county_name) -> list of HSA locations.

    Note: A county can be in multiple HSAs (though this is rare).
    """
    county_to_hsa = {}

    for _, row in locations_df.iterrows():
        if pd.isna(row['hsa_counties']) or row['hsa_counties'] == '':
            continue

        state = row['state_abb']
        location = row['location']
        counties = [c.strip().lower() for c in row['hsa_counties'].split(',')]

        for county in counties:
            key = (state.upper(), county)
            if key not in county_to_hsa:
                county_to_hsa[key] = []
            county_to_hsa[key].append(location)

    return county_to_hsa


def get_week_end_date(date: pd.Timestamp) -> pd.Timestamp:
    """
    Get the Saturday ending the epidemiological week containing this date.
    CDC epi weeks run Sunday-Saturday.
    """
    # Days until Saturday (Saturday = 5 in Python's weekday())
    days_to_saturday = (5 - date.weekday()) % 7
    if days_to_saturday == 0 and date.weekday() != 5:
        days_to_saturday = 7
    return date + pd.Timedelta(days=days_to_saturday)


def process_wastewater_data(
    ww_df: pd.DataFrame,
    county_to_hsa: dict,
    locations_df: pd.DataFrame
) -> pd.DataFrame:
    """
    Process raw wastewater data and aggregate to HSA level.

    Steps:
    1. Filter to relevant columns and valid data
    2. Map each sampling site to HSA(s) via county
    3. Aggregate to weekly HSA-level values (population-weighted mean)
    """
    print(f"  Raw wastewater data: {len(ww_df):,} rows")

    # Select and rename relevant columns
    cols = {
        'sewershed_id': 'site_id',
        'wwtp_jurisdiction': 'state',
        'counties_served': 'county',
        'population_served': 'pop_served',
        'sample_collect_date': 'sample_date',
        'pcr_target_avg_conc': 'concentration',
        'pcr_target_units': 'units',
        'pcr_target': 'target'
    }

    df = ww_df[list(cols.keys())].copy()
    df = df.rename(columns=cols)

    # Filter to Influenza A only
    df = df[df['target'] == 'fluav'].copy()
    print(f"  After filtering to Influenza A: {len(df):,} rows")

    # Convert types
    df['sample_date'] = pd.to_datetime(df['sample_date'])
    df['concentration'] = pd.to_numeric(df['concentration'], errors='coerce')
    df['pop_served'] = pd.to_numeric(df['pop_served'], errors='coerce')
    df['state'] = df['state'].str.upper()
    df['county'] = df['county'].str.lower().str.strip()

    # Drop rows with missing concentration or population
    df = df.dropna(subset=['concentration', 'pop_served', 'county'])
    print(f"  After dropping NaN concentration/population: {len(df):,} rows")

    # Get week end date (Saturday)
    df['week_end_date'] = df['sample_date'].apply(get_week_end_date)

    # Map to HSA locations
    def get_hsa_locations(row):
        key = (row['state'], row['county'])
        return county_to_hsa.get(key, [])

    df['hsa_locations'] = df.apply(get_hsa_locations, axis=1)

    # Explode so each row maps to one HSA
    df = df.explode('hsa_locations')
    df = df.dropna(subset=['hsa_locations'])
    df = df.rename(columns={'hsa_locations': 'location'})
    print(f"  After mapping to HSA locations: {len(df):,} rows")

    # Aggregate by HSA and week (population-weighted mean)
    # First, compute weighted values
    df['weighted_conc'] = df['concentration'] * df['pop_served']

    agg_df = df.groupby(['location', 'week_end_date']).agg({
        'weighted_conc': 'sum',
        'pop_served': 'sum',
        'site_id': 'nunique'
    }).reset_index()

    agg_df = agg_df.rename(columns={'site_id': 'n_sites', 'pop_served': 'pop_covered'})
    agg_df['flu_ww_conc'] = agg_df['weighted_conc'] / agg_df['pop_covered']
    agg_df = agg_df.drop(columns=['weighted_conc'])

    # Add log concentration for visualization (add small constant to handle zeros)
    agg_df['flu_ww_conc_log'] = np.log10(agg_df['flu_ww_conc'] + 1)

    # Add HSA population for coverage calculation
    hsa_pops = locations_df.set_index('location')['population'].to_dict()
    agg_df['hsa_population'] = agg_df['location'].map(hsa_pops).astype(float)
    agg_df['coverage_pct'] = (agg_df['pop_covered'] / agg_df['hsa_population'] * 100).round(1)
    agg_df = agg_df.drop(columns=['hsa_population'])

    # Add location metadata
    loc_meta = locations_df[['location', 'location_name', 'state', 'state_abb']].copy()
    agg_df = agg_df.merge(loc_meta, on='location', how='left')

    print(f"  Final aggregated data: {len(agg_df):,} rows for {agg_df['location'].nunique()} HSAs")

    return agg_df


def main():
    """Main function to download and process wastewater data."""
    print("=" * 60)
    print("CDC NWSS Influenza A Wastewater Data Processing")
    print("=" * 60)

    # Paths
    script_dir = Path(__file__).parent
    hub_root = script_dir.parent.parent
    cache_dir = script_dir / "cache"
    output_path = script_dir / "wastewater_by_hsa.csv"

    # Download raw data
    print("\n1. Downloading CDC wastewater data...")
    cache_path = cache_dir / "cdc_nwss_fluav_raw.csv"
    ww_df = download_cdc_wastewater_data(cache_path)
    print(f"   Downloaded {len(ww_df):,} rows")

    # Load MetroCast locations
    print("\n2. Loading MetroCast HSA locations...")
    locations_df = load_metrocast_locations(hub_root)
    print(f"   Loaded {len(locations_df)} locations")

    # Build county-to-HSA mapping
    print("\n3. Building county-to-HSA mapping...")
    county_to_hsa = build_county_to_hsa_mapping(locations_df)
    print(f"   Mapped {len(county_to_hsa)} county-state pairs to HSAs")

    # Process and aggregate
    print("\n4. Processing and aggregating wastewater data...")
    agg_df = process_wastewater_data(ww_df, county_to_hsa, locations_df)

    # Save output
    print("\n5. Saving output...")
    agg_df.to_csv(output_path, index=False)
    print(f"   Saved to {output_path}")

    # Print summary
    print("\n" + "=" * 60)
    print("SUMMARY BY STATE")
    print("=" * 60)

    summary = agg_df.groupby('state_abb').agg({
        'location': 'nunique',
        'week_end_date': ['min', 'max'],
        'flu_ww_conc': 'count'
    }).round(2)
    summary.columns = ['n_hsas', 'min_date', 'max_date', 'n_obs']
    summary = summary.sort_values('n_hsas', ascending=False)

    for state, row in summary.iterrows():
        print(f"  {state}: {int(row['n_hsas'])} HSAs, {int(row['n_obs'])} obs, "
              f"{row['min_date'].strftime('%Y-%m-%d')} to {row['max_date'].strftime('%Y-%m-%d')}")

    # Coverage summary
    print("\n" + "=" * 60)
    print("HSA COVERAGE SUMMARY")
    print("=" * 60)

    all_hsas = set(locations_df[locations_df['hsa_counties'].notna() & (locations_df['hsa_counties'] != '')]['location'])
    covered_hsas = set(agg_df['location'].unique())
    uncovered = all_hsas - covered_hsas

    print(f"  Total MetroCast HSAs: {len(all_hsas)}")
    print(f"  HSAs with wastewater data: {len(covered_hsas)}")
    print(f"  HSAs without wastewater data: {len(uncovered)}")

    if uncovered:
        print(f"\n  Uncovered HSAs: {', '.join(sorted(uncovered)[:10])}" +
              (f"... and {len(uncovered)-10} more" if len(uncovered) > 10 else ""))

    print("\nDone!")


if __name__ == "__main__":
    main()
