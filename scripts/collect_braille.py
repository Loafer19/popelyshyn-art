#!/usr/bin/env python3
"""Refresh the Braille month row from public GitHub commits.

The page already links to the repositories that count. Private repositories are
skipped, never invented. Days are bucketed on the Europe/Kyiv calendar. One
commit fills one Braille dot, and a day stops at six dots.

The Docker build runs this script. If GitHub does not answer, the script leaves
the saved row in index.html untouched and exits 0 so the image still builds.
"""

from __future__ import annotations

import argparse
import calendar
import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

KYIV = ZoneInfo("Europe/Kyiv")
MARKER_START = "<!-- braille:start -->"
MARKER_END = "<!-- braille:end -->"
REPO_RE = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)")
MONTHS_NOM = (
    "Січень",
    "Лютий",
    "Березень",
    "Квітень",
    "Травень",
    "Червень",
    "Липень",
    "Серпень",
    "Вересень",
    "Жовтень",
    "Листопад",
    "Грудень",
)
MONTHS_GEN = (
    "січня",
    "лютого",
    "березня",
    "квітня",
    "травня",
    "червня",
    "липня",
    "серпня",
    "вересня",
    "жовтня",
    "листопада",
    "грудня",
)


class GitHubUnavailable(Exception):
    """GitHub did not return a complete public commit count."""


@dataclass
class MonthRow:
    year: int
    month: int
    today: int
    days: list[int]
    counted_repos: int
    skipped_repos: int

    @property
    def total(self) -> int:
        return sum(self.days)


def esc(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def commit_word(count: int) -> str:
    hundred = count % 100
    ten = count % 10
    if 11 <= hundred <= 14:
        return "комітів"
    if ten == 1:
        return "коміт"
    if 2 <= ten <= 4:
        return "коміти"
    return "комітів"


def total_phrase(count: int) -> str:
    hundred = count % 100
    ten = count % 10
    if 11 <= hundred <= 14 or ten == 0 or ten >= 5:
        return f"{count} публічних комітів"
    if ten == 1:
        return f"{count} публічний коміт"
    return f"{count} публічні коміти"


def parse_repos(html: str) -> list[str]:
    repos: list[str] = []
    seen: set[str] = set()
    for owner, repo in REPO_RE.findall(html):
        name = f"{owner}/{repo}"
        if name in seen:
            continue
        seen.add(name)
        repos.append(name)
    return repos


def kyiv_now() -> datetime:
    raw = os.environ.get("BRAILLE_NOW")
    if not raw:
        return datetime.now(KYIV)
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=KYIV)
    return parsed.astimezone(KYIV)


def request_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "popelyshyn-art-braille",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def next_url(link_header: str | None) -> str | None:
    if not link_header:
        return None
    for part in link_header.split(","):
        bits = [bit.strip() for bit in part.split(";")]
        if not bits or not (bits[0].startswith("<") and bits[0].endswith(">")):
            continue
        rels = {bit.lower() for bit in bits[1:]}
        if 'rel="next"' in rels or "rel=next" in rels:
            return bits[0][1:-1]
    return None


def fetch_json(url: str, timeout: float) -> tuple[int, object, dict[str, str]]:
    request = urllib.request.Request(url, headers=request_headers())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
            return response.status, payload, dict(response.headers.items())
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload = {"message": raw[:180]}
        return error.code, payload, dict(error.headers.items())
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise GitHubUnavailable(str(error)) from error


def rate_limited(status: int, payload: object, headers: dict[str, str]) -> bool:
    if status == 429 or headers.get("X-RateLimit-Remaining") == "0":
        return True
    if status == 403 and isinstance(payload, dict):
        message = str(payload.get("message", "")).lower()
        return "rate limit" in message or "secondary rate" in message
    return False


