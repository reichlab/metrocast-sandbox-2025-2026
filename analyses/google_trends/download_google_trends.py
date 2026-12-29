#!/usr/bin/env python3
"""
Download Google Trends data for flu-related search terms.

This script downloads Google Trends data for flu-related search terms at the state level
for states that are included in MetroCast forecasting hub.

Requirements:
    pip install pytrends pandas

Usage:
    python download_google_trends.py

Output:
    google_trends_by_state.csv - Weekly search interest data by state
"""

import os
import time
import logging
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from pytrends.request import TrendReq

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Flu-related search terms to query
SEARCH_TERMS = [
    "flu symptoms",
    "flu treatment",
    "tamiflu",
    "influenza",
    "flu shot"
]

# States included in MetroCast (extracted from locations.csv)
# Maps state abbreviation to full state name for Google Trends geo codes
METROCAST_STATES = {
    "CO": "Colorado",
    "GA": "Georgia",
    "IN": "Indiana",
    "ME": "Maine",
    "MD": "Maryland",
    "MA": "Massachusetts",
    "MN": "Minnesota",
    "SC": "South Carolina",
    "TX": "Texas",
    "UT": "Utah",
    "VA": "Virginia",
    "NY": "New York",
    "NC": "North Carolina",
    "OR": "Oregon"
}

# Delay between requests to avoid rate limiting (in seconds)
REQUEST_DELAY = 5
# Additional delay after rate limit errors
RATE_LIMIT_DELAY = 60


def get_state_geo_code(state_abb: str) -> str:
    """
    Convert state abbreviation to Google Trends geo code.

    Args:
        state_abb: Two-letter state abbreviation (e.g., "CO")

    Returns:
        Google Trends geo code (e.g., "US-CO")
    """
    return f"US-{state_abb}"


def download_trends_for_state(
    pytrends: TrendReq,
    state_abb: str,
    search_terms: list[str],
    timeframe: str = "today 3-y"
) -> pd.DataFrame | None:
    """
    Download Google Trends data for a single state.

    Args:
        pytrends: PyTrends request object
        state_abb: Two-letter state abbreviation
        search_terms: List of search terms to query
        timeframe: Time range for data (default: past 3 years)

    Returns:
        DataFrame with trends data or None if failed
    """
    geo_code = get_state_geo_code(state_abb)
    state_name = METROCAST_STATES[state_abb]

    logger.info(f"Downloading trends for {state_name} ({state_abb})")

    try:
        # Build the payload for the request
        pytrends.build_payload(
            kw_list=search_terms,
            cat=0,  # All categories
            timeframe=timeframe,
            geo=geo_code,
            gprop=""  # Web search (not news, images, etc.)
        )

        # Get interest over time
        interest_df = pytrends.interest_over_time()

        if interest_df.empty:
            logger.warning(f"No data returned for {state_name}")
            return None

        # Remove the 'isPartial' column if present
        if "isPartial" in interest_df.columns:
            interest_df = interest_df.drop(columns=["isPartial"])

        # Reset index to make date a column
        interest_df = interest_df.reset_index()

        # Melt from wide to long format
        melted_df = interest_df.melt(
            id_vars=["date"],
            var_name="search_term",
            value_name="interest"
        )

        # Add state information
        melted_df["state"] = state_name
        melted_df["state_abb"] = state_abb

        # Google Trends returns data for the start of the week (Sunday)
        # Convert to week ending date (Saturday) to match epidemiological weeks
        melted_df["week_end_date"] = melted_df["date"] + timedelta(days=6)

        # Select and order columns
        melted_df = melted_df[["state", "state_abb", "week_end_date", "search_term", "interest"]]

        logger.info(f"Successfully downloaded {len(melted_df)} records for {state_name}")
        return melted_df

    except Exception as e:
        logger.error(f"Error downloading data for {state_name}: {e}")
        return None


