"""Point the https/no-www redirect in a built .htaccess at the Hostinger domain.

    python tools/hostinger_htaccess.py /tmp/www/.htaccess https://keelratings.com

pages.py writes the redirect for SITE_URL, which is the GitHub Pages address until the owner sets the
SITE_URL variable. The copy published to Hostinger always redirects to its own domain instead.
"""
import re, sys

path, url = sys.argv[1], sys.argv[2]
host = re.sub(r"^https?://", "", url).split("/")[0].strip()
if not re.fullmatch(r"[A-Za-z0-9.-]+", host):
    sys.exit(f"hostinger_htaccess: not a domain: {url!r}")
src = open(path).read()
out, n = re.subn(r"(RewriteRule \^ https://)[^%\s]+(%\{REQUEST_URI\})", lambda m: m.group(1) + host + m.group(2), src)
if n != 1:
    sys.exit(f"hostinger_htaccess: expected one redirect rule in {path}, found {n}")
open(path, "w").write(out)
print(f"hostinger_htaccess: redirect -> https://{host}")
