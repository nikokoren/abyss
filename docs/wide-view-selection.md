# Wider Axial vent views

Axial's archive changed from eight files per day through November 30, 2026 to
92 files on December 1. Selecting the newest three files then covered about
30 minutes instead of six hours. The [seven-day survey](evidence/framing-week-20261202.json)
found wider tours that the narrow search did not consider.

The Axial source now opts into three complementary changes:

- Discover three recordings spread across the last 48 hours, retaining the
  newest, a midpoint, and the oldest available within the window. Sparse
  archives return fewer unique clips; they do not fill slots with expired ones.
- Spend the existing 24-frame allowance on coverage: eight evenly distributed
  moments from 2% to 98% of each clip, rather than refining around close-ups.
- Add up to 0.18 to a quality-acceptable candidate's intrinsic utility based on
  source-specific context references: chimney overview, vent base, and
  plume/seafloor. Tight textures are contrasting references. Original owner
  preference scores remain intact.
- Keep each readable scene family's winner per recording, rather than losing
  all but the highest-scoring family before final selection. Axial's bounded
  session cache holds up to 12 images; other sources retain their existing limit.
- Re-rank both fresh and cached candidates using the most recently shown scenes
  and capture age. The latest scene receives a 0.22 utility penalty and the
  preceding scene a 0.10 penalty; history older than 24 hours is ignored.
  Capture age subtracts up to 0.10 utility over the 48-hour window. The intrinsic
  model/quality/reference score remains stored separately from this presentation
  decision, so cached scores do not freeze an old repetition penalty.

When readable context views are available, final choice is among those views.
If none is available, the ordinary quality-acceptable fallback remains possible.
Scene rotation is a preference, not a requirement to choose an unreadable image.
The quality gate is applied before rotation and reference similarity.

`assets/axial-framing-v1.json` contains normalized ResNet18 appearance centroids,
bounded parameters, a checksum identity and the precise reference recording
URLs, offsets and thumbnail hashes. References were visually curated by the
implementation agent for framing. They are **not owner preference labels** and
were not submitted to feedback or used to retrain the owner's model. The same
frozen, checksum-verified CPU encoder used by the preference ranker extracts
features. Context-family centroids use the same verified feature space. This is
a source-specific reference guide, not a general zoom or
scientific subject detector. Different cameras require their own validation.

Quality-rejected frames receive no framing bonus. If the encoder is unavailable,
selection falls back to the existing ranking and records `framing.status` as
`unavailable` with the error. Invalid or modified guide contents fail checksum
validation. Guide changes invalidate Axial's cached selection context; other
sources keep their existing search and cache behavior. CI prepares the CPU
encoder even when no owner model is ready. Multiple scene winners from the
same recording have distinct cache entries. Selected tours whose winners have
left the cache are re-extracted rather than silently skipped.

The 96 MiB video budget, recording/frame caps and current publication schedule
remain in place. Capture age is bounded at discovery and rechecked immediately
before choosing a winner, including cached candidates. Capture timestamps and
ordinary stale-image health behavior remain truthful. If no wide footage exists
inside the window, the selector can still use a quality-acceptable tighter view;
it does not relabel old imagery as fresh or manufacture a wide shot.

Published frame metadata records the guide identity, guide status, original
selection utility, framing similarity and applied bonus. Search diagnostics
record the actual sampled recordings and frame counts. The learned owner model
continues to contribute its existing preference utility.

Run the normal pipeline from the checkout root to exercise the configured
selection without deploying:

```sh
python -m abyss.cli run --source ooi-axial \
  --preference-model output/framing-input/model.json \
  --output output/axial-wide-validation \
  --base-url https://example.invalid/axial-wide-validation
```

Use the current production model for a production-equivalent comparison.
The local output does not update GitHub Pages or a TRMNL account. Re-running
reuses valid cached frames; a changed guide, model or search configuration
revisits affected recordings.

## Validation — 2 December 2026

[Implementation evidence](evidence/wide-selection-implementation-20261202.json)
records a real end-to-end run: three time-spread recordings, 24 decoded frames,
62,184,088 video bytes under the 96 MiB cap, and both the owner ranker and framing
guide active. The selected frame shows a wider chimney outline at
2026-11-30 15:21:25 UTC; its original capture time remains in metadata. An immediate
restart returned `unchanged` from cache.

Replaying the guide on the week's stored candidate images changed 19 of 26
within-recording winners. In the 16 November 27–30 clips, whose images were not
used as guide references, whole-chimney positions were selected in 16 clips,
compared with one before the guide. This is a narrow replay of a repeated camera
tour with visually identified framing positions, not a general framing benchmark
or an evaluation of owner preference accuracy. The reference guide can require
revision if the camera's scene or zoom program changes.

Regression coverage includes bursty and sparse discovery, strict age bounds,
the unchanged quality gate, missing-encoder fallback, guide validation and cache
invalidation, retention of selected older tours among six saved sessions, and
cached reselection without unnecessary video decoding.

The [three-day stateful demo](three-day-selection-demo.md) subsequently produced
wider views at all 12 sampled checkpoints, but exposed weak visual variety and
capture ages up to 46 hours. Its full gallery includes every output and the one
partial-search incident, rather than a curated set of successful frames.

The subsequent [scene-variety implementation and matched replay](scene-variety-validation.md)
resolves the repeated-composition issue in those checkpoints: four selections
from each of three context families, no adjacent repeated scene type, and mean
capture age reduced from 27.6 to 22.3 hours, with the original age/quality limits.
