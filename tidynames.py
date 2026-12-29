"""Company names as people write them, from the SEC's filer names ("Bank Of America Corp. /de/" -> "Bank of America Corp.").

Used where scores.json is written (refresh_prices.py), so every page, email and feed shows the same clean name.
fundamentals.json keeps the SEC's own spelling, which funds.py matches against fund filings.
Fixes are keyed by the SEC's wording, not by ticker: if a company renames itself, its new name shows through."""
import re

# the SEC adds a state, country or "new" after a slash or backslash when two filers share a name
CODES = set("al ak az ar ca co ct de dc fl ga hi ia id il in ks ky la ma md me mi mn mo ms mt nc nd ne nh nj nm nv ny oh ok or pa pr ri sc sd "
            "tn tx ut va vt wa wi wv wy del new can cn uk fi on hk bc ab qc eng adr ats bda".split()) | {"delaware", "marshall islands", "cayman islands", "bermuda", "canada", "nevada"}
TAIL = re.compile(r"\s*(?:[/\\]\s*([A-Za-z][A-Za-z ]*?)\s*[/\\]?|\(([A-Za-z]{2})\)|[/\\])\s*$")
SMALL = {"Of", "And", "The", "For", "De", "Del", "Do", "Da", "Y"}
# capital letters kept when a whole name arrives in capitals, or restored when it was already written as a word
ACRONYMS = {w.capitalize(): w for w in """AAR ABM ACI ACNB ADMA AGCO AMC AMN AMTD ASML ATI AZZ BCE CACI CAE CBRE CGI CME CNA CPI CRA EOG EPR ESCO EVI FTI GATX GSI
    HNI ICU IDEX IDEXX IDT IMAX ING IQVIA ITT KLA LCI LSI MBIA MDU MGIC NVE OGE OSI PAMT RCI RLI SAP SBA SEI TAT UFP UGI UMH VSE WEC YPF OPKO EDAP ORIX
    USA US UBS MSCI NRG DTE CMS IBM CVS UPS AMD HP BRT AGNC HCI CSG REIT ONEOK PACCAR AMETEK""".split()}
NOT_ACRONYM = {"Ltd", "Dr", "Mfg", "Nth", "St", "Mr", "Mrs", "Sky", "Fly", "Dry", "My", "By", "Gym", "Spy", "Why"}
BRANDS = """STERIS MACOM EMCOR CONMED EVERTEC REGENXBIO ADTRAN OPENLANE NETSTREIT SANUWAVE HUTCHMED PLAYSTUDIOS ACRES INSMED ACCESS OUTFRONT ASML TORM NOVAGOLD
    TODAY LENSAR KKR TELUS ACCO REX SEALSQ ECARX JBT RBC BJ CVS""".split()
FIX = [(re.compile(rf"(?<![\w]){re.escape(a)}(?![\w])"), b) for a, b in {
    "Amazon Com": "Amazon.com", "Jpmorgan": "JPMorgan", "Coca Cola": "Coca-Cola", "Unitedhealth": "UnitedHealth", "Mcdonalds": "McDonald's", "Pepsico": "PepsiCo",
    "Nextera": "NextEra", "Conocophillips": "ConocoPhillips", "Lowes Companies": "Lowe's Companies", "Moodys": "Moody's", "Fedex": "FedEx", "Mercadolibre": "MercadoLibre",
    "O Reilly": "O'Reilly", "Autozone": "AutoZone", "Metlife": "MetLife", "Ebay": "eBay", "L3harris": "L3Harris", "Globalfoundries": "GlobalFoundries", "Blackberry": "BlackBerry",
    "Horton D R": "D.R. Horton", "Schwab Charles": "Charles Schwab", "Bristol Myers": "Bristol-Myers", "Colgate Palmolive": "Colgate-Palmolive", "Kimberly Clark": "Kimberly-Clark",
    "Take Two": "Take-Two", "Resmed": "ResMed", "Verisign": "VeriSign", "Nvidia": "NVIDIA", "Carmax": "CarMax", "Pultegroup": "PulteGroup", "Kohls": "Kohl's", "Dillards": "Dillard's",
    "Mettler Toledo": "Mettler-Toledo", "Harley Davidson": "Harley-Davidson", "Sherwin Williams": "Sherwin-Williams", "Allstate": "Allstate", "Keycorp": "KeyCorp", "Lpl": "LPL",
    "Franco Nevada": "Franco-Nevada", "Boise Cascade": "Boise Cascade", "Cboe": "Cboe", "Sitime": "SiTime", "Onespaworld": "OneSpaWorld", "Gigamedia": "GigaMedia", "Arcbest": "ArcBest",
    "G III Apparel": "G-III Apparel", "U S Physical": "U.S. Physical", "Bjs Restaurants": "BJ's Restaurants", "Bjs Wholesale": "BJ's Wholesale", "Fatpipe": "FatPipe",
    "Ameriserv": "AmeriServ", "Immucell": "ImmuCell", "Hewlett Packard": "Hewlett Packard", "Icici": "ICICI", "Hsbc": "HSBC", "Kb Home": "KB Home", "Petmed": "PetMed",
    "Abbvie": "AbbVie", "Dexcom": "DexCom", "Paypal": "PayPal", "Gamestop": "GameStop", "Netapp": "NetApp", "America Movil Sab": "America Movil SAB", "Sab De Cv": "SAB de CV",
    "Csl": "CSL", "Tjx": "TJX", "Wafd": "WaFd", "Siriusxm": "SiriusXM", "Msc": "MSC", "Wd 40": "WD-40", "Nuscale": "NuScale", "Quicklogic": "QuickLogic", "Egain": "eGain",
    "Neuroone": "NeuroOne", "J M Smucker": "J.M. Smucker", "BJs RESTAURANTS": "BJ's Restaurants", "aTYR PHARMA": "aTyr Pharma", "GLOBALFOUNDRIES": "GlobalFoundries",
    "Jack In The Box": "Jack in the Box", "A.k.a.": "a.k.a."}.items() if a != b]
