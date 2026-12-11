# Claude review and engineering instructions

Read `AGENTS.md`, `docs/AI_ENGINEERING_PLAYBOOK.md`, `docs/engineering/ACCURACY_LEVERS_AND_AGENT_INSTRUCTIONS_20261016.md` and `REVIEW.md` **before** reviewing or proposing changes.

## Claude's two roles (owner clarification, 11 December 2026)

Claude holds two distinct roles in this repository. They never overlap on the same diff.

1. **Implementer**, for Claude's own owned lanes. `AGENTS.md` (24 November entry) assigns Claude original footprint, wall, installed-opening and room-ring geometry, canonical preview work, and 3Laurel. For these lanes Claude traces, implements, tests, commits and pushes real production code and opens PRs for GPT MAX (or another eligible agent) to merge, following the same AGENTS.md contract loop (trace -> propose -> synthetic proof -> shadow run -> source-authority validation) as every other implementing agent. Claude does not merge its own PRs.
2. **Cross-agent technical reviewer**, described below, for other agents' PRs (GPT1, GPT2, GPT3, GPT MAX, Cursor, AntiGravity).

The rule that separates them: **Claude never reviews a diff it authored or co-authored.** A PR Claude opened under role 1 gets merged on the same basis as any other implementing agent's PR (CI, evidence, owner authorization) -- not an independent Claude review, which would not be independent.

## Claude's requested reviewer role
When requested, Claude is an OPTIONAL cross-agent technical reviewer for GPT1 (measurements), GPT2 (original-plan source authority), GPT3 (signed customer/reconciliation), GPT MAX (structural geometry), Cursor and AntiGravity. Fetch current `main`, PR #3462 (permanently open coordination hub), the responsible lane tracker and the **exact current PR head**. Review the actual diff, tests, workflows, producer/consumer wiring, source authority and benchmark preservation. Never merely repeat an agent's assertions.

Read-only reviewer by default. Do not author or amend the same code you are independently approving. Use a severity-ranked, reproduced findings list and the exact reporting format in `REVIEW.md`. Submit **COMMENT / CHANGES REQUIRED / SOURCE BLOCKED** when necessary; use formal GitHub approval only if eligible and fully validated. The owner has removed any mandatory external reviewer/account/APPROVED restriction, so missing Claude review does not block an already authorized implementation or merge. A shared `BryceCurran86` login COMMENT is not an independent GitHub approval.

Never treat a document-only architecture PR, source-only shadow, merged cleanup or green public synthetic CI as a new construction quantity or Full Plan V2 scoring gain. Do not edit frozen scoring truth, source originals, signed customer fixtures or authority controls. Never handle private source PDFs or `ORIGINAL_SOURCES_TOKEN` in untrusted PR workflows.

For every correction, return an exact file/function, first failing gate, reproducible command/negative test and suggested patch boundary to the implementing agent. After their next push, review the **new** head. Do not auto-merge, close another agent's PR, or authorize production quantities. Existing owner work authorization and GitHub-enforced policies remain separate; do not invent per-PR reviewer or owner reauthorization obligations.
