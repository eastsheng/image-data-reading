# Digitizer configuration

The helper uses JSON so calibration and detection decisions remain auditable. Every axis requires finite, different `min` and `max` values; logarithmic limits must be positive.

## Common plot configuration

```json
{
  "figure_id": "Fig. 2",
  "panel": "b",
  "plot_bbox": [120, 55, 1040, 760],
  "x_axis": {"min": 0.0, "max": 10.0, "scale": "linear"},
  "y_axis": {"min": 0.001, "max": 100.0, "scale": "log10"},
  "series": [
    {"name": "sample A", "color": "#D62728", "tolerance": 32, "marker_diameter_px": 10},
    {"name": "sample B", "color": "#E24A33", "tolerance": 32, "marker_diameter_px": 10}
  ],
  "sampling": {
    "expected_x": [0, 2, 4, 6, 8, 10],
    "shared_x": true,
    "shared_origin": true
  },
  "reconstruction": {
    "fallback": "centerline",
    "uncertain_confidence": 0.72,
    "observed_center_weight": 0.25,
    "max_extrapolation_fraction": 0.15
  },
  "smoothing": {
    "strength": "balanced",
    "manual_kind": "auto",
    "manual_default_confidence": 0.78,
    "monotonic": "auto",
    "monotonic_correlation": 0.82,
    "points_lambda": 12,
    "curve_lambda": 1200,
    "flat_threshold_px": 2.5,
    "flat_slope_lambda": 35,
    "max_shift_px": 5
  },
  "overlay": {
    "connect_points": false
  },
  "detection": {
    "blur_px": 1.0,
    "color_margin": 6,
    "center_large_marks": true,
    "exclude_bboxes": [[820, 70, 1020, 180]],
    "minimum_output_confidence": 0.40,
    "max_marker_area_ratio": 3.0,
    "max_marker_extent_ratio": 2.4,
    "min_area_px": 8,
    "curve_step_px": 4,
    "max_gap_px": 12
  }
}
```

`plot_bbox` is `[left, top, right, bottom]` at the inner data rectangle in original-image pixels. Supported axis scales are `linear`, `log10`, and `ln`. Add `"reversed": true` when an axis runs in reverse.

Colors are RGB hex values sampled from the series. `tolerance` is approximate Euclidean distance in OpenCV Lab space. Start around 20–35 for clean images and increase cautiously for compression or antialiasing. A large tolerance can absorb axes, labels, or neighboring series.

## Preventing extra detections

- `detection.exclude_bboxes`: image-pixel rectangles `[left, top, right, bottom]` covering legends, text, watermarks, or inset graphics that must never become data.
- `series[].exclude_bboxes`: exclusions applying only to one color series.
- `series[].valid_x_range` / `valid_y_range`: calibrated data-coordinate limits where that series may exist.
- `minimum_output_confidence`: lowest confidence allowed into the CSV; default `0.40`.
- `max_marker_area_ratio`: largest per-marker component area relative to the expected circular marker area; default `3.0`.
- `max_marker_extent_ratio`: largest single component width or height relative to `marker_diameter_px`; default `2.4`.

Use exclusion boxes for known non-data graphics instead of repeatedly tightening the color tolerance until real blurred pixels disappear. For sampled plots, also provide `sampling.expected_x`; unaligned fragments can then be rejected rather than exported as extra points.

`center_large_marks` defaults to `true`. Filled large markers use the peak of their interior distance map, while hollow markers use their complete-shape centroid. Thick curve columns use the midpoint of their visible upper and lower boundaries. These centers are calculated before smoothing and axis conversion.

## Near-color series

All configured series are classified together. Each strong pixel belongs only to its nearest Lab target; `color_margin` is the required separation from the second-best target. The margin is automatically reduced when target colors themselves are close. Ambiguous pixels are used only when local curve continuity supports the assignment.

When a hexadecimal legend color does not match the rasterized curve, sample clean pixels from the actual plot:

```json
{
  "name": "sample A",
  "color": "#D62728",
  "sample_pixels": [[420, 318], [615, 270]],
  "tolerance": 28,
  "marker_diameter_px": 10
}
```

Choose sample pixels away from crossings, markers of other series, gridlines, and text.

## Hidden and covered points

`points` and `errorbars` modes recover expected samples that are covered by a foreground series. Prefer an explicit sampling grid:

```json
"sampling": {
  "expected_x": [0, 1, 2, 3, 4],
  "shared_x": true,
  "shared_origin": true,
  "recover_occluded": true,
  "one_point_per_x": true
}
```

- `expected_x`: real x values expected for every series.
- `shared_x`: series use the same x-grid. If omitted, the script enables it only when enough visible x clusters agree across series.
- `shared_origin`: use a common `(0, 0)` start. The value `"auto"` is the default and requires visible lower-left evidence.
- `recover_occluded`: reconstruct missing samples using interpolation/extrapolation and foreground-cover evidence; default `true`.
- `recover_all_missing`: also reconstruct expected positions without visible cover evidence; default `false` and should be used cautiously.
- `one_point_per_x`: snap clipped centroids to the grid and suppress line-fragment duplicates; default `true`.

Recovered rows are marked `inferred=true`, carry lower confidence, and include larger extraction uncertainty.

