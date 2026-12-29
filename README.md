# eBird Trip Reporter

A Python script that gathers the checklists in an eBird Trip Report, summarizes species and birding effort, and exports the species results to a CSV file.  The extra data in the summary gives the effort information that is useful for events like the Audubon Christmas Bird Count.

## Requirements

-   Python 3.10 or newer
-   The python packages listed in requirements.txt
-   An eBird API key

Install the  ptyhon dependencies:

``` bash
python -m pip install -r requirements.txt
```

## 1. Get an eBird API key

The script uses an eBird API key (also called an API token) to retrieve checklist details and taxonomy information from the eBird website.

1.  Sign in to your eBird account.
2.  Open the [eBird API documentation](https://documenter.getpostman.com/view/664302/S1ENwy59) and follow its instructions for obtaining an API key.
3.  Keep the key private. Treat it like a password: don't post it publicly or commit it to the repository.

## 2. Run the script

Run the script, and it will prompt you to enter the necessary input along the way.

**API key**: the value you got from step one.  When entered, it will be saved in your user keyring for safe storage and reused in later sessions. \
**Trip Report URL**: the same url you'd use in your browser to view the trip, ex: https://ebird.org/tripreport/123456

## Output

The console will have a printout of the summary.  it has information you'll also find on eBird, the additions are:
  - total individual counts
  - total distance and time
  - diurnal and nocturnal distance and time

an **ebird_trip_summary.csv** file will also be created which contains info for each species found in the trip.  The file is created in the current working directory.

## Optional arguments
`--trip-url <URL>` \
`--trip-id <ID>` \
Pass in the trip report URL or ID through the command line, avoids being prompted for input when running the script.  Use one or the other, not both.

`--req-limit <SECONDS>` \
Number of seconds to wait between checklist requests. Defaults to 1 second.

`--reset` \
Reset saved info, eg: api key, you will be prompted to re-enter the info.

`-v` \
Verbose input.  `v` will give some extra info, `vv` will give debugging info, such as full json response dumps.
