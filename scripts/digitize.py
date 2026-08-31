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


def as_bool(value: Any) -> bool:
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "y"}:
            return True
        if normalized in {"false", "0", "no", "n", ""}:
            return False
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return False
    return bool(value)


def finite_nonnegative(value: Any, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if np.isfinite(number) and number >= 0 else default


def optional_finite(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if np.isfinite(number) else None


def validate_axis(axis: dict[str, Any], name: str = "axis") -> None:
    if not isinstance(axis, dict) or "min" not in axis or "max" not in axis:
        fail(f"{name} requires numeric min and max")
    minimum, maximum = float(axis["min"]), float(axis["max"])
    if not np.isfinite(minimum) or not np.isfinite(maximum) or minimum == maximum:
        fail(f"{name} min and max must be finite and different")
    scale = str(axis.get("scale", "linear")).lower()
    if scale not in {"linear", "log10", "ln", "loge"}:
        fail(f"Unsupported {name} scale: {scale}")
    if scale in {"log10", "ln", "loge"} and (minimum <= 0 or maximum <= 0):
        fail(f"{name} logarithmic limits must be positive")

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
    validate_axis(axis)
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


def axis_fraction(value: float, axis: dict[str, Any]) -> float:
    validate_axis(axis)
    minimum = float(axis["min"])
    maximum = float(axis["max"])
    scale = str(axis.get("scale", "linear")).lower()
    if scale == "linear":
        fraction = (float(value) - minimum) / (maximum - minimum)
    elif scale == "log10":
        if value <= 0 or minimum <= 0 or maximum <= 0:
            fail("log10 axes require positive values, min, and max")
        fraction = (math.log10(float(value)) - math.log10(minimum)) / (math.log10(maximum) - math.log10(minimum))
    elif scale in {"ln", "loge"}:
        if value <= 0 or minimum <= 0 or maximum <= 0:
            fail("ln axes require positive values, min, and max")
        fraction = (math.log(float(value)) - math.log(minimum)) / (math.log(maximum) - math.log(minimum))
    else:
        fail(f"Unsupported axis scale: {scale}")
    return 1.0 - fraction if axis.get("reversed", False) else fraction


def x_value_to_pixel(value: float, bbox: tuple[int, int, int, int], config: dict[str, Any]) -> float:
    left, _, right, _ = bbox
    return left + axis_fraction(float(value), config["x_axis"]) * (right - left)


def y_value_to_pixel(value: float, bbox: tuple[int, int, int, int], config: dict[str, Any]) -> float:
    _, top, _, bottom = bbox
    return bottom - axis_fraction(float(value), config["y_axis"]) * (bottom - top)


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


def record_score(record: dict[str, Any]) -> tuple[int, float]:
    inferred = as_bool(record.get("inferred", False))
    try:
        confidence = float(record.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    return (0 if inferred else 1, confidence)


def core_data_frame(
    records: list[dict[str, Any]],
    config: dict[str, Any] | None = None,
    use_expected_x: bool = True,
) -> pd.DataFrame:
    """Return only plot values: a shared x column and one column per series."""
    config = config or {}
    has_z = any(record.get("row", "") not in {"", None} or record.get("column", "") not in {"", None} for record in records) or any(record.get("z", "") not in {"", None} and not pd.isna(record.get("z")) for record in records)
    if has_z:
        columns = ["x", "y", "z"]
        for name in ("z_low", "z_high"):
            if any(record.get(name, "") not in {"", None} and not pd.isna(record.get(name)) for record in records):
                columns.append(name)
        frame = pd.DataFrame([{column: record.get(column, "") for column in columns} for record in records])
        return frame.sort_values([column for column in ("y", "x") if column in frame.columns], kind="stable").reset_index(drop=True)

    series_order = [str(series.get("name", "series")) for series in config.get("series", [])]
    for record in records:
        name = str(record.get("series", "series"))
        if name not in series_order:
            series_order.append(name)
    if len(series_order) != len(set(series_order)):
        fail("Series names must be unique for wide CSV output")

    expected_x = config.get("sampling", {}).get("expected_x") if use_expected_x else None
    groups: dict[tuple[str, float], dict[str, Any]] = {}
    for record in records:
        if record.get("x", "") in {"", None} or pd.isna(record.get("x")):
            continue
        x_value = float(record["x"])
        if expected_x:
            output_x = float(min(expected_x, key=lambda value: abs(float(value) - x_value)))
            key = ("expected", output_x)
        elif record.get("pixel_x", "") not in {"", None} and not pd.isna(record.get("pixel_x")):
            key = ("pixel", round(float(record["pixel_x"]), 3))
            output_x = x_value
        else:
            key = ("value", round(x_value, 12))
            output_x = x_value
        group = groups.setdefault(key, {"x_values": [], "records": {}})
        group["x_values"].append(output_x)
        series_name = str(record.get("series", "series"))
        previous = group["records"].get(series_name)
        if previous is None or record_score(record) > record_score(previous):
            group["records"][series_name] = record

    error_fields = [
        ("y_low", "y_low"), ("y_high", "y_high"),
        ("x_low", "x_low"), ("x_high", "x_high"),
    ]
    present_errors = {
        (series_name, field): any(
            record.get("series", "series") == series_name
            and record.get(field, "") not in {"", None}
            and not pd.isna(record.get(field))
            for record in records
        )
        for series_name in series_order for field, _ in error_fields
    }
    rows: list[dict[str, Any]] = []
    for group in groups.values():
        row: dict[str, Any] = {"x": float(np.median(group["x_values"]))}
        for series_name in series_order:
            record = group["records"].get(series_name)
            row[series_name] = "" if record is None else record.get("y", "")
            for field, suffix in error_fields:
                if present_errors[(series_name, field)]:
                    row[f"{series_name}_{suffix}"] = "" if record is None else record.get(field, "")
        rows.append(row)
    columns = ["x"]
    for series_name in series_order:
        columns.append(series_name)
        for field, suffix in error_fields:
            if present_errors[(series_name, field)]:
                columns.append(f"{series_name}_{suffix}")
    return pd.DataFrame(rows, columns=columns).sort_values("x", kind="stable").reset_index(drop=True)


def write_csv(
    records: list[dict[str, Any]],
    output: str,
    detailed: bool = False,
    config: dict[str, Any] | None = None,
    use_expected_x: bool = True,
) -> pd.DataFrame:
    if not records:
        fail("No values were extracted; adjust calibration/segmentation or use manual mode")
    full_frame = pd.DataFrame([complete_record(record) for record in records], columns=OUTPUT_COLUMNS)
    if detailed:
        frame = full_frame
    else:
        frame = core_data_frame(records, config, use_expected_x)
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, encoding="utf-8")
    return frame


def write_overlay(image: np.ndarray, path: str | None) -> None:
    if not path:
        return
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(destination), image):
        fail(f"Could not write overlay: {path}")


def final_csv_overlay(
    image: np.ndarray,
    frame: pd.DataFrame,
    bbox: tuple[int, int, int, int],
    config: dict[str, Any],
    connect: bool = True,
) -> np.ndarray:
    """Render QA marks only from coordinates present in the final CSV frame."""
    overlay = image.copy()
    cv2.rectangle(overlay, (bbox[0], bbox[1]), (bbox[2], bbox[3]), (70, 200, 70), 1)
    if {"series", "x", "y"}.issubset(frame.columns):
        groups = [(str(name), group.copy()) for name, group in frame.groupby("series", sort=False)]
    else:
        error_suffixes = ("_y_low", "_y_high", "_x_low", "_x_high")
        groups = []
        for column in frame.columns:
            if column == "x" or column.endswith(error_suffixes):
                continue
            group = frame[["x", column]].rename(columns={column: "y"}).copy()
            for suffix in error_suffixes:
                source = f"{column}{suffix}"
                if source in frame.columns:
                    group[suffix.lstrip("_")] = frame[source]
            groups.append((column, group))
    palette = [(0, 255, 0), (255, 160, 0), (255, 0, 255), (0, 220, 255), (255, 255, 0)]
    for series_index, (_, group) in enumerate(groups):
        pixels: list[tuple[int, int]] = []
        valid_rows: list[pd.Series] = []
        for _, row in group.sort_values("x", kind="stable").iterrows():
            x_value, y_value = optional_finite(row.get("x")), optional_finite(row.get("y"))
            if x_value is None or y_value is None:
                continue
            pixels.append((
                int(round(x_value_to_pixel(x_value, bbox, config))),
                int(round(y_value_to_pixel(y_value, bbox, config))),
            ))
            valid_rows.append(row)
        color = palette[series_index % len(palette)]
        if connect and len(pixels) >= 2:
            cv2.polylines(overlay, [np.asarray(pixels, dtype=np.int32)], False, (255, 255, 255), 3, cv2.LINE_AA)
            cv2.polylines(overlay, [np.asarray(pixels, dtype=np.int32)], False, color, 1, cv2.LINE_AA)
        for (px, py), row in zip(pixels, valid_rows):
            y_low, y_high = optional_finite(row.get("y_low")), optional_finite(row.get("y_high"))
            if y_low is not None and y_high is not None:
                p_low = int(round(y_value_to_pixel(y_low, bbox, config)))
                p_high = int(round(y_value_to_pixel(y_high, bbox, config)))
                cv2.line(overlay, (px, p_low), (px, p_high), color, 1)
                cv2.line(overlay, (px - 3, p_low), (px + 3, p_low), color, 1)
                cv2.line(overlay, (px - 3, p_high), (px + 3, p_high), color, 1)
            x_low, x_high = optional_finite(row.get("x_low")), optional_finite(row.get("x_high"))
            if x_low is not None and x_high is not None:
                p_low = int(round(x_value_to_pixel(x_low, bbox, config)))
                p_high = int(round(x_value_to_pixel(x_high, bbox, config)))
                cv2.line(overlay, (p_low, py), (p_high, py), color, 1)
            cv2.circle(overlay, (px, py), 3, color, 1)
    return overlay


def final_heatmap_overlay(image: np.ndarray, frame: pd.DataFrame, bbox: tuple[int, int, int, int], config: dict[str, Any]) -> np.ndarray:
    """Mark accepted and rejected final heatmap cells on the source image."""
    overlay = image.copy()
    cv2.rectangle(overlay, (bbox[0], bbox[1]), (bbox[2], bbox[3]), (70, 200, 70), 1)
    for _, row in frame.iterrows():
        x_value, y_value = optional_finite(row.get("x")), optional_finite(row.get("y"))
        if x_value is None or y_value is None:
            continue
        px = int(round(x_value_to_pixel(x_value, bbox, config)))
        py = int(round(y_value_to_pixel(y_value, bbox, config)))
        if optional_finite(row.get("z")) is None:
            cv2.line(overlay, (px - 2, py - 2), (px + 2, py + 2), (0, 0, 255), 1)
            cv2.line(overlay, (px - 2, py + 2), (px + 2, py - 2), (0, 0, 255), 1)
        else:
            cv2.circle(overlay, (px, py), 1, (0, 255, 0), -1)
    return overlay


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


def series_target_lab(image: np.ndarray, series: dict[str, Any]) -> np.ndarray:
    sample_pixels = series.get("sample_pixels", [])
    sampled_bgr: list[np.ndarray] = []
    height, width = image.shape[:2]
    for item in sample_pixels:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            fail("series.sample_pixels entries must be [pixel_x, pixel_y]")
        px, py = int(round(item[0])), int(round(item[1]))
        if 0 <= px < width and 0 <= py < height:
            patch = image[max(0, py - 1):min(height, py + 2), max(0, px - 1):min(width, px + 2)]
            sampled_bgr.append(np.median(patch.reshape(-1, 3), axis=0))
    if sampled_bgr:
        target_bgr = np.median(np.stack(sampled_bgr), axis=0).astype(np.uint8)
    else:
        target_bgr = hex_to_bgr(str(series["color"]))
    return cv2.cvtColor(target_bgr.reshape(1, 1, 3), cv2.COLOR_BGR2LAB).astype(np.float32)[0, 0]


def exclusive_series_masks(
    image: np.ndarray,
    bbox: tuple[int, int, int, int],
    series_list: list[dict[str, Any]],
    detection: dict[str, Any],
    config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Assign each strong pixel to one series and retain ambiguous candidates.

    Independent thresholds allow a near-color pixel to belong to several series.
    This classifier instead uses nearest-target ownership plus an adaptive color
    margin. Ambiguous pixels stay available to continuity-based recovery but do
    not create duplicate points.
    """
    if not series_list:
        return []
    blur_px = float(detection.get("blur_px", 0.0))
    work = cv2.GaussianBlur(image, (0, 0), blur_px) if blur_px > 0 else image
    lab = cv2.cvtColor(work, cv2.COLOR_BGR2LAB).astype(np.float32)
    left, top, right, bottom = bbox
    crop = lab[top:bottom + 1, left:right + 1]
    targets = np.stack([series_target_lab(image, series) for series in series_list])
    distances = np.stack([np.linalg.norm(crop - target, axis=2) for target in targets], axis=0)
    nearest = np.argmin(distances, axis=0)
    ordered = np.sort(distances, axis=0)
    best = ordered[0]
    second = ordered[1] if len(series_list) > 1 else np.full(best.shape, np.inf)
    ownership_margin = second - best
    requested_margin = float(detection.get("color_margin", 6.0))
    target_distances = np.linalg.norm(targets[:, None, :] - targets[None, :, :], axis=2)
    target_distances[target_distances == 0] = np.inf
    results: list[dict[str, Any]] = []
    for index, series in enumerate(series_list):
        tolerance = float(series.get("tolerance", 30.0))
        nearest_other = float(np.min(target_distances[index])) if len(series_list) > 1 else np.inf
        effective_margin = requested_margin if not np.isfinite(nearest_other) else min(requested_margin, max(1.0, 0.40 * nearest_other))
        assigned_crop = (nearest == index) & (distances[index] <= tolerance) & (ownership_margin >= effective_margin)
        candidate_crop = distances[index] <= tolerance
        mask = np.zeros(image.shape[:2], dtype=np.uint8)
        candidate = np.zeros(image.shape[:2], dtype=np.uint8)
        distance = np.full(image.shape[:2], np.inf, dtype=np.float32)
        margin = np.zeros(image.shape[:2], dtype=np.float32)
        mask[top:bottom + 1, left:right + 1] = assigned_crop.astype(np.uint8) * 255
        candidate[top:bottom + 1, left:right + 1] = candidate_crop.astype(np.uint8) * 255
        distance[top:bottom + 1, left:right + 1] = distances[index]
        margin[top:bottom + 1, left:right + 1] = ownership_margin
        exclusion_boxes = list(detection.get("exclude_bboxes", [])) + list(series.get("exclude_bboxes", []))
        for box in exclusion_boxes:
            ex_left, ex_top, ex_right, ex_bottom = validate_bbox(box)
            ex_left, ex_right = max(0, ex_left), min(image.shape[1] - 1, ex_right)
            ex_top, ex_bottom = max(0, ex_top), min(image.shape[0] - 1, ex_bottom)
            mask[ex_top:ex_bottom + 1, ex_left:ex_right + 1] = 0
            candidate[ex_top:ex_bottom + 1, ex_left:ex_right + 1] = 0
        valid_x = series.get("valid_x_range")
        valid_y = series.get("valid_y_range")
        if valid_x is not None or valid_y is not None:
            if config is None:
                fail("valid_x_range/valid_y_range require calibrated axis configuration")
            allowed_left, allowed_right = left, right
            allowed_top, allowed_bottom = top, bottom
            if valid_x is not None:
                if len(valid_x) != 2:
                    fail("series.valid_x_range must contain [min, max]")
                x_pixels = sorted(x_value_to_pixel(float(value), bbox, config) for value in valid_x)
                allowed_left, allowed_right = int(math.floor(x_pixels[0])), int(math.ceil(x_pixels[1]))
            if valid_y is not None:
                if len(valid_y) != 2:
                    fail("series.valid_y_range must contain [min, max]")
                y_pixels = sorted(y_value_to_pixel(float(value), bbox, config) for value in valid_y)
                allowed_top, allowed_bottom = int(math.floor(y_pixels[0])), int(math.ceil(y_pixels[1]))
            allowed = np.zeros(mask.shape, dtype=np.uint8)
            allowed[max(top, allowed_top):min(bottom, allowed_bottom) + 1, max(left, allowed_left):min(right, allowed_right) + 1] = 1
            mask[allowed == 0] = 0
            candidate[allowed == 0] = 0
        results.append({
            "mask": mask,
            "candidate": candidate,
            "distance": distance,
            "margin": margin,
            "effective_margin": effective_margin,
        })
    return results


def split_component(points_yx: np.ndarray, count: int) -> list[tuple[float, float]]:
    if count <= 1 or len(points_yx) < count:
        y, x = points_yx.mean(axis=0)
        return [(float(x), float(y))]
    samples = points_yx[:, ::-1].astype(np.float32)
    cv2.setRNGSeed(23)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 60, 0.05)
    _, _, centers = cv2.kmeans(samples, count, None, criteria, 8, cv2.KMEANS_PP_CENTERS)
    return sorted([(float(x), float(y)) for x, y in centers], key=lambda pair: (pair[0], pair[1]))


def component_geometric_center(component_mask: np.ndarray, points_yx: np.ndarray, marker_diameter: float) -> tuple[float, float]:
    """Return the center of a large marker, not its darkest or outer-edge pixel."""
    y0, x0 = points_yx.min(axis=0)
    y1, x1 = points_yx.max(axis=0)
    roi = (component_mask[y0:y1 + 1, x0:x1 + 1] > 0).astype(np.uint8)
    fill_ratio = float(np.count_nonzero(roi)) / max(float(roi.size), 1.0)
    distance_map = cv2.distanceTransform(roi, cv2.DIST_L2, 5)
    peak = float(distance_map.max())
    # A filled marker has a meaningful inscribed-radius peak that is resistant
    # to a thin attached line. Hollow/outline markers instead use the centroid
    # of their complete symmetric shape.
    if fill_ratio >= 0.35 and peak >= max(1.5, marker_diameter * 0.18):
        peak_pixels = np.argwhere(distance_map >= peak * 0.98)
        center_y, center_x = peak_pixels.mean(axis=0)
        return float(x0 + center_x), float(y0 + center_y)
    center_y, center_x = points_yx.mean(axis=0)
    return float(center_x), float(center_y)


def stroke_center_y(cluster: np.ndarray) -> float:
    """Center a thick stroke between its two visible boundaries."""
    return 0.5 * (float(cluster.min()) + float(cluster.max()))


def detect_point_pixels(
    image: np.ndarray,
    bbox: tuple[int, int, int, int],
    series: dict[str, Any],
    detection: dict[str, Any],
    classified: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], np.ndarray]:
    marker_diameter = float(series.get("marker_diameter_px", detection.get("marker_diameter_px", 8)))
    if classified is None:
        mask, distance = color_mask(image, bbox, series, float(detection.get("blur_px", 0.0)))
        margin = np.full(mask.shape, np.inf, dtype=np.float32)
        effective_margin = 0.0
    else:
        mask = classified["mask"].copy()
        distance = classified["distance"]
        margin = classified["margin"]
        effective_margin = float(classified["effective_margin"])
    raw_mask = mask.copy()
    if bool(detection.get("remove_connecting_lines", True)):
        kernel_size = max(3, int(round(marker_diameter * 0.45)) | 1)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
        cleaned = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        if np.count_nonzero(cleaned) > 0:
            mask = cleaned
        # Markers at x=0 or another plot boundary are clipped. Preserve their
        # raw pixels so morphological opening cannot silently delete them.
        left, top, right, bottom = bbox
        border = max(2, int(round(marker_diameter * 0.7)))
        mask[top:bottom + 1, left:min(right + 1, left + border)] = raw_mask[top:bottom + 1, left:min(right + 1, left + border)]
        mask[top:bottom + 1, max(left, right - border):right + 1] = raw_mask[top:bottom + 1, max(left, right - border):right + 1]
        mask[top:min(bottom + 1, top + border), left:right + 1] = raw_mask[top:min(bottom + 1, top + border), left:right + 1]
        mask[max(top, bottom - border):bottom + 1, left:right + 1] = raw_mask[max(top, bottom - border):bottom + 1, left:right + 1]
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
        component_left = int(stats[label, cv2.CC_STAT_LEFT])
        component_top = int(stats[label, cv2.CC_STAT_TOP])
        component_right = component_left + int(stats[label, cv2.CC_STAT_WIDTH]) - 1
        component_bottom = component_top + int(stats[label, cv2.CC_STAT_HEIGHT]) - 1
        component_width = int(stats[label, cv2.CC_STAT_WIDTH])
        component_height = int(stats[label, cv2.CC_STAT_HEIGHT])
        per_marker_area = area / max(estimated_count, 1)
        maximum_area_ratio = float(detection.get("max_marker_area_ratio", 3.0))
        maximum_extent_ratio = float(detection.get("max_marker_extent_ratio", 2.4))
        if per_marker_area > expected_area * maximum_area_ratio:
            continue
        if estimated_count == 1 and max(component_width, component_height) > marker_diameter * maximum_extent_ratio:
            continue
        plot_left, plot_top, plot_right, plot_bottom = bbox
        touches_border = (
            component_left <= plot_left or component_right >= plot_right
            or component_top <= plot_top or component_bottom >= plot_bottom
        )
        centers = (
            [component_geometric_center((labels == label).astype(np.uint8), pixels, marker_diameter)]
            if estimated_count == 1 and not touches_border and bool(detection.get("center_large_marks", True))
            else split_component(pixels, estimated_count)
        )
        mean_distance = float(distance[labels == label].mean())
        color_score = math.exp(-mean_distance / max(tolerance, 1e-6))
        mean_margin = float(margin[labels == label].mean())
        separation_score = 1.0 if not np.isfinite(mean_margin) else float(np.clip(mean_margin / max(effective_margin * 2.0, 1.0), 0.0, 1.0))
        size_score = math.exp(-abs(area / max(estimated_count, 1) - expected_area) / max(expected_area, 1.0))
        for px, py in centers:
            points.append({
                "pixel_x": px,
                "pixel_y": py,
                "pixel_uncertainty_x": max(0.5, marker_diameter / 5.0),
                "pixel_uncertainty_y": max(0.5, marker_diameter / 5.0),
                "confidence": float(np.clip(0.45 + 0.25 * color_score + 0.15 * size_score + 0.15 * separation_score, 0.0, 0.98)) * (0.8 if estimated_count > 1 else 1.0),
                "inferred": estimated_count > 1,
                "method": "deblended-marker" if estimated_count > 1 else "direct-marker",
                "notes": f"component split into {estimated_count} marker candidates" if estimated_count > 1 else "",
            })
    return sorted(points, key=lambda point: (point["pixel_x"], point["pixel_y"])), mask


def add_xy(record: dict[str, Any], px: float, py: float, bbox: tuple[int, int, int, int], config: dict[str, Any], ux: float, uy: float) -> None:
    record["pixel_x"], record["pixel_y"] = px, py
    record["x"], record["y"] = pixel_to_xy(px, py, bbox, config)
    record["uncertainty_x"], record["uncertainty_y"] = pixel_uncertainty(px, py, ux, uy, bbox, config)


def cluster_x_positions(points_by_series: list[list[dict[str, Any]]], tolerance: float) -> list[dict[str, Any]]:
    entries = sorted(
        [(float(point["pixel_x"]), series_index) for series_index, points in enumerate(points_by_series) for point in points],
        key=lambda item: item[0],
    )
    clusters: list[dict[str, Any]] = []
    for px, series_index in entries:
        if not clusters or abs(px - clusters[-1]["pixel_x"]) > tolerance:
            clusters.append({"values": [px], "series": {series_index}, "pixel_x": px})
        else:
            clusters[-1]["values"].append(px)
            clusters[-1]["series"].add(series_index)
            clusters[-1]["pixel_x"] = float(np.median(clusters[-1]["values"]))
    return clusters


def predict_pixel_y(points: list[dict[str, Any]], px: float) -> tuple[float, float, str] | None:
    visible = sorted(
        [point for point in points if not bool(point.get("inferred", False))],
        key=lambda point: float(point["pixel_x"]),
    )
    if not visible:
        return None
    xs = np.array([float(point["pixel_x"]) for point in visible], dtype=float)
    ys = np.array([float(point["pixel_y"]) for point in visible], dtype=float)
    left_indices = np.flatnonzero(xs < px)
    right_indices = np.flatnonzero(xs > px)
    if len(left_indices) and len(right_indices):
        left_index, right_index = left_indices[-1], right_indices[0]
        fraction = (px - xs[left_index]) / (xs[right_index] - xs[left_index])
        prediction = ys[left_index] + fraction * (ys[right_index] - ys[left_index])
        local_scale = max(1.0, abs(ys[right_index] - ys[left_index]) * 0.08)
        return float(prediction), float(local_scale), "interpolation"
    if len(visible) >= 2:
        order = np.argsort(np.abs(xs - px))[:min(3, len(xs))]
        fit_x, fit_y = xs[order], ys[order]
        coefficient = np.polyfit(fit_x, fit_y, 1)
        prediction = float(np.polyval(coefficient, px))
        residual = float(np.sqrt(np.mean((fit_y - np.polyval(coefficient, fit_x)) ** 2))) if len(order) > 2 else 1.0
        extrapolation = float(np.min(np.abs(xs - px)))
        spacing = float(np.median(np.diff(np.sort(xs)))) if len(xs) > 2 else float(abs(xs[1] - xs[0]))
        uncertainty = max(1.5, residual, 0.12 * extrapolation / max(spacing, 1.0) * max(np.ptp(fit_y), 1.0))
        return prediction, uncertainty, "extrapolation"
    return float(ys[0]), max(3.0, abs(float(xs[0]) - px) * 0.25), "single-neighbor"


def mask_has_pixels_near(mask: np.ndarray, px: float, py: float, radius: float) -> bool:
    height, width = mask.shape
    x0, x1 = max(0, int(px - radius)), min(width, int(px + radius) + 1)
    y0, y1 = max(0, int(py - radius)), min(height, int(py + radius) + 1)
    if x0 >= x1 or y0 >= y1:
        return False
    yy, xx = np.ogrid[y0:y1, x0:x1]
    circle = (xx - px) ** 2 + (yy - py) ** 2 <= radius ** 2
    return bool(np.any((mask[y0:y1, x0:x1] > 0) & circle))


def recover_occluded_points(
    points_by_series: list[list[dict[str, Any]]],
    classifications: list[dict[str, Any]],
    config: dict[str, Any],
    bbox: tuple[int, int, int, int],
    detection: dict[str, Any],
) -> None:
    sampling = config.get("sampling", {})
    if not bool(sampling.get("recover_occluded", True)) or len(points_by_series) < 2:
        return
    marker_sizes = [float(series.get("marker_diameter_px", detection.get("marker_diameter_px", 8))) for series in config["series"]]
    x_tolerance = float(sampling.get("x_tolerance_px", max(marker_sizes) * 0.85))
    explicit_values = sampling.get("expected_x")
    explicit_positions = [x_value_to_pixel(value, bbox, config) for value in explicit_values] if explicit_values is not None else None
    clusters = cluster_x_positions(points_by_series, x_tolerance)
    shared_cluster_count = sum(len(cluster["series"]) >= 2 for cluster in clusters)
    auto_shared = len(clusters) >= 3 and shared_cluster_count >= max(2, int(math.ceil(0.35 * len(clusters))))
    shared_x = bool(sampling.get("shared_x", auto_shared))
    if explicit_positions is None and not shared_x:
        return
    global_positions = explicit_positions if explicit_positions is not None else [cluster["pixel_x"] for cluster in clusters]
    left, _, _, bottom = bbox
    axis_origin = float(config["x_axis"]["min"]) == 0.0 and float(config["y_axis"]["min"]) == 0.0
    shared_origin_setting = sampling.get("shared_origin", "auto")
    if global_positions and axis_origin and shared_origin_setting in {True, "auto"}:
        first_position = min(global_positions)
        visible_origin_evidence = any(
            abs(float(point["pixel_x"]) - first_position) <= 2 * x_tolerance
            and abs(float(point["pixel_y"]) - bottom) <= 1.6 * max(marker_sizes)
            for points in points_by_series for point in points
        )
        if visible_origin_evidence and abs(first_position - left) <= 2 * x_tolerance:
            global_positions[global_positions.index(first_position)] = float(left)
    positions_by_series: list[list[float]] = []
    for series in config["series"]:
        own_expected = series.get("expected_x")
        positions_by_series.append([x_value_to_pixel(value, bbox, config) for value in own_expected] if own_expected is not None else list(global_positions))

    # Snap clipped marker centroids to a known shared sampling grid. This also
    # removes small line fragments that used to appear as extra data points at
    # x=0 after a foreground marker covered the real marker body.
    if bool(sampling.get("one_point_per_x", True)):
        for series_index, points in enumerate(points_by_series):
            expected_positions = positions_by_series[series_index]
            if not expected_positions:
                continue
            spacings = np.diff(sorted(expected_positions))
            spacing_cap = 0.4 * float(np.min(spacings)) if len(spacings) else np.inf
            snap_tolerance = min(
                spacing_cap,
                float(sampling.get("x_snap_tolerance_px", max(x_tolerance, marker_sizes[series_index] * 1.35))),
            )
            chosen_by_position: dict[int, dict[str, Any]] = {}
            unaligned: list[dict[str, Any]] = []
            for point in points:
                nearest_index = int(np.argmin([abs(float(point["pixel_x"]) - position) for position in expected_positions]))
                displacement = abs(float(point["pixel_x"]) - expected_positions[nearest_index])
                if displacement <= snap_tolerance:
                    candidate = dict(point)
                    candidate["pixel_x"] = float(expected_positions[nearest_index])
                    if displacement > marker_sizes[series_index] * 0.45:
                        candidate["inferred"] = True
                        candidate["confidence"] = min(float(candidate.get("confidence", 0.8)), 0.72)
                        candidate["method"] = "grid-snapped-marker"
                        candidate["notes"] = "clipped or partly covered marker aligned to expected x-grid"
                    current = chosen_by_position.get(nearest_index)
                    if current is None or float(candidate.get("confidence", 0)) > float(current.get("confidence", 0)):
                        chosen_by_position[nearest_index] = candidate
                elif explicit_positions is None and config["series"][series_index].get("expected_x") is None:
                    unaligned.append(point)
            aligned = [chosen_by_position[index] for index in sorted(chosen_by_position)] + unaligned
            if expected_positions and axis_origin and shared_origin_setting in {True, "auto"}:
                first_px = expected_positions[0]
                for point in aligned:
                    if abs(float(point["pixel_x"]) - first_px) <= x_tolerance and abs(float(point["pixel_y"]) - bottom) <= 1.6 * max(marker_sizes):
                        point["pixel_y"] = float(bottom)
                        point["inferred"] = True
                        point["confidence"] = min(float(point.get("confidence", 0.8)), 0.76)
                        point["method"] = "shared-origin-reconstruction"
                        point["notes"] = "covered or clipped start fixed to configured shared origin"
            points[:] = sorted(aligned, key=lambda point: (point["pixel_x"], point["pixel_y"]))

    for series_index, points in enumerate(points_by_series):
        series = config["series"][series_index]
        expected_positions = positions_by_series[series_index]
        marker_radius = marker_sizes[series_index] / 2.0
        cover_radius = float(sampling.get("occlusion_radius_px", max(marker_sizes) * 0.85))
        for position_index, px in enumerate(expected_positions):
            if any(abs(float(point["pixel_x"]) - px) <= x_tolerance for point in points):
                continue
            other_points = [
                (other_index, point)
                for other_index, other_series in enumerate(points_by_series)
                if other_index != series_index
                for point in other_series
                if abs(float(point["pixel_x"]) - px) <= x_tolerance
            ]
            prediction = predict_pixel_y(points, px)
            first_position = position_index == 0
            origin_cover = None
            if first_position and other_points and axis_origin and abs(px - left) <= 2 * x_tolerance:
                near_origin = [(idx, point) for idx, point in other_points if abs(float(point["pixel_y"]) - bottom) <= 1.6 * cover_radius]
                if near_origin and shared_origin_setting in {True, "auto"}:
                    origin_cover = min(near_origin, key=lambda item: abs(float(item[1]["pixel_y"]) - bottom))
            cover = None
            predicted_y = prediction[0] if prediction is not None else None
            if origin_cover is not None:
                cover = origin_cover
                predicted_y = float(cover[1]["pixel_y"])
                prediction = (predicted_y, max(1.0, marker_radius), "shared-origin")
            elif prediction is not None and other_points:
                nearest_cover = min(other_points, key=lambda item: abs(float(item[1]["pixel_y"]) - predicted_y))
                if abs(float(nearest_cover[1]["pixel_y"]) - predicted_y) <= cover_radius:
                    cover = nearest_cover
                    predicted_y = float(nearest_cover[1]["pixel_y"])
            if prediction is None or predicted_y is None:
                continue
            candidate_evidence = mask_has_pixels_near(classifications[series_index]["candidate"], px, predicted_y, cover_radius)
            forced = explicit_positions is not None or bool(sampling.get("recover_all_missing", False))
            if cover is None and not candidate_evidence and not forced:
                continue
            uncertainty = max(float(prediction[1]), marker_radius * (0.8 if cover is not None else 1.2))
            method = str(prediction[2])
            confidence = {"shared-origin": 0.76, "interpolation": 0.68, "extrapolation": 0.56, "single-neighbor": 0.42}.get(method, 0.5)
            if cover is not None:
                confidence = min(0.82, confidence + 0.08)
                foreground = config["series"][cover[0]].get("name", f"series-{cover[0] + 1}")
                note = f"occluded by {foreground}; recovered from shared x-grid and {method}"
            else:
                note = f"missing marker recovered from expected x-grid and {method}"
            points.append({
                "pixel_x": float(px), "pixel_y": float(np.clip(predicted_y, bbox[1], bbox[3])),
                "pixel_uncertainty_x": max(0.5, x_tolerance / 2.0),
                "pixel_uncertainty_y": uncertainty, "confidence": confidence,
                "inferred": True, "method": "occlusion-reconstruction", "notes": note,
            })
        points.sort(key=lambda point: (point["pixel_x"], point["pixel_y"]))


def regularize_ambiguous_centers(
    samples: list[dict[str, Any]],
    config: dict[str, Any],
    bbox: tuple[int, int, int, int],
) -> None:
    """Place uncertain observations on the center of the supported local path."""
    settings = config.get("reconstruction", {})
    if str(settings.get("fallback", settings.get("fallback_trend", "centerline"))).lower() in {"off", "none", "disabled"}:
        return
    if len(samples) < 2:
        return
    samples.sort(key=lambda sample: float(sample["pixel_x"]))
    threshold = float(settings.get("uncertain_confidence", 0.72))
    ambiguous_methods = {
        "continuity-color-resolution", "gap-interpolation", "occlusion-reconstruction",
        "grid-snapped-marker", "shared-origin-reconstruction",
    }
    uncertain_flags = []
    for sample in samples:
        method = str(sample.get("method", ""))
        structurally_fixed = method == "shared-origin-reconstruction"
        uncertain_flags.append(
            not structurally_fixed and (
                bool(sample.get("inferred", False))
                or float(sample.get("confidence", 1.0)) < threshold
                or method in ambiguous_methods
            )
        )
    uncertain = np.array(uncertain_flags, dtype=bool)
    if not bool(np.any(uncertain)):
        return
    xs = np.array([pixel_to_xy(sample["pixel_x"], sample["pixel_y"], bbox, config)[0] for sample in samples], dtype=float)
    ys = np.array([pixel_to_xy(sample["pixel_x"], sample["pixel_y"], bbox, config)[1] for sample in samples], dtype=float)
    trusted = np.flatnonzero(~uncertain)
    y_axis = config["y_axis"]
    y_span = abs(float(y_axis["max"]) - float(y_axis["min"]))
    x_span = max(float(np.ptp(xs)), 1e-12)
    slopes = []
    for left_index, right_index in zip(trusted[:-1], trusted[1:]):
        dx = xs[right_index] - xs[left_index]
        dy = ys[right_index] - ys[left_index]
        if dx > 0:
            slopes.append(dy / dx)
    fallback_slope = float(np.median(slopes)) if slopes else 0.0
    maximum_slope = float(settings.get("max_extrapolation_fraction", 0.15)) * y_span / x_span
    fallback_slope = float(np.clip(fallback_slope, -maximum_slope, maximum_slope))
    observed_weight = float(np.clip(settings.get("observed_center_weight", 0.25), 0.0, 1.0))
    original_y = ys.copy()

    for index in np.flatnonzero(uncertain):
        left_candidates = trusted[trusted < index]
        right_candidates = trusted[trusted > index]
        left_index = int(left_candidates[-1]) if len(left_candidates) else None
        right_index = int(right_candidates[0]) if len(right_candidates) else None
        if left_index is not None and right_index is not None:
            fraction = (xs[index] - xs[left_index]) / max(xs[right_index] - xs[left_index], 1e-12)
            path_center = ys[left_index] + fraction * (ys[right_index] - ys[left_index])
        elif left_index is not None:
            path_center = ys[left_index] + fallback_slope * (xs[index] - xs[left_index])
        elif right_index is not None:
            path_center = ys[right_index] - fallback_slope * (xs[right_index] - xs[index])
        else:
            path_center = float(np.median(original_y))
        estimate = (1.0 - observed_weight) * path_center + observed_weight * original_y[index]
        ys[index] = float(np.clip(estimate, min(float(y_axis["min"]), float(y_axis["max"])), max(float(y_axis["min"]), float(y_axis["max"]))))
    for index, sample in enumerate(samples):
        if not uncertain[index]:
            continue
        sample["pixel_y"] = float(np.clip(y_value_to_pixel(ys[index], bbox, config), bbox[1], bbox[3]))
        sample["inferred"] = True
        sample["confidence"] = min(float(sample.get("confidence", threshold)), threshold)
        sample["method"] = "centerline-reconstruction"
        sample["notes"] = "ambiguous or hidden value estimated from the blurred feature center and neighboring path center"


def smooth_series_samples(
    samples: list[dict[str, Any]],
    config: dict[str, Any],
    bbox: tuple[int, int, int, int],
    mode: str,
) -> None:
    """Confidence-weighted Whittaker smoothing in plot-pixel space."""
    settings = config.get("smoothing", {})
    strength = str(settings.get("strength", "balanced")).lower()
    if strength in {"off", "none", "disabled"} or len(samples) < 3:
        return
    samples.sort(key=lambda sample: float(sample["pixel_x"]))
    observed = np.array([float(sample["pixel_y"]) for sample in samples], dtype=float)
    n = len(observed)
    confidence = np.array([float(sample.get("confidence", 0.8)) for sample in samples], dtype=float)
    inferred = np.array([bool(sample.get("inferred", False)) for sample in samples], dtype=bool)
    fixed = np.array([str(sample.get("method", "")) == "shared-origin-reconstruction" for sample in samples], dtype=bool)
    weights = np.clip(confidence, 0.15, 1.0) ** 2
    weights[inferred] *= float(settings.get("inferred_weight", 0.35))
    weights = np.clip(weights, 0.03, 1.0)
    weights[fixed] = 1e8

    first_difference = np.diff(observed)
    second_difference = np.diff(observed, n=2)
    noise = 1.4826 * float(np.median(np.abs(second_difference - np.median(second_difference)))) if len(second_difference) else 0.0
    robust_range = float(np.percentile(observed, 90) - np.percentile(observed, 10))
    x = np.array([float(sample["pixel_x"]) for sample in samples], dtype=float)
    trend_span = abs(float(np.polyfit(x, observed, 1)[0])) * max(float(np.ptp(x)), 1.0)
    flat_threshold = float(settings.get("flat_threshold_px", 2.5))
    near_flat = trend_span <= max(flat_threshold, 1.5 * noise) and robust_range <= max(2.0 * flat_threshold, 6.0 * noise)

    base = float(settings.get("curve_lambda", 1200.0) if mode == "curve" else settings.get("points_lambda", 12.0))
    strength_scale = {"light": 0.3, "balanced": 1.0, "strong": 3.0}.get(strength, 1.0)
    curvature_lambda = base * strength_scale
    slope_lambda = float(settings.get("flat_slope_lambda", 35.0)) * strength_scale if near_flat else float(settings.get("slope_lambda", 0.25)) * strength_scale
    d1 = np.diff(np.eye(n), axis=0)
    d2 = np.diff(np.eye(n), n=2, axis=0)

    fitted = observed.copy()
    robust_weights = weights.copy()
    for _ in range(2):
        system = np.diag(robust_weights) + slope_lambda * (d1.T @ d1) + curvature_lambda * (d2.T @ d2)
        fitted = np.linalg.solve(system, robust_weights * observed)
        residual = observed - fitted
        scale = 1.4826 * float(np.median(np.abs(residual - np.median(residual)))) + 1e-6
        outlier_weight = 1.0 / (1.0 + (residual / (3.0 * scale)) ** 2)
        robust_weights = np.clip(weights * outlier_weight, 0.02, 1.0)
        robust_weights[fixed] = 1e8

    max_shift = float(settings.get("max_shift_px", 8.0 if mode == "curve" else 5.0))
    # Clear observations constrain the fit more tightly; uncertain observations
    # may move farther to follow the shared trend.
    allowed = max_shift * (1.15 - 0.65 * np.clip(confidence, 0.0, 1.0))
    allowed[inferred] = max_shift
    fitted = np.clip(fitted, observed - allowed, observed + allowed)
    fitted[fixed] = observed[fixed]
    for index, sample in enumerate(samples):
        shift = abs(float(fitted[index] - observed[index]))
        sample["pixel_y"] = float(np.clip(fitted[index], bbox[1], bbox[3]))
        sample["pixel_uncertainty_y"] = max(float(sample.get("pixel_uncertainty_y", sample.get("uy", 0.5))), shift, 0.5)
        if "uy" in sample:
            sample["uy"] = sample["pixel_uncertainty_y"]
        if shift >= 0.25:
            previous_note = str(sample.get("notes", "")).strip()
            sample["notes"] = "; ".join(filter(None, [previous_note, "confidence-weighted smooth fit"]))


def enforce_auto_monotonic(samples: list[dict[str, Any]], config: dict[str, Any], bbox: tuple[int, int, int, int]) -> None:
    """Remove tiny reversals when the whole recovered series is clearly monotonic."""
    setting = str(config.get("smoothing", {}).get("monotonic", "auto")).lower()
    if setting in {"off", "none", "disabled"} or len(samples) < 4:
        return
    samples.sort(key=lambda sample: float(sample["pixel_x"]))
    x = np.array([float(sample["pixel_x"]) for sample in samples])
    y = np.array([float(sample["pixel_y"]) for sample in samples])
    rank_x = pd.Series(x).rank(method="average").to_numpy(dtype=float)
    rank_y = pd.Series(y).rank(method="average").to_numpy(dtype=float)
    rank_correlation = float(np.corrcoef(rank_x, rank_y)[0, 1]) if np.std(rank_y) > 0 and np.std(rank_x) > 0 else 0.0
    minimum_correlation = float(config.get("smoothing", {}).get("monotonic_correlation", 0.82))
    if setting == "increasing":
        direction = -1
    elif setting == "decreasing":
        direction = 1
    elif abs(rank_correlation) >= minimum_correlation:
        direction = 1 if rank_correlation > 0 else -1
    else:
        return
    transformed = direction * y
    corrected = np.maximum.accumulate(transformed)
    y_corrected = direction * corrected
    for index, sample in enumerate(samples):
        if abs(y_corrected[index] - y[index]) < 1e-9:
            continue
        sample["pixel_y"] = float(np.clip(y_corrected[index], bbox[1], bbox[3]))
        sample["pixel_uncertainty_y"] = max(float(sample.get("pixel_uncertainty_y", sample.get("uy", 0.5))), abs(y_corrected[index] - y[index]))
        previous_note = str(sample.get("notes", "")).strip()
        sample["notes"] = "; ".join(filter(None, [previous_note, "small reversal removed from globally monotonic series"]))


def run_points(args: argparse.Namespace, errorbars: bool = False) -> None:
    config = load_json(args.config)
    image = read_image(args.image)
    bbox = validate_bbox(config["plot_bbox"], image)
    if not config.get("series"):
        fail("points/errorbars modes require a non-empty series list")
    detection = config.get("detection", {})
    classifications = exclusive_series_masks(image, bbox, config["series"], detection, config)
    overlay = image.copy()
    cv2.rectangle(overlay, (bbox[0], bbox[1]), (bbox[2], bbox[3]), (70, 200, 70), 1)
    records: list[dict[str, Any]] = []
    points_by_series: list[list[dict[str, Any]]] = []
    for series_index, series in enumerate(config["series"]):
        points, _ = detect_point_pixels(image, bbox, series, detection, classifications[series_index])
        points_by_series.append(points)
    recover_occluded_points(points_by_series, classifications, config, bbox, detection)
    for series_index, series in enumerate(config["series"]):
        points = points_by_series[series_index]
        regularize_ambiguous_centers(points, config, bbox)
        smooth_series_samples(points, config, bbox, "points")
        minimum_confidence = float(detection.get("minimum_output_confidence", 0.40))
        points[:] = [point for point in points if float(point.get("confidence", 0.0)) >= minimum_confidence or str(point.get("method", "")) == "shared-origin-reconstruction"]
        # Point cleanup removes thin stems. Error bars use the exclusive raw
        # mask so a similar-color neighboring series cannot donate a stem.
        mask = classifications[series_index]["mask"]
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
    final_frame = write_csv(records, args.output, bool(getattr(args, "details", False) or config.get("output", {}).get("details", False)), config)
    write_overlay(final_csv_overlay(image, final_frame, bbox, config, bool(config.get("overlay", {}).get("connect_points", False))), args.overlay)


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
    max_jump = float(detection.get("max_curve_jump_px", 30.0))
    classifications = exclusive_series_masks(image, bbox, config.get("series", []), detection, config)
    overlay = image.copy()
    cv2.rectangle(overlay, (bbox[0], bbox[1]), (bbox[2], bbox[3]), (70, 200, 70), 1)
    records: list[dict[str, Any]] = []
    left, top, right, bottom = bbox
    for series_index, series in enumerate(config.get("series", [])):
        classified = classifications[series_index]
        mask = classified["mask"]
        candidate_mask = classified["candidate"]
        distance = classified["distance"]
        margin = classified["margin"]
        effective_margin = float(classified["effective_margin"])
        tolerance = float(series.get("tolerance", 30.0))
        samples: list[dict[str, Any]] = []
        recent: list[tuple[float, float]] = []
        for px in range(left, right + 1, step):
            ys = np.flatnonzero(mask[top:bottom + 1, px] > 0) + top
            clusters = y_clusters(ys)
            continuity_resolved = False
            if not clusters:
                ys = np.flatnonzero(candidate_mask[top:bottom + 1, px] > 0) + top
                clusters = y_clusters(ys)
                continuity_resolved = bool(clusters)
            if not clusters:
                continue
            if len(recent) >= 2:
                (x1, y1), (x2, y2) = recent[-2], recent[-1]
                predicted_y = y2 + (px - x2) * (y2 - y1) / max(x2 - x1, 1.0)
            elif recent:
                predicted_y = recent[-1][1]
            else:
                predicted_y = None
            def cluster_score(cluster: np.ndarray) -> float:
                center = stroke_center_y(cluster)
                color_cost = float(np.mean(distance[cluster, px])) / max(tolerance, 1.0)
                continuity_cost = 0.0 if predicted_y is None else abs(center - predicted_y) / max(max_jump, 1.0)
                separation = float(np.mean(margin[cluster, px]))
                ambiguity_cost = 0.0 if not np.isfinite(separation) else max(0.0, effective_margin - separation) / max(effective_margin, 1.0)
                return continuity_cost + 0.35 * color_cost + 0.25 * ambiguity_cost - 0.02 * min(len(cluster), 8)
            chosen = min(clusters, key=cluster_score)
            py = stroke_center_y(chosen)
            if predicted_y is not None and abs(py - predicted_y) > max_jump and continuity_resolved:
                continue
            recent.append((float(px), py))
            recent = recent[-3:]
            local_distance = float(np.mean(distance[chosen, px]))
            ambiguity = min(0.35, 0.12 * (len(clusters) - 1))
            local_margin = float(np.mean(margin[chosen, px]))
            margin_penalty = 0.0 if not np.isfinite(local_margin) else max(0.0, effective_margin - local_margin) / max(effective_margin, 1.0) * 0.2
            confidence = float(np.clip(0.96 - ambiguity - margin_penalty - 0.25 * local_distance / max(tolerance, 1.0) - (0.16 if continuity_resolved else 0.0), 0.35, 0.98))
            samples.append({
                "pixel_x": float(px), "pixel_y": py,
                "uy": max(0.5, (chosen.max() - chosen.min() + 1) / 2),
                "confidence": confidence, "inferred": False,
                "method": "continuity-color-resolution" if continuity_resolved else "stroke-centerline",
                "notes": "near-color pixels assigned by local path continuity" if continuity_resolved else "",
            })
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
                    expanded.append({"pixel_x": float(px), "pixel_y": float(py), "uy": max(sample["uy"], following["uy"], 1.5), "confidence": min(sample["confidence"], following["confidence"]) * 0.72, "inferred": True, "method": "gap-interpolation", "notes": "short masked gap interpolated between visible curve segments"})
        expanded.sort(key=lambda sample: sample["pixel_x"])
        regularize_ambiguous_centers(expanded, config, bbox)
        smooth_series_samples(expanded, config, bbox, "curve")
        minimum_confidence = float(detection.get("minimum_output_confidence", 0.40))
        expanded = [sample for sample in expanded if float(sample.get("confidence", 0.0)) >= minimum_confidence]
        for index, sample in enumerate(expanded, 1):
            record = base_record(config, args.image)
            record.update({
                "series": series.get("name", "series"), "point_id": index,
                "inferred": sample["inferred"], "confidence": sample["confidence"],
                "method": sample.get("method", "gap-interpolation" if sample["inferred"] else "ridge-track"),
                "notes": sample.get("notes", ""),
            })
            add_xy(record, sample["pixel_x"], sample["pixel_y"], bbox, config, step / 2, sample["uy"])
            records.append(record)
            color = (0, 165, 255) if sample["inferred"] else (0, 255, 0)
            cv2.circle(overlay, (int(round(sample["pixel_x"])), int(round(sample["pixel_y"]))), 2, color, -1)
    final_frame = write_csv(records, args.output, bool(getattr(args, "details", False) or config.get("output", {}).get("details", False)), config, False)
    write_overlay(final_csv_overlay(image, final_frame, bbox, config, True), args.overlay)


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
    records: list[dict[str, Any]] = []
    for index, row in frame.iterrows():
        source = args.image or str(row.get("source_file", ""))
        record = base_record(config, source)
        for column in OUTPUT_COLUMNS:
            if column in frame.columns and pd.notna(row[column]):
                record[column] = row[column]
        px, py = float(row["pixel_x"]), float(row["pixel_y"])
        ux = finite_nonnegative(row.get("pixel_uncertainty_x", 0.5), 0.5)
        uy = finite_nonnegative(row.get("pixel_uncertainty_y", 0.5), 0.5)
        add_xy(record, px, py, bbox, config, ux, uy)
        record["_pixel_uncertainty_x"] = ux
        record["_pixel_uncertainty_y"] = uy
        record.setdefault("point_id", index + 1)
        record.setdefault("inferred", False)
        record["inferred"] = as_bool(record["inferred"])
        record.setdefault("confidence", float(config.get("smoothing", {}).get("manual_default_confidence", 0.78)) if not record["inferred"] else 0.6)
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

    for series_name in dict.fromkeys(str(record.get("series", "series")) for record in records):
        series_records = [record for record in records if str(record.get("series", "series")) == series_name]
        samples = [{
            "pixel_x": float(record["pixel_x"]), "pixel_y": float(record["pixel_y"]),
            "pixel_uncertainty_y": float(record.get("_pixel_uncertainty_y", 0.5)),
            "confidence": float(record.get("confidence", 0.78)),
            "inferred": as_bool(record.get("inferred", False)), "method": str(record.get("method", "manual-pixel")),
            "notes": str(record.get("notes", "")), "_record": record,
        } for record in series_records]
        manual_kind = str(config.get("smoothing", {}).get("manual_kind", "auto")).lower()
        smoothing_mode = "curve" if manual_kind == "curve" or (manual_kind == "auto" and len(samples) >= 8) else "points"
        smooth_series_samples(samples, config, bbox, smoothing_mode)
        enforce_auto_monotonic(samples, config, bbox)
        for sample in samples:
            record = sample["_record"]
            add_xy(record, sample["pixel_x"], sample["pixel_y"], bbox, config, float(record.get("_pixel_uncertainty_x", 0.5)), float(sample.get("pixel_uncertainty_y", 0.5)))
            record["notes"] = sample.get("notes", "")

    final_frame = write_csv(records, args.output, bool(getattr(args, "details", False) or config.get("output", {}).get("details", False)), config)
    if image is not None:
        write_overlay(final_csv_overlay(image, final_frame, bbox, config, bool(config.get("overlay", {}).get("connect_points", True))), args.overlay)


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
                "row": row_index, "column": column_index, "x": x_value, "y": y_value, "z": "" if distance > tolerance else z_value,
                "uncertainty_x": abs(axis_value(float(np.clip(x_fraction + 0.5 / columns, 0, 1)), config["x_axis"]) - x_value),
                "uncertainty_y": abs(axis_value(float(np.clip(y_fraction + 0.5 / rows, 0, 1)), config["y_axis"]) - y_value),
                "uncertainty_z": "" if distance > tolerance else max(abs(z_value - value) for value in z_neighbors),
                "pixel_x": px, "pixel_y": py, "inferred": False, "confidence": confidence,
                "method": "colorbar-nearest", "notes": "out-of-palette or annotation color" if distance > tolerance else "",
            })
            records.append(record)
            color = (0, 0, 255) if distance > tolerance else (0, 255, 0)
            cv2.circle(overlay, (int(round(px)), int(round(py))), 1, color, -1)
    final_frame = write_csv(records, args.output, bool(getattr(args, "details", False) or config.get("output", {}).get("details", False)), config)
    write_overlay(final_heatmap_overlay(image, final_frame, heat_bbox, config), args.overlay)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Digitize academic figure data into calibrated CSV values")
    subparsers = parser.add_subparsers(dest="mode", required=True)

    manual = subparsers.add_parser("manual", help="Map reviewed pixel observations to data coordinates")
    manual.add_argument("--config", required=True)
    manual.add_argument("--input", required=True)
    manual.add_argument("--output", required=True)
    manual.add_argument("--image")
    manual.add_argument("--overlay")
    manual.add_argument("--details", action="store_true", help="Keep diagnostic/provenance columns in CSV")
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
        command.add_argument("--details", action="store_true", help="Keep diagnostic/provenance columns in CSV")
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
