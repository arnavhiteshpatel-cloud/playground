---
title: Privacy - what Aesthetica stores, processes and exports
category: privacy
evidence_classes: [1]
sources: [exiftool_exif_tags, apple_selfie_mirror, google_2020_retouching]
related_measurements: []
last_reviewed: 2026-12-02
---

# Privacy: what Aesthetica stores, processes and exports

Face photos are among the most sensitive personal data. Aesthetica is designed so that they never leave your Mac unless you export them yourself.

## Processing is local

- The analysis engine runs as a local process started by the app. It makes **no network connections** at runtime: models and reference data are installed once and verified by checksum.
- No photo, landmark, measurement or result is uploaded, and no third-party AI service sees your face. There is no telemetry.
- Logs contain no image data and no landmark coordinates.

## What is stored

Each analysis is kept in its own folder in the app's library on your Mac: the result file, the input photos used, annotated images, landmark geometry and any manual landmark corrections. You can delete a single analysis or everything at any time.

## Camera metadata (EXIF)

Photos often carry metadata: camera make and model, lens, focal length, software, capture date and time, and sometimes GPS location [exiftool_exif_tags]. Aesthetica reads the fields it needs to model the camera (focal length, image orientation, zoom) and to spot editing or beauty apps. **GPS coordinates, serial numbers, owner names and maker notes are never copied** into the analysis; only the fact that GPS data was present is recorded.

## What sensitive inferences are not made

- **Sex presentation** is selected by you and only chooses which reference data to compare with; it is never inferred from the photo.
- **Ethnicity** is never inferred or used for scoring.
- **Health, personality and identity** are not inferred. Aesthetica does not perform face recognition.

## Exports and their privacy controls

Exports (PDF, a single self-contained HTML file, or structured JSON) are created only when you ask. Each export has explicit controls:

| Setting | Default | When switched off |
|---|---|---|
| Include photos | on | The export contains **no face imagery at all**: no photos, crops, thumbnails, annotated images or 3D mesh references. |
| Include camera metadata (EXIF) | **off** | Device, lens, software, capture time and file hash are removed everywhere, including where they were quoted in quality messages. |
| Include landmarks | on | Landmark coordinates and all landmark overlays are removed. |
| Include file names | on | Original file names are replaced by "Photo 1", "Photo 2", ... |

Additional safeguards apply regardless of settings:

- Photos placed in an export are re-encoded from pixels, so **no original metadata** (including GPS or embedded thumbnails) can be carried along.
- Paths of files on your Mac are never written into an export.
- The HTML export loads nothing from the internet (no fonts, scripts or trackers).
- Exports list the privacy settings used and which fields were removed.

Once you share an export, it is outside Aesthetica's control; check the settings before sending a report to anyone.

## Photos from phones

Phone cameras may silently retouch faces or mirror front-camera photos [google_2020_retouching][apple_selfie_mirror]. This is an accuracy issue, not a privacy one, and is covered in *Photography and perspective*.
