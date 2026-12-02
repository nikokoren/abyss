# Compare vent framing before changing production

The current selector samples six evenly spaced moments per recording, then
spends six additional seeks across three promising neighborhoods. A textured
close-up can win repeatedly; the quality score and ResNet18 preference model
do not explicitly identify full vent structures or camera zoom.

This experiment compares that search against broader temporal coverage. With
three recordings and the defaults, both plan 24 seeks: current selection uses
18 coarse + 6 refinement, coverage uses 24 evenly spaced coarse seeks from
2% to 98% of each recording, including early and late camera poses that the
current midpoint samples can miss. Quality
thresholds, ranking model and novelty history remain identical. At short
durations, per-recording limits or extraction failures, actual counts can differ;
the report records them. Coverage respects the same interval and per-recording
limits and does not increase the production byte or sampling budgets.

From `/workspace/abyss`, activate the development environment and run:

```sh
python scripts/compare_framing.py --source ooi-axial \
  --output output/framing-real-01 \
  --preference-model preferences/model.json \
  --state output/state/ooi-axial.json
```

The model and state must be the current production copies for a comparison
against production ranking. Obtain them from `preference-data:model.json` and
`ocean-output:state/ooi-axial.json`, respectively. The state file is read only.
Omit both options to compare quality-only selection with no novelty history;
this does **not** reproduce a trained production ranker. A requested invalid
model fails rather than silently substituting an untrained comparison. Encoder
failures make a requested-model comparison incomplete. The optional encoder
requires the CPU dependencies from `scripts/install_vision.sh` and verified
ResNet18 weights, as in production.

Each strategy gets its own capped retrieval budget (96 MiB by default, at most
192 MiB total). Both use the same discovered recording list. This is separate
review work; it neither publishes images nor updates source state or training
labels. Choose a new output directory each run to avoid mixing evidence.

Read `comparison.json` for counts, scores, model status, completeness and byte
use. Open `index.html` to inspect attributed full-frame thumbnails, timestamps,
winners, quality rejections and up to four fingerprint-distinct acceptable
alternatives per strategy. These alternatives are for review, not production
choices. Fingerprint diversity is not a zoom estimate or a wide-shot classifier.
Review for visible vent structure, surrounding seafloor, framing variety, and
acceptable detail. A wide shot can still fail the unchanged quality gate.

Run this on several real recordings before deciding whether to adopt coverage
sampling or add explicit wide/close-up feedback. A successful fixture run only
validates comparison plumbing. No real framing improvement is established until
the corresponding footage and report have been reviewed.

For a reproducible offline smoke test:

```sh
python scripts/make_fixtures.py
python scripts/compare_framing.py --registry output/fixtures/registry.json \
  --source fixture-ocean --local-video output/fixtures/pan.mp4 \
  --interval 1 --output output/framing-fixture-01
```

Real source access requires `rawdata.oceanobservatories.org` in the environment's
network settings. A proxy policy denial is not evidence that the camera is down.
Production remains on the existing selector: this experiment does not change
the processing schedule, source registry, published recipe, or learned model.

## Real comparison — 2 December 2026

[Recorded evidence](evidence/framing-comparison-20261202.json) covers the Axial
recordings at 11:45, 12:00 and 12:15 UTC. Both strategies completed 24 seeks
with the current production preference model active. Ranked sampling used
42,763,499 video bytes; coverage used 51,938,539 bytes, both below their separate
96 MiB caps. Each extracted frame was inspected on a contact sheet.

Both winners still show dense close-up biological texture. Coverage recovered
more vent outline against dark water near camera transitions (approximately
18 seconds into the 12:15 clip and 883 seconds into the 12:00 clip). These frames
passed the quality gate but ranked below the close-ups. Neither is a complete
vent panorama. Broader sampling alone therefore did not achieve wider winner
framing. It is useful for finding review examples, but should not be deployed
as a demonstrated fix for this preference.

The attributed report and contact sheets are in `output/framing-real-01/` in
the task workspace. No owner preference labels were invented or submitted.
That first comparison does not establish whether earlier recordings contain
much wider views. Its conclusion about ranking as the main problem is superseded
by the broader survey below.

## Seven-day survey — 26 November–2 December 2026

[Survey evidence](evidence/framing-week-20261202.json) records 208 decoded frames
from 26 recordings across seven dates. Four staggered target times were used
per date, with two eligible targets on December 2; eight positions from 2% to
98% of each clip were sampled. All contact sheets were visually inspected.

The wider views are real. Twenty sampled November 26–30 clips repeatedly show
multi-view tours, including chimney clusters and vent-base/seafloor views. The
six sampled December 1–2 clips predominantly hold tighter scenes. This is not
an exhaustive search for every camera pose or a camera-control audit.

Two concrete November 30 examples:

- 03:15 UTC recording, 263.237 seconds: wider chimney cluster, quality 0.673.
- 09:15 UTC recording, 753.058 seconds: vent base/seafloor, quality 0.835.

Both exceed the existing 0.30 gate. The production ranker assigns them about
0.448 and 0.557, respectively; it may still favor a close-up, but those older
shots cannot win if they never enter the candidate pool.

The directory listings change from eight recordings per day through November
30 to 92 on December 1. Production calls `discover_many(limit=3)` with no minimum
spacing. Discovery stops as soon as three eligible clips are found. At quarter-
hour cadence this usually spans 30 minutes rather than six hours. The default
14-day lookback is a limit, not a guarantee of temporal coverage. This gives a
concrete reason the selector misses earlier wide camera tours.

The next experiment should spread recording discovery across a defined time
window while keeping explicit capture-age limits and the existing quality gate.
Preference ranking can then be assessed on a candidate pool that actually
contains wider shots. Older images must retain true capture timestamps and
stale status; they should not silently substitute for fresh views.

The initial 512 MiB allowance reached its cap at 182 decoded frames. Only the
26 missing positions were retried, with an additional 128 MiB cap. All planned
positions then completed, using 602,667,580 video bytes in total. Original failure
evidence is retained in `output/framing-week-20261202/initial-survey.json`.
The self-contained gallery, dated examples, scored survey and reproduction
scripts are in `output/framing-week-20261202/`. No preference labels were added
and production was not changed.
