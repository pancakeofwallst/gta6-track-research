#!/usr/bin/env python3
"""Cross-check our learned Gellhorn courses against the game racetrack catalog."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np


REPO_ROOT = Path(__file__).resolve().parent.parent


def compare(catalog_dir: Path, empirical_library: Path, output: Path) -> None:
    library = json.loads(empirical_library.read_text(encoding="utf-8"))
    observed = []
    for track in library["tracks"][:4]:
        columns = track["columns"]
        points = np.asarray(
            [[row[columns.index("center_x_m")], row[columns.index("center_y_m")]] for row in track["samples"]],
            dtype=float,
        )
        observed.append((track["id"], float(track["length_m"]), points))
    routes = []
    for path in sorted((catalog_dir / "routes").glob("*.json")):
        resource = json.loads(path.read_text(encoding="utf-8"))
        for route in resource["routes"]:
            if route["primary"]:
                points = np.asarray([[row[7], row[8]] for row in route["samples"]], dtype=float)
                routes.append((resource["resource_hash"], route, points))
    report = {
        "schema": "gta6-racetrack-empirical-crosscheck-v1",
        "method": "Symmetric nearest-neighbour distance in XY between each game-derived empirical course and every primary game racetrack. Direction is the fraction of route steps advancing along the empirical station order.",
        "matches": {},
    }
    for identifier, length, empirical in observed:
        empirical_sample = empirical[:: max(1, len(empirical) // 500)]
        hits = []
        for resource_hash, route, route_points in routes:
            sampled = route_points[:: max(1, len(route_points) // 500)]
            distances = np.sqrt(((empirical_sample[:, None, :] - sampled[None, :, :]) ** 2).sum(axis=2))
            chamfer = (float(distances.min(axis=1).mean()) + float(distances.min(axis=0).mean())) / 2.0
            if chamfer > 120.0:
                continue
            stations = np.asarray([np.argmin(((empirical - point) ** 2).sum(axis=1)) for point in route_points])
            steps = np.diff(stations)
            steps = ((steps + len(empirical) // 2) % len(empirical)) - len(empirical) // 2
            direction = float(np.mean(steps > 0))
            hits.append(
                {
                    "resource_hash": resource_hash,
                    "route_type_hash": route["route_type_hash"],
                    "samples": len(route_points),
                    "closed_loop_length_m": route["geometry"]["closed_loop_length_m"],
                    "declared_width_median_m": route["geometry"]["declared_width_m"]["median"],
                    "checkpoints": route["counts"]["checkpoints"],
                    "symmetric_chamfer_m": round(chamfer, 3),
                    "fraction_steps_forward_along_empirical": round(direction, 4),
                }
            )
        hits.sort(key=lambda item: item["symmetric_chamfer_m"])
        report["matches"][identifier] = {"empirical_length_m": round(length, 3), "top_candidates": hits[:4]}
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"cross-checked {len(observed)} empirical Gellhorn courses against {len(routes)} primary catalog routes")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog-dir", type=Path, default=REPO_ROOT / "tracks/game_catalog")
    parser.add_argument("--empirical-library", type=Path, default=REPO_ROOT / "tracks/exported/track_library_core.json")
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "tracks/game_catalog/empirical_crosscheck.json")
    args = parser.parse_args()
    compare(args.catalog_dir, args.empirical_library, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
