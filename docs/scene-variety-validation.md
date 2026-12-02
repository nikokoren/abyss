# Varied vent views — implemented and replayed

The Axial selector now recognizes three source-specific context families:
chimney overview, vent base, and plume/seafloor. It retains alternatives from
each recording, avoids recently shown scene types, and favors comparable fresher
views. The owner preference model, quality gate, 48-hour age limit, 24-frame
default allowance and 96 MiB transfer cap remain intact.

## Matched three-day replay

[Verified evidence](evidence/scene-variety-validation-20261202.json) records the
same 12 checkpoint times, owner model and archive listings as the previous
wide-only demo. Each policy starts with empty state and carries its own cache,
image novelty history and presentation history forward. Both apply the one-hour
recording-completion buffer and exclude future-dated footage.

| Result | Previous wide-only policy | Updated variety policy |
| --- | ---: | ---: |
| Chimney overview selections | 12 | 4 |
| Vent-base selections | 0 | 4 |
| Plume/seafloor selections | 0 | 4 |
| Adjacent scene-type changes | 0/11 | 11/11 |
| Unique captured frames | 11 | 12 |
| Mean capture age | 27.6 hours | 22.3 hours |
| Maximum capture age | 46.0 hours | 45.8 hours |

All 12 new outputs were visually inspected and show readable context views.
They are different views of the same vent station, not twelve different physical
sites. Every selected image passed the unchanged quality and capture-age checks.

One original candidate fetch returned HTTP 503, leaving checkpoint 3 with 23 of
24 candidates. A separate bounded retry recovered the missing candidate and
confirmed it would not replace the selected image. The raw replay preserves the
partial status; the retry was not silently substituted into the original run.
All 12 planned outputs were produced. This is a retrospective test with the
current reference guide, not a prospective guarantee for future camera programs.

## Implementation and cache behavior

- Context-family centroids are validated and checksum-identified separately from
  owner feedback. No owner preference labels were invented or submitted.
- Intrinsic ranking is retained in metadata. Capture age and recent scene-type
  penalties are recalculated when choosing both fresh and cached images.
- Up to 12 Axial session images retain alternatives across scene families, with
  distinct cache entries for different scenes from the same recording.
- A selected URL whose compatible winner has been evicted is re-extracted.
- Cached choices can rotate without new video downloads. Older or unreadable
  images are not promoted to force a scene change.

All **138 Python tests pass**, including scene rotation, freshness tie-breaking,
quality gating, missing-context fallback, multiple scenes per recording,
cached rotation, cache eviction and age limits. The retention pass preserved all
12 cached images and reduced the Axial-only replay public output to **67,820,509
bytes**, within the existing 640 MiB budget.

## Review artifacts

`output/three-day-variety-20261202/index.html` is a self-contained gallery with a
timeline and a before/after toggle at identical checkpoint times.
`all-selections.jpg` contains every new output. `summary.json`, `demo.json` and
`rechecks.json` preserve results and failure evidence. Full sampled candidate
frames and feature records were saved outside the public output for repeatable
future tuning without another full download.

The December 2 examples still use roughly 45–46-hour-old tours because the newer
sampled clips predominantly show tight views. Capture times remain explicit;
the selector does not invent fresh wide footage or bypass its 48-hour limit.
No deployment was made during this validation.
