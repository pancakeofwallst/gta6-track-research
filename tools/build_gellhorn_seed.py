#!/usr/bin/env python3
"""Build a Basic Loop racing-line prior from authored game recordings.

The four matching waypoint recordings contain two unique, near-identical
three-lap trajectories.  This tool extracts one steady closed lap from each
unique trajectory, aligns and averages them, then compares the resulting
racing line with the Basic Loop learned from our own recorded race.

It writes four offline artifacts under ``tracks/game_seeds``:

* ``gellhorn_basicloop_seed_report.json`` - extraction indices and diagnostics.
* ``gellhorn_basicloop_authored_prior.json`` - the consensus authored line,
  raw speed-like channel, diagnostics and provenance.  This is an analysis
  document, not loaded by RaceDirector.
* ``gellhorn_basicloop_authored_seed.json`` - a conservative runtime-format
  LearnedTrack seeded only from authored geometry and a calibrated relative
  speed profile.  Its widths stay tight around the authored line because the
  recording alone does not measure the walls.
* ``gellhorn_basicloop_enriched_seed.json`` - a runtime-format LearnedTrack
  that starts from the empirical one-race course and uses the authored line
  to widen the known driving corridor and the authored speed shape to refine
  the pace profile.

Nothing here reads or writes the game directory during normal operation; the
committed manifests/templates are the inputs.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RECORDINGS = (
    "613db64e51b16f04",
    "ae9707409f2cb90f",
    "b3fbf948ddf8730d",
    "9b5169afb8337f06",
)


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _smooth_periodic(values: np.ndarray, sigma_m: float, spacing_m: float) -> np.ndarray:
    """Circular Gaussian smooth; periodic because Basic Loop is a circuit."""
    count = len(values)
    radius = min(count // 2 - 1, int(math.ceil(3.0 * sigma_m / spacing_m)))
    offsets = np.arange(-radius, radius + 1) * spacing_m
    weights = np.exp(-0.5 * (offsets / sigma_m) ** 2)
    weights /= weights.sum()
    out = np.zeros_like(values, dtype=float)
    for offset, weight in zip(range(-radius, radius + 1), weights):
        out += weight * np.roll(values, -offset)
    return out


def _resample_closed(
    points: np.ndarray, step_m: float, scalar_channels: dict[str, np.ndarray] | None = None
) -> tuple[np.ndarray, dict[str, np.ndarray], float]:
    """Arc-length resample a closed sequence to uniform spacing."""
    closed = np.vstack([points, points[0]])
    segments = np.linalg.norm(np.diff(closed, axis=0), axis=1)
    stations = np.r_[0.0, np.cumsum(segments)]
    length = float(stations[-1])
    count = int(round(length / step_m))
    query = np.arange(count, dtype=float) * length / count
    result = np.column_stack(
        [np.interp(query, stations, closed[:, axis]) for axis in range(points.shape[1])]
    )
    resampled: dict[str, np.ndarray] = {}
    for name, values in (scalar_channels or {}).items():
        wrapped = np.r_[values, values[0]]
        resampled[name] = np.interp(query, stations, wrapped)
    return result, resampled, length


def _sample_periodic(points: np.ndarray, station_m: np.ndarray, length_m: float) -> np.ndarray:
    """Sample a uniformly spaced closed polyline at arbitrary arc stations."""
    count = len(points)
    step = length_m / count
    coordinate = np.mod(station_m, length_m) / step
    before = np.floor(coordinate).astype(int) % count
    after = (before + 1) % count
    fraction = (coordinate - np.floor(coordinate))[:, None]
    return points[before] * (1.0 - fraction) + points[after] * fraction


def _sample_periodic_scalar(
    values: np.ndarray, station_m: np.ndarray, length_m: float
) -> np.ndarray:
    count = len(values)
    step = length_m / count
    coordinate = np.mod(station_m, length_m) / step
    before = np.floor(coordinate).astype(int) % count
    after = (before + 1) % count
    fraction = coordinate - np.floor(coordinate)
    return values[before] * (1.0 - fraction) + values[after] * fraction


def _recording_xyz_speed(record: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    xyz = np.asarray([[p["x"], p["y"], p["z"]] for p in record["points"]], dtype=float)
    speed = np.asarray([p["channel_b"] for p in record["points"]], dtype=float)
    return xyz, speed


def _group_unique_recordings(
    candidates: dict[str, dict[str, Any]], requested: tuple[str, ...]
) -> list[dict[str, Any]]:
    """Group exact channel-profile duplicates whose interior geometry agrees."""
    records = [candidates[name] for name in requested]
    remaining = {record["id"]: record for record in records}
    groups: list[dict[str, Any]] = []
    for canonical_id in sorted(remaining):
        if canonical_id not in remaining:
            continue
        canonical = remaining.pop(canonical_id)
        xyz, speed = _recording_xyz_speed(canonical)
        duplicates: list[str] = []
        for other_id in sorted(list(remaining)):
            other = remaining[other_id]
            if other["point_count"] != canonical["point_count"]:
                continue
            other_xyz, other_speed = _recording_xyz_speed(other)
            if not np.allclose(other_speed, speed, rtol=0.0, atol=1e-12):
                continue
            # The duplicates differ only at their lead-in/out tips.  Comparing
            # the middle 90% avoids mistaking a shared speed table for a copy.
            trim = len(xyz) // 20
            interior = np.linalg.norm(xyz[trim:-trim] - other_xyz[trim:-trim], axis=1)
            if float(np.median(interior)) < 0.05 and float(np.max(interior)) < 0.05:
                duplicates.append(other_id)
                del remaining[other_id]
        groups.append(
            {
                "canonical_id": canonical_id,
                "duplicate_ids": duplicates,
                "record": canonical,
            }
        )
    return groups


def _extract_steady_lap(record: dict[str, Any], expected_laps: int) -> dict[str, Any]:
    """Find the closed, fully up-to-speed lap nearest the recording's middle."""
    xyz, speed = _recording_xyz_speed(record)
    count = len(xyz)
    fast_mps = float(np.percentile(speed, 90))
    steady_limit = 0.6 * fast_mps
    steady = np.flatnonzero(speed >= steady_limit)
    first = int(steady[0])
    last = int(steady[-1])
    expected_points = count / expected_laps
    centre = (count - 1) / 2.0
    best: tuple[float, int, int, float, float] | None = None
    for start in range(first, int(centre) + 1):
        for end in range(int(math.ceil(centre)), last + 1):
            span = end - start
            if not (0.8 * expected_points <= span <= 1.2 * expected_points):
                continue
            gap = float(np.linalg.norm(xyz[start] - xyz[end]))
            if gap > 8.0:
                continue
            speed_jump = abs(float(speed[start] - speed[end]))
            centre_offset = abs((start + end) / 2.0 - centre)
            score = gap + 0.25 * speed_jump + 0.04 * centre_offset
            if best is None or score < best[0]:
                best = (score, start, end, gap, speed_jump)
    if best is None:
        raise ValueError(f"no steady closed lap found in recording {record['id']}")
    _, start, end, gap, speed_jump = best
    # The final point repeats the first position closely; keep it only for
    # measuring closure and exclude it from the unique closed-lap samples.
    points = xyz[start:end]
    lap_speed = speed[start:end]
    polyline_length = float(np.linalg.norm(np.diff(xyz[start : end + 1], axis=0), axis=1).sum())
    return {
        "start_index": start,
        "end_index": end,
        "endpoint_gap_m": gap,
        "endpoint_speed_jump_mps": speed_jump,
        "polyline_length_m": polyline_length,
        "points": points,
        "speed_mps_like": lap_speed,
    }


