"""Prints the accounts settings file (config.php) for keelratings.com from GitHub secrets and variables.
The deploy step pipes it straight to the server over SSH, outside the public website; nothing is logged."""
import json, os
env = os.environ.get
cfg = {
    "site": env("SITE_URL") or "https://keelratings.com",
    "secret": env("KEEL_SECRET"),
    "db": {"dsn": env("KEEL_DB_DSN"), "user": env("KEEL_DB_USER"), "pass": env("KEEL_DB_PASS")},
    "mail": {"transport": "smtp", "host": env("KEEL_SMTP_HOST") or "smtp.hostinger.com", "port": int(env("KEEL_SMTP_PORT") or 465),
             "user": env("KEEL_SMTP_USER") or "info@keelratings.com", "pass": env("KEEL_SMTP_PASS"),
             "from": env("KEEL_SMTP_USER") or "info@keelratings.com", "from_name": "Keel Ratings",
             "address": env("KEEL_POSTAL_ADDRESS") or "Gizlen Global LLC, Ridgefield, NJ, USA"},
    "stripe": {"secret": env("STRIPE_SECRET_KEY") or "", "webhook": env("STRIPE_WEBHOOK_SECRET") or "",
               "price_month": env("STRIPE_PRICE_MONTH") or "", "price_year": env("STRIPE_PRICE_YEAR") or "",
               "tax": (env("STRIPE_TAX") or "") == "true", "tos": (env("STRIPE_TOS") or "") == "true"},
    "contact_to": env("KEEL_CONTACT_TO") or "info@keelratings.com",
    "pow_bits": int(env("KEEL_POW_BITS") or 16),
}
missing = [k for k, v in [("KEEL_SECRET", cfg["secret"]), ("KEEL_DB_DSN", cfg["db"]["dsn"])] if not v]
if missing:
    raise SystemExit("missing secrets: " + ", ".join(missing))
s = json.dumps(cfg).replace("\\", "\\\\").replace("'", "\\'")
print("<?php\n// Written by the GitHub deploy from repository secrets. Changes here are overwritten on the next deploy.\nreturn json_decode('" + s + "', true);")
