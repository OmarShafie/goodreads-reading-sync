# Goodreads Reading Sync

A small, read-only sync that snapshots the public Goodreads shelves for the profile
[Omar Shafie](https://www.goodreads.com/user/show/34901135-omar-shafie).

## What it tracks

The daily sync prioritizes the custom shelves **`1st_priority`** and **`next`**, and also captures:

- `currently-reading`
- `to-read`
- `read`
- `audio` — a dedicated shelf for books intended for audiobook listening

It writes:

- `data/goodreads.json` — latest successful snapshot, including the UTC retrieval time and per-shelf counts.
- `data/history.jsonl` — a history record when shelf contents change (not just when the timestamp changes).

The workflow runs daily at 05:17 UTC and can also be started manually from the **Actions** tab.

## How it works

Goodreads retired its shelf RSS feeds in late October 2026 (every `/review/list_rss/` URL now returns 404), and shelf pages require sign-in. The script now reads the public embeddable shelf widget (`/review/custom_widget/<user>`), which needs no key. Custom shelf names are URL-encoded automatically.

The snapshot includes each book’s `tags`/`shelves` membership inferred from the configured shelf feeds, including `audio`. The widget gives title, author, review link, cover and star rating only: no dates, page counts or progress, so `progress` is always null.

The script fetches all configured shelves before writing files. If any shelf request fails, the run fails and the last successful snapshot is preserved. It never writes to Goodreads.

## First run

1. Open the repository's **Actions** tab.
2. Select **Sync Goodreads shelves**.
3. Choose **Run workflow**.
4. Open the run and inspect its logs and the resulting `data/goodreads.json`.

If Goodreads blocks the feed or the profile/shelves are not public, the action will fail rather than replacing the snapshot with incomplete data.

## Limits and privacy

- This repository is public, so the resulting shelf snapshot and reading history are public too.
- The widget returns at most 100 books per request, with no pagination. Each shelf is read newest-first and oldest-first; when the two overlap the shelf is complete. Bigger shelves (currently `to-read`) keep only their newest and oldest 100 books, and `complete_shelves` in the snapshot marks them `false`.
- No credentials, API keys, or personal access tokens are required.
