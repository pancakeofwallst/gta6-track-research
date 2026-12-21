# Game-file sources for track seeding

This note covers data shipped inside the GTA VI `1.0.2.1` game files. It is
separate from `tracks/exported/`, which contains our fitted and previously
learned tracks. The purpose here is to find source geometry that can replace
or initialize the slow record-a-race learner.

All inspection below was read-only. `vicerpf` 0.9.4 (source commit
`ff06842177d06d436acea997b5746804cd092de4`) was built under
`cache/vicerpf-source`; extracted/converted copies were placed under `cache/`.
No game archive was changed.

## Game-authored track data that exists

### 1. Named Gellhorn course navmesh overrides

`navmeshes.rpf/levels/americas/navmeshes/navmeshes_swaps.rpf` contains
course-specific `.znv` navigation meshes. Names identify both the layout and
the 128 m world tile. There are 342 such Gellhorn override meshes:

| Layout | Override tiles |
| --- | ---: |
| `gellhornraceway_basicloop` | 12 |
| `gellhornraceway_shortloop` | 25 |
| `gellhornraceway_intermediateloop` | 35 |
| `gellhornraceway_longloop` | 72 |
| `gellhornraceway_fullloop` | 72 |
| `gellhornraceway_alternateloop` | 72 |
| `gellhornraceway_rallycrossclockwise` | 20 |
| `gellhornraceway_rallycrossanticlockwise` | 20 |
| `gellhornraceway_introduction` | 6 |
| `gellhornraceway_keepitpghubenabled` | 4 |
| `gellhornraceway_superbikeshubenabled` | 2 |
| `gellhornraceway_supercarshubenabled` | 2 |

Each has a companion `.zsp` in `spatial_swaps.rpf`. `vicerpf convert` already
decodes an individual `.znv` to glTF. For example,
`gellhornraceway_fullloop_navmesh[206][274].znv` decodes to 7,018 vertices and
37,293 triangle indices; the base `navmesh[206][274].znv` has 6,796 vertices
and 36,696 indices. The override therefore adds/changes the navigation surface
for that layout rather than merely repeating the base tile.

The tile name fixes its world box: `x = X*128 - 32768` and
`y = Y*128 - 32768`, each 128 m square. A seed extractor can overlay the active
override tiles on their base cells from `navmeshes0.rpf`--`navmeshes9.rpf`.
The resulting triangle set is game-authored per-layout road/navigation
geometry for all 12 known Gellhorn layouts.

**Limits:** a navmesh is a navigation surface, not a physical wall mesh. The
converted tiles each cover almost the whole 128 m tile box, including ground
beside the circuit, and their projected triangle sets appear layered. They do
not directly give a road centreline or a cross-section width. The override
identifies which navigation cells change for a layout, but the route still has
to be extracted from it. Exact barrier and curb geometry comes from collision
assets.

### 2. Race program and course definitions

The race program with script hash `0x3B87E6A5` is stored at:

```text
pack/story000/story000_script.rpf/6f50e302767e8a04.rpf/6f5a59b0b9e4fbbe.zscript
```

`vicerpf script` decompiled it to 1.24 MB of C-like output (`cache/race-script.c`):
1,125 functions, with readable race/category strings and native names. It
contains all menu/course definitions, race kinds, descriptions, class rules,
and Gellhorn layout names including Basic/Short/Intermediate/Long/Full Loop,
CCW variants, Rallycross, Supercars, Superbikes, Keep It PG, and Introduction.
It also contains explicit Gellhorn grid/paddock coordinate records and the
`REQUEST_WAYPOINT_RECORDING` calls associated with activity setup.

This is the metadata source for a course library: route identity, layout name,
race rules, grid anchors, formation setup, and which recording/resource hashes
belong to each event.

### 3. Waypoint recordings

`data.rpf/waypointrec.rpf` contains 1,247 `.zmt` resources. `vicerpf convert`
decodes every one to XML. Each recording is an ordered array of points with:

- world `x, y, z`;
- heading in approximately `[-pi, +pi]`;
- several scalar channels. In the matched Basic Loop recordings,
  `_0x1DCF3AFE` is quantised in increments of 1/64 and `_0xE63580E5` is its
  smooth, roughly 16.12-times expansion. The expansion behaves as a speed-like
  target (see the quantitative check below);
- per-point flags/reference fields whose exact meanings are not yet mapped.

Examples show that this is genuine trajectory data, not just names or static
markers:

- `veh_int_race.zmt` has 434 points and a 4,999 m polyline.
- `7523d633f6bdfbe0.zmt` has 178 points, is a closed 1,380.4 m loop, and spans
  z=16.0--24.6 m.
