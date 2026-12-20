# Architecture: Carpentry takeoff + Australian standards (shadow)

## Observed repository behavior

- `pb_carpentry_trade_authority.py` emits wall plates/studs/noggings/trusses/battens as **PROVISIONAL**, including truss counts from an assumed **900 mm** centres formula when only roof run length is known.
- `pb_source_truss_tie_down_shadow.py` parses connector callouts but **invents** wind class (`N2_N3`) and characteristic uplift (kN) when the text omits them.
- `pb_source_timber_roof_truss_pitch_shadow.py` already refuses assumed fink/pitch/spacing when absent (spacing defaults to `0.0`).
- VR `nominalRoofTrusses.ts` draws conceptual members and vertical rods for display only; it does not claim AS 1684 / AS 4440 authority.
- Frozen holdout truth includes `wall_bracing` object families and bracing-schedule closures; those files are **benchmark-defining** and stay untouched in this change.
- No first-class AS 4055 wind-class, AS 1684 bracing-unit, continuous cyclone-rod chain, or AS 4440 SpeedBrace shadow producers exist for timber residential carpentry.

## Inference

Commercial realism for Australian carpentry requires wind class, bracing units, continuous uplift path (roof → plate → stud → slab), truss layout marks, and SpeedBrace as typed CANDIDATE evidence before any BOQ promotion. Detection of the words “cyclone strap” is not FIRM capacity.

## Proposed change (this PR / shadow pack)

1. Add shadow parsers/authorities for AS 4055 wind class, AS 1684 wall bracing units, AS 1684 cyclone-rod / tie-down chains, and AS 4440 SpeedBrace.
2. Stop inventing missing wind class / uplift kN in truss tie-down parse results.
3. Stop minting roof truss counts from an implicit 900 mm spacing; require source spacing or explicit count, otherwise abstain the truss No. row.
4. Aggregate a carpentry AU standards review packet (CANDIDATE only, `takeoff_eligible=False`).
5. Synthetic positives, look-alike negatives, conflict/unknown abstention, and shadow guarantees.

## Benchmark observations that must not influence implementation

Lot16 / 3Laurel bracing schedule counts, lengths, resistance controls, and any frozen120 expected BOQ values are not algorithm inputs and are not edited here.

## Delivered in this change (shadow / provisional)

| Artifact | Role |
|---|---|
| `pb_source_as4055_wind_class_shadow.py` | Explicit N/C wind class only; no invented N2 |
| `pb_source_as1684_wall_bracing_unit_shadow.py` | Bracing units; kN/m only when printed |
| `pb_source_as1684_cyclone_rod_tie_down_chain_shadow.py` | Continuous uplift-path links |
| `pb_source_as4440_speedbrace_shadow.py` | SpeedBrace notes; no invented 45° |
| `pb_cursor_carpentry_au_standards_review_shadow.py` | Aggregated review packet |
| `tools/run_carpentry_au_standards_shadow.py` | Demo / callout CLI (shadow only) |
| Carpentry authority spacing gates | Studs/trusses/joists/battens abstain without source centres |
| Truss tie-down parse | No invented wind/kN/gauge/fasteners |
| VR layers + SpeedBrace preview | Illustrative only; `certified:false` |

## Follow-on (not this PR)

- Live OCR/text → callout feed into the review packet on original PDFs
- Source-authority validation on pinned private originals
- Any FIRM / customer promotion (requires separate authority path)
