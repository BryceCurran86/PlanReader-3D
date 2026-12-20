# GPT Accuracy 3 — measurement and commercial validation handoff

## Baseline and authority boundaries

Integration base: `09c628813b1ee218bc2c866f542464b7fcb826d8`
(`integration/accuracy-maryborough-lot16-dec14`, validation PR #5354).
Track #4764 and master board #5086; only Accuracy 1 coordinates the shared
exact-head Frozen120 and protected-original execution. Do not independently
launch that execution from this lane. The original engine is the sole
commercial pipeline; candidates and review-only rows are not billable facts.

Historical donor reconciliation performed on the exact Git tree:
- #5340 `49a7173683f78a58be3054a5efde3b5edc575a7a` is recovered via
  `b1e6ca354df87211616c7076cedf759ea2e6f08a`; both patches have identical
  stable patch ID `f0d62666b3eac042d2ac02f8928331e0305bba10`. Later section
  metric and RCP revisions must be preserved, not replaced by the old donor.
- #5330 `fc1890d`, `fd60be5` are ancestors (PWD source doorway evidence and
  registry/customer scope). #5344 `ba6fa1d`, `e9538c3`, `bceafdf`,
  `9ef6c31`, `3d654f2`, `c1f0c92` are ancestors (native repeated marks,
  mixed finish regions and finished-face links).
- Commercial floor recovery `caec6ee`, installation work projection
  `893a601`, and independent roof/gable donor `d4552a1` are in the
  consolidated history. Do not reapply their patches.

## One focused runner, five disjoint task lanes

The existing `tools.agent_fast_gate` fixed test registry now has five
Accuracy 3 lanes. Run any source-free lane with:

    python -B -m tools.agent_fast_gate --lane accuracy3-h55-surfaces
    python -B -m tools.agent_fast_gate --lane accuracy3-h60-roof
    python -B -m tools.agent_fast_gate --lane accuracy3-h61-installation
    python -B -m tools.agent_fast_gate --lane accuracy3-h64-commercial
    python -B -m tools.agent_fast_gate --lane accuracy3-h68-retention

Each uses existing tests, `not original and not private`, and fails if a
listed module is absent. A passing focused lane does not attest dual-Python
CI, original PDF execution, commercial promotion, benchmark or deployment.
Tests with "original" in the name that construct synthetic PDFs are also
excluded by this generic selector; run these explicitly when reviewing the
affected synthetic module. No private source or benchmark truth was included
in these lanes.

## Feature-by-feature evidence map

Coded = implementation present. Connected = caller located on normal
measurement/publication route, not proof it actually ran against originals.
Partial = specific unresolved authority/path, not a completion tick.
Tests are existing source-free lane coverage; exact results are in the
handoff PR receipt, not inferred from file presence.

