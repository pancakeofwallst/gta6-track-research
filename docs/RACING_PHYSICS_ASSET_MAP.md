# Racing-relevant physics in the game assets

This is a map of the remaining asset-side factors that can change pace,
cornering, overtaking or stability. It extends
`VEHICLE_GRIP_FROM_ASSETS.md` from lateral grip to the rest of vehicle
performance. All findings are read-only extractions from GTA VI Xbox Series
`1.0.2.1`; the native game remains authoritative for simulation.

## 1. Direct road-performance outputs already in a plain table

`vehicleperformancedata_nonwater.meta` is the highest-value asset for modelling
car pace. For each joined road model it publishes these measured/estimated
outputs:

| Field | Evidence for interpretation | Range on 206 road models |
| --- | --- | --- |
| `topSpeed` | m/s; correlates 0.929 with handling flat-speed ceiling. | 13.23--76.58 m/s |
| `accelZeroTwenty` | seconds to 20 mph; values 0.53--5.42 s are physically plausible. | wider slow-vehicle tail |
| `accelZeroSixty` | seconds to 60 mph; zero marks vehicles without a result. | median 7.48 s on nonzero rows |
| `brakingSixtyZero` | Stopping distance in metres, despite the time-like name: most performance cars are 17--28, not seconds. | median 26.44 m |
| `turnRadius` | Low-speed turning radius in metres. | 1.23--11.30 m |
| `maxGforceLateral` | Peak lateral acceleration in g. | 0.131--2.224 g |
| `maxGforceSteering` | Steering-test lateral acceleration in g. | 0.10--1.00 g |

The stopping-distance interpretation is strongly supported by the physics:
60 mph is 26.8224 m/s, so a stop in `d` metres implies mean deceleration
`26.8224^2 / (2d)`. This gives:

| Model | `brakingSixtyZero` m | Implied braking decel m/s² | Peak lateral g |
| --- | ---: | ---: | ---: |
| Phoenix | 27.91 | 12.89 | 1.251 |
| Dominator | 24.00 | 14.99 | 1.474 |
| Elegy | 21.93 | 16.40 | 1.655 |
| Gauntlet4 | 20.96 | 17.16 | 1.712 |
| Furia | 19.37 | 18.57 | 2.064 |
| Emerus | 17.13 | 21.00 | 2.224 |

Across the road models, implied braking deceleration correlates 0.781 with
peak lateral g. The static tables therefore already distinguish three major
driving limits: straight speed, acceleration, and braking/cornering grip.

`vehicleratingsandestimatesbase.meta` adds game-computed road estimates:
road top speed, corner speed, acceleration time, braking time, quarter-mile
time/speed and average lateral traction, plus 0--1000-style overall, speed,
handling, acceleration and brake ratings. These are useful cross-checks and a
possible fallback for vehicles missing the direct performance row.

`grip_priors.json` and `.csv` now include:

- physical lateral limit `maxGforceLateral * 9.80665`;
- stopping decel `26.8224^2 / (2 * brakingSixtyZero)` when stopping distance
  is positive;
- mean acceleration over the 0--60 mph test, `26.8224 / accelZeroSixty`;
- mean acceleration over 0--20 mph, `8.9408 / accelZeroTwenty`.

These are averages over the test interval, not full pedal/force curves. Engine
and gear dynamics still matter most at launch and corner exit.

## 2. Raw vehicle handling: what else is present

`vehiclehandling.zmt` contains far more than lateral grip. The named records
include scalar/vector/list parameters for these areas:

- **Mass and inertia:** `_23762435` behaves as mass in kg (Elegy 1430, Phoenix
  1660, Mambagt 1050, Emerus 1374). Heavier models have longer performance-test
  acceleration times (correlation +0.56) and larger turn radii (+0.77).
- **Centre of mass and inertia geometry:** three-component offsets such as the
  Elegy's approximately `(0, -0.025, 0.22)` and several per-axis multipliers.
  These affect weight transfer, rotation and stability, not just straight-line
  acceleration.
- **Aerodynamic drag:** `_864AAADD` is a small coefficient in the
  0.0004--0.001 range. The map also contains downforce/attitude-like scalars;
  their engine symbols are not yet mapped.
- **Engine and gearing:** an explicit flat-speed ceiling (`_B52D7A76`, e.g.
  Elegy 68.2, Emerus 89.6), a gear-ratio list such as `-3.4, 3.92, 2.35, 1.69,
  1.31, 1.04, 0.85`, and an RPM-indexed torque/force curve with roughly 15
  points. These govern launch, shift points and corner-exit acceleration.
- **Drivetrain/traction behaviour:** plausible front-drive-bias candidate
  `_6C3F0DC8` spans RWD-like low values through FWD/AWD-like high values; high
  `T_high`/`T_low` and flat-speed values accompany faster tested acceleration.
- **Brakes and steering:** brake-force and steering parameters are in the same
  records. The processed performance table already exposes their stopping and
  steering/lateral outcomes more usefully than the opaque raw tags.
