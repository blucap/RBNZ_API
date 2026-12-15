"""Daily automated pipeline: download the RBNZ Data file index page, sync
every listed .xlsx that belongs to a table with a parser into data/raw,
reparse every table that has a parser, and restart the API service so it
serves the fresh data.

RBNZ's standard automated-access conditions (see the Access section in
this project's README and RBNZ's Terms of Use) require every request to
carry a User-Agent of the form RBNZ-Automated-Agent/<organisation>/<application>
and automated access to stay within 120 requests/hour. This is the only
module intended to fetch rbnz.govt.nz.

The API restart is NOT gated on every table parsing successfully -- a
parser only writes its table's parquet after it finishes without error, so
a failure always leaves that one table serving its previous snapshot, never
a corrupted one. Restarting regardless means the tables that did parse get
today's fresh data instead of everyone waiting on the one that didn't. Any
failure still triggers a desktop notification + email (see alert() below)
rather than silently leaving a table stale until someone happens to check
data/ingest.log.

Run via cron (RBNZ publishes most tables on weekday afternoons NZT, so a
run shortly after that is a reasonable schedule -- adjust to your own
timezone). DISPLAY/DBUS_SESSION_BUS_ADDRESS must be set on the crontab line
for the desktop notification to work:

    cd /path/to/RBNZ_API && /path/to/RBNZ_API/.venv/bin/python -m rbnz.ingest

Intended to be invoked with no shell activation (cron gets none), so every
path below is anchored at PROJECT_ROOT rather than relying on cwd.
"""

import hashlib
import smtplib
import socket
import subprocess
import sys
import time
from datetime import date
from email.mime.text import MIMEText
from pathlib import Path
from urllib.parse import urljoin

import requests
import urllib3.util.connection as urllib3_connection
from lxml import html

# Set this to identify your own organisation and application, in RBNZ's
# required format: RBNZ-Automated-Agent/<organisation>/<application>.
USER_AGENT = "RBNZ-Automated-Agent/YourOrganisation/YourApplication"
INDEX_URL = "https://www.rbnz.govt.nz/statistics/series/data-file-index-page"

# rbnz.govt.nz resolves to both A and AAAA records. If your host has a working
# native IPv6 route, requests/urllib3 will connect over IPv6 by default and
# egress on a different address than you expect. Forcing IPv4 keeps the
# source address predictable, which matters if RBNZ has approved a specific
# IPv4 address for you (e.g. under its high-rate access arrangement).
urllib3_connection.allowed_gai_family = lambda: socket.AF_INET

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PARSERS_DIR = PROJECT_ROOT / "rbnz" / "parsers"
VENV_PYTHON = PROJECT_ROOT / ".venv" / "bin" / "python"

# Non-table-parser modules living alongside the real per-table parsers.
NON_PARSER_MODULES = {"common", "organize_downloads", "series_tagger", "__init__"}

# Names of any systemd --user services running the API that should be
# restarted after a reparse so they don't keep serving stale data. Adjust
# to match however you've deployed rbnz.api.app -- leave empty (`[]`) if
# you're not running it as a systemd service at all.
# e.g. ["rbnz-api.service"]
API_SERVICES: list[str] = []

# RBNZ's standard cap is 120 requests/hour. A run makes ~75 requests (the
# index page plus the files of parsed tables; see parsed_table_codes()).
# The budget sits below 120 so 429 retries, which are real requests too and
# are counted by _get_with_retry, can't push a run over the cap. The delay
# spreads a run over ~15 minutes rather than one concentrated burst.
REQUEST_DELAY_SECONDS = 10.0
REQUEST_BUDGET_PER_HOUR = 110

# Seen on a real run (2026-07-30): 129 requests 1.5s apart, well under the
# hourly budget then in force, still tripped a
# burst-rate 429 from RBNZ/Cloudflare for a handful of files. Retry those
# with backoff rather than letting sync_file() give up immediately -- a
# failed file just means reparse_all() re-uses yesterday's snapshot, so
# it's not corrupting, but it does mean today's change sits unsynced for a
# full extra day, which retrying here avoids in the common case.
MAX_RETRIES_ON_429 = 4
BACKOFF_BASE_SECONDS = 5.0