def _observed_rows(track: dict[str, Any]) -> tuple[np.ndarray, list[str]]:
    names = [
        "s_m",
        "center_x_m",
        "center_y_m",
        "center_z_m",
        "width_negative_right_m",
        "width_positive_left_m",
        "tangent_x",
        "tangent_y",
        "normal_x",
        "normal_y",
        "pace_vcap_mps",
        "observed_ai_speed_mps",
    ]
    columns = track["columns"]
    rows = [[row[columns.index(name)] for name in names] for row in track["samples"]]
    return np.asarray(rows, dtype=float), names


def _align_laps(
    reference_points: np.ndarray,
    reference_speed: np.ndarray,
    reference_length: float,
    other_points: np.ndarray,
    other_speed: np.ndarray,
    other_length: float,
) -> tuple[np.ndarray, np.ndarray, float, float]:
    """Phase-align another closed lap to the reference start station."""
    reference_stations = np.arange(len(reference_points), dtype=float) * reference_length / len(reference_points)
    best_shift = 0.0
    best_score = float("inf")
    # The two recordings' steady-lap cuts start at different places around the
    # loop, so search the whole circumference, not a small start-line window.
    for shift in np.arange(-other_length / 2.0, other_length / 2.0, 0.25):
        candidate = _sample_periodic(other_points, reference_stations + shift, other_length)
        score = float(np.median(np.linalg.norm(candidate - reference_points, axis=1)))
        if score < best_score:
            best_score = score
            best_shift = float(shift)
    aligned_points = _sample_periodic(other_points, reference_stations + best_shift, other_length)
    aligned_speed = _sample_periodic_scalar(other_speed, reference_stations + best_shift, other_length)
    return aligned_points, aligned_speed, best_shift, best_score


