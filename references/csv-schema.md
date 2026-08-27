# CSV schema

Default CSV files contain values only.

## Shared-x plots

Use one row per x position and one value column per series:

```csv
x,Control,Treatment
0,0,0
1,1.25,1.41
2,2.18,2.63
```

The first column must be `x`. Series columns follow the legend/configuration order.

## Error bars

Place error-bound columns directly after their series:

```csv
x,Control,Control_y_low,Control_y_high,Treatment,Treatment_y_low,Treatment_y_high
0,0,-0.05,0.05,0,-0.06,0.06
1,1.25,1.10,1.40,1.41,1.22,1.60
```

Use endpoint coordinates, not plus/minus magnitudes:

- `<series>_y_low`, `<series>_y_high` for vertical error bars;
- `<series>_x_low`, `<series>_x_high` for horizontal error bars.

Omit an error column when that error type is absent for the entire series.

## Heatmaps

Use only:

```csv
x,y,z
```

For discrete or interval-valued color bands, add `z_low,z_high`.

## Excluded from default CSV

Do not include series identifiers as rows, point numbers, extraction uncertainty, confidence, inference flags, notes, pixel coordinates, source paths, methods, panel identifiers, or empty placeholder columns.

The optional `--details` mode may export diagnostic fields for auditing, but it is not the normal deliverable.
