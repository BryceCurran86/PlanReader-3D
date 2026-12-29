# Residential accuracy verification, 29 December 2026 (CL47 to CL50)

Code checked: `4f50b85eb052948e65acda9423de1f09517389dd`.

## The 96 signed items

The three houses were read again from their original PDF drawings and scored by the unchanged scorer against the signed answer files. The answer files were not changed, and the sealed outputs are byte-identical to the previous release.

- Matched within tolerance: **96 of 96**
- Missed: 0
- Outside tolerance: 0
- Conflicting sources: 0

The tolerance is 5%. The list at the end gives every item.

| House | Signed items | Measured | Within tolerance | Largest difference |
|---|---|---|---|---|
| Lot16 | 27 | 27 | 27 | +2.28% (WIR raked ceiling plane following 12 degree roof pitch area) |
| 3Laurel | 63 | 63 | 63 | -2.76% (Garage ceiling plane area) |
| Q5446 | 6 | 6 | 6 | +2.78% (Ground-floor Living porcelain-tile floor surface) |

These houses were used while the app was developed, so 96 of 96 does not predict the score on a plan it has never seen. The app also produced figures for these houses that have no signed answer. They are not covered by this score.

## Acacia

Acacia has no signed answer file, so nothing here is checked against an answer. These are the app's own readings.

| Reading | Figure | Status in the app |
|---|---|---|
| Floor, net | 149.1 m² | Measured |
| Ceiling | 108.4 m² | Measured |
| Outside wall | 65.1 m | Measured |
| Roof, on the slope | 176.2 m² | Measured |
| Slab | 122.7 m² | Measured |
| Doors and windows | 22 | Measured |

Entry, living, kitchen and meals have no walls between them, so they are one 68.0 m² space. The legend therefore does not give 14 separate traced rooms. Six hinged doors are read; the other two swings drawn are cupboard doors. One 2.1 m² space has no name.

## How much is settled on other plans

"Measured" means that the app read the line from the drawing. It does not mean that somebody checked it against an answer.

| Plans | Files | Floor plans | Lines | Measured | Estimate | Needs review |
|---|---|---|---|---|---|---|
| House plans supplied by the owner | 10 | 12 | 1,274 | 64% | 35% | 1% |
| House, townhouse and apartment sets from public sites | 47 | 93 | 6,906 | 42% | 33% | 25% |

On the ten owner plans, 13 lines need review. Nine are wall tile and paint lines where the plan does not say how high the wet rooms are tiled, three are electrical symbols that cannot be told apart, and one is eaves lining with no width given.

## Speed (CL45): target not met

Whole read of one plan set on the owner's laptop, with one small job running beside it. The target is 45 seconds for a standard single-storey house.

| Plan | Time |
|---|---|
| Lot16 | 38 s |
| Lot 1732 | 45 s |
| Acacia | 58 s |
| 3Laurel | 82 s |
| Q5446 (two storeys) | 173 s |

## Tests

- 4,166 tests in the residential and pipeline suites pass and 2 fail. Both failures are the Maryborough doorway tests that failed before this work.
- 862 tests that read the original plans pass and 2 fail. Both failures are 3Laurel tests that failed before this work.
- 47 public plan sets were read before and after, and every changed line was gone through. Doubtful ones were compared with the drawings by eye.

## Known limits

- Large apartment sets still have unnamed rooms and outside walls that do not close. Their lines stay on "Needs review".
- Scanned plans are only partly read.
- Retaining walls and fences are measured where the sheet shows which lines they are: a printed length, a layer named for them, or (walls only) the legend's own pattern. Otherwise the places named are counted and the length is left to be measured.
- Every page is registered under the title printed on it, read from the place that set prints its titles, or from a picture of the title block where the lettering is a scan or drawn as lines. A page with no title that can be read says "No name printed"; none is guessed.
- Downpipes are counted one for each label, so two pipes sharing one label count once. The line is an estimate, not a measurement.
- Footing volumes are not given. In the 81 plan sets searched, no house plan prints a footing or edge beam size that can be used; they refer to the engineer's details.
- An electrical plan with no legend is not counted, because guessing the symbols gives false counts.

