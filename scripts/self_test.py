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
    assert set(digitize.OUTPUT_COLUMNS).issubset(frame.columns)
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