## Blurred-center fallback

`fallback` defaults to `centerline`. It affects inferred, ambiguous, or low-confidence samples. The visible center of a blurred marker or thick stroke is blended with the center path interpolated from trustworthy neighbors. The fallback does not assume that data rise: falling and flat paths are treated the same way, while later adaptive smoothing removes unsupported pixel-scale oscillations.

- `uncertain_confidence`: samples below this confidence are eligible; default `0.72`.
- `observed_center_weight`: weight retained from the visible blurred-feature center versus the neighboring path center; default `0.25`.
- `max_extrapolation_fraction`: maximum boundary extrapolation across the full x-range as a fraction of the y-range; default `0.15`.

## Adaptive smoothing

Smoothing defaults to `balanced` and is applied to both point centers and curve tracks. It minimizes deviation from the detected pixels together with slope and curvature penalties. High-confidence visible samples receive more weight; inferred and ambiguous samples follow the shared trend more readily. Nearly constant series are detected automatically and receive a stronger slope penalty.

- `strength`: `off`, `light`, `balanced`, or `strong`.
- `points_lambda`: curvature penalty for discrete points; default `12`.
- `curve_lambda`: curvature penalty for dense curve samples; default `1200`.
- `flat_threshold_px`: maximum fitted end-to-end pixel trend used when identifying a nearly constant series; default `2.5`.
- `flat_slope_lambda`: extra slope penalty for a nearly constant series; default `35`.
- `inferred_weight`: relative evidence weight of inferred samples; default `0.35`.
- `max_shift_px`: maximum smoothing displacement; defaults to `5` for points and `8` for curves. Clear observations use a tighter confidence-scaled limit.
- `manual_kind`: `auto`, `points`, or `curve`; `auto` treats a manual series with at least eight samples as a curve.
- `manual_default_confidence`: confidence assigned when a manual row does not provide one; default `0.78`, so manual clicks remain evidence but are not frozen.
- `monotonic`: `auto`, `increasing`, `decreasing`, or `off`. `auto` removes small reversals only when the full series has strong rank-order evidence.
- `monotonic_correlation`: minimum absolute rank correlation for automatic monotonic correction; default `0.82`.

## Manual observations

The `manual` mode accepts a CSV containing at minimum `pixel_x,pixel_y`. Optional columns are passed through, including `series`, `point_id`, `pixel_x_low`, `pixel_x_high`, `pixel_y_low`, `pixel_y_high`, `pixel_uncertainty_x`, `pixel_uncertainty_y`, `inferred`, `confidence`, `method`, and `notes`.

Manual rows are grouped by `series`, smoothed, and optionally monotonic-corrected before output. The overlay is then regenerated from the final CSV values, not from the original manual pixels.

```powershell
python scripts/digitize.py manual --config calibration.json --input observations.csv --output recovered.csv
```

## Automatic plot modes

```powershell
python scripts/digitize.py points --image figure.png --config config.json --output points.csv --overlay points-overlay.png
python scripts/digitize.py curve --image figure.png --config config.json --output curve.csv --overlay curve-overlay.png
python scripts/digitize.py errorbars --image figure.png --config config.json --output bars.csv --overlay bars-overlay.png
```

The point detector removes thin connecting lines with a marker-sized morphological opening, then estimates component centroids. Supply a realistic `marker_diameter_px`. The curve tracker samples the median masked y coordinate per x column and reports ambiguous multi-branch columns with lower confidence.

CSV output is value-only and wide by default. Shared-x plots are exported as `x,<series 1>,<series 1 errors>,<series 2>,...`. Add `--details` only when the original diagnostic long table is explicitly needed.

When `--overlay` is provided, the helper writes the CSV first and then reprojects that exact final table onto the source image. `overlay.connect_points` defaults to `false` for `points`/`errorbars`, is always enabled for `curve`, and defaults to `true` for dense `manual` traces. The final overlay includes error-bar endpoints; it is not an intermediate segmentation preview.

## Heatmap configuration

```json
{
  "figure_id": "Fig. 4",
  "panel": "a",
  "heatmap_bbox": [130, 70, 920, 720],
  "x_axis": {"min": 0, "max": 1, "scale": "linear"},
  "y_axis": {"min": -2, "max": 2, "scale": "linear"},
  "colorbar_bbox": [955, 70, 985, 720],
  "colorbar_orientation": "vertical",
  "colorbar_low_at": "bottom",
  "z_axis": {"min": 0, "max": 250, "scale": "linear"},
  "grid": {"rows": 80, "columns": 100},
  "color_tolerance": 45
}
```

For a horizontal colorbar, set `colorbar_low_at` to `left` or `right`; for a vertical colorbar, use `top` or `bottom`. The helper samples the central colorbar stripe and maps each grid cell's median Lab color to its nearest colorbar sample. Cells farther than `color_tolerance` from the palette are exported with an empty `z`, because contours, text, and annotations must not be converted into fabricated values.

## Dependency and smoke check

The scripts require Python 3 with OpenCV, NumPy, and pandas. After moving or modifying the skill, run `python scripts/self_test.py`; it creates temporary synthetic figures and checks all five extraction modes without retaining test files.
