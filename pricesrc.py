"""
Where Keel's daily stock prices come from. Owner's rule (Dec 13, 2026): only data that is public domain or
free to republish commercially, never a paid service and never a site whose terms forbid it.

Status (Dec 13, 2026): no such source is available.
  - Nasdaq's public endpoints: personal, non-commercial use only (nasdaq.com/legal). Not used since Dec 13.
  - IEX Historical Data (the only US exchange data free to redistribute, iex.io/legal/hist-data-terms):
    downloads offline since Nov 14, 2026 ("Historical PCAP data is not currently available for direct
    download"); Keel has asked IEX Market Operations for access.
  - The consolidated tape and other exchanges' feeds charge fees.

Until a source returns, closes() answers nothing and Keel keeps the last stored closes in history.json,
labeled with their date on the site. To plug a source in, make closes() return
{ticker: {"px": close, "vol": volume in shares}} for the session `day`, and set NAME and CREDIT
(shown on the data sources page and next to prices).
"""
NAME = None     # e.g. "IEX"
CREDIT = None   # attribution text the source requires, shown wherever its prices appear

def closes(tickers, day):
    """Official or last-trade closes for `day` (ISO date). {} when no free source is available."""
    return {}