# Alerting on parser failure: a desktop notification via notify-send plus a
# self-to-self email via Gmail SMTP, with both the recipient address and the
# app password read from local gitignored dotfiles (see ALERT_EMAIL_FILE /
# PASSWORD_FILE below) rather than hardcoded. A failed table's parquet is
# always safe to leave stale (see reparse_all()/restart_api() below), but a
# failure that nobody notices for days is the real risk, not a corrupted API.
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587
PASSWORD_FILE = PROJECT_ROOT / ".ingest_email_password"
ALERT_EMAIL_FILE = PROJECT_ROOT / ".ingest_alert_email"


def notify(title: str, body: str) -> None:
    """Send a desktop notification via notify-send. Best-effort -- a cron
    run with no active desktop session (no DISPLAY/DBUS) or a missing
    notify-send binary should never crash the ingest run over this.
    """
    try:
        subprocess.run(
            ["notify-send", "--urgency=critical", "--icon=dialog-error", title, body],
            timeout=10,
        )
    except FileNotFoundError:
        print("notify-send not found; skipping desktop notification")
    except subprocess.TimeoutExpired:
        pass


def send_email(subject: str, body: str) -> None:
    """Send an email via Gmail SMTP. Best-effort -- any failure here is
    logged, never raised, so a bad password or network hiccup can't crash
    the ingest run.
    """
    if not ALERT_EMAIL_FILE.exists():
        print(f"Alert email address file not found: {ALERT_EMAIL_FILE} -- skipping email alert.")
        return
    if not PASSWORD_FILE.exists():
        print(f"Email password file not found: {PASSWORD_FILE} -- skipping email alert.")
        return
    email_address = ALERT_EMAIL_FILE.read_text().strip()
    password = PASSWORD_FILE.read_text().strip()
    msg = MIMEText(body, "plain")
    msg["Subject"] = subject
    msg["From"] = email_address
    msg["To"] = email_address
    try:
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=30) as server:
            server.starttls()
            server.login(email_address, password)
            server.send_message(msg)
        print(f"Alert email sent: {subject}")
    except Exception as exc:
        print(f"ERROR sending alert email: {exc}")


def alert(subject: str, body: str) -> None:
    notify(subject, body)
    send_email(subject, body)


def _headers() -> dict[str, str]:
    return {"User-Agent": USER_AGENT}


# Every HTTP request this process sends to rbnz.govt.nz, retries included.
_request_count = 0


def parsed_table_codes() -> set[str]:
    """Table codes with a parser module, e.g. {"b1", "c5", ...}. Only these
    tables' files are downloaded: the index page lists ~129 files, but the
    rest have no parser, and fetching them would push a run past RBNZ's
    120 requests/hour. Adding a parser module adds its table here, so the
    next run downloads its files.
    """
    return {p.stem for p in PARSERS_DIR.glob("*.py") if p.stem not in NON_PARSER_MODULES}


def _get_with_retry(url: str, timeout: int) -> requests.Response:
    """GET url, retrying on 429 with backoff (Retry-After header if RBNZ
    sends one, else exponential). Any other status is returned as-is for
    the caller's own raise_for_status() to handle.
    """
    global _request_count
    for attempt in range(MAX_RETRIES_ON_429 + 1):
        _request_count += 1
        resp = requests.get(url, headers=_headers(), timeout=timeout)
        if resp.status_code != 429 or attempt == MAX_RETRIES_ON_429:
            return resp
        wait = float(resp.headers.get("Retry-After", BACKOFF_BASE_SECONDS * (2 ** attempt)))
        print(f"  429 from {url}, retrying in {wait:.0f}s (attempt {attempt + 1}/{MAX_RETRIES_ON_429})")
        time.sleep(wait)
    return resp


def fetch_index_page() -> bytes:
    resp = _get_with_retry(INDEX_URL, timeout=30)
    resp.raise_for_status()
    return resp.content


def save_index_snapshot(content: bytes, today: date) -> Path:
    dest_dir = RAW_DIR / "index"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{today.isoformat()}.html"
    dest.write_bytes(content)
    return dest


