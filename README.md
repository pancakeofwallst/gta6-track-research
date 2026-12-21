# GTA VI racetrack and Gellhorn research bundle

This folder is a self-contained, read-only research snapshot extracted from
GTA VI Xbox Series build `1.0.2.1` for reviewing the Race AI track work. It
contains the general game racetrack catalog for all tracks as well as the
deeper Gellhorn-only study. No game executable or RPF archive is included, and
no archive was modified.

## Start here: what was decoded for all tracks

The general source is:

```text
pack/story000/story000.rpf/levels/americas/racetracks.rpf
```

It yields **136 track resources, 196 route records, 82,978 road cross-section
samples and 913 checkpoint records**. One hundred thirty-six records are
primary routes—one per resource—and 60 are auxiliary/shortcut/side routes.
The primary set contains **32 closed circuits and 104 point-to-point routes**.

Each cross-section stores a width-like scalar, left edge, right edge, a
reference path point between them, and a tangent. The normalizer preserves
those raw numeric relationships instead of flattening them into a guessed
centreline. The declared width agrees with distance between the edges within
0.05 m for 82.98% of samples and within 1 m for 97.06%; junction/anomalous
samples can differ, so both forms are retained.

Start with:

- `docs/ALL_RACETRACK_CATALOG.md` — complete schema, validation, groups and
  limits.
- `derived/racetrack_catalog/catalog.json` — totals, validation and a summary
  of every resource and route.
- `derived/racetrack_catalog/route_index.csv` — one row per route record.
- `derived/racetrack_catalog/routes/<resource_hash>.json` — normalized
  geometry for all routes in that resource.
- `derived/racetrack_catalog/race_menu_descriptors.json` — 41 event/menu
  descriptors recovered from the race program.
- `race/racetracks_xml/<resource_hash>.zmt.xml` — all 136 original XML
  conversions, retaining every field including flags, checkpoints and links.

### Hit 'n' Run VC and other recovered groups

The menu descriptor extraction recovers the nine **Hit 'n' Run VC** courses:

| Course | Venue field | Format |
| --- | --- | --- |
| Little Cuba Run | La Perle | Single-Lap Race |
| Shoreline | Salton | Point-to-Point Race |
| Port Cruise | Gloriana Key | Single-Lap Race |
| Rialto Run | Ocean Beach | Single-Lap Race |
| Airport Run | Salton | Point-to-Point Race |
| Mural Tour | La Perle | Single-Lap Race |
| Beach Blast | Ocean Beach | Multi-Lap Race |
| The Tunnel | Gloriana Key | Point-to-Point Race |
| Freeway Run | Salton | Point-to-Point Race |

The same file also recovers structured entries for Animal Crackers (eight
courses), Thrillbilly Mud Club Dirt Track and Oval, Ambrosia Raceway
demolition entries, and three Gellhorn race classes. Other race-related modes
and labels appear in the decoded race program and localization subset.

**Important mapping limit:** geometry resource hashes are build-time name64
hashes. They do not directly appear in any decoded reference, and the menu
descriptor numeric IDs are not those hashes. Thus all 136 route geometries are
decoded, and the Hit 'n' Run VC names/venues are decoded, but which anonymous
geometry hash belongs to each street-course display name is not yet joined.
`vicerpf refs` found no direct reference to the resource hashes. Human names
are only assigned where independently proven by our learned tracks.

### Cross-check with our learned Gellhorn courses

`derived/racetrack_catalog/empirical_crosscheck.json` shows each of our four
learned Gellhorn courses matches a forward/reverse resource pair:

| Empirical course | Forward resource | Chamfer | Reverse resource | Chamfer |
| --- | --- | ---: | --- | ---: |
| `gellhorn-v024-fit` | `ab5a8495e7cd49f2` | 2.58 m | `f62a3f1f9c10ffbf` | 2.87 m |
| `course_-6652_1983_c61` | `53f7f3124c50eeeb` | 3.31 m | `8488a282ae7b4b0c` | 3.91 m |
| `course_-6784_2386_c41` | `038615219542c8fb` | 2.58 m | `ad0028ec63786dbb` | 2.82 m |
| `course_-6823_2338_c13` | `0e577cf2939f8d71` | 1.60 m | `dd99990caeb82500` | 2.16 m |

