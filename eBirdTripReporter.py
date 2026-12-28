import os
import re
import csv
import time
import requests
import argparse
import logging
import copy
import keyring
import getpass

from collections import defaultdict
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
from html import unescape
from dataclasses import dataclass
from pathlib import Path
from datetime import datetime, timedelta

# --------------------------------------------------
# Classes
# --------------------------------------------------
@dataclass(frozen=True)
class UrlTripReportSource:
    url: str


@dataclass(frozen=True)
class IdTripReportSource:
    id: int

TripReportSource =  UrlTripReportSource | IdTripReportSource

@dataclass(frozen=True)
class TripReportContext:
    source: TripReportSource
    session: requests.Session

# --------------------------------------------------
# Configuration
# --------------------------------------------------

SERVICE_NAME = "eBirdTripReporter"
API_KEY_NAME = "eBirdApiKey"
REQ_LIMIT = 1
OUTPUT_FILE = "ebird_trip_summary.csv"
API_BASE = "https://api.ebird.org/v2"


# --------------------------------------------------
# Get the internal endpoint we can use to get trip data based on the eBird Trip URL a user would use in a browser.
# --------------------------------------------------
def get_internalTripUrl_from_ebirdTripUrl(url):

    parsed = urlparse(url)
    if not parsed.path.startswith("/tripreport/"):
        raise ValueError(f"Expected an eBird trip report URL,  {url} => {parsed}")

    trip_id = parsed.path.rstrip("/").split("/")[-1]

    internalUrl = f"https://ebird.org/tripreport-internal/v1/checklists/{trip_id}"

    return internalUrl


# --------------------------------------------------
# Discover checklists from a trip report
# --------------------------------------------------
def get_trip_checklist_ids(context):
    """
    Fetch the checklist-view page of an eBird trip report
    and extract its checklist IDs.
    """

    internalTripUrl:str

    match context.source:

        case IdTripReportSource(id=id):
            internalTripUrl = f"https://ebird.org/tripreport-internal/v1/checklists/{id}"

        case UrlTripReportSource(url=url):
            internalTripUrl = get_internalTripUrl_from_ebirdTripUrl(url)


    logging.info(f"Reading trip report: {internalTripUrl}")

    response = context.session.get(internalTripUrl, timeout=30)
    response.raise_for_status()
    checklists =  response.json()

    logging.debug(f"HTTP status: {response.status_code}")
    logging.debug( f"checklists response ----- \n{checklists}\n------")

    return [checklist["subId"] for checklist in checklists]


# --------------------------------------------------
# Retrieve individual checklist data
# --------------------------------------------------
def get_checklist(context, sub_id):

    url = f"{API_BASE}/product/checklist/view/{sub_id}"

    response = context.session.get(url, timeout=30)
    response.raise_for_status()

    json = response.json()

    logging.debug(f"checklist {sub_id}: {json}")

    return json


# --------------------------------------------------
# Aggregate observations and effort.
# Nocturnal checklists are given special treatment -- we calculate the wall-clock time that spans all the nocturnal checklists
# --------------------------------------------------
def aggregate_checklists(context, checklist_ids):

    species_data = defaultdict(lambda: {
        "individuals": 0,
        "checklists": set(),
        "unknown_count_checklists": set()
    })

    total_distance_km = 0.0
    total_duration_hours = 0.0
    nocturnal_distance_km = 0.0
    nocturnal_duration_hours = 0.0
    diurnal_distance_km = 0.0
    diurnal_duration_hours = 0.0

    nocturnal_start = None
    nocturnal_end = None

    missing_distance = 0
    missing_duration = 0

    total_known_individuals = 0

    for index, sub_id in enumerate(checklist_ids, 1):

        print(
            f"Fetching checklist {index}/{len(checklist_ids)}: "
            f"{sub_id}"
        )

        checklist = get_checklist(context, sub_id)

        effortDistanceKm = checklist.get("effortDistanceKm")
        durationHrs = checklist.get("durationHrs")

        auxList = checklist.get("subAux", [])
        is_nocturnal = any(
            aux.get("fieldName") == "nocturnal" and aux.get("auxCode") == "1"
            for aux in auxList
        )

        if effortDistanceKm is not None:
            distance = float(effortDistanceKm)
            total_distance_km     += distance
            nocturnal_distance_km += distance if     is_nocturnal else 0
            diurnal_distance_km   += distance if not is_nocturnal else 0
        else:
            missing_distance += 1

        if durationHrs is not None:
            hours = float(durationHrs)
            total_duration_hours     += hours
            nocturnal_duration_hours += hours if     is_nocturnal else 0
            diurnal_duration_hours   += hours if not is_nocturnal else 0
        else:
            missing_duration += 1


        if is_nocturnal:
            start = datetime.strptime(checklist["obsDt"], "%Y-%m-%d %H:%M")
            end = start + timedelta(hours=checklist["durationHrs"])
            nocturnal_start = min(nocturnal_start, start) if nocturnal_start else start
            nocturnal_end = max(nocturnal_end, end) if nocturnal_end else end


        for observation in checklist.get("obs", []):

            speciesCode = observation["speciesCode"]

            entry = species_data[speciesCode]

            entry["checklists"].add(sub_id)

            count = observation.get("howManyAtleast")

            if count is None:
                entry["unknown_count_checklists"].add(sub_id)
            else:
                count = int(count)
                entry["individuals"] += count
                total_known_individuals += count

        # Be considerate of API request limits.
        time.sleep(REQ_LIMIT)

    nocturnal_walltime_hours = (
        (nocturnal_end - nocturnal_start).total_seconds() / 3600
        if nocturnal_start and nocturnal_end else 0)

    return {
        "species": species_data,
        "checklist_count": len(checklist_ids),
        "total_known_individuals": total_known_individuals,
        "total_distance_km": total_distance_km,
        "total_duration_hours": total_duration_hours,
        "nocturnal_distance_km": nocturnal_distance_km,
        "nocturnal_duration_hours": nocturnal_duration_hours,
        "nocturnal_walltime_hours": nocturnal_walltime_hours,
        "diurnal_distance_km": diurnal_distance_km,
        "diurnal_duration_hours": diurnal_duration_hours,
        "missing_distance": missing_distance,
        "missing_duration": missing_duration
    }


