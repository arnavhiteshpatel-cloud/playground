# REPORT: Team 07 — real-time information, audio/vision, alt data, neglected markets

**Date:** 2026-12-05. Public, unauthenticated data only. No account, no orders.
(Saved by the coordinator from the team's final hand-back; the harness blocked the team's own write.)

Notes for the coordinator: one shared module was added, `pm/http_bytes.py` (downloads PDFs through `pm.http`'s throttle and cache); no existing `pm/` code was changed. Candle parsing reads both the historical and live field names. Fees use 0.07·P·(1−P) per contract, unrounded; every series used is `fee_type=quadratic`, multiplier 1.

## 1. Summary verdict

Nothing in this area meets the project goal. One small candidate (H6) is worth paper trading only.

| # | Hypothesis | Verdict | Key numbers |
|---|---|---|---|
| H1 | Being faster than the market on Mentions markets with a home speech-to-text pipeline (Whisper on an M4 Mac) | Rejected | After the first reaction, price reaches 0.95 in a median 2.05 s. Fed press conferences reach 0.99 in a median 2.1 s (46% within 1 s). A home pipeline runs about 3–30 s behind. The whole market's late-window profit pool (3–60 s after the first reaction) fell from about $46–66k/month in H1-2026 to $9.5k in November and about $0 in December. |
| H2 | Word frequencies from the Fed Chair's past transcripts beat Mentions prices | Rejected | Market Brier score 0.123 vs base-rate 0.160. Given the price, the base rate adds nothing (logit coefficient 0.15, p=0.16). The rule picked on 2025 (+8.9¢/contract) lost −2.6¢/contract in 2026 (n=42, CI −13.5 to +9.3). |
| H3 | Systematic pre-event mispricing across Mentions (6,843 markets, 349 events, 167 series) | Rejected | Prices are calibrated in 11 of 12 buckets. Every buy-YES band loses 5–16¢ after fees. The rule picked on train lost −2.7¢/contract on test (n=742, CI −6.1 to +1.0). Buying NO on everything lost −5.3¢. |
| H4 | Reading official releases from a free feed before the market reprices | Rejected (impossible by design) | CPI, payrolls and jobless-claims markets close at 08:29 ET, one minute before the 08:30 release. Zero trades in 08:29–08:35 on 9 of 9 events. Netflix, Spotify and MTA markets also close before their data publish. |
| H5 | Computer vision or audio recognition of broadcasts (Super Bowl ads, first halftime song) | Rejected | The first-song market moved 0.70 → 0.99 in about 15–25 s, with about 95k contracts traded in that window. It is a once-a-year event watched by ~100M people, and live performances defeat audio fingerprinting. |
| H6 | Rotten Tomatoes "tail harvesting": buy the near-certain side 24 h before settlement | Paper trade only | Train +2.3¢/contract (CI −0.9 to +4.5, n=100, 2 losses). Test +3.5¢ (CI +2.8 to +4.2, n=102, 0 losses). The 48 h version is weaker (+1.4¢, CI includes 0). Likely $30–150/month on $1–2k capital, depth uncertain. |
| H7 | Non-trading income (selling data, referrals) | Rejected | Kalshi's Developer Agreement §3.1 and §3.7 forbid sharing or sublicensing API data without written permission. Referrals pay about $25 each, capped near $1,000 (secondary sources only), and are one-off. |

**The biggest finding is regulatory.** In 2026 Mentions was among Kalshi's highest-volume non-sports categories: 1.32 B contracts lifetime, about 150–200 M per month in H1-2026. It is now being dismantled:
- Sports mention markets were shelved in August 2026.
- CFTC Staff Advisory 26-27 (2026-09-22) calls mention contracts "presumptively readily susceptible to manipulation".
- A CFTC order of 2026-11-16 stayed the TRUMPSAY series and the Trump-nickname contracts. Kalshi's answer is due 2026-12-11.

Mentions volume by close month went from 151 M (January) to 52 M (October) to 15.5 M (November) to about 1.5 M (December so far). What remains is mostly earnings-call mentions (about 2–3 M contracts/month) and Fed press conferences (0.29 M contracts for October 2026, down from 4.2 M in January).

## 2. Questions investigated

1. How fast do Mentions markets reach about 0.99 after a phrase is said, and could Whisper with a 2–5 s delay win? Also the settlement rules, halts and available size.
2. Are pre-event Mentions prices calibrated against how often the speaker used the phrase before?
3. Do public sources for Rotten Tomatoes, charts and box-office-style markets update before the market reprices, and are outcomes predictable early?
4. For official releases, does the publish time come before repricing?
5. Is there a market where computer vision or OCR gives information that structured APIs do not?
6. Neglected series with systematic mispricing, and non-trading income.

## 3. Data

| Data | Coverage | Source |
|---|---|---|
| All 17,445 Kalshi series with lifetime volume | snapshot 2026-12-05 | `GET /series?include_volume=true` |
| `markets_mentions.parquet` | 73,626 markets in the 303 Mentions series with ≥100k contracts, Jan-2025 → Dec-2026 | live and historical market endpoints |
| `markets_alt.parquet` | 46,299 markets in 60+ alt-data series (Rotten Tomatoes, Netflix, Spotify, YouTube, TSA, MTA, Super Bowl) | same |
| Trade prints, µs timestamps | last 4 h before close for 480 sampled YES-resolved Mentions markets (`jumps.parquet`, 314 analysed) | trades endpoints |
| Fed trades | every YES market in 7 Fed press conferences in 2026 (`fed_timing.parquet`) | trades endpoints |
| FOMC press-conference transcripts | 96 transcripts, 2011–2026 | federalreserve.gov PDFs |
| Hourly bid/ask candles, Mentions | all 311 live-tier events plus 70 sampled historical events | candlestick endpoints |
| Hourly candles, Rotten Tomatoes | 110 events, every strike | candlestick endpoints |
| Hourly candles, Netflix / Spotify / YouTube | samples | candlestick endpoints |
| Trades around 08:30 ET | 9 economic-release events | trades endpoints |
| Super Bowl LX trades | song and ad markets, 40 min before close | trades endpoints |
| Live order books | all 142 open Rotten Tomatoes markets | order-book endpoint, 2026-12-05 01:40Z |

Raw data: `data/raw/07_info_altdata/` (not in git).

**Limitations**
- YouTube, Invidious and C-SPAN block datacenter IPs, so I could not get time-coded broadcast transcripts. The lag from utterance to first trade is bounded, not measured to the second.
- There is no historical order-book depth, so capacity comes from traded volume plus one live snapshot.
- Rotten Tomatoes' Terms of Use (updated 2026-01-06) forbid automated collection and monitoring, so I did not scrape score histories. RT conclusions rely on Kalshi prices only.
- The shared Kalshi rate limit capped sample sizes. The Mentions train set is therefore small (1,183 markets) next to the test set (5,660).

## 4. Methods

**Jump detection (scripts 02, 06b, 09, 12)**
- The final regime is the run of trades at ≥0.80 that lasts to close.
- The onset (t0) is the first trade after the last trade below 0.60.
- dt90, dt95 and dt99 are the times from t0 to the first trade at ≥0.90, 0.95 and 0.99.
- Markets already at ≥0.60 before the final regime are flagged "anticipated".
- The speed pool is, for YES-taker trades after t0, the sum of count × (1 − price) minus the fee, over windows of 1 s to 300 s.
- The pool covers YES-resolved markets only. False positives are measured separately from hourly candles.

**Fed timing alignment (06b)**
- For each YES word, find where the Chair first says it in the official transcript, as a fraction of all words.
- Regress jump time minus 14:30 ET on that fraction, per event. Tight residuals mean jumps track the speech. A constant reaction lag cannot be separated from the late start of the press conference.

**Fed base rates (06)**
- The Chair's text is split out using the speaker labels.
- The word matcher (exact word or phrase, plural or possessive allowed) agrees with Kalshi's settlement on 99.0% of 588 markets. Most misses are "X+ times" count markets.
- The base rate is the share of the previous 8 press conferences in which the Chair said the word.
- Quotes are executable bid/ask at 13:00 ET on the day. Train is 2025 events, test is 2026.

**Mentions calibration (05b)**
- The decision time is the start of the first hour in which any YES market in the event traded ≥0.95. That is always before any in-event resolution and stands in for the scheduled start.
- I tried 18 band rules on train (events before 2026-07-01) and applied the best one once to test. CIs are clustered by event.

**Rotten Tomatoes test (10, 13)**
- The rule was fixed before testing: buy YES if ask ≥0.85, buy NO if bid ≤0.15, at 24 h or 48 h before close.
- The split is chronological at 2026-07-01, with an event-clustered bootstrap.
- Caveat: my first exploratory look used events that overlap the test period, so the train period is the cleaner out-of-sample check.

**Number of variants tried:** about 18 (Mentions bands) + 10 (Fed thresholds × 2 models) + 36 exploratory alt-data cuts + 2 (RT horizons). Read any single positive number with that in mind.

## 5. Results

### 5.1 Q1: how fast do Mentions markets reprice?

Of 314 sampled YES markets across 50 series, 43% were already priced high before the word was said. The other 180 jumped:

| From onset to | Median | 25th pct | 75th pct |
|---|---|---|---|
| 0.90 | 0.24 s | 0 s | 51 s |
| 0.95 | 2.05 s | 0 s | 98 s |
| 0.99 | 5.7 s | 1.5 s | 159 s |

- The share reaching 0.99 within 1, 3, 10 and 60 s is 22%, 39%, 57% and 68%.
- The slow tail is mostly partial-information drift, counting markets (for example "Trump said it 5+ times") and low-attention TV shows.

**Fed press conferences** (7 events in 2026, 55 clean jumps):
- dt99 median 2.1 s; 46% within 1 s; 78% within 5 s.
- Example: in the 2026-10-28 "AI" market, price went 0.68 → 0.99 between 18:54:04.06 and 18:54:06.03 UTC, including 400-contract fills at 0.99.
- Jump time against position in the transcript: correlation 0.93–1.00 per event, robust residual SD 2–13 s. The market reacts within seconds of the word being spoken, throughout the hour.

**Profit pool per YES market** (net of fees):

| Window after onset | Mean | 95% CI | Comment |
|---|---|---|---|
| First 3 s | $28.9 | $23–35 | taken by the fastest participant |
| 3–60 s | $33.3 | $18–52 | heavily skewed; median $0.4–7 depending on family |

By family, the 3–60 s pool averages $3 for earnings calls, $30 for TV/politics, $37 for sports and $54 for Trump.

**Market-wide 3–60 s pool, all participants combined:**
- H1-2026: about $46–66k/month
- Aug–Oct 2026: $22–33k/month
- Nov 2026: $9.5k
- Dec 2026 so far: about $0.2k

What survives is probably $1–4k/month for everyone combined. A newcomer arriving 3–20 s late would get only a fraction.

**False positives**
- 8.9% of markets that spiked from below 0.6 to ≥0.95 within an hour resolved NO (n=958).
- For markets that closed that hour at ≥0.95, the rate is 1.0% (n=829).
- Kalshi staff settle by reviewing the video, and grammatical/tense inflections do not count. In one case (Melania Trump, January 2026, audio muted for the first 30 s), two words that the video later showed she said were settled as not said.

**Home latency budget**
- Public livestreams run about 2–5 s behind in YouTube's lowest-latency mode, and 10–30 s behind for normal HLS or C-SPAN web.
- whisper.cpp's streaming defaults are a 3 s step and 10 s window; 0.5 s steps are possible. Reported Apple Silicon decode is 0.2–1.2 s, not verified on an M4.
- A home system therefore acts roughly 3–30 s after the word is said, against a book that is at 0.95+ within about 2 s of the first reaction.
- Only counting markets and low-attention streams leave a window, and those are the markets being delisted.

**Rules and size**
- Multi-day Trump markets can close early; Kalshi closed them 1,050–14,000 s after the onset, so trading continues at 0.99 in between.
- Fed markets all close at the end of the press conference.
- A Fed word market trades about 1–25k contracts in total.

### 5.2 Q1b: base rates and calibration

- **Fed:** 12 events and 438 markets had usable quotes. The 2025-selected threshold loses on 2026 data (−2.6¢, CI −13.5 to +9.3). The "same Chair" variant gives +0.5¢ (CI −12 to +13).
  - The base rate also misleads in specific ways: Warsh replaced Powell in 2026 and opens with "Good day", not "Good afternoon".
- **All Mentions:** prices are calibrated in 11 of 12 buckets; the exception is 0.6–0.7 (mid 0.65, realized 0.59, CI 0.55–0.62). Median spread is 4¢.
  - Every buy-YES band loses 5–16¢ per contract.
  - The selected rule (buy NO when bid is 0.50–0.65) loses −2.7¢ on test. Event-clustered CI −7.6 to +0.8; profit factor 0.90; 50% of months profitable.

### 5.3 Q2: entertainment and chart markets

**Rotten Tomatoes (KXRT)**
- Settles on the Tomatometer at 10:00 ET on the Monday after wide release. Prices are calibrated at the mid (501 markets, 87 events, 72 h out). Reviews arrive continuously, so there is no release to race.
- RT's terms forbid automated monitoring; checking by hand is allowed.
- The only signal is the near-certainty premium at the tails:

| Window | n | Mean per contract | 95% CI | Losses |
|---|---|---|---|---|
| Train (Jan–Jun 2026), 24 h | 100 | +2.3¢ | −0.9 to +4.5 | 2 |
| Test (Jul–Dec 2026), 24 h | 102 | +3.5¢ | +2.8 to +4.2 | 0 |
| Test, 48 h | 145 | +1.4¢ | −1.1 to +3.4 | 3 |

- Pooled losses were 2 in 202 trades at 24 h, against 4.2% implied by the average entry price of about 0.96 (binomial p=0.008). That is about 2.4–3.8% per roughly one-day hold.
- **Depth from the live snapshot:**
  - 61 h before the "Violent Night 2" settlement, near-certain strikes already sat at 0.99/1.00. Only about 3.9k contracts were offered between 0.85 and 0.97.
  - Events 1–4 weeks out show 10⁴–10⁵ contracts in that band, but those strikes are not yet near-certain.
  - Fillable size 24 h out is probably hundreds to low thousands of contracts per event.
- Estimate: about $30–150/month on $1–2k deployed. One loss costs about $0.90 per contract, roughly 30 wins.
- This is the generic favourite/near-certainty premium, not an information edge.

**Netflix weekly Top 10:** 82 markets, 35 events. No robust edge: the tail results flip sign between 24 h (+3¢) and 4 h (−1.5 to −1.8¢). Markets close at 23:59 ET Monday, before the Tuesday chart. Daily FlixPatrol-style ranks are public and already priced.

**Spotify daily #1:** markets close at 23:59 ET on the chart date, before publication. Volume ended in July 2026.

**YouTube daily views:** about 2.5 M contracts/month. 38 of 40 YES-resolved markets were priced ≥0.6 well before resolution, because strikes sit around a known run-rate.

**Transportation (TSA, MTA, LA port, airport delays):** dead or tiny, under 0.25 M contracts lifetime. TSA was last listed in 2021.

### 5.4 Q3: real-time official releases

- 3 jobless-claims, 2 CPI and 3 payrolls events, Oct–Dec 2026: every market closed at 08:29:00 ET, and there were zero trades between 08:29:00 and 08:35:00.
- The rules say "The market will always close at 8:29 AM ET on the scheduled day of the data release."
- I found no market in my categories where a free public feed arrives while trading is still open and a home system could win.

### 5.5 Q4: computer vision and audio recognition

**Super Bowl LX first halftime song** (113.8 M contracts):
- "Tití Me Preguntó" was the favourite at 0.61–0.66.
- From 01:19:10Z it went 0.70 → 0.88 in 5 s and reached 0.99 by 01:19:25–35Z; losing songs collapsed at the same time.
- About 95k contracts traded during the transition.

**Super Bowl ads** (72 M contracts):
- YES markets closed within minutes of the ad airing. For Netflix, onset to 0.99 took 54 s, with about 21k contracts bought below 0.90 after onset.
- Resolution is sensitive to wording: the "Anthropic" ad market resolved NO on 33 M contracts.

Both are annual and watched live by about 100M people with pre-staged orders, so a home logo or audio detector has no structural advantage. Kalshi's own live-data API already serves game state and a weather index. I found no market where vision supplies information that structured sources lack.

### 5.6 Q5: unconventional ideas

- **Neglected series:** Mentions are calibrated. The only anomaly found is the Rotten Tomatoes tail premium.
- **Data products:** Kalshi's Developer Agreement §3.1 bars "collecting, caching, aggregating, or storing data … except for purposes of facilitating your own trading" and sharing with third parties without written authorization; §3.7 bars sublicensing. A Kalshi-data product needs a licence.
- **Referrals:** Kalshi's help center says terms vary by offer and apply only to eligible US users. Secondary sources (Rotowire, Action Network, Oct–Nov 2026) report $25 per referral, about 40 referrals maximum (about $1,000), credits expiring after 7 days, and Nevada excluded. I could not verify the primary terms because kalshi.com is behind a bot checkpoint.

## 6. Costs and capacity

- **H1:** about 40–80 h to build, plus live monitoring that conflicts with the under-5-hours/week limit. Capacity is a few dollars per market and shrinking.
- **H6:** about 30 min per weekend or fully automated. About $700–1,500 capital per event weekend. Capacity can only be established by logging order books prospectively.

## 7. Risks and failure modes

- **Regulatory:** the CFTC stay could extend to all mention contracts. Arkansas has brought an enforcement action against Kalshi in state court, and the CFTC has sued Arkansas over it (release 9325-26).
- **Settlement:** disputes over inflections and muted audio; the Anthropic ad case.
- **Rotten Tomatoes tail risk:** one loss erases about 30 wins; methodology changes; "above X" means a score exactly at X resolves NO.
- **Terms of service:** RT forbids automated monitoring; YouTube and Spotify chart scraping is prohibited; Kalshi restricts reuse of its data.
- **Eligibility:** 18+ US residents with KYC; state restrictions are being litigated; people with inside information, and RT reviewers for KXRT, are barred by each series' prohibitions.

## 8. What would change the verdict

- **H1:** high-volume mention markets on low-attention streams where repricing takes more than 30 s, with a dispute rate under 2%.
- **H6:** 3–6 months of order-book logging 24 h before settlement showing at least 500 fillable contracts per qualifying strike at ≤0.97 and a loss rate under about 2%.
- **H2:** a base-rate model that beats the market on a few hundred new events.

## 9. Recommended next steps

1. Paper-trade H6 only. Every Sunday around 10:00 ET, run `14_rt_depth_snapshot.py` and the `13_rt_tail_oos.py` rule, logging depth and outcome. Review after about 25 events (3–4 months).
2. Watch the CFTC mention-market proceeding (Kalshi's answer due 2026-12-11) before spending any effort on mention infrastructure.
3. Optionally rerun `06b_fed_timing.py` on the 2026-12-09 Fed press conference (KXFEDMENTION-26DEC, still open).

## 10. Reproduce

Run in `research/07_info_altdata`, in this order (HTTP responses are cached):
```
python 01_enumerate_markets.py mentions ; python 01_enumerate_markets.py alt
python 03_fed_transcripts.py
python 02_mention_jumps.py 8
python 05_mention_candles.py 2 ; python 05b_mention_calibration.py
python 06_fed_baserate.py ; python 06b_fed_timing.py
python 07_release_latency.py
python 08_altdata_candles.py ; python 08b_rt_all.py
python 09_superbowl_av.py ; python 10_altdata_calibration.py ; python 11_speed_pool_summary.py
python 12_youtube_jumps.py ; python 13_rt_tail_oos.py ; python 14_rt_depth_snapshot.py
```
Outputs: `speed_summary.txt`, `fed_baserate.txt`, `mention_calibration.txt`, `altdata_calibration.txt`, `rt_tail_oos.txt`.

**Possible `pm/` issue:** `pm.kalshi.trades(historical=None)` always queries both tiers, which doubles requests for recent markets. My scripts pass the tier explicitly.

## Sources (accessed 2026-12-05)

- Kalshi API documentation: docs.kalshi.com/llms.txt and the trades, batch candlesticks (10,000-period cap), event candlesticks, historical data, fee rounding and rate-limit pages.
- Kalshi Developer Agreement: kalshi-public-docs.s3.amazonaws.com/Kalshi-Developer-Agreement.pdf
- CFTC order of 2026-11-16 (cites Staff Advisory 26-27 of 2026-09-22): cftc.gov/filings/documents/2026/orgdcmkexorderinstproce261116.pdf
- CFTC release 9325-26 (2026-11-13, Arkansas).
- Reporting on the sports-mention shelving and the CFTC probe: npr.org (2026-08-13), casinobeats.com (2026-08-14 and 2026-01-22), theblock.co (2026-09-22).
- Rotten Tomatoes Terms of Use (updated 2026-01-06) and robots.txt.
- Federal Reserve press-conference transcripts: federalreserve.gov/mediacenter/files/FOMCpresconfYYYYMMDD.pdf
- Referral terms (secondary): rotowire.com, actionnetwork.com, help.kalshi.com referral FAQs.
- whisper.cpp streaming example defaults: github.com/ggml-org/whisper.cpp