def _runtime_seed(
    ident: str,
    name: str,
    note: str,
    points: np.ndarray,
    widths_right: np.ndarray,
    widths_left: np.ndarray,
    speeds: np.ndarray,
    observed_track: dict[str, Any],
) -> dict[str, Any]:
    closed = np.vstack([points, points[0]])
    length = float(np.linalg.norm(np.diff(closed, axis=0), axis=1).sum())
    spacing = length / len(points)
    checkpoints = [
        [float(point["x_m"]), float(point["y_m"]), float(point["z_m"])]
        for point in observed_track["checkpoints"]
    ]
    return {
        "version": 1,
        "id": ident,
        "name": name,
        "closed": True,
        "lengthM": length,
        "spacingM": spacing,
        "gripScale": float(observed_track.get("grip_scale", 1.0)),
        "formationSec": 0.0,
        "formationMps": 22.3,
        "drivers": int(observed_track.get("drivers", 0)),
        "laps": 3.0,
        "ambientVehicles": 0,
        "basePaceMps": float(observed_track.get("base_pace_mps", 0.0)),
        "drive": True,
        "note": note,
        "models": [],
        "checkpoints": checkpoints,
        "columns": "x, y, z, width 1, width 2, base AI speed",
        "samples": [
            [
                float(points[i, 0]),
                float(points[i, 1]),
                float(points[i, 2]),
                float(widths_right[i]),
                float(widths_left[i]),
                float(speeds[i]),
            ]
            for i in range(len(points))
        ],
    }


