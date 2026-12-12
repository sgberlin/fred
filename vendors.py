"""
Keel vendor spending signals: the slot for Ramp Rate (or any similar vendor-spend data).

Ramp Rate tracks how many businesses on Ramp pay a given vendor, how fast that is growing, and
who is switching away. Many vendors are public companies (Salesforce, Zoom, Snowflake, Datadog,
HubSpot...), so "more businesses started paying Datadog this quarter" is an early read on revenue.

Ramp's API access is by request (ramp.com/data-partnerships), and its terms for reuse aren't
published, so this module does nothing until you have access and have checked the terms.
When you do: write `fetch_signals()` against the API you are given, return a dict
{ticker: {"tag": short card label, "note": one or two sentences, "url": https link}}, and
the site will show it on each card and in each stock's panel, credited to `SOURCE`.

VENDOR_TICKERS maps vendor names as they appear in spend data to stock tickers, to save time.
"""
import datetime as dt, json, os

SOURCE = "Ramp Rate (vendor adoption from Ramp business spending)"

VENDOR_TICKERS = {
    "Salesforce": "CRM", "Slack": "CRM", "Tableau": "CRM", "Zoom": "ZM", "Snowflake": "SNOW", "Datadog": "DDOG",
    "HubSpot": "HUBS", "Atlassian": "TEAM", "Jira": "TEAM", "Confluence": "TEAM", "Monday.com": "MNDY", "Asana": "ASAN",
    "DocuSign": "DOCU", "Dropbox": "DBX", "Box": "BOX", "Shopify": "SHOP", "Adobe": "ADBE", "Figma": "FIG",
    "Microsoft": "MSFT", "Google Workspace": "GOOGL", "Google Cloud": "GOOGL", "Amazon Web Services": "AMZN",
    "Oracle": "ORCL", "ServiceNow": "NOW", "Workday": "WDAY", "Intuit": "INTU", "QuickBooks": "INTU",
    "Paycom": "PAYC", "Paylocity": "PCTY", "ADP": "ADP", "Gusto": None, "Twilio": "TWLO", "Okta": "OKTA",
    "CrowdStrike": "CRWD", "Zscaler": "ZS", "Cloudflare": "NET", "MongoDB": "MDB", "Elastic": "ESTC",
    "GitLab": "GTLB", "Confluent": "CFLT", "HashiCorp": "IBM", "Freshworks": "FRSH", "Zendesk": None,
    "Sprout Social": "SPT", "Klaviyo": "KVYO", "Wix": "WIX", "Squarespace": None, "GoDaddy": "GDDY",
    "Uber": "UBER", "Lyft": "LYFT", "DoorDash": "DASH", "Airbnb": "ABNB", "Expedia": "EXPE", "Booking.com": "BKNG",
    "Delta Air Lines": "DAL", "United Airlines": "UAL", "American Airlines": "AAL", "Southwest Airlines": "LUV",
    "Marriott": "MAR", "Hilton": "HLT", "FedEx": "FDX", "UPS": "UPS", "Costco": "COST", "Home Depot": "HD",
    "Staples": None, "Apple": "AAPL", "Dell": "DELL", "HP": "HPQ", "LinkedIn": "MSFT", "Meta": "META",
    "Pinterest": "PINS", "Reddit": "RDDT", "Snap": "SNAP", "Spotify": "SPOT", "Netflix": "NFLX",
    "Samsara": "IOT", "Toast": "TOST", "Bill.com": "BILL", "Expensify": "EXFY", "Nvidia": "NVDA", "Palantir": "PLTR",
}

def fetch_signals():
    """Return {ticker: {"tag", "note", "url"}} once you have data access. Until then, nothing."""
    return {}

def build(site):
    v = fetch_signals()
    path = os.path.join(site, "vendors.json")
    if not v:
        # leave real data from an earlier run alone; otherwise publish an empty list, so the app's request
        # for vendors.json succeeds (no 404) and it simply shows no spending signals
        if not os.path.exists(path):
            with open(path, "w") as fh:
                json.dump({"source": SOURCE, "asOf": None, "v": {}}, fh, separators=(",", ":"))
        return None
    with open(path, "w") as fh:
        json.dump({"source": SOURCE, "asOf": dt.date.today().isoformat(), "v": v}, fh, separators=(",", ":"))
    return len(v)