# --------------------------------------------------
# Get the taxonomy map from ebird.
# This will be the full taxonomy map, we could filter by pasing the speecies param(pecies=",".join(unique_codes)), 
# but we omit that to avoid any url length limits
# --------------------------------------------------
def fetch_taxonomy_map(context, locale: str = "en") -> dict[str, tuple[str, str, float]]:

    params = {"fmt": "json", "locale": locale}

    response = context.session.get(f"{API_BASE}/ref/taxonomy/ebird", params=params)
    response.raise_for_status()
    taxonomy_json = response.json()
    #logging.debug(f"taxonomy response: {taxonomy_json}")

    return {
        item["speciesCode"]: (item["comName"], item["sciName"], item["taxonOrder"])
        for item in taxonomy_json
    }


# --------------------------------------------------
#  Takes the results from aggregate_checklists and adds in information that isn't found in the checklists.
#  The data is then sorted with this new data, currently using the taxonomical ordering
# --------------------------------------------------
def enrich_and_sort_species(results: dict, taxonomy_map: dict[str, tuple[str, str, float]]) -> dict:

    updated_results = copy.deepcopy(results)

    for code, species_data in updated_results["species"].items():
        common_name, scientific_name, taxon_order = taxonomy_map.get(
            code, ("Unknown", "Unknown", float("inf"))
        )
        species_data["common_name"] = common_name
        species_data["scientific_name"] = scientific_name
        species_data["taxon_order"] = taxon_order

    updated_results["species"] = dict(
        sorted(updated_results["species"].items(), key=lambda item: item[1]["taxon_order"])
    )

    return updated_results

# --------------------------------------------------
# Count valid species.
# This excludes generic classifications (sp's) and checklist entries that have a 0 count
# --------------------------------------------------
def calculate_valid_species_count(results: dict) -> int:
    inaccurate_count = sum(
        1
        for species_data in results["species"].values()
        if species_data["individuals"] == 0 or "sp." in species_data["common_name"]
    )
    return len(results["species"]) - inaccurate_count