def fetch_repo_dates(repo: str, since: datetime, until: datetime, timeout: float) -> tuple[str, list[str]]:
    base = os.environ.get("BRAILLE_API", "https://api.github.com").rstrip("/")
    query = urlencode(
        {
            "since": since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "until": until.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "per_page": "100",
        }
    )
    url: str | None = f"{base}/repos/{repo}/commits?{query}"
    dates: list[str] = []
    pages = 0
    while url:
        pages += 1
        if pages > 20:
            raise GitHubUnavailable(f"too many commit pages for {repo}")
        status, payload, headers = fetch_json(url, timeout)
        if rate_limited(status, payload, headers):
            raise GitHubUnavailable(f"rate limit while reading {repo}")
        if status == 200 and isinstance(payload, list):
            for item in payload:
                if not isinstance(item, dict):
                    continue
                commit = item.get("commit")
                if not isinstance(commit, dict):
                    continue
                committer = commit.get("committer")
                if isinstance(committer, dict) and isinstance(committer.get("date"), str):
                    dates.append(committer["date"])
            url = next_url(headers.get("Link"))
            continue
        if status == 409:
            return "ok", []
        if status in (404, 451) or status == 403:
            return "skip", []
        raise GitHubUnavailable(f"{repo} returned HTTP {status}")
    return "ok", dates


def day_index(iso_date: str, now: datetime) -> int | None:
    stamped = datetime.fromisoformat(iso_date.replace("Z", "+00:00")).astimezone(KYIV)
    if stamped.year == now.year and stamped.month == now.month and 1 <= stamped.day <= now.day:
        return stamped.day
    return None


