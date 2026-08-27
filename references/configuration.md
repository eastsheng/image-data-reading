# Digitizer configuration

The helper uses JSON so calibration and detection decisions remain auditable.

## Common plot configuration

```json
{
  "figure_id": "Fig. 2",
  "panel": "b",
  "plot_bbox": [120, 55, 1040, 760],
  "x_axis": {"min": 0.0, "max": 10.0, "scale": "linear"},
  "y_axis": {"min": 0.001, "max": 100.0, "scale": "log10"},
  "series": [
    {"name": "sample A", "color": "#D62728", "tolerance": 32, "marker_diameter_px": 10}
  ],
  "detection": {"blur_px": 1.0, "min_area_px": 8, "curve_step_px": 4, "max_gap_px": 12}
}
```

`plot_bbox` is `[left, top, right, bottom]` at the inner data rectangle in original-image pixels. Supported axis scales are `linear`, `log10`, and `ln`. Add `"reversed": true` when an axis runs in reverse.

Colors are RGB hex values sampled from the series. `tolerance` is approximate Euclidean distance in OpenCV Lab space. Start around 20–35 for clean images and increase cautiously for compression or antialiasing. A large tolerance can absorb axes, labels, or neighboring series.

## Manual observations

The `manual` mode accepts a CSV containing at minimum `pixel_x,pixel_y`. Optional columns are passed through, including `series`, `point_id`, `pixel_x_low`, `pixel_x_high`, `pixel_y_low`, `pixel_y_high`, `pixel_uncertainty_x`, `pixel_uncertainty_y`, `inferred`, `confidence`, `method`, and `notes`.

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

For a horizontal colorbar, set `colorbar_low_at` to `left` or `right`; for a vertical colorbar, use `top` or `bottom`. The helper samples the central colorbar stripe and maps each grid cell's median Lab color to its nearest colorbar sample. Inspect the overlay and confidence values because contours, text, and clipping can corrupt nearest-color matching.

## Dependency and smoke check

The scripts require Python 3 with OpenCV, NumPy, and pandas. After moving or modifying the skill, run `python scripts/self_test.py`; it creates temporary synthetic figures and checks all five extraction modes without retaining test files.