def download_all_trends(
    search_terms: list[str] = SEARCH_TERMS,
    states: dict[str, str] = METROCAST_STATES,
    timeframe: str = "today 3-y"
) -> pd.DataFrame:
    """
    Download Google Trends data for all MetroCast states.

    Args:
        search_terms: List of search terms to query
        states: Dictionary mapping state abbreviations to names
        timeframe: Time range for data

    Returns:
        Combined DataFrame with all trends data
    """
    # Initialize pytrends
    # Using English (US) language and US timezone
    pytrends = TrendReq(hl="en-US", tz=360)

    all_data = []
    failed_states = []

    for i, (state_abb, state_name) in enumerate(states.items()):
        # Add delay between requests to avoid rate limiting
        if i > 0:
            logger.info(f"Waiting {REQUEST_DELAY} seconds before next request...")
            time.sleep(REQUEST_DELAY)

        # Try to download data with retry logic
        max_retries = 3
        for attempt in range(max_retries):
            try:
                state_df = download_trends_for_state(
                    pytrends=pytrends,
                    state_abb=state_abb,
                    search_terms=search_terms,
                    timeframe=timeframe
                )

                if state_df is not None:
                    all_data.append(state_df)
                break

            except Exception as e:
                if "429" in str(e) or "rate" in str(e).lower():
                    # Rate limit hit - wait longer
                    logger.warning(
                        f"Rate limit hit for {state_name}. "
                        f"Waiting {RATE_LIMIT_DELAY} seconds (attempt {attempt + 1}/{max_retries})"
                    )
                    time.sleep(RATE_LIMIT_DELAY)
                else:
                    logger.error(f"Attempt {attempt + 1}/{max_retries} failed for {state_name}: {e}")
                    if attempt < max_retries - 1:
                        time.sleep(REQUEST_DELAY * 2)
        else:
            # All retries failed
            failed_states.append(state_name)
            logger.error(f"Failed to download data for {state_name} after {max_retries} attempts")

    # Report any failures
    if failed_states:
        logger.warning(f"Failed to download data for {len(failed_states)} states: {failed_states}")

    # Combine all data
    if all_data:
        combined_df = pd.concat(all_data, ignore_index=True)
        logger.info(f"Total records downloaded: {len(combined_df)}")
        return combined_df
    else:
        logger.error("No data was downloaded")
        return pd.DataFrame()


def load_metrocast_states(locations_path: str) -> dict[str, str]:
    """
    Load MetroCast states from the locations.csv file.

    Args:
        locations_path: Path to the locations.csv file

    Returns:
        Dictionary mapping state abbreviations to state names
    """
    df = pd.read_csv(locations_path)

    # Get unique state abbreviations and names
    states = df[["state_abb", "state"]].drop_duplicates()

    return dict(zip(states["state_abb"], states["state"]))


def main():
    """Main function to download Google Trends data."""
    # Set up paths
    script_dir = Path(__file__).parent
    repo_root = script_dir.parent.parent
    locations_path = repo_root / "auxiliary-data" / "locations.csv"
    output_path = script_dir / "google_trends_by_state.csv"

    logger.info("=" * 60)
    logger.info("Google Trends Data Download for MetroCast")
    logger.info("=" * 60)

    # Load states from locations.csv (or use default if file not found)
    if locations_path.exists():
        logger.info(f"Loading states from {locations_path}")
        states = load_metrocast_states(str(locations_path))
        logger.info(f"Found {len(states)} states: {list(states.keys())}")
    else:
        logger.warning(f"locations.csv not found at {locations_path}, using default states")
        states = METROCAST_STATES

    logger.info(f"Search terms: {SEARCH_TERMS}")
    logger.info(f"Timeframe: past 3 years")
    logger.info("-" * 60)

    # Download trends data
    trends_df = download_all_trends(
        search_terms=SEARCH_TERMS,
        states=states,
        timeframe="today 3-y"
    )

    if not trends_df.empty:
        # Sort by state and date
        trends_df = trends_df.sort_values(
            by=["state", "week_end_date", "search_term"]
        ).reset_index(drop=True)

        # Format the week_end_date as string
        trends_df["week_end_date"] = trends_df["week_end_date"].dt.strftime("%Y-%m-%d")

        # Save to CSV
        trends_df.to_csv(output_path, index=False)
        logger.info(f"Data saved to {output_path}")

        # Print summary
        logger.info("-" * 60)
        logger.info("Summary:")
        logger.info(f"  Total records: {len(trends_df)}")
        logger.info(f"  States: {trends_df['state_abb'].nunique()}")
        logger.info(f"  Date range: {trends_df['week_end_date'].min()} to {trends_df['week_end_date'].max()}")
        logger.info(f"  Search terms: {trends_df['search_term'].nunique()}")

        # Show sample of data
        logger.info("-" * 60)
        logger.info("Sample data:")
        print(trends_df.head(10).to_string(index=False))
    else:
        logger.error("No data to save")
        return 1

    logger.info("=" * 60)
    logger.info("Download complete!")
    logger.info("=" * 60)

    return 0


if __name__ == "__main__":
    exit(main())