- 32 recordings have at least 80% of their points inside a broad Gellhorn
  bounding box. Several are duplicated or split into connected segments; one
  group is a ~4.0 km loop, another the 1.38 km loop above, plus shorter paths.

These are high-value seed candidates for reference paths and speed priors.
For Basic Loop the spatial match to our independently learned circuit is
strong. The recording filenames are still hashes and are not yet tied to the
race-menu course definition or completion trigger, so the match is established
by geometry rather than by an authoritative name link.

### 4. Physical level and barrier assets

`levels.rpf` contains Gellhorn-specific map/environment archives, including:

```text
levels.rpf/levels/americas/map/environment/island_01/lo_lowlands/lo_rtrk/lo_rtrk_merged.rpf/
    lo_rtrk_02_gellhorn_bbd_01.zdr ... lo_rtrk_02_gellhorn_bbd_011.zdr
```

and motorsport props/signage under `levels/americas/props/motorsport` and
`building/am_flags`. `vicerpf convert` decodes `.zdr` drawables to glTF. For
example, the local `lo_rtrk_02_barrier_full_loop_01.zdr` is a 75 m barrier
segment with bounds about 29.5 x 2.8 x 75 m, and
`lo_rtrk_02_race_overlay_bake.zdr` is a 14.5 x 14 m overlay. These are local
archetype meshes; their world placements and rotations come from `.zmap` map
files. The corresponding `pack/core_bvh4/.../*.zbdr` collision/BVH resources
exist too, but `vicerpf` does not decode that binary format.

A read-only `vicerpf map build/export` pass indexed 2,628,003 world-map
entities. Filtering Gellhorn-region HD racing-barrier and metal-fence props
found 183 entity centres within 20 m of the empirical Basic Loop, and none lay
inside the corridor the game's drivers used. This supports the authored line's
placement. The entity export has centres and archetype names but no rotations,
and not every wall is a prop, so it is not yet an exact collision boundary.

## Why this can accelerate learning

Today the learner starts with no course shape and must watch a race before it
can drive that layout. The game files offer three useful priors, with different
readiness levels:

1. **Waypoint lines and speed-like profiles are immediately useful when a
   recording matches.** For Basic Loop, an authored racing line and relative
   speed profile exist before any live recording. A recorded race is still
   needed to establish the grid, checkpoints, driven corridor, and car pace.
2. **Per-layout navigation overrides identify all 12 Gellhorn variants.**
   Their raw surface covers too much adjacent ground to serve as a centreline,
   but differences between layouts and the active tile set are useful
   constraints for a future route extractor.
3. **Collision geometry and race metadata.** Collision meshes provide the real
   barrier line and surface extent; the decompiled race program provides course
   identity, grid placement, and rules. This improves safety bounds and avoids
   learning layout constants through repeated crashes.

For unsupported or free-roam courses, the same approach can scan
`data.rpf/waypointrec.rpf` for a nearby closed/point-to-point path, propose a
course ID from ordered checkpoints, and use it as the initial path prior.

## Extraction work still needed

1. Extract drivable road bounds from oriented collision placements or the
   `.zbdr` bounds. The raw navmesh is too broad for a road cross-section, and
   the world-map prop export lacks rotations.
2. Resolve waypoint-recording name hashes and the `REQUEST_WAYPOINT_RECORDING`
   arguments to race/course definitions. Geometry confirms Basic Loop; other
   recordings still need identity and direction/checkpoint-order checks.
3. Integrate a seed into the live course directory and decide how a recorded
   race should refine it. The current `RaceDirector` treats any loaded course
   as already known and does not merge a later race back into it.
4. Confirm the speed-like channel's units and intended consumer in the game.
   Its relative shape calibrates well, but that is evidence rather than a
   decoded semantic definition.

The current `tracks/exported/` bundle remains useful as an empirical comparison
and for already-observed layouts, but it is not a substitute for these
game-authored sources.

## Comparison against our observed tracks (2026-12-21)

`tools/extract_game_track_seeds.py` writes the game seed indexes and the raw
recording comparison under `tracks/game_seeds/`:

- `gellhorn_navmesh_overrides.json`: all 342 named layout tiles and matching
  base cells.
- `waypoint_recording_index.json`: all 1,247 recordings with length, bounds,
  closedness, and Gellhorn-region fraction.
- `gellhorn_waypoint_candidates.json`: the 32 recordings with at least 80% of
  their points inside the broad Gellhorn box, including all point channels.
- `comparison_to_observed.json`: 2 m-resampled symmetric Chamfer/nearest
  distances against our four game-derived tracks.
- `navmesh_coverage_comparison.json`: written by
  `tools/analyze_game_navmesh.py`; raster coverage and projected triangle-area
  diagnostics for our tracks and the candidate recordings.

