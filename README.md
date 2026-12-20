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

Goodreads' retired public API is not used. The script reads the legacy public shelf RSS feeds, which do not require API keys for public shelves. Custom shelf names are URL-encoded automatically.

The snapshot includes each book’s `tags`/`shelves` membership inferred from the configured shelf feeds, including `audio`. It also stores a `progress` object only when the RSS feed exposes recognizable progress fields; the script never estimates progress. Goodreads public RSS may not expose current page or percentage complete, so these fields can remain null.\n\nThe script fetches all configured shelves before writing files. If any shelf request fails, the run fails and the last successful snapshot is preserved. It never writes to Goodreads.

## First run

1. Open the repository's **Actions** tab.
2. Select **Sync Goodreads shelves**.
3. Choose **Run workflow**.
4. Open the run and inspect its logs and the resulting `data/goodreads.json`.

If Goodreads blocks the feed or the profile/shelves are not public, the action will fail rather than replacing the snapshot with incomplete data.

## Limits and privacy

- This repository is public, so the resulting shelf snapshot and reading history are public too.
- Goodreads RSS feeds may limit the number of books returned per page. The script checks pages until the feed ends, with a safety limit of 20 pages per shelf.
- Since late October 2026 Goodreads returns 404 for the shelf RSS feed unless the private RSS key is included. Copy the `key=` value from the RSS link at the bottom of your Goodreads "My Books" page (desktop site) and save it as the repository secret `GOODREADS_RSS_KEY`. No other credentials are required.
