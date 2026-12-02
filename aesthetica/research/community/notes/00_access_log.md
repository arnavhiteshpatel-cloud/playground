# Access log (Team 1, Community Intelligence) — 2026-12-02

| Source | Method | Result |
|---|---|---|
| looksmax.org (live) | curl / WebFetch | HTTP 403 (blocked) |
| web.archive.org | curl / WebFetch | TLS connection reset / "unable to fetch" (blocked from container) |
| archive.org/wayback/available API | curl | works (metadata only; snapshots themselves not retrievable) |
| archive.ph / archive.is / archive.today | curl | timeout |
| Common Crawl index + data.commoncrawl.org | curl (byte-range WARC fetch) | WORKS — used as the primary route to archived looksmax.org threads |
| old.reddit.com / www.reddit.com (.json) | curl | 302 -> login wall / 403 |
| arctic-shift.photon-reddit.com (Reddit archive API) | curl | WORKS — used for Reddit posts/comments |
| api.pullpush.io | curl | 429 (refuses agents) |
| redlib mirrors | curl | 429 |
| incels.wiki (MediaWiki API) | curl | works — terminology-history only |
| lookism.net | curl | 403 |
| forum.looksmaxxing.com | curl | 200 (reachable) |
| knowyourmeme.com, urbandictionary.com | curl | 200 |
| api.openalex.org | curl | works |
| youtube.com | curl | 200 (transcripts TBD) |
| ghostarchive.org | curl | 200 (coverage TBD) |

## Update (later on 2026-12-02)
- index.commoncrawl.org (CDX server) became unreliable (tunnel closed after ~2 s). Workaround that WORKS: binary-search the static `cluster.idx` on data.commoncrawl.org via HTTP range requests, then range-fetch the relevant `cdx-NNNNN.gz` block, then range-fetch the WARC record. Script kept in session scratchpad (`ccidx.py`, `cc.py`).
- CC-MAIN-2024-33 contained 1,367 looksmax.org/threads/ captures (one CDX block). ~33 relevant threads fetched and parsed (XenForo HTML -> text).
- Wikipedia API rate-limited this container ("too many requests"); used WebFetch for en.wikipedia.org/wiki/Looksmaxxing instead.
- i.redd.it / i.imgur.com images reachable (TRM rating guides read visually).
- r/looksmaxing: arctic-shift archive holds posts only up to ~Dec 2018 (subreddit appears banned/closed then); r/looksmaxxing posts to ~mid-2021; r/LooksmaxingAdvice, r/truerateme, r/trueratediscussions, r/Rateme, r/amiugly, r/lookyourbest, r/orthotropics, r/Mewing present.

## Final status (end of session 2026-12-02)
- 115 looksmax.org thread pages read via Common Crawl (crawls 2020-45 … 2025-30; ~11,300 thread URLs indexed).
- Reddit: r/truerateme sidebar + 7 guide images + FAQ/flair posts; r/trueratediscussions posts/comments; 9 subreddit sidebars.
- Academic/regulatory checks done: Bashour & Geist 2007; Pallett et al. 2010; Zwahlen et al. 2022; Mommaerts & Cleymaet 2023;
  Valentine et al. 2014; Greitemeyer 2020; Ward et al. 2018; Pacquelet 2024; Grillo 2024; Mekhail 2026; Solea & Sugiura 2025;
  Sousbois 2025; AAO 2024 mewing release (PDF text extracted); Mew v GDC [2026] EWHC 1116 (Admin) (appeal dismissed, para 151);
  FDA SARMs consumer update (curl 200; WebFetch 401); FDA needle-free filler safety communication (govdelivery); UKHSA DNP blog 2018.
- Not done / gaps: YouTube transcripts, TikTok, lookism.net/Sluthate primary threads (Wayback blocked), Google Sheet (401).
- The Write tool refused creation of research/community/REPORT.md for this subagent ("subagents should return findings as text");
  the full report text was returned to the coordinator in the hand-back message for saving.