`tools/build_gellhorn_seed.py` then extracts, de-duplicates, aligns and smooths
the Basic Loop line. It writes:

- `gellhorn_basicloop_seed_report.json`: extraction indices, agreement metrics,
  speed calibration, and corridor changes.
- `gellhorn_basicloop_authored_prior.json`: the consensus authored lap, raw
  and calibrated speed-like channels, and provenance. This is an analysis
  document, not a `LearnedTrack`.
- `gellhorn_basicloop_authored_seed.json`: a runtime-format `LearnedTrack`
  using the authored line with tight 2 m half-widths because walls are not
  measured by the recording.
- `gellhorn_basicloop_enriched_seed.json`: a runtime-format `LearnedTrack`
  combining the empirical road corridor with the authored line and speed
  shape.
- `gellhorn_barrier_prop_comparison.json`: written by
  `tools/analyze_gellhorn_barriers.py` from a `vicerpf map export`; coarse
  placement check against HD racing-barrier and metal-fence prop centres.

### Strong match: two unique ~4 km trajectories seed Basic Loop

Four recording resources match the loop. They are **two unique authored
trajectories, each stored twice**, rather than four independent samples:

- `613db64e51b16f04` and `ae9707409f2cb90f` have identical point counts and
  scalar channels; only their first and last five points differ.
- `9b5169afb8337f06` and `b3fbf948ddf8730d` likewise differ only at their
  first and last nine points, with identical interior geometry and channels.

The full recordings total about 4 km and match our learned Basic Loop
`course_-6823_2338_c13` very strongly:

| Recording | Length | Ratio to our 1348.7 m loop | Symmetric Chamfer | Our loop within 10 m |
| --- | ---: | ---: | ---: | ---: |
| `ae9707409f2cb90f` | 3973.9 m | 2.947 | 6.24 m | 100% |
| `9b5169afb8337f06` | 3972.3 m | 2.945 | 6.37 m | 100% |
| `613db64e51b16f04` | 3999.6 m | 2.966 | 6.31 m | 100% |
| `b3fbf948ddf8730d` | 3996.6 m | 2.963 | 6.45 m | 100% |

The length ratio is approximately three laps. Each unique recording really
contains three traversals of the loop, with a slow launch on the first and a
slow finish on the last. The duplicate copies are not extra evidence. Every
point of our learned
Basic Loop is within 10 m of each recording, and 91.9--92.8% of each
recording lies within 20 m of our loop. This is direct evidence that our
recording learner reconstructed the actual circuit shape and that the game
already ships an authored trajectory for it.

`tools/build_gellhorn_seed.py` recovers the fully up-to-speed closed lap from
each unique recording and excludes the launch/finish ramps. The two extracted
polyline lengths are 1337.7 m and 1334.3 m. After a 57.622 m cyclic phase
alignment they agree to 0.953 m median residual (3.944 m at p95), and their
speed-like profiles correlate at 0.934. Their smoothed consensus is 1334.4 m
with 667 samples at 2 m spacing. It is 0.9894 times the empirical centreline's
1348.7 m length.

The consensus line sits between -7.97 m and +10.94 m laterally from the
empirical centreline: median nearest-centre distance 5.694 m, p95 7.897 m,
maximum 10.95 m. This is a racing line, not a road centreline. In fact 55.5%
of its samples lie strictly outside the 5th--95th-percentile corridor inferred
from one observed race, extending it by up to 3.72 m toward the negative-normal
edge and 4.06 m toward the positive-normal edge. That is valuable missing road
use: native drivers did not show the learner the full width.

The speed-like channel `_0xE63580E5` has a consensus range of 26.22--49.00
(mean 38.85). Its mean is close to the empirical race's 38.05 m/s field pace.
Before unit confirmation, this is a relative profile, not a measurement of our
controller's command. Across the same stations it correlates at 0.830 with
our empirical fastest-tenth speed channel. Scaling its mean by 1.3578 to that
channel (and clipping to its observed range) gives 35.8--62.8 m/s with 4.714
m/s RMSE. The learner-side semantic is therefore in reach; the raw channel is
not passed through as though it were already that statistic.

### What the seeds bake to in the native core

Both generated seeds load with `LearnedTrackFromJson` and bake with
`BakeLearnedPath`; `race_ai_track_export --learned-dir tracks/game_seeds`
exports 667 samples for the authored seed and 674 for the enriched seed. The
other JSON files in that folder are analysis documents and are correctly
reported as rejected course files, so copy only a chosen seed into a live
course directory.

The authored-only seed uses the consensus line as its centre with 2 m
half-widths. Its baked racing line stays within 0.50 m of the authored line
(the planner's 1.0 m vehicle half-width plus 0.5 m edge margin leaves a 0.5 m
range). This is conservative about walls, so it lacks side-by-side room until
a race supplies corridor widths.

