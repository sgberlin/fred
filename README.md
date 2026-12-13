# Keel: the open stock score

A free stock scanner that shows its working. Every US-listed stock gets a Keel Score built from seven company checks (SEC filings) and 14 chart checks (a year of prices), with every point visible. Visitors can re-weight the score to suit how they invest, and the track record is public from day one. There's no paid data, no API keys and no server, and nothing is locked.

## What's on the site

| View | What it does |
|---|---|
| **Rankings** | ~4,000 stocks ranked as cards or a sortable table. Each card has a score ring, a rating (Flagship, Steady, Sound, Fair, Choppy, Rough), a "what drives it" bar for each of the five groups with A–F grades, its rank overall and in its industry, a 6-month chart and tags (P/E, insider buying, trend, earnings date, reporting currency). Filters cover sector, size, rating, trend, insider buying, earnings this week, foreign companies and the watchlist. |
| **Your weights** | Sliders for Value, Growth, Profitability, Health, Momentum and Insider buying (0–2×), plus presets: Value hunter, Growth, Quality and Trend follower. All ~4,000 stocks are re-scored and re-ranked instantly in the browser. |
| **Stock panel** | The full breakdown: the bar for each group, all 7 company checks with their points, all 14 chart checks marked pass or fail, the 6-month chart, score history, insider purchases, a side-by-side with its 5 closest industry peers, key numbers, links to SEC filings, and a shareable image. |
| **Today** | Rating upgrades and downgrades, the biggest score moves, fresh 10-K, 10-Q and 8-K filings (with the 8-K items translated into plain words), insider buying in the last week, new 52-week highs among top-rated stocks, and companies reporting earnings today and on the next trading day. |
| **Track record** | Each morning the top 10% and bottom 10% by score are locked in; their next-session returns are tracked against the S&P 500 and the average stock. Nothing is back-filled. |
| **Portfolio** | Paste holdings (`AAPL 10`, `MSFT 25%` or just tickers) or upload a broker CSV to get a value-weighted score, holdings by rating, sector mix, weakest links with higher-rated peers, and upcoming earnings and insider buying. It runs entirely in the browser. |
| **Map** | The 500 largest stocks by sector, colored by today's move or by rating. |
| **Crypto** | The top 30 coins (no stablecoins or wrapped tokens) with a Trend grade from the same chart checks. Coins get no Keel Score, because they have no financial statements. |
| **Earnings** | Upcoming reports with each company's rating. |
| **Economy** | Leading signals that tend to turn before jobs, earnings and stock prices: jobless claims, the yield curve, financial conditions, the Sahm recession rule, building permits and retail sales, plus unemployment, inflation and the Fed's rate. Each shows its trend, any warning level and its next release date. There's also a **Ramp AI Index** panel: the share of US businesses actually paying for AI (from 70,000+ businesses' card and bill-pay spending), the OpenAI vs Anthropic vs xAI race, and adoption by company size and industry. |
| **Attention** | How many people read each company's Wikipedia article each day. Spikes (2× the usual readers or more) show as a tag on cards, a filter, a "Today" section and a 30-day chart in each stock's panel. It's a signal only, not part of the score. |
| **Free edition strip** | Insider buying, new filings, estimated earnings dates, rating changes and ECB currency rates. (The market weather needed prices and is off since Dec 13, 2026.) |

The design works in light and dark mode.

## Where the data comes from (all free, no keys)

- **SEC EDGAR**: company financials. The bulk tables are used for US-format filers. Each company's own data is used for foreign companies and those reporting in other currencies (TSMC, ASML, Novo Nordisk, SAP and so on). Form 4 filings are used for insider buying, and the live filing feed for "Today".
- **SEC company facts** (`secmeta.py`): industry codes (SIC, grouped into sectors by `tools/sic_sectors.json`), earnings-release dates from 8-K filings, and shares outstanding. Since Dec 13, 2026 Keel uses only data that is public domain or free to republish, so it shows no stock prices: Nasdaq, FINRA and CoinGecko data were dropped (see `pricesrc.py`).
- **European Central Bank** (through Frankfurter): daily exchange rates, for the currency strip, the dollar index and converting foreign profits for the P/E.
- **CoinGecko and Coinbase/Kraken**: crypto rankings, prices and daily history.
- **FRED** (Federal Reserve Bank of St. Louis), with a **free API key**: the economy signals and the Ramp AI Index. Ramp's terms are "Copyright Ramp Business Corporation. Citation required," and the site shows that credit wherever the numbers appear.
- **Wikimedia**: daily Wikipedia reader counts, free and without a key.

## The scripts

| File | Runs | Does |
|---|---|---|
| `build_scores.py` | every weekday before the open | SEC financials, foreign companies, earnings dates, currencies, the last session's closes, chart-check inputs, insider filings, track record, crypto |
| `refresh_prices.py` | with each rebuild | re-scores and ranks, the "Today" feed; prices only once `pricesrc.py` names a source free to republish (none since Dec 13, 2026) |
| `crypto.py` | every 2 hours, every day | crypto prices and trend grades |
| `history.py`, `technicals.py`, `insiders.py`, `foreign.py`, `fx.py`, `track.py` | called by the above | price history, chart checks, Form 4, foreign filers, currencies, track record |
| `economy.py` | each morning, then every 3 hours | FRED signals and the Ramp AI Index (needs `FRED_API_KEY`) |
| `attention.py` | each morning | matches stocks to Wikipedia articles (up to 500 new ones a run, so the first week fills in gradually) and reads their daily readers |
| `vendors.py` | each morning | an empty slot for Ramp Rate vendor data; see "Ramp Rate" below |
| `relay/worker.js` | optional | a free Cloudflare Worker for real-time quotes on the watchlist, portfolio and open stock |

## Put it online (about 10 minutes, then the first run takes ~40)

1. Create a **public** GitHub repository and upload everything here, including the hidden `.github` folder. (Public repositories get unlimited free Actions minutes; a private one would run out on this schedule.)
2. **Settings → Pages**: set Source to **GitHub Actions**.
3. **Settings → Secrets and variables → Actions → Variables**: add `SEC_USER_AGENT` with a value like `Keel scanner you@yourdomain.com`. The SEC asks automated users to identify themselves this way.
   Then under **Secrets** (same page), add `FRED_API_KEY`. Get the key free at fred.stlouisfed.org: My Account → API Keys → Request API Key. Without it, everything except the Economy page still works.
4. **Actions → Refresh scores and publish → Run workflow** with mode `full`. The first run downloads a year of prices for every stock and a few days of insider filings, which takes about 40 minutes. After that it runs itself.

The repository includes today's data, so the site works even before the first run. The track record and score history are left out on purpose: they start on the day your site goes live, so no result is ever back-filled.

To run it on your own computer:
```bash
python3 build_scores.py site       # full build; Python 3.9+, standard library only
python3 refresh_prices.py site     # prices only, about 2 minutes
cd site && python3 -m http.server 8000
```

## The score

| Company check (SEC filings) | Measures | Points |
|---|---|---|
| Earnings growth | Diluted EPS vs a year earlier (net income when there's no per-share figure) | −3 to +4 |
| Sales growth | Revenue vs a year earlier, same accounting line both years | −2 to +3 |
| Profitability | Net income ÷ revenue | −2 to +3 |
| Cash generation | (Operating cash flow − capex) ÷ revenue | −2 to +3 |
| Balance sheet | Net debt ÷ EBITDA, latest quarter | −3 to +3 |
| Valuation | Price ÷ EPS, or market cap ÷ net income in dollars | −2 to +3 |
| Share count | Change in diluted shares | −3 to +3 |

There are also **14 chart checks**: price above its 20-, 50- and 200-day averages; 20-day above 50-day; 50-day above 200-day; 200- and 50-day averages rising; within 15% of the 52-week high; at least 30% above the 52-week low; up over 3 and 6 months; beating the S&P 500 over 6 months; RSI between 40 and 75; more volume on up days than down days. Points are the number passed minus 7.

**Ratings** come from where a score falls that day: Flagship is the top 2%, Steady the next 8%, Sound down to the top 35%, Fair the middle 30%, Choppy the next 20% and Rough the bottom 15%. **Grades** (A–F) use fixed cutoffs per group, so a grade means the same thing every day. With custom weights, ratings are recalculated from the visitor's own scores. A check with missing data counts as 0.

## Limits

- Company checks use annual filings; valuation and most chart checks move with the price all day.
- Banks and insurers have no free cash flow or debt-to-EBITDA, so they're scored on the remaining checks.
- Foreign companies reporting in currencies the ECB doesn't publish (such as TSMC in Taiwan dollars) have no valuation check. Some file their annual report late in the year, so their figures can be a year old.
- A company whose ticker moves to a brand-new SEC registration (after a holding-company reorganization, for example) drops out until that registration files its first report.
- The VIX "fear gauge" isn't in the free feeds.
- Not investment advice.

## Ramp Rate (vendor spending), when you have access

Ramp Rate tracks how many businesses pay each vendor, how fast that's growing and who's switching. For public vendors (Salesforce, Zoom, Datadog and many more) that's an early read on revenue. Access to its API is by request at ramp.com/data-partnerships, and Ramp doesn't publish reuse terms for it. So `vendors.py` is an empty slot: once you have access and Ramp's OK to show the data, fill in `fetch_signals()`. Cards and stock panels then show it automatically, credited to Ramp. `VENDOR_TICKERS` already maps about 80 common vendors to their tickers.

## Not built yet

Accounts and alerts. Free options: Supabase for sign-in and saved lists, Resend's free tier for emails. The "Today" feed already finds rating changes; an alert job would email the people watching each changed stock.

## Design standards

The design rules (color tokens, type, sizes, components, number formats, accessibility) live in the Keel design standards doc. Before shipping a change to `site/index.html`, paste `tools/measure.js` into the browser console with the page open (or run it with Playwright's `page.evaluate`). It reports every pill, tag and button whose label is off-center by more than 1px, plus the heights in use.

## Stock pages, alerts and the installable app

`pages.py` runs after every refresh (about 15 seconds) and writes:

- `stocks/<TICKER>/`: one page per stock with its score, rating, grades and every check in plain words, made to be found by search engines and shared. The app links to it from each stock, and `?s=TICKER` opens any stock in the app.
- `og/<TICKER>.png`: link-preview images for the 600 largest stocks (`og/keel.png` for the rest and the home page).
- `feed.xml`: every rating upgrade and downgrade, newest first, as RSS. Stocks that have changed rating also get `stocks/<TICKER>/feed.xml`. The history is kept in `feeds.json` for 120 days.
- `sitemap.xml`, `robots.txt` (search engines and AI assistants welcome, `/api/` excluded) and `llms.txt` (a plain summary of Keel for AI assistants, with today's numbers).
- `home.json`: the small file behind the landing page's ticker and try-a-ticker card.
- Link-preview tags, structured data (Organization, WebSite, WebApplication with prices, FAQ) and live counts in the hand-written pages.
- `.htaccess` for Hostinger: clean addresses, HTTPS only, and security headers, including a script policy that allows exactly the inline scripts the pages contain.

The site can be installed on a phone or desktop (Add to Home Screen): `manifest.webmanifest`, `icons/`, and `sw.js`, which opens instantly and shows the last data when offline.

## Settings that need an account: `site/config.json`

```json
{"relay": "", "cfBeacon": "", "api": ""}
```

- `relay`: the address of your Cloudflare Worker (see `relay/worker.js`). Watchlist, portfolio and the open stock then update every 10 seconds.
- `cfBeacon`: the token from Cloudflare Web Analytics (free, no cookies, no consent banner). Leave empty for no analytics.
- `api`: where the accounts API lives. Leave empty in the repo; the deploy to keelratings.com sets it to `/api`. Without it, sign-up forms say accounts open soon.

## Your own domain

Settings > Pages > Custom domain, then a CNAME record at your DNS host pointing to `sgberlin.github.io`. Stock pages, feeds and previews pick up the new address on the next run. Add the domain to `ALLOWED_ORIGINS` in `relay/worker.js` too.

## Fund ownership, short selling, dividends, compare and paper trading

- `funds.py`: who owns each stock, from the SEC's quarterly Form 13F data sets (every manager over $100M). Holdings are matched to tickers by company name and confirmed by price (value per share must match the stock's close on the quarter's last day, allowing for later splits). Garbled rows are dropped. Writes `funds.json`; reruns only when the SEC posts a new quarter.
- `shorts.py`: FINRA daily short sale volume, 20 trading days per stock (`shorts.json`).
- `dividends.py`: dividend per share by year from SEC XBRL frames: yield (worked out from the live price), years of raises, payout (`dividends.json`, weekly). One-off special dividends are replaced by the regular amount.
- The app adds filters (Pays dividends, Funds buying, Short selling rising), sorts, stock-panel sections, Today lists, a Compare view (`#compare?c=AAPL,MSFT`), a browser-saved Paper portfolio (`#paper`) and 1-week / 1-month / year-to-date map views (`per` column from `refresh_prices.py`).

## Site layout: landing page, app, legal pages

- `/` is the landing page, `/app` the app (it was the home page; old `/#today`-style links are forwarded), `/pricing`, `/methodology`, `/terms`, `/privacy`, `/disclaimer`, `/contact`.
- The hand-written pages are built from `pages_src/` by `python3 tools/build_static.py` (shared header, footer and disclaimers). Edit the source, run the builder, commit both. Styles: `site/css/site.css`; scripts: `site/js/` (no inline scripts, so the security policy can stay strict).
- Fonts are served from the site (`site/fonts/`), not Google: no third-party requests on any page.

## Accounts and Pro: `site/api/` (PHP 8.1+, runs on Hostinger)

- Sign-in by emailed one-time link (no passwords). New emails become free accounts; `?ref=CODE` invites give a month of Pro.
- Forms are protected without a CAPTCHA: hidden honeypot field, a signed expiring challenge, a small proof of work the browser solves while you type, single-use challenges, rate limits per IP (hashed) and per email, same-origin checks. Tests: `tools/test_api/`.
- Pro: a 14-day trial with no card, then Stripe Checkout ($15/month or $129/year; founding members $79/year). Free Pro time carries into Checkout as the trial, so billing starts when it ends. Stripe's billing portal handles cancelling, card changes and invoices. Webhooks (`/api/stripe`) keep plans in step; invite rewards are a $9 credit on the inviter's Stripe balance (or a free month if they don't subscribe).
- Synced watchlist, paper portfolio and saved screens; rating alerts by email (5 stocks free, unlimited Pro); a Monday digest (Pro gets the briefing with fund buying and insider buys); trial-ending and yearly-renewal reminders; one-click unsubscribe; data export and account deletion.
- `cron.php` runs hourly from Hostinger's cron. Settings live outside the website in `keel-private/config.php`, written by the deploy from GitHub secrets (`tools/keel_config.py`).
