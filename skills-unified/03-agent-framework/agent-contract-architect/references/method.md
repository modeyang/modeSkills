# Machine contract method

This independently written guide draws on TechAlpha Wiki sources
`Wiki/concepts/machine-contract-methodology.md` and
`Wiki/playbooks/design-machine-contracts-for-agents.md`, source date 2026-10-24.
These paths identify provenance only; the skill does not access the Wiki at
runtime. The bundled code retains TechAlpha author credit and its MIT license
in [LICENSE](../LICENSE); that license attribution does not establish a license
for the Wiki texts.

A machine contract makes a capability's promises and observable failure modes
explicit enough for a caller and a test to agree on them. Design four areas:

1. **Interface and invariants.** Specify typed inputs, required fields,
   outputs, errors, preconditions and postconditions. State what must remain
   true across operations, including side effects and idempotency where relevant.
2. **Intent and progressive disclosure.** Give each capability a distinct
   purpose and boundaries; keep the entry description short and load detailed
   instructions only for the selected task. Separate user intent from low-level
   tool operations, and state when the capability should not be used.
3. **State, budgets and fallback.** Name states, allowed transitions, entry and
   exit conditions, terminal outcomes, and ownership of persisted state. Set
   limits for turns, time, retries or cost; define what happens when a limit,
   dependency or validation fails. A rollback must specify what it can actually
   undo, and irreversible effects need a different recovery path.
4. **Golden cases and probes.** Choose normal, boundary, invalid and failure
   cases with stable IDs, inputs, expected observable facts and forbidden
   behavior. Implement deterministic probes against real outputs and side
   effects; retain baseline results and compare the same cases after a change.

A scaffold is a starting point, not evidence that these promises hold. Replace
its generic examples with domain-specific rules and executable checks.