The enriched seed keeps the empirical centre and places the authored line and
empirical corridor inside one known interval. Its centre is moved to that
interval's midpoint, median shift 0.90 m and maximum 2.764 m. Total corridor
width changes from min/median/max 5.7/8.4/13.0 m to 5.7/10.165/17.056 m. It
keeps the empirical checkpoints and uses the calibrated authored speed shape.
Its baked speed plans have almost the same aggregate ranges as the empirical
course (capability cap mean 52.1 vs 52.9 m/s; pace mean 61.0 vs 61.1 m/s), so
the change is where the line and braking profile sit, not a simple pace boost.

| Baked line compared with authored consensus | Median | p95 | Max |
| --- | ---: | ---: | ---: |
| Empirical one-race course | 2.833 m | 7.836 m | 8.155 m |
| Enriched game seed | 1.974 m | 5.052 m | 5.967 m |

The enriched planner moves meaningfully closer to the authored line. This is
an offline geometry result from the exact core bake; it has not been raced.

### Matches that are only coincidental

- The closed 1,380 m recording `7523d633f6bdfbe0` has almost the same length as
  Basic Loop, but only 6% of it lies within 20 m of our Basic Loop; its
  symmetric Chamfer is 65.7 m. Length alone is not enough to select a seed.
- The ~4 km recordings also have nearly the same length as our Intermediate
  Loop (4097.6 m), but symmetric Chamfer is 81.7 m, with a maximum nearest
  distance near 495 m. They are not an Intermediate Loop seed.
- No Gellhorn candidate matches our 6136.8 m Full Loop or the original 1908.7 m
  fitted Gellhorn layout closely.

### Navmesh agreement with our tracks

Converting the 49 base cells covering X=200..206 and Y=270..276 and applying
the 12 Basic Loop overrides confirms:

- 100% of our original fitted Gellhorn centerline samples lie on base navmesh.
- 100% of learned Intermediate Loop and Basic Loop samples lie on it.
- 47.9% of learned Full Loop samples lie inside this partial converted region;
  the remainder extends outside X/Y bounds and was not tested, so this is not a
  failure rate.
- The four 4 km Basic Loop recording resources and the 1.38 km loop all lie on base
  navmesh. Many short Gellhorn-area recordings do not; they are off-mesh or
  special-purpose paths and must not be treated as race routes.
- At 4 px/m, the Basic Loop overlay adds 9 raster pixels and removes 805 across
  the 12 replaced tiles: +0.562 and -50.312 m2 at that raster's 0.25 m2 pixel
  size. Tile `[203][272]` accounts for 799 removed pixels (-49.938 m2 at raster
  resolution). This is an occupancy result, not exact mesh area.
- The summed absolute horizontal triangle area over the 12 replaced tiles falls
  from 212,180.953 to 212,111.344 m2, a net change of -69.609 m2; ten tiles
  change by less than 0.25 m2 despite thousands of altered vertices/indices.
  Raw triangle changes in most cells are therefore re-triangulations, not
  road-surface changes. The one material raster closure is local and does not
  cut any current Gellhorn, Intermediate, or Basic Loop centerline.

### Assessment of value

The game files are valuable enough to change the plan:

1. **Immediate value for Basic Loop:** two unique authored trajectories agree
   closely and collectively supply a racing line that uses 3.7--4.1 m more of
   the corridor than our one observed race revealed, plus a speed shape that
   correlates 0.830 with our empirical pace channel. Runtime-format seeds now
   exist and load through the core.
2. **Broad value for layout constraints:** named navmesh overrides exist for
   all 12 Gellhorn layouts. They tell the extractor which world tiles belong to
   each layout and provide walkable/road coverage and shortcut closures. They
   are not a ready-made single centerline, however; a graph/skeleton pass is
   still required to isolate the race corridor.
3. **Conditional value for other tracks:** the other 28 Gellhorn-area
   recordings currently look like partial, ambient, or alternate routes. They
   should be matched to course identity/checkpoint order before driving them.
4. **Useful but not yet exact physical bounds:** decoded `.zdr` barrier
   segments and world-map prop placements corroborate where barriers stand,
   and none of the 183 nearby HD barrier/fence centres lies inside the
   empirical corridor. Rotations and full collision/BVH decoding are still
   needed for exact wall lines and curb geometry.

This means the game data is genuinely valuable: it can seed a stronger Basic
Loop immediately and identifies what the learner failed to observe. It does
not yet replace the live learner as the general fallback because only one
layout has an identity-confirmed route, raw navmesh is too broad to be a road
centreline, collision placements are incomplete, and seeded courses still
need a refinement path in `RaceDirector`.
