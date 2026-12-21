#!/usr/bin/env python3
"""Decode the general GTA VI racetrack catalog into portable geometry.

Input is the read-only XML produced by converting
`pack/story000/story000.rpf/levels/americas/racetracks.rpf` with vicerpf.
The archive has 136 resources containing 196 route records.  Each record has
ordered cross-sections with a width, two edge points, a path point and a
tangent.  Some resources also contain shortcut/side routes and checkpoint
records.

Outputs under ``tracks/game_catalog``:

* ``catalog.json`` - counts, field validation and a per-resource index.
* ``route_index.csv`` - one summary row per route record.
* ``routes/<resource_hash>.json`` - normalized routes for that resource.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import statistics
from typing import Any
import xml.etree.ElementTree as ET


REPO_ROOT = Path(__file__).resolve().parent.parent

SAMPLE_FIELDS = {
    "declared_width": "_0x27476C14",
    "flag_0": "_0xA06BE906",
    "flag_1": "_0x513B2D67",
    "flag_2": "_0x60ACFCED",
    "flag_3": "_0x089F7773",
    "left_edge": "_0xB9387855",
    "right_edge": "_0xDC0E7F69",
    "path_point": "_0x8D2BCA72",
    "tangent": "_0xD0CD78FA",
}


def _tag(element: ET.Element) -> str:
    return element.tag.split("}")[-1]


def _find(element: ET.Element, tag: str) -> ET.Element | None:
    return next((child for child in element if _tag(child) == tag), None)


def _vec3(element: ET.Element | None) -> list[float] | None:
    if element is None or not (element.text or "").strip():
        return None
    values = [float(value) for value in element.text.strip().split(",")]
    if len(values) < 3:
        raise ValueError(f"expected vector text, got {element.text!r}")
    return values[:3]


def _optional_number(element: ET.Element | None) -> int | float | None:
    if element is None or not (element.text or "").strip():
        return None
    text = element.text.strip()
    try:
        return int(text, 0)
    except ValueError:
        return float(text.rstrip("f"))


def _optional_hex(element: ET.Element | None) -> str | None:
    if element is None or not (element.text or "").strip():
        return None
    return hex(int(element.text.strip(), 0))


def _distance(a: list[float], b: list[float]) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a[:3], b[:3])))


def _parse_checkpoint(item: ET.Element) -> dict[str, Any]:
    raw = {_tag(child): (child.text or "").strip() for child in item}
    position = _vec3(_find(item, "_0x6D629B08"))
    if position is None:
        raise ValueError("checkpoint has no position")
    checkpoint: dict[str, Any] = {
        "fields": raw,
        "position_xyz": position,
        "hash": _optional_hex(_find(item, "_0x284239B8")),
        "field_a": _optional_number(_find(item, "_0xDA9E8063")),
        "field_b": _optional_number(_find(item, "_0x6AB6EC57")),
    }
    if (secondary := _vec3(_find(item, "_0x6B14F4AE"))) is not None:
        checkpoint["position_secondary_xyz"] = secondary
    for name, tag in (
        ("index_a", "_0xEB124CDE"),
        ("index_b", "_0x36B5B7EE"),
        ("value", "_0xBBB2FDF8"),
        ("value_alt", "_0xEBF4BF9C"),
    ):
        value = _optional_number(_find(item, tag))
        if value is not None:
            checkpoint[name] = value
    label = _optional_hex(_find(item, "_0x5D801F15"))
    if label is not None:
        checkpoint["label_hash"] = label
    return checkpoint


def _parse_aux(item: ET.Element) -> dict[str, Any]:
    record: dict[str, Any] = {}
    for group in item:
        entries = []
        for entry in group:
            fields = {
                _tag(child): (_optional_hex(child) if _tag(child) == "_0x883A3502" else _optional_number(child))
                for child in entry
            }
            entries.append(fields)
        record[_tag(group)] = entries
    return record


def _parse_route(resource_hash: str, index: int, loop_flag: bool, item: ET.Element) -> dict[str, Any]:
    route_id = int((_find(item, "_0x0052A72C").text or "0").strip(), 0)
    sample_container = _find(item, "_0x92EC8EF2")
    if sample_container is None:
        raise ValueError("route has no samples")
    rows: list[list[float]] = []
    points: list[list[float]] = []
    declared_widths: list[float] = []
    spacing: list[float] = []
    all_flags_zero = True
    edge_width_error = 0.0
    tangent_alignment: list[float] = []
    left_edge_is_left = 0
    previous_point: list[float] | None = None
    for sample in sample_container:
        width = float((_find(sample, SAMPLE_FIELDS["declared_width"]).text or "").strip())
        left = _vec3(_find(sample, SAMPLE_FIELDS["left_edge"]))
        right = _vec3(_find(sample, SAMPLE_FIELDS["right_edge"]))
        point = _vec3(_find(sample, SAMPLE_FIELDS["path_point"]))
        tangent = _vec3(_find(sample, SAMPLE_FIELDS["tangent"]))
        if left is None or right is None or point is None or tangent is None:
            raise ValueError("route sample has a missing vector")
        flags = [int((_find(sample, SAMPLE_FIELDS[f"flag_{i}"]).text or "0").strip()) for i in range(4)]
        all_flags_zero = all_flags_zero and all(flag == 0 for flag in flags)
        edge_distance = _distance(left, right)
        edge_width_error = max(edge_width_error, abs(edge_distance - width))
        left_vector = [left[i] - point[i] for i in range(3)]
        right_vector = [right[i] - point[i] for i in range(3)]
        # A is normally the left edge: its projection on the tangent's left
        # normal is positive.  The tiny opposite count is rounding on samples
        # whose path point sits almost on an edge.
        normal_x, normal_y = -tangent[1], tangent[0]
        if left_vector[0] * normal_x + left_vector[1] * normal_y >= 0.0:
            left_edge_is_left += 1
        del right_vector
        rows.append([width, *left, *right, *point, *tangent])
        points.append(point)
        declared_widths.append(width)
        if previous_point is not None:
            delta = [point[i] - previous_point[i] for i in range(3)]
            segment = math.sqrt(sum(value * value for value in delta[:2]))
            spacing.append(segment)
            tangent_length = math.hypot(tangent[0], tangent[1])
            if segment > 1.0e-5 and tangent_length > 1.0e-5:
                tangent_alignment.append((delta[0] * tangent[0] + delta[1] * tangent[1]) / (segment * tangent_length))
        previous_point = point
    polyline_length = sum(spacing)
    endpoint_gap = _distance(points[0], points[-1])
    closed_by_geometry = endpoint_gap <= 20.0 and polyline_length > 100.0
    checkpoint_container = _find(item, "_0x9FABF565")
    checkpoints = [_parse_checkpoint(child) for child in checkpoint_container] if checkpoint_container is not None else []
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    zs = [point[2] for point in points]
    return {
        "schema": "gta6-racetrack-route-v1",
        "resource_hash": resource_hash,
        "route_index": index,
        "primary": index == 0,
        "resource_loop_flag": loop_flag,
        "route_type_hash": hex(route_id),
        "counts": {"samples": len(rows), "checkpoints": len(checkpoints)},
        "geometry": {
            "polyline_length_m": round(polyline_length, 6),
            "endpoint_gap_m": round(endpoint_gap, 6),
            "closed_by_geometry": closed_by_geometry,
            "closed_loop_length_m": round(polyline_length + endpoint_gap, 6) if closed_by_geometry else None,
            "bounds_min_xyz": [min(xs), min(ys), min(zs)],
            "bounds_max_xyz": [max(xs), max(ys), max(zs)],
            "declared_width_m": {
                "min": round(min(declared_widths), 6),
                "median": round(statistics.median(declared_widths), 6),
                "max": round(max(declared_widths), 6),
            },
            "sample_spacing_m": {
                "min": round(min(spacing), 6) if spacing else 0.0,
                "median": round(statistics.median(spacing), 6) if spacing else 0.0,
                "max": round(max(spacing), 6) if spacing else 0.0,
            },
        },
        "validation": {
            "all_four_sample_flags_are_zero": all_flags_zero,
            "max_abs_edge_distance_minus_declared_width_m": round(edge_width_error, 6),
            "left_edge_positive_normal_samples": left_edge_is_left,
            "tangent_alignment_dot_min": round(min(tangent_alignment), 6) if tangent_alignment else None,
            "tangent_alignment_dot_median": round(statistics.median(tangent_alignment), 6) if tangent_alignment else None,
            "tangent_alignment_dot_1pct": round(sorted(tangent_alignment)[max(0, int(len(tangent_alignment) * 0.01) - 1)], 6)
            if tangent_alignment
            else None,
        },
        "sample_columns": [
            "declared_width_m",
            "left_edge_x", "left_edge_y", "left_edge_z",
            "right_edge_x", "right_edge_y", "right_edge_z",
            "reference_path_x", "reference_path_y", "reference_path_z",
            "tangent_x", "tangent_y", "tangent_z",
        ],
        "samples": [[float(value) for value in row] for row in rows],
        "checkpoints": checkpoints,
    }


def _parse_resource(path: Path) -> dict[str, Any]:
    root = ET.parse(path).getroot()
    resource_hash = path.name.removesuffix(".zmt.xml")
    loop_flag = (_find(root, "_0xCDDF4AD3").text or "").strip().lower() == "true"
    route_container = _find(root, "_0xF772A4F4")
    if route_container is None:
        raise ValueError(f"{path} has no route array")
    routes = [
        _parse_route(resource_hash, index, loop_flag, item)
        for index, item in enumerate(route_container)
    ]
    aux_container = _find(root, "_0xA1656224")
    aux = [_parse_aux(item) for item in aux_container] if aux_container is not None else []
    return {
        "schema": "gta6-racetrack-resource-v1",
        "source_archive": "story000.rpf/levels/americas/racetracks.rpf",
        "source_entry": f"{resource_hash}.zmt",
        "resource_hash": resource_hash,
        "resource_loop_flag": loop_flag,
        "routes": routes,
        "aux_records": aux,
    }


def extract(xml_root: Path, output_dir: Path) -> None:
    files = sorted(xml_root.rglob("*.zmt.xml"))
    if not files:
        raise ValueError(f"no decoded racetrack XML under {xml_root}")
    routes_dir = output_dir / "routes"
    routes_dir.mkdir(parents=True, exist_ok=True)
    resource_index: list[dict[str, Any]] = []
    index_rows: list[dict[str, Any]] = []
    total_samples = 0
    total_checkpoints = 0
    total_aux = 0
    type_counts: dict[str, int] = {}
    all_flags_zero = True
    max_width_error = 0.0
    width_error_summary = []
    min_alignment = 1.0
    for path in files:
        resource = _parse_resource(path)
        (routes_dir / f"{resource['resource_hash']}.json").write_text(
            json.dumps(resource, separators=(",", ":")), encoding="utf-8"
        )
        route_summaries = []
        for route in resource["routes"]:
            geometry = route["geometry"]
            counts = route["counts"]
            validation = route["validation"]
            total_samples += counts["samples"]
            total_checkpoints += counts["checkpoints"]
            type_counts[route["route_type_hash"]] = type_counts.get(route["route_type_hash"], 0) + 1
            all_flags_zero = all_flags_zero and validation["all_four_sample_flags_are_zero"]
            max_width_error = max(max_width_error, validation["max_abs_edge_distance_minus_declared_width_m"])
            for sample in route["samples"]:
                width_error_summary.append(abs(_distance(sample[1:4], sample[4:7]) - sample[0]))
            if validation["tangent_alignment_dot_min"] is not None:
                min_alignment = min(min_alignment, validation["tangent_alignment_dot_min"])
            row = {
                "resource_hash": resource["resource_hash"],
                "route_index": route["route_index"],
                "primary": route["primary"],
                "route_type_hash": route["route_type_hash"],
                "resource_loop_flag": route["resource_loop_flag"],
                "closed_by_geometry": geometry["closed_by_geometry"],
                "samples": counts["samples"],
                "checkpoints": counts["checkpoints"],
                "polyline_length_m": geometry["polyline_length_m"],
                "endpoint_gap_m": geometry["endpoint_gap_m"],
                "closed_loop_length_m": geometry["closed_loop_length_m"],
                "declared_width_min_m": geometry["declared_width_m"]["min"],
                "declared_width_median_m": geometry["declared_width_m"]["median"],
                "declared_width_max_m": geometry["declared_width_m"]["max"],
                "x_min": geometry["bounds_min_xyz"][0],
                "y_min": geometry["bounds_min_xyz"][1],
                "z_min": geometry["bounds_min_xyz"][2],
                "x_max": geometry["bounds_max_xyz"][0],
                "y_max": geometry["bounds_max_xyz"][1],
                "z_max": geometry["bounds_max_xyz"][2],
            }
            index_rows.append(row)
            route_summaries.append({key: row[key] for key in (
                "route_index", "primary", "route_type_hash", "closed_by_geometry", "samples",
                "checkpoints", "polyline_length_m", "endpoint_gap_m", "closed_loop_length_m",
                "declared_width_min_m", "declared_width_median_m", "declared_width_max_m",
            )})
        total_aux += len(resource["aux_records"])
        resource_index.append({
            "resource_hash": resource["resource_hash"],
            "resource_loop_flag": resource["resource_loop_flag"],
            "route_count": len(resource["routes"]),
            "aux_record_count": len(resource["aux_records"]),
            "routes": route_summaries,
        })
    with (output_dir / "route_index.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(index_rows[0]))
        writer.writeheader()
        writer.writerows(index_rows)
    primary = [row for row in index_rows if row["primary"]]
    catalog = {
        "schema": "gta6-racetrack-catalog-v1",
        "source": "game/pack/story000/story000.rpf/levels/americas/racetracks.rpf",
        "decoder": "vicerpf 0.9.4 archive -> XML; tools/extract_game_racetracks.py -> normalized JSON",
        "counts": {
            "resources": len(resource_index),
            "route_records": len(index_rows),
            "primary_routes": len(primary),
            "auxiliary_routes": len(index_rows) - len(primary),
            "aux_records": total_aux,
            "samples": total_samples,
            "checkpoints": total_checkpoints,
            "primary_closed_by_geometry": sum(row["closed_by_geometry"] for row in primary),
            "primary_point_to_point": sum(not row["closed_by_geometry"] for row in primary),
            "primary_resource_loop_flag_true": sum(row["resource_loop_flag"] for row in primary),
            "routes_with_detailed_checkpoints_gt_2": sum(row["checkpoints"] > 2 for row in index_rows),
        },
        "route_type_hash_counts_all_routes": dict(sorted(type_counts.items())),
        "interpretation": {
            "resource_loop_flag": "Root boolean; true for all 32 primary closed circuits and one degenerate short record. Still retain geometry closure as authoritative.",
            "samples": "Ordered road cross-sections. left_edge and right_edge bound the sampled ribbon; reference_path lies between them; tangent follows increasing sample order. declared_width usually equals the edge separation but has junction/anomaly exceptions, so both are retained.",
            "route_index": "Index 0 is the primary route in a resource. Later records are auxiliary/shortcut/side routes.",
            "route_type_hash": "Four-byte value stored in every record. Meaning is not yet decoded; five values occur.",
            "names": "Resource hashes are build-time name64 hashes and have not been mapped to display names. Raw localization and race menu descriptors are supplied separately.",
        },
        "validation": {
            "all_sample_flag_fields_zero": all_flags_zero,
            "maximum_abs_edge_distance_minus_declared_width_m": round(max_width_error, 6),
            "samples_edge_distance_within_0_05m_of_declared_width": sum(value <= 0.05 for value in width_error_summary),
            "samples_edge_distance_within_0_2m_of_declared_width": sum(value <= 0.2 for value in width_error_summary),
            "samples_edge_distance_within_1m_of_declared_width": sum(value <= 1.0 for value in width_error_summary),
            "minimum_tangent_delta_dot_including_tiny_segments": round(min_alignment, 6),
        },
        "resources": resource_index,
    }
    (output_dir / "catalog.json").write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    print(
        f"decoded {len(resource_index)} resources, {len(index_rows)} routes "
        f"({len(primary)} primary), {total_samples} cross-sections, {total_checkpoints} checkpoints"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xml-root", type=Path, default=REPO_ROOT / "cache/racetracks-converted")
    parser.add_argument("--output-dir", type=Path, default=REPO_ROOT / "tracks/game_catalog")
    args = parser.parse_args()
    extract(args.xml_root, args.output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
