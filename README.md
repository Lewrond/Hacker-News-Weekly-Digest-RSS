# Hacker News Weekly Digest RSS

A weekly RSS digest of the 30 most upvoted Hacker News stories.

- Feed URL: `https://lewrond.github.io/Hacker-News-Weekly-Digest-RSS/feed.xml`
- A GitHub Action (`.github/workflows/weekly.yml`) runs every Monday at 07:13 UTC,
  fetches the previous week's stories from the HN Algolia API, and commits the
  updated `docs/feed.xml`. GitHub Pages serves the `docs/` folder.
- Run it by hand from the Actions tab ("Run workflow"); set **backfill** to fill in
  several past weeks.
- Settings (number of stories, minimum points, weeks kept) are at the top of
  `build_feed.py`.
