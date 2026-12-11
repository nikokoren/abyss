# Architecture and cost model

```
source registry → adapter discovery → HTTPS range bridge → FFprobe / FFmpeg
  → candidate scoring + recent-image similarity → full-resolution RGB still
  → immutable PNG + QR observation page + atomic metadata → public catalog
  → native TRMNL transform / per-device selection → native palette rendering
                  ↘ durable state / backoff / measured resource use
```

The pipeline runs once per eligible source, shared across subscribers. Recipe
settings select the delivered source rather than starting a per-device video job.
This deliberately trades a small fixed amount of preprocessing for zero user
credentials and simple static delivery. Add only a small shortlist until measured
costs justify expansion. An invalid CLI source selection falls back to the first
eligible source. An empty recipe selection cycles through all published feeds;
one selection pins a camera, and multiple selections rotate through that subset.
Native persisted state keeps one camera across layouts per refresh slot. Rotation
uses the slower native plugin/device interval (default 15 minutes); a cached
device wake does not trigger a new render. Offline cameras retain their slot.

Adapters normalize recording URL and optional start timestamp. The OOI adapter
searches up to 14 UTC days, parses only exact CAMHDA filenames on the expected
date, ignores incomplete recent recordings for an hour, and returns up to three newest
candidates for production search. Missing directory entries are tolerated. The direct adapter supports
approved HTTPS MP4 archives without a new extractor. The OOI snapshot adapter
retrieves bounded, immutable JPEGs. Live HLS, APIs requiring credentials, and other containers need new small adapters; **not** all
registry candidates are implemented adapters.

Remote data goes through inherited proxies and TLS trust. FFmpeg connects only
to a local bridge. Each upstream byte range is verified as 206 with consistent
Content-Range/length/ETag, limited to 256 KiB, cached (32 MiB max), and charged
against a default 96 MiB/video-source-search budget shared across recordings. HTTP redirects remain within the
source's HTTPS hostname allowlist. A server ignoring ranges is refused before
reading its body. A budget failure preserves the last good still, not a full-file
fallback. OS/TLS buffering and HTTP headers are not included in measured payload
bytes; monitor runner-level transfer too. Multiple concurrent range requests are
serialized upstream. The bridge serves complete requested ranges so FFmpeg does
not confuse a cache block with end-of-file.

FFmpeg seeks before decoding and limits threads/candidate count. Production
Axial search compares three recordings spread across a bounded 48-hour window,
with eight samples per recording and bounded context-family reference scoring.
It retains alternative scene winners and re-ranks them using recent scene
history and capture age. Unconfigured video sources use six coarse samples each,
then six total fine samples, offering refinement to each recording first. Each recording has a
ten-frame cap, coarse density defaults to a 60-second minimum interval, each
subprocess times out after 60 seconds, and recordings are limited to 24 hours.
The 96 MiB video source-search cap applies to all coarse/fine retrieval together.
The configuration does not promise that every GOP/codec fits the budget; partial
coverage is reported and valid candidates survive other recording failures.
See [search-and-cadence.md](search-and-cadence.md) for the hourly metadata observer.

Quality combines sharpness, contrast, exposure, clipping, regional detail and
composition. A recent 256-bit difference hash penalizes near duplicates, while
base-quality rejection avoids variety at the expense of unusable frames. Dark,
white and flat frames are rejected. Semantic vent/animal detection is not
implemented. Profiles can override acceptance and novelty weights by source.
Scoring and the image encoder use reduced working tensors, while publication
keeps the full source frame in RGB. The device receives `display_image_url` with
native attribution text beneath it; `image_url` retains the separate attributed
download with a credit band. Video
extraction has no fixed scaling filter and JPEG decoding has no draft reduction.
TRMNL's native `image-dither` flag delegates device resizing and quantization to
the host. All four published cameras set `display_tone` and also publish full-resolution grayscale
2-bit/4-bit renditions (`abyss/tone.py`). Layouts pick one per screen depth with
framework bit-depth classes. Ordered, threshold, Floyd and grayscale remain explicit CLI inspection
options, not production defaults. QR codes stay binary and do not use that flag.

