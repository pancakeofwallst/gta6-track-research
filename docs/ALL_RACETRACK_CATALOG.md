# Game-authored racetrack catalog

This note covers the general racetrack archive shipped by GTA VI Xbox Series
`1.0.2.1`, not just Gellhorn. It was inspected read-only with `vicerpf` 0.9.4;
no game archive was changed.

## Source and decoded inventory

The source is:

```text
pack/story000/story000.rpf/levels/americas/racetracks.rpf
```

It contains **136 compressed `.zmt` resources**, about 9 MB compressed and
45.6 MB as decoded XML. Converting the archive and normalizing it with
`tools/extract_game_racetracks.py` gives:

| Quantity | Count |
| --- | ---: |
| Track resources | 136 |
| Route records in those resources | 196 |
| Primary route per resource | 136 |
| Additional shortcut/side/auxiliary routes | 60 |
| Auxiliary link records | 116 |
| Ordered cross-section samples | 82,978 |
| Checkpoint records | 913 |
| Primary routes closed as circuits | 32 |
| Primary routes point-to-point | 104 |
| Routes with more than the generic two checkpoint/boundary records | 55 |

This is a separate and much broader source than the Gellhorn navmesh overrides
and waypoint recordings. It is the game's general racetrack registry: the
decoded resources include both directions of our learned Gellhorn circuits and
dozens of other circuits and point-to-point routes around Leonida.

## What one route record contains

Each of the 136 resources holds one primary route at index 0. Eighteen
resources contain additional routes, bringing the total to 196. For every
sample along a route, the game stores:

- a scalar `_0x27476C14`, usually equal to the separation of the two road-edge
  points in metres;
- four integer flags `_0xA06BE906`, `_0x513B2D67`, `_0x60ACFCED`, `_0x089F7773`;
- a left-edge point `_0xB9387855`;
- a right-edge point `_0xDC0E7F69`;
- a reference point between those edges `_0x8D2BCA72`;
- a unit-like tangent `_0xD0CD78FA`, following increasing sample order.

All 82,978 samples have zero in all four integer flag fields. The vector
relationships establish the geometry:

- The dot product between successive reference-point steps and the stored
  tangent is positive for 99%+ of non-degenerate steps, with median essentially
  1.0.
- The first edge point is on the left normal side in 82,969 samples. Nine
  near-zero-width rounding cases have the opposite sign.
- The declared scalar agrees with the 3D distance between the two edges within
  0.05 m in 68,851 samples (82.98%), within 0.2 m in 74,212 (89.44%), and
  within 1 m in 80,535 (97.06%). It is therefore normally a width-like ribbon
  parameter, but it is not interchangeable with measured edge separation at
  every junction or anomalous sample; the largest difference is 35.08 m.

The normalizer keeps both the declared scalar and both edge coordinates. It
does not silently force them equal. The reference point lies between the
edges (the left fraction has median 0.50, 5th--95th percentile 0.32--0.79);
it is neither guaranteed to be the midpoint nor a measured physical centre.

The resource-level boolean `_0xCDDF4AD3` is true for all 32 primary routes
whose endpoints close into a circuit. The 104 primary routes with a large
endpoint gap are point-to-point. Several closed circuits occur in opposite
direction pairs with different sample counts and slightly different lengths.

Small numeric hashes in `_0x0052A72C` are route type/kind tags, not track IDs:
five values occur on primary routes and 48 across all 196 routes. Their human
meaning has not been decoded, so the catalog calls the field
`route_type_hash` rather than guessing a race category.

Checkpoint records have three schemas. Two generic forms carry position plus
one or two integers; a longer form adds a secondary position, two indices, a
label hash and one or two numeric values. All raw fields are preserved in
`fields`, while common geometry fields are also normalized.

## Matching against our empirically learned Gellhorn courses

`tools/compare_racetrack_catalog.py` compares every primary catalog route
with our four game-derived Gellhorn courses. Each matches a forward/reverse
resource pair almost exactly:

