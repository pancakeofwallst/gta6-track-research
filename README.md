# Gellhorn track research bundle

This folder is a self-contained, read-only research snapshot extracted from
GTA VI Xbox Series build `1.0.2.1` for reviewing the Race AI track-seeding work.
It contains decoded race and map assets plus the derived comparisons and seed
files. The game archives were not modified. No source game executable or RPF
archive is included.

## Read this first

The central question is how to give our racing-AI controller an accurate
Gellhorn track before spending several live races learning it from vehicle
positions. The useful findings so far are:

1. Four waypoint recording resources match our empirically learned Basic Loop,
   but they are **two unique trajectories duplicated**, not four independent
   samples. Each unique recording contains three loop traversals.
2. The clean-lap consensus is 1,334.4 m at 2 m spacing. Our learned Basic Loop
   is 1,348.7 m. The authored path sits from -7.97 m to +10.94 m laterally from
   the empirical centre. It reaches 3.72 m farther right and 4.06 m farther
   left than the corridor inferred from one observed race.
3. The smooth waypoint scalar channel behaves like speed. Its mean 38.85 is
   close to the empirical field pace 38.05 m/s and its shape correlates 0.830
   with our fastest-tenth speed channel. Units and exact game semantics remain
   inferred rather than decoded.
4. Seeding the native planner with that line plus the observed corridor widens
   median usable width from 8.4 m to 10.17 m (maximum 13.0 m to 17.06 m). The
   planner's baked line moves from 2.83 m to 1.97 m median distance from the
   authored line, and p95 distance falls from 7.84 m to 5.05 m. Aggregate speed
   plans barely change, so this is an improvement in line and braking shape.
5. Raw navmesh tiles cover almost whole terrain cells and appear layered. They
   are not road centrelines. For Basic Loop, the overlay removes about 49.94 m2
   of raster occupancy at 4 px/m; summed projected triangle area falls 69.61 m2
   across 12 replaced tiles, mostly in one tile. Most triangle churn is merely
   re-triangulation.
6. 183 mapped HD racing-barrier or metal-fence prop centres lie within 20 m of
   the empirical loop; none is inside the empirically driven corridor and the
   authored line stays at least 5.75 m from one of those centres. This is only
   coarse corroboration: the world-map export lacks prop rotations and does not
   contain every wall or collision surface.
7. The generated runtime seeds load and bake with the native C++ core. They
   have not been raced live. `RaceDirector` currently treats a loaded course as
   known and does not refine it with a later live race.

The detailed methodology, maps, tables and caveats are in
`docs/GAME_FILE_TRACK_SOURCES.md`. `derived/game_seeds/README.md` separates
runtime-format seeds from analysis JSON.

## Folder map

### `race/`

- `race_program_0x3B87E6A5.c`: 1.24 MB decompilation of the race activity
  script. It is a C-like `vicerpf script` listing, not compilable source. It
  contains course/menu names, rules, grid/paddock constants and
  `REQUEST_WAYPOINT_RECORDING` calls. Readable strings are in comments.
- `waypoint_recordings/*.zmt.xml`: all 1,247 decoded waypoint recordings from
  `data.rpf/waypointrec.rpf`, including non-Gellhorn routes. Each point has
  world xyz (`_0x32302F9A`), heading (`_0x3822A63D`), quantised channel
  `_0x1DCF3AFE`, and smooth speed-like channel `_0xE63580E5`. The recording
  filename is a 64-bit hash; its association with a menu course name has not
  been resolved. Other fields are flags/references whose semantics are not
  mapped.

### `map/world/`

- `gellhorn_region_entities.csv`: 24,180 decoded world-map entities whose
  centre is in the broad Gellhorn box, or whose archetype name contains
  Gellhorn/lo_rtrk. Columns are world x, y, z, model, model hash, layer, and
  source `.zmap` path. This is the relevant extract from a full 2,628,003-entity
  map export; the 464 MB global CSV is intentionally omitted.

### `map/navmesh/`

- `base_region/`: 49 converted `.znv` GLBs from base tiles X=200..206,
  Y=270..276.
