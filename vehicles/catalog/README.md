# Vehicle handling and grip catalog

Decoded from GTA VI Xbox Series `1.0.2.1` with `vicerpf` 0.9.4.

- `vehicle_catalog.json`: 327 named model identities plus joined road/water
  performance, road/off-road estimates and ratings.
- `handling_numeric.json`: numeric fields from 319 named records among the 1097
  records in `vehiclehandling.zmt`; original schema tag hashes are retained.
- `tyre_compounds.json`: all 40 tyre/terrain compounds.
- `grip_conditions.json`: explicit road/off-road, wetness, temperature, load
  and tyre-damage parameters, plus what is and is not proven about live use.
- `grip_priors.json` / `.csv`: 206 joined road models with asset and derived
  grip metrics.
- `grip_analysis.json`: correlations, fitted formulas, references and limits.

The primary static grip metric is the plain game field `maxGforceLateral` in
the road performance table. Its physical form is `g * 9.80665`, giving peak
lateral acceleration in m/s². For the current controller, whose online prior
is 1.0 for an ordinary car, a candidate scale is
`clamp(maxGforceLateral / 1.537, 0.80, 1.80)`. `1.537 g` is the median of the
12 ordinary models observed in v0.64 and is a calibration reference, not a
game constant.

The raw handling candidates `_0xEEC0C4FA` and `_0x7CE64D35` correlate 0.983 and
0.970 with the game's road lateral-traction estimate. Their fitted linear
formula is in `grip_analysis.json`; final engine symbol names are not yet
mapped, so the neutral `traction_high_candidate` / `traction_low_candidate`
labels are retained.

Full findings, limits and validation are in `docs/VEHICLE_GRIP_FROM_ASSETS.md`.
Racing-relevant acceleration, braking, mass, drivetrain, aero, suspension,
surface and damage findings are mapped in `docs/RACING_PHYSICS_ASSET_MAP.md`.
Rebuild with `python tools\extract_game_vehicle_assets.py` while the converted
inputs under `cache/` are present.
