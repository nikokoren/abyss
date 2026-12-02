# Three-day selection replay — 30 November–2 December 2026

The [recorded evidence](evidence/three-day-selection-demo-20261202.json) covers
12 sequential checkpoints: six-hour intervals and a run-start endpoint at
16:18 UTC on December 2. The actual pipeline retrieved and decoded OOI footage,
carrying source state, the six-session cache and novelty history forward.
The current owner model and framing guide were frozen for all checkpoints.

Each checkpoint admitted only recordings dated at least one hour before its
simulated time and less than 48 hours old. Capture age, quality, framing-guide
identity, model identity and the 96 MiB cap were checked for every output.
Archive publication logs were unavailable: recording timestamps and a completion
buffer approximate historical eligibility. This is a retrospective test of the
current algorithm, not a reconstruction of past production decisions or a
prospective accuracy test.

## Results

- All 12 outputs visually show readable, wider chimney-group views. The plume
  obscures the left edge of one image; the chimney outline remains visible.
- Variety is weak. Most outputs show very similar compositions of the same
  chimney group. Eleven capture timestamps/image hashes are unique; one exact
  frame is selected twice at different checkpoints.
- Capture ages range from 3.06 to 45.98 hours, with a median of 24.06 hours.
  The December 2 checkpoints mostly choose approximately 45–46-hour-old footage.
- Eleven initial searches completed all 24 candidates. The first search decoded
  23 after a range-read timeout. A bounded retry decoded the missing candidate;
  its score was below the winner, so it would not change the selected image.
  The original partial-search evidence is preserved.
- Original searches decoded 287 candidates. The separate retry recovered one.
  The raw replay reports `complete: false` because an initial search was partial;
  all 12 planned checkpoints and all selected outputs were nevertheless produced.

This supports consistent wider framing within the sampled period. It does not
demonstrate varied scenes, reliably fresh images, or performance after future
camera-program changes. A quality or reference score was not used as a substitute
for visual inspection, and no owner preference labels were submitted.

## Cache correction

Planning the stateful replay exposed a correctness issue: the processed-URL
ledger can outlive a winner in the bounded six-session cache. When a time-spread
recording re-enters the selection set, a processed flag alone must not skip it.
The pipeline now re-extracts selected recordings whose compatible winner has
been evicted. The regression test covers this behavior; all 132 Python tests pass.

## Demo artifacts

`output/three-day-demo-20261202/` contains the self-contained `index.html` timeline,
`all-selections.jpg`, the complete `demo.json`, per-checkpoint state evidence,
`timeout-recheck.json`, the frozen model/guide, and archived replay code.
`summary.json` records verification and visual-review results. The gallery
displays run/capture times in Europe/Berlin time and exposes capture age.

No deployment was made for this demo. The initial incomplete checkpoint was
not silently replaced with a successful rerun.
