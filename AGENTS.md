# PlanReader-3D agent contract

## Owner 13 December 2026 ? single release / original-source replay (mandatory)

MAX consolidates and freezes one clean release SHA containing current main before
expensive acceptance. Run `python -B -m tools.owner_release_control freeze --head FULL_SHA`
from that checkout. Queue unrelated changes; do not move the frozen branch during
OSR. Both official Git checkout benchmark and signed original retention CLIs
enforce a shared per-user OS lock and the frozen head. The signed retention CLI
reuses an exact-head successful receipt only after rechecking source, archive,
environment and output files. Do not launch legacy bypass commands or simultaneous
expensive source runs. Portable archive benchmark is serialized and separately
identified; it does not certify a Git release. Existing source-free CI and
private-source security requirements remain unchanged.

Before merge, use `python -B -m tools.owner_release_control check-retention --head FULL_SHA`
to reverify both original signed retention receipts. This is only one gate:
required exact-head CI, applicable original-source application acceptance and
protected broader retention still apply. Merge the verified head only, then
confirm actual deployed/local app identity and test the production UI and outputs.
Never call donor tests, a healthy HTTP server, or a local receipt live completion.
Record results in #4764/#5086. If a defect requires a different candidate, first
record the reason, then `python -B -m tools.owner_release_control retire --head FULL_SHA --reason "concrete reason"`.
For the GitHub signed-retention status, run
`python -B -m tools.owner_release_control publish-retention --head FULL_SHA`
from the frozen candidate after both signed retentions pass. Only a status is
posted, never private receipts. Main branch protection requires both Python CI
contexts and a PR; do not disable protection to avoid a check. The signed
retention status is pinned to the candidate commit. During the transition use
the control checkout with `--candidate-repo PATH` to freeze the existing
candidate, and `adopt-retention --head FULL_SHA --candidate-repo PATH --project
lot16|maryborough --pdf ORIGINAL --archived SIGNED_BASELINE --output COMPLETED_RUN`
to verify and register an already completed exact-head original replay. It
rejects stale SHA/tree, wrong source/archive or changed signed bytes. Do not
replace a valid current release or repeat a completed run just to add tooling.

After merge, open the actual v133 application in an authenticated admin tab of
a local browser with loopback-only remote debugging. Run
`python -B -m tools.owner_release_control verify-live --head FROZEN_SHA --url URL --debug-port PORT`.
The gate checks current remote main's exact tree, the running app build SHA,
and a fresh browser-triggered read-only synthetic floor/ceiling/Builder smoke.
It fails if either signed retention is missing or the app is stale or fails.
This does not certify full original drawing accuracy, real customer quotes or
hosted deployment authority; original-source application acceptance remains
separate and required. Never expose the browser debug port to a network.

Retiring does not approve a release. Original receipts stay private. Never change
benchmark truth or weaken authority to satisfy this gate.

## Owner 24 November 2026 — active PlanReader team

- **GPT MAX** owns the remaining GPT1, GPT2 and GPT3 lanes, including Acacia
  source admission, Q5446 floors and customer output, cross-sheet and finish
  authority, Lot16 host/frame integration, signed/customer retention, the
  local benchmark and merge decisions.
- **Claude** owns original footprint, wall, installed-opening and room-ring
  geometry, canonical preview work and 3Laurel.
- **Antigravity** owns Maryborough source registration, finish-source evidence
  and schedule parsing. Coordinate his source handoffs with Claude and GPT MAX.

