# Team 1 — Community Intelligence: Looksmaxxing ecosystem methodology & terminology report

Date: 2026-12-02. Saved by the coordinator from Team 1's hand-back (the subagent could not write this file itself).
Companion files: `research/community/sources.json` (210 source records), `registry/terminology.yaml` (109 terms), `registry/tier_frameworks.yaml` (14 frameworks + `recommended_app_framework`), `registry/community_measurements.yaml` (34 metrics), `research/community/notes/`. Source ids in square brackets refer to `sources.json`.

Reading rule: anything attributed to a community is evidence of what that community believes or prefers, not evidence about biology. Taxonomy: (1) directly measurable · (2) statistically supported association (study cited) · (3) subjective preference · (4) community convention · (5) speculative, unsupported or contradicted. Grades on academic points are preliminary; T2 owns the final grading.

## 0. Key conclusions
1. **There is no single "PSL scale".** At least five incompatible conventions are in use:
   - **Classic PSL (looksmax.org, 2018–19):** 0–8, 4 = average, one point = one SD. On that model PSL 5 = 84th percentile, 6 = 97.7th, 7 = 99.87th, 8 = 99.997th [lmo-4820][lmo-53901][lmo-6692][lmo-54050].
   - **r/truerateme (TRM):** 0–10, 5 = average, one point = one SD, 0 and 10 unattainable, identical anchors for men and women; moderator-enforced [rd-trm-sidebar][rd-trm-faq][rd-trm-men-guide][rd-trm-women-guide].
   - **looksmax.org 0–10 (2022), mean 5, SD 1:** LTN 4–4.5, MTN 5±0.25, HTN 5.5–6, Chadlite 6.5–7, Chad 7.5–8, Gigachad 8.5–9 [lmo-566717]. incels.wiki says "modern blackpill circles" use 1–9 with 5 average [iw-psl-rating].
   - **TikTok/app charts ("PSL 1–8"):** bands disagree by ~0.5–1 point between explainer sites; add "Adamlite", "True Adam", "True Eve" [seo-faceanalysis-io][seo-thefaceanalysis][kym-psl-scale].
   - **Everyday "IRL"/decile 1–10:** considered inflated by the forums; three incompatible conversions circulate: PSL × 1.25 [lmo-6692]; "PSL 5 ≈ IRL 7–8" [lmo-1653]; PSL = decile − 2·log(decile) [iw-decile].
2. **Tier order is stable; numbers are not.** Order: sub-3 < LTN < MTN < HTN < Chadlite < Chad < Gigachad / PSL god / True Adam. Female: LTB/MTB/HTB < Stacylite < Stacy (< True Eve). Boundaries move by up to a full point between sources; the forum records downward drift: "what was once HTN has become High MTN and actual chads are called HTNs" [lmo-1064320].
3. **Population percentiles have no evidential basis.** They come from a normal CDF applied to a self-declared model or from guesses. incels.wiki puts PSL 5 at the top 5% and PSL 6 at the top 0.1%, contradicting the looksmax.org guide's 84th/97.7th. Since a percentile is a rank, any distribution can be mapped onto a normal by construction — the normal curve is a display choice (like IQ norming), not a finding. The only data cited is OkCupid 2009 (raw 0–5 stars; women rated "80% of guys as worse-looking than medium") [okc-2009] — evidence about rater-sex asymmetry on one site, nothing about tier boundaries.
4. **Men vs women:** labels differ, numbers do not (TRM uses the same percentile anchors). The "harsher for men" claim rests only on OkCupid. Within-sex percentiles remove the issue.
5. **Bone structure vs the photo.** Communities separate structural rating (bones, harmony, dimorphism) from appeal, halo/failo, colouring and photo "frauding". They agree selfies are unreliable and want video, or rear-camera photos at eye level from ≥2 ft (TRM) or 6–8 ft (looksmax.org) [rd-trm-photo-guide][lmo-90748][lmo-16030]. Users report large swings in FWHR and ratings from camera distance/angle alone [lmo-53946][lmo-408036].
6. **Most-used metrics** [lmo-552085][rd-trm-men-advanced][rd-trm-women-advanced][com-faceiq]: canthal tilt; eye area (UEE, scleral show, hunter/prey eyes, under-eye support); ESR (claimed ideal 45–47%); FWHR (>1.85 or 1.9–2.05); midface ratio (≈1.0); facial thirds (33% each); chin-to-philtrum (2–2.5); gonial angle (≈110–126°); bigonial/bizygomatic (85–100%); jaw frontal angle (82–103°); nasal angles; lip ratios; hairline. Definitions are inconsistent and ideal ranges uncited.
7. **Academic tests of community claims:** ESR ideal (≈46%) matches the attractiveness optimum in Pallett et al. 2010 — which is the *average* face [a-pallett-2010]. Golden-ratio and canon ideals unsupported [a-zwahlen-2022]. FWHR relates to perceived dominance and short-term attractiveness only [a-valentine-2014]. The "93% prefer positive canthal tilt" claim misreads a study of *medial* canthal tilt in female faces [a-bashour-2007]. A female jaw-angle survey found an attractive gonial angle of 125.5° (close to TRM's female range) but a bigonial/bizygomatic ratio of 0.83, below TRM's 0.85–0.97 [a-mommaerts-2023].
8. **Unsupported or harmful practices:** adult mewing as bone remodelling (AAO: "no scientific evidence"; UK dental regulator struck off Mike Mew; High Court dismissed his appeal 2026-05-15) [r-aao-2024][r-mew-v-gdc-2026]; bonesmashing [a-pacquelet-2024][a-grillo-2024]; DNP [r-ukhsa-dnp-2018]; SARMs, steroids, peptides, HGH, aromatase inhibitors [r-fda-sarms][a-mekhail-2026]; DIY fillers and self-injected fat dissolvers [r-fda-needlefree]; starvation dieting; self-applied facepulling; androgens for teenagers. Minors ask about these practices in threads [lmo-1103205][lmo-302].
9. **Recommended app framework** (see §10 and `tier_frameworks.yaml`): score10 = clip(5 + Φ⁻¹(p), 1.0, 9.2), p = within-sex percentile against a defined reference population; classic PSL shown only as score10 − 1; fixed tier bands with per-tier probabilities; neutral labels by default; offensive labels never; no ethnicity; explicit statement that all of this is convention.

## 1. Methods, access, ethics
- **looksmax.org:** live site 403; Wayback and archive.today unreachable; Common Crawl index server failing, so `cluster.idx` on data.commoncrawl.org was binary-searched with range requests across 10 crawls (2020-45 to 2025-30, ~11,300 thread URLs) and WARC records were range-fetched and parsed. **115 thread first pages** read, chosen by URL slug — a biased sample (only captured pages, only first pages).
- **Reddit:** login wall; arctic-shift archive API used. Read the r/truerateme sidebar, its 7 moderator guide images, FAQ and flair posts; r/trueratediscussions posts/comments; 9 subreddit sidebars.
- **Wikis:** incels.wiki (terminology history only), Know Your Meme, Wikipedia.
- **Commercial/SEO explainers:** faceanalysis.io, thefaceanalysis.com, FaceIQ Labs, the CreatingAttractive YouTube channel credited by a forum ratio list.
- **Academic sources:** only those studying the community or testing a community claim (OpenAlex, Europe PMC, PubMed). Regulatory sources for safety triage.
- **Gaps:** lookism.net, Sluthate and PUAHate primary threads; YouTube transcripts and TikTok; a Google Sheet of ratios (401); r/looksmaxing archive ends ~Dec 2018.
- **Ethics:** no misogyny, racial/ethnic hierarchies, slurs or real-person ratings reproduced. Ethnic rating adjustments appear only as one do_not_use registry entry stating that they exist and that Aesthetica never uses ethnicity. Ethnicity-specific "ideal ranges" omitted. Offensive tier words are in the registry with offensive: true and neutral alternatives.

## 2. History
| Date | Event |
|---|---|
| 2006 | "Chad" appears on Urban Dictionary [kym-chad] |
| 2009 | PUAHate founded; its "Shitty Advice" section develops looks theory (fWHR, philtrum, compact midface) [iw-psl] |
| 2009-11-17 | OkCupid post [okc-2009] |
| ~2012 | "Midface theory" popular on PUAHate [iw-compact-midface] |
| 2013 | "Chad Thundercock"; "Stacy" enters incel usage [kym-chad][iw-stacy] |
| May 2014 | PUAHate closes after the Isla Vista attack; Sluthate launches 2014-05-26 with a "Rate me" sub-forum; its aesthetics threads copied a Reddit AMA whose author later admitted lying about credentials [iw-psl] |
| 2015-06-27 | lookism.net created; "Looksmaxxing" thread 2015-06-29 [kym-looksmaxxing] |
| 2017-08-15 | r/truerateme created [rd-trm-sidebar] |
| 2017/18 | looksmax.me founded; moves to looksmax.org July 2018 [iw-looksmax-org] |
| 2018–19 | Percentile guide and IRL conversion tables on looksmax.org [lmo-4820][lmo-6692] |
| 2019–2021 | lookism.net breaks down; shuts ~Dec 2021 [iw-psl] |
| 2022–23 | TikTok virality; looksmax.org moves to 0–10 charts [kym-looksmaxxing][lmo-566717] |
| 2024 | AAO press release against mewing [r-aao-2024]; Mike Mew struck off [r-mew-v-gdc-2026] |
| 2025–26 | Academic critiques [a-solea-2025][a-sousbois-2025][a-mekhail-2026]; High Court dismisses Mew's appeal (2026-05-15) |

PSL = PUAHate–Sluthate–Lookism; "Perceived Sexual Levels" and "Proportion, Size and Lineation" are later backronyms [wp-looksmaxxing][kym-psl-scale].

## 3. Scales: conversions, distribution claims, inflation and deflation
- **Same label, different meaning:** one point above average — classic PSL 5 = 84th pct; incels.wiki PSL 5 = 95th; TRM 6.0 = top 15%; some raters call an "IRL 6" average [lmo-6838]. Two points above — PSL 6 = 97.7th (guide) vs top 0.1% (incels.wiki); TRM 7.0 = top 2.5%; FaceIQ 7 = 94th.
- **TRM anchors** match a normal (mean 5, SD 1) between 4 and 8 with fattened tails beyond (one typo: "1.0 = bottom 0.05% (1 out of 20,000)"). **Classic PSL table** is the normal CDF ("97.25" is a slip for 97.72).
- **Raters admit instability:** "average being anywhere between 4 and 6" [lmo-6608]; rating depends on country, age group, and whether body is included [lmo-803997]; "8 or 9/10 comes down to individual preferences" [lmo-132].
- **Inflation of lay ratings:** lay scales described as running "6-10" [lmo-171][rd-trd-1ix1mva]; self-enhancement — unattractive people overestimate themselves [a-greitemeyer-2020]; 58.8% of 34 forum users rated themselves above 5 [lmo-803997].
- **Deflation/noise on PSL forums:** downward drift [lmo-1064320]; personal offsets, inflating minors [lmo-5678]; "even the 'objective' raters disagree all the time" [lmo-718058].
- **TRM moderated convergence:** bans for over- and under-rating, rater flair levels; the claim that trusted raters agree within 0.25–0.5 is unverified [rd-trm-faq][rd-trm-flair].
- **Rater-population bias:** PSL is "done by bitter heterosexual men" focused on forward growth, hollow cheeks and canthal tilt, while men admired on r/ladyboners often have neutral or negative tilt [lmo-6216]; "female gaze" vs "male gaze" is a standing debate [rd-trd-1j8xj90].

## 4. Tier vocabulary
| Neutral label | Male community label | Female community label |
|---|---|---|
| bottom band (never displayed) | sub3, "subhuman" (offensive), "truecel" | — |
| below average | LTN | LTB |
| average | MTN | MTB |
| above average | HTN | HTB |
| very attractive | Chadlite | Stacylite |
| exceptionally attractive | Chad | Stacy |
| near top | Gigachad | Gigastacy |
| theoretical maximum | PSL god / True Adam | True Eve |

- Established early: PSL initialism, 0–8 with 4 average, LTN/MTN/HTN, Chadlite, Chad, Stacy/Becky. Changed later: average moved to 5; True Adam/Eve, Adamlite, Sub5 added; fine grades (MTN+, HTN−). Varies: numeric bands (incels.wiki contradicts itself: Chadlite at decile 7 and 8, HTN at 6 and 7).
- "Sub5" (everything below PSL 5) is identified academically as a vehicle for incel framing [a-solea-2025]. "Chad" is used both as a fixed tier and a relative status [lmo-1064320]. "PSL god" appears partly tied to fame [lmo-1450129].
- Angle robustness as a criterion: "HTN attractive from all angles, MTN from certain angles" (disputed) [lmo-718058].
- TRM bans Chad, Stacy, normie, -cel, mog, failo and similar terms [rd-trm-sidebar].
- Sex differences are in feature ideals, not tier numbers — women: midface ratio 1.0–1.05 (men 0.95–1.0); gonial angle 118–126° (men 112–123°); jaw/cheekbone 85–97% (men 88–100%); rounder eyes [rd-trm-*-advanced].

## 5. Structure versus presentation
- Four-part decomposition: bones, proportions, skin/colouring, harmony. One rater claims "negatives are averaged twice as much" as positives [lmo-5834]; FaceIQ implements a power mean penalising the weakest area [com-faceiq]. Status (5), untested.
- "Harmony" is never defined [lmo-3709][lmo-53854]; TRM operationalises it as thirds/symmetry/proportion, FaceIQ as 71 weighted ratios.
- Dimorphism vs harmony trade-off [lmo-54702]. "Averageness + one striking feature is ideal" [lmo-1078922] — lines up with Pallett et al. 2010.
- Halo/failo: one strong feature lifts the face; one flaw drags it down. "Appeal > PSL" [lmo-1453283][lmo-53357][lmo-1653]. SMV out of scope.
- Frauding/photo-maxxing: improving appearance through angles, light, filters or AI face swaps; TRM bans "frauded" photos [lmo-1746][lmo-408036][lmo-805428].

## 6. Feature metrics (detail in `registry/community_measurements.yaml`)
All are measurable; claimed ideals are mostly convention (4). Exceptions: ESR ideal (2) — the ≈46% optimum matches the average face; FWHR (2) only for perceived dominance and short-term attractiveness; midface ratio (2) for "average is best", (5) for "more compact is better"; facial thirds, golden-ratio ratios, bitemporal width (5); gonial angle and jaw-width ratio in women (2, weak; partly disagrees with TRM); symmetry and hairline (3).
Internal inconsistencies: TRM documents disagree on nasolabial angle (90–106° vs 90–120°; women 100–109° vs 90–100°), on female canthal tilt (5–9° vs 7–10°), and on lip ratio. FWHR's upper landmark varies (mid-brow, lower brow, eyelid) [lmo-1152]; a web tool's different definition moves the "ideal" from 1.8–2.0 to ~1.53–1.7 [lmo-6029]. ESR, IPD and eye–mouth–eye angle ignore brows and nasal bridge, which change perceived spacing [lmo-90416]. Profile angles need a true profile photo.

## 7. Community photography conventions
Front view mandatory, ¾ and profile recommended, video best; rear camera at eye level from ≥2 ft (TRM) or 6–8 ft (looksmax.org), no zoom, crop afterwards. Not allowed: filters, beauty/portrait smoothing, B&W, extreme angles, mirror selfies, looking down at the phone, hats/sunglasses, cropped forehead; neutral expression preferred. Reported effects: front camera makes the face slimmer and nose bigger [lmo-4766]; FWHR 1.6–1.8 close up vs ~2.0 further away [lmo-53946]; maxilla looks recessed in some photos only [lmo-6963]; large rating swings between deliberately bad and optimised selfies [lmo-408036]; a minority says lens distortion is over-blamed [lmo-879935]. Optics research confirms close-up nose enlargement [a-ward-2018]; T6 owns quantification.

## 8. Debates and criticisms
Inside the community (strongest versions): PSL reflects male raters' consensus, not women's preferences — "large sample of anonymous women" proposed instead [lmo-6692][lmo-5678][lmo-171][lmo-6216]; golden-ratio skepticism [iw-golden][lmo-259054]; "compact midface is a meme", "hunter eyes are a meme" [lmo-259324][lmo-105385][lmo-6065]; ratios vs perception [lmo-90416]; "fix failos first" — skin, body fat, hair before surgery [lmo-5834]; "what's the point of measuring it if you can't change it" [lmo-292]; fatalism and distress [iw-itsover][lmo-3574]; scale chaos and parody [lmo-6608][lmo-105576]; "mewing or puberty" skepticism [lmo-1926].
Outside: PSL as pseudoscientific rebranding of incel misogyny and scientific racism [a-solea-2025]; "bro-pedagogy" combining medical vocabulary with rejection of mainstream science [a-sousbois-2025]; paediatric concern about adolescents in face-rating communities [a-mekhail-2026]; self-enhancement bias [a-greitemeyer-2020].

## 9. Recommendation safety triage
- **Low-risk/reasonable:** skincare; body-fat reduction via medically sound diet and exercise; haircut/styling; beard styling and brow grooming; sleep; photography technique; hair-loss medication only with a clinician.
- **Unsupported/ineffective:** mewing to change adult bone [r-aao-2024][r-mew-v-gdc-2026]; golden-ratio "maxxing"; jaw/chewing exercises to change adult bone; NoFap for looks; coloured contact lenses (cosmetic; low-to-moderate risk if non-prescription).
- **Potentially harmful:** bonesmashing incl. by minors [lmo-1103205][a-pacquelet-2024][a-grillo-2024]; DNP [lmo-924][r-ukhsa-dnp-2018]; SARMs/steroids/PEDs incl. advice to a 17-year-old [lmo-1523][lmo-302][r-fda-sarms]; MK-677, HGH, aromatase inhibitors, grey-market GLP-1, injectable peptides, "pentastack" [wp-looksmaxxing][a-mekhail-2026]; DIY fillers, fat-dissolving injections, needle-free pens [r-fda-needlefree]; starvation dieting; self-applied facepulling and DIY surgery planning [lmo-867835]; hormones for children [lmo-1103545].
Surgery is legitimate medicine but outside the app's scope; T10 finalises recommendation wording.

## 10. What the app should adopt, and what it should not
**Adopt:**
1. A percentile-anchored 1–10 display (5 = median, one point = one SD) with the percentile shown beside it, computed within sex against an explicitly defined reference population. Classic PSL only as score10 − 1.
2. Fixed bands (midpoints between the 2022 looksmax.org band centres; consistent with incels.wiki placement and between two commercial charts):

| Neutral label | Community label | score10 range | Percentile range (by construction) |
|---|---|---|---|
| Bottom band (never displayed) | sub-3 | < 3.875 | < 13.0% |
| Below average | LTN / LTB | 3.875–4.625 | 13.0–35.4% |
| Average | MTN / MTB | 4.625–5.375 | 35.4–64.6% |
| Above average | HTN / HTB | 5.375–6.25 | 64.6–89.4% |
| Very attractive | Chadlite / Stacylite | 6.25–7.25 | 89.4–98.8% |
| Exceptionally attractive | Chad / Stacy | 7.25–8.25 | 98.8–99.94% |
| Near top | Gigachad / Gigastacy | 8.25–9.25 | 99.94–99.999% |
| Theoretical maximum (never assigned) | — | ≥ 9.25 | — |

3. Uncertainty rules: report an 80% interval; P(tier) = share of the predictive distribution in each band; show the most likely tier only if P ≥ 0.6; if two adjacent tiers together reach ≥ 0.8, show a boundary label; if the 80% interval spans ≥ 3 bands, show "indeterminate — retake photos"; widen intervals for selfies, close range, pose problems and filters.
4. Neutral labels by default; community labels only in an explicitly labelled field; offensive labels never.
5. Multi-view capture following the community's own exclusion list.
6. Measure common metrics with each definition stated; present ideals as convention, noting where evidence favours averageness.
7. Phrase strengths/weaknesses around modifiable presentation factors first.

**Do not adopt:** ethnicity adjustments or race-specific ideals; golden-ratio scoring; population-percentile claims presented as facts; SMV or dating-outcome predictions; recommending mewing, bonesmashing, drugs, DIY injections or surgery; fatalistic copy or dehumanizing labels; certainty from a single selfie; profile angles from frontal photos.

**Convention statement for the app:** "The 1–10 scale, its normal-curve percentile anchors, the tier names and every tier boundary are community conventions chosen for interpretability, not scientific facts."

## 11. Open uncertainties and handoffs
- Sampling bias (Common Crawl first pages only; 2025–26 content under-represented; lookism.net/Sluthate primaries unread). No published rater-reliability data from any community. Metric definitions inconsistent (FWHR upper point, midface-ratio direction, jaw frontal angle, eye–mouth–eye angle) — T3 to confirm interpretations. Female conventions thin (r/Vindicta not mined). YouTube/TikTok not analysed.
- Name collision: Know Your Meme attributes a PSL table to an "Aesthetica Index Wiki" (and T4 found an App Store app named "Aesthetica: AI Face Analysis") — branding flag.
- Handoffs: T2 grades claims (canthal tilt, FWHR, symmetry, averageness, dimorphism); T3 landmark definitions; T6 distance/lens effects; T10 recommendation wording; validation builds the rated reference set that defines percentiles.
