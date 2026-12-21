# GTA VI racetrack catalog

Normalized output from `levels/americas/racetracks.rpf` in GTA VI Xbox Series
`1.0.2.1`.

- **136 resources**, **196 routes** (136 primary + 60 auxiliary), **82,978
  cross-section samples**, and **913 checkpoints**.
- Primary routes: **32 closed circuits** and **104 point-to-point routes**.
- Every sample contains a declared width-like scalar, left-edge point,
  right-edge point, reference path point and tangent.
- Stable identifiers are the 16-digit resource hashes from the archive. Human
  display names are not yet mapped to these hashes.

Start with `catalog.json` for totals and `route_index.csv` for a flat route
table. Each file in `routes/` contains all route records from one resource:
primary route at index 0, followed by any auxiliary routes. `samples` rows use
the column order recorded in each file's `sample_columns` field.

`race_menu_descriptors.json` contains 41 menu descriptors from the race script,
including all nine Hit 'n' Run VC courses. It is metadata and is not joined
one-to-one to the geometry hashes yet. `empirical_crosscheck.json` shows that
the archive contains forward/reverse pairs matching all four empirically
learned Gellhorn courses.

Rebuild from the converted XML and decoded script with:

```powershell
python tools\extract_game_racetracks.py
python tools\extract_race_menu_catalog.py
python tools\compare_racetrack_catalog.py
```

Full field notes, validation and caveats are in
`docs/ALL_RACETRACK_CATALOG.md` in the workspace and research bundle.
