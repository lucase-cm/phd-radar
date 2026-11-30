"""Read job-alert emails (EURAXESS, FindAPhD, Academic Positions…) from an IMAP inbox.

The sites block automated access to their web pages, but they happily email you
alerts for your saved searches. This source opens that mailbox (read-only, nothing is
marked as read or deleted), finds offer links in recent alert emails and turns them
into Offers.

Credentials come from environment variables (GitHub repo secrets):
  ALERTS_EMAIL      the Gmail address that receives the alerts
  ALERTS_PASSWORD   a Gmail *app password* (not your normal password)
  ALERTS_IMAP_HOST  optional, default imap.gmail.com
"""
from __future__ import annotations

import email
import imaplib
import os
import re
from datetime import date, timedelta
from email.header import decode_header, make_header
from urllib.parse import parse_qs, unquote, urlparse

from bs4 import BeautifulSoup

from .core import Offer, canon_url, clean

# For each site: which senders to look for, and which URLs are offer pages.
SITES = {
    "EURAXESS": {
        "from": ["euraxess"],
        "offer": re.compile(r"euraxess\.ec\.europa\.eu/jobs/(\d+)"),
    },
    "FindAPhD": {
        "from": ["findaphd"],
        "offer": re.compile(r"findaphd\.com/phds/(?:project|programme)/[^?#\s]*\?p(\d+)"),
    },
    "Academic Positions": {
        "from": ["academicpositions"],
        "offer": re.compile(r"academicpositions\.com/ad/[^?#\s]+?/(\d{4,})(?:[/?#]|$)"),
    },
}

# Anchor texts that are buttons/boilerplate rather than offer titles
JUNK_TEXT = re.compile(r"^(view|see|read|apply|more|details|unsubscribe|click here|open|manage|"
                       r"view (job|phd|project|position|details|all)|see more|read more)\b", re.I)


class NotConfigured(Exception):
    pass


def unwrap(url: str) -> str:
    """Tracking links often carry the real URL in a query parameter (url=, u=, target=…)."""
    for _ in range(3):
        q = parse_qs(urlparse(url).query)
        inner = next((v[0] for v in q.values() if v and unquote(v[0]).startswith("http")), None)
        if not inner:
            break
        url = unquote(inner)
    return url


def _header(msg, name: str) -> str:
    try:
        return str(make_header(decode_header(msg.get(name, ""))))
    except Exception:
        return msg.get(name, "")


def _html_parts(msg) -> list[str]:
    out = []
    for part in msg.walk():
        ctype = part.get_content_type()
        if ctype not in ("text/html", "text/plain"):
            continue
        payload = part.get_payload(decode=True)
        if payload is None:
            continue
        text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        if ctype == "text/plain":
            text = _plain_to_html(text)
        out.append(text)
    return out


def _plain_to_html(text: str) -> str:
    """Plain-text alerts usually put the title on the line before (or the same line as) the URL.
    Turn each URL into a link whose text is that title, so one parser handles both formats."""
    from html import escape
    lines, out = text.splitlines(), []
    for i, line in enumerate(lines):
        m = re.search(r"https?://[^\s<>\"]+", line)
        if not m:
            out.append(f"<p>{escape(line)}</p>")
            continue
        label = clean(line[:m.start()]).rstrip(":-– ")
        if not label:
            label = next((clean(l) for l in reversed(lines[max(0, i - 2):i]) if clean(l)), "")
        out.append(f'<p><a href="{escape(m.group(0))}">{escape(label)}</a></p>')
    return "<div>" + "".join(out) + "</div>"


def offers_from_message(msg, site: str) -> list[Offer]:
    rx = SITES[site]["offer"]
    found: dict[str, Offer] = {}
    sent = email.utils.parsedate_to_datetime(msg["Date"]).date().isoformat() if msg["Date"] else ""
    for html in _html_parts(msg):
        soup = BeautifulSoup(html, "lxml")
        for a in soup.find_all("a", href=True):
            real = unwrap(a["href"].strip())
            m = rx.search(real)
            if not m:
                continue
            key = m.group(1)
            title = clean(a.get_text(" "))
            if not title or JUNK_TEXT.match(title) or title.startswith("http"):
                title = ""
            # context: the nearest block around the link (institution, location, deadline…)
            node = a
            for _ in range(4):
                if node.parent is None or node.parent.name in ("body", "html", "table", "pre"):
                    break
                node = node.parent
                if len(clean(node.get_text(" "))) > len(title) + 30:
                    break
            ctx = clean(node.get_text(" "))[:700] if node is not a else ""
            prev = found.get(key)
            if prev and (prev.title or not title):
                continue  # keep the first link that has a real title
            url = real.split("&utm_")[0].split("?utm_")[0]
            found[key] = Offer(source=site, title=title, url=url, summary=ctx, posted=sent,
                               uid=f"{site.lower().replace(' ', '')}:{key}")
    for o in found.values():  # no usable link text: use the surrounding text, else the URL slug
        if o.title:
            continue
        ctx = clean(re.sub(r"\b(view|see|read|apply)(\s+(job|phd|project|position|details|more|all|now))?\b",
                           " ", o.summary, flags=re.I)).strip(" ·-|")
        slug = [p for p in urlparse(o.url).path.rstrip("/").split("/") if p and not p.isdigit()]
        if len(ctx) >= 12:
            o.title = ctx[:140]
        elif slug and slug[-1] not in ("jobs", "ad"):
            o.title = clean(slug[-1].replace("-", " ")).capitalize()
        else:
            o.title = f"{o.source} offer (open link for details)"
    return list(found.values())


def fetch(cfg: dict) -> tuple[list[Offer], str]:
    user, pwd = os.environ.get("ALERTS_EMAIL"), os.environ.get("ALERTS_PASSWORD")
    if not user or not pwd:
        raise NotConfigured("Not set up yet: add the ALERTS_EMAIL and ALERTS_PASSWORD repo secrets")
    host = os.environ.get("ALERTS_IMAP_HOST") or cfg.get("imap_host", "imap.gmail.com")
    since = (date.today() - timedelta(days=cfg.get("days_back", 21))).strftime("%d-%b-%Y")
    imap = imaplib.IMAP4_SSL(host)
    imap.login(user, pwd)
    offers: dict[str, Offer] = {}
    n_mails = 0
    try:
        # Gmail's "All Mail" also covers archived/labelled alerts; fall back to INBOX elsewhere
        for box in cfg.get("mailboxes", ['"[Gmail]/All Mail"', "INBOX"]):
            typ, _ = imap.select(box, readonly=True)
            if typ == "OK":
                break
        else:
            raise RuntimeError("Could not open the mailbox")
        for site, spec in SITES.items():
            if site not in cfg.get("sites", list(SITES)):
                continue
            for sender in spec["from"]:
                typ, data = imap.search(None, "SINCE", since, "FROM", f'"{sender}"')
                if typ != "OK":
                    continue
                for num in data[0].split():
                    typ, raw = imap.fetch(num, "(BODY.PEEK[])")  # PEEK: don't mark as read
                    if typ != "OK" or not raw or not isinstance(raw[0], tuple):
                        continue
                    msg = email.message_from_bytes(raw[0][1])
                    n_mails += 1
                    for o in offers_from_message(msg, site):
                        offers.setdefault(o.uid, o)
    finally:
        try:
            imap.logout()
        except Exception:
            pass
    return list(offers.values()), f"{n_mails} alert emails read (last {cfg.get('days_back', 21)} days)"
