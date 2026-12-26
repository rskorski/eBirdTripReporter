# eBird Trip Reporter

A small Python script that gathers the checklists in an eBird Trip Report, summarizes species and birding effort, and exports the species results to a CSV file.  The extra data in the summary gives the effort information that is useful for events like the Audubon Christmas Bird Count.

## Requirements

-   Python 3.10 or newer
-   An eBird API key
-   The Python `requests` package

Install the dependency:

``` bash
python -m pip install requests
```

## 1. Get an eBird API key

The script uses an eBird API key (also called an API token) to retrieve checklist details and taxonomy information from the eBird website.

1.  Sign in to your eBird account.
2.  Open the [eBird API documentation](https://documenter.getpostman.com/view/664302/S1ENwy59) and follow its instructions for obtaining an API key.
3.  Keep the key private. Treat it like a password: don't post it publicly or commit it to the repository.

## 2. Set the API key

The script reads the key from an environment variable named `EBIRD_API_KEY`. Set that variable before running the script.

### Windows --- PowerShell

For the current PowerShell session:

``` powershell
$env:EBIRD_API_KEY = "paste-your-api-key-here"
```

### Windows --- Command Prompt

For the current Command Prompt session:

``` cmd
set EBIRD_API_KEY=paste-your-api-key-here
```

### macOS / Linux --- Terminal

For the current terminal session:

``` bash
export EBIRD_API_KEY="paste-your-api-key-here"
```

These commands set the variable for that terminal session. If you open a new terminal, you'll need to set it again.

## 3. Run the script

Run the script, and it will prompt you to enter the Trip Report URL, the same url you'd use in your brwser to view the trip.  
Ex: https://ebird.org/tripreport/123456

``` powershell
PS C:\eBirddTripReporter>  python .\eBirdTripReporter.py
Enter eBird Trip Report URL : https://ebird.org/tripreport/123456
```

## Output

The console will have a printout of the summary.  There is much of the same information you'll find on eBird, the additions are:
  - total individual counts
  - total distance and time
  - diurnal and nocturnal distance and time

an **ebird_trip_summary.csv** file will also be created which contains info for each species found in the trip.  The file is created in the current working directory.


## Optional arguments
`--trip-url <URL>`
`--trip-id <ID>`
Pass in the trip report URL or ID through the command line, avoids being prompted for input when running the script.  Use one or the other, not both.

`--req-limit SECONDS`               
Number of seconds to wait between checklist requests. Defaults to 1 second.

`-v`
Verbose input.  `v` will give some extra info, `vv` will give debugging info, such as full json response dumps.
  -----------------------------------------------------------------------