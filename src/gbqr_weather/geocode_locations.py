#!/usr/bin/env python3
"""Add latitude/longitude to locations.csv using Census county centroids.

Computes area-weighted centroids for each HSA/region from its constituent
counties, using the 2020 Census Bureau county gazetteer for exact internal
point coordinates and land areas.

For state-level aggregate rows (original_location_code == "All"), computes
the centroid across all counties in that state present in other HSA rows.

Usage:
    python geocode_locations.py
"""

import io
import zipfile
from pathlib import Path

import pandas as pd
import requests

GAZETTEER_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/"
    "2020_Gazetteer/2020_Gaz_counties_national.zip"
)

# County name corrections: locations.csv name -> gazetteer bare name.
# Only needed where locations.csv uses a different spelling.
COUNTY_NAME_FIXES = {
    ("Prince Georges", "MD"): "Prince George's",
    ("St. Marys", "MD"): "Saint Mary's",
}


def load_gazetteer() -> pd.DataFrame:
    """Download and parse the 2020 Census county gazetteer."""
    print("Downloading Census county gazetteer...")
    resp = requests.get(GAZETTEER_URL, timeout=60)
    resp.raise_for_status()

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        fname = zf.namelist()[0]
        with zf.open(fname) as f:
            gaz = pd.read_csv(f, sep="\t")

    gaz.columns = gaz.columns.str.strip()

    # Strip suffix ("County", "Parish", etc.) to get bare county name
    gaz["bare_name"] = gaz["NAME"].str.replace(
        r" (County|Parish|Borough|Census Area|Municipality|city|Municipio)$",
        "",
        regex=True,
    ).str.strip()

    print(f"  Loaded {len(gaz)} counties")
    return gaz


def compute_centroid(
    county_names: list[str],
    state_abb: str,
    gaz: pd.DataFrame,
) -> tuple[float, float] | None:
    """Compute area-weighted centroid for a list of counties in a state.

    Args:
        county_names: Bare county names (e.g., ["Adams", "Denver"]).
        state_abb: Two-letter state abbreviation.
        gaz: Census gazetteer DataFrame.

    Returns:
        (latitude, longitude) rounded to 2 decimal places, or None.
    """
    # Apply name fixes
    fixed_names = [
        COUNTY_NAME_FIXES.get((name, state_abb), name) for name in county_names
    ]

    matches = gaz[(gaz["bare_name"].isin(fixed_names)) & (gaz["USPS"] == state_abb)]

    if matches.empty:
        return None

    # Area-weighted centroid
    total_area = matches["ALAND_SQMI"].sum()
    if total_area == 0:
        return None

    lat = (matches["INTPTLAT"] * matches["ALAND_SQMI"]).sum() / total_area
    lon = (matches["INTPTLONG"] * matches["ALAND_SQMI"]).sum() / total_area

    return (round(lat, 2), round(lon, 2))


def main():
    repo_root = Path(__file__).parent.parent.parent
    locations_file = repo_root / "auxiliary-data" / "locations.csv"

    gaz = load_gazetteer()

    df = pd.read_csv(locations_file)
    df = df.drop(columns=["latitude", "longitude"], errors="ignore")
    print(f"Loaded {len(df)} locations from {locations_file}")

    # First pass: compute centroids for non-state rows (they have counties listed)
    lats, lons = {}, {}
    state_counties: dict[str, list[str]] = {}  # accumulate all counties per state

    for _, row in df.iterrows():
        loc = row["location"]
        st = row["state_abb"]
        counties_str = str(row["hsa_counties"]).strip()

        if row["original_location_code"] == "All" or not counties_str or counties_str == "nan":
            continue  # handle state rows in second pass

        counties = [c.strip() for c in counties_str.split(",") if c.strip()]
        state_counties.setdefault(st, []).extend(counties)

        result = compute_centroid(counties, st, gaz)
        if result:
            lats[loc], lons[loc] = result
            print(f"  {loc:25s} -> {result[0]:7.2f}, {result[1]:8.2f}  ({len(counties)} counties)")
        else:
            print(f"  {loc:25s} -> FAILED  ({counties[:3]}...)")

    # Second pass: state-level rows use all counties from that state's HSAs
    for _, row in df.iterrows():
        loc = row["location"]
        st = row["state_abb"]
        if row["original_location_code"] != "All":
            continue

        counties = list(set(state_counties.get(st, [])))
        if not counties:
            print(f"  {loc:25s} -> FAILED  (no counties found for state {st})")
            continue

        result = compute_centroid(counties, st, gaz)
        if result:
            lats[loc], lons[loc] = result
            print(f"  {loc:25s} -> {result[0]:7.2f}, {result[1]:8.2f}  (state: {len(counties)} counties)")
        else:
            print(f"  {loc:25s} -> FAILED  (state {st})")

    # Apply coordinates
    df["latitude"] = df["location"].map(lats)
    df["longitude"] = df["location"].map(lons)

    # Report results
    failures = df[df["latitude"].isna()]
    if len(failures) > 0:
        print(f"\nWARNING: {len(failures)} locations missing coordinates:")
        for _, row in failures.iterrows():
            print(f"  - {row['location']}: {row['location_name']}")
    else:
        print("\nAll locations geocoded successfully!")

    df.to_csv(locations_file, index=False)
    print(f"Wrote updated locations to {locations_file}")


if __name__ == "__main__":
    main()