| Master / feature | Existing authority and consumer | Coded / activation / connection | Focused lane | Original source / live gate |
|---|---|---|---|---|
| H55 independent floors | `publish_live_floor_area_quantities`, `seal_live_floor_sections` in `project_live_section_customer_output`; called in Analyse and source-closed handoff | present / live caller / connected for eligible exact owner | H55 | current original seal, all rooms and no competing areas unverified |
| H55 independent flat ceilings | `publish_live_ceiling_area_quantities`, `seal_live_ceiling_sections`, chain/registered RCP publishers | present / caller found / connected for eligible exact metric | H55 | independent coverage and heights on actual source unverified |
| H55 raked, pitched, feature ceilings | chain publisher uses native raked pitch witnesses and independently documented feature composer; universal raked issuer itself remains candidate-only | present / chain caller found / partial coverage; no unsupported plain ceiling fallback | H55 | pitch-to-specific-plane/section, complete nonrectangular features and current source/customer parity needed |
| H55 gross/net internal and external wall | existing gross/physical net publishers; `pb_chain_room_wall_face_shadow` actual wall ring path; bound wall finish issuer | present / multiple production connections / partial authority | H55 | actual full opening universe and per-face finish ownership needed |
| H55 opening deductions | existing `pb_opening_deduction_applicability_authority` and physical net-wall boolean consumption | present / connected for authenticated host/void | H55 | all real doors/windows widths/heights/hosts from Accuracy 2; wall retained above frame |
| H60 roof, gables, fascia, gutter, soffit | `measure_source_roof_covering` and `project_source_gable_roof` called by normal extractor; separate VR roof/gable components and draft budget | present / extractor projection / partial; general roof-face/ridge/elevation and independent soffit/trim issuance not proven | H60 | original roof plan and elevations + non-overlapping roof faces and separate measured trim, not VR estimates |
| H55 material specifications and hatches | source-authenticated region/finish session, native mark discovery, wall-finish binding | present / existing section path / partial | H55 | real legends/specification and deduplicated physical ownership |
| H55 multiple finish sections | `seal_live_floor_sections` / `seal_live_ceiling_sections`; independent parent metric and disjoint region admission | present / connected for eligible parents | H55 | grouped native label ambiguity and complete material coverage |
| H61 finished face flooring / 11 mm / doorway | `project_live_floor_installation_work` called by Analyse; existing original finished-face and closed-leaf transition recognizers | present / connected as review-only work; not automatically billable authority | H61 | actual installed polygon proof: applicable allowance, adjacent join below closed door, no gap/overlap, exact cost reconciliation |
| H55 structural islands and interior holes | grouped net parent metric, native island footprints, independent floor/RCP section authority | present / connected for verified holes | H55 | full actual interior exclusion inventory and protected rows |
| H55 grouped physical rooms and sections | existing grouped net metric + finish/section publisher, repeated native marks, physical room identity from Accuracy 2 | present / connected conditionally | H55 | grouped Food Prep/Wash Up/Dry Store parent and true sectional ownership |
| H64 commercial quantities / quote / export | source-closed sealer, commercial takeoff adapter, customer verifier, existing exact quote/costing contracts | present / production projection and checked costing / partial pilot workflow | H64 | actual quote/export, trade scope, units and no duplicates |
| H64/H62 3D edits and costing | `pb_vr_editable_construction_recalc_engine` geometry/quantity calculation; `pb_vr_live_costing_wsgi` source-checked cost route | present / cost endpoint present / complete editor-to-recalculation integration not established by isolated tests | H64 | actual geometry edit, source identity, quantities/price before/after, browser/headset confirmation |
| H68 historical retention and comparison | `compare_verified_customer_retention`, `compare_protected_roster`; AG35 report uses exact comparison rather than ID counts | present / existing audit tools / source-free proof only | H68 | same independently pinned original source replay, historical roster manifest and immutable signed/customer bodies; no scoring without frozen evaluator |

## Acceptance framework for Accuracy 1's single execution

1. Pin exact consolidated Git head, original input-bundle digests and
   unchanged frozen120 scorer. Run the existing owner benchmark once via
   the approved owner workflow only; keep results and private originals
   outside the app tree. Record source roles, revision, page/viewport,
   canonical physical IDs and authority for each emitted quantity.
2. For every scope retain the original sealed run and customer rows. Use
   `tools.audit_owner_retention_receipts` with independent baseline and
   candidate locations, owner protected-roster manifest and expected count
   65; do not use the candidate's IDs/count as its own baseline. The
   in-memory AG35 report now verifies exact signed quantities/customer bodies,
   reports missing/changed/competing identities, and does not certify
   original source bytes, independent execution, or live state.
3. For each family join on source revision, physical entity and independently
   measured surface/section, never label alone. Verify source→seal→customer
   bijection using `verify_sealed_customer_output`. Report missing, duplicate,
   invalid, abstained and additive records separately; no commercial promotion
   when source/metric authority is unresolved.
4. Mangrove blind comparison: freeze the **app-generated** takeoff and its
   source/commit hashes before independent quantities or marked reference are
   disclosed to the engine. Compare against the independently finalized
   Mangrove register outside production and outside Frozen120. Use matching
   building/storey/physical feature/finish/unit and distinguish net/gross,
   openings, roof face vs gable wall, soffit, fascia and gutter. Keep competed
   or unmapped identities separate, compare quantities only after a unique
   identity match, and label provisional independent references rather than
   accepting them as truth. Never feed reference amounts into measurement,
   calibration, prediction or frozen120 score.
5. Upload no original PDFs, private reports or source amounts to GitHub.
   Accuracy 1 reports the exact shared execution evidence, Accuracy 2 reviews
   upstream structural omissions, Accuracy 3 reviews downstream physical
   ownership, independent metric and commercial projection. Deployed version
   and actual working app evidence are separate gates.

No change to benchmark-defining files, expected values, tolerances, source
input bundles or scorer. No live completion asserted.