def parse_manifest(index_html: bytes) -> list[tuple[str, str, str]]:
    """Return (code, filename, url) for every xlsx link on the index page.

    Same table-walking shape as organize_downloads.build_filename_to_code
    (rbnz/parsers/organize_downloads.py), adapted to also keep the download
    URL rather than only the filename -> code mapping.
    """
    root = html.fromstring(index_html)
    table = root.xpath("//table")[0]
    manifest = []
    for tr in table.xpath(".//tbody/tr"):
        cells = [c.text_content().strip() for c in tr.xpath("./td")]
        if not cells:
            continue
        code = cells[2].strip().lower()
        for href in tr.xpath(".//a[contains(@href, '.xlsx')]/@href"):
            url = urljoin(INDEX_URL, href)
            manifest.append((code, Path(href).name, url))
    return manifest


def _change_frequency(code: str, filename: str) -> int:
    """Historical count of dated snapshot folders holding this file -- a
    proxy for how often it actually changes. sync_file() only ever writes a
    new folder when the downloaded bytes differ from the last snapshot, so
    more folders means the file has changed more often in the past.
    """
    return len(list((RAW_DIR / code).glob(f"*/{filename}")))


def prioritize_manifest(manifest: list[tuple[str, str, str]]) -> list[tuple[str, str, str]]:
    """Sort so files that have changed most often historically are
    downloaded first. If a run gets rate-limited partway through (see
    _get_with_retry), the files most likely to actually have new data today
    are the ones already synced, rather than whichever happened to be last
    in the index page's table order.
    """
    return sorted(manifest, key=lambda entry: _change_frequency(entry[0], entry[1]), reverse=True)


def download_file(url: str) -> bytes:
    resp = _get_with_retry(url, timeout=60)
    resp.raise_for_status()
    content = resp.content
    if content[:2] != b"PK":
        raise ValueError(
            f"{url} did not return a valid xlsx (missing PK zip magic bytes) "
            "-- Cloudflare block, or the approved IP/header stopped working?"
        )
    return content


def _latest_snapshot(table_dir: Path, filename: str) -> Path | None:
    candidates = sorted(table_dir.glob(f"*/{filename}"))
    return candidates[-1] if candidates else None


def sync_file(code: str, filename: str, url: str, today: date) -> str:
    """Download `url` and write a new dated snapshot only if its content
    differs from the most recent stored snapshot for (code, filename).

    Returns "new", "changed", or "unchanged". RBNZ files are cumulative
    (each download re-includes full history, not a delta), so on a typical
    day most files are byte-identical to yesterday's -- this is what keeps
    daily automated runs from silently multiplying near-duplicate snapshot
    folders forever.
    """
    table_dir = RAW_DIR / code
    existing = _latest_snapshot(table_dir, filename)
    content = download_file(url)

    if existing is not None:
        if hashlib.sha256(existing.read_bytes()).digest() == hashlib.sha256(content).digest():
            return "unchanged"
        status = "changed"
    else:
        status = "new"

    dest_dir = table_dir / today.isoformat()
    dest_dir.mkdir(parents=True, exist_ok=True)
    (dest_dir / filename).write_bytes(content)
    return status


def sync_all(manifest: list[tuple[str, str, str]], today: date) -> dict[str, list[str]]:
    results: dict[str, list[str]] = {"new": [], "changed": [], "unchanged": [], "failed": []}
    for code, filename, url in manifest:
        if _request_count >= REQUEST_BUDGET_PER_HOUR:
            remaining = len(manifest) - len(results["new"]) - len(results["changed"]) - len(
                results["unchanged"]
            ) - len(results["failed"])
            print(f"Stopping early to stay under the {REQUEST_BUDGET_PER_HOUR}/hour budget "
                  f"({remaining} files not attempted this run).")
            break
        try:
            status = sync_file(code, filename, url, today)
            results[status].append(f"{code}/{filename}")
        except Exception as exc:
            results["failed"].append(f"{code}/{filename}: {exc}")
        time.sleep(REQUEST_DELAY_SECONDS)
    return results


