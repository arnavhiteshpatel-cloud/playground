# Aesthetica knowledge base (built)

Offline encyclopedia shipped with the app. **Generated - do not edit by hand.** Rebuild after any change to the
inputs and commit the result:

```
.venv/bin/python scripts/build_knowledge.py          # writes the three JSON files below
.venv/bin/python scripts/build_knowledge.py --check  # exit 1 if knowledge/ is stale (use in CI)
```

The build fails (exit 1) and lists every unresolved citation id per article, and every unknown measurement id.
Output is byte-deterministic for identical inputs (no timestamps; stable ordering), so `--check` is reliable.

## Inputs

| Input | Articles |
|---|---|
| `research/improvement/encyclopedia/*.md` | `improvement/<slug>` (improvement & grooming topics, T10) |
| `research/encyclopedia_extra/*.md` | `extra/<slug>` (terminology & history, rating scales, research overview, anatomy & landmarks, how measurements work, photography & perspective, imperfect photos, methodological disagreements, misconceptions, limitations, privacy, evidence classes, reading the report) |
| `registry/measurements.yaml` (+ `landmark_map.yaml`, `community_measurements.yaml`) | `measurement/<measurement id>` - one generated article per measurement: definition, formula, landmarks with fidelity, photo requirements, sensitivities, expected error, published norms, community view, evidence class |
| `research/science/evidence.yaml` | `evidence/<feature family>` - graded findings per topic (re-run the build when the science team updates the register) |
| `registry/terminology.yaml` | `glossary/community-vocabulary` - display terms only; offensive / do-not-use terms are excluded |
| `docs/USER_MANUAL.md`, `docs/EXECUTIVE_SUMMARY.md`, `docs/METHODOLOGY.md` (section "0. Summary" only), `docs/PRIVACY.md`, `docs/PHOTOGRAPHIC_ROBUSTNESS.md` (list: `DOC_ARTICLES` in the builder) | `docs/<slug>` - user documents as plain articles (no front matter; title = first `#` heading; relative links reduced to their text; inline `[id]` citations must resolve). Editing one of these files makes `knowledge/` stale |
| `research/*/sources.json` | citation table |

Markdown articles start with YAML front matter: `title`, `category`, `evidence_classes` (1-5), `sources` (ids),
optional `related_measurements` (registry ids), `last_reviewed`. Inline citations are `[id]` or `[id1, id2]`.
An id may be namespaced (`science:rhodes2006`) when it exists in several source lists; internal references
(`research/science/_notes.md`, `registry/community_measurements.yaml#fwhr`) resolve when the file / entry exists.

## `index.json` (`format: "aesthetica.knowledge/1"`)

```jsonc
{
  "format": "aesthetica.knowledge/1",
  "build": {"builder": "scripts/build_knowledge.py", "builder_version": "1.0.0",
            "inputs_sha256": "...", "inputs": [{"path": "...", "sha256": "..."}],
            "n_articles": 153, "n_sources_cited": 473},
  "evidence_classes": {"1": {"code": "E1", "label": "Measurable", "description": "..."}, ...},
  "categories": [{"id": "measurement", "title": "Measurements explained", "n_articles": 94}, ...],
  "articles": [{
    "id": "measurement/canthal_tilt_deg",     // stable, unique; prefix = kind (extra|improvement|measurement|evidence|glossary)
    "slug": "canthal_tilt_deg",
    "title": "...", "category": "measurement",
    "evidence_classes": [1, 4],                // E-classes covered by the article
    "summary": "...",                          // plain text, <= ~320 chars, for list rows
    "body_markdown": "# ...",                  // CommonMark + GFM tables; citations appear as [id]
    "sources": [{"id", "citation", "url", "doi", "area", "year", "type"}],   // every id cited, fully resolved
    "related_measurements": ["canthal_tilt_deg"],   // registry ids (link to result measurements by id)
    "related_articles": ["extra/common-misconceptions", ...],   // <= 8, by shared measurements
    "keywords": [...], "source_file": "registry/measurements.yaml", "generated": true,
    "last_reviewed": "2026-12-02" | null, "word_count": 512,
    // measurement articles only: "region", "unit", "role"
  }]
}
```

App usage: list by `categories`; open `body_markdown`; render `[id]` as a citation link to the matching entry of
`sources`; from a measurement row in a result, open `measurement/<measurement id>`.

## `search_index.json` (`format: "aesthetica.knowledge.search/1"`)

A precomputed inverted index (compact JSON, ~0.5 MB):

```jsonc
{
  "format": "aesthetica.knowledge.search/1",
  "tokenizer": {"normalization": "Unicode NFKD, remove combining marks, lowercase", "split_regex": "[^a-z0-9]+",
                "min_length": 2, "keep_single_digits": true, "stopwords": ["a", "about", ...]},
  "scoring": {"model": "BM25 (precomputed per term and document)", "k1": 1.2, "b": 0.75,
              "field_weights": {"title": 4, "keywords": 3, "headings": 2, "body": 1}},
  "docs": ["evidence/adiposity", ...],          // doc index -> article id (same order as index.json articles)
  "n_terms": 5567,
  "terms": {"canthal": [[doc_index, weight], ...], ...}   // postings sorted by weight desc
}
```

Query algorithm (Swift): tokenize the query exactly as `tokenizer` says (NFKD →
drop combining marks → lowercase → split on `[^a-z0-9]+` → drop tokens shorter than 2 characters unless they are
digits → drop stopwords); for each token add the posting weights to a per-document score; for type-ahead, also
treat the last token as a prefix over the sorted term keys; rank by score. Weights already include IDF, field
weights and length normalisation.

## `sources.json` (`format: "aesthetica.sources/1"`)

All citation records (`id`, `area`, `citation`, `authors`, `year`, `title`, `venue`, `doi`, `url`, `type`,
`accessed`, `fulltext_read`) keyed by plain id and by `area:id`, plus the internal references used. Used by
`aesthetica.report` to resolve citations when the `research/` tree is not installed.

## Content rules

Articles are written in the team's own words from the project research, cite sources by id, use neutral language
(community slurs and tier insults appear only as documented history, never as labels), label every claim with an
evidence class, and treat medical topics as educational only.