## Repeating this

```
python -m tools.residential_accuracy_report <run folder>
```

The folder holds the sealed outputs and identity maps that the scorer reads.

## Every signed item

### Lot16

| Item | Expected | Measured | Difference |
|---|---|---|---|
| 0615 SGW area | 0.900 m2 | 0.900 m2 | +0.000 m2 (+0.00%) |
| 0621 SGW area | 1.260 m2 | 1.260 m2 | +0.000 m2 (+0.00%) |
| 0630 fixed glass area | 1.800 m2 | 1.800 m2 | +0.000 m2 (+0.00%) |
| 0906 SGW obs area | 0.540 m2 | 0.540 m2 | +0.000 m2 (+0.00%) |
| 1215 SGW obs area | 1.800 m2 | 1.800 m2 | +0.000 m2 (+0.00%) |
| 1218 SGW #1 area | 2.160 m2 | 2.160 m2 | +0.000 m2 (+0.00%) |
| 1218 SGW #2 area | 2.160 m2 | 2.160 m2 | +0.000 m2 (+0.00%) |
| 2124 corner stack opening area | 5.040 m2 | 5.040 m2 | +0.000 m2 (+0.00%) |
| 2127 stacker door area | 5.670 m2 | 5.670 m2 | +0.000 m2 (+0.00%) |
| 2148 panel lift door area | 10.080 m2 | 10.080 m2 | +0.000 m2 (+0.00%) |
| 1200 front entry hinged opening area | 2.520 m2 | 2.520 m2 | +0.000 m2 (+0.00%) |
| 870 laundry external hinged opening area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| 870 garage personnel external hinged opening area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal 870 mm hinged room-access opening: bed3 area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal 870 mm hinged room-access opening: bed2 area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal 870 mm hinged room-access opening: bath area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal 870 mm hinged room-access opening: laundry area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal 870 mm hinged room-access opening: bed1 area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal 870 mm hinged room-access opening: wir area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal 870 mm hinged room-access opening: ensuite area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal 870 mm cavity-slider room-access opening: wc area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal 870 mm hinged room-access opening: garage to entry area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Garage flat ceiling plane area | 38.940 m2 | 39.732 m2 | +0.792 m2 (+2.03%) |
| Ensuite raked ceiling plane following 12 degree roof pitch area | 7.341 m2 | 7.471 m2 | +0.130 m2 (+1.76%) |
| WIR raked ceiling plane following 12 degree roof pitch area | 3.014 m2 | 3.083 m2 | +0.069 m2 (+2.28%) |
| Ensuite tiled floor surface area | 7.181 m2 | 7.181 m2 | +0.000 m2 (+0.00%) |
| WIR vinyl floor surface area | 2.948 m2 | 2.948 m2 | -0.000 m2 (-0.01%) |

### 3Laurel

