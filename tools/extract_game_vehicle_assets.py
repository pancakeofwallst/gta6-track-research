#!/usr/bin/env python3
"""Extract and analyze GTA VI vehicle handling, performance and tyre metrics.

Inputs were read from the game with vicerpf and are kept under ``cache``:

* ``cache/vehiclehandling_probe/data.rpf/data/vehiclehandling.zmt.xml`` is the
  decoded per-model handling data (1,097 records).
* ``cache/vehicle_assets/*.meta`` are plain XML performance, ratings and tyre
  maps decoded from common.rpf.
* ``cache/vehicle_assets/model_names_hashed.json`` maps display/model keys to
  the low-32-bit model IDs the game reports to the probe.

The tool writes a portable catalog and a data-backed first-race grip prior.
It does not modify game files or the live controller.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import re
from typing import Any
import xml.etree.ElementTree as ET

import numpy as np


REPO_ROOT = Path(__file__).resolve().parent.parent
GRAVITY_MPS2 = 9.80665
SPEED_20MPH_MPS = 8.9408
SPEED_60MPH_MPS = 26.8224
TRACTION_HIGH = "_0xEDF48412/_0xBC174DC7/_0xEEC0C4FA/_0xEEC0C4FA"
TRACTION_LOW = "_0xEDF48412/_0xBC174DC7/_0x7CE64D35/_0x7CE64D35"
FLAT_MAX_SPEED = "_0x6FDD2F18/_0xB52D7A76/_0xB52D7A76"
FRONT_LENGTH = "_0xB4E0F8B0/_0x95D1533A/_0x95D1533A#1"
REAR_LENGTH = "_0xB4E0F8B0/_0x95D1533A/_0x95D1533A#2"


def _number(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _flatten_numeric(element: ET.Element, path: list[str], output: dict[str, float]) -> None:
    children = list(element)
    if not children:
        text = (element.text or "").strip()
        if not text or text.lower() in ("true", "false") or text.startswith("0x"):
            return
        if (re.fullmatch(r"[0-9a-fA-F ]+", text) and len(text) >= 8
                and " " not in text and "," not in text):
            return
        parts = [part.strip() for part in text.split(",")]
        if len(parts) > 1:
            values = [_number(part) for part in parts]
            if all(value is not None for value in values):
                for index, value in enumerate(values):
                    output["/".join(path + [f"{element.tag}#{index}"])] = float(value)
            return
        value = _number(text)
        if value is not None:
            output["/".join(path + [element.tag])] = value
        return
    item_index = 0
    for child in children:
        if child.tag == "Item":
            text = (child.text or "").strip()
            value = _number(text)
            if value is not None:
                output["/".join(path + [f"item#{item_index}"])] = value
                item_index += 1
            else:
                _flatten_numeric(child, path, output)
        else:
            _flatten_numeric(child, path + [child.tag], output)


def _parse_handling(path: Path) -> tuple[dict[str, dict[str, Any]], int]:
    root = ET.parse(path).getroot()
    records: dict[str, dict[str, Any]] = {}
    for item in list(next(iter(root))):
        name = None
        parent = None
        structs = None
        for child in item:
            if child.tag == "_0x93DB5464":
                name = (child.text or "").strip()
            elif child.tag == "_0x49A01A86":
                parent = (child.text or "").strip()
            elif child.tag == "_0x41C8DEC7":
                structs = child
        if not name or name.startswith("0x"):
            continue
        numeric: dict[str, float] = {}
        if structs is not None:
            for struct in structs:
                _flatten_numeric(struct, [struct.attrib.get("type", "?")], numeric)
        records[name.lower()] = {
            "source_name": name,
            "parent_hash": parent,
            "numeric_fields": numeric,
        }
    return records, len(list(next(iter(root))))


def _parse_performance(path: Path) -> dict[str, dict[str, float]]:
    root = ET.parse(path).getroot()
    records: dict[str, dict[str, float]] = {}
    for item in root.find("Map"):
        values = {
            child.tag: float(child.attrib["value"])
            for child in item
            if child.attrib.get("value") is not None
        }
        records[item.attrib["key"].lower()] = {
            "source_name": item.attrib["key"],
            "fields": values,
        }
    return records


def _parse_ratings(path: Path) -> dict[str, dict[str, Any]]:
    root = ET.parse(path).getroot()
    records: dict[str, dict[str, Any]] = {}
    for item in root.find("Map"):
        record: dict[str, Any] = {"source_name": item.attrib["key"]}
        for child in item:
            if len(child):
                record[child.tag] = {
                    leaf.tag: float(leaf.attrib["value"])
                    for leaf in child
                    if leaf.attrib.get("value") is not None
                }
            elif child.attrib.get("value") is not None:
                record[child.tag] = float(child.attrib["value"])
        records[item.attrib["key"].lower()] = record
    return records


def _parse_tyres(path: Path) -> dict[str, Any]:
    root = ET.parse(path).getroot()
    records = []
    for item in root.find("TyreDataEntries"):
        record: dict[str, Any] = {"key": item.attrib["key"]}
        for group in item:
            if len(group):
                record[group.tag] = {child.tag: float(child.attrib["value"]) for child in group}
            elif group.attrib.get("value") is not None:
                record[group.tag] = float(group.attrib["value"])
        records.append(record)
    return {
        "schema": "gta6-tyre-compounds-v1",
        "source": "common.rpf/data/vehicles/handling/tyredata.meta",
        "count": len(records),
        "entries": records,
    }


def _correlation(x: list[float], y: list[float]) -> float | None:
    a = np.asarray(x, dtype=float)
    b = np.asarray(y, dtype=float)
    if len(a) < 3 or np.std(a) < 1e-12 or np.std(b) < 1e-12:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def _regression(rows: list[dict[str, Any]], target: str, feature_names: tuple[str, ...]) -> dict[str, Any]:
    y = np.asarray([row[target] for row in rows], dtype=float)
    design = np.column_stack(
        [np.ones(len(rows))]
        + [np.asarray([row[name] if name in row else row["handling"][name] for row in rows], dtype=float)
           for name in feature_names]
    )
    coefficients = np.linalg.lstsq(design, y, rcond=None)[0]
    predicted = design @ coefficients
    residual = y - predicted
    return {
        "target": target,
        "features": list(feature_names),
        "intercept": round(float(coefficients[0]), 8),
        "coefficients": {name: round(float(value), 8) for name, value in zip(feature_names, coefficients[1:])},
        "rmse": round(float(np.sqrt(np.mean(residual * residual))), 8),
        "mae": round(float(np.mean(np.abs(residual))), 8),
        "max_abs_error": round(float(np.max(np.abs(residual))), 8),
        "r2": round(float(1.0 - np.sum(residual * residual) / np.sum((y - y.mean()) ** 2)), 8),
    }


def extract(handling_xml: Path, metadata_dir: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    handling, handling_source_records = _parse_handling(handling_xml)
    performance = _parse_performance(metadata_dir / "vehicleperformancedata_nonwater.meta")
    water = _parse_performance(metadata_dir / "vehicleperformancedata_water.meta")
    ratings = _parse_ratings(metadata_dir / "vehicleratingsandestimatesbase.meta")
    tyres = _parse_tyres(metadata_dir / "tyredata.meta")
    model_names = json.loads((metadata_dir / "model_names_hashed.json").read_text(encoding="utf-8"))
    id_by_name = {entry["name"].lower(): entry for entry in model_names}

    (output_dir / "tyre_compounds.json").write_text(json.dumps(tyres, indent=2) + "\n", encoding="utf-8")
    tyre_by_key = {record["key"]: record for record in tyres["entries"]}
    wet_examples = {
        key: {
            "road_wet_traction_loss_parameter": tyre_by_key[key]["roadPenalties"]["fWetTractionLoss"],
            "road_wet_drag_gain_parameter": tyre_by_key[key]["roadPenalties"]["fWetDragGain"],
            "road_peak_force_dry": tyre_by_key[key]["roadPerformance"]["fPeakForceCoefficient"],
            "offroad_wet_traction_loss_parameter": tyre_by_key[key]["offRoadPenalties"]["fWetTractionLoss"],
        }
        for key in ("default", "AverageA", "Track1A", "Track2A", "Track3A", "AllTerrain3A", "SuperBike", "MotocrossBike")
    }
    condition_summary = {
        "schema": "gta6-tyre-condition-parameters-v1",
        "source": "common.rpf/data/vehicles/handling/tyredata.meta",
        "compound_count": tyres["count"],
        "explicit_condition_axes": {
            "surface": {
                "roadPerformance": "Dry road force/slip curve: peak slip angle/ratio, adhesion limits, lateral/longitudinal multipliers and peak/sliding force coefficients.",
                "offRoadPerformance": "Separate loose/off-road force/slip curve.",
                "roadPenalties": "Road-material traction loss and rolling/sink/surface drag gains.",
                "offRoadPenalties": "Off-road material traction loss and drag gains.",
                "common_car_value": "Most car compounds use dry road peak force 1.78 and sliding force 1.74, but the common off-road curve is lower: peak 1.29 and sliding 1.39, with additional off-road traction-loss penalties.",
            },
            "water": {
                "fields": ["fWetTractionLoss", "fWetDragGain"],
                "range": "Road wet-traction-loss parameter spans 0.05 for all-terrain tyres to 1.0 for Track3; wet drag gain spans 0.35 to 1.0.",
                "formula_caveat": "The asset names identify these as loss/gain parameters. The engine transfer function that converts them into instantaneous lateral force was not recovered, so do not assume wet grip is literally 1-loss.",
            },
            "temperature": {
                "common_optimum_tyre_temp": 100.0,
                "common_optimum_range": 100.0,
                "grip_drop_off_with_temp": "0.01 for 39 compounds; 0.05 for PlaneTyre",
                "caveat": "A tyre-temperature model is parameterised in assets, but we have not logged tyre temperature or proven how strongly ordinary ambient weather moves it.",
            },
            "load": {
                "fields": ["fLoadSensitivity", "fLoadStability", "fLoadShapeVarianceScale", "fTractionStiffnessSpeedMult", "fTractionStiffnessSpeedCap"],
                "meaning": "Load-dependent deformation/stability and speed-dependent traction stiffness parameters exist per compound; exact engine equations are not decoded.",
            },
            "damage": {
                "fields": ["fPuncturedTyreGripReduction", "fBurstTyreGripReduction"],
                "values": "39 compounds store 0.3 punctured and 0.5 burst reductions.",
            },
        },
        "wet_parameter_examples": wet_examples,
        "runtime_wetness_evidence": [
            "common.rpf/data/levels/americas/weather.xml contains per-weather Rain and VehWetnessAccumulationRate values.",
            "common.rpf/data/timecycle/tc_mods_weather_modules.xml exposes temporal_wetness and separate accumulation/dry/soak rates.",
            "Independent 1.0.2.1 reverse-engineering in cache/VISE-source documents live CWeather wetness globals and a VEHICLE::_SET_VEHICLE_WET_LEVEL native taking a float per vehicle.",
            "Our dry-burst native captures show get_vehicle_wheel_traction returning 1.0, consistent with no wet or damaged-tyre penalty in those dry samples.",
        ],
        "not_yet_proven": [
            "Which tyre preset each car model uses, and whether any road car in the tested races used Track1/2/3 rather than the default/Average road profile.",
            "The exact instantaneous lateral-force multiplier produced by CWeather wetness or by tyredata wet parameters.",
            "Whether ambient rain/temperature during ordinary Leonida races changes grip enough to be observable relative to driver error and surface/contact effects.",
        ],
        "assessment": "Condition-dependent grip is real in the data model, especially tyre damage, road versus loose surface, and wet loss parameters. It is not yet demonstrated to be an active or material factor in the dry Gellhorn races. Keep maxGforceLateral as a dry/baseline grip prior and do not add weather scaling until measured in-game.",
    }
    (output_dir / "grip_conditions.json").write_text(json.dumps(condition_summary, indent=2) + "\n", encoding="utf-8")
    (output_dir / "handling_numeric.json").write_text(
        json.dumps({
            "schema": "gta6-vehicle-handling-numeric-v1",
            "source": "data.rpf/data/vehiclehandling.zmt converted by vicerpf 0.9.4",
            "caveat": "Field tags are original schema hex hashes; semantics are only identified where stated in the analysis.",
            "models": handling,
        }, separators=(",", ":")),
        encoding="utf-8",
    )

    names = sorted(set(performance) | set(water) | set(ratings) | {name for name in handling if name in ratings})
    catalog_models = []
    for name in names:
        identity = id_by_name.get(name)
        catalog_models.append({
            "key": name,
            "model_id32": identity["id32"] if identity else None,
            "hash64": identity["hash64"] if identity else None,
            "has_handling": name in handling,
            "nonwater_performance": performance.get(name),
            "water_performance": water.get(name),
            "ratings_and_estimates": ratings.get(name),
        })
    catalog = {
        "schema": "gta6-vehicle-asset-catalog-v1",
        "source_build": "GTA VI Xbox Series 1.0.2.1",
        "counts": {
            "model_name_manifest": len(model_names),
            "handling_source_records": handling_source_records,
            "named_handling_records": len(handling),
            "nonwater_performance": len(performance),
            "water_performance": len(water),
            "ratings_and_estimates": len(ratings),
            "tyre_compounds": tyres["count"],
            "models_with_name_id_and_handling": sum(bool(row["model_id32"] and row["has_handling"]) for row in catalog_models),
        },
        "sources": {
            "handling": "data.rpf/data/vehiclehandling.zmt",
            "road_performance": "common.rpf/data/vehicles/performance/vehicleperformancedata_nonwater.meta",
            "water_performance": "common.rpf/data/vehicles/performance/vehicleperformancedata_water.meta",
            "ratings": "common.rpf/data/vehicles/performance/vehicleratingsandestimatesbase.meta",
            "tyres": "common.rpf/data/vehicles/handling/tyredata.meta",
            "model_names": "vehicle_metadata.rpf/fbdbcf412c1e487f.zmt",
        },
        "models": catalog_models,
    }
    (output_dir / "vehicle_catalog.json").write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")

    rows: list[dict[str, Any]] = []
    for name in sorted(set(performance) & set(handling) & set(ratings)):
        road = performance[name]["fields"]
        estimated = ratings[name].get("estimatesRoad", {})
        rated = ratings[name].get("ratingsRoad", {})
        if not (road.get("maxGforceLateral", 0.0) > 0.1 and estimated.get("fAvgLatTraction", 0.0) > 0.1):
            continue
        numeric = handling[name]["numeric_fields"]
        if not all(key in numeric for key in (TRACTION_HIGH, TRACTION_LOW)):
            continue
        rows.append({
            "key": name,
            "source_name": handling[name]["source_name"],
            "model_id32": id_by_name.get(name, {}).get("id32"),
            "max_g": road["maxGforceLateral"],
            "roadest_avg_lat_g": estimated["fAvgLatTraction"],
            "roadest_corner_speed_mps": estimated["fCornerSpeed"],
            "ratings_road_handling": rated["fHandlingRating"],
            "performance": road,
            "ratings": ratings[name],
            "handling": {
                "mass_kg": numeric.get("_0xB4E0F8B0/_0x23762435/_0x23762435"),
                "drag_coefficient_candidate": numeric.get("_0xB4E0F8B0/_0x864AAADD/_0x864AAADD"),
                "centre_of_mass_y_candidate": numeric.get("_0xB4E0F8B0/_0x9044A6A6/_0x9044A6A6#1"),
                "centre_of_mass_z_candidate": numeric.get("_0xB4E0F8B0/_0x9044A6A6/_0x9044A6A6#2"),
                "traction_high_candidate": numeric[TRACTION_HIGH],
                "traction_low_candidate": numeric[TRACTION_LOW],
                "flat_max_speed_raw": numeric.get(FLAT_MAX_SPEED),
                "front_length_raw": numeric.get(FRONT_LENGTH),
                "rear_length_raw": numeric.get(REAR_LENGTH),
            },
        })
    max_g = [row["max_g"] for row in rows]
    lat_g = [row["roadest_avg_lat_g"] for row in rows]
    fleet_median_max_g = float(np.median(max_g))
    fleet_median_lat_g = float(np.median(lat_g))
    # The plan was calibrated on the ordinary mixed field. The v0.64 races
    # exposed 12 ordinary-car and 7 supercar models; their median maxG values
    # are 1.537 g and 2.003 g, and all 19 together have median 1.712 g.
    ordinary_field_reference_max_g = 1.537
    ordinary_field_reference_lat_g = 1.620
    for row in rows:
        performance_fields = row["performance"]
        braking_distance = performance_fields.get("brakingSixtyZero", 0.0)
        zero_sixty = performance_fields.get("accelZeroSixty", 0.0)
        zero_twenty = performance_fields.get("accelZeroTwenty", 0.0)
        row["derived"] = {
            "max_lateral_accel_mps2": row["max_g"] * GRAVITY_MPS2,
            "roadest_avg_lateral_accel_mps2": row["roadest_avg_lat_g"] * GRAVITY_MPS2,
            "implied_braking_decel_mps2": SPEED_60MPH_MPS * SPEED_60MPH_MPS / (2.0 * braking_distance) if braking_distance > 0.0 else None,
            "average_zero_to_60mph_accel_mps2": SPEED_60MPH_MPS / zero_sixty if zero_sixty > 0.0 else None,
            "average_zero_to_20mph_accel_mps2": SPEED_20MPH_MPS / zero_twenty if zero_twenty > 0.0 else None,
            "grip_scale_vs_fleet_median_max_g": row["max_g"] / fleet_median_max_g,
            "corner_speed_multiplier_vs_fleet_median": math.sqrt(row["max_g"] / fleet_median_max_g),
            "grip_scale_vs_v064_ordinary_median_max_g": row["max_g"] / ordinary_field_reference_max_g,
            "corner_speed_multiplier_vs_v064_ordinary_median": math.sqrt(row["max_g"] / ordinary_field_reference_max_g),
            "grip_scale_clamped_to_car_grip_book": min(1.8, max(0.8, row["max_g"] / ordinary_field_reference_max_g)),
        }

    correlations: dict[str, Any] = {}
    for target in ("max_g", "roadest_avg_lat_g", "roadest_corner_speed_mps", "ratings_road_handling"):
        correlations[target] = {
            "traction_high_candidate": _correlation([row["handling"]["traction_high_candidate"] for row in rows], [row[target] for row in rows]),
            "traction_low_candidate": _correlation([row["handling"]["traction_low_candidate"] for row in rows], [row[target] for row in rows]),
            "flat_max_speed_raw": _correlation([row["handling"]["flat_max_speed_raw"] for row in rows], [row[target] for row in rows]),
            "front_length_raw": _correlation([row["handling"]["front_length_raw"] for row in rows], [row[target] for row in rows]),
        }
    regressions = [
        _regression(rows, "roadest_avg_lat_g", ("traction_high_candidate",)),
        _regression(rows, "roadest_avg_lat_g", ("traction_high_candidate", "traction_low_candidate")),
        _regression(rows, "max_g", ("traction_high_candidate",)),
        _regression(rows, "roadest_corner_speed_mps", ("traction_high_candidate", "flat_max_speed_raw")),
    ]

    # The 19 models observed in the live v0.64 races provide an external sanity
    # check, but their learned values mix asset grip with individual incidents,
    # traffic and controller adjustments.
    observed_capture = REPO_ROOT / "native/captures/v064_2026-12-21_races2_3_live_snapshot/race_ai/car_grip.json"
    observed: list[dict[str, Any]] = []
    if observed_capture.is_file():
        by_id = {row["model_id32"]: row for row in rows if row["model_id32"]}
        for car in json.loads(observed_capture.read_text(encoding="utf-8"))["cars"]:
            row = by_id.get(car["model"].upper())
            total = car["held"] + car["slid"]
            observed.append({
                "model": car["model"].upper(),
                "name": row["key"] if row else None,
                "course": car["course"],
                "online_grip": car["grip"],
                "held": car["held"],
                "slid": car["slid"],
                "slide_fraction": car["slid"] / total if total else None,
                "max_g": row["max_g"] if row else None,
                "roadest_avg_lat_g": row["roadest_avg_lat_g"] if row else None,
                "traction_high_candidate": row["handling"]["traction_high_candidate"] if row else None,
            })

    # Six UI bars read by the user, supplied as an independent human-readable
    # label. A linear fit on six points is only a sanity check.
    ui_bars = {"elegy": 6.8, "chavosxs": 6.7, "buffalo6": 6.5, "emerus": 9.0, "furia": 8.4, "comet7": 8.2}
    by_key = {row["key"]: row for row in rows}
    ui_checks = []
    for name, value in ui_bars.items():
        row = by_key[name]
        ui_checks.append({
            "name": name,
            "reported_asphalt_handling_bar": value,
            "max_g": row["max_g"],
            "roadest_avg_lat_g": row["roadest_avg_lat_g"],
            "traction_high_candidate": row["handling"]["traction_high_candidate"],
            "ratings_road_handling": row["ratings_road_handling"],
        })

    analysis = {
        "schema": "gta6-vehicle-grip-analysis-v1",
        "road_model_count": len(rows),
        "units": {
            "max_g": "g; performance table field maxGforceLateral",
            "roadest_avg_lat_g": "g; ratings table estimatesRoad/fAvgLatTraction, inferred from magnitude and correlation",
            "lateral_accel_mps2": "g * 9.80665",
        },
        "reference_values": {
            "fleet_median_max_g": fleet_median_max_g,
            "fleet_median_roadest_avg_lat_g": fleet_median_lat_g,
            "v064_ordinary_race_12_model_median_max_g": ordinary_field_reference_max_g,
            "v064_ordinary_race_12_model_median_roadest_avg_lat_g": ordinary_field_reference_lat_g,
        },
        "recommended_prior": {
            "raw_metric": "maxGforceLateral",
            "physical_lateral_limit_mps2": "maxGforceLateral * 9.80665",
            "controller_scale_for_current_plan": "clamp(maxGforceLateral / 1.537, 0.80, 1.80)",
            "why": "maxGforceLateral is already a direct game-produced peak lateral-g metric per model; it spans 1.251-2.224 g on observed road models and linearly tracks the six known UI asphalt-handling bars best of the tested metrics.",
            "caveat": "1.537 g is the median of the 12 ordinary-race models observed in v0.64, chosen as the operational reference where the online learner starts at 1.0. All 19 observed models have median 1.712 g and the seven supercars alone 2.003 g. This normalization is a calibration choice, not a field read from a file.",
        },
        "field_correlations": correlations,
        "regressions": regressions,
        "observed_v064_sanity_check": {
            "caveat": "Online learned grip is feedback from sparse hold/slide events, not a clean measurement of intrinsic car grip. Do not fit asset priors directly to it.",
            "correlation_online_grip_vs_max_g": _correlation([row["max_g"] for row in observed if row["max_g"]], [row["online_grip"] for row in observed if row["max_g"]]),
            "correlation_slide_fraction_vs_max_g": _correlation([row["max_g"] for row in observed if row["max_g"]], [row["slide_fraction"] for row in observed if row["max_g"]]),
            "models": observed,
        },
        "user_read_ui_bar_sanity_check": {
            "caveat": "Six cars read by eye from in-game screenshots; mods or trim may affect displayed bars. Used only as an external direction check.",
            "rows": ui_checks,
        },
    }
    (output_dir / "grip_analysis.json").write_text(json.dumps(analysis, indent=2) + "\n", encoding="utf-8")
    (output_dir / "grip_priors.json").write_text(
        json.dumps({
            "schema": "gta6-vehicle-grip-priors-v1",
            "formula": analysis["recommended_prior"],
            "models": rows,
        }, indent=2) + "\n",
        encoding="utf-8",
    )
    with (output_dir / "grip_priors.csv").open("w", newline="", encoding="utf-8") as stream:
        fields = [
            "key", "source_name", "model_id32", "max_g", "max_lateral_accel_mps2",
            "roadest_avg_lat_g", "roadest_avg_lateral_accel_mps2", "implied_braking_decel_mps2",
            "average_zero_to_60mph_accel_mps2", "mass_kg", "traction_high_candidate",
            "traction_low_candidate", "flat_max_speed_raw", "topSpeed", "brakingSixtyZero",
            "turnRadius", "ratings_road_handling", "grip_scale_vs_fleet_median_max_g",
            "grip_scale_vs_v064_ordinary_median_max_g", "grip_scale_clamped_to_car_grip_book",
        ]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({
                "key": row["key"], "source_name": row["source_name"], "model_id32": row["model_id32"],
                "max_g": row["max_g"], "max_lateral_accel_mps2": row["derived"]["max_lateral_accel_mps2"],
                "roadest_avg_lat_g": row["roadest_avg_lat_g"],
                "roadest_avg_lateral_accel_mps2": row["derived"]["roadest_avg_lateral_accel_mps2"],
                "implied_braking_decel_mps2": row["derived"]["implied_braking_decel_mps2"],
                "average_zero_to_60mph_accel_mps2": row["derived"]["average_zero_to_60mph_accel_mps2"],
                "mass_kg": row["handling"]["mass_kg"],
                "traction_high_candidate": row["handling"]["traction_high_candidate"],
                "traction_low_candidate": row["handling"]["traction_low_candidate"],
                "flat_max_speed_raw": row["handling"]["flat_max_speed_raw"],
                "topSpeed": row["performance"]["topSpeed"], "brakingSixtyZero": row["performance"]["brakingSixtyZero"],
                "turnRadius": row["performance"]["turnRadius"],
                "ratings_road_handling": row["ratings_road_handling"],
                "grip_scale_vs_fleet_median_max_g": row["derived"]["grip_scale_vs_fleet_median_max_g"],
                "grip_scale_vs_v064_ordinary_median_max_g": row["derived"]["grip_scale_vs_v064_ordinary_median_max_g"],
                "grip_scale_clamped_to_car_grip_book": row["derived"]["grip_scale_clamped_to_car_grip_book"],
            })
    print(
        f"{handling_source_records} handling records ({len(handling)} named), {len(rows)} joined road models; "
        f"maxG median {fleet_median_max_g:.3f} g; traction-high correlation with road lat estimate "
        f"{correlations['roadest_avg_lat_g']['traction_high_candidate']:.4f}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handling-xml", type=Path, default=REPO_ROOT / "cache/vehiclehandling_probe/data.rpf/data/vehiclehandling.zmt.xml")
    parser.add_argument("--metadata-dir", type=Path, default=REPO_ROOT / "cache/vehicle_assets")
    parser.add_argument("--output-dir", type=Path, default=REPO_ROOT / "vehicles/game_catalog")
    args = parser.parse_args()
    extract(args.handling_xml, args.metadata_dir, args.output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
