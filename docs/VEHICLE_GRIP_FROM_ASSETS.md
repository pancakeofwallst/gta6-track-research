# Vehicle grip from game assets

This note records what the GTA VI `1.0.2.1` game files say about per-car
gripping ability, how those fields were identified, and what can initialize
the Race AI controller before it has watched a car race. All inspection was
read-only with `vicerpf` 0.9.4.

## Sources decoded

| Source | Decoded content |
| --- | --- |
| `data.rpf/data/vehiclehandling.zmt` | 1,097 handling records; 319 carry plain model-like names, the rest are templates/inherited records. |
| `common.rpf/.../vehicleperformancedata_nonwater.meta` | Plain XML road performance results for 251 models. |
| `common.rpf/.../vehicleperformancedata_water.meta` | The corresponding 34 water entries. |
| `common.rpf/.../vehicleratingsandestimatesbase.meta` | Road/off-road estimates and 0--1000-style ratings for 252 models. |
| `common.rpf/.../handling/tyredata.meta` | 40 tyre/terrain compound records with friction, slip and surface-loss curves. |
| `vehicle_metadata.rpf/fbdbcf412c1e487f.zmt` | Name manifest of 327 vehicle models. Its name64 hash low 32 bits match the model IDs reported by the game probe. |

The normalizer joins 206 ordinary road-going models for which all relevant
records exist and which have nonzero road performance. `vehicles/game_catalog/`
contains the portable results; raw converted sources are retained under
`cache/vehiclehandling_probe`, `cache/vehicle_assets` and the shared vehicle
bundle.

## Plain game metrics

### Peak lateral acceleration

`vehicleperformancedata_nonwater.meta` supplies `maxGforceLateral` directly
for every joined road car. Its units are g: multiplying by standard gravity
gives lateral acceleration in m/s².

Across the 206 road models, `maxGforceLateral` ranges 0.131--2.224 g with
median **1.350 g**. Restricting attention to the models actually observed in
the v0.64 races gives:

- 12 ordinary-car models: median **1.537 g**;
- seven supercar models: median **2.003 g**;
- all 19 together: median **1.712 g**.

This field is already a game-computed car-specific lateral limit, so it is the
cleanest available static grip metric. It includes the consequences of the
car's handling, tyres and geometry rather than being merely a class label.

### Road estimates and ratings

`vehicleratingsandestimatesbase.meta` stores separate road and off-road maps.
Each has estimated top speed, corner speed, acceleration/braking times, quarter
mile figures and `fAvgLatTraction`; ratings cover overall, speed, handling,
acceleration and brakes.

For the joined road models:

- `estimatesRoad/fAvgLatTraction` ranges about 0.93--2.51 with median
  **1.440**. Its magnitude and downstream correlations identify it as another
  lateral-traction figure in g, although the XML name alone does not state
  units explicitly.
- `estimatesRoad/fCornerSpeed` ranges 15.12--65.01 m/s with median 37.87 m/s.
- `ratingsRoad/fHandlingRating` ranges 114.35--845.56 with median 369.55.

These are model-level derived outputs. They are useful independent checks on
an online grip estimate, but they are not a substitute for reading the raw
handling traction curves.

## Grip fields in the raw handling records

`vehiclehandling.zmt` uses schema tag hashes rather than readable field names.
Flattening numeric leaves gives 662 possible feature paths across the joined
cars. Correlating them with the game's plain road estimates identifies the
dominant traction fields without guessing from names.

Let:

- `T_high` = `_0xEDF48412/_0xBC174DC7/_0xEEC0C4FA/_0xEEC0C4FA`
- `T_low` = `_0xEDF48412/_0xBC174DC7/_0x7CE64D35/_0x7CE64D35`

Both are in every joined model and behave like the high- and low-limit
traction curves used by the vehicle physics. `T_high` ranges 1.11--2.67 with
median 1.6275; `T_low` ranges 0.91--2.38 with median 1.365. Their known
meanings are **candidate labels**: the original field-name hashes have not
been mapped to engine symbols.

| Evidence across 206 road models | `T_high` | `T_low` |
| --- | ---: | ---: |
| Pearson correlation with `estimatesRoad/fAvgLatTraction` | **0.9829** | 0.9699 |
| Pearson correlation with `estimatesRoad/fCornerSpeed` | 0.9336 | 0.8829 |
| Pearson correlation with `ratingsRoad/fHandlingRating` | 0.9577 | 0.9143 |
| Pearson correlation with measured `maxGforceLateral` | **0.7807** | 0.7246 |

A simple linear model predicts the game's road lateral-traction estimate from
the two raw handling scalars:

```text
road_lat_g_hat = -0.156940
               + 0.623653 * T_high
               + 0.434652 * T_low
```

On the 206 models this has R² **0.9778**, RMSE **0.0472 g**, mean absolute
error **0.0339 g**, and maximum error **0.164 g**. Adding the handling record's
flat top speed candidate (`_0xB52D7A76`, itself close to the game's estimated
top speed) lowers RMSE to 0.0416 g (R² 0.9828). This is a strong empirical
relationship, not yet a recovered engine equation.