| Item | Expected | Measured | Difference |
|---|---|---|---|
| Bed 2 1200 x 1810 ASW area | 2.172 m2 | 2.172 m2 | +0.000 m2 (+0.00%) |
| Bed 3 1200 x 1810 ASW area | 2.172 m2 | 2.172 m2 | +0.000 m2 (+0.00%) |
| 1200 x 1810 ASW #3 area | 2.172 m2 | 2.172 m2 | +0.000 m2 (+0.00%) |
| 1200 x 1810 ASW #4 area | 2.172 m2 | 2.172 m2 | +0.000 m2 (+0.00%) |
| 1800 x 2410 ASW #1 area | 4.338 m2 | 4.338 m2 | +0.000 m2 (+0.00%) |
| 1800 x 2410 ASW #2 area | 4.338 m2 | 4.338 m2 | +0.000 m2 (+0.00%) |
| 1800 x 2410 ASW #3 area | 4.338 m2 | 4.338 m2 | +0.000 m2 (+0.00%) |
| 1800 x 2410 ASW #4 area | 4.338 m2 | 4.338 m2 | +0.000 m2 (+0.00%) |
| 1800 x 610 ASW obs area | 1.098 m2 | 1.098 m2 | +0.000 m2 (+0.00%) |
| 1800 x 900 ADH #1 area | 1.620 m2 | 1.620 m2 | +0.000 m2 (+0.00%) |
| 1800 x 900 ADH #2 area | 1.620 m2 | 1.620 m2 | +0.000 m2 (+0.00%) |
| 1800 x 910 ASW area | 1.638 m2 | 1.638 m2 | +0.000 m2 (+0.00%) |
| 2100 x 1500 ASD area | 3.150 m2 | 3.150 m2 | +0.000 m2 (+0.00%) |
| 2100 x 2100 ASD area | 4.410 m2 | 4.410 m2 | +0.000 m2 (+0.00%) |
| 2100 x 2700 ASSD area | 5.670 m2 | 5.670 m2 | +0.000 m2 (+0.00%) |
| 2100 x 4800 panel lift door area | 10.080 m2 | 10.080 m2 | +0.000 m2 (+0.00%) |
| 600 x 1210 ASW obs #1 area | 0.726 m2 | 0.726 m2 | +0.000 m2 (+0.00%) |
| 600 x 1210 ASW obs #2 area | 0.726 m2 | 0.726 m2 | +0.000 m2 (+0.00%) |
| 600 x 1510 ASW #1 area | 0.906 m2 | 0.906 m2 | +0.000 m2 (+0.00%) |
| 600 x 1510 ASW #2 area | 0.906 m2 | 0.906 m2 | +0.000 m2 (+0.00%) |
| 1200 main entry hinged opening area | 2.520 m2 | 2.520 m2 | +0.000 m2 (+0.00%) |
| 870 granny-flat porch entry hinged opening area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| 870 garage personnel external hinged opening area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Garage ceiling plane area | 36.400 m2 | 35.397 m2 | -1.003 m2 (-2.76%) |
| Granny-flat alfresco ceiling plane area | 10.500 m2 | 10.500 m2 | +0.000 m2 (+0.00%) |
| Granny-flat internal ceiling plane area | 56.094 m2 | 56.094 m2 | +0.000 m2 (+0.00%) |
| Granny-flat porch ceiling plane area | 1.400 m2 | 1.400 m2 | +0.000 m2 (+0.00%) |
| Main-house alfresco ceiling plane area | 13.600 m2 | 13.600 m2 | +0.000 m2 (+0.00%) |
| Main-house internal ceiling plane area | 158.925 m2 | 158.925 m2 | +0.000 m2 (+0.00%) |
| Main-house porch ceiling plane area | 7.500 m2 | 7.500 m2 | +0.000 m2 (+0.00%) |
| Main bathroom tiled floor surface area | 5.170 m2 | 5.170 m2 | +0.000 m2 (+0.00%) |
| Main WC tiled floor surface area | 1.732 m2 | 1.732 m2 | +0.000 m2 (+0.00%) |
| Main laundry tiled floor surface area | 5.174 m2 | 5.174 m2 | +0.000 m2 (+0.00%) |
| Granny-flat ensuite/laundry tiled floor surface area | 6.489 m2 | 6.489 m2 | +0.000 m2 (+0.00%) |
| Media room vinyl floor surface area | 13.146 m2 | 13.146 m2 | +0.000 m2 (+0.00%) |
| Bed 2 vinyl floor surface area | 12.600 m2 | 12.600 m2 | +0.000 m2 (+0.00%) |
| Bed 3 vinyl floor surface area | 12.600 m2 | 12.600 m2 | +0.000 m2 (+0.00%) |
| Laundry D tile skirting strip area | 0.585 m2 | 0.585 m2 | +0.000 m2 (+0.00%) |
| Main bathroom C shower tile finish area | 1.890 m2 | 1.890 m2 | +0.000 m2 (+0.00%) |
| Ensuite B full-height shower return tile finish area | 2.430 m2 | 2.430 m2 | +0.000 m2 (+0.00%) |
| Ensuite D full-height shower return tile finish area | 2.430 m2 | 2.430 m2 | +0.000 m2 (+0.00%) |
| GF Ens/Ldry B full-height shower return tile finish area | 2.430 m2 | 2.430 m2 | +0.000 m2 (+0.00%) |
| GF Ens/Ldry D full-height shower return tile finish area | 2.430 m2 | 2.430 m2 | +0.000 m2 (+0.00%) |
| Main ensuite rear shower wall flat tile face after niche and 600x1210 window deductions area | 3.570 m2 | 3.570 m2 | +0.000 m2 (+0.00%) |
| GF ensuite rear shower wall flat tile face after niche and 600x1210 window deductions area | 4.083 m2 | 4.083 m2 | +0.000 m2 (+0.00%) |
| Internal room-access 720 mm cavity-slider opening area | 1.512 m2 | 1.512 m2 | +0.000 m2 (+0.00%) |
| Internal room-access 870 mm cavity-slider opening area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal room-access 870 mm hinged opening area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal room-access 1200 mm cavity-slider opening area | 2.520 m2 | 2.520 m2 | +0.000 m2 (+0.00%) |
| Internal room-access 870 mm cavity-slider opening area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal room-access 870 mm hinged opening: Bed 3 area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal room-access 870 mm hinged opening: Bed 2 area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal room-access 870 mm hinged opening area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal room-access 720 mm cavity-slider opening area | 1.512 m2 | 1.512 m2 | +0.000 m2 (+0.00%) |
| Internal room-access 870 mm hinged opening area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal room-access 870 mm hinged opening area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal room-access 720 mm cavity-slider opening area | 1.512 m2 | 1.512 m2 | +0.000 m2 (+0.00%) |
| Internal room-access 870 mm hinged opening area | 1.827 m2 | 1.827 m2 | +0.000 m2 (+0.00%) |
| Internal room-access 720 mm hinged opening area | 1.512 m2 | 1.512 m2 | +0.000 m2 (+0.00%) |
| Internal 1200 mm vertical sliding joinery opening area | 2.520 m2 | 2.520 m2 | +0.000 m2 (+0.00%) |
| Internal 1800 mm vertical sliding joinery opening area | 3.780 m2 | 3.780 m2 | +0.000 m2 (+0.00%) |
| Internal 1800 mm vertical sliding joinery opening area | 3.780 m2 | 3.780 m2 | +0.000 m2 (+0.00%) |
| Internal 1800 mm vertical sliding joinery opening area | 3.780 m2 | 3.780 m2 | +0.000 m2 (+0.00%) |

### Q5446

| Item | Expected | Measured | Difference |
|---|---|---|---|
| Alfresco floor area independently closed by 3000 x 4000 figured dimensions | 12.000 m2 | 12.000 m2 | +0.000 m2 (+0.00%) |
| Ground-floor ensuite tiled floor surface | 4.222 m2 | 4.247 m2 | +0.025 m2 (+0.59%) |
| First-floor ensuite tiled floor surface | 5.957 m2 | 5.966 m2 | +0.009 m2 (+0.15%) |
| First-floor bathroom tiled floor surface | 5.845 m2 | 5.844 m2 | -0.001 m2 (-0.01%) |
| Ground-floor laundry tiled floor surface independently measured on architectural and electrical plans | 4.186 m2 | 4.211 m2 | +0.024 m2 (+0.58%) |
| Ground-floor Living porcelain-tile floor surface | 12.920 m2 | 13.280 m2 | +0.359 m2 (+2.78%) |