Publication is content-addressed PNG and immutable QR observation page first, atomic `latest.json` second, catalog
last. Failed extraction/quality checks do not replace the last-good image.
Recording time, frame offset, capture time, extraction/processing/publication
times remain distinct. A successful job does not imply fresh footage. Non-archive
captures over 48 hours old are marked stale by default. Unknown capture timestamps
remain unknown. After three failures catalog health marks a camera unavailable,
retaining its dropdown option, rotation slot, image and actual timestamp. Exponential retries
(2–48 hours) automatically probe recovery. Successful discovery of an already
processed recording clears transient failure status. Rejected recordings are
remembered too. State retains 256 recording URLs and 24 recent hashes per source.

## GitHub suitability and verified documentation

On 2026-10-27, current files in `github/docs` were retrieved over HTTPS:

- [Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions):
  standard hosted runners for public repositories are free; private repositories
  have plan-specific quotas with billable overage. No account plan, repository
  visibility, or remaining allowance was accessible/verified here.
- [Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits):
  published site max 1 GB; soft bandwidth 100 GB/month; deployment timeout 10 min;
  custom Actions builds are exempt from the 10-builds/hour soft limit. Rate limits
  still apply and this is not a commercial SaaS hosting guarantee.
- [Pages availability](https://github.com/github/docs/blob/main/data/reusables/gated-features/pages.md):
  free plans support public repositories; private Pages requires an eligible paid
  plan. Public delivery must be independently checked for the chosen account.
- [Scheduled events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule):
  only default-branch schedules run, they can be delayed/dropped, and inactivity
  can disable schedules in public repos after 60 days.

Production: standard `ubuntu-24.04` runners, eight runs/day (every three hours
at minute 23 UTC),
20-minute job ceiling, GitHub Pages custom deployment. No paid API/model/storage
is required. A subsequent technical validation ran on GitHub-hosted Ubuntu and extracted
four real OOI frames within the byte budget; see the saved runner evidence.
Recurring Pages deployments have succeeded. Billing dashboard usage has not
been measured; monitor runner usage, transfer and retained output as cadence increases.

## Estimates — not measured live-source usage

For N video sources at eight runs/day over 30 days (production has one video
camera and three still cameras):

- Max attempted video payload at the production search cap: N × 240 × 96 MiB = **22.5 × N GiB/month**,
  plus bounded discovery pages and protocol overhead. Identical/rejected known
  recordings are skipped before video transfer. Startup races or failed runs
  may still transfer data again.
- Still-camera payload is separately capped at 48 MiB/search: up to **11.25 GiB
  per still camera/month** at 240 searches, before skips, caching and overhead.
- If a measured run takes 8 minutes: 1,920 runner-minutes/month. The 20-minute
  job ceiling is 4,800 minutes/month for the shared scheduled job, plus CI/manual
  jobs. This is not a private-plan free-tier entitlement.
- A 100 KiB output PNG at 240 new frames/month adds roughly 23.4 MiB/source/month
  of site files before retention. The public snapshot is bounded to 640 MiB,
  with protected current/session images and observation-specific QR fallbacks.
  Output branch ancestry is compacted using an exact lease; main and preferences
  retain normal history. GitHub garbage collection of old blobs may be delayed.
- That 100 KiB illustration describes the former 800 × 448 output. Full-resolution
  RGB delivery can be tens of MiB per PNG; use published `image_bytes` and actual
  update counts for delivery estimates. See [retention and sessions](retention-and-sessions.md).
- Delivery bandwidth: devices × polls/day × average response bytes. For example,
  1,000 devices × 96 refreshes/day × 100 KiB × 30 ≈ **274.7 GiB/month** before catalog
  overhead at the default 15-minute cadence. This deliberately small example is
  not a forecast for full-resolution images: actual photographs can be tens of
  MiB. Native caching may reduce transfers; measure it rather than assuming a
  cache TTL or a photo download on every device wake.

`diagnostics` captures elapsed extraction seconds, payload bytes, requests,
recording size, codecs, candidates and seek errors. Workflow duration also
includes runner setup, dependency installation and deployment. A budget failure
backs off; it never purchases capacity or widens limits automatically. Revisit
schedule, candidate count, frame offsets, GOP structure and hosting if real
measurements exceed the envelope. Free-tier production suitability remains a
release gate until representative real runs and account quotas are confirmed.
