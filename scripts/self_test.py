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


def assert_csv(path: Path, minimum_rows: int, expected_columns: list[str]) -> pd.DataFrame:
    frame = pd.read_csv(path)
    assert len(frame) >= minimum_rows, f"{path.name}: expected at least {minimum_rows} rows, got {len(frame)}"
    assert list(frame.columns) == expected_columns, f"{path.name}: unexpected columns {list(frame.columns)}"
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

        # Large markers and thick strokes must be digitized at their centers.
        large_marker = np.zeros((90, 120), dtype=np.uint8)
        cv2.circle(large_marker, (45, 42), 20, 1, -1)
        cv2.line(large_marker, (45, 42), (105, 42), 1, 3)
        marker_pixels = np.argwhere(large_marker > 0)
        center_x, center_y = digitize.component_geometric_center(large_marker, marker_pixels, 40)
        assert abs(center_x - 45) <= 1.0 and abs(center_y - 42) <= 1.0, (center_x, center_y)
        assert digitize.stroke_center_y(np.arange(86, 105)) == 95.0

        points_csv = root / "points.csv"
        digitize.run_points(Namespace(config=str(chart_config_path), image=str(chart_path), output=str(points_csv), overlay=str(root / "points-overlay.png")))
        assert_csv(points_csv, 3, ["x", "red"])

        curve_csv = root / "curve.csv"
        digitize.run_curve(Namespace(config=str(chart_config_path), image=str(chart_path), output=str(curve_csv), overlay=str(root / "curve-overlay.png")))
        assert_csv(curve_csv, 10, ["x", "red"])

        bars_csv = root / "bars.csv"
        digitize.run_points(Namespace(config=str(chart_config_path), image=str(chart_path), output=str(bars_csv), overlay=str(root / "bars-overlay.png")), True)
        bars = assert_csv(bars_csv, 3, ["x", "red", "red_y_low", "red_y_high"])
        assert bars["red_y_low"].notna().sum() >= 3

        observations = pd.DataFrame({"series": ["red"], "pixel_x": [130], "pixel_y": [115], "pixel_uncertainty_x": [1.0], "pixel_uncertainty_y": [1.0]})
        observations_path = root / "observations.csv"
        observations.to_csv(observations_path, index=False)
        manual_csv = root / "manual.csv"
        digitize.run_manual(Namespace(config=str(chart_config_path), input=str(observations_path), output=str(manual_csv), image=str(chart_path), overlay=str(root / "manual-overlay.png")))
        assert_csv(manual_csv, 1, ["x", "red"])

        detailed_csv = root / "manual-details.csv"
        digitize.run_manual(Namespace(config=str(chart_config_path), input=str(observations_path), output=str(detailed_csv), image=str(chart_path), overlay=None, details=True))
        detailed = pd.read_csv(detailed_csv)
        assert set(digitize.OUTPUT_COLUMNS).issubset(detailed.columns)

        # Manual curve pixels must be smoothed before CSV output, and the QA
        # overlay must be rendered from those final values.
        manual_curve = pd.DataFrame({
            "series": ["red"] * 10,
            "pixel_x": [40 + 22 * index for index in range(10)],
            "pixel_y": [175, 164, 167, 151, 154, 137, 139, 122, 124, 108],
        })
        manual_curve_path = root / "manual-curve-input.csv"
        manual_curve.to_csv(manual_curve_path, index=False)
        manual_curve_csv = root / "manual-curve.csv"
        manual_curve_overlay = root / "manual-curve-overlay.png"
        blank_path = root / "blank.png"
        cv2.imwrite(str(blank_path), np.full_like(chart, 255))
        digitize.run_manual(Namespace(config=str(chart_config_path), input=str(manual_curve_path), output=str(manual_curve_csv), image=str(blank_path), overlay=str(manual_curve_overlay)))
        final_manual = assert_csv(manual_curve_csv, 10, ["x", "red"])
        assert np.all(np.diff(final_manual["red"].to_numpy()) >= -1e-9), "manual mode retained local reversals"
        overlay_pixels = cv2.imread(str(manual_curve_overlay))
        for _, row in final_manual.iterrows():
            px = int(round(digitize.x_value_to_pixel(row["x"], (30, 20, 290, 195), chart_config)))
            py = int(round(digitize.y_value_to_pixel(row["red"], (30, 20, 290, 195), chart_config)))
            neighborhood = overlay_pixels[max(0, py - 4):py + 5, max(0, px - 4):px + 5]
            assert np.any((neighborhood[:, :, 0] < 40) & (neighborhood[:, :, 2] < 40)), "QA overlay does not match final CSV"

        # Ambiguous/covered samples follow the blurred/path center without an
        # imposed rising direction. Direct anchors remain unchanged.
        fallback_samples = [
            {"pixel_x": 30.0, "pixel_y": 180.0, "confidence": 0.95, "inferred": False, "method": "ridge-track", "uy": 1.0},
            {"pixel_x": 80.0, "pixel_y": 120.0, "confidence": 0.50, "inferred": True, "method": "gap-interpolation", "uy": 2.0},
            {"pixel_x": 130.0, "pixel_y": 165.0, "confidence": 0.45, "inferred": False, "method": "continuity-color-resolution", "uy": 2.0},
            {"pixel_x": 180.0, "pixel_y": 90.0, "confidence": 0.55, "inferred": True, "method": "occlusion-reconstruction", "uy": 2.0},
            {"pixel_x": 230.0, "pixel_y": 55.0, "confidence": 0.96, "inferred": False, "method": "ridge-track", "uy": 1.0},
        ]
        anchor_pixels = (fallback_samples[0]["pixel_y"], fallback_samples[-1]["pixel_y"])
        digitize.regularize_ambiguous_centers(fallback_samples, chart_config, (30, 20, 290, 195))
        fallback_y = [digitize.pixel_to_xy(item["pixel_x"], item["pixel_y"], (30, 20, 290, 195), chart_config)[1] for item in fallback_samples]
        assert np.all(np.diff(fallback_y) >= -1e-9), f"centerline fallback oscillated between rising anchors: {fallback_y}"
        assert fallback_samples[0]["pixel_y"] == anchor_pixels[0] and fallback_samples[-1]["pixel_y"] == anchor_pixels[1]
        assert all(item["method"] == "centerline-reconstruction" for item in fallback_samples[1:-1])

        falling_samples = [
            {"pixel_x": 30.0, "pixel_y": 45.0, "confidence": 0.95, "inferred": False, "method": "direct-marker", "pixel_uncertainty_y": 1.0},
            {"pixel_x": 90.0, "pixel_y": 150.0, "confidence": 0.45, "inferred": True, "method": "occlusion-reconstruction", "pixel_uncertainty_y": 2.0},
            {"pixel_x": 150.0, "pixel_y": 80.0, "confidence": 0.50, "inferred": True, "method": "continuity-color-resolution", "pixel_uncertainty_y": 2.0},
            {"pixel_x": 210.0, "pixel_y": 175.0, "confidence": 0.96, "inferred": False, "method": "direct-marker", "pixel_uncertainty_y": 1.0},
        ]
        digitize.regularize_ambiguous_centers(falling_samples, chart_config, (30, 20, 290, 195))
        falling_y = [digitize.pixel_to_xy(item["pixel_x"], item["pixel_y"], (30, 20, 290, 195), chart_config)[1] for item in falling_samples]
        assert np.all(np.diff(falling_y) <= 1e-9), f"center fallback incorrectly imposed a rising trend: {falling_y}"

        # Nearly constant point/curve data should be smoother than raw raster
        # localization while remaining close to the observations.
        flat_samples = [
            {"pixel_x": float(30 + 20 * index), "pixel_y": float(100 + offset), "confidence": 0.82, "inferred": False, "method": "ridge-track", "uy": 1.0}
            for index, offset in enumerate([0, 4, -3, 5, -4, 3, -2, 4, -3, 1])
        ]
        raw_flat = np.array([item["pixel_y"] for item in flat_samples])
        digitize.smooth_series_samples(flat_samples, chart_config, (30, 20, 290, 195), "curve")
        fitted_flat = np.array([item["pixel_y"] for item in flat_samples])
        assert np.std(fitted_flat) < 0.55 * np.std(raw_flat), "near-flat curve was not sufficiently smoothed"
        assert np.max(np.abs(fitted_flat - raw_flat)) <= 8.01, "smooth fit moved too far from visible evidence"

        rising_samples = [
            {"pixel_x": float(30 + 30 * index), "pixel_y": float(180 - 12 * index + (-1) ** index * 2), "confidence": 0.9, "inferred": False, "method": "marker-center", "pixel_uncertainty_y": 1.0}
            for index in range(8)
        ]
        before_span = rising_samples[0]["pixel_y"] - rising_samples[-1]["pixel_y"]
        digitize.smooth_series_samples(rising_samples, chart_config, (30, 20, 290, 195), "points")
        after_span = rising_samples[0]["pixel_y"] - rising_samples[-1]["pixel_y"]
        assert after_span > 0.8 * before_span, "genuine sustained trend was flattened"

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
        overlap_frame = assert_csv(overlap_csv, 5, ["x", "A", "B"])
        assert len(overlap_frame) == 5
        origin = overlap_frame[np.isclose(overlap_frame["x"], 0.0, atol=0.08)]
        assert len(origin) == 1 and np.isclose(origin.iloc[0]["A"], 0.0) and np.isclose(origin.iloc[0]["B"], 0.0)
        x_one = overlap_frame[np.isclose(overlap_frame["x"], 1.0, atol=0.08)].iloc[0]
        assert x_one["B"] > x_one["A"], "near-color series were swapped"

        auto_config = dict(overlap_config)
        auto_config.pop("sampling")
        auto_config_path = root / "near-color-auto.json"
        write_json(auto_config_path, auto_config)
        auto_csv = root / "near-color-auto.csv"
        digitize.run_points(Namespace(config=str(auto_config_path), image=str(overlap_path), output=str(auto_csv), overlay=str(root / "near-color-auto-overlay.png")))
        auto_frame = assert_csv(auto_csv, 5, ["x", "A", "B"])
        assert len(auto_frame) == 5, auto_frame.to_string(index=False)
        auto_origin = auto_frame[np.isclose(auto_frame["x"], 0.0, atol=0.08)]
        assert len(auto_origin) == 1 and auto_origin[["A", "B"]].notna().all(axis=None), "automatic shared-origin recovery failed"

        overlap_curve_csv = root / "near-color-curve.csv"
        digitize.run_curve(Namespace(config=str(overlap_config_path), image=str(overlap_path), output=str(overlap_curve_csv), overlay=str(root / "near-color-curve-overlay.png")))
        overlap_curve = assert_csv(overlap_curve_csv, 20, ["x", "A", "B"])
        near_two = overlap_curve[np.isclose(overlap_curve["x"], 2.0, atol=0.12)]
        assert len(near_two) > 0
        assert near_two["B"].median() > near_two["A"].median(), "near-color curve continuity swapped series identity"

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
        assert_csv(heat_csv, 80, ["x", "y", "z"])

    print("All image-data-reading smoke tests passed")


if __name__ == "__main__":
    main()
