#!/usr/bin/env python3
"""Recover race menu descriptors from the decompiled race activity script.

This reads the brittle C-like listing from `vicerpf script`, follows simple
temporary assignments in function ``f_2308c``, and writes the event/group,
course, venue/series and race-format strings used to construct race entries.
It is intentionally limited to string metadata; it does not assign those
descriptors to geometry resource hashes.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from typing import Any


REPO_ROOT = Path(__file__).resolve().parent.parent
FIELD_NAMES = {
    "24": "event",
    "28": "course_or_track",
    "2c": "format",
    "30": "venue_or_series",
}


def _resolve(expression: str, environment: dict[str, dict[str, Any]]) -> dict[str, Any]:
    expression = expression.strip().rstrip(";")
    labelled = re.search(r"(-?\d+) /\* \"([^\"]+)\" \*/", expression)
    if labelled:
        return {"value": int(labelled.group(1)), "text": labelled.group(2), "expr": expression}
    text = re.search(r'/\* "([^"]+)" \*/', expression)
    if text:
        return {"value": None, "text": text.group(1), "expr": expression}
    if expression in environment:
        return environment[expression]
    if re.fullmatch(r"-?\d+(?:\.\d+)?f?", expression):
        return {"value": int(float(expression.rstrip("f"))), "text": None, "expr": expression}
    native = re.match(r"native\.f_2b042\((.+)\)", expression)
    if native:
        return _resolve(native.group(1), environment)
    native = re.match(r"native\.f_2b015\(&?(\w+),\s*(.*)\)", expression)
    if native:
        return _resolve(native.group(2), environment)
    return {"value": None, "text": None, "expr": expression}


def extract(script_path: Path, output: Path) -> None:
    source = script_path.read_text(encoding="utf-8", errors="ignore")
    start = source.index("var f_2308c(arg0)")
    following = re.search(r"\n(?:var|void|int|float|bool) f_[0-9a-f]+\(", source[start + 10 :])
    body = source[start : start + 10 + following.start()] if following else source[start:]
    environment: dict[str, dict[str, Any]] = {}
    events: list[dict[str, Any]] = []
    for line_number, line in enumerate(body.splitlines()):
        string_temp = re.match(r"\s*native\.f_2b015\(&(\w+),\s*(.*)\);", line)
        if string_temp:
            environment[string_temp.group(1)] = _resolve(string_temp.group(2), environment)
            continue
        assignment = re.match(r"\s*(t\d+)\s*=\s*(.*);", line)
        if assignment:
            environment[assignment.group(1)] = _resolve(assignment.group(2), environment)
            continue
        field = re.match(r"\s*([\w.]+)\.f_(34|24|28|2c|30|58)\s*=\s*([^;]+);", line)
        if field:
            resolved = _resolve(field.group(3), environment)
            events.append({"line": line_number, "receiver": field.group(1), "field": field.group(2), **resolved})

    # Each call to the menu builder reuses local_2.  A new f_30 write begins
    # the next local_2 record; other receiver temporaries are unique records.
    segments: list[list[dict[str, Any]]] = []
    for receiver in sorted({event["receiver"] for event in events}):
        selected = [event for event in events if event["receiver"] == receiver]
        if receiver == "local_2":
            starts = [index for index, event in enumerate(selected) if event["field"] == "30"]
            for position, begin in enumerate(starts):
                end = starts[position + 1] if position + 1 < len(starts) else len(selected)
                segment = selected[begin:end]
                if any(event["field"] == "34" for event in segment):
                    segments.append(segment)
        elif any(event["field"] == "34" for event in selected):
            segments.append(selected)

    records: list[tuple[int, dict[str, Any]]] = []
    for segment in segments:
        position = min(event["line"] for event in segment if event["field"] == "34")
        record: dict[str, Any] = {"source_line_offset_in_function": position}
        for event in segment:
            if event["field"] == "34":
                record["descriptor_id"] = event["value"]
            elif event["field"] in FIELD_NAMES and event["text"] is not None:
                record[FIELD_NAMES[event["field"]]] = event["text"]
            elif event["field"] == "58" and event["value"] is not None:
                record["unknown_numeric"] = event["value"]
        records.append((position, record))

    # Two demolition records put their strings through a pointer temporary the
    # simple resolver deliberately does not model.  Their constants sit next
    # to the other fields and are unambiguous in the listing.
    manual = {
        -64783868: {
            "event": "Ambrosia Raceway",
            "course_or_track": "Figure 8",
            "format": "Demolition Race",
        },
        -321533447: {
            "event": "Ambrosia Raceway",
            "course_or_track": "Oval",
            "format": "Demolition Race",
        },
    }
    descriptors = []
    for _, record in sorted(records):
        record.update(manual.get(record.get("descriptor_id"), {}))
        descriptors.append(record)

    groups: dict[str, list[str]] = {}
    for record in descriptors:
        if "event" in record and "course_or_track" in record:
            groups.setdefault(record["event"], []).append(record["course_or_track"])
    document = {
        "schema": "gta6-race-menu-descriptors-v1",
        "source": "scr_act_race program 0x3B87E6A5, decompiled function f_2308c",
        "method": "Follow temporary string/value assignments around writes to menu record fields; two pointer-resolved demolition records are completed from their adjacent constants.",
        "caveat": "These are menu descriptors, not a one-to-one geometry resource table. descriptor_id and unknown_numeric semantics are not decoded. Elimination entries omit some display fields in the listing.",
        "descriptor_count": len(descriptors),
        "events_with_courses": {name: courses for name, courses in sorted(groups.items())},
        "descriptors": descriptors,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    print(f"extracted {len(descriptors)} race menu descriptors in {len(groups)} named event groups")
    for name, courses in sorted(groups.items()):
        print(f"  {name}: {', '.join(courses)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", type=Path, default=REPO_ROOT / "cache/race-script.c")
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "tracks/game_catalog/race_menu_descriptors.json")
    args = parser.parse_args()
    extract(args.script, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