FORMS = [(re.compile(p), r) for p, r in ((r"\bINC\b", "Inc"), (r"\bHOLDINGS\b", "Holdings"), (r"\bGROUP\b", "Group"), (r"\bCORP\b", "Corp"), (r"\bCO\b(?!\w)", "Co"), (r"\bLTD\b", "Ltd"), (r"\bL\.p\.", "L.P."), (r"\bPlc\b", "plc"), (r"\bN\.v\.", "N.V."),
                                         (r"\bS\.[aA]\.[bB]\.", "S.A.B."), (r"\bS\.a\.(?!b)", "S.A."), (r"\bA/s\b", "A/S"), (r"\bI/o\b", "I/O"), (r"\bM/i\b", "M/I"))]

def word(w, first):
    if not first and w in SMALL: return w.lower()
    if w in ACRONYMS: return ACRONYMS[w]
    if re.fullmatch(r"[A-Z][a-z]{1,3}", w) and not re.search("[aeiouy]", w[1:]) and w[0] not in "AEIOU" and w not in NOT_ACRONYM: return w.upper()   # Ppg, Rpm, Csx
    if re.fullmatch(r"[A-Z]\.(?:[a-z]\.)+", w): return w.upper()                       # W.w. -> W.W.
    m = re.fullmatch(r"(.*\b)?Mc([a-z])([a-z]{3,}.*)", w)                             # Mckesson -> McKesson
    if m: return f"{m[1] or ''}Mc{m[2].upper()}{m[3]}"
    m = re.fullmatch(r"(.+-)mc([a-z])([a-z]{3,})", w)                                 # Freeport-mcmoran
    if m: return f"{m[1]}Mc{m[2].upper()}{m[3]}"
    return w

def tidy(n):
    s = re.sub(r"\s+", " ", n or "").strip()
    while True:                                                                      # the SEC's codes at the end
        m = TAIL.search(s)
        code = m and (m[1] or m[2] or "").lower()
        if not m or len(s[:m.start()].strip()) < 3 or (code and code not in CODES) or re.search(r"\bSA/NV$", s): break
        s = s[:m.start()].rstrip(" ,")
    s = re.sub(r"\b(Plc|PLC)\\\w+$", r"\1", s)
    ends = {"INC", "CORP", "CO", "LTD", "PLC", "LLC", "LP", "SA", "NV", "AG", "SE", "HOLDINGS", "GROUP", "USA", "US", "II", "III", "S.A.B."}
    ws = s.split(" "); core = [w.strip(",.") for w in ws if re.search("[A-Za-z]", w) and w.strip(",.").upper() not in ends and w not in ("de", "C.V.")]
    # a name the company itself writes in capitals comes with its own punctuation ("GRAIL, Inc."); the SEC's capitals don't
    if core and not re.search(r"\b(Inc|Corp|Co|Ltd)\.$", s) and all(w == w.upper() for w in core) and any(len(re.sub("[^A-Z]", "", w)) >= 5 for w in core):   # "NEWMONT Corp", "PROCTER & GAMBLE Co"
        if not (len(core) == 1 and core[0] in BRANDS):
            keep = {"PLC", "LLC", "LP", "SA", "NV", "AG", "SE", "USA", "US", "II", "III", "S.A.B"}
            ws = [w if w.strip(",.") in keep or w.strip(",.") in BRANDS or not w.isupper() else "-".join(re.sub(r"[A-Z].*", lambda m: m[0].capitalize(), p) for p in w.split("-")) for w in ws]
    s = " ".join(ws)
    for rx, r in FORMS: s = rx.sub(r, s)
    for rx, r in FIX: s = rx.sub(r, s)
    return " ".join(word(w, i == 0) if "'" not in w else w for i, w in enumerate(s.split(" ")))
