#!/usr/bin/env python3
"""Small synthetic smoke test for every digitizer mode."""

from __future__ import annotations

import json
import tempfile
from argparse import Namespace
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

import digitize


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def assert_csv(path: Path, minimum_rows: int) -> pd.DataFrame:
    frame = pd.read_csv(path)
    assert len(frame) >= minimum_rows, f"{path.name}: expected at least {minimum_rows} rows, got {len(frame)}"
    assert "series" in frame.columns
    assert any(column in frame.columns for column in ("x", "y", "z"))
    assert "source_file" not in frame.columns, "default CSV must stay data-focused"
    assert "pixel_x" not in frame.columns, "pixel diagnostics require --details"
    return frame


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="image-data-reading-") as temp:
        root = Path(temp)
        chart = np.full((220, 320, 3), 255, dtype=np.uint8)
        points = [(60, 165), (130, 115), (240, 55)]
        cv2.polylines(chart, [np.array(points, np.int32)], False, (0, 0, 255), 2)
        for x, y in points:
            cv2.line(chart, (x, y - 18), (x, y + 18), (0, 0, 255), 2)
            cv2.line(chart, (x - 5, y - 18), (x + 5, y - 18), (0, 0, 255), 2)
            cv2.line(chart, (x - 5, y + 18), (x + 5, y + 18), (0, 0, 255), 2)
            cv2.circle(chart, (x, y), 6, (0, 0, 255), -1)
        chart_path = root / "chart.png"
        cv2.imwrite(str(chart_path), chart)
        chart_config = {
            "figure_id": "test", "panel": "a", "plot_bbox": [30, 20, 290, 195],
            "x_axis": {"min": 0, "max": 10, "scale": "linear"},
            "y_axis": {"min": 0, "max": 100, "scale": "linear"},
            "series": [{"name": "red", "color": "#FF0000", "tolerance": 35, "marker_diameter_px": 12}],
            "detection": {"min_area_px": 8, "curve_step_px": 5, "max_gap_px": 15},
        }
        chart_config_path = root / "chart.json"
        write_json(chart_config_path, chart_config)

        points_csv = root / "points.csv"
        digitize.run_points(Namespace(config=str(chart_config_path), image=str(chart_path), output=str(points_csv), overlay=str(root / "points-overlay.png")))
        assert_csv(points_csv, 3)

        curve_csv = root / "curve.csv"
        digitize.run_curve(Namespace(config=str(chart_config_path), image=str(chart_path), output=str(curve_csv), overlay=str(root / "curve-overlay.png")))
        assert_csv(curve_csv, 10)

        bars_csv = root / "bars.csv"
        digitize.run_points(Namespace(config=str(chart_config_path), image=str(chart_path), output=str(bars_csv), overlay=str(root / "bars-overlay.png")), True)
        bars = assert_csv(bars_csv, 3)
        assert bars["y_low"].notna().sum() >= 3

        observations = pd.DataFrame({"series": ["red"], "pixel_x": [130], "pixel_y": [115], "pixel_uncertainty_x": [1.0], "pixel_uncertainty_y": [1.0]})
        observations_path = root / "observations.csv"
        observations.to_csv(observations_path, index=False)
        manual_csv = root / "manual.csv"
        digitize.run_manual(Namespace(config=str(chart_config_path), input=str(observations_path), output=str(manual_csv), image=str(chart_path), overlay=str(root / "manual-overlay.png")))
        assert_csv(manual_csv, 1)

        # Regression: two close colors, close curves, and a fully covered point
        # at the shared (0, 0) origin. Both series must retain five samples.
        overlap = np.full((220, 320, 3), 255, dtype=np.uint8)
        x_pixels = [30, 90, 150, 210, 270]
        first_y = [195, 160, 125, 90, 55]
        second_y = [195, 154, 117, 80, 43]
        first_color = (51, 74, 226)   # #E24A33
        second_color = (69, 87, 232)  # #E85745
        cv2.polylines(overlap, [np.array(list(zip(x_pixels, first_y)), np.int32)], False, first_color, 2)
        for x, y in zip(x_pixels, first_y):
            cv2.circle(overlap, (x, y), 5, first_color, -1)
        cv2.polylines(overlap, [np.array(list(zip(x_pixels, second_y)), np.int32)], False, second_color, 2)
        for x, y in zip(x_pixels, second_y):
            cv2.circle(overlap, (x, y), 5, second_color, -1)
        overlap_path = root / "near-color-overlap.png"
        cv2.imwrite(str(overlap_path), overlap)
        overlap_config = {
            "plot_bbox": [30, 20, 270, 195],
            "x_axis": {"min": 0, "max": 4, "scale": "linear"},
            "y_axis": {"min": 0, "max": 4, "scale": "linear"},
            "series": [
                {"name": "A", "color": "#E24A33", "tolerance": 30, "marker_diameter_px": 10},
                {"name": "B", "color": "#E85745", "tolerance": 30, "marker_diameter_px": 10},
            ],
            "sampling": {"expected_x": [0, 1, 2, 3, 4], "shared_x": True, "shared_origin": True},
            "detection": {"color_margin": 5, "min_area_px": 6, "remove_connecting_lines": True},
        }
        overlap_config_path = root / "near-color-overlap.json"
        write_json(overlap_config_path, overlap_config)
        overlap_csv = root / "near-color-overlap.csv"
        digitize.run_points(Namespace(config=str(overlap_config_path), image=str(overlap_path), output=str(overlap_csv), overlay=str(root / "near-color-overlap-overlay.png")))
        overlap_frame = assert_csv(overlap_csv, 10)
        counts = overlap_frame.groupby("series").size().to_dict()
        assert counts == {"A": 5, "B": 5}, f"unexpected recovered counts: {counts}\n{overlap_frame[['series', 'point_id', 'x', 'y', 'inferred']].to_string(index=False)}"
        origin = overlap_frame[np.isclose(overlap_frame["x"], 0.0, atol=0.08)]
        assert set(origin["series"]) == {"A", "B"}
        assert origin["inferred"].astype(str).str.lower().isin({"true", "1"}).any()
        x_one = overlap_frame[np.isclose(overlap_frame["x"], 1.0, atol=0.08)].set_index("series")
        assert x_one.loc["B", "y"] > x_one.loc["A", "y"], "near-color series were swapped"

        auto_config = dict(overlap_config)
        auto_config.pop("sampling")
        auto_config_path = root / "near-color-auto.json"
        write_json(auto_config_path, auto_config)
        auto_csv = root / "near-color-auto.csv"
        digitize.run_points(Namespace(config=str(auto_config_path), image=str(overlap_path), output=str(auto_csv), overlay=str(root / "near-color-auto-overlay.png")))
        auto_frame = assert_csv(auto_csv, 10)
        auto_counts = auto_frame.groupby("series").size().to_dict()
        assert auto_counts == {"A": 5, "B": 5}, f"automatic counts: {auto_counts}\n{auto_frame[['series', 'x', 'y', 'inferred']].to_string(index=False)}"
        auto_origin = auto_frame[np.isclose(auto_frame["x"], 0.0, atol=0.08)]
        assert set(auto_origin["series"]) == {"A", "B"}, "automatic shared-origin recovery failed"

        overlap_curve_csv = root / "near-color-curve.csv"
        digitize.run_curve(Namespace(config=str(overlap_config_path), image=str(overlap_path), output=str(overlap_curve_csv), overlay=str(root / "near-color-curve-overlay.png")))
        overlap_curve = assert_csv(overlap_curve_csv, 20)
        near_two = overlap_curve[np.isclose(overlap_curve["x"], 2.0, atol=0.12)].groupby("series")["y"].median()
        assert set(near_two.index) == {"A", "B"}
        assert near_two["B"] > near_two["A"], "near-color curve continuity swapped series identity"

        heatmap = np.full((220, 320, 3), 255, dtype=np.uint8)
        for y in range(20, 181):
            for x in range(30, 231):
                fraction = (x - 30) / 200
                heatmap[y, x] = (int(255 * (1 - fraction)), 40, int(255 * fraction))
            fraction = 1 - (y - 20) / 160
            heatmap[y, 260:281] = (int(255 * (1 - fraction)), 40, int(255 * fraction))
        heatmap_path = root / "heatmap.png"
        cv2.imwrite(str(heatmap_path), heatmap)
        heat_config = {
            "figure_id": "test", "panel": "b", "heatmap_bbox": [30, 20, 230, 180],
            "x_axis": {"min": 0, "max": 1, "scale": "linear"},
            "y_axis": {"min": -1, "max": 1, "scale": "linear"},
            "colorbar_bbox": [260, 20, 280, 180], "colorbar_orientation": "vertical",
            "colorbar_low_at": "bottom", "z_axis": {"min": 0, "max": 10, "scale": "linear"},
            "grid": {"rows": 8, "columns": 10}, "color_tolerance": 40,
        }
        heat_config_path = root / "heatmap.json"
        write_json(heat_config_path, heat_config)
        heat_csv = root / "heat.csv"
        digitize.run_heatmap(Namespace(config=str(heat_config_path), image=str(heatmap_path), output=str(heat_csv), overlay=str(root / "heat-overlay.png")))
        assert_csv(heat_csv, 80)

    print("All image-data-reading smoke tests passed")


if __name__ == "__main__":
    main()
