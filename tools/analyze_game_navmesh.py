#!/usr/bin/env python3
"""Measure Gellhorn navmesh coverage and Basic Loop override changes.

Inputs are the read-only GLBs produced by `vicerpf convert` (see
docs/GAME_FILE_TRACK_SOURCES.md).  No game archive is opened or changed here.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import struct
from typing import Any

import numpy as np
from PIL import Image, ImageDraw


REPO_ROOT = Path(__file__).resolve().parent.parent
TILE_M = 128
REGION_X = range(200, 207)
REGION_Y = range(270, 277)
PIXELS_PER_M = 4
PIXELS_PER_TILE = TILE_M * PIXELS_PER_M


def _read_glb(path: Path) -> tuple[np.ndarray, np.ndarray]:
    data = path.read_bytes()
    if data[:4] != b"glTF":
        raise ValueError(f"not a GLB: {path}")
    json_length = struct.unpack_from("<I", data, 12)[0]
    document = json.loads(data[20 : 20 + json_length])
    binary_offset = 20 + json_length
    binary_length = struct.unpack_from("<I", data, binary_offset)[0]
    binary = data[binary_offset + 8 : binary_offset + 8 + binary_length]

    primitive = document["meshes"][0]["primitives"][0]
    position_accessor = document["accessors"][primitive["attributes"]["POSITION"]]
    position_view = document["bufferViews"][position_accessor["bufferView"]]
    positions = np.frombuffer(
        binary,
        dtype="<f4",
        count=position_accessor["count"] * 3,
        offset=position_view.get("byteOffset", 0),
    ).reshape(-1, 3)

    index_accessor = document["accessors"][primitive["indices"]]
    index_view = document["bufferViews"][index_accessor["bufferView"]]
    dtype = "<u4" if index_accessor["componentType"] == 5125 else "<u2"
    indices = np.frombuffer(
        binary,
        dtype=dtype,
        count=index_accessor["count"],
        offset=index_view.get("byteOffset", 0),
    )
    return positions.astype(float), indices


def _tile_key(path: Path) -> tuple[int, int]:
    match = re.search(r"\[(\d+)\]\[(\d+)\]", path.name)
    if match is None:
        raise ValueError(f"no tile indices in {path.name}")
    return int(match.group(1)), int(match.group(2))


def _tile_mask(positions: np.ndarray, indices: np.ndarray) -> np.ndarray:
    """Rasterise the horizontal footprint of a tile's triangles."""
    image = Image.new("L", (PIXELS_PER_TILE, PIXELS_PER_TILE), 0)
    draw = ImageDraw.Draw(image)
    triangles = positions[indices.reshape(-1, 3)]
    # vicerpf writes RAGE (x, y-up, z) as glTF (x, y, -world_y).
    px = triangles[:, :, 0] * PIXELS_PER_M
    py = -triangles[:, :, 2] * PIXELS_PER_M
    # Localise to the tile's minimum corner (the archive name fixes that box).
    px -= math.floor(px.min() / PIXELS_PER_TILE) * PIXELS_PER_TILE
    py -= math.floor(py.min() / PIXELS_PER_TILE) * PIXELS_PER_TILE
    for triangle_x, triangle_y in zip(px, py):
        draw.polygon(list(zip(triangle_x, triangle_y)), fill=255)
    return np.asarray(image, dtype=np.uint8) > 0


def _projected_triangle_area_m2(positions: np.ndarray, indices: np.ndarray) -> float:
    """Sum of absolute horizontal triangle areas (not a union area)."""
    triangles = positions[indices.reshape(-1, 3)]
    x = triangles[:, :, 0]
    y = triangles[:, :, 2]
    cross = (x[:, 1] - x[:, 0]) * (y[:, 2] - y[:, 0]) - (x[:, 2] - x[:, 0]) * (y[:, 1] - y[:, 0])
    return float(np.abs(cross).sum() * 0.5)


def _covered(mask: np.ndarray, points: np.ndarray) -> float:
    origin_x = REGION_X.start * TILE_M - 32768
    origin_y = REGION_Y.start * TILE_M - 32768
    px = np.floor((points[:, 0] - origin_x) * PIXELS_PER_M).astype(int)
    py = np.floor((points[:, 1] - origin_y) * PIXELS_PER_M).astype(int)
    inside = (
        (px >= 0)
        & (px < mask.shape[1])
        & (py >= 0)
        & (py < mask.shape[0])
    )
    hit = np.zeros(len(points), dtype=bool)
    hit[inside] = mask[py[inside], px[inside]]
    return float(hit.mean())