def build(candidates_path: Path, observed_library_path: Path, observed_id: str, output_dir: Path) -> None:
    candidates = {record["id"]: record for record in _load_json(candidates_path)["recordings"]}
    library = _load_json(observed_library_path)
    observed_track = next(track for track in library["tracks"] if track["id"] == observed_id)
    observed, _ = _observed_rows(observed_track)
    observed_length = float(observed_track["length_m"])

    groups = _group_unique_recordings(candidates, DEFAULT_RECORDINGS)
    if len(groups) != 2:
        raise ValueError(f"expected two unique recordings, found {len(groups)}")

    prepared: list[dict[str, Any]] = []
    for group in groups:
        record = group["record"]
        expected_laps = int(round(float(record["length_m"]) / observed_length))
        lap = _extract_steady_lap(record, expected_laps)
        resampled, channels, raw_length = _resample_closed(
            lap["points"], 2.0, {"speed": lap["speed_mps_like"]}
        )
        prepared.append(
            {
                **group,
                "expected_laps": expected_laps,
                "lap": lap,
                "points": resampled,
                "speed": channels["speed"],
                "length": raw_length,
                "raw_length": raw_length,
            }
        )

    reference = prepared[0]
    aligned_points = [reference["points"]]
    aligned_speeds = [reference["speed"]]
    alignments = []
    for other in prepared[1:]:
        points, speed, shift, score = _align_laps(
            reference["points"],
            reference["speed"],
            reference["length"],
            other["points"],
            other["speed"],
            other["length"],
        )
        aligned_points.append(points)
        aligned_speeds.append(speed)
        alignments.append(
            {
                "reference": reference["canonical_id"],
                "recording": other["canonical_id"],
                "phase_shift_m": round(shift, 3),
                "residual_median_m": round(score, 3),
                "residual_p95_m": round(float(np.percentile(np.linalg.norm(points - reference["points"], axis=1), 95)), 3),
                "speed_correlation": round(float(np.corrcoef(reference["speed"], speed)[0, 1]), 4),
            }
        )
    consensus_points = np.mean(np.stack(aligned_points), axis=0)
    consensus_speed = np.mean(np.stack(aligned_speeds), axis=0)
    spacing = reference["length"] / len(consensus_points)
    consensus_points = np.column_stack(
        [_smooth_periodic(consensus_points[:, axis], 4.0, spacing) for axis in range(3)]
    )
    consensus_speed = _smooth_periodic(consensus_speed, 3.0, spacing)
    consensus_points, channels, consensus_length = _resample_closed(
        consensus_points, 2.0, {"speed": consensus_speed}
    )
    consensus_speed = channels["speed"]

    nearest = np.asarray(
        [int(np.argmin(((observed[:, 1:3] - point[:2]) ** 2).sum(axis=1))) for point in consensus_points]
    )
    nearest_distance = np.linalg.norm(consensus_points[:, :2] - observed[nearest, 1:3], axis=1)
    lateral = np.einsum("ij,ij->i", consensus_points[:, :2] - observed[nearest, 1:3], observed[nearest, 8:10])

    # Map the authored speed shape onto our learner's fastest-tenth speed
    # channel.  Scaling the means preserves the empirically seen minimum and
    # maximum almost exactly; clipping only removes small smoothing overshoots.
    empirical_speed = observed[nearest, 11]
    speed_scale = float(empirical_speed.mean() / consensus_speed.mean())
    calibrated_speed = np.clip(
        consensus_speed * speed_scale, float(empirical_speed.min()), float(empirical_speed.max())
    )

    # Put the authored path and empirical path on one station axis.  The
    # authored offset is evidence of drivable width: widen only toward the side
    # it actually reaches, then centre the corridor between its known edges.
    wrap_indices = np.flatnonzero(np.diff(nearest) < -len(observed) // 2)
    if len(wrap_indices) != 1:
        raise ValueError("authored line did not traverse the observed loop exactly once")
    # The authored recording has its own start station.  Roll the arrays to the
    # observed track's zero station so interpolation uses one consistent axis.
    first_after_wrap = int(wrap_indices[0] + 1)
    order = (np.arange(len(nearest)) + first_after_wrap) % len(nearest)
    lattice_station = np.arange(len(consensus_points), dtype=float) * (
        consensus_length / len(consensus_points)
    )
    ordered_station = np.mod(lattice_station[order] - lattice_station[order[0]], consensus_length)
    sort_order = np.argsort(ordered_station)
    ordered_station = ordered_station[sort_order]
    ordered_lateral = lateral[order][sort_order]
    ordered_speed = calibrated_speed[order][sort_order]
    wrapped_lateral = np.r_[ordered_lateral, ordered_lateral[0]]
    wrapped_speed = np.r_[ordered_speed, ordered_speed[0]]
    wrapped_station = np.r_[ordered_station, consensus_length]
    authored_offset = _smooth_periodic(
        np.interp(observed[:, 0], wrapped_station, wrapped_lateral), 4.0, float(observed[1, 0] - observed[0, 0])
    )
    authored_speed_on_observed = _smooth_periodic(
        np.interp(observed[:, 0], wrapped_station, wrapped_speed), 3.0, float(observed[1, 0] - observed[0, 0])
    )

    empirical_right = observed[:, 4]
    empirical_left = observed[:, 5]
    lower = np.minimum(-empirical_right, authored_offset)
    upper = np.maximum(empirical_left, authored_offset)
    centre_shift = (lower + upper) / 2.0
    enriched_widths = (upper - lower) / 2.0
    enriched_points = observed[:, 1:4].copy()
    enriched_points[:, :2] += centre_shift[:, None] * observed[:, 8:10]
    enriched_points = np.column_stack(
        [_smooth_periodic(enriched_points[:, axis], 2.0, float(observed[1, 0] - observed[0, 0])) for axis in range(3)]
    )
    enriched_points, enriched_channels, enriched_length = _resample_closed(
        enriched_points,
        2.0,
        {
            "width_right": _smooth_periodic(enriched_widths, 2.0, float(observed[1, 0] - observed[0, 0])),
            "speed": authored_speed_on_observed,
        },
    )
    # The runtime reader clamps widths to at least 2 m.  The measured corridor
    # is already wider than that everywhere on this track.
    enriched_width_right = np.maximum(2.0, enriched_channels["width_right"])
    enriched_speed = enriched_channels["speed"]

    right_expansion = np.maximum(0.0, -empirical_right - lower)
    left_expansion = np.maximum(0.0, upper - empirical_left)
    report = {
        "schema": "gta6-gellhorn-basicloop-seed-report-v1",
        "source_recording_candidates": str(candidates_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        "observed_track": observed_id,
        "unique_recordings": len(prepared),
        "recording_groups": [
            {
                "canonical_id": item["canonical_id"],
                "duplicate_ids": item["duplicate_ids"],
                "expected_laps": item["expected_laps"],
                "steady_lap_start_index": item["lap"]["start_index"],
                "steady_lap_end_index": item["lap"]["end_index"],
                "endpoint_gap_m": round(item["lap"]["endpoint_gap_m"], 3),
                "endpoint_speed_jump_mps": round(item["lap"]["endpoint_speed_jump_mps"], 3),
                "polyline_length_m": round(item["lap"]["polyline_length_m"], 3),
                "smoothed_length_m": round(item["length"], 3),
            }
            for item in prepared
        ],
        "group_alignments": alignments,
        "consensus_authored_line": {
            "length_m": round(consensus_length, 3),
            "sample_count": len(consensus_points),
            "spacing_m": round(consensus_length / len(consensus_points), 6),
            "raw_speed_min_mps": round(float(consensus_speed.min()), 3),
            "raw_speed_max_mps": round(float(consensus_speed.max()), 3),
            "raw_speed_mean_mps": round(float(consensus_speed.mean()), 3),
            "lateral_offset_from_observed_m": {
                "min": round(float(lateral.min()), 3),
                "median": round(float(np.median(lateral)), 3),
                "max": round(float(lateral.max()), 3),
            },
            "nearest_observed_center_distance_m": {
                "median": round(float(np.median(nearest_distance)), 3),
                "p95": round(float(np.percentile(nearest_distance, 95)), 3),
                "max": round(float(nearest_distance.max()), 3),
            },
        },
        "comparison_to_empirical": {
            "empirical_centerline_length_m": round(observed_length, 3),
            "recorded_lap_length_ratio": round(consensus_length / observed_length, 4),
            "raw_speed_vs_observed_fastest_tenth_correlation": round(
                float(np.corrcoef(consensus_speed, empirical_speed)[0, 1]), 4
            ),
            "speed_mean_scale_to_observed": round(speed_scale, 4),
            "calibrated_speed_vs_observed_rmse_mps": round(
                float(np.sqrt(np.mean((calibrated_speed - empirical_speed) ** 2))), 3
            ),
            "authored_position_outside_empirical_driven_corridor_fraction": round(
                float(np.mean((authored_offset < -empirical_right) | (authored_offset > empirical_left))), 4
            ),
            "maximum_extension_beyond_empirical_right_m": round(float(right_expansion.max()), 3),
            "maximum_extension_beyond_empirical_left_m": round(float(left_expansion.max()), 3),
            "corridor_width_before_m": {
                "min": round(float((empirical_right + empirical_left).min()), 3),
                "median": round(float(np.median(empirical_right + empirical_left)), 3),
                "max": round(float((empirical_right + empirical_left).max()), 3),
            },
            "corridor_width_after_m": {
                "min": round(float((upper - lower).min()), 3),
                "median": round(float(np.median(upper - lower)), 3),
                "max": round(float((upper - lower).max()), 3),
            },
            "corridor_center_shift_abs_m": {
                "median": round(float(np.median(np.abs(centre_shift))), 3),
                "max": round(float(np.max(np.abs(centre_shift))), 3),
            },
        },
    }

    prior = {
        "schema": "gta6-authored-gellhorn-basicloop-prior-v1",
        "layout_hypothesis": "gellhornraceway_basicloop",
        "caveat": "Layout match is established spatially by the observed Basic Loop; recording filenames are hashes and are not yet tied to the race menu definition.",
        "coordinate_convention": {
            "x": "game world x (m)",
            "y": "game world y (m)",
            "z": "game world z (m)",
            "speed_raw": "recording channel _0xE63580E5; relative m/s-like target",
            "speed_calibrated_ai_mps": "raw speed scaled to match our observed fastest-tenth channel on this track",
        },
        "method": "Keep one fully-up-to-speed closed lap per unique recording; de-duplicate exact channel copies; phase-align; circular Gaussian smooth (position 4 m, speed 3 m); resample at 2 m.",
        "recording_groups": report["recording_groups"],
        "consensus": {
            "length_m": round(consensus_length, 3),
            "spacing_m": round(consensus_length / len(consensus_points), 6),
            "columns": ["x", "y", "z", "speed_raw", "speed_calibrated_ai_mps"],
            "samples": [
                [
                    round(float(consensus_points[i, 0]), 4),
                    round(float(consensus_points[i, 1]), 4),
                    round(float(consensus_points[i, 2]), 4),
                    round(float(consensus_speed[i]), 4),
                    round(float(calibrated_speed[i]), 4),
                ]
                for i in range(len(consensus_points))
            ],
        },
        "comparison_to_empirical": report["comparison_to_empirical"],
    }

    authored_seed = _runtime_seed(
        "game_seed_gellhorn_basicloop_authored_v1",
        "Game-authored Basic Loop line",
        "game-authored line+speed; walls not measured",
        consensus_points,
        np.full(len(consensus_points), 2.0),
        np.full(len(consensus_points), 2.0),
        calibrated_speed,
        observed_track,
    )
    enriched_seed = _runtime_seed(
        "game_seed_gellhorn_basicloop_enriched_v1",
        "Game-seeded Basic Loop",
        "game-authored line+speed refined by one empirical race",
        enriched_points,
        enriched_width_right,
        enriched_width_right.copy(),
        enriched_speed,
        observed_track,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "gellhorn_basicloop_seed_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    (output_dir / "gellhorn_basicloop_authored_prior.json").write_text(
        json.dumps(prior, indent=2) + "\n", encoding="utf-8"
    )
    (output_dir / "gellhorn_basicloop_authored_seed.json").write_text(
        json.dumps(authored_seed, indent=2) + "\n", encoding="utf-8"
    )
    (output_dir / "gellhorn_basicloop_enriched_seed.json").write_text(
        json.dumps(enriched_seed, indent=2) + "\n", encoding="utf-8"
    )

    print(f"unique recordings: {len(prepared)} (from {len(DEFAULT_RECORDINGS)} candidates)")
    print(f"consensus authored lap: {consensus_length:.1f} m, {len(consensus_points)} samples")
    print(
        "authored line extends driven corridor by up to "
        f"{right_expansion.max():.1f} m right / {left_expansion.max():.1f} m left"
    )
    print(f"enriched runtime seed: {enriched_length:.1f} m, {len(enriched_points)} samples")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", type=Path, default=REPO_ROOT / "tracks/game_seeds/gellhorn_waypoint_candidates.json")
    parser.add_argument("--observed-library", type=Path, default=REPO_ROOT / "tracks/exported/track_library_core.json")
    parser.add_argument("--observed-id", default="course_-6823_2338_c13")
    parser.add_argument("--output-dir", type=Path, default=REPO_ROOT / "tracks/game_seeds")
    args = parser.parse_args()
    build(args.candidates, args.observed_library, args.observed_id, args.output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
