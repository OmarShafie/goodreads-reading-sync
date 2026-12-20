#!/usr/bin/env python3
"""Read public Goodreads shelf widgets and save a normalized snapshot.

Goodreads retired its shelf RSS feeds in late October 2026 (every
/review/list_rss/<user> URL now returns 404), and the HTML shelf pages require
sign-in. This script reads the public embeddable shelf widget instead
(/review/custom_widget/<user>). It is read-only: it never changes Goodreads.

Widget limits: at most 100 books per request and no pagination. Each shelf is
read newest-first and, when that hits 100, oldest-first as well; the union is
complete when the two halves overlap. Larger shelves are saved as partial, and
the snapshot says so. The widget exposes title, author, review link, cover and
your star rating, but not dates or page counts.
"""
from __future__ import annotations

import html
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USER_ID = os.environ.get("GOODREADS_USER_ID", "34901135")
SHELVES = [
    "1st_priority",
    "next",
    "currently-reading",
    "to-read",
    "read",
    "audio",
]
BASE_URL = f"https://www.goodreads.com/review/custom_widget/{USER_ID}"
OUT = Path("data/goodreads.json")
HISTORY = Path("data/history.jsonl")
WIDGET_LIMIT = 100
DELAY_SECONDS = 1.0
USER_AGENT = "goodreads-reading-sync/1.0 (personal read-only shelf backup)"

TITLE_RE = re.compile(r'<div class="gr_custom_title_[^"]*">\s*<a [^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S)
AUTHOR_RE = re.compile(r'<div class="gr_custom_author_[^"]*">\s*by\s*<a [^>]*>(.*?)</a>', re.S)
COVER_RE = re.compile(r'<img alt="[^"]*" border="0" src="([^"]+)"')
BOOK_ID_RE = re.compile(r"/books/\d+[a-z]?/(\d+)\.")
HEADER_SHELF_RE = re.compile(r'<h2 class="gr_custom_header_[^"]*">\s*<a [^>]*href="[^"]*[?&]shelf=([^&"]+)')


def unescape_widget(js: str) -> str:
    """Return the HTML inside `var widget_code = '...'`."""
    match = re.search(r"var widget_code = '(.*?)';?\s*var widget_div", js, re.S)
    if not match:
        raise RuntimeError("Widget response did not contain widget_code; Goodreads may have changed the widget")
    code = match.group(1)
    return (code.replace('\\"', '"').replace("\\/", "/").replace("\\n", "\n")
                .replace("\\'", "'").replace("\\\\", "\\"))


def clean_link(url: str) -> str:
    url = html.unescape(url)
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def parse_block(block: str) -> dict:
    title_match = TITLE_RE.search(block)
    author_match = AUTHOR_RE.search(block)
    cover_match = COVER_RE.search(block)
    cover = html.unescape(cover_match.group(1)) if cover_match else ""
    if "nophoto" in cover:
        cover = ""
    id_match = BOOK_ID_RE.search(cover)
    stars = block.count("_star_active.png")
    return {
        "goodreads_book_id": id_match.group(1) if id_match else "",
        "title": html.unescape(title_match.group(2)).strip() if title_match else "",
        "author": html.unescape(author_match.group(1)).strip() if author_match else "",
        "link": clean_link(title_match.group(1)) if title_match else "",
        "user_rating": str(stars),
        "cover_url": cover,
        "shelves": [],
        "tags": [],
        "progress": None,
    }


def fetch_widget(shelf: str, order: str) -> list[dict]:
    params = {
        "shelf": shelf,
        "num_books": WIDGET_LIMIT,
        "sort": "date_added",
        "order": order,
        # Goodreads caches widgets by widget_id and then ignores other parameters,
        # so every request needs a fresh id.
        "widget_id": f"sync{int(time.time())}{random.randint(1000, 9999)}",
    }
    url = f"{BASE_URL}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Goodreads returned HTTP {exc.code} for shelf={shelf!r}") from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"Could not fetch shelf={shelf!r}: {exc}") from exc

    widget = unescape_widget(body)
    header = HEADER_SHELF_RE.search(widget)
    if not header or urllib.parse.unquote(html.unescape(header.group(1))) != shelf:
        # Goodreads can fall back to a default shelf for an unknown name. Never save
        # that list under the requested shelf's name.
        raise RuntimeError(f"Widget for shelf={shelf!r} did not confirm the shelf name; refusing to save it")
    blocks = widget.split('<div class="gr_custom_each_container_')[1:]
    return [parse_block(block) for block in blocks]


