#!/usr/bin/env python3
"""
Download historical weather data for MetroCast HSA locations.

This script downloads temperature and humidity data from Open-Meteo (free API)
and aggregates to weekly values aligned with epidemiological weeks.

Weather variables are known drivers of influenza transmission:
- Temperature: Lower temps associated with higher flu transmission
- Relative humidity: Both very low and very high humidity affect transmission

Requirements:
    pip install pandas requests

Usage:
    python download_weather_data.py

Output:
    weather_by_hsa.csv - Weekly weather data by HSA location
"""

import math
import time
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import requests


def calculate_absolute_humidity(temp_f: float, rh_pct: float) -> float:
    """
    Calculate absolute humidity (g/m³) from temperature and relative humidity.

    Uses the August-Roche-Magnus approximation for saturation vapor pressure.

    Args:
        temp_f: Temperature in Fahrenheit
        rh_pct: Relative humidity as percentage (0-100)

    Returns:
        Absolute humidity in grams per cubic meter (g/m³)
    """
    if pd.isna(temp_f) or pd.isna(rh_pct):
        return float('nan')

    # Convert Fahrenheit to Celsius
    temp_c = (temp_f - 32) * 5 / 9

    # Saturation vapor pressure (hPa) using Magnus formula
    # Valid for -45°C to 60°C
    e_sat = 6.112 * math.exp((17.67 * temp_c) / (temp_c + 243.5))

    # Actual vapor pressure
    e_actual = e_sat * (rh_pct / 100)

    # Absolute humidity (g/m³)
    # From ideal gas law: AH = (e * 1000) / (R_v * T_kelvin)
    # R_v = 461.5 J/(kg·K) for water vapor
    # Simplified: AH = (e * 2.1674) / (temp_c + 273.15)
    temp_k = temp_c + 273.15
    ah = (e_actual * 2.1674) / (temp_k / 100)  # Result in g/m³

    return ah

# HSA location coordinates (approximate centroids based on main city)
# Format: location_id -> (latitude, longitude, display_name)
HSA_COORDINATES = {
    # Colorado
    "denver": (39.7392, -104.9903, "Denver, CO"),
    "mesa": (39.0639, -108.5506, "Grand Junction, CO"),
    "colorado-springs": (38.8339, -104.8214, "Colorado Springs, CO"),
    "weld": (40.4233, -104.7091, "Greeley, CO"),
    "boulder": (40.0150, -105.2705, "Boulder, CO"),
    "larimer": (40.5853, -105.0844, "Fort Collins, CO"),
    # Georgia
    "savannah": (32.0809, -81.0912, "Savannah, GA"),
    "floyd": (34.2571, -85.1647, "Rome, GA"),
    "hall": (34.3037, -83.8238, "Gainesville, GA"),
    "marietta": (33.9526, -84.5499, "Marietta, GA"),
    "macon": (32.8407, -83.6324, "Macon, GA"),
    "henry": (33.4473, -84.1174, "McDonough, GA"),
    "cherokee": (34.2345, -84.4886, "Canton, GA"),
    "athens": (33.9519, -83.3576, "Athens, GA"),
    "south-augusta": (33.4735, -82.0105, "Augusta, GA"),
    "columbus": (32.4610, -84.9877, "Columbus, GA"),
    "la-grange": (33.0362, -85.0322, "LaGrange, GA"),
    # Indiana
    "indianapolis": (39.7684, -86.1581, "Indianapolis, IN"),
    # Maine
    "bangor": (44.8016, -68.7712, "Bangor, ME"),
    "portland": (43.6591, -70.2568, "Portland, ME"),
    # Maryland
    "baltimore": (39.2904, -76.6122, "Baltimore, MD"),
    "frederick": (39.4143, -77.4105, "Frederick, MD"),
    "montgomery": (39.0840, -77.1528, "Rockville, MD"),
    "harford": (39.5363, -76.3483, "Bel Air, MD"),
    # Massachusetts
    "worcester": (42.2626, -71.8023, "Worcester, MA"),
    "pittsfield": (42.4501, -73.2454, "Pittsfield, MA"),
    "boston": (42.3601, -71.0589, "Boston, MA"),
    "springfield": (42.1015, -72.5898, "Springfield, MA"),
    "new-bedford": (41.6362, -70.9342, "New Bedford, MA"),
    "lynn": (42.4668, -70.9495, "Lynn, MA"),
    # Minnesota
    "st-paul": (44.9537, -93.0900, "St. Paul, MN"),
    "duluth": (46.7867, -92.1005, "Duluth, MN"),
    "minneapolis": (44.9778, -93.2650, "Minneapolis, MN"),
    "st-cloud": (45.5579, -94.1632, "St. Cloud, MN"),
    "rochester": (44.0121, -92.4802, "Rochester, MN"),
    # South Carolina
    "columbia": (34.0007, -81.0348, "Columbia, SC"),
    "greenville": (34.8526, -82.3940, "Greenville, SC"),
    "florence": (34.1954, -79.7626, "Florence, SC"),
    "charleston": (32.7765, -79.9311, "Charleston, SC"),
    "rock-hill": (34.9249, -81.0251, "Rock Hill, SC"),
    "horry": (33.6891, -78.8867, "Myrtle Beach, SC"),
    # Texas
    "houston": (29.7604, -95.3698, "Houston, TX"),
    "san-antonio": (29.4241, -98.4936, "San Antonio, TX"),
    "beaumont": (30.0802, -94.1266, "Beaumont, TX"),
    "el-paso": (31.7619, -106.4850, "El Paso, TX"),
    "austin": (30.2672, -97.7431, "Austin, TX"),
    "dallas": (32.7767, -96.7970, "Dallas, TX"),
    # Utah
    "provo": (40.2338, -111.6585, "Provo, UT"),
    "salt-lake-city": (40.7608, -111.8910, "Salt Lake City, UT"),
    "ogden": (41.2230, -111.9738, "Ogden, UT"),
    # Virginia
    "roanoke": (37.2710, -79.9414, "Roanoke, VA"),
    # New York
    "nyc": (40.7128, -74.0060, "New York, NY"),
    # North Carolina
    "nenc": (35.5951, -77.3923, "Greenville, NC"),
    "senc": (34.2257, -77.9447, "Wilmington, NC"),
    "fay-area": (35.0527, -78.8784, "Fayetteville, NC"),
    "rtp-area": (35.9132, -78.9078, "Raleigh, NC"),
    "triad-area": (36.0726, -79.7920, "Greensboro, NC"),
    "wnc": (35.5951, -82.5515, "Asheville, NC"),
    "clt-area": (35.2271, -80.8431, "Charlotte, NC"),
    # Oregon
    "portland-or": (45.5152, -122.6784, "Portland, OR"),
    "salem": (44.9429, -123.0351, "Salem, OR"),
    "deschutes": (44.0582, -121.3153, "Bend, OR"),
    "eugene": (44.0521, -123.0868, "Eugene, OR"),
    "medford": (42.3265, -122.8756, "Medford, OR"),
}