def reparse_all() -> dict[str, str]:
    """Rerun every table parser, regardless of whether its raw file changed
    this run -- simpler than tracking a dirty set, and cheap (whole set of
    60+ tables parses in seconds). Returns {name: stderr} for any that
    failed, so the caller can both restart the API on the tables that did
    succeed and alert with the specifics of the ones that didn't.
    """
    modules = sorted(parsed_table_codes())
    failed = {}
    for name in modules:
        proc = subprocess.run(
            [str(VENV_PYTHON), "-m", f"rbnz.parsers.{name}"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            failed[name] = proc.stderr
            print(f"[reparse] {name} FAILED:\n{proc.stderr}")
        else:
            print(f"[reparse] {name}: {proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else 'ok'}")
    return failed


def restart_api() -> None:
    for service in API_SERVICES:
        subprocess.run(["systemctl", "--user", "restart", service], check=True)


def _format_duration(seconds: float) -> str:
    minutes, secs = divmod(seconds, 60)
    return f"{int(minutes)}m {secs:.1f}s" if minutes else f"{secs:.1f}s"


def main() -> None:
    today = date.today()

    print(f"=== RBNZ ingest run: {today.isoformat()} ===")
    try:
        index_content = fetch_index_page()
    except Exception as exc:
        # Most likely cause: the User-Agent is being challenged. Nothing is
        # downloaded or reparsed, so the API keeps serving the previous data.
        alert("RBNZ ingest: index page fetch failed", f"{today.isoformat()}: {exc}")
        raise
    save_index_snapshot(index_content, today)
    full_manifest = parse_manifest(index_content)
    codes = parsed_table_codes()
    manifest = prioritize_manifest([entry for entry in full_manifest if entry[0] in codes])
    print(f"Manifest: {len(full_manifest)} files listed on the index page, "
          f"{len(manifest)} belong to parsed tables and will be downloaded.")

    download_start = time.monotonic()
    results = sync_all(manifest, today)
    download_elapsed = time.monotonic() - download_start
    print(
        f"Download summary: {len(results['new'])} new, {len(results['changed'])} changed, "
        f"{len(results['unchanged'])} unchanged, {len(results['failed'])} failed "
        f"(took {_format_duration(download_elapsed)}, {_request_count} requests incl. index page)."
    )
    for status in ("new", "changed", "failed"):
        for entry in results[status]:
            print(f"  [{status}] {entry}")

    if results["failed"]:
        alert(
            f"RBNZ ingest: {len(results['failed'])} download(s) failed",
            f"{today.isoformat()}: these tables keep their previous snapshot this run:\n\n"
            + "\n".join(results["failed"]),
        )

    reparse_start = time.monotonic()
    failed_parsers = reparse_all()
    reparse_elapsed = time.monotonic() - reparse_start
    print(f"Reparse took {_format_duration(reparse_elapsed)}.")

    # A failed parser never corrupts its table's parquet -- write_parquet()
    # only runs after a parser's own processing succeeds, so a crash simply
    # leaves that one table's previous snapshot untouched on disk. That
    # means restarting is always safe: every table that succeeded gets
    # today's fresh data, and the table(s) that failed just keep serving
    # yesterday's -- no longer an all-or-nothing gate across every table.
    restart_api()
    print(f"API services restarted ({', '.join(API_SERVICES)}); serving today's data "
          f"for every table that parsed successfully.")

    if failed_parsers:
        names = ", ".join(sorted(failed_parsers))
        print(f"Reparse failed for: {names} -- those tables are still serving their "
              "last-known-good data; every other table was refreshed.")
        body = (
            f"RBNZ ingest run {today.isoformat()}: {len(failed_parsers)} table(s) failed "
            f"to reparse and are serving stale data until this is fixed:\n\n"
            + "\n\n".join(f"--- {name} ---\n{stderr}" for name, stderr in sorted(failed_parsers.items()))
        )
        alert(f"RBNZ ingest: {names} failed to reparse", body)

    print(f"Total run time: {_format_duration(download_elapsed + reparse_elapsed)} "
          f"(download {_format_duration(download_elapsed)}, reparse {_format_duration(reparse_elapsed)}).")

    if failed_parsers:
        sys.exit(1)


if __name__ == "__main__":
    main()
