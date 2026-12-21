#!/usr/bin/env python3
"""Extract game-file track seed metadata with vicerpf (offline, read-only).

Inputs are the game's RPF9 archives. This tool does not attach to the game or
modify archives. It indexes named Gellhorn navmesh overrides and converts the
waypoint-recording archive to XML, then writes compact seed manifests under
``tracks/game_seeds``.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from typing import Any

import numpy as np


REPO_ROOT = Path(__file__).resolve().parent.parent
GELLHORN_BOUNDS = (-7600.0, -6200.0, 1500.0, 2900.0)


def _tiles(value: str) -> list[tuple[int, int]]:
    return [(int(x), int(y)) for x, y in re.findall(r"\[(\d+)\]\[(\d+)\]", value)]


def load_package_index(path: Path) -> tuple[list[str], dict[tuple[int, int], str], dict[str, list[tuple[int, int]]]]:
    index_lines: list[str] = []
    base_navmeshes: dict[tuple[int, int], str] = {}
    override_layouts: dict[str, list[tuple[int, int]]] = {}
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not line or line.startswith("#"):
            continue
        entry = line.split("\t", 1)[0]
        index_lines.append(entry)
        base = re.search(r"navmeshes(\d)\.rpf/navmesh\[(\d+)\]\[(\d+)\]\.znv$", entry)
        if base:
            base_navmeshes[(int(base.group(2)), int(base.group(3)))] = entry
        override = re.search(
            r"navmeshes_swaps\.rpf/(gellhornraceway_[^/]+?)_navmesh\[(\d+)\]\[(\d+)\]\.znv$",
            entry,
        )
        if override:
            override_layouts.setdefault(override.group(1), []).append(
                (int(override.group(2)), int(override.group(3)))
            )
    return index_lines, base_navmeshes, override_layouts


def write_navmesh_manifest(
    output: Path,
    index_lines: list[str],
    base_navmeshes: dict[tuple[int, int], str],
    override_layouts: dict[str, list[tuple[int, int]]],
) -> None:
    layouts: dict[str, Any] = {}
    for name in sorted(override_layouts):
        cells = sorted(override_layouts[name])
        layouts[name] = {
            "tile_count": len(cells),
            "tiles": [
                {
                    "x": x,
                    "y": y,
                    "world_box_x_m": [x * 128 - 32768, x * 128 - 32768 + 128],
                    "world_box_y_m": [y * 128 - 32768, y * 128 - 32768 + 128],
                    "game_override_entry": f"navmeshes.rpf/levels/americas/navmeshes/navmeshes_swaps.rpf/{name}_navmesh[{x}][{y}].znv",
                    "game_base_entry": base_navmeshes.get((x, y)),
                }
                for x, y in cells
            ],
        }
    document = {
        "schema": "gellhorn-game-navmesh-overrides-v1",
        "source": "game/navmeshes.rpf/levels/americas/navmeshes/navmeshes_swaps.rpf",
        "decode_hint": "vicerpf convert <entry> -o <out>; converted .znv becomes glTF (.glb)",
        "caveat": "Navmesh is navigation surface, not physical wall/collision geometry.",
        "layout_count": len(layouts),
        "override_file_count": sum(item["tile_count"] for item in layouts.values()),
        "layouts": layouts,
    }
    output.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


def _vector(text: str) -> list[float]:
    return [float(part) for part in text.split(",")]


def load_recording(path: Path) -> dict[str, Any] | None:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None
    array = next((child for child in root if len(child) > 0), None)
    if array is None:
        return None
    points: list[dict[str, float]] = []
    for item in array:
        fields = {element.tag.split("}")[-1]: element.text for element in item}
        try:
            xyz = _vector(fields["_0x32302F9A"])[:3]
            heading = float(fields["_0x3822A63D"])
            channel_a = float(fields["_0x1DCF3AFE"])
            channel_b = float(fields["_0xE63580E5"])
        except (KeyError, TypeError, ValueError):
            continue
        points.append(
            {
                "x": xyz[0],
                "y": xyz[1],
                "z": xyz[2],
                "heading_rad": heading,
                "channel_a": channel_a,
                "channel_b": channel_b,
            }
        )
    if not points:
        return None
    length = sum(
        math.sqrt(
            (b["x"] - a["x"]) ** 2
            + (b["y"] - a["y"]) ** 2
            + (b["z"] - a["z"]) ** 2
        )
        for a, b in zip(points, points[1:])
    )
    xs = [p["x"] for p in points]
    ys = [p["y"] for p in points]
    zs = [p["z"] for p in points]
    min_x, max_x, min_y, max_y = GELLHORN_BOUNDS
    inside = sum(min_x <= x <= max_x and min_y <= y <= max_y for x, y in zip(xs, ys))
    endpoint_gap = math.dist(
        (points[0]["x"], points[0]["y"], points[0]["z"]),
        (points[-1]["x"], points[-1]["y"], points[-1]["z"]),
    )
    return {
        "id": path.name.removesuffix(".zmt.xml"),
        "point_count": len(points),
        "length_m": round(length, 3),
        "closed_by_endpoints": endpoint_gap <= 20.0 and length > 100.0,
        "endpoint_gap_m": round(endpoint_gap, 3),
        "bounds_m": {
            "x_min": round(min(xs), 3),
            "x_max": round(max(xs), 3),
            "y_min": round(min(ys), 3),
            "y_max": round(max(ys), 3),
            "z_min": round(min(zs), 3),
            "z_max": round(max(zs), 3),
        },
        "gellhorn_fraction": round(inside / len(points), 4),
        "channel_a_min_max": [round(min(p["channel_a"] for p in points), 5), round(max(p["channel_a"] for p in points), 5)],
        "channel_b_min_max": [round(min(p["channel_b"] for p in points), 5), round(max(p["channel_b"] for p in points), 5)],
        "points": points,
    }


def extract_waypoints(xml_root: Path, output: Path) -> list[dict[str, Any]]:
    records = []
    for path in sorted(xml_root.rglob("*.zmt.xml")):
        record = load_recording(path)
        if record is not None:
            records.append(record)
    index = [{key: value for key, value in record.items() if key != "points"} for record in records]
    candidates = [record for record in records if record["gellhorn_fraction"] >= 0.8]
    (output / "waypoint_recording_index.json").write_text(
        json.dumps(
            {
                "schema": "gta6-waypoint-recording-index-v1",
                "source": "game/data.rpf/waypointrec.rpf",
                "recording_count": len(records),
                "gellhorn_candidate_count": len(candidates),
                "caveat": "Channel meanings are not fully verified; recordings are not yet tied to individual race variants.",
                "recordings": index,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (output / "gellhorn_waypoint_candidates.json").write_text(
        json.dumps(
            {
                "schema": "gta6-gellhorn-waypoint-candidates-v1",
                "source": "game/data.rpf/waypointrec.rpf",
                "candidate_count": len(candidates),
                "recordings": candidates,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    with (output / "gellhorn_waypoint_candidates.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["id", "points", "length_m", "closed", "endpoint_gap_m", "gellhorn_fraction", "x_min", "x_max", "y_min", "y_max", "z_min", "z_max"])
        for record in sorted(candidates, key=lambda item: -item["length_m"]):
            b = record["bounds_m"]
            writer.writerow([record["id"], record["point_count"], record["length_m"], record["closed_by_endpoints"], record["endpoint_gap_m"], record["gellhorn_fraction"], b["x_min"], b["x_max"], b["y_min"], b["y_max"], b["z_min"], b["z_max"]])
    return records


def _resample(points: np.ndarray, step_m: float = 2.0) -> np.ndarray:
    lengths = np.sqrt(((points[1:] - points[:-1]) ** 2).sum(axis=1))
    stations = np.r_[0.0, np.cumsum(lengths)]
    if stations[-1] <= 0.0:
        return points
    queries = np.arange(0.0, stations[-1] + step_m * 0.5, step_m)
    queries[-1] = min(queries[-1], stations[-1])
    return np.column_stack([np.interp(queries, stations, points[:, axis]) for axis in range(3)])


def _nearest_distances(source: np.ndarray, reference: np.ndarray) -> np.ndarray:
    distances = []
    for start in range(0, len(source), 128):
        chunk = source[start : start + 128]
        distances.extend(
            np.sqrt(((chunk[:, None, :] - reference[None, :, :]) ** 2).sum(axis=2))
            .min(axis=1)
            .tolist()
        )
    return np.asarray(distances, dtype=float)


def write_observed_comparison(
    output: Path,
    recordings: list[dict[str, Any]],
    observed_library: Path,
) -> None:
    if not observed_library.is_file():
        return
    library = json.loads(observed_library.read_text(encoding="utf-8"))
    observed = []
    for track in library.get("tracks", []):
        if track.get("kind") == "simulator_fixture":
            continue
        points = np.asarray([[row[1], row[2], row[3]] for row in track["samples"]], dtype=float)
        observed.append(
            {
                "id": track["id"],
                "kind": track["kind"],
                "length_m": float(track["length_m"]),
                "points": _resample(points),
            }
        )
    candidates = []
    for record in recordings:
        if record["length_m"] < 300.0:
            continue
        points = np.asarray([[p["x"], p["y"], p["z"]] for p in record["points"]], dtype=float)
        candidates.append(
            {
                "id": record["id"],
                "length_m": record["length_m"],
                "closed": record["closed_by_endpoints"],
                "points": _resample(points),
            }
        )
    pairs = []
    for candidate in candidates:
        for track in observed:
            forward = _nearest_distances(candidate["points"], track["points"])
            reverse = _nearest_distances(track["points"], candidate["points"])
            both = np.r_[forward, reverse]
            pairs.append(
                {
                    "candidate_id": candidate["id"],
                    "observed_id": track["id"],
                    "candidate_length_m": candidate["length_m"],
                    "observed_length_m": track["length_m"],
                    "length_ratio": round(candidate["length_m"] / track["length_m"], 4),
                    "symmetric_chamfer_m": round(float(both.mean()), 3),
                    "median_nearest_m": round(float(np.median(both)), 3),
                    "p95_nearest_m": round(float(np.percentile(both, 95)), 3),
                    "max_nearest_m": round(float(np.max(both)), 3),
                    "candidate_within_20m_fraction": round(float(np.mean(forward <= 20.0)), 4),
                    "observed_within_20m_fraction": round(float(np.mean(reverse <= 20.0)), 4),
                    "observed_within_10m_fraction": round(float(np.mean(reverse <= 10.0)), 4),
                }
            )
    best_by_observed = []
    for track in observed:
        matching = [pair for pair in pairs if pair["observed_id"] == track["id"]]
        if matching:
            best_by_observed.append(min(matching, key=lambda pair: pair["symmetric_chamfer_m"]))
    # Recordings that repeatedly cover the same observed route are a useful
    # consensus set, even when their total lengths include multiple laps.
    consensus = [
        pair
        for pair in pairs
        if pair["observed_within_10m_fraction"] >= 0.95 and pair["observed_within_20m_fraction"] >= 0.95
    ]
    document = {
        "schema": "game-seed-vs-observed-track-comparison-v1",
        "method": {
            "resampling_m": 2.0,
            "distance": "3D nearest-neighbour distances in both directions; Chamfer is the mean of both",
            "scope": "game-derived observed tracks only; simulator fixtures excluded",
        },
        "observed_track_count": len(observed),
        "candidate_count": len(candidates),
        "best_game_recording_per_observed_track": best_by_observed,
        "recordings_covering_at_least_95_percent_of_observed_within_10m": consensus,
        "all_pairs": sorted(pairs, key=lambda pair: pair["symmetric_chamfer_m"]),
    }
    output.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, default=REPO_ROOT / "cache/index/db9da748db578538.tsv")
    parser.add_argument("--waypoints-xml", type=Path, default=REPO_ROOT / "cache/waypointrec-converted")
    parser.add_argument("--observed-library", type=Path, default=REPO_ROOT / "tracks/exported/track_library.json")
    parser.add_argument("--output-dir", type=Path, default=REPO_ROOT / "tracks/game_seeds")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    index_lines, base, overrides = load_package_index(args.index)
    write_navmesh_manifest(args.output_dir / "gellhorn_navmesh_overrides.json", index_lines, base, overrides)
    records = extract_waypoints(args.waypoints_xml, args.output_dir)
    write_observed_comparison(args.output_dir / "comparison_to_observed.json", records, args.observed_library)
    print(f"indexed {sum(map(len, overrides.values()))} navmesh overrides across {len(overrides)} Gellhorn layouts")
    print(f"indexed {len(records)} waypoint recordings; {sum(r['gellhorn_fraction'] >= 0.8 for r in records)} Gellhorn candidates")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