- **Suspension and wheels:** spring/damper/travel-like scalars, wheel geometry,
  camber/track/load effects and traction stiffness versus speed are present.
  Exact field names still require mapping from schema tags to engine symbols.

The 319 named records contain 121,424 flattened numeric values in
`handling_numeric.json`. This is a complete numeric dump, not yet a semantic
decoder for every field.

There is an important limit to the raw-table correlations: mass, tyre grip,
engine output and vehicle class covary. They tell us which fields to trace and
which physics exist, not causal weights for the engine model. The plain
performance outputs are preferable when a model has one.

## 3. Tyre and condition-dependent physics

`tyredata.meta` adds the mechanisms covered in detail in
`VEHICLE_GRIP_FROM_ASSETS.md`:

- separate road and off-road peak/sliding force curves;
- wet traction-loss and drag parameters;
- load sensitivity/stability and speed-dependent traction stiffness;
- optimum tyre temperature and temperature drop-off;
- punctured and burst grip reductions.

The clearest active racing consequence is leaving prepared tarmac. The common
car compound's off-road peak force is 1.29 versus 1.78 on road, before
material-loss penalties. Track cuts can therefore change braking and cornering
limits in addition to lap geometry.

Weather assets separately track rain and vehicle wetness accumulation. This is
real state in the game, but we have not measured its lateral-force multiplier
or shown it to matter in the dry races observed so far. The one baseline road
performance row per model is not a wet-weather table.

## 4. Collisions, surfaces, damage and track interaction

These are racing-relevant but need different asset families:

- **Barriers and collision geometry:** world `.zdr` collision drawables and
  `.zbdr` BVH bounds determine impact shape, wall angle and kerb/barrier
  contact. Gellhorn probes were decoded; the `.zbdr` format and full oriented
  placement pass remain unfinished.
- **Surface/material lookup:** tyre data supplies road and off-road classes,
  but the material map that assigns tarmac, concrete, grass, dirt, sand or metal
  to each world triangle was not found among named text metadata. Material
  friction lookup needs further executable/asset tracing.
- **Damage and deformation:** body/engine/wheel damage and burst tyres change
  native performance. Tyre puncture/burst values are decoded; engine/body
  damage curves and deformation remain separate physics data.
- **Wetness/temperature:** live state exists, but neither wheel temperature nor
  per-vehicle wetness has been logged in our race captures.

Collision response is nondeterministic and contact-dominated in the actual
gather races. Static handling helps before contact; vehicle mass, centre of
mass and geometry matter when cars do touch.

## 5. Builds, upgrades and special abilities

The asset tables above describe baseline model handling/performance. A concrete
car can differ through installed upgrades, modifications, tyre preset or
per-instance state. The rental/opponent class and observed UI asphalt bars give
external bounds, but we have not yet joined each car's installed build to the
base asset entry. Any static grip or braking prior should therefore be a
prior checked against live model/performance observations, not a replacement
for them.

`vehicle_abilities.meta` was inspected; its readable entries are primarily
vehicle controls such as landing gear and VTOL, not a general race boost table.
Rubber-banding and boost effects already identified in scripts/telemetry remain
separate from intrinsic car physics.

## 6. What is most useful for the racing mod

Priority order for racing pace and behaviour:

1. **Use the direct dry performance outputs as car priors.** Peak lateral g,
   braking deceleration, acceleration-time envelope and top speed already
   separate the classes and avoid learning them from the first crash-filled
   race. The controller should still let native physics and online feedback
   correct the prior.
2. **Keep grip as a dry baseline until winter/wetness is measured.** Model
   off-track surface loss when the controller has reliable surface/material
   classification; do not infer rain grip from the asset alone.
3. **Trace engine/gearing only if controller pedal errors remain.** The native
   game already converts engine torque, gears and traction into acceleration.
   A high-level accel-time prior is enough until telemetry shows systematic
   wheelspin/shift/traction losses the controller must anticipate.
4. **Mass distribution/suspension matter most for stability and contact.** They
   are lower priority than lateral/braking limits for clean laps, but become
   important on crests, kerbs and collisions.
5. **Decode surface/material and oriented collision data** for cuts, off-road
   recovery, barrier avoidance and damage modelling.

These priorities target the physically fair Mode A design: initialise the
driver with the car's real limits, retain native engine/gearbox/tyre forces,
and learn only the residual difference caused by setup, driving line, damage,
surface and driver skill.

## Machine-readable outputs

- `vehicles/game_catalog/grip_priors.json` / `.csv`: per-model dry lateral,
  braking and acceleration envelopes, mass and candidate handling fields.
- `vehicles/game_catalog/vehicle_catalog.json`: all joined plain performance,
  estimates and ratings.
- `vehicles/game_catalog/handling_numeric.json`: full numeric raw handling.
- `vehicles/game_catalog/grip_conditions.json`: tyre/surface/wetness/temp/load/
  damage parameters and evidence limits.
