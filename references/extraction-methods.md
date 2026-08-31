# Extraction methods

## Scatter and isolated markers

1. Mask the plot interior and remove known grid/axis colors.
2. Segment all series jointly. Assign a strong pixel only to its nearest Lab target when the second-best margin is sufficient; retain low-margin pixels as ambiguous candidates.
3. Remove thin line segments using an opening kernel smaller than the marker body.
4. Estimate centers from connected components, ellipse/circle fits, or template correlation.
5. For touching markers, estimate the component's marker count from area and local distance-transform peaks. Keep alternative centers if the split is unstable.
6. Build a shared x-grid across series. At every expected x, explicitly check for a missing marker hidden by a foreground marker or line.

For a large filled marker, use the interior distance-transform peak so a connecting line or asymmetric antialiasing does not pull the coordinate toward an edge. For a hollow marker, use the centroid or an ellipse/circle fit over the complete outline. The centroid of a clipped marker is biased; prefer a fit to the visible perimeter or symmetry completion and mark it inferred.

When a hidden point is expected at a shared x, estimate its y from neighboring points. If another series occupies that predicted location, retain the hidden point as an inferred row. At a lower-left `(0, 0)` start, use shared-origin evidence and one-sided continuity rather than dropping the covered series.

If the hidden or blurred value still cannot be separated, estimate the geometric center of the visible marker/stroke band and blend it with the path center supported by reliable neighbors. Interpolate between anchors without assuming a rising direction; use a capped local slope at an open edge. Do not overwrite clear observations or manufacture a saw-tooth pattern from ambiguous edge pixels.

## Curves and dashed lines

Track a curve as a path rather than independent pixels. A useful cost combines exclusive color ownership, local ridge strength, slope change, and curvature. Near-color ambiguous pixels must be assigned by the predicted local path, not by independent thresholds. Dashed segments should be connected using dash period and local tangent, not a global smooth curve. At crossings, preserve identity using incoming direction, dash/marker style, and continuity on both sides.

If a thick curve spans several pixels, calculate its centerline as the midpoint of the upper and lower stroke boundaries and set pixel uncertainty to at least half the stroke width. Do not use the darkest edge or a one-sided threshold boundary. For a vertical or multi-valued curve, parameterize by path length or swap axes rather than forcing one y per x.

After tracking, use a confidence-weighted smooth fit rather than exporting every pixel-scale displacement. Penalize curvature for ordinary trends and both slope and curvature for nearly constant curves. Limit displacement from clear observations and require several neighboring samples before accepting a real local feature.

## Point-line plots

Extract markers first because they represent sampled values; use the connecting line only to assign order and recover heavily obscured centers. A line midpoint is not an additional data point. If no markers are visible, treat it as a continuous curve.

Smooth marker centers jointly after ordering them. Give complete, well-separated markers high weight and clipped, blurred, merged, or reconstructed markers lower weight. A single alternating high/low marker pattern without repeated visual support is usually localization noise, not a real oscillation.

## Error bars

Locate the central marker, then search locally for a collinear stem and perpendicular caps. Separate stems from connecting lines using orientation and their relationship to the marker center. Export cap coordinates as endpoints. When bars overlap, use symmetry and repeated cap width as soft constraints, never as proof.

## Heatmaps, pseudocolor, and cloud maps

Sample the colorbar along its clean center stripe and preserve its nonlinear or discrete mapping. Match in Lab space. Use cell medians to resist text and contour pixels. Detect out-of-palette colors by their distance to the colorbar and leave those cells blank or lower confidence.

For discrete colorbars, each color represents a bin; export `z_low,z_high`. For continuous bars, estimate `z` by interpolation along the colorbar. Colors outside the calibrated palette must produce an empty `z`, not a forced nearest-color value. Colors at clipped endpoints only establish `z <= min` or `z >= max` when over/under-range behavior is shown.

## Blur and compression

Use several views: original, gently denoised, contrast-enhanced, and 2–4x resampled. Detect on enhanced views but calculate coordinates in the original reference frame. Compare estimates across views; their spread is evidence for extraction uncertainty. JPEG ringing and antialiasing create colors that should not be interpreted as extra series or levels.

## Independent checks

- Generate the QA overlay only after the final CSV exists, by mapping those exact CSV values back to pixels. A pre-edit or pre-smoothing overlay is not valid final QA.
- Inspect the final overlay at high zoom: each point must sit at the marker center, each recovered curve must follow the stroke centerline, error caps must match their visible endpoints, and a consistent offset indicates calibration—not extraction—error.
- Compare detected counts with the expected x-grid and reject isolated same-color components in legends, labels, watermarks, or inset panels.
- Check component area, width, height, compactness, and continuity before accepting color-matched pixels as markers or curves.
- axis tick reprojection;
- expected marker count and x ordering;
- reverse mapping CSV values to pixels;
- agreement between marker-based and line-based estimates at marker positions;
- agreement across color spaces or enhancement variants;
- consistency with caption-specified sample counts without using the caption to invent missing values.
