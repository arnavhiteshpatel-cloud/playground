# aesthetica.report - exports (PDF / HTML / JSON)

Owner: Report & Knowledge team. Contracts: `docs/ARCHITECTURE.md` §4 (result JSON), §5 (`export` RPC), §8.

```python
from aesthetica.report import export, export_pdf, export_html, export_json, build_model
export(analysis_dir, format="pdf"|"html"|"json", privacy=None, output_path=None, page_size="A4", photos=None) -> str
export_pdf(result, analysis_dir, privacy, output_path=None, page_size="A4"|"letter", photos=None) -> str
export_html(result, analysis_dir, privacy, output_path=None, photos=None) -> str
export_json(result, analysis_dir, privacy, output_path=None) -> str
```

* **RPC:** the server calls `aesthetica.report.export(**params)`; params `{analysis_dir, format, privacy}` plus
  optional `output_path`, `page_size`, `photos: {input_id: path}`. Returns the absolute path (string). Invalid
  requests raise `ExportError` / `PrivacyError` (ValueError subclasses) with a readable message. Unknown parameters
  are rejected (TypeError), unknown privacy keys too - a typo can never fall back to a permissive default.
* **Output:** `<analysis_dir>/exports/aesthetica_report_<id8>.<ext>` unless `output_path`; atomic write (tmp +
  rename), file mode 0600.
* **Photos:** looked up as `photos[input_id]`, then `<analysis_dir>/inputs/<input_id>.<ext>` /
  `<input_id>_*.<ext>`, then `inputs/<source_name>`; must match the analysed aspect ratio. If none is found the
  engine's `artifacts/<id>_landmarks.png` is used (already annotated), otherwise the report says the photo was not
  found. *The pipeline currently writes no copy of the original into `inputs/` - the app (or pipeline) should place
  it there, e.g. `inputs/img0.jpg`.* Photos are decoded with `aesthetica.io.load_image` so EXIF orientation matches
  the landmark coordinates.

## Privacy (`privacy.py`; applied before anything is rendered)
| key | default | false => |
|---|---|---|
| `include_photos` | true | no face imagery at all: no photos, crops, thumbnails, overlays, artefact or mesh paths |
| `include_exif` | **false** | `inputs[].exif` dropped; EXIF-derived keys dropped from quality evidence/metrics; every EXIF string value (make, model, lens, software, timestamps, file hash, ...) redacted wherever it was copied into messages |
| `include_landmarks` | true | `landmarks`, `landmark_sd`, `visibility`, mesh paths/vertex masks removed; photos shown without overlays |
| `include_source_names` | true | file names replaced by "Photo N" everywhere (also inside messages) |

Always: `result_path` is dropped and absolute file paths anywhere in the result (e.g. in error messages) are shortened to file names; images are re-encoded from pixels (no EXIF/ICC/XMP/thumbnail);
the HTML loads no external resources (CSP `default-src 'none'`); PDF metadata carries no personal data.

## Report content (PDF and HTML render the same `build_model()` output)
Cover/overview (status banner; score with interval & confidence **or** "Score withheld" + reason; framework tier
with probabilities; convention statement; input-quality and per-region reliability chips; strengths; top
improvements; main photo issues; thumbnails) · photos with vector landmark overlays and per-region crops with
numbered measurement construction lines (from registry `compute_params`) · input quality per photo (pose ± SD,
distance & focal length with intervals, perspective strength, expression; per issue: evidence, affected regions /
measurement types / count of reported values, correction performed, remaining uncertainty, impact, instruction -
personalised guidance if present, otherwise labelled general advice) · retake guidance · regional tables (value ±
SD, 95% interval, status, reliability chip, evidence class of the measurement and of its association, mini-chart
vs published population means from the registry or, without norms, precision vs between-face spread) ·
interactions · recommendations (priority tier, evidence class, cost, effort, maintenance, reversibility, risks,
confidence, steps) · limitations · methodology & versions (models with SHA-256, registries, stages) · provenance &
privacy · sources resolved via `sources.py` (research `sources.json`, fallback `knowledge/sources.json`;
unresolved ids are listed, never hidden). Missing sections say "Not available" with the reason; no placeholder
numbers are ever generated.

## JSON export (`aesthetica.export/1`)
`{export_schema, exported_at, generator{module, version, engine_version}, privacy{flags..., removed[], statement[]},
result_schema_version, analysis{privacy-filtered §4 result}, sources{id: citation...}, unresolved_source_ids[]}`.
No pixels; artefact file paths are removed (`analysis.artifacts` keeps its keys with empty lists).

Tests: `engine/tests/test_report.py`, `engine/tests/test_report_knowledge.py`.
