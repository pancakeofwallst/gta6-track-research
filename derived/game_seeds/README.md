# Gellhorn game-file seeds

These files are derived offline from GTA VI `1.0.2.1` archives using the
read-only `vicerpf` extraction described in
`docs/GAME_FILE_TRACK_SOURCES.md`. No game archive is edited.

## Runtime-format seeds

Only these files use the `LearnedTrack` version-1 schema accepted by
`RaceDirector`:

- `gellhorn_basicloop_authored_seed.json` — the consensus line from two unique
  game-authored recordings. Half-widths are held at the readable minimum of
  2 m because the recordings do not measure the walls.
- `gellhorn_basicloop_enriched_seed.json` — the empirically observed Basic Loop
  corridor enlarged where the authored line proves the road extends, plus the
  calibrated authored speed shape. Checkpoints are the empirical course's four
  markers.

Do not point the live course directory at this whole folder. The other JSON
files are analysis documents and will be logged as rejected courses. Copy one
chosen runtime seed to an isolated live course directory when testing.

## Analysis and provenance

- `gellhorn_basicloop_authored_prior.json` — 667-sample consensus authored lap,
  both speed-like channels, and extraction provenance.
- `gellhorn_basicloop_seed_report.json` — de-duplication, steady-lap indices,
  alignment, speed calibration, and corridor comparison numbers.
- `gellhorn_navmesh_overrides.json` — all 342 named layout cells across the 12
  Gellhorn navigation overrides.
- `waypoint_recording_index.json`, `gellhorn_waypoint_candidates.json`, and
  `.csv` — 1,247 indexed recordings and the 32 inside the broad Gellhorn box.
- `comparison_to_observed.json` — Chamfer/nearest distances between recordings
  and the four game-derived empirical tracks.
- `navmesh_coverage_comparison.json` — 4 px/m occupancy and summed projected
  triangle-area diagnostics for the Basic Loop overlay.
- `gellhorn_barrier_prop_comparison.json` — coarse comparison of HD barrier
  prop centres with the two Basic Loop corridors.

## Rebuild

With the extracted caches present:

```powershell
python tools/extract_game_track_seeds.py
python tools/build_gellhorn_seed.py
python tools/analyze_game_navmesh.py
python tools/analyze_gellhorn_barriers.py
```

The last command needs `cache/world_map.csv` from `vicerpf map export`; the
converted GLB and XML caches supply the other tools. The seed builder and its
committed outputs are checked by `tests/test_build_gellhorn_seed.py`.