`maxGforceLateral` is less completely explained by `T_high` alone (R² 0.610,
RMSE 0.328 g). Its remaining variation includes geometry, mass distribution,
downforce/suspension and the particular performance test. Since the plain
table already publishes `maxGforceLateral`, fitting it back from opaque fields
would discard direct information.

### Examples from the racing field

| Model | Model ID | `maxGforceLateral` g | Road `fAvgLatTraction` g | `T_high` | `T_low` |
| --- | --- | ---: | ---: | ---: | ---: |
| `phoenix` | `DAD5745B` | 1.251 | 1.307 | 1.49 | 1.20 |
| `dominator` | `B2380F78` | 1.474 | 1.566 | 1.75 | 1.40 |
| `buffalo6` | `5D528CAE` | 1.546 | 1.692 | 1.84 | 1.54 |
| `elegy` | `E719C563` | 1.655 | 1.606 | 1.85 | 1.39 |
| `gauntlet4` | `9626C217` | 1.712 | 1.932 | 2.08 | 1.76 |
| `mambagt` | `355A3150` | 1.782 | 2.051 | 2.15 | 1.86 |
| `banshee` | `9E76DE37` | 1.837 | 1.908 | 2.08 | 1.79 |
| `furia` | `497E0C3B` | 2.064 | 2.272 | 2.41 | 2.02 |
| `emerus` | `6B156C7C` | 2.224 | 2.511 | 2.67 | 2.18 |

The ordering agrees with the observed qualitative behavior: Phoenix was the
weakest ordinary car, while Mambagt and Gauntlet were among the grippier
ordinary opponents; Emerus, Furia and Comet are above the ordinary class.

## Candidate first-race grip prior

The controller's `CarGripBook` value is a multiplicative scale on the planned
lateral limit; corner speed scales with its square root. A car starts at 1.0
until it has race evidence. The static assets can seed that value before the
first corner.

The recommended raw physical prior is:

```text
peak_lateral_acceleration_mps2 = maxGforceLateral * 9.80665
```

For the existing controller whose prior baseline is an ordinary-car field,
normalize that metric to the median of the 12 ordinary models observed in
v0.64:

```text
asset_grip_scale = clamp(maxGforceLateral / 1.537, 0.80, 1.80)
corner_speed_multiplier = sqrt(asset_grip_scale)
```

`1.537 g` is a calibration reference chosen from our observed ordinary field,
not a constant stored in the game. Consequences on familiar cars are:

| Model | `maxGforceLateral` g | Asset grip scale | Corner-speed multiplier |
| --- | ---: | ---: | ---: |
| `phoenix` | 1.251 | 0.814 | 0.902 |
| `schafters` | 1.451 | 0.944 | 0.972 |
| `dominator7` | 1.551 | 1.009 | 1.005 |
| `elegy` | 1.655 | 1.077 | 1.038 |
| `gauntlet4` | 1.712 | 1.114 | 1.055 |
| `growler` | 1.921 | 1.250 | 1.118 |
| `comet7` | 1.988 | 1.294 | 1.137 |
| `furia` | 2.064 | 1.343 | 1.159 |
| `emerus` | 2.224 | 1.447 | 1.203 |

This is a much smaller, physically sourced spread than the current online
learner's worst case. It should be treated as a first-race prior subject to
the same hold/slide adaptation afterward; it is not proposed as an immutable
per-car bonus or replacement for native physics. The controller integration
has not been made in this extraction pass.

## What the tyre table adds

`tyredata.meta` has 40 records. The generic road curves use
`fLateralFrictionMult=1.0` or1.035 and slip/force parameters such as a default
peak slip angle 6.75 degrees, peak force coefficient 1.78 and sliding
coefficient 1.74. `SuperBike` raises the peak force coefficient to 1.98;
different compounds also change wet/off-road loss and drag.

This table is not a ready per-car grip lookup: the road compounds share most
base force coefficients, and the car-to-tyre assignment is not yet mapped.
The per-car differentiation comes from the handling traction curves and the
game-computed performance/rating maps. The tyre table is the next place to
look for surface-dependent grip once the compound assignment is resolved.

### Does the tyre asset model changing conditions?

Yes. The asset contains explicit state-dependent parameters rather than one
fixed grip number:

| Condition axis | Stored behaviour | Strength of evidence for gameplay effect |
| --- | --- | --- |
| Road versus off-road surface | Separate `roadPerformance` and `offRoadPerformance` slip/force curves and separate material traction-loss/drag penalties. | Strong in assets; Gellhorn racing is normally on tarmac, and a track cut can expose the loose-surface path. |
| Wetness | Per-compound `fWetTractionLoss` and `fWetDragGain` in both road and off-road penalty sets. Road wet-loss parameter spans 0.05 (all-terrain) through 0.25 (default/average), 0.50 (Track1), 0.75 (Track2) to 1.0 (Track3). | Asset parameters and live weather wetness systems exist. Exact resulting lateral-force multiplier and on-track observability are not yet measured. |
| Load / speed | `fLoadSensitivity`, `fLoadStability`, load-shape variance, speed-dependent traction-stiffness multiplier/cap. | Parameters exist per compound; exact transfer equations still need reverse engineering. |
| Tyre temperature | All compounds store optimum temperature 100 and range 100; 39 use grip drop-off coefficient 0.01, PlaneTyre uses 0.05. | A temperature model is parameterised, but we have not logged wheel/tyre temperature or shown that ordinary weather moves it into a material range. |
| Tyre damage | 39 compounds store punctured and burst grip reductions of 0.3 and 0.5. | Direct damage-state mechanism; material to off-road/mud events and collisions, not clean dry racing. |

