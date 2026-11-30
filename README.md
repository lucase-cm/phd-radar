# PhD Radar

Every day, PhD Radar collects PhD offers from European and French sources and flags the ones that match your keywords. It publishes them as a filterable web page and an RSS feed.

| Source | What it covers |
|---|---|
| ADUM | Thesis topics from French doctoral schools: the network-wide listing (`adumR`) plus Paris-Saclay and IP Paris |
| ABG | French thesis-topic board (it mirrors many ADUM offers) |
| CNRS | Doctoral contracts on emploi.cnrs.fr |
| CEA | Thesis catalogue on instn.cea.fr |
| Inria | PhD positions on jobs.inria.fr |
| Email alerts | EURAXESS, FindAPhD and Academic Positions, via the alert emails they send you |

EURAXESS, FindAPhD and Academic Positions block automated requests, so the radar doesn't scrape them. Instead it reads the **alert emails** those sites send for your saved searches.

### Setting up email alerts (one-time)

1. **Mailbox.** Create a Gmail account just for alerts (recommended), or use your own.
2. **App password.** Turn on 2-Step Verification for that account, then go to <https://myaccount.google.com/apppasswords>, create an app password named "phd-radar", and copy the 16 characters.
3. **Repo secrets.** In the repo, go to **Settings → Secrets and variables → Actions → New repository secret** and add:
   - `ALERTS_EMAIL`: the Gmail address
   - `ALERTS_PASSWORD`: the app password, with the spaces removed
4. **Saved-search alerts**, all sent to that address:
   - **EURAXESS**: create a free account, search jobs (e.g. "machine learning", researcher profile "First Stage Researcher (R1)"), then save the search with email alerts on.
   - **FindAPhD**: create an account, search Computer Science in Europe (or by country), then click "Email me PhDs like these" / create a PhD alert.
   - **Academic Positions**: create an account, filter by PhD position and Computer Science, then "Create job alert".
5. Run the workflow once (Actions → PhD Radar → Run workflow). The "Source status" table shows how many alert emails were read.

The radar opens the mailbox read-only: it never marks anything as read, deletes or sends anything. It looks back 21 days (`email_alerts.days_back`). Offers from your alerts always appear as matches (tagged "your alert"), because you already filtered them when you set up each search. Postdocs are still dropped.

If you use your personal Gmail instead, the app password gives full access to it. A separate account is safer.

CEA publishes its thesis catalogue each winter (usually December–January). Outside that window the source shows "Catalogue currently empty", which is normal.

## Customising

Everything you'd normally change is in `config.yaml`:
- **keywords.include / exclude**: what counts as a match. Matching ignores case and accents, and short terms like `ai` only match whole words.
- **sources.*.enabled**: turn a source off.
- **adum.sites**: add more ADUM sites. The code is whatever comes after `site=` in a school's ADUM link, e.g. `ed3c` or `UPHF`.

Commit the change and the next run picks it up. To run immediately, open **Actions → PhD Radar → Run workflow**.

## How it works

- `radar/sources.py` has one small scraper per site. Each one finds links shaped like offer pages, so most site redesigns don't break it.
- Offers are stored in `data/offers.json` along with the date each was first seen. Offers that stop appearing for 45 days are removed.
- The page is `docs/index.html`, and the feed (`docs/feed.xml`) contains matching offers only. Both are deployed to GitHub Pages.
- If a source breaks, the others keep working. Open "Source status" at the top of the page to see which one failed and why.
- To debug a source, run the workflow with **debug** ticked. The raw downloaded pages are pushed to the `debug` branch. The **probe** input downloads any URLs you give it into that branch.

## Run locally

```bash
pip install -r requirements.txt
python -m radar.run            # all sources
python -m radar.run adum cnrs  # just some
open docs/index.html
```

## Etiquette

The scraper sends about one request every 2 seconds per site, once a day. ADUM's robots.txt asks automated crawlers not to fetch its pages. This tool reads a handful of public listing pages per day for personal use, but if you'd rather fully respect that, set `adum.enabled: false`. ABG mirrors many ADUM offers anyway.