| Our course | Length | Forward catalog resource | Chamfer | Reverse resource | Chamfer |
| --- | ---: | --- | ---: | --- | ---: |
| `gellhorn-v024-fit` | 1908.7 m | `ab5a8495e7cd49f2` | 2.58 m | `f62a3f1f9c10ffbf` | 2.87 m |
| `course_-6652_1983_c61` | 6136.8 m | `53f7f3124c50eeeb` | 3.31 m | `8488a282ae7b4b0c` | 3.91 m |
| `course_-6784_2386_c41` | 4097.6 m | `038615219542c8fb` | 2.58 m | `ad0028ec63786dbb` | 2.82 m |
| `course_-6823_2338_c13` | 1348.7 m | `0e577cf2939f8d71` | 1.60 m | `dd99990caeb82500` | 2.16 m |

For each forward resource, 100% of route steps advance forward along the
empirical station order; for each reverse resource, 0% do. The closed loop
lengths computed from edge/path samples are within a few metres of our fitted
lengths. This independently validates both the catalog interpretation and our
track learner.

The catalog also exposes the road-width information our empirical learner did
not reconstruct. For the Basic Loop forward resource the declared median is
17.64 m, versus the 8.4 m median corridor observed from our one native-driver
race. These values describe different quantities—the game-authored ribbon
parameter versus the space actually used by observed cars—but the comparison
shows why game data can initialize the road bounds before a live race.

## Race menu groups recovered from the race program

`tools/extract_race_menu_catalog.py` recovers 41 menu descriptors from the
decompiled race activity program (`scr_act_race`, hash `0x3B87E6A5`). Eight
groups carry both an event name and course name:

| Event/group | Courses or layouts in the menu function |
| --- | --- |
| Hit 'n' Run VC | Little Cuba Run, Shoreline, Port Cruise, Rialto Run, Airport Run, Mural Tour, Beach Blast, The Tunnel, Freeway Run |
| Animal Crackers | Mountainside, Farm Tour, Landfill, Red Canyon Run, Golf Tour, Wetlands Circuit, Strip Mine, Log Jam |
| Gellhorn Raceway - Supercars | Full Loop, Basic Loop CCW, Intermediate Loop |
| Gellhorn Raceway - Superbikes | Long Loop CCW, Short Loop CCW, Full Loop CCW |
| Gellhorn Raceway - Keep It PG | Intermediate Loop CCW, Short Loop, Rallycross Loop, Long Loop, Basic Loop |
| Thrillbilly Mud Club - Dirt Track | Big Mud, Dirt Slam, Hog Hustle, Muck Scramble, Sludge Rush, Trash Dash (two descriptor records) |
| Thrillbilly Mud Club - Oval | Skid Loop, Figure 8 Blitz |
| Ambrosia Raceway | Figure 8, Oval (demolition descriptors) |

The nine **Hit 'n' Run VC** descriptors, with their venue/location and format,
are:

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

The race program also mentions other modes outside this menu function—BMX
and Motocross Stunt Runs, cycling and hill-climb trials, drone time trials,
stunt challenges, plus additional dirt/oval events. Those strings are retained
in the decoded race program. The 8-group table is the structured descriptor
catalog recovered so far, not a claim that those are the only race activities.

## What is and is not mapped yet

**Mapped:** every route record and every sample in `racetracks.rpf`, its
geometry, closure, widths, checkpoints and auxiliary links; its match to our
four empirically learned Gellhorn courses; and the race-menu groups above.

**Not mapped one-to-one:** the `.zmt` resource hashes are build-time name64
hashes. `vicerpf refs` finds no decoded entry that directly mentions the
resource hashes, and the race menu descriptor's numeric IDs are not the
resource hashes. Therefore the normalized catalog uses resource hashes as
stable identifiers. Assigning the 136 geometry resources to human display
names, especially the nine Hit 'n' Run VC routes, still requires tracing the
engine's track lookup or matching spatial route features/checkpoints to the
menu records. The raw XML, menu descriptors, localized text export and script
listing needed for that pass are included in the research bundle.

For racing-AI use, the catalog is already sufficient to reconstruct both
road-edge ribbons for every route. A subsequent controller integration should
test midpoint/boundary widths and direction against the native tracks before
promoting any generated `LearnedTrack` seed.

## Outputs

Under `tracks/game_catalog/`:

- `catalog.json`: global counts, validation and per-resource summaries.
- `route_index.csv`: one flat row per route record.
- `routes/<resource_hash>.json`: normalized primary and auxiliary routes,
  checkpoint fields and auxiliary links.
- `race_menu_descriptors.json`: recovered event/group descriptors.
- `empirical_crosscheck.json`: matching against our learned Gellhorn courses.