def collect(html: str, now: datetime | None = None) -> MonthRow:
    moment = now or kyiv_now()
    repos = parse_repos(html)
    if not repos:
        raise GitHubUnavailable("the page does not link to a public repository")
    month_start = moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    since = month_start - timedelta(days=45)
    until = (moment + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    timeout = float(os.environ.get("BRAILLE_TIMEOUT", "20"))
    length = calendar.monthrange(moment.year, moment.month)[1]
    days = [0] * length
    counted = 0
    skipped = 0
    explain = os.environ.get("BRAILLE_EXPLAIN") == "1"
    for repo in repos:
        status, dates = fetch_repo_dates(repo, since, until, timeout)
        if status == "skip":
            skipped += 1
            if explain:
                print(f"skip\t0\t{repo}", file=sys.stderr)
            continue
        counted += 1
        repo_total = 0
        for iso_date in dates:
            day = day_index(iso_date, moment)
            if day is None:
                continue
            days[day - 1] += 1
            repo_total += 1
        if explain:
            print(f"ok\t{repo_total}\t{repo}", file=sys.stderr)
    if counted == 0:
        raise GitHubUnavailable("no linked repository answered as a public repo")
    return MonthRow(moment.year, moment.month, moment.day, days, counted, skipped)


def render(row: MonthRow) -> str:
    month_name = MONTHS_NOM[row.month - 1]
    month_gen = MONTHS_GEN[row.month - 1]
    cells: list[str] = []
    for day, count in enumerate(row.days, start=1):
        future = day > row.today
        shown = 0 if future else count
        dots = 0 if future else min(shown, 6)
        if future:
            label = f"{day} {month_gen}, цей день ще попереду"
            future_attr = ' data-future="true"'
            item_class = "braille-day is-future"
        elif shown == 0:
            label = f"{day} {month_gen}, немає комітів"
            future_attr = ""
            item_class = "braille-day"
        else:
            label = f"{day} {month_gen}, {shown} {commit_word(shown)}"
            future_attr = ""
            item_class = "braille-day"
        cells.append(
            "\n".join(
                [
                    f'    <li class="{item_class}" data-day="{day}" data-commits="{shown}" data-dots="{dots}"{future_attr}>',
                    '      <span class="braille-cell">',
                    f'        <span class="sr-only">{esc(label)}</span>',
                    f'        <span class="dots" data-dots="{dots}" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i></span>',
                    "      </span>",
                    f'      <span class="day-num" aria-hidden="true">{day}</span>',
                    "    </li>",
                ]
            )
        )
    counted = f"{row.year:04d}-{row.month:02d}-{row.today:02d}"
    month_key = f"{row.year:04d}-{row.month:02d}"
    body = "\n".join(
        [
            f'<footer class="braille-row" id="braille-row" data-month="{month_key}" data-counted="{counted}" data-total="{row.total}" data-counted-repos="{row.counted_repos}" data-skipped-repos="{row.skipped_repos}" data-timezone="Europe/Kyiv">',
            '  <div class="braille-lead">',
            f'    <p class="braille-month">{esc(month_name)} {row.year}</p>',
            f'    <p class="braille-total">{esc(total_phrase(row.total))}</p>',
            f'    <p class="braille-note">Пораховано {row.today} {esc(month_gen)} {row.year}. Приватні репозиторії не входять у рахунок.</p>',
            "  </div>",
            f'  <ol class="braille-cells" aria-label="{esc(month_name)} {row.year}, публічні коміти по днях">',
            "\n".join(cells),
            "  </ol>",
            "</footer>",
        ]
    )
    return "\n".join(f"    {line}" if line else line for line in body.split("\n"))


def replace_block(html: str, block: str) -> str:
    start = html.find(MARKER_START)
    end = html.find(MARKER_END)
    if start < 0 or end < 0 or end < start:
        raise SystemExit("braille markers are missing from the page")
    if html.find(MARKER_START, start + len(MARKER_START)) != -1:
        raise SystemExit("braille markers are duplicated")
    return html[: start + len(MARKER_START)] + "\n" + block + "\n    " + html[end:]


def write_html(path: Path, html: str) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(html, encoding="utf-8")
    os.replace(temporary, path)


def refresh(path: Path) -> int:
    original = path.read_text(encoding="utf-8")
    try:
        updated = replace_block(original, render(collect(original)))
    except GitHubUnavailable as error:
        print(f"braille: kept the saved row ({error})", file=sys.stderr)
        return 0
    if updated != original:
        write_html(path, updated)
        print("braille: wrote the public commit row", file=sys.stderr)
    else:
        print("braille: saved row already matched the public commits", file=sys.stderr)
    return 0


def run_self_test() -> int:
    assert total_phrase(0) == "0 публічних комітів"
    assert total_phrase(1) == "1 публічний коміт"
    assert total_phrase(2) == "2 публічні коміти"
    assert total_phrase(4) == "4 публічні коміти"
    assert total_phrase(5) == "5 публічних комітів"
    assert total_phrase(11) == "11 публічних комітів"
    assert total_phrase(21) == "21 публічний коміт"
    assert total_phrase(22) == "22 публічні коміти"
    assert commit_word(1) == "коміт"

    sample = """
    <a href="https://github.com/Loafer19">GitHub</a>
    <a href="https://github.com/Loafer19/FundsFlow">код</a>
    <a href="https://github.com/Loafer19/FundsFlow">код</a>
    <a href="https://github.com/gladimdim/omarchy-ai-usage-bar/pull/2">код</a>
    <a href="https://github.com/Loafer19/vivi-plugins">плагіни</a>
    """
    assert parse_repos(sample) == [
        "Loafer19/FundsFlow",
        "gladimdim/omarchy-ai-usage-bar",
        "Loafer19/vivi-plugins",
    ]

    now = datetime(2026, 12, 21, 12, 0, tzinfo=KYIV)
    dates = [
        "2026-11-30T22:00:00Z",
        "2026-12-01T10:00:00Z",
        "2026-11-15T10:00:00Z",
        "2026-12-21T20:30:00Z",
        "2026-12-21T23:30:00Z",
        "2027-01-01T00:00:00Z",
    ]
    days = [0] * 31
    for iso_date in dates:
        day = day_index(iso_date, now)
        if day is not None:
            days[day - 1] += 1
    assert days[0] == 2
    assert days[20] == 1
    assert days[21] == 0
    assert sum(days) == 3

    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading

    pages = {
        "/repos/loaf/ok/commits": [
            {"commit": {"committer": {"date": "2026-11-30T22:00:00Z"}}},
            {"commit": {"committer": {"date": "2026-12-01T10:00:00Z"}}},
            {"commit": {"committer": {"date": "2026-12-02T00:00:00Z"}}},
            {"commit": {"committer": {"date": "2026-12-02T01:00:00Z"}}},
            {"commit": {"committer": {"date": "2026-12-02T02:00:00Z"}}},
            {"commit": {"committer": {"date": "2026-12-02T03:00:00Z"}}},
            {"commit": {"committer": {"date": "2026-12-02T04:00:00Z"}}},
            {"commit": {"committer": {"date": "2026-12-02T05:00:00Z"}}},
            {"commit": {"committer": {"date": "2026-12-02T06:00:00Z"}}},
            {"commit": {"committer": {"date": "2026-12-21T20:30:00Z"}}},
            {"commit": {"committer": {"date": "2026-12-21T23:30:00Z"}}},
        ]
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path == "/repos/loaf/ok/commits":
                body = json.dumps(pages[path]).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/repos/loaf/empty/commits":
                self.send_response(409)
                self.end_headers()
                self.wfile.write(b'{"message":"Git Repository is empty."}')
                return
            if path == "/repos/loaf/private/commits":
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b'{"message":"Not Found"}')
                return
            if path == "/repos/loaf/down/commits":
                self.send_response(500)
                self.end_headers()
                self.wfile.write(b'{"message":"boom"}')
                return
            self.send_response(404)
            self.end_headers()

        def log_message(self, fmt: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    os.environ["BRAILLE_API"] = f"http://{host}:{port}"
    os.environ["BRAILLE_NOW"] = "2026-12-21T12:00:00+02:00"
    os.environ.pop("GH_TOKEN", None)
    os.environ.pop("GITHUB_TOKEN", None)

    fixture = """<!doctype html>
<html lang="uk"><body>
<a href="https://github.com/loaf/ok">код</a>
<a href="https://github.com/loaf/empty">код</a>
<a href="https://github.com/loaf/private">код</a>
<!-- braille:start -->
    <footer id="braille-row" data-total="previous">saved</footer>
    <!-- braille:end -->
</body></html>
"""
    target = Path(os.environ.get("BRAILLE_TEST_DIR", "/tmp")) / "braille-self-test.html"
    target.write_text(fixture, encoding="utf-8")
    assert refresh(target) == 0
    written = target.read_text(encoding="utf-8")
    assert 'data-total="10"' in written
    assert 'data-counted-repos="2"' in written
    assert 'data-skipped-repos="1"' in written
    assert 'data-day="1" data-commits="2" data-dots="2"' in written
    assert 'data-day="2" data-commits="7" data-dots="6"' in written
    assert 'data-day="21" data-commits="1" data-dots="1"' in written
    assert 'data-day="22" data-commits="0" data-dots="0" data-future="true"' in written
    assert "Грудень 2026" in written
    assert "10 публічних комітів" in written
    assert "Пораховано 21 грудня 2026. Приватні репозиторії не входять у рахунок." in written
    assert "saved" not in written
    assert written.count("<i></i>") == 31 * 6

    broken = fixture.replace("loaf/ok", "loaf/down").replace("loaf/empty", "loaf/down2")
    # down2 is an unknown path and returns 404, which is a skip. down returns 500.
    broken_path = target.with_name("braille-self-test-fail.html")
    broken_path.write_text(broken, encoding="utf-8")
    before = broken_path.read_bytes()
    assert refresh(broken_path) == 0
    assert broken_path.read_bytes() == before
    assert b"saved" in before

    server.shutdown()
    print("self-test ok")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--html", type=Path)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return run_self_test()
    if args.html is None:
        parser.error("--html is required")
    return refresh(args.html)


if __name__ == "__main__":
    raise SystemExit(main())
