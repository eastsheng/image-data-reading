# CSV schema

Use UTF-8 CSV with one row per recovered point or heatmap cell. Default output is compact: columns that are empty or irrelevant to the selected plot type are omitted.

## Default columns

| Column | Meaning |
|---|---|
| `series` | Legend/series name |
| `point_id` | Stable point/cell identifier within the series |
| `x`, `y`, `z` | Calibrated central values; `z` is mainly for heatmaps |
| `x_low`, `x_high` | Visible horizontal error-bar endpoints or categorical interval bounds |
| `y_low`, `y_high` | Visible vertical error-bar endpoints |
| `z_low`, `z_high` | Color/contour interval bounds |
| `uncertainty_x`, `uncertainty_y`, `uncertainty_z` | Estimated extraction uncertainty, in data units |
| `inferred` | `true` only when the value includes reconstructed/hidden pixels |
| `confidence` | Numeric score from 0 to 1 |
| `notes` | Concise assumption or ambiguity note |

`inferred` is omitted when every row is directly visible. `notes` is omitted when no reconstruction or ambiguity needs explanation.

## Diagnostic columns

With `--details`, output also includes `figure_id`, `panel`, `pixel_x`, `pixel_y`, `method`, `candidate_id`, `source_file`, and axis-scale metadata. These are for auditing and should not clutter the default data file.

## Rules

- Numeric cells contain bare numbers, not units. Put units in `x_unit`, `y_unit`, and `z_unit` columns.
- Error-bar endpoints are coordinates, not plus/minus magnitudes.
- `uncertainty_*` describes digitization uncertainty, not the plotted scientific error bars.
- Preserve source ordering where meaningful. Curves should normally be sorted by `series`, then `x`.
- Do not omit an expected shared-grid sample solely because another series covers it. Export a constrained reconstruction with `inferred=true` and an honest uncertainty.
- Categorical axes may use an `x_label` or `y_label` column while retaining a numeric index for reproducibility.
- For a heatmap, include `row`, `column`, and cell-center `pixel_x`, `pixel_y`. If a filled contour only supports a range, leave `z` empty and fill `z_low`, `z_high`.