def analyze(base_dir: Path, override_dir: Path, library_path: Path, candidates_path: Path, output: Path) -> None:
    base = {_tile_key(path): path for path in base_dir.rglob("*.glb")}
    overrides = {_tile_key(path): path for path in override_dir.rglob("*.glb")}
    expected = {(x, y) for x in REGION_X for y in REGION_Y}
    missing = expected - set(base)
    if missing:
        raise ValueError(f"base navmesh region is missing tiles: {sorted(missing)}")

    width = len(REGION_X) * PIXELS_PER_TILE
    height = len(REGION_Y) * PIXELS_PER_TILE
    base_mask = np.zeros((height, width), dtype=bool)
    for (tile_x, tile_y), path in base.items():
        positions, indices = _read_glb(path)
        row = tile_y - REGION_Y.start
        column = tile_x - REGION_X.start
        base_mask[
            row * PIXELS_PER_TILE : (row + 1) * PIXELS_PER_TILE,
            column * PIXELS_PER_TILE : (column + 1) * PIXELS_PER_TILE,
        ] = _tile_mask(positions, indices)

    overlay_mask = base_mask.copy()
    tile_reports: list[dict[str, Any]] = []
    total_base_area = 0.0
    total_override_area = 0.0
    total_added_pixels = 0
    total_removed_pixels = 0
    for (tile_x, tile_y), path in sorted(overrides.items()):
        positions, indices = _read_glb(path)
        base_positions, base_indices = _read_glb(base[(tile_x, tile_y)])
        mask = _tile_mask(positions, indices)
        base_tile_mask = _tile_mask(base_positions, base_indices)
        row = tile_y - REGION_Y.start
        column = tile_x - REGION_X.start
        overlay_mask[
            row * PIXELS_PER_TILE : (row + 1) * PIXELS_PER_TILE,
            column * PIXELS_PER_TILE : (column + 1) * PIXELS_PER_TILE,
        ] = mask
        added = int(np.count_nonzero(mask & ~base_tile_mask))
        removed = int(np.count_nonzero(base_tile_mask & ~mask))
        total_added_pixels += added
        total_removed_pixels += removed
        base_area = _projected_triangle_area_m2(base_positions, base_indices)
        override_area = _projected_triangle_area_m2(positions, indices)
        total_base_area += base_area
        total_override_area += override_area
        tile_reports.append(
            {
                "tile": [tile_x, tile_y],
                "base_vertices": len(base_positions),
                "override_vertices": len(positions),
                "base_triangle_indices": len(base_indices),
                "override_triangle_indices": len(indices),
                "raster_added_pixels_at_4px_per_m": added,
                "raster_removed_pixels_at_4px_per_m": removed,
                "raster_net_change_m2_at_raster_resolution": round((added - removed) / (PIXELS_PER_M**2), 3),
                "base_summed_projected_triangle_area_m2": round(base_area, 3),
                "override_summed_projected_triangle_area_m2": round(override_area, 3),
                "summed_projected_triangle_area_change_m2": round(override_area - base_area, 3),
            }
        )

    library = json.loads(library_path.read_text(encoding="utf-8"))
    observed_reports = []
    for track in library["tracks"]:
        if track.get("kind") == "simulator_fixture":
            continue
        points = np.asarray([[row[1], row[2], row[3]] for row in track["samples"]], dtype=float)
        observed_reports.append(
            {
                "id": track["id"],
                "points": len(points),
                "base_navmesh_covered_fraction": round(_covered(base_mask, points), 4),
                "basicloop_overlay_covered_fraction": round(_covered(overlay_mask, points), 4),
            }
        )

    candidates = json.loads(candidates_path.read_text(encoding="utf-8"))["recordings"]
    candidate_reports = []
    for record in candidates:
        points = np.asarray([[p["x"], p["y"], p["z"]] for p in record["points"]], dtype=float)
        candidate_reports.append(
            {
                "id": record["id"],
                "points": len(points),
                "length_m": record["length_m"],
                "base_fraction": round(_covered(base_mask, points), 4),
                "basicloop_fraction": round(_covered(overlay_mask, points), 4),
            }
        )

    document = {
        "schema": "game-navmesh-coverage-comparison-v2",
        "method": {
            "region_tiles_x": [REGION_X.start, REGION_X.stop - 1],
            "region_tiles_y": [REGION_Y.start, REGION_Y.stop - 1],
            "pixels_per_m": PIXELS_PER_M,
            "pixel_area_m2": 1.0 / (PIXELS_PER_M**2),
            "coverage": "Union occupancy of horizontal triangle footprints; Basic Loop override tiles replace their matching base tiles.",
            "area": "Sum of absolute horizontal triangle areas. It is a triangulation diagnostic, not a union; overlapping or layered triangles can make it exceed the tile footprint.",
        },
        "caveat": "Coverage outside the converted region is unknown; c61 extends beyond it. Raster coverage and projected triangle area do not test height or separate navigation layers.",
        "observed_tracks": observed_reports,
        "gellhorn_waypoint_candidates": candidate_reports,
        "basicloop_override": {
            "tile_count": len(tile_reports),
            "raster_added_pixels_total": total_added_pixels,
            "raster_removed_pixels_total": total_removed_pixels,
            "raster_added_area_m2_at_raster_resolution": round(total_added_pixels / (PIXELS_PER_M**2), 3),
            "raster_removed_area_m2_at_raster_resolution": round(total_removed_pixels / (PIXELS_PER_M**2), 3),
            "base_summed_projected_triangle_area_m2": round(total_base_area, 3),
            "override_summed_projected_triangle_area_m2": round(total_override_area, 3),
            "summed_projected_triangle_area_change_m2": round(total_override_area - total_base_area, 3),
            "tiles": tile_reports,
        },
    }
    output.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    print(
        f"raster coverage {PIXELS_PER_M} px/m; Basic Loop overlay "
        f"+{total_added_pixels / PIXELS_PER_M**2:.1f} / -{total_removed_pixels / PIXELS_PER_M**2:.1f} m2 "
        "at raster resolution"
    )
    print(
        f"summed projected triangle area change {total_override_area - total_base_area:.1f} m2 "
        f"over {len(tile_reports)} replaced tiles"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", type=Path, default=REPO_ROOT / "cache/gellhorn_nav_base_region")
    parser.add_argument("--override-dir", type=Path, default=REPO_ROOT / "cache/gellhorn_nav_basic")
    parser.add_argument("--observed-library", type=Path, default=REPO_ROOT / "tracks/exported/track_library_core.json")
    parser.add_argument("--candidates", type=Path, default=REPO_ROOT / "tracks/game_seeds/gellhorn_waypoint_candidates.json")
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "tracks/game_seeds/navmesh_coverage_comparison.json")
    args = parser.parse_args()
    analyze(args.base_dir, args.override_dir, args.observed_library, args.candidates, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