The common car road curve has peak force coefficient **1.78** and sliding
coefficient **1.74**. Its common off-road curve is lower at peak **1.29** and
sliding **1.39**, before material penalties are applied. For example, the
default/average compound carries `offRoadPenalties.fMaterialTractionLoss=0.75`,
while all-terrain variants carry lower loose-surface losses and much higher
road penalties. This is the clearest asset evidence that leaving tarmac can
substantially change grip.

Wetness also has a live game-side state machine. `weather.xml` defines
per-weather `Rain` and `VehWetnessAccumulationRate`; weather modules expose
accumulation, drying and soak rates with a `temporal_wetness` axis. Independent
1.0.2.1 reverse engineering under `cache/VISE-source` identifies live global
surface/puddle wetness values and a per-vehicle `_SET_VEHICLE_WET_LEVEL` native.
Our own dry native bursts reported `get_vehicle_wheel_traction = 1.0`, which
is consistent with no wet or damaged-tyre reduction in those samples.

That still leaves three unproven links:

1. Which tyre preset each car model uses. We have the 40 material/preset
   records and names, but not yet a model-to-preset table. It is therefore not
   known whether the observed Gellhorn cars use default/Average or one of the
   Track1--3 compounds.
2. The engine formula converting `fWetTractionLoss` and global wetness into an
   instantaneous lateral-force multiplier. Do not assume wet grip is literally
   `1 - loss` until measured.
3. Whether ordinary race weather reaches a wetness/temperature state that
   changes lap pace materially. Gellhorn sessions so far look dry and no tyre
   temperature or wetness channel was logged.

`vehicleperformancedata_nonwater.meta` has only one baseline road result per
car, not dry/wet variants. Treat `maxGforceLateral` as the dry/standard asset
baseline. Do not add a weather multiplier to the controller prior yet. A
controlled dry-versus-forced-wetness run in the same car, sampling
`get_vehicle_wheel_traction` and lateral acceleration at matched speed, would
settle the active effect directly. The machine-readable summary is
`vehicles/game_catalog/grip_conditions.json`.

## Sanity checks and limits

The user read six stock-looking asphalt-handling bars from the game UI:

| Model | UI asphalt handling | `maxGforceLateral` g | Road estimate g | `T_high` |
| --- | ---: | ---: | ---: | ---: |
| `elegy` | 6.8 | 1.655 | 1.606 | 1.85 |
| `chavosxs` | 6.7 | 1.521 | 1.608 | 1.74 |
| `buffalo6` | 6.5 | 1.546 | 1.692 | 1.84 |
| `comet7` | 8.2 | 1.988 | 2.241 | 2.36 |
| `furia` | 8.4 | 2.064 | 2.272 | 2.41 |
| `emerus` | 9.0 | 2.224 | 2.511 | 2.67 |

A one-variable linear fit to these six bars has RMSE 0.116 bar using
`maxGforceLateral`, 0.165 using road lateral estimate, 0.142 using `T_high`,
and 0.188 using `fHandlingRating`. That is a useful direction check only:
six points, read by eye, may reflect trim/upgrades, and the UI bars need not
be a linear transform of the physics.

The v0.64 online `car_grip.json` is **not** a clean validation target. Across
its 19 car/course entries, online learned grip correlates -0.13 with
`maxGforceLateral` and slide fraction correlates 0.04. Those values mix
individual crashes, traffic, planner errors and feedback updates; several
models had only one or two corners. The online book was built to react to
observed outcomes, so its low correlation does not invalidate the static
asset metric. A controlled equal-class track test or simulator replay is
needed to calibrate the normalization and prove predictive value.

## Outputs

Under `vehicles/game_catalog/`:

- `vehicle_catalog.json`: joined identities, road/water performance, road and
  off-road estimates/ratings.
- `handling_numeric.json`: 319 named handling records with all 121,424
  flattened scalar/vector/list values under original schema tags.
- `tyre_compounds.json`: all 40 tyre/terrain records.
- `grip_conditions.json`: explicit surface, wetness, temperature, load and
  damage parameters with the runtime-evidence caveats.
- `grip_analysis.json`: correlations, regressions, references and the v0.64
  sanity check.
- `grip_priors.json` and `grip_priors.csv`: all 206 road models with direct
  metrics, candidate handling traction scalars, physical lateral limits and
  normalized controller priors.