def book_key(book: dict) -> str:
    return book["link"] or book["goodreads_book_id"] or book["title"]


def fetch_shelf(shelf: str) -> tuple[list[dict], bool]:
    """Return (books, complete)."""
    newest = fetch_widget(shelf, "d")
    if len(newest) < WIDGET_LIMIT:
        return newest, True
    time.sleep(DELAY_SECONDS)
    oldest = fetch_widget(shelf, "a")
    seen = {book_key(b) for b in newest}
    overlap = any(book_key(b) in seen for b in oldest)
    books = list(newest)
    for book in reversed(oldest):
        if book_key(book) not in seen:
            seen.add(book_key(book))
            books.append(book)
    return books, overlap


def main() -> None:
    # Fetch every shelf before writing anything. A failure must not replace a good snapshot
    # with a partial one that looks complete.
    shelves: dict[str, list[dict]] = {}
    complete: dict[str, bool] = {}
    for index, shelf in enumerate(SHELVES):
        print(f"Fetching Goodreads shelf: {shelf}")
        shelves[shelf], complete[shelf] = fetch_shelf(shelf)
        note = "" if complete[shelf] else " (partial: newest and oldest 100 only)"
        print(f"  Retrieved {len(shelves[shelf])} unique books{note}")
        # This is an intentionally small, curated queue. Goodreads can silently ignore
        # an unrecognized shelf parameter and return a much larger default list; fail
        # safely rather than mislabeling that list as the user's priority queue.
        if shelf == "1st_priority" and len(shelves[shelf]) > 200:
            raise RuntimeError(
                "The 1st_priority shelf returned more than 200 books; refusing to save "
                "a likely unfiltered/default feed. Check the exact Goodreads shelf name."
            )
        if index < len(SHELVES) - 1:
            time.sleep(DELAY_SECONDS)

    # Derive explicit memberships from the feeds we successfully fetched. This makes
    # custom shelves such as "audio" visible even when RSS omits shelf metadata on items.
    memberships: dict[str, set[str]] = {}
    for shelf_name, books in shelves.items():
        for book in books:
            book_id = book_key(book)
            if book_id:
                memberships.setdefault(book_id, set()).add(shelf_name)
    for books in shelves.values():
        for book in books:
            book_id = book_key(book)
            known = set(book.get("tags") or [])
            known.update(memberships.get(book_id, set()))
            book["tags"] = sorted(known)
            book["shelves"] = sorted(set(book.get("shelves") or []) | known)

    retrieved_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    snapshot = {
        "schema_version": 3,
        "source": "Goodreads public shelf widget (RSS feeds were retired in October 2026)",
        "progress_note": "The widget exposes no progress, dates or page counts; progress is always null.",
        "complete_shelves": complete,
        "partial_note": "A shelf marked false in complete_shelves holds only its newest and oldest 100 books (widget limit).",
        "goodreads_user_id": USER_ID,
        "retrieved_at_utc": retrieved_at,
        "shelves": shelves,
        "shelf_counts": {name: len(books) for name, books in shelves.items()},
        "status": "success",
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.parent.mkdir(parents=True, exist_ok=True)

    # History records only content changes, not a daily timestamp-only refresh.
    content_for_comparison = {
        "goodreads_user_id": USER_ID,
        "shelves": shelves,
        "shelf_counts": snapshot["shelf_counts"],
    }
    previous_content = None
    if OUT.exists():
        try:
            previous = json.loads(OUT.read_text(encoding="utf-8"))
            previous_content = {
                "goodreads_user_id": previous.get("goodreads_user_id"),
                "shelves": previous.get("shelves"),
                "shelf_counts": previous.get("shelf_counts"),
            }
        except (json.JSONDecodeError, OSError):
            previous_content = None

    OUT.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if previous_content != content_for_comparison:
        with HISTORY.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({
                "recorded_at_utc": retrieved_at,
                "change_type": "initial_snapshot" if previous_content is None else "shelf_content_changed",
                "shelf_counts": snapshot["shelf_counts"],
                "shelves": shelves,
            }, ensure_ascii=False, separators=(",", ":")) + "\n")
        print("Recorded a shelf-content change in data/history.jsonl")
    else:
        print("Shelf contents are unchanged; history was not extended.")

    print(f"Saved snapshot to {OUT} at {retrieved_at}")


if __name__ == "__main__":
    main()