# --------------------------------------------------
# Export CSV file with detailed information about each species found in the trip.
# --------------------------------------------------
def export_csv(results, context):

    species = results["species"]

    fieldnames = [
        "Species",
        "Scientific Name",
        "eBird Species Code",
        "Individuals (Known Counts)",
        "Checklists Reporting Species",
        "Checklists With Unknown Counts",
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

        for code, bird in species.items():
            writer.writerow({
                "Species": bird["common_name"],
                "Scientific Name": bird["scientific_name"],
                "eBird Species Code": code,
                "Individuals (Known Counts)": bird["individuals"],
                "Checklists Reporting Species": len(bird["checklists"]),
                "Checklists With Unknown Counts": len(bird["unknown_count_checklists"])
            })

    print(f"\nCSV exported successfully: {OUTPUT_FILE}")

# --------------------------------------------------
# Check if the api_key is valid by making a lightweight request to eBird.
# --------------------------------------------------
def is_valid_ebird_api_key(api_key: str) -> bool:

    print("checking authentication...")
    resp = requests.get(
        f"{API_BASE}/ref/region/info/US",
        headers={"X-eBirdApiToken": api_key},
        timeout=10,
    )

    logging.debug(resp)

    if resp.status_code == 200:
        return True
    if resp.status_code in (401, 403):
        return False
    resp.raise_for_status()
    return False


# --------------------------------------------------
# Given a fractional hour value, return a string in "#h #m" format
# --------------------------------------------------
def format_duration(hours):
    total_minutes = round(hours * 60)
    h, m = divmod(total_minutes, 60)
    return f"{h}h {m:02d}m"


# --------------------------------------------------
# Main
# --------------------------------------------------
if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Retrieve and summarize eBird Trip Report data."
    )

    # Create a mutually exclusive group so the user must pick one, and can't pass both
    source_group = parser.add_mutually_exclusive_group(required=False)
    source_group.add_argument(
        "--trip-url",
        help="eBird Trip Report URL"
    )
    source_group.add_argument(
        "--trip-id",
        type=int,
        help="the ID of the trip report, an http call will be made with a url constructed with this ID"
    )

    parser.add_argument(
        "--req-limit",
        type=int,
        help="seconds to wait between API requests(default 1s)"
    )

    parser.add_argument(
        "-r","--reset",
        action="store_true",
        help="Reset saved info, eg: api key, you will be prompted to re-enter the info."
    )

    parser.add_argument(
        "-v","--verbose",
        action="count",
        default=0,
        help="how much output you want.  Maps to log level, 0=WARNING, 1=INFO, 2=DEBUG"
    )

    args = parser.parse_args()

    REQ_LIMIT = args.req_limit
    if not REQ_LIMIT:
        REQ_LIMIT = 1

    log_levels = [logging.WARNING, logging.INFO, logging.DEBUG]
    level = log_levels[min(args.verbose, len(log_levels) - 1)]
    logging.basicConfig(level=level)


    #################
    # Context Setup, prompting input from user when needed

    trSource: TripReportSource
    if args.trip_url:
        trSource = UrlTripReportSource(url=args.trip_url)
    elif args.trip_id:
        trSource = IdTripReportSource(id=args.trip_id)
    else:
        trip_url = input("Enter eBird Trip Report URL : ")
        if not trip_url:
            parser.error("Trip Report URL cannot be empty.")
        trSource =  UrlTripReportSource(url=trip_url)


    apiKeyVal = None if args.reset else keyring.get_password(SERVICE_NAME, API_KEY_NAME)
    if not apiKeyVal:
        while True:
            apiKeyVal = input("Enter your eBird API key: ").strip()   # not pw guarded, user clarity is more important than security in this case
            if not apiKeyVal:
                print("API key cannot be empty.")
                continue
            if not is_valid_ebird_api_key(apiKeyVal):
                print("Invalid eBird API key. Please try again.")
                continue
            break

        keyring.set_password(SERVICE_NAME, API_KEY_NAME, apiKeyVal)


    #################
    # BEGIN session scope -- all ebird requests should be within this block
    with requests.Session() as session:

        session.headers.update({
            "X-eBirdApiToken": apiKeyVal,
            "User-Agent": "eBird-Trip-Reporter/1.0"
        })

        ### Core Logic
        context = TripReportContext(source=trSource, session=session)

        checklist_ids = get_trip_checklist_ids(context)

        print(f"\nFound {len(checklist_ids)} checklists.")

        results = aggregate_checklists(context, checklist_ids)

        print(f"\nCollecting taxonomy data...")
        taxonomy_map = fetch_taxonomy_map(context)
        results = enrich_and_sort_species(results, taxonomy_map)

        print(f"\nFiltering out generic and uncounted species...")
        total_species_count = calculate_valid_species_count(results)

    #### END session scope


    print("\n---------- SUMMARY ----------")
    print("Total species count        : ", total_species_count)
    print("Total individual count     : ", results["total_known_individuals"])
    print("Total Checklists           : ", results["checklist_count"])
    print("Total Distance (km)        : ", round(results["total_distance_km"], 2))
    print("Total Distance (miles)     : ", round(results["total_distance_km"] * 0.621371, 2))
    print("Total Duration             : ", format_duration(round(results["total_duration_hours"], 2)))
    print("Nocturnal Distance (km)    : ", round(results["nocturnal_distance_km"], 2))
    print("Nocturnal Distance (miles) : ", round(results["nocturnal_distance_km"] * 0.621371, 2))
    print("Nocturnal Duration         : ", format_duration(round(results["nocturnal_duration_hours"], 2)))
    print("Nocturnal Wall Time        : ", format_duration(round(results["nocturnal_walltime_hours"], 2)))
    print("Diurnal Distance (km)      : ", round(results["diurnal_distance_km"], 2))
    print("Diurnal Distance (miles)   : ", round(results["diurnal_distance_km"] * 0.621371, 2))
    print("Diurnal Duration           : ", format_duration(round(results["diurnal_duration_hours"], 2)))
    print("Stationary Checklists      : ", results["missing_distance"])
    print("Checklists without time    : ", results["missing_duration"])
    print("-----------------------------")

    export_csv(results, context)