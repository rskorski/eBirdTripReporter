
import os
import re
import csv
import time
import requests
import argparse
import logging

from collections import defaultdict
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
from html import unescape

# --------------------------------------------------
# Configuration
# --------------------------------------------------

API_KEY = os.environ.get("EBIRD_API_KEY")
REQ_LIMIT = 1

if not API_KEY:
    raise RuntimeError("Set the EBIRD_API_KEY environment variable first.")

OUTPUT_FILE = "ebird_trip_summary.csv"

API_BASE = "https://api.ebird.org/v2"

session = requests.Session()
session.headers.update({
    "X-eBirdApiToken": API_KEY,
    "User-Agent": "eBird-Trip-Reporter/1.0"
})


# --------------------------------------------------
# Discover checklists from a trip report
# --------------------------------------------------

def get_trip_checklist_ids(trip_url):
    """
    Fetch the checklist-view page of an eBird trip report
    and extract its checklist IDs.
    """

    # Accept either a full URL or a numeric trip ID.
    if trip_url.isdigit():
        trip_url = f"https://ebird.org/tripreport/{trip_url}"

    parsed = urlparse(trip_url)

    if not parsed.path.startswith("/tripreport/"):
        raise ValueError("Expected an eBird trip report URL.")

    # Request the checklist view.
    params = parse_qs(parsed.query)
    params["view"] = ["checklists"]

    page_url = urlunparse((
        parsed.scheme or "https",
        parsed.netloc or "ebird.org",
        parsed.path,
        parsed.params,
        urlencode(params, doseq=True),
        ""
    ))

    print(f"Reading trip report: {page_url}")

    response = requests.get(page_url, timeout=30)
    response.raise_for_status()

    html = unescape(response.text).replace("\\/", "/")

    # Extract checklist IDs from checklist URLs.
    checklist_ids = set(
        re.findall(r"/checklist/(S\d+)", html)
    )

    if not checklist_ids:
        raise RuntimeError(
            "No checklist IDs found. The trip report may be "
            "private, require login, or load its checklist links "
            "dynamically. Make sure it is accessible via a "
            "public or link-only URL."
        )

    return sorted(checklist_ids)


# --------------------------------------------------
# Retrieve individual checklist data
# --------------------------------------------------

def get_checklist(sub_id):

    url = f"{API_BASE}/product/checklist/view/{sub_id}"

    response = session.get(url, timeout=30)
    response.raise_for_status()

    return response.json()


# --------------------------------------------------
# Aggregate observations and effort
# --------------------------------------------------

def aggregate_checklists(checklist_ids):

    species_data = defaultdict(lambda: {
        "common_name": "",
        "scientific_name": "",
        "individuals": 0,
        "checklists": set(),
        "unknown_count_checklists": set()
    })

    total_distance_km = 0.0
    total_duration_hours = 0.0

    missing_distance = 0
    missing_duration = 0

    total_known_individuals = 0

    for index, sub_id in enumerate(checklist_ids, 1):

        print(
            f"Fetching checklist {index}/{len(checklist_ids)}: "
            f"{sub_id}"
        )

        checklist = get_checklist(sub_id)

        distance = checklist.get("effortDistanceKm")
        duration = checklist.get("durationHrs")

        if distance is not None:
            total_distance_km += float(distance)
        else:
            missing_distance += 1

        if duration is not None:
            total_duration_hours += float(duration)
        else:
            missing_duration += 1

        for observation in checklist.get("obs", []):

            code = observation["speciesCode"]

            entry = species_data[code]

            entry["common_name"] = observation.get("comName", "")
            entry["scientific_name"] = observation.get("sciName", "")

            entry["checklists"].add(sub_id)

            count = observation.get("howMany")

            if count is None:
                entry["unknown_count_checklists"].add(sub_id)
            else:
                count = int(count)
                entry["individuals"] += count
                total_known_individuals += count

        # Be considerate of API request limits.
        time.sleep(REQ_LIMIT)

    return {
        "species": species_data,
        "checklist_count": len(checklist_ids),
        "species_count": len(species_data),
        "total_known_individuals": total_known_individuals,
        "total_distance_km": total_distance_km,
        "total_duration_hours": total_duration_hours,
        "missing_distance": missing_distance,
        "missing_duration": missing_duration
    }


