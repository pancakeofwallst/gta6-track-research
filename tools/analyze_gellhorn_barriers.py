#!/usr/bin/env python3
"""Compare mapped Gellhorn barrier prop centres with Basic Loop corridors.

This is a coarse corroboration check.  `vicerpf map export` supplies archetype
centres but not rotations, so this does not reconstruct wall segments.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

import numpy as np


REPO_ROOT = Path(__file__).resolve().parent.parent


def analyze(world_map: Path, observed_library: Path, observed_id: str, prior: Path, output: Path) -> None:
    library = json.loads(observed_library.read_text(encoding="utf-8"))
    track = next(item for item in library["tracks"] if item["id"] == observed_id)
    columns = track["columns"]
    rows = np.asarray(track["samples"], dtype=float)
    centre = rows[:, [columns.index("center_x_m"), columns.index("center_y_m")]]
    normal = rows[:, [columns.index("normal_x"), columns.index("normal_y")]]
    right = rows[:, columns.index("width_negative_right_m")]
    left = rows[:, columns.index("width_positive_left_m")]

    mapped: list[dict[str, Any]] = []
    scanned = 0
    with world_map.open(newline="", encoding="utf-8", errors="ignore") as stream:
        for row in csv.DictReader(stream):
            scanned += 1
            model = row["model"]
            if row["layer"] != "hd" or not (
                "racing_barrier" in model or model == "lo_rtrk_02_metal_fence_01_cln"
            ):
                continue
            try:
                point = np.asarray([float(row["x"]), float(row["y"])], dtype=float)
            except ValueError:
                continue
            differences = centre - point
            nearest = int(np.argmin((differences * differences).sum(axis=1)))
            distance = float(np.linalg.norm(differences[nearest]))
            if distance > 20.0:
                continue
            lateral = float((point - centre[nearest]) @ normal[nearest])
            mapped.append(
                {
                    "model": model,
                    "centre_distance_m": distance,
                    "lateral_m": lateral,
                    "inside_driven_corridor": bool(-right[nearest] <= lateral <= left[nearest]),
                    "point": point,
                }
            )
    if not mapped:
        raise ValueError("no mapped barriers found near the selected track")

    consensus = json.loads(prior.read_text(encoding="utf-8"))["consensus"]
    authored = np.asarray([[row[0], row[1]] for row in consensus["samples"]], dtype=float)
    entity_centres_array = np.stack([item["point"] for item in mapped])
    distances: list[float] = []
    for start in range(0, len(authored), 64):
        chunk = authored[start : start + 64]
        distances.extend(
            np.sqrt(((chunk[:, None, :] - entity_centres_array[None, :, :]) ** 2).sum(axis=2)).min(axis=1).tolist()
        )
    authored_distance = np.asarray(distances)
    counts: dict[str, int] = {}
    for item in mapped:
        counts[item["model"]] = counts.get(item["model"], 0) + 1
    report = {
        "schema": "gta6-gellhorn-basicloop-barrier-props-v1",
        "source": "vicerpf map export from the game's map files",
        "scanned_entities": scanned,
        "observed_track": observed_id,
        "selection": "HD prop archetypes containing racing_barrier or lo_rtrk_02_metal_fence_01_cln, with centre within 20 m of the empirical centerline",
        "near_track_entity_count": len(mapped),
        "model_counts": dict(sorted(counts.items())),
        "entities_inside_empirical_driven_corridor": int(sum(item["inside_driven_corridor"] for item in mapped)),
        "authored_line_to_nearest_mapped_barrier_centre_m": {
            "min": round(float(authored_distance.min()), 3),
            "p5": round(float(np.percentile(authored_distance, 5)), 3),
            "median": round(float(np.median(authored_distance)), 3),
            "p95": round(float(np.percentile(authored_distance, 95)), 3),
        },
        "caveat": "Centres and archetypes only; rotations and collision shapes are absent. Not every barrier or wall is a prop. This corroborates placement but is not an exact wall reconstruction.",
    }
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        f"{len(mapped)} mapped HD barriers/fences near track; "
        f"{report['entities_inside_empirical_driven_corridor']} inside driven corridor; "
        f"authored line nearest centre {authored_distance.min():.2f} m"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world-map", type=Path, default=REPO_ROOT / "cache/world_map.csv")
    parser.add_argument("--observed-library", type=Path, default=REPO_ROOT / "tracks/exported/track_library_core.json")
    parser.add_argument("--observed-id", default="course_-6823_2338_c13")
    parser.add_argument("--prior", type=Path, default=REPO_ROOT / "tracks/game_seeds/gellhorn_basicloop_authored_prior.json")
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "tracks/game_seeds/gellhorn_barrier_prop_comparison.json")
    args = parser.parse_args()
    analyze(args.world_map, args.observed_library, args.observed_id, args.prior, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