Use the [owner handoff in #4135](https://github.com/BryceCurran86/PlanReader-3D/issues/4135#issuecomment-7111817975)
and record exact function claims there before editing. The older assignments
below document prior work and the donor lanes. Use the active assignments above
for any unfinished work and continue with the existing acceptance rules.

## Owner 24 November 2026 — retired private GitHub runner (current, mandatory)

**There is no longer a private-source GitHub runner or companion-source workflow to
fix, start, wait for or recreate.** Merged PR #4658 retired the hosted original
PDF provisioning, private CI credentials and private companion benchmark paths.
A missing private CI runner is NEVER a release blocker: stop citing it in
coordination reports, review checklists and agent handoffs. Do not recreate
`ORIGINAL_SOURCES_TOKEN`, source-provisioning workflows or self-hosted
private GitHub Actions jobs to get a score.

**Official original benchmark:** use the Windows app checkout or a fresh,
SHA-256-pinned app ZIP on an authorized isolated execution environment.
No PC connectivity is required. Run `python -B -m tools.run_frozen120_owner_benchmark`
with `--input-bundle` pointing to an external root containing `sources/` and
`identity-maps/`; the runner also discovers a sibling `benchmark-inputs` root
or `~/PlanReader/benchmark-inputs`. Explicit paths/configuration remain supported.
For ZIP execution supply `--app-archive` and independently pinned
`--archive-sha256`; a ZIP comment alone does not prove a Git revision. The
archive and extracted bytes must match throughout execution. First use
`--check-only`, then execute with the existing disconnected-network guard
(e.g. a network namespace on Linux, or `--linux-process-isolation` with
libseccomp installed to deny sockets in the trusted benchmark process tree). Private results stay outside the app tree.
GitHub Actions remains source-free Python 3.13/3.14 and regression/security CI only.
Historical protected replay means original-source-to-signed-customer acceptance
in the authorized isolated environment, not a hosted private runner.

Retiring the runner does **not** certify replay or relax source identity,
physical/metric authority, signed/customer byte retention, security or the
unchanged frozen120 scorer. A verified file preflight alone cannot publish a
benchmark score. If an exact-head real local source→issuer→sealed customer
execution is unavailable or fails, report the particular producer/record
failure as UNVERIFIED/ABSTAIN/BLOCKED and progress independent tasks, never
pretend private CI needs to be restored.


## Owner zero job-specific production rule — 21 November 2026 (mandatory for ALL agents)

**No fix may be built around one named drawing, benchmark item, door, room, page,
source SHA, source coordinates, or expected result.** Apply a single
source-driven wall/opening/room, dimension/height, cross-sheet registration,
finish and customer quantity rule to ALL plans. A job is a held-out **test
fixture**, not a hidden selector for the measuring engine. Do not use
frozen120 expected counts/values as algorithm inputs or call a one-project
source-positive diagnostic a cross-project accuracy gain.

**Allowed:** immutable original-source SHA/revision verification, source
manifests, independently authenticated page/view IDs and dimension witnesses,
per-client material selections, project-specific regression tests, exact
source/customer retention adapters and read-only source reports. These are
source evidence, not an excuse for a production rule choosing a hardcoded
location, 2040/2100 default over a real schedule, source page 7/11 pair,
"OFFICE" label or fixed ceiling area for one drawing.

**Before EACH agent's PR merge:** (1) audit changed production functions,
their live callers and existing source-specific defaults; (2) move any
job-specific detector/issuer condition into **genuine source-provided typed
evidence** consumed by a generic algorithm; (3) test at least two structurally
different plan styles, the applicable protected original projects and
negative geometry/revision/identity cases; (4) preserve exact existing
signed/customer rows, dual Python 3.13/3.14 CI and frozen120; (5) report
unknowns/ABSTAIN instead of faking an extra match. Do not duplicate an agent's
existing implementation or delete signed evidence just to remove job literals.

**Known unresolved mainline P1:** the shared
`pb_source_cross_view_floor_correspondence_shadow.py` still contains
Maryborough-special room/page/coordinate/ceiling branches and one literal
source ceiling area; its live caller makes this a genuine generalisation
blocker. MAX/GPT2 must replace it with producer-owned cross-view geometry and
prove retained original customer outputs. Owner audit
[issue #4594](https://github.com/BryceCurran86/PlanReader-3D/issues/4594)
is the existing backlog; do not create a duplicate. The source-neutral
`tools/audit_no_job_specific_shared_rules.py` regression checks common
producer modules and explicitly does NOT certify this known legacy offender.

## Mandatory private-source reuse — no repeat upload requests (20 November 2026)

The owner has already supplied and verified the complete 18-original-PDF PlanReader source archive, retained in the user's **private ChatGPT Library**. Before requesting any source file, agents MUST check currently attached files, prior conversation uploads and the Library (files.list/files.search), and materialize the existing private archive to the authorized execution environment if not automatically mounted. Do NOT ask the owner to upload an original already present.

Use `python tools/run_verified_planreader_sources.py --check-only` to discover the already-mounted archive and verify 18/18 PDFs, byte counts and SHA-256; then use `python tools/run_verified_planreader_sources.py` (or --project 3Laurel/Lot16/Maryborough/Q5446/Acacia) to run only the actual original source-native preview. This launcher calls the approved exact-head native runner, NEVER the supplementary raster/inside-face diagnostic; no private inputs go to public GitHub.

An inaccessible checkout is a **code execution blocker**, not proof the owner failed to supply drawings. If the full app checkout is inaccessible, state that and continue other tasks; do not repeatedly ask for uploads or PC access instead of looking in Library. A passed source integrity preflight is NOT a completed native preview or official frozen120 score.

## Owner mandatory canonical trace-route safeguard — 20 November 2026 (highest priority)

**Never infer a regression or accuracy score from a diagnostic substage.** For a request to
run or evaluate PlanReader's actual external footprint/room tracing, first read the current
original-app UI route and execute `pb_new_source_trace_preview.source_native_trace_preview`
(the source-native wall/doorway/room producer, including
`attempt_source_native_outer_wall_first`). Use the exact-head CLI
`tools/run_canonical_source_native_preview.py` for private original-PDF preview runs.
It refuses an unverified PDF SHA, unpinned checkout, wrong producer, old raster-envelope
fallback or customer/metric promotion. A CANDIDATE is only unverified topology, not FIRM.

`pb_external_footprint_first_trace.trace_external_footprint_first`,
`pb_external_footprint_inside_face_runtime.run_inside_face_footprint_runtime_stage`,
and `tools/run_original_footprint_first.py` are SUPPLEMENTARY diagnostics, not the
single official source-native app preview and never the frozen120 score.
When a diagnostic result contradicts previous source-positive evidence, run the SAME
canonical producer at known-good and current exact commits on the SAME pinned PDF
before claiming a regression. Report the producer, exact Git HEAD, original PDF SHA,
page, source-native path IDs, outside/party-wall authority, and run class separately.
If current full checkout/private sources are inaccessible, report BLOCKED; do not
replace a missing run with an alternative algorithm. For official scores use the
unchanged original source-closed project/customer replay plus protected frozen120 scorer,
not a preview. See `docs/engineering/CANONICAL_TRACE_ROUTE_CONTRACT_20261120.md`.



## Owner one-app production consolidation directive (12 November 2026)

**Original PlanReader is the only commercial measurement app and quantity pipeline.**
Use the current producer-owned pb_* source/physical/metric/quantity,
canonical customer output and immutable four-project frozen120 scorer.

planreader_next / draft PR #4284 is now a research/source-evidence donor,
NOT a second commercial measuring system, alternative quantity issuer or
customer app. Preserve useful code, source receipts and tests. Port
source-positive algorithms to original producers on bounded branches;
do not wholesale merge the new engine or lose existing original work.

Required original measuring sequence: trace the external footprint from
actual painted wall ink, connect internal walls, authenticate doors/frames
and openings, close doorway gaps for TOPOLOGY ONLY, recover actual enclosed
rooms without inventing walls between named open sections, then measure
finished faces, floor/ceiling finishes and openings using original issuers.
Invisible white background rectangles are not physical walls.

Owner door-frame rule: wall continues above the authenticated opening's
frame head to the authenticated ceiling/wall height unless source plans
show a full-height void, upper transom or another real exception.
Temporary doorway closures do not become full-height physical walls.
The original net-wall issuer retains the wall over valid openings.

Preserve original private PDFs, frozen120 (27/24/63/6), 20k cap, 2.5pt
snap, all signed Lot16 opening records and Maryborough floor records,
and customer lineage. No new customer amount from a shadow candidate.
See docs/engineering/ONE_APP_PRODUCTION_CONSOLIDATION_20261112.md.


## Owner autonomous completion directive — 2026-11-10

Continue assigned source-to-customer and benchmark work autonomously until the
documented acceptance conditions are met. Use the latest claims on #4135 and
the [earlier completion queues](docs/engineering/AUTONOMOUS_COMPLETION_QUEUES_20261110.md)
to connect the current assignments to pending work.

- An architecture report is followed by implementation and validation within
  the same authorized task. Do not stop at "waiting for MAX/review/approval".
  External review and formal approval votes are optional; required source,
  physical/metric authority, automated checks and signed/customer retention are
  mandatory. No missing evidence may be promoted to avoid a wait.
- Freeze each handoff's full SHA while CI or protected replay runs. Immediately
  take the next independent task in your queue in a separate branch/worktree.
  Keep one active implementation claim per function; never overwrite another
  agent's branch or borrow a result from a different tree.
- A blocked object retains its source-backed ABSTAIN/CONFLICT. Record its exact
  first failing gate, evidence needed and owner, then advance another actionable
  task. Do not repeat an unchanged costly replay or end a session merely because
  one review/run is pending. Checkpoint unfinished work before runtime limits.
- Each agent owns its end-to-end evidence packet and final diff review. Merge
  eligible changes after all applicable acceptance evidence passes, coordinating
  the integration order and expected head with MAX. No unrelated review response
  is a prerequisite. Benchmark/source-inventory evidence stays separate from
  production code and never changes frozen120 values, IDs, tolerances or scoring
  rules merely to enable publication.
- Latest owner corner decision: **both 2124 stackers meet at the corner and the
  shared 2124 callout describes both**. This supersedes labelled-leg-only notes
  for that authenticated corner assembly; it does not authorize transferring
  unrelated labels or source ownership between pages, revisions or assemblies.

The directive records work authorization; GitHub comments do not launch or keep
an external agent process alive. Report execution and progress only when observed.

## Owner standard external-door height estimate rule — 2026-11-25 (current)

**Where a specific standard external-door height is not stated on the door schedule, elevations or plans, assume 2040 mm for a provisional estimate unless otherwise specifically noted.** Use an authenticated door-specific schedule/elevation height in preference to the assumption, and do not hide explicit conflicts or exceptions. The default is restricted to source-authenticated **standard external doors**; internal doors, windows, garage panels and joinery retain their own evidence requirements.

This owner-authorized estimating assumption must be labelled **"Assumed 2040 mm — verify on site"** and tracked with review provenance. Source-authenticated measurements and frozen benchmark scoring require independent drawing evidence for the dimension, opening kind, host, frame and width. See the [owner external-door height policy](docs/engineering/OWNER_EXTERNAL_DOOR_HEIGHT_POLICY_20261109.md). The read-only resolver is `pb_external_door_height_estimate_policy.py`.

## Owner three-agent succession — 2026-11-06 (historical assignments)

This handover records the earlier transfer of the GPT1, GPT2 and GPT3 backlog to GPT MAX, Claude and AntiGravity. Use its references to recover code and source evidence for the active team assignments above.

**Mandatory master handover:** [docs/engineering/HANDOVER_GPT123_TO_GPTMAX_CLAUDE_ANTIGRAVITY_2026-11-06.md](docs/engineering/HANDOVER_GPT123_TO_GPTMAX_CLAUDE_ANTIGRAVITY_2026-11-06.md). Read it alongside this contract and the playbook before touching work inherited from the three retired agents.

| Agent | Role in the 6 November handover |
|---|---|
| **GPT MAX** | Overall technical/integration/release lead; former GPT3 pinned private-original replay, signed/customer lineage and frozen four-project 120 scorer; former GPT1 quantity/customer release integration; existing Lot16 source host/frame work. Coordinates conflicts, final-head CI, source verification and safe merges. |
| **Claude** | Former GPT2 Maryborough pages 7/11/9 physical room/FT2/FT3/D13-D15/RCP source interpretation; former GPT1 finish and ceiling issuers/customer output; former GPT3 family semantic/lineage verification; related glazing-source work. |
| **AntiGravity** | Former GPT1 original metric/physical quantities and native observation memory; former GPT2 W2-W4 source geometry/room/doorway/ceiling physical bindings; former GPT3 memory-bound source-role runtime and existing Lot16 structural wall/host/frame work. |

**Any of the three continuing agents may edit end-to-end across former lane boundaries** when required to complete an original-source-to-customer vertical slice. The strict cross-lane file editing prohibition is rescinded. Coordinate exact file/function claims on [#4135](https://github.com/BryceCurran86/PlanReader-3D/issues/4135); never overwrite concurrent work, force-push unexplained branches or wait for retired agents. Preserve existing PRs and source-positive evidence; review overlaps before integrating. The old 2026-10-31 GPT1/GPT2/GPT3 role table below is historical only and **superseded**.

**Benchmark execution:** use the local owner benchmark in [docs/PRIVATE_ORIGINAL_SOURCES.md](docs/PRIVATE_ORIGINAL_SOURCES.md). Keep original PDFs and derived private evidence on the owner's computer. GitHub Actions is for source-free checks. The immutable four-project frozen 120-item evaluator, reference truth/tolerances, 20,000 primitive cap and 2.5-point snap apply. Reject gold-based prediction, fake dimensions, missing width/height defaults and source-ambiguous FIRM. Retain existing signed Lot16 and Maryborough outputs with full source lineage. Source-positive local replay, exact-head Python 3.13/3.14 CI and verified customer results remain prerequisites for release.


This file records the default engineering contract. Explicit current owner instructions supersede conflicting repository workflow instructions.

## Owner focused integration sprint — 2026-10-31

This sprint supersedes all earlier numerical PR/merge quotas and independent implementation queues. Existing work and history are retained; the progress measure is reusable production capability, removed first failing production blockers, verified customer quantities and honestly reconciled evaluator results.

**Shared delivery:** complete one floor-finish case and one installed-opening case through original PDF -> authenticated physical/semantic/metric evidence -> existing real quantity issuer -> sealed/customer output -> unchanged evaluator. Establish a reproducible four-project baseline in parallel, transfer reusable fixes across all four projects, then test unfamiliar plans. A diagnostic candidate alone does not complete a production handoff.

| Owner | Primary task and exit condition |
|---|---|
| GPT1, #2017 | Consume authenticated room/finish/ceiling/opening evidence through existing quantity issuers and customer output. Start with measured rooms where finish ownership is actually proven. Measure finishes to internal wall face; never tile under walls. |
| GPT2, #2843 | Supply the source evidence for GPT1's selected bounded floor-finish case: internal finished faces, FT2/FT3 definitions and occurrences, exact cross-sheet/doorway ownership where needed, then ceiling zones. Finish when the actual issuer consumes the handoff. |
| GPT3, #2004/#2297 | Own one pinned private execution environment, the first real source-to-seal/runtime failure, all four original projects, signed/customer retention, independent source identity maps and unchanged frozen120 baseline/results. Do not build another scoring framework. |
| GPT MAX, #2396 | Complete the next recoverable Lot16 opening's physical host/frame/type/axis/instance evidence; address 1215 SGW, 2127 stacker and G17/W2-W4 continuity where they actually block it. Preserve solid piers and old quantities; own shared integration and timely technical review. |
| Claude | Repair actual glazing/support lineage in both fill-coverage checks of #4140, retain real masking negatives and valid glazing positives, then deliver aperture evidence consumed by MAX/GPT1 through existing contracts. |

Operating rules:
- One primary task per agent. Claim exact files/functions and record the first failing function, missing evidence, owner and verifiable exit condition. Read live heads/claims; do not overwrite another agent's branch or unexplained changes.
- Use historical hub #3462 and current coordination issue #4135 (the former reached GitHub's comment limit). Record substantive JOIN/CLAIM/RESULT/BLOCKED/HANDOFF on #4135 and the lane tracker. A comment does not awaken another session.
- Reuse existing modules, contracts, diagnostics and runners. Add a standalone diagnostic only after establishing that existing diagnostics cannot answer the current production failure. While CI waits, advance necessary dependencies of these same production cases instead of opening an unrelated implementation queue.
- Original PDFs for Lot16, Maryborough, 3Laurel and Q5446 are available. Resolve the approved private source location and verify each actual run's required immutable SHA; avoid repeated presence-only audits. An offline owner PC or a public checkout excluding private PDFs does not establish that originals are missing.
- Run focused tests and private source validation before batching a final push. Keep the final head fixed during full CI. Required automated checks, original-source authority, immutable signed/customer retention, frozen separation and existing geometry limits remain mandatory.
- Report supporting security/integrity work separately from new quantities and accuracy. No score/FIRM/customer claim from candidates, synthetic success, CI or PR counts. A global four-project score requires actual 4/4 execution.
- Preserve active branches and useful regression coverage. Retire superseded alternatives only after dependency checks; defer bulk cleanup/rewrite until the production paths work. This sprint assigns GPT1, GPT2, GPT3, GPT MAX and Claude; no new Cursor tasks.
- The source/privacy/measurement/ABSTAIN rules below remain unchanged. Independent reviewer/account/formal APPROVED remains optional under owner policy; actual source-backed authority promotion is still required.

## Owner policy update — 2026-10-24

The owner has removed mandatory independent-review restrictions. An independent person, a separate GitHub account, a formal `APPROVED` review, cross-agent sign-off, and a pause awaiting architecture review are not prerequisites to implementation or merge. Additional human or AI reviews are optional. This policy supersedes older reviewer requirements in repository documents, PR descriptions, and coordination comments.

Within work already authorized by the owner, agents may implement, validate, and merge without asking again solely because a reviewer is absent. The implementing agent must inspect the final diff and record the checks actually executed. Required automated checks, original-source and measurement-authority verification, immutable signed/customer retention, frozen benchmark separation, and existing geometric safety limits remain mandatory. Missing or conflicting evidence still abstains; removing a reviewer requirement does not grant source, FIRM, customer, or benchmark authority.

## Before proposing or changing code

1. Read `AGENTS.md`, `docs/AI_ENGINEERING_PLAYBOOK.md`, and the docs listed there.
2. Trace the affected quantity through the real call path in the playbook.
3. Prove compliance in the first reply: files read, functions traced, authority boundaries crossed, files that will stay untouched.
4. Do not start from module names, prior chat claims, or benchmark scores.
5. Read `docs/engineering/ACCURACY_LEVERS_AND_AGENT_INSTRUCTIONS_20261016.md` for the shared working agreement (PR, CI and evidence etiquette) and the ranked first-failing-gate levers. It is a planning index only; this file wins.

Loop for every task: **trace → propose → synthetic proof → shadow run → source-authority validation**. The implementing agent may complete this validation; an external reviewer is optional.

Next engineering phase: the six evidence-compiler priorities in
`docs/AI_ENGINEERING_PLAYBOOK.md` §13. Supporting research may inform
them; this file still wins if wording conflicts. Typed negatives are
evidence against promotion, not deletion before W2.

## Non-negotiable rules

- Detection is not measurement authority. A plausible value is not an authoritative value.
- Preserve document, source hash, revision, page, viewport, entity, and evidence ownership.
- Reuse `EvidenceResolutionStatus`, `QuantityEvidence`, `stable_contract_id`, and the existing authority modules. Do not invent a second vocabulary.
- Unknown, conflicting, stale, or ambiguous evidence must abstain.
- Retain all plausible candidates. Never resolve ties with nearest, first, or smallest.
- Never use filenames, project names, benchmark IDs, or expected BOQ values as prediction inputs.
- Never change production code and benchmark-defining files in the same PR. CI enforces this via `scripts/check_v2_truth_separation.py` (benchmark-defining files include the whole `benchmarks/frozen_holdout/full_plan_v2/` tree and `documents/sources/*.pdf`).
- Do not introduce a second scale resolver, evidence vocabulary, quantity schema, or canonical graph.
- Do not give AI output, defaults, title-block scale text, geometric gap width, or empty detector results firm authority.
- New topology and extraction work begins in shadow mode.
- Before modifying commercial output, document and validate the source-backed authority promotion through the actual issuer and customer contracts. Separate reviewer approval is not required.
- W10 `adapt_topology_to_canonical_level` must keep `takeoff_eligible=False` and `deduction_authority=False`.
- Do not treat `#273` ranking `CORROBORATED` / non-abstained tiers as wall authority. Hosted-opening consumption of that ranking remains blocked.

## Authority that may become firm

Only existing seams may raise firm measurement authority:

- `pb_page_scale_calibration_authority.resolve_page_scale_calibration` / `measurement_authority_for_page_scale`
- `pb_viewport_scale_binding.bind_viewport_scale`
- `pb_measurement_input_authority.resolve_linear_measurement_input`
- `pb_figured_dimension_authority.resolve_measurement_authority`
- `pb_wall_length_quantity.build_wall_length_quantity` (2026-09-14 remediation: `evidence_atoms` and `equivalence: PhysicalWallEquivalenceResolution` are now required, no default — existence is independently recomputed from `evidence_atoms` via `resolve_physical_wall_existence` and a caller-supplied `entity` whose status disagrees is rejected; only a wall in `equivalence.representative_wall_ids` may publish; a generic `figured_dimension` atom is explicitly downgraded to BLOCKED and cannot create FIRM here pending the dedicated figured-dimension span-identity workstream; `WallCandidate.status` is still not existence authority)
- `pb_wall_height_authority.build_wall_height_quantity` (explicit owned height or corroborated datum pair only)

## Authority that must not become firm

- Title-block scale text alone
- Geometric gap width, hatch ticks, furniture loops, or W5 room faces
- One-hop connectivity or `#273` evidence ranking
- AI / default / assumed / 2.8 m / empty-detector results
- Legacy `pb_vector_geometry_v130.solve_scale` as a competing authority
- W7 `detect_opening_host_candidates` (always `ambiguous_host`)
- `pb_hosted_opening_geometry` / `pb_hosted_opening_wall_binding` (unwired; diagnostic only)
- W10 canonical translation
- Benchmark gold, mappings, scorer tolerances, or development-project scores

## Required tests for every geometric hypothesis

Synthetic positives; look-alike negatives; ambiguity/conflict; translation/rotation/scale metamorphic tests; input-order and segment-splitting invariance; unrelated-content and viewport-expansion invariance; deterministic replay and stable-ID checks; no-mutation checks; proof that live predictions and commercial quantities stay unchanged in shadow mode.

Real development drawings may reveal failure modes. Expected benchmark quantities must not determine algorithms or thresholds.

## First deliverable on a new change

Before changing code, produce a short architecture report that distinguishes **observed repository behavior**, **inference**, **proposed change**, and **benchmark observations that must not influence implementation**. Then proceed with the authorized implementation and required validation; do not pause for independent review.