- `basicloop_overrides/`: 12 converted GLBs for the named Basic Loop layout.
  These replace matching base tiles when evaluating the active layout.
- `fullloop_probe/`: one decoded Full Loop override tile demonstrating that
  other named layouts have distinct geometry.
- `diagnostics/diff.png`, `overrides.png`: visual rasters made during the first
  comparison; numerical conclusions come from the JSON reports, not pixels.
- GLBs are standard glTF binary meshes. For navmesh, world x = glTF x, world
  y = -glTF z, world z = glTF y. The tile name fixes a 128 m box. Geometry is
  navigation surface, not collision steel or a traced centreline.

### `map/collision/local_probes/`

Six decoded `.zdr` drawables: a Gellhorn barrier asset, full-loop barrier, race
overlay, raceway segment, alternate-loop barrier and long-loop barrier. They
are **local archetype meshes centred around their own origin**. Their world
placement/rotation is stored separately in `.zmap` files, so these GLBs must
not be overlaid directly on track coordinates. The `props` world-map CSV does
give centres, but not rotations. `pack/core_bvh4` `.zbdr` bounds exist in the
game but were not decoded by `vicerpf`.

### `derived/`

- `game_seeds/`: all comparison reports, the consensus authored prior, the two
  runtime-format `LearnedTrack` seeds, the seed report, barrier analysis,
  navmesh coverage analysis and recording manifests.
- `empirical_tracks/track_library_core.json`: our four game-derived courses
  (including the fitted original Gellhorn and three courses learned from live
  races), baked through the native core at 2 m spacing. The README and summary
  CSV explain columns. The empirical Basic Loop is
  `course_-6823_2338_c13`.
- `baked_seed_outputs.json`: exact native C++ output after loading both seeds
  and baking their paths/speed plans. This is the best machine-readable check
  of what each runtime seed currently produces.

### `tools/` and `docs/`

The four Python scripts reproduce the extraction/comparison outputs when run
in the original workspace (they reference original `cache/` and `tracks/`
paths). `docs/GAME_FILE_TRACK_SOURCES.md` is the authoritative narrative from
the workspace, with paths relative to that workspace rather than this copy.

## Important limits for a reviewer

- Do not treat the authored recording as a measured road centreline. It is a
  racing line and mostly lies at or beyond the edges of what native drivers
  revealed to our one-race learner.
- Do not treat the authored-only seed's 2 m half-width as a road measurement;
  it is deliberately tight because walls are unknown. The enriched seed uses
  empirically observed corridor widths plus the authored line as evidence of
  additional drivable extent.
- Do not infer speed units or controller target from `_0xE63580E5` without
  confirmation. Its calibration is empirical to our learner's fastest-tenth
  channel, not decoded game documentation.
- The other 28 Gellhorn-area recordings look partial, ambient or alternate.
  Spatial identification for Basic Loop is strong; filename-to-course hashes
  and checkpoint order are unresolved for other layouts.
- No live race has evaluated either generated seed. Offline speed caps look
  similar in aggregate to the existing course, but only a game run can reveal
  collisions, lane behavior, start behavior and actual lap pace.
- Useful next work includes decoding oriented collision placements or `.zbdr`,
  mapping recording hashes to course definitions, and adding a seed-refinement
  path between `RaceDirector` and `LearnedTrack`.

## Suggested review questions

1. Is the enriched-corridor construction sound for turning an authored racing
   line into a safe drivable interval, or could it permit an unsafe outer line?
2. Can oriented barrier/collision data replace or validate the inferred
   corridor widths and establish exact wall clearances?
3. How should a seeded `LearnedTrack` be refined—or rejected—after its first
   live race instead of being frozen as already known?
4. What is the most reliable way to map recording hashes, directions and
   checkpoint order to all 12 named Gellhorn layouts?
5. Are there better uses of the authored speed-like channel than empirical
   mean scaling, given that its physical units are not yet established?

`MANIFEST.json` records byte sizes and SHA-256 digests for every bundled file.
