#!/usr/bin/env python3
"""Analyze feature importance for gbqr_weather model across all dates.

This script loads feature importance files and analyzes:
1. Overall weather feature contribution by date
2. Top weather features ranking
3. Consistency of features across dates
4. Importance by weather variable type and transformation

Usage:
    python analyses/analyze_weather_feature_importance.py
"""

import pandas as pd
import numpy as np
from pathlib import Path


def get_weather_type(feat: str) -> str:
    """Categorize feature by weather variable type."""
    if "temp_avg" in feat:
        return "temp_avg"
    if "temp_max" in feat:
        return "temp_max"
    if "temp_min" in feat:
        return "temp_min"
    if "humidity_avg" in feat:
        return "humidity_avg_pct"
    if "humidity_abs" in feat:
        return "humidity_abs"
    if "precip" in feat:
        return "precip"
    return "other"


def get_lag_type(feat: str) -> str:
    """Categorize feature by transformation type."""
    if "_lag1" in feat:
        return "lag1"
    if "_lag2" in feat:
        return "lag2"
    if "_roll" in feat:
        return "rolling"
    return "raw"


def main():
    # Load all feature importance files for gbqr_weather
    repo_root = Path(__file__).parent.parent
    fi_dir = repo_root / "analyses" / "feature_importance"
    fi_files = sorted(fi_dir.glob("*-gbqr_weather-feature_importance.csv"))

    print(f"Found {len(fi_files)} feature importance files\n")

    if len(fi_files) == 0:
        print("No feature importance files found. Run gbqr_weather model first.")
        return

    # Load and combine all files
    all_fi = []
    for f in fi_files:
        date = f.name.split("-gbqr_weather")[0]
        df = pd.read_csv(f)
        df["ref_date"] = date
        all_fi.append(df)

    combined = pd.concat(all_fi, ignore_index=True)

    # Identify weather features
    weather_keywords = ["temp", "humidity", "precip"]
    combined["is_weather"] = combined["feature"].apply(
        lambda x: any(kw in x.lower() for kw in weather_keywords)
    )

    # Overall statistics
    print("=" * 60)
    print("OVERALL FEATURE IMPORTANCE ANALYSIS")
    print("=" * 60)

    # Total importance by category
    total_by_date = combined.groupby(["ref_date", "is_weather"])["importance"].sum().unstack()

    # Handle missing values
    if True not in total_by_date.columns:
        print("No weather features found in importance data.")
        return

    total_by_date = total_by_date.dropna()
    total_by_date["weather_pct"] = (
        total_by_date[True] / (total_by_date[True] + total_by_date[False]) * 100
    )

    print("\n--- Weather Feature Contribution by Date ---")
    print(f"{'Date':<12} {'Weather %':>10} {'Weather Imp':>12} {'Total Imp':>12}")
    print("-" * 50)
    for date in total_by_date.index:
        weather_imp = total_by_date.loc[date, True]
        total_imp = total_by_date.loc[date, True] + total_by_date.loc[date, False]
        pct = total_by_date.loc[date, "weather_pct"]
        print(f"{date:<12} {pct:>9.1f}% {weather_imp:>12.0f} {total_imp:>12.0f}")

    print(f"\nMean weather contribution: {total_by_date['weather_pct'].mean():.1f}%")
    print(f"Range: {total_by_date['weather_pct'].min():.1f}% - {total_by_date['weather_pct'].max():.1f}%")

    # Top features overall (averaged across dates)
    print("\n" + "=" * 60)
    print("TOP 15 FEATURES (averaged across all dates)")
    print("=" * 60)
    avg_importance = combined.groupby("feature")["importance"].mean().sort_values(ascending=False)
    print(f"\n{'Feature':<45} {'Avg Importance':>15}")
    print("-" * 62)
    for feat, imp in avg_importance.head(15).items():
        marker = " [W]" if any(kw in feat.lower() for kw in weather_keywords) else ""
        print(f"{feat:<45} {imp:>15.1f}{marker}")

    # Weather features only
    print("\n" + "=" * 60)
    print("WEATHER FEATURES RANKING (averaged across all dates)")
    print("=" * 60)
    weather_only = combined[combined["is_weather"]].copy()
    weather_avg = weather_only.groupby("feature")["importance"].agg(["mean", "std", "min", "max"])
    weather_avg = weather_avg.sort_values("mean", ascending=False)

    print(f"\n{'Feature':<35} {'Mean':>8} {'Std':>8} {'Min':>8} {'Max':>8}")
    print("-" * 70)
    for feat, row in weather_avg.iterrows():
        print(f"{feat:<35} {row['mean']:>8.1f} {row['std']:>8.1f} {row['min']:>8.1f} {row['max']:>8.1f}")

    # Consistency analysis - coefficient of variation
    print("\n" + "=" * 60)
    print("CONSISTENCY OF WEATHER FEATURES (CV = std/mean)")
    print("=" * 60)
    weather_avg["cv"] = weather_avg["std"] / weather_avg["mean"]
    weather_by_cv = weather_avg.sort_values("cv")

    print("\nMost consistent (low CV):")
    for feat, row in weather_by_cv.head(5).iterrows():
        print(f"  {feat:<35} CV={row['cv']:.2f}")

    print("\nLeast consistent (high CV):")
    for feat, row in weather_by_cv.tail(5).iterrows():
        print(f"  {feat:<35} CV={row['cv']:.2f}")

    # Group by weather variable type
    print("\n" + "=" * 60)
    print("IMPORTANCE BY WEATHER VARIABLE TYPE")
    print("=" * 60)

    weather_only["var_type"] = weather_only["feature"].apply(get_weather_type)
    weather_only["lag_type"] = weather_only["feature"].apply(get_lag_type)

    # By variable type
    by_var = weather_only.groupby("var_type")["importance"].mean().sort_values(ascending=False)
    print("\nBy weather variable:")
    for var, imp in by_var.items():
        print(f"  {var:<20} {imp:>8.1f}")

    # By lag type
    by_lag = weather_only.groupby("lag_type")["importance"].mean().sort_values(ascending=False)
    print("\nBy transformation:")
    for lag, imp in by_lag.items():
        print(f"  {lag:<20} {imp:>8.1f}")

    # Temporal trends
    print("\n" + "=" * 60)
    print("TEMPORAL TRENDS IN WEATHER IMPORTANCE")
    print("=" * 60)
    weather_pct_series = total_by_date["weather_pct"]
    print(f"\nWeather importance over time:")
    for date, pct in weather_pct_series.items():
        bar_len = int(pct) if not pd.isna(pct) else 0
        bar = "#" * bar_len
        print(f"  {date}: {pct:>5.1f}% {bar}")

    # Save summary to CSV
    output_file = fi_dir.parent / "weather_feature_importance_summary.csv"
    weather_avg.to_csv(output_file)
    print(f"\nSaved summary to: {output_file}")


if __name__ == "__main__":
    main()