def get_week_end_date(date: pd.Timestamp) -> pd.Timestamp:
    """
    Get the Saturday ending the epidemiological week containing this date.
    CDC epi weeks run Sunday-Saturday.
    """
    days_to_saturday = (5 - date.weekday()) % 7
    if days_to_saturday == 0 and date.weekday() != 5:
        days_to_saturday = 7
    return date + pd.Timedelta(days=days_to_saturday)


def download_weather_for_location(
    location: str,
    lat: float,
    lon: float,
    start_date: str,
    end_date: str
) -> pd.DataFrame | None:
    """
    Download historical weather data from Open-Meteo for a single location.

    Args:
        location: HSA location ID
        lat: Latitude
        lon: Longitude
        start_date: Start date (YYYY-MM-DD)
        end_date: End date (YYYY-MM-DD)

    Returns:
        DataFrame with daily weather data or None if failed
    """
    # Open-Meteo Historical Weather API
    url = "https://archive-api.open-meteo.com/v1/archive"

    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "daily": [
            "temperature_2m_mean",
            "temperature_2m_max",
            "temperature_2m_min",
            "relative_humidity_2m_mean",
            "precipitation_sum",
        ],
        "temperature_unit": "fahrenheit",
        "timezone": "America/New_York"
    }

    try:
        response = requests.get(url, params=params, timeout=60)
        response.raise_for_status()
        data = response.json()

        if "daily" not in data:
            print(f"  Warning: No daily data for {location}")
            return None

        daily = data["daily"]
        df = pd.DataFrame({
            "date": pd.to_datetime(daily["time"]),
            "temp_mean": daily["temperature_2m_mean"],
            "temp_max": daily["temperature_2m_max"],
            "temp_min": daily["temperature_2m_min"],
            "humidity_mean": daily["relative_humidity_2m_mean"],
            "precip_sum": daily["precipitation_sum"],
        })

        df["location"] = location
        return df

    except Exception as e:
        print(f"  Error downloading weather for {location}: {e}")
        return None


