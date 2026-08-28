---
name: image-data-reading
description: Extract quantitative values from academic figures—including scatter, point-line, curve, error-bar, heatmap, and contour images—and save a compact calibrated CSV. Use when data must be recovered from clear, blurred, near-color, overlapping, or partially occluded plots.
---

# Image Data Reading

Return the data and only the information needed to judge it. Do not turn the result into a long report.

## Local single-pass execution

For images, PDFs, and configuration files already supplied locally, use only local file/image tools and `scripts/digitize.py`.

- Do not invoke web search, browsers, MCP servers, connectors, plugins, cloud tasks, or external APIs.
- Inspect the source once, choose the appropriate extraction mode once, and perform extraction plus QA in one local workflow.
- Do not run all five modes speculatively. Run only the mode required by the figure; process multiple compatible panels in the same local session where practical.
- Reuse the loaded image and intermediate masks. Do not reopen or reconnect to the same source for each series.
- Retry at most once, and only after a concrete failure or failed QA check. Change a relevant parameter on retry; never repeat an identical call.
- If the second attempt still fails, return the best local result with a concise limitation instead of reconnecting repeatedly.
- Access the network only when the user explicitly supplies a remote source that must be downloaded or explicitly requests an online lookup. Download it once, then continue locally.

## Default deliverable

Save one value-only CSV per figure or panel.

For plots whose series share an x-axis, always use wide format:

```text
x,series_A,series_A_y_low,series_A_y_high,series_B,series_B_y_low,series_B_y_high
```

- The first column is the shared `x` value.
- Each series occupies one y-value column named from its legend label.
- If visible error bars exist, place their endpoint columns directly after that series as `<series>_y_low` and `<series>_y_high`. Add `<series>_x_low` and `<series>_x_high` only for horizontal error bars.
- Omit error columns when the plot has no corresponding errors.
- For heatmaps, save only `x,y,z`, plus `z_low,z_high` only for interval-valued color bands.

Do not put `series`, `point_id`, uncertainty, confidence, inference flags, notes, pixel coordinates, source paths, or method names in the default CSV. Keep those internally for QA and expose them only with `--details`. Generate a QA overlay for checking, but keep the user-facing response concise.

## Extraction order

1. Prefer author data, vector PDF/SVG, or a high-resolution image over a screenshot.
2. Crop each panel and calibrate the inner plot rectangle with at least two anchors per axis. Verify against an unused tick.
3. Identify axis scale and direction independently: linear, log10, ln, or reversed.
4. Classify the graphic as points, point-line, continuous curve, error bars, or heatmap.
5. Extract, reconstruct expected-but-hidden samples, reproject results, and inspect the overlay.

See [references/configuration.md](references/configuration.md) for the helper configuration and [references/extraction-methods.md](references/extraction-methods.md) for method-specific checks.

## Similar colors and nearby series

Never threshold every series independently when colors are close; that assigns the same pixel to multiple series.

- Classify strong pixels by the nearest Lab target with an adaptive second-best color margin.
- Keep low-margin pixels as ambiguous candidates, not direct measurements.
- Resolve candidates using local path direction, previous slope, marker shape, dash style, and the series on both sides.
- Sample real series colors from clean plot pixels with `sample_pixels` when legend colors differ from antialiased plot colors.
- At crossings, preserve incoming direction and identity on both sides; do not swap labels because one pixel is marginally closer in color.
- If two series are pixel-identical and no shape or continuity evidence distinguishes them, use shared-grid reconstruction or manual review instead of arbitrary color assignment.

## Covered and overlapping data

Do not silently drop a sample merely because its marker is hidden by another series.

For point and point-line plots:

1. Build the expected x-grid from explicit `sampling.expected_x` when known; otherwise cluster x positions across all visible series.
2. Check every series at every expected x position.
3. Snap clipped boundary markers to the expected grid and remove duplicate line fragments.
4. For a missing point, estimate y from bracketing points; at a boundary use conservative one-sided extrapolation.
5. If another series occupies the predicted location, reconstruct the hidden point and place its value in that series column. Retain its inference status internally for QA rather than adding metadata columns to the primary CSV.
6. Detect a shared `(0, 0)` origin automatically when both axes start at zero and the visible top marker lies at the lower-left boundary. Prefer explicit `shared_origin: true` when the plot design is known.

When blur, complete cover, or near-identical colors leave a value unresolved, apply the `slow_increase` fallback only to that uncertain interval. Interpolate monotonically between trustworthy rising anchors; at an open boundary, extrapolate with a capped small positive slope. Never create alternating rises and falls merely to follow ambiguous pixels. Preserve clear, high-confidence measurements—including clearly visible decreases—unchanged.

After point/curve recovery, fit every series with confidence-weighted adaptive smoothing. Keep the fitted path close to the observed pixels, weight clear marker centers more strongly than blurred or inferred values, and suppress isolated reversals. Detect nearly constant series from their robust slope and residual scale; smooth those more strongly so raster noise is not exported as physical variation. Apply this to both discrete points and continuous curves, while retaining genuine sustained changes supported by multiple neighboring observations.

Use `shared_x`, `expected_x`, and `shared_origin` for reliable reconstruction. A reconstructed point is a digitized estimate, not author-supplied raw data; mention this briefly outside the CSV when it occurs.

## Accuracy controls

- Measure in original-image pixels. Upscaling and denoising are detection aids only.
- Estimate marker centers from the full shape; correct clipped markers with the shared grid.
- Use the curve centerline and at least half the stroke width as pixel uncertainty.
- Prefer the smoothest path that remains consistent with the visible evidence; do not reproduce pixel-scale jitter as data.
- Bridge only short gaps bounded by visible data. For unrecognizable intervals, prefer a conservative slowly rising reconstruction and do not invent hidden extrema or oscillations.
- For error bars, export visible endpoints; do not call them SD/SEM/CI unless the caption says so.
- For heatmaps, calibrate the colorbar independently and reject colors too far from its palette.
- Reproject all results to the image. Manually check every inferred point and all close-series crossings.

Confidence guide: `0.90–1.00` direct and clear; `0.70–0.89` mild blur/deblending; `0.40–0.69` constrained reconstruction; below `0.40` unresolved and excluded from the primary CSV.

## Helper modes

Use `scripts/digitize.py` with `points`, `curve`, `errorbars`, `heatmap`, or `manual`. Automatic modes produce value-only wide CSV by default. Run `scripts/self_test.py` after modifying the skill.

Stop rather than fabricate values when axes cannot be calibrated, a required colorbar is absent, or no visual/structural constraint supports a hidden value.
