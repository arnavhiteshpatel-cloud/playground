# T10 Improvement & Encyclopedia — progress log (for resumption)

- 2026-12-02: Started. Verified ~150 sources (Crossref DOI metadata, PubMed/OpenAlex/Semantic Scholar abstracts, organisational web pages via fetch). Verification scripts lived in the session scratchpad (not part of the deliverable).
- Cost policy: procedure prices only from fetched pages (ASPS cost pages, CareCredit/Synchrony 2026 study, Colgate). Everyday items use cost *tiers* (basis: indicative_tier), never a claimed market price.
- Pages that could not be read in-session (Cloudflare / 403 / 404) are NOT cited: opentextbc barbering textbook, AARP adult braces, ASPS statistics PDFs, OpenLibrary (books by P. Hurley, C. Jackson).
- DONE: sources.json (148 entries), registry/observation_vocabulary.yaml (120 keys; aligned note to T3 landmark_map.yaml), registry/recommendations.yaml (128 rules, 13 domains; 0 validation errors: every trigger key/value defined in the vocabulary, every source_id resolvable), encyclopedia/ (18 articles, 460-880 words each, front matter + Sources).
- BLOCKED: writing research/improvement/REPORT.md was refused by the agent harness ("subagents should return findings as text"). The full REPORT.md text was returned to the coordinator in T10's hand-back message for the coordinator to save at research/improvement/REPORT.md.
- Open items: refresh ASPS/CareCredit/Colgate prices before release (ASPS pages do not state data year); re-check BPC-157 regulatory status and outcome of the GDC mewing appeal; calibrate vocabulary cutpoints on the validation capture set.
