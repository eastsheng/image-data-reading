# CSV schema

Use UTF-8 CSV with one row per recovered point or heatmap cell. Keep empty fields empty rather than writing zero.

## Core columns

| Column | Meaning |
|---|---|
| `figure_id` | Figure identifier, if known |
| `panel` | Panel label or crop identifier |
| `series` | Legend/series name |
| `point_id` | Stable point/cell identifier within the series |
| `x`, `y`, `z` | Calibrated central values; `z` is mainly for heatmaps |
| `x_low`, `x_high` | Visible horizontal error-bar endpoints or categorical interval bounds |
| `y_low`, `y_high` | Visible vertical error-bar endpoints |
| `z_low`, `z_high` | Color/contour interval bounds |
| `uncertainty_x`, `uncertainty_y`, `uncertainty_z` | Estimated extraction uncertainty, in data units |
| `pixel_x`, `pixel_y` | Measured center in original-image pixels |
| `inferred` | `true` only when the value includes reconstructed/hidden pixels |
| `confidence` | Numeric score from 0 to 1 |
| `method` | `direct-marker`, `color-mask`, `ridge-track`, `errorbar-stem`, `colorbar-nearest`, or `manual-inference`, for example |
| `candidate_id` | Alternative reconstruction identifier; blank for the primary solution |
| `notes` | Concise assumption or ambiguity note |

Additional provenance columns such as `source_file`, `page`, `dpi`, `axis_scale_x`, and `axis_scale_y` are encouraged.

## Rules

- Numeric cells contain bare numbers, not units. Put units in `x_unit`, `y_unit`, and `z_unit` columns.
- Error-bar endpoints are coordinates, not plus/minus magnitudes.
- `uncertainty_*` describes digitization uncertainty, not the plotted scientific error bars.
- Preserve source ordering where meaningful. Curves should normally be sorted by `series`, then `x`.
- Categorical axes may use an `x_label` or `y_label` column while retaining a numeric index for reproducibility.
- For a heatmap, include `row`, `column`, and cell-center `pixel_x`, `pixel_y`. If a filled contour only supports a range, leave `z` empty and fill `z_low`, `z_high`.