def aggregate_to_weekly(daily_df: pd.DataFrame) -> pd.DataFrame:
    """
    Aggregate daily weather data to weekly values aligned with epi weeks.
    """
    df = daily_df.copy()
    df["week_end_date"] = df["date"].apply(get_week_end_date)

    # Aggregate by location and week
    weekly = df.groupby(["location", "week_end_date"]).agg({
        "temp_mean": "mean",
        "temp_max": "max",
        "temp_min": "min",
        "humidity_mean": "mean",
        "precip_sum": "sum",
    }).reset_index()

    # Rename columns for clarity
    weekly = weekly.rename(columns={
        "temp_mean": "temp_avg_f",
        "temp_max": "temp_max_f",
        "temp_min": "temp_min_f",
        "humidity_mean": "humidity_avg_pct",
        "precip_sum": "precip_total_mm",
    })

    # Calculate absolute humidity (g/m³) from temperature and relative humidity
    # This is a better predictor for flu transmission than relative humidity alone
    weekly["humidity_abs_gm3"] = weekly.apply(
        lambda row: calculate_absolute_humidity(row["temp_avg_f"], row["humidity_avg_pct"]),
        axis=1
    )

    # Round values
    for col in ["temp_avg_f", "temp_max_f", "temp_min_f", "humidity_avg_pct"]:
        weekly[col] = weekly[col].round(1)
    weekly["precip_total_mm"] = weekly["precip_total_mm"].round(2)
    weekly["humidity_abs_gm3"] = weekly["humidity_abs_gm3"].round(2)

    return weekly


def main():
    """Main function to download weather data for all HSA locations."""
    print("=" * 60)
    print("Weather Data Download for MetroCast HSA Locations")
    print("=" * 60)

    # Paths
    script_dir = Path(__file__).parent
    repo_root = script_dir.parent.parent
    locations_path = repo_root / "auxiliary-data" / "locations.csv"
    output_path = script_dir / "weather_by_hsa.csv"

    # Load locations to get metadata
    locations_df = pd.read_csv(locations_path)
    loc_meta = locations_df[["location", "location_name", "state", "state_abb"]].copy()

    # Date range: past 3 years
    end_date = datetime.now() - timedelta(days=2)  # API has ~2 day lag
    start_date = end_date - timedelta(days=3*365)

    start_str = start_date.strftime("%Y-%m-%d")
    end_str = end_date.strftime("%Y-%m-%d")

    print(f"\nDate range: {start_str} to {end_str}")
    print(f"Locations: {len(HSA_COORDINATES)}")
    print("-" * 60)

    all_daily_data = []
    failed_locations = []

    for i, (location, (lat, lon, name)) in enumerate(HSA_COORDINATES.items()):
        print(f"[{i+1}/{len(HSA_COORDINATES)}] Downloading {name}...")

        daily_df = download_weather_for_location(
            location=location,
            lat=lat,
            lon=lon,
            start_date=start_str,
            end_date=end_str
        )

        if daily_df is not None:
            all_daily_data.append(daily_df)
            print(f"  Downloaded {len(daily_df)} days")
        else:
            failed_locations.append(location)

        # Small delay to be nice to the API
        if i < len(HSA_COORDINATES) - 1:
            time.sleep(0.5)

    if failed_locations:
        print(f"\nFailed locations: {failed_locations}")

    if not all_daily_data:
        print("No data downloaded!")
        return 1

    # Combine all daily data
    print("\nAggregating to weekly values...")
    daily_combined = pd.concat(all_daily_data, ignore_index=True)
    weekly_df = aggregate_to_weekly(daily_combined)

    # Add location metadata
    weekly_df = weekly_df.merge(loc_meta, on="location", how="left")

    # Reorder columns
    weekly_df = weekly_df[[
        "location", "location_name", "state", "state_abb", "week_end_date",
        "temp_avg_f", "temp_max_f", "temp_min_f",
        "humidity_avg_pct", "humidity_abs_gm3", "precip_total_mm"
    ]]

    # Sort
    weekly_df = weekly_df.sort_values(["state_abb", "location", "week_end_date"])

    # Format date
    weekly_df["week_end_date"] = weekly_df["week_end_date"].dt.strftime("%Y-%m-%d")

    # Save
    weekly_df.to_csv(output_path, index=False)
    print(f"\nSaved to {output_path}")

    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Total observations: {len(weekly_df):,}")
    print(f"Locations: {weekly_df['location'].nunique()}")
    print(f"States: {weekly_df['state_abb'].nunique()}")
    print(f"Date range: {weekly_df['week_end_date'].min()} to {weekly_df['week_end_date'].max()}")

    print("\nSample data:")
    print(weekly_df.head(10).to_string(index=False))

    print("\n" + "=" * 60)
    print("Done!")
    print("=" * 60)

    return 0


if __name__ == "__main__":
    exit(main())
