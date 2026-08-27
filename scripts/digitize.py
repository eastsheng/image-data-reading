#!/usr/bin/env python3
"""Calibrated extraction of points, curves, error bars, and heatmaps to CSV.

The automatic modes are intentionally conservative. Their output must be checked
against the generated overlay before it is treated as a measurement.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Iterable

import cv2
import numpy as np
import pandas as pd


OUTPUT_COLUMNS = [
    "figure_id", "panel", "series", "point_id", "row", "column",
    "x", "y", "z", "x_low", "x_high", "y_low", "y_high",
    "z_low", "z_high", "uncertainty_x", "uncertainty_y",
    "uncertainty_z", "pixel_x", "pixel_y", "inferred", "confidence",
    "method", "candidate_id", "notes", "source_file", "axis_scale_x",
    "axis_scale_y",
]


def fail(message: str) -> None:
    raise ValueError(message)


def load_json(path: str) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as handle:
        config = json.load(handle)
    if not isinstance(config, dict):
        fail("Configuration must be a JSON object")
    return config


def read_image(path: str) -> np.ndarray:
    image = cv2.imread(path, cv2.IMREAD_COLOR)
    if image is None:
        fail(f"Could not read image: {path}")
    return image


def validate_bbox(bbox: Iterable[float], image: np.ndarray | None = None) -> tuple[int, int, int, int]:
    values = list(bbox)
    if len(values) != 4:
        fail("A bounding box must contain [left, top, right, bottom]")
    left, top, right, bottom = (int(round(v)) for v in values)
    if not (left < right and top < bottom):
        fail(f"Invalid bounding box: {values}")
    if image is not None:
        height, width = image.shape[:2]
        if left < 0 or top < 0 or right > width or bottom > height:
            fail(f"Bounding box {values} exceeds image size {width}x{height}")
    return left, top, right, bottom


def axis_value(fraction: float, axis: dict[str, Any]) -> float:
    fraction = float(np.clip(fraction, 0.0, 1.0))
    if axis.get("reversed", False):
        fraction = 1.0 - fraction
    minimum = float(axis["min"])
    maximum = float(axis["max"])
    scale = str(axis.get("scale", "linear")).lower()
    if scale == "linear":
        return minimum + fraction * (maximum - minimum)
    if scale == "log10":
        if minimum <= 0 or maximum <= 0:
            fail("log10 axes require positive min and max")
        return 10.0 ** (math.log10(minimum) + fraction * (math.log10(maximum) - math.log10(minimum)))
    if scale in {"ln", "loge"}:
        if minimum <= 0 or maximum <= 0:
            fail("ln axes require positive min and max")
        return math.exp(math.log(minimum) + fraction * (math.log(maximum) - math.log(minimum)))
    fail(f"Unsupported axis scale: {scale}")


def pixel_to_xy(px: float, py: float, bbox: tuple[int, int, int, int], config: dict[str, Any]) -> tuple[float, float]:
    left, top, right, bottom = bbox
    x_fraction = (float(px) - left) / (right - left)
    y_fraction = (bottom - float(py)) / (bottom - top)
    return axis_value(x_fraction, config["x_axis"]), axis_value(y_fraction, config["y_axis"])


def pixel_uncertainty(
    px: float,
    py: float,
    ux: float,
    uy: float,
    bbox: tuple[int, int, int, int],
    config: dict[str, Any],
) -> tuple[float, float]:
    x, y = pixel_to_xy(px, py, bbox, config)
    xl, _ = pixel_to_xy(px - ux, py, bbox, config)
    xh, _ = pixel_to_xy(px + ux, py, bbox, config)
    _, yl = pixel_to_xy(px, py - uy, bbox, config)
    _, yh = pixel_to_xy(px, py + uy, bbox, config)
    return max(abs(x - xl), abs(xh - x)), max(abs(y - yl), abs(yh - y))


def base_record(config: dict[str, Any], source: str = "") -> dict[str, Any]:
    return {
        "figure_id": config.get("figure_id", ""),
        "panel": config.get("panel", ""),
        "source_file": source,
        "axis_scale_x": config.get("x_axis", {}).get("scale", "linear"),
        "axis_scale_y": config.get("y_axis", {}).get("scale", "linear"),
    }


def complete_record(record: dict[str, Any]) -> dict[str, Any]:
    result = {column: "" for column in OUTPUT_COLUMNS}
    result.update(record)
    return result


def write_csv(records: list[dict[str, Any]], output: str) -> None:
    if not records:
        fail("No values were extracted; adjust calibration/segmentation or use manual mode")
    frame = pd.DataFrame([complete_record(record) for record in records], columns=OUTPUT_COLUMNS)
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, encoding="utf-8")


def write_overlay(image: np.ndarray, path: str | None) -> None:
    if not path:
        return
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(destination), image):
        fail(f"Could not write overlay: {path}")


def hex_to_bgr(value: str) -> np.ndarray:
    text = value.strip().lstrip("#")
    if len(text) != 6:
        fail(f"Color must be #RRGGBB: {value}")
    red, green, blue = (int(text[index:index + 2], 16) for index in (0, 2, 4))
    return np.array([blue, green, red], dtype=np.uint8)


def color_mask(
    image: np.ndarray,
    bbox: tuple[int, int, int, int],
    series: dict[str, Any],
    blur_px: float,
) -> tuple[np.ndarray, np.ndarray]:
    work = image
    if blur_px > 0:
        work = cv2.GaussianBlur(image, (0, 0), blur_px)
    lab = cv2.cvtColor(work, cv2.COLOR_BGR2LAB).astype(np.float32)
    target_bgr = hex_to_bgr(str(series["color"])).reshape(1, 1, 3)
    target_lab = cv2.cvtColor(target_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)[0, 0]
    distance = np.linalg.norm(lab - target_lab, axis=2)
    mask = np.zeros(distance.shape, dtype=np.uint8)
    left, top, right, bottom = bbox
    tolerance = float(series.get("tolerance", 30.0))
    mask[top:bottom + 1, left:right + 1] = (distance[top:bottom + 1, left:right + 1] <= tolerance).astype(np.uint8) * 255
    return mask, distance


def split_component(points_yx: np.ndarray, count: int) -> list[tuple[float, float]]:
    if count <= 1 or len(points_yx) < count:
        y, x = points_yx.mean(axis=0)
        return [(float(x), float(y))]
    samples = points_yx[:, ::-1].astype(np.float32)
    cv2.setRNGSeed(23)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 60, 0.05)
    _, _, centers = cv2.kmeans(samples, count, None, criteria, 8, cv2.KMEANS_PP_CENTERS)
    return sorted([(float(x), float(y)) for x, y in centers], key=lambda pair: (pair[0], pair[1]))


def detect_point_pixels(
    image: np.ndarray,
    bbox: tuple[int, int, int, int],
    series: dict[str, Any],
    detection: dict[str, Any],
) -> tuple[list[dict[str, Any]], np.ndarray]:
    marker_diameter = float(series.get("marker_diameter_px", detection.get("marker_diameter_px", 8)))
    mask, distance = color_mask(image, bbox, series, float(detection.get("blur_px", 0.0)))
    if bool(detection.get("remove_connecting_lines", True)):
        kernel_size = max(3, int(round(marker_diameter * 0.45)) | 1)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
        cleaned = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        if np.count_nonzero(cleaned) > 0:
            mask = cleaned
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    minimum_area = float(detection.get("min_area_px", max(3.0, marker_diameter * 0.45)))
    expected_area = math.pi * (marker_diameter / 2.0) ** 2
    tolerance = float(series.get("tolerance", 30.0))
    points: list[dict[str, Any]] = []
    for label in range(1, count):
        area = float(stats[label, cv2.CC_STAT_AREA])
        if area < minimum_area:
            continue
        pixels = np.argwhere(labels == label)
        estimated_count = 1
        if bool(detection.get("split_overlaps", True)) and area > expected_area * 1.55:
            estimated_count = max(1, min(int(detection.get("max_overlap_count", 8)), int(round(area / expected_area))))
        centers = split_component(pixels, estimated_count)
        mean_distance = float(distance[labels == label].mean())
        color_score = math.exp(-mean_distance / max(tolerance, 1e-6))
        size_score = math.exp(-abs(area / max(estimated_count, 1) - expected_area) / max(expected_area, 1.0))
        for px, py in centers:
            points.append({
                "pixel_x": px,
                "pixel_y": py,
                "pixel_uncertainty_x": max(0.5, marker_diameter / 5.0),
                "pixel_uncertainty_y": max(0.5, marker_diameter / 5.0),
                "confidence": float(np.clip(0.55 + 0.3 * color_score + 0.15 * size_score, 0.0, 0.98)) * (0.8 if estimated_count > 1 else 1.0),
                "inferred": estimated_count > 1,
                "method": "deblended-marker" if estimated_count > 1 else "direct-marker",
                "notes": f"component split into {estimated_count} marker candidates" if estimated_count > 1 else "",
            })
    return sorted(points, key=lambda point: (point["pixel_x"], point["pixel_y"])), mask


def add_xy(record: dict[str, Any], px: float, py: float, bbox: tuple[int, int, int, int], config: dict[str, Any], ux: float, uy: float) -> None:
    record["pixel_x"], record["pixel_y"] = px, py
    record["x"], record["y"] = pixel_to_xy(px, py, bbox, config)
    record["uncertainty_x"], record["uncertainty_y"] = pixel_uncertainty(px, py, ux, uy, bbox, config)


def run_points(args: argparse.Namespace, errorbars: bool = False) -> None:
    config = load_json(args.config)
    image = read_image(args.image)
    bbox = validate_bbox(config["plot_bbox"], image)
    if not config.get("series"):
        fail("points/errorbars modes require a non-empty series list")
    detection = config.get("detection", {})
    overlay = image.copy()
    cv2.rectangle(overlay, (bbox[0], bbox[1]), (bbox[2], bbox[3]), (70, 200, 70), 1)
    records: list[dict[str, Any]] = []
    for series in config["series"]:
        points, mask = detect_point_pixels(image, bbox, series, detection)
        if errorbars:
            # Point cleanup intentionally removes thin stems; use the original
            # series mask when measuring the stems and caps.
            mask, _ = color_mask(image, bbox, series, float(detection.get("blur_px", 0.0)))
        marker_diameter = float(series.get("marker_diameter_px", detection.get("marker_diameter_px", 8)))
        orientation = str(series.get("errorbar_orientation", config.get("errorbar_orientation", "vertical"))).lower()
        for index, point in enumerate(points, 1):
            record = base_record(config, args.image)
            record.update({
                "series": series.get("name", "series"),
                "point_id": index,
                "inferred": bool(point["inferred"]),
                "confidence": point["confidence"],
                "method": point["method"],
                "notes": point["notes"],
            })
            px, py = float(point["pixel_x"]), float(point["pixel_y"])
            add_xy(record, px, py, bbox, config, point["pixel_uncertainty_x"], point["pixel_uncertainty_y"])
            if errorbars:
                add_errorbar_bounds(record, mask, px, py, marker_diameter, orientation, bbox, config)
            records.append(record)
            color = (0, 165, 255) if record["inferred"] else (0, 255, 0)
            cv2.circle(overlay, (int(round(px)), int(round(py))), max(3, int(marker_diameter / 2)), color, 1)
            if errorbars and record.get("y_low", "") != "":
                y_pixels = record.pop("_error_y_pixels")
                cv2.line(overlay, (int(round(px)), y_pixels[0]), (int(round(px)), y_pixels[1]), color, 1)
            if errorbars and record.get("x_low", "") != "":
                x_pixels = record.pop("_error_x_pixels")
                cv2.line(overlay, (x_pixels[0], int(round(py))), (x_pixels[1], int(round(py))), color, 1)
    write_csv(records, args.output)
    write_overlay(overlay, args.overlay)


def contiguous_run(values: np.ndarray, center: int) -> tuple[int, int] | None:
    indices = np.flatnonzero(values)
    if len(indices) == 0:
        return None
    groups = np.split(indices, np.where(np.diff(indices) > 2)[0] + 1)
    group = min(groups, key=lambda item: min(abs(item - center)))
    return int(group.min()), int(group.max())


def add_errorbar_bounds(
    record: dict[str, Any],
    mask: np.ndarray,
    px: float,
    py: float,
    marker_diameter: float,
    orientation: str,
    bbox: tuple[int, int, int, int],
    config: dict[str, Any],
) -> None:
    left, top, right, bottom = bbox
    half_stem = max(1, int(round(marker_diameter * 0.18)))
    if orientation in {"vertical", "both"}:
        x0, x1 = max(left, int(round(px)) - half_stem), min(right, int(round(px)) + half_stem)
        line = np.any(mask[top:bottom + 1, x0:x1 + 1] > 0, axis=1)
        run = contiguous_run(line, int(round(py)) - top)
        if run and run[1] - run[0] >= marker_diameter * 1.35:
            p_top, p_bottom = top + run[0], top + run[1]
            values = sorted([pixel_to_xy(px, p_top, bbox, config)[1], pixel_to_xy(px, p_bottom, bbox, config)[1]])
            record["y_low"], record["y_high"] = values
            record["_error_y_pixels"] = (p_top, p_bottom)
            record["method"] = "errorbar-stem"
    if orientation in {"horizontal", "both"}:
        y0, y1 = max(top, int(round(py)) - half_stem), min(bottom, int(round(py)) + half_stem)
        line = np.any(mask[y0:y1 + 1, left:right + 1] > 0, axis=0)
        run = contiguous_run(line, int(round(px)) - left)
        if run and run[1] - run[0] >= marker_diameter * 1.35:
            p_left, p_right = left + run[0], left + run[1]
            values = sorted([pixel_to_xy(p_left, py, bbox, config)[0], pixel_to_xy(p_right, py, bbox, config)[0]])
            record["x_low"], record["x_high"] = values
            record["_error_x_pixels"] = (p_left, p_right)
            record["method"] = "errorbar-stem"


def y_clusters(values: np.ndarray) -> list[np.ndarray]:
    if len(values) == 0:
        return []
    return list(np.split(values, np.where(np.diff(values) > 2)[0] + 1))


def run_curve(args: argparse.Namespace) -> None:
    config = load_json(args.config)
    image = read_image(args.image)
    bbox = validate_bbox(config["plot_bbox"], image)
    detection = config.get("detection", {})
    step = max(1, int(detection.get("curve_step_px", 3)))
    max_gap = max(step, int(detection.get("max_gap_px", 12)))
    overlay = image.copy()
    cv2.rectangle(overlay, (bbox[0], bbox[1]), (bbox[2], bbox[3]), (70, 200, 70), 1)
    records: list[dict[str, Any]] = []
    left, top, right, bottom = bbox
    for series in config.get("series", []):
        mask, distance = color_mask(image, bbox, series, float(detection.get("blur_px", 0.0)))
        tolerance = float(series.get("tolerance", 30.0))
        samples: list[dict[str, Any]] = []
        previous_y: float | None = None
        for px in range(left, right + 1, step):
            ys = np.flatnonzero(mask[top:bottom + 1, px] > 0) + top
            clusters = y_clusters(ys)
            if not clusters:
                continue
            if previous_y is None:
                chosen = max(clusters, key=len)
            else:
                chosen = min(clusters, key=lambda cluster: abs(float(np.median(cluster)) - previous_y))
            py = float(np.median(chosen))
            previous_y = py
            local_distance = float(np.mean(distance[chosen, px]))
            ambiguity = min(0.35, 0.12 * (len(clusters) - 1))
            confidence = float(np.clip(0.96 - ambiguity - 0.25 * local_distance / max(tolerance, 1.0), 0.4, 0.98))
            samples.append({"pixel_x": float(px), "pixel_y": py, "uy": max(0.5, (chosen.max() - chosen.min() + 1) / 2), "confidence": confidence, "inferred": False})
        expanded: list[dict[str, Any]] = []
        for index, sample in enumerate(samples):
            expanded.append(sample)
            if index + 1 >= len(samples):
                continue
            following = samples[index + 1]
            gap = following["pixel_x"] - sample["pixel_x"]
            if step * 1.5 < gap <= max_gap:
                for px in np.arange(sample["pixel_x"] + step, following["pixel_x"], step):
                    fraction = (px - sample["pixel_x"]) / gap
                    py = sample["pixel_y"] + fraction * (following["pixel_y"] - sample["pixel_y"])
                    expanded.append({"pixel_x": float(px), "pixel_y": float(py), "uy": max(sample["uy"], following["uy"], 1.5), "confidence": min(sample["confidence"], following["confidence"]) * 0.72, "inferred": True})
        expanded.sort(key=lambda sample: sample["pixel_x"])
        for index, sample in enumerate(expanded, 1):
            record = base_record(config, args.image)
            record.update({
                "series": series.get("name", "series"), "point_id": index,
                "inferred": sample["inferred"], "confidence": sample["confidence"],
                "method": "gap-interpolation" if sample["inferred"] else "ridge-track",
                "notes": "short masked gap interpolated between visible curve segments" if sample["inferred"] else "",
            })
            add_xy(record, sample["pixel_x"], sample["pixel_y"], bbox, config, step / 2, sample["uy"])
            records.append(record)
            color = (0, 165, 255) if sample["inferred"] else (0, 255, 0)
            cv2.circle(overlay, (int(round(sample["pixel_x"])), int(round(sample["pixel_y"]))), 2, color, -1)
    write_csv(records, args.output)
    write_overlay(overlay, args.overlay)


def run_manual(args: argparse.Namespace) -> None:
    config = load_json(args.config)
    frame = pd.read_csv(args.input)
    required = {"pixel_x", "pixel_y"}
    if not required.issubset(frame.columns):
        fail(f"Manual CSV must include {sorted(required)}")
    bbox = validate_bbox(config["plot_bbox"])
    image = read_image(args.image) if args.image else None
    if image is not None:
        bbox = validate_bbox(config["plot_bbox"], image)
        overlay = image.copy()
        cv2.rectangle(overlay, (bbox[0], bbox[1]), (bbox[2], bbox[3]), (70, 200, 70), 1)
    records: list[dict[str, Any]] = []
    for index, row in frame.iterrows():
        source = args.image or str(row.get("source_file", ""))
        record = base_record(config, source)
        for column in OUTPUT_COLUMNS:
            if column in frame.columns and pd.notna(row[column]):
                record[column] = row[column]
        px, py = float(row["pixel_x"]), float(row["pixel_y"])
        ux = float(row.get("pixel_uncertainty_x", 0.5))
        uy = float(row.get("pixel_uncertainty_y", 0.5))
        add_xy(record, px, py, bbox, config, ux, uy)
        record.setdefault("point_id", index + 1)
        record.setdefault("inferred", False)
        record.setdefault("confidence", 0.95 if not bool(record["inferred"]) else 0.6)
        record.setdefault("method", "manual-pixel")
        for prefix, axis_index in (("x", 0), ("y", 1)):
            low_name, high_name = f"pixel_{prefix}_low", f"pixel_{prefix}_high"
            if low_name in frame.columns and high_name in frame.columns and pd.notna(row[low_name]) and pd.notna(row[high_name]):
                if prefix == "x":
                    values = [pixel_to_xy(float(row[low_name]), py, bbox, config)[0], pixel_to_xy(float(row[high_name]), py, bbox, config)[0]]
                else:
                    values = [pixel_to_xy(px, float(row[low_name]), bbox, config)[1], pixel_to_xy(px, float(row[high_name]), bbox, config)[1]]
                record[f"{prefix}_low"], record[f"{prefix}_high"] = sorted(values)
        records.append(record)
        if image is not None:
            color = (0, 165, 255) if bool(record.get("inferred", False)) else (0, 255, 0)
            cv2.circle(overlay, (int(round(px)), int(round(py))), 4, color, 1)
    write_csv(records, args.output)
    if image is not None:
        write_overlay(overlay, args.overlay)


def median_color(block: np.ndarray) -> np.ndarray:
    return np.median(block.reshape(-1, 3), axis=0).astype(np.uint8)


def run_heatmap(args: argparse.Namespace) -> None:
    config = load_json(args.config)
    image = read_image(args.image)
    heat_bbox = validate_bbox(config["heatmap_bbox"], image)
    bar_bbox = validate_bbox(config["colorbar_bbox"], image)
    left, top, right, bottom = heat_bbox
    bleft, btop, bright, bbottom = bar_bbox
    orientation = str(config.get("colorbar_orientation", "vertical")).lower()
    low_at = str(config.get("colorbar_low_at", "bottom" if orientation == "vertical" else "left")).lower()
    if orientation == "vertical":
        inner_left = int(round(bleft + 0.35 * (bright - bleft)))
        inner_right = int(round(bleft + 0.65 * (bright - bleft)))
        palette_bgr = np.array([median_color(image[y:y + 1, inner_left:inner_right + 1]) for y in range(btop, bbottom + 1)])
        fractions = np.linspace(1.0, 0.0, len(palette_bgr)) if low_at == "bottom" else np.linspace(0.0, 1.0, len(palette_bgr))
    elif orientation == "horizontal":
        inner_top = int(round(btop + 0.35 * (bbottom - btop)))
        inner_bottom = int(round(btop + 0.65 * (bbottom - btop)))
        palette_bgr = np.array([median_color(image[inner_top:inner_bottom + 1, x:x + 1]) for x in range(bleft, bright + 1)])
        fractions = np.linspace(0.0, 1.0, len(palette_bgr)) if low_at == "left" else np.linspace(1.0, 0.0, len(palette_bgr))
    else:
        fail("colorbar_orientation must be vertical or horizontal")
    palette_lab = cv2.cvtColor(palette_bgr.reshape(-1, 1, 3), cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(float)
    grid = config.get("grid", {})
    rows = max(1, int(grid.get("rows", min(bottom - top, 100))))
    columns = max(1, int(grid.get("columns", min(right - left, 100))))
    tolerance = float(config.get("color_tolerance", 45.0))
    overlay = image.copy()
    cv2.rectangle(overlay, (left, top), (right, bottom), (70, 200, 70), 1)
    cv2.rectangle(overlay, (bleft, btop), (bright, bbottom), (255, 170, 0), 1)
    records: list[dict[str, Any]] = []
    for row_index in range(rows):
        y0 = int(round(top + row_index * (bottom - top) / rows))
        y1 = int(round(top + (row_index + 1) * (bottom - top) / rows))
        for column_index in range(columns):
            x0 = int(round(left + column_index * (right - left) / columns))
            x1 = int(round(left + (column_index + 1) * (right - left) / columns))
            cell = image[y0:max(y0 + 1, y1), x0:max(x0 + 1, x1)]
            color_bgr = median_color(cell)
            color_lab = cv2.cvtColor(color_bgr.reshape(1, 1, 3), cv2.COLOR_BGR2LAB).reshape(3).astype(float)
            distances = np.linalg.norm(palette_lab - color_lab, axis=1)
            palette_index = int(np.argmin(distances))
            distance = float(distances[palette_index])
            fraction = float(fractions[palette_index])
            px, py = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            x_fraction = (px - left) / (right - left)
            y_fraction = (bottom - py) / (bottom - top)
            x_value = axis_value(x_fraction, config["x_axis"])
            y_value = axis_value(y_fraction, config["y_axis"])
            z_value = axis_value(fraction, config["z_axis"])
            delta_fraction = 1.0 / max(len(palette_bgr) - 1, 1)
            z_neighbors = [axis_value(float(np.clip(fraction + sign * delta_fraction, 0, 1)), config["z_axis"]) for sign in (-1, 1)]
            confidence = float(np.clip(math.exp(-distance / max(tolerance, 1e-6)), 0.0, 0.99))
            record = base_record(config, args.image)
            record.update({
                "series": config.get("series_name", "heatmap"), "point_id": row_index * columns + column_index + 1,
                "row": row_index, "column": column_index, "x": x_value, "y": y_value, "z": z_value,
                "uncertainty_x": abs(axis_value(float(np.clip(x_fraction + 0.5 / columns, 0, 1)), config["x_axis"]) - x_value),
                "uncertainty_y": abs(axis_value(float(np.clip(y_fraction + 0.5 / rows, 0, 1)), config["y_axis"]) - y_value),
                "uncertainty_z": max(abs(z_value - value) for value in z_neighbors),
                "pixel_x": px, "pixel_y": py, "inferred": False, "confidence": confidence,
                "method": "colorbar-nearest", "notes": "out-of-palette or annotation color" if distance > tolerance else "",
            })
            records.append(record)
            color = (0, 0, 255) if distance > tolerance else (0, 255, 0)
            cv2.circle(overlay, (int(round(px)), int(round(py))), 1, color, -1)
    write_csv(records, args.output)
    write_overlay(overlay, args.overlay)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Digitize academic figure data into calibrated CSV values")
    subparsers = parser.add_subparsers(dest="mode", required=True)

    manual = subparsers.add_parser("manual", help="Map reviewed pixel observations to data coordinates")
    manual.add_argument("--config", required=True)
    manual.add_argument("--input", required=True)
    manual.add_argument("--output", required=True)
    manual.add_argument("--image")
    manual.add_argument("--overlay")
    manual.set_defaults(function=run_manual)

    for mode, help_text, function in (
        ("points", "Detect colored markers", run_points),
        ("curve", "Track colored curves", run_curve),
        ("errorbars", "Detect colored markers and local error-bar stems", lambda args: run_points(args, True)),
        ("heatmap", "Map heatmap cells through a visible colorbar", run_heatmap),
    ):
        command = subparsers.add_parser(mode, help=help_text)
        command.add_argument("--image", required=True)
        command.add_argument("--config", required=True)
        command.add_argument("--output", required=True)
        command.add_argument("--overlay")
        command.set_defaults(function=function)
    return parser


def main() -> int:
    try:
        args = build_parser().parse_args()
        args.function(args)
        return 0
    except (ValueError, KeyError, json.JSONDecodeError, pd.errors.ParserError) as error:
        print(f"digitize: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
