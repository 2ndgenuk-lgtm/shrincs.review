# Evidence: stateful counter reuse demonstrated on the official reference implementation

Executed: 2026-12-12, reference implementation `impl/shrincs.py` at
`SHRINCS/shrincs-bip@4a01ad55578d83931ffa4b29f6a8931691725a12`, git blob `414ed01cf03ab909cc4c3e1e248b890a33d9b04b`
(hash re-verified at run time). Script: `proof_reuse.py` (in this directory). All outputs below are from the executed run.

## T1 — Leaf selection is deterministic

`shrincs_sf_leaf_select(sf_structure, counter)`:

- counter 0 → (leaf_index=1, leaf_height=254); 0 → same; 0 → same
- counter 1 → (0, 254); 1 → same

PASS. The same counter deterministically re-selects the same WOTS+C leaf. A reverted counter
therefore re-selects the exact leaf already used on-chain — determinism is what makes rollback
dangerous rather than merely lossy.

## T2 — Post-rollback reuse produces multiple valid signatures on distinct messages

Three distinct spend messages signed at counter 0 (the post-rollback condition: the wallet's
`reserveCounters()` serves the reverted counter, `core.sign()` signs with it):

- "tx A: pay 1000" — 548-byte stateful signature — `shrincs_verify` → True
- "tx B: pay 2000" — 548-byte stateful signature — `shrincs_verify` → True
- "tx C: pay 3000" — 548-byte stateful signature — `shrincs_verify` → True
- All six cross-checks (each signature against each other message) → False

PASS. Three distinct messages carry valid stateful signatures from the same key and the same
WOTS+C leaf (height 254, index 1). This is exactly the condition SHRINCS.md L2978/L2985 and the
reference implementation's own CAUTION block define as granting forgery capability to an observer
of the signatures.

## T3 — Honest progression does NOT reuse a leaf

Counter 0 → leaf (leaf_index=1, leaf_height=254); counter 1 → leaf (leaf_index=0, leaf_height=254). Distinct. PASS.
The wallet's normal increment path never reuses a leaf; reuse arises specifically from the
reverted counter, which isolates the defect to the storage medium, as the finding claims.

## T4 — Exhaustion record (null) forces the stateless path

`state_ctr=None` → stateless signature, 5,777 bytes. PASS. Consistent with SHRINCS.md L2993.

## Corroborating pinned code (shrincsnet/web@32dbf5a)

`wallet/core/src/lib.rs` blob `6a9114201ecfc0a5dad337194fbc23c8d35dbc85`: the `ReservedCounters`
`StateStore` implementation hands out only counters the page reserved and recorded beforehand
(`reserve()` pops the passed-in queue); it never selects a counter itself. A rolled-back counter
in the page's IndexedDB therefore flows through the Rust core into a signature unchanged.
The crate's own doc comment (L8-11) states this design: "sign only ever uses SHRINCS counters
that the page has already reserved and durably recorded … It never picks a counter itself, so a
crash or a second tab cannot make it reuse one." That property holds against page-level faults
but not against rollback of the record the page itself reads — which is the gap this finding
describes.
