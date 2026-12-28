"""
Keel's public record: once a day, the morning's ratings for every stock, frozen in a file that is never edited,
with a fingerprint (SHA-256) chained to the day before, so no past rating can be changed without it showing.

  python tools/record.py site record     (run by the morning rebuild; does nothing if today's file exists)

Writes record/YYYY-MM-DD.json (one stock per line) and appends to record/ledger.csv:
  date,count,sha256,chain        chain = SHA-256 of (previous chain + this file's SHA-256)
The workflow commits both to the public GitHub repository (a dated, public history) and, when the
OpenTimestamps client is installed, stamps each file on the Bitcoin blockchain (record/YYYY-MM-DD.json.ots).
Anyone can check a day: download the file, compute its SHA-256, compare with the ledger and the commit.
"""
import csv, datetime as dt, hashlib, json, os, subprocess, sys
from zoneinfo import ZoneInfo

FORMULA = "Keel Score v1 (see https://keelratings.com/methodology)"

def rating(score, labels):
    for name, cut in labels:
        if score >= cut: return name
    return "Rough" if labels else ""   # below every cut-off (until Dec 28, 2026 this said "Choppy")

def main(site, rec):
    S = json.load(open(os.path.join(site, "scores.json")))
    today = dt.datetime.now(ZoneInfo("America/New_York")).date()
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import status
    if not status.trading(today):
        print(f"record: {today} is not a trading day, nothing recorded"); return None
    day = today.isoformat()
    os.makedirs(rec, exist_ok=True)
    path = os.path.join(rec, f"{day}.json")
    if os.path.exists(path):
        print(f"record: {day} already exists, left unchanged"); return None
    F = S["fields"]; ix = {k: i for i, k in enumerate(F)}
    labels = S.get("labels") or []
    rows = sorted(([r[ix["t"]], r[ix["score"]], rating(r[ix["score"]], labels), r[ix["g"]], r[ix["passed"]]] for r in S["rows"]), key=lambda x: x[0])
    head = {"date": day, "asOf": S.get("asOf"), "filingsAsOf": S.get("fundamentalsAsOf"), "formula": FORMULA, "count": len(rows),
            "columns": ["ticker", "score", "rating", "grades (value, growth, profitability, health, momentum)", "chart checks passed of 14"]}
    body = "{\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in head.items()) + ',\n"rows": [\n' \
        + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows) + "\n]}\n"
    data = body.encode()
    with open(path, "wb") as fh: fh.write(data)
    h = hashlib.sha256(data).hexdigest()
    led = os.path.join(rec, "ledger.csv")
    prev = "0" * 64
    if os.path.exists(led):
        with open(led) as fh:
            rs = list(csv.DictReader(fh))
        if rs: prev = rs[-1]["chain"]
    chain = hashlib.sha256((prev + h).encode()).hexdigest()
    new = not os.path.exists(led)
    with open(led, "a", newline="") as fh:
        w = csv.writer(fh)
        if new: w.writerow(["date", "count", "sha256", "chain"])
        w.writerow([day, len(rows), h, chain])
    print(f"record: {day}, {len(rows)} stocks, sha256 {h}")
    try:   # an independent timestamp on the Bitcoin blockchain; optional
        subprocess.run(["ots", "stamp", path], check=True, timeout=120, capture_output=True)
        print("record: OpenTimestamps proof requested")
    except Exception as ex:
        print("record: no OpenTimestamps proof this time:", ex)
    return path

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "site", sys.argv[2] if len(sys.argv) > 2 else "record")
