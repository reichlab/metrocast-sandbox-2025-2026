"""Retry downloading weather for failed locations with longer wait times."""
import pandas as pd
import requests
import time
from datetime import datetime, timedelta
import math

# Failed locations with their coordinates (from locations.csv)
failed_locations = {
    "portland": (43.6591, -70.2568),      # Maine
    "baltimore": (39.2904, -76.6122),
    "frederick": (39.4143, -77.4105),
    "dallas": (32.7767, -96.7970),
}

def calculate_absolute_humidity(temp_c, rh_pct):
    """Calculate absolute humidity in g/m³ using August-Roche-Magnus formula."""
    if pd.isna(temp_c) or pd.isna(rh_pct):
        return None
    a, b, c = 17.625, 243.04, 6.1094
    es = c * math.exp((a * temp_c) / (b + temp_c))
    e = (rh_pct / 100.0) * es
    abs_humidity = (e * 100) / (461.5 * (temp_c + 273.15)) * 1000
    return abs_humidity

def fetch_weather(location, lat, lon, start_date, end_date, max_retries=8):
    """Fetch weather with aggressive retry logic."""
    url = "https://archive-api.open-meteo.com/v1/archive"
    params = {
        "latitude": lat,
        "longitude": lon,
        "start_date": start_date,
        "end_date": end_date,
        "daily": "temperature_2m_mean,temperature_2m_max,temperature_2m_min,relative_humidity_2m_mean,precipitation_sum",
        "timezone": "America/New_York"
    }
    
    for attempt in range(max_retries):
        try:
            resp = requests.get(url, params=params, timeout=60)
            if resp.status_code == 200:
                return resp.json()
            elif resp.status_code == 429:
                # Longer wait times: 120, 180, 300, 420, 600, 900, 1200, 1800
                wait_times = [120, 180, 300, 420, 600, 900, 1200, 1800]
                wait = wait_times[min(attempt, len(wait_times)-1)]
                print(f"    Rate limited, waiting {wait}s...")
                time.sleep(wait)
            else:
                print(f"    Error {resp.status_code}, retrying in 120s...")
                time.sleep(120)
        except Exception as e:
            print(f"    Exception: {e}, retrying in 120s...")
            time.sleep(120)
    return None

# Date range
start_date = "2016-02-06"
end_date = "2026-02-03"

print(f"Retrying failed locations with longer wait times")
print(f"Date range: {start_date} to {end_date}")
print("-" * 60)

all_data = []
successful = []
still_failed = []

for i, (location, (lat, lon)) in enumerate(failed_locations.items(), 1):
    print(f"[{i}/{len(failed_locations)}] {location}...", end="", flush=True)
    
    # Wait 60s between locations to be safe
    if i > 1:
        time.sleep(60)
    
    data = fetch_weather(location, lat, lon, start_date, end_date)
    
    if data and "daily" in data:
        daily = data["daily"]
        n_days = len(daily["time"])
        print(f" {n_days} days")
        
        for j in range(n_days):
            temp_c = daily["temperature_2m_mean"][j]
            rh = daily["relative_humidity_2m_mean"][j]
            abs_hum = calculate_absolute_humidity(temp_c, rh) if temp_c and rh else None
            
            all_data.append({
                "location": location,
                "date": daily["time"][j],
                "temp_avg_c": temp_c,
                "temp_max_c": daily["temperature_2m_max"][j],
                "temp_min_c": daily["temperature_2m_min"][j],
                "humidity_avg_pct": rh,
                "humidity_abs_gm3": abs_hum,
                "precip_total_mm": daily["precipitation_sum"][j]
            })
        successful.append(location)
    else:
        print(" FAILED after retries")
        still_failed.append(location)

if all_data:
    df = pd.DataFrame(all_data)
    df["date"] = pd.to_datetime(df["date"])
    
    # Convert temps to Fahrenheit
    df["temp_avg_f"] = df["temp_avg_c"] * 9/5 + 32
    df["temp_max_f"] = df["temp_max_c"] * 9/5 + 32
    df["temp_min_f"] = df["temp_min_c"] * 9/5 + 32
    
    # Aggregate to weekly (ending Saturday)
    df["wk_end_date"] = df["date"] + pd.to_timedelta((5 - df["date"].dt.dayofweek) % 7, unit="D")
    
    weekly = df.groupby(["location", "wk_end_date"]).agg({
        "temp_avg_f": "mean",
        "temp_max_f": "mean", 
        "temp_min_f": "mean",
        "humidity_avg_pct": "mean",
        "humidity_abs_gm3": "mean",
        "precip_total_mm": "sum"
    }).reset_index()
    
    # Load existing data and append
    existing = pd.read_csv("weather_by_hsa.csv")
    existing["wk_end_date"] = pd.to_datetime(existing["wk_end_date"])
    
    combined = pd.concat([existing, weekly], ignore_index=True)
    combined = combined.drop_duplicates(subset=["location", "wk_end_date"], keep="last")
    combined = combined.sort_values(["location", "wk_end_date"])
    
    combined.to_csv("weather_by_hsa.csv", index=False)
    print(f"\nAppended {len(weekly)} weekly obs for {len(successful)} locations")
    print(f"Total now: {len(combined)} obs for {combined['location'].nunique()} locations")

if successful:
    print(f"\nSuccessfully downloaded: {successful}")
if still_failed:
    print(f"Still failed: {still_failed}")

print("\nDone!")
