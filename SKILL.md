---
name: image-data-reading
description: Extract quantitative values from academic figures—including scatter plots, line and point-line plots, error bars, and heatmaps/contour maps—and save calibrated, quality-checked CSV data. Use when source data are unavailable and values must be digitized from PDF pages or raster images, including blurred, compressed, overlapping, or partially occluded graphics.
---

# Image Data Reading

Recover the values supported by the figure, not values merely suggested by the surrounding paper. Prefer direct measurements; use constrained inference only where pixels are missing or inseparable, and label every inferred value.

## Required outputs

For each requested figure or panel, produce:

1. One tidy CSV following [references/csv-schema.md](references/csv-schema.md).
2. A QA overlay showing the plot boundary, detected samples, series assignment, and inferred segments/points in a visibly different style.
3. A short extraction note recording the source, panel, axis types and limits, extraction method, ambiguous regions, and any assumptions about error bars or color scales.

Do not describe digitized or inferred values as the authors' original raw data. A raster figure has finite resolution; even a visually exact match has extraction uncertainty.

## Workflow

### 1. Inspect the best available source

- Prefer, in order: author-supplied table/data; vector PDF/SVG; high-resolution raster; screenshot.
- For a PDF, inspect whether paths, markers, text, or embedded images can be extracted before rasterizing. Render at 300–600 dpi when rasterization is needed.
- Split multi-panel figures and retain the figure/panel identifier. Do not include captions, legends, or neighboring panels in the plot rectangle.
- Correct rotation or perspective before calibration. Upscaling or sharpening may help detection, but map all coordinates back to the original image coordinate system.

### 2. Classify the visual encoding

Choose the relevant route in [references/extraction-methods.md](references/extraction-methods.md): markers/scatter, continuous or dashed curves, point-line series, markers with error bars, or heatmap/pseudocolor/filled contour/cloud map.

Treat inset plots, broken axes, dual axes, faceting, and discontinuous colorbars as separate calibrated regions.

### 3. Calibrate before extracting

- Identify the inner plot rectangle at the data-coordinate spines, not the outside of tick labels.
- Use at least two well-separated anchors per axis; use three or more to detect crop, skew, or transcription errors.
- Determine independently whether each axis is linear, log10, natural-log, reversed, categorical, datetime, or piecewise/broken.
- For oblique/perspective images, rectify the four plot corners with a homography before axis mapping.
- Validate calibration by reprojecting at least one unused tick. A mismatch larger than 1 original-image pixel requires recalibration.

Use `scripts/digitize.py manual` for deterministic pixel-to-value conversion. See [references/configuration.md](references/configuration.md) for the calibration JSON.

### 4. Extract series separately

- Separate series using color in Lab/HSV space, marker shape, dash pattern, local direction, legend mapping, and continuity.
- Remove axes, gridlines, text, annotations, and legend samples from masks. Never treat a legend marker as a data point.
- Work in original pixels for measurement. Enhanced, denoised, or super-resolved images are guides only.
- Use `scripts/digitize.py points`, `curve`, `errorbars`, or `heatmap` when color and layout permit deterministic extraction. The script writes both CSV and an overlay.
- When automatic extraction fails, record pixel centers/endpoints manually in a CSV and run the `manual` mode. Manual review is expected for scientific figures.

### 5. Handle blur, overlap, and occlusion

Use multi-evidence reconstruction, not unconstrained guessing:

- estimate marker centers from symmetry, visible arcs, or fitted marker templates;
- deblend touching markers using expected marker size and local peak structure;
- bridge a missing curve only between two secure boundaries and only over a short gap relative to the local sampling interval;
- use repeated x positions, monotonicity, smoothness, dash periodicity, and the same series in adjacent panels as constraints only when the figure itself supports them;
- preserve multiple candidates when two reconstructions remain plausible;
- never infer hidden oscillations, extrema, error-bar caps, or heatmap values from prose alone.

Set `inferred=true`, lower `confidence`, state the constraint in `notes`, and include extraction uncertainty. If confidence is below 0.4, omit the value from the primary CSV or place it in a separate candidate CSV.

### 6. Validate quantitatively

- Reproject every CSV value onto the image and inspect the overlay at high zoom.
- Check at least 10% of values manually, with a minimum of five points per series when available.
- Verify series counts, ordering, extrema, crossings, dashed gaps, error-bar direction, colorbar direction, and log-axis behavior.
- Compare independently extracted overlapping/blurred points when stakes are high. If disagreement exceeds the uncertainty estimate, widen uncertainty or keep candidates.
- Round only at export. Keep at least one more significant digit than the image resolution supports internally.

Confidence guide: `0.90–1.00` directly visible and well calibrated; `0.70–0.89` recovered with mild blur/deblending; `0.40–0.69` constrained inference; below `0.40` unresolved.

## Error bars

Export the central value and visible lower/upper endpoints. Do not label bars as SD, SEM, CI, or a percentile unless the caption explicitly identifies them. If a cap is occluded, infer it only when the stem and the opposite cap provide a defensible constraint; otherwise leave that endpoint blank.

## Heatmaps and cloud maps

Calibrate the colorbar separately from the spatial axes. Mask text, arrows, contours, boundaries, missing-value colors, saturation, and over/under-range colors. For rasterized smooth fields, export a grid no finer than the effective image resolution. For filled contours, values inside a band are intervals unless the original continuous color field is visible. Record `z_low` and `z_high` for interval-valued bands.

## Stop conditions

Stop and explain the limitation rather than manufacturing numbers when axis limits are absent, the plot region cannot be calibrated, a required colorbar is missing, or multiple series are pixel-identical over an unresolved region. Ask for the original PDF or higher-resolution figure when it would materially improve recovery.
