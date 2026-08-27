---
name: image-data-reading
description: Extract quantitative values from academic figures—including scatter, point-line, curve, error-bar, heatmap, and contour images—and save a compact calibrated CSV. Use when data must be recovered from clear, blurred, near-color, overlapping, or partially occluded plots.
---

# Image Data Reading

Return the data and only the information needed to judge it. Do not turn the result into a long report.

## Default deliverable

Save one compact CSV per figure or panel. Include only applicable columns:

- identifiers: `series`, `point_id`;
- values: `x`, `y`, `z` and visible error/interval bounds;
- necessary quality fields: `uncertainty_*`, `inferred`, `confidence`;
- `notes` only for reconstructed or genuinely ambiguous values.

Do not include empty columns, source paths, pixel coordinates, calibration internals, or method names unless the user requests diagnostics. Generate a QA overlay for checking, but keep the user-facing response to the CSV link and a one-line warning only when inferred values exist. Use `--details` only on request.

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
5. If another series occupies the predicted location, export the hidden point with `inferred=true` and expanded uncertainty.
6. Detect a shared `(0, 0)` origin automatically when both axes start at zero and the visible top marker lies at the lower-left boundary. Prefer explicit `shared_origin: true` when the plot design is known.

Use `shared_x`, `expected_x`, and `shared_origin` for reliable reconstruction. A reconstructed point is a digitized estimate, not author-supplied raw data.

## Accuracy controls

- Measure in original-image pixels. Upscaling and denoising are detection aids only.
- Estimate marker centers from the full shape; correct clipped markers with the shared grid.
- Use the curve centerline and at least half the stroke width as pixel uncertainty.
- Bridge only short gaps bounded by visible data. Do not invent hidden extrema or oscillations.
- For error bars, export visible endpoints; do not call them SD/SEM/CI unless the caption says so.
- For heatmaps, calibrate the colorbar independently and reject colors too far from its palette.
- Reproject all results to the image. Manually check every inferred point and all close-series crossings.

Confidence guide: `0.90–1.00` direct and clear; `0.70–0.89` mild blur/deblending; `0.40–0.69` constrained reconstruction; below `0.40` unresolved and excluded from the primary CSV.

## Helper modes

Use `scripts/digitize.py` with `points`, `curve`, `errorbars`, `heatmap`, or `manual`. Automatic modes produce compact CSV by default. Run `scripts/self_test.py` after modifying the skill.

Stop rather than fabricate values when axes cannot be calibrated, a required colorbar is absent, or no visual/structural constraint supports a hidden value.