Direction checks are exact: 100% of forward resource steps advance along the
empirical course and 0% of reverse resource steps do. This confirms that the
general registry contains the actual Gellhorn track shapes and that our
learner reconstructed them correctly.

## Vehicle grip metrics from car assets

The same archive pass decoded per-car handling and performance data for the
controller's other missing prior: how much lateral grip each model has before
its first observed race.

- `vehicles/source/vehiclehandling.zmt.xml`: 1,097 game handling records (319
  with plain model-like names), including mass/geometry and per-model traction
  curves under original schema tag hashes.
- `vehicles/source/vehicleperformancedata_nonwater.meta` and three companion
  meta files: plain XML road/water performance, road/off-road estimates and
  ratings, and 40 tyre/terrain compounds.
- `vehicles/catalog/vehicle_catalog.json`: joined identities and plain metrics
  for 206 road-going models.
- `vehicles/catalog/handling_numeric.json`: 121,424 flattened numeric values
  from the named handling records.
- `vehicles/catalog/grip_priors.json` and `.csv`: all 206 road models with raw
  metrics, physical lateral limits and candidate normalized grip scales.
- `vehicles/catalog/grip_analysis.json`: correlations, regressions, limits and
  validation checks.
- `vehicles/catalog/grip_conditions.json`: road/off-road, wetness,
  temperature, load and tyre-damage parameters from `tyredata.meta`.

The main direct metric is `maxGforceLateral` from the game's road performance
map. Its value is in g and corresponds to `maxGforceLateral * 9.80665` m/s² of
peak lateral acceleration. It ranges from 0.131 to 2.224 g across the 206
models. For familiar cars: Phoenix 1.251 g, Dominator 1.474, Buffalo6 1.546,
Elegy 1.655, Gauntlet4 1.712, Growler 1.921, Comet7 1.988, Furia 2.064 and
Emerus 2.224 g.

The raw handling fields `_0xEEC0C4FA` and `_0x7CE64D35` behave like high- and
low-limit traction-curve values. Across the 206 models they correlate 0.983
and 0.970 with the game's road lateral-traction estimate. A fitted formula
`-0.15694 + 0.623653*high + 0.434652*low` predicts that estimate with RMSE
0.0472 g and R²0.978. These neutral candidate names are retained because the
engine symbols for the obfuscated tags are not yet mapped.

For the existing controller, a candidate first-race prior is
`clamp(maxGforceLateral / 1.537, 0.80, 1.80)`; corner speed scales with its
square root. The 1.537 g divisor is the median of the 12 ordinary models seen
in v0.64, so the current ordinary-car prior remains near1.0 while Emerus gets
about1.447. This is a calibration choice and an offline prior only; no live
controller code was changed in this pass. The v0.64 online grip/slide counts
are too noisy to validate it directly. Full reasoning is in
`docs/VEHICLE_GRIP_FROM_ASSETS.md`.

The tyre asset does model changing conditions: separate road and loose-surface
curves, wet traction-loss/drag parameters, load sensitivity, a tyre
temperature drop-off model and punctured/burst grip reductions. For road
wet-loss parameters, default/average is 0.25, Track1 0.50, Track2 0.75,
Track3 1.0 and all-terrain 0.05--0.18. The game separately simulates vehicle
wetness (`VehWetnessAccumulationRate` in `weather.xml`). This proves the data
model supports condition-dependent grip. It does not yet prove that ordinary
dry Gellhorn races invoke it materially, which tyre preset each car uses, or
the exact engine force formula. `maxGforceLateral` is best treated as the
dry/standard baseline pending a controlled dry-versus-wet test.

`docs/RACING_PHYSICS_ASSET_MAP.md` maps the rest of the racing-relevant
physics. The performance table also supplies acceleration times and a
stopping-distance field that implies braking deceleration; `grip_priors` now
includes those derived envelopes alongside lateral g. Raw handling adds mass,
centre of mass, drag, flat-speed ceiling, gear ratios, RPM torque curves,
brakes, steering and suspension parameters. Mass and handling geometry affect
rotation/contact; engine/gearing mostly matter to launch and corner exit;
surface/material and oriented collision data remain the main unfinished
world-physics sources.

## Folder map

### `race/`

- `race_program_0x3B87E6A5.c`: 1.24 MB `vicerpf` C-like decompilation of the
  race activity script. It is not compilable source. It contains categories,
  course/format strings, menu structures, grid constants and waypoint-recording
  requests.