# --------------------------------------------------
# Export CSV
# --------------------------------------------------

def export_csv(results, trip_url):

    species = results["species"]

    fieldnames = [
        "Species",
        "Scientific Name",
        "eBird Species Code",
        "Individuals (Known Counts)",
        "Checklists Reporting Species",
        "Checklists With Unknown Counts",
        "Total Species",
        "Total Known Individuals",
        "Total Checklists",
        "Total Distance (km)",
        "Total Distance (miles)",
        "Total Duration (hours)",
        "Checklists Missing Distance",
        "Checklists Missing Duration",
        "Trip Report URL"
    ]

    with open(
        OUTPUT_FILE,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as csvfile:

        writer = csv.DictWriter(
            csvfile,
            fieldnames=fieldnames
        )

        writer.writeheader()

        for code, bird in sorted(
            species.items(),
            key=lambda item: item[1]["common_name"].lower()
        ):

            writer.writerow({
                "Species": bird["common_name"],
                "Scientific Name": bird["scientific_name"],
                "eBird Species Code": code,
                "Individuals (Known Counts)": bird["individuals"],
                "Checklists Reporting Species": len(bird["checklists"]),
                "Checklists With Unknown Counts": len(
                    bird["unknown_count_checklists"]
                ),
                "Total Species": results["species_count"],
                "Total Known Individuals": results["total_known_individuals"],
                "Total Checklists": results["checklist_count"],
                "Total Distance (km)": round(
                    results["total_distance_km"], 2
                ),
                "Total Distance (miles)": round(
                    results["total_distance_km"] * 0.621371, 2
                ),
                "Total Duration (hours)": round(
                    results["total_duration_hours"], 2
                ),
                "Checklists Missing Distance": results["missing_distance"],
                "Checklists Missing Duration": results["missing_duration"],
                "Trip Report URL": trip_url
            })

    print(f"\nCSV exported successfully: {OUTPUT_FILE}")


# --------------------------------------------------
# Main
# --------------------------------------------------

if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Retrieve and summarize eBird Trip Report data."
    )

    parser.add_argument(
        "--trip-url",
        nargs=1,
        help="eBird Trip Report URL"
    )
    
    parser.add_argument(
        "--req-limit",
        nargs=1,
        help="seconds to wait between API requests(default 1s)"
    )
    
    parser.add_argument(
        "-v","--verbose",
        action="count",
        default=0,
        help="how much output you want.  Maps to log level, 0=WARNING, 1=INFO, 2=DEBUG"
    )

    args = parser.parse_args()

    trip_url = args.trip_url
    REQ_LIMIT = args.trip_url

    if not trip_url:
        trip_url = input("Enter eBird Trip Report URL: ").strip()
    if not trip_url:
        parser.error("Trip Report URL is required.")
        
    if not REQ_LIMIT:
        REQ_LIMIT = 1

    log_levels = [logging.WARNING, logging.INFO, logging.DEBUG]
    level = log_levels[min(args.verbose, len(log_levels) - 1)]
    logging.basicConfig(level=level)
    
    checklist_ids = get_trip_checklist_ids(trip_url)

    print(f"\nFound {len(checklist_ids)} checklists.")

    results = aggregate_checklists(checklist_ids)

    print("\n---------- SUMMARY ----------")
    print("Species:", results["species_count"])
    print("Known individuals:", results["total_known_individuals"])
    print("Checklists:", results["checklist_count"])
    print("Distance (miles):",
          round(results["total_distance_km"] * 0.621371, 2))
    print("Duration (hours):",
          round(results["total_duration_hours"], 2))
    print("-----------------------------")

    export_csv(results, trip_url)