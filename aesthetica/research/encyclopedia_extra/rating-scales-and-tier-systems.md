---
title: Rating scales and tier systems - and why they are conventions
category: community
evidence_classes: [2, 3, 4, 5]
sources: [lmo-4820, lmo-53901, lmo-6692, lmo-1653, iw-decile, iw-psl-rating, lmo-566717, rd-trm-sidebar, rd-trm-faq, seo-faceanalysis-io, seo-thefaceanalysis, okc-2009, lmo-1064320, lmo-6608, lmo-803997, a-greitemeyer-2020, holzleitner2019, hehman2017, kramer2018, germine2015, kleisner2023, liang2018, lee2025, a-solea-2025]
related_measurements: [shape_typicality_distance]
last_reviewed: 2026-12-02
---

# Rating scales and tier systems - and why they are conventions

Numbers such as "a 6/10" or "PSL 5" look precise. In practice each community uses its own scale, the scales disagree with each other, and none of them has been calibrated against a defined population. This article explains the main conventions and how Aesthetica handles them.

## The main scales in circulation

| Scale | Range and anchor | Notes |
|---|---|---|
| Classic forum "PSL" | 0-8, 4 = average, one point treated as one standard deviation | Percentiles were derived by applying a normal curve to this assumption [lmo-4820][lmo-53901]. |
| Later forum 0-10 | 5 = average, SD 1 | Introduced because "8 PSL" was considered unattainable [lmo-566717]. |
| Rating subreddit | 0-10, 5 = average, moderated rating guides | Raters who rate too high or too low are warned [rd-trm-sidebar][rd-trm-faq]. |
| App and explainer charts | "PSL 1-8" with named bands | Band boundaries differ by about half a point to a full point between sites [seo-faceanalysis-io][seo-thefaceanalysis]. |
| Everyday "out of ten" | 1-10, no fixed anchor | Forum users regard it as inflated; at least three incompatible conversions to PSL circulate [lmo-6692][lmo-1653][iw-decile]. |

Even within one community, "average" has been placed anywhere between 4 and 6 [lmo-6608], and tier labels drift: a face called one tier a few years ago may be called a lower tier today [lmo-1064320].

## Why the percentiles are not findings

A percentile is a rank. Any set of ratings can be mapped onto a bell curve by construction, the way IQ scores are normed. When a guide says "PSL 6 = 97.7th percentile", that number comes from the normal curve that was assumed, not from measuring a population [lmo-4820][iw-psl-rating]. The only data set regularly quoted, a 2009 dating-site blog post, describes how one site's users rated each other, not where tier boundaries lie [okc-2009].

Self-ratings add another distortion: less attractive people tend to over-estimate their own attractiveness [a-greitemeyer-2020], and in one forum poll most users placed themselves above average [lmo-803997].

## What research says about ratings

- **Groups agree; individuals much less.** Averaged over many raters, attractiveness ratings are highly reproducible across rater sex and fairly consistent across cultures [germine2015][holzleitner2019]. A single person's ratings, however, share only about a third of their variance with that consensus; stable personal taste is roughly as large as shared taste [hehman2017][kramer2018]. A perfect predictor of the panel average therefore still disagrees substantially with any one individual.
- **Raters use scales differently.** Some raters are systematically harsher than others; in one ten-country study the spread between raters was as large as the spread between faces [kleisner2023].
- **Distributions depend on the sample and scale.** Average ratings can sit well below the scale midpoint, and distributions are not always bell-shaped [liang2018][lee2025]. Scores from different data sets are not interchangeable without calibration.

## How Aesthetica handles scores and tiers

1. **A score estimates a panel average** for an explicitly named reference population and the user-selected sex presentation (never inferred). It is shown with an interval and a confidence label, or withheld if the photo evidence is not good enough.
2. **Tiers are optional and opt-in.** If a framework is selected, the report shows the probability of each band, not just the most likely one, and uses neutral band names by default.
3. **The convention is stated every time:** the 1-10 scale, its percentile anchors, tier names and boundaries are conventions chosen for interpretability, not scientific facts.
4. **No ethnicity adjustments, no "ideal" masks, no dating-market predictions.** Academic analysis links some tier vocabulary to hostile ideologies [a-solea-2025]; the app keeps that vocabulary out of its default interface.

## Practical reading

A difference of half a point on any community scale is within the disagreement between raters and between photos of the same person. Treat a score as a rough, uncertain summary of how a defined group might react to one photo, and give more weight to the measurement-level detail and the photo-quality notes.