- `racetracks_xml/*.zmt.xml`: all 136 resources from the general racetrack
  registry, converted without altering fields.
- `waypoint_recordings/*.zmt.xml`: all 1,247 decoded waypoint recordings from
  `data.rpf/waypointrec.rpf`, including non-Gellhorn routes. Each point has
  xyz, heading and two scalar channels; filename/name and channel meanings are
  only partly resolved.

### `derived/racetrack_catalog/`

- `catalog.json`, `route_index.csv`, `routes/`: normalized all-track data.
- `race_menu_descriptors.json`: 41 structured descriptors in eight named
  event groups, including Hit 'n' Run VC.
- `race_localization.json`: 314 localized American-English entries referenced
  by decoded constants in the race script, with original label hashes and
  tables. This is a focused subset, not the full 44 MB language export.
- `empirical_crosscheck.json`: proof of the Gellhorn forward/reverse matches.
- `README.md`: concise field notes.

### `derived/game_seeds/` and `derived/empirical_tracks/`

This preserves the earlier Gellhorn deep study:

- Empirical fitted/learned tracks in `empirical_tracks/track_library_core.json`,
  including the four courses used in the cross-check.
- Four authored/reverse waypoint candidates from the 4 km Basic Loop group,
  de-duplicated to two unique trajectories.
- Authored-only and empirical+authored enriched `LearnedTrack` seeds,
  comparisons, barrier prop checks and native baked outputs.

### `map/`

- `world/gellhorn_region_entities.csv`: 24,180 world-map entities in the
  Gellhorn extract, with coordinates, archetype, model hash, layer and source
  `.zmap`. The 464 MB global map CSV is omitted.
- `navmesh/base_region/`: 49 converted base `.znv` tiles for Gellhorn.
- `navmesh/basicloop_overrides/`: 12 named Basic Loop overrides.
- `navmesh/fullloop_probe/`: one Full Loop override tile.
- `navmesh/diagnostics/`: base/override comparison images.
- `collision/local_probes/`: six decoded `.zdr` drawables. These are local
  archetype meshes, not world-placed walls; rotations are absent.

The new general racetrack geometry comes from `racetracks.rpf`, not the
Gellhorn-specific navmesh/collision map assets. Exact world collision for all
non-Gellhorn tracks has not been reconstructed.

### `tools/` and `docs/`

- `extract_game_racetracks.py`, `extract_race_menu_catalog.py` and
  `compare_racetrack_catalog.py` rebuild the all-track catalog and cross-check.
- The other four scripts reproduce the Gellhorn seed, waypoint/navmesh and
  barrier comparison work.
- Scripts retain original workspace `cache/` and `tracks/` paths; they are
  provenance/reproduction code for the workspace, not configured to regenerate
  this renamed share copy in place.
- `docs/ALL_RACETRACK_CATALOG.md` is the authoritative all-track method and
  findings note. `docs/GAME_FILE_TRACK_SOURCES.md` is the Gellhorn deep dive.
  `docs/VEHICLE_GRIP_FROM_ASSETS.md` covers vehicle grip and its limits.

## Limits and next work

- Do not call the reference point a measured centreline or assume the
  width-like scalar always equals edge separation. Keep the raw ribbon data.
- Do not equate the 41 descriptor records with 41 geometry resources; they use
  different numeric identifiers. The nine Hit 'n' Run VC names are mapped to
  venues/formats, not yet to resource hashes.
- The 1,247 waypoint recordings are a separate corpus, not the same thing as
  the 196 racetrack records. Only the four Gellhorn Basic Loop waypoint files
  have a strong established identity so far.
- The enriched Gellhorn runtime seed is offline-tested only; no live race has
  evaluated a game-authored or enriched seed.
- Static vehicle grip priors are extracted and fitted offline but not yet
  loaded by `CarGripBook` or the live controller. A controlled equal-class run
  is needed to calibrate and validate the normalization.
- Natural next steps are tracing the engine lookup from race descriptor to
  racetrack resource, deriving centreline/lane bounds from every edge ribbon,
  and validating those bounds before adding seeds to `RaceDirector`.

`MANIFEST.json` records byte sizes and SHA-256 digests for the bundled files.
The repository also retains the earlier narrower Gellhorn bundle in history.
