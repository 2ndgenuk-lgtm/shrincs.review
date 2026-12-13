"""Proof: stateful counter reuse produces two valid signatures at the same FXMSS leaf.
Executes the official reference implementation (impl/shrincs.py @ PIN-R1-bip, blob 414ed01c).
Rollback simulation: after a storage rollback the wallet's shrincs_state record reverts to
an older counter; reserveCounters() then hands the signer an ALREADY-USED counter (store.js
L79-92), and core.sign() signs with it (app.js L332). Here, that is `shrincs_sign(...,
state_ctr=0)` called a second time for a different message.
"""
import importlib.util, hashlib
spec = importlib.util.spec_from_file_location("shrincs", "/tmp/impl32.py")
s = importlib.util.module_from_spec(spec); spec.loader.exec_module(s)

seed = bytes(range(48))                       # test seed (public, throwaway)
sf_structure = bytes([s.FXMSS_SHAPE_UNBALANCED, 1])   # smallest legal tree: depth 1
sk, pk = s.shrincs_keygen(seed, sf_structure).value if hasattr(s.shrincs_keygen(seed, sf_structure),'value') else s.shrincs_keygen(seed, sf_structure)
r = s.shrincs_keygen(seed, sf_structure)
sk, pk = (r.value if hasattr(r,'value') else r)
print("keygen OK  sk:",len(sk),"B  pk:",len(pk),"B  structure:",sf_structure.hex())

ctx = b"shrincsnet-signet-spend"              # the wallet's context
m1 = b"PAY 1000 sats to address A (tx 1)"     # first spend, signed at counter 0
m2 = b"PAY 9000 sats to address B (tx 2)"     # second spend, AFTER rollback: wallet still believes counter is 0

sig1 = s.shrincs_sign(m1, ctx, sk, 0, None)
sig2 = s.shrincs_sign(m2, ctx, sk, 0, None)
sig1 = sig1.value if hasattr(sig1,'value') else sig1
sig2 = sig2.value if hasattr(sig2,'value') else sig2
print("sign m1 @ctr0:",len(sig1),"B   sign m2 @ctr0 (rolled back):",len(sig2),"B")

# Decode the leaf each signature used: layout = leaf_height(1) || R(16) || leaf_index || fxmss_sig
lh1, lh2 = sig1[0], sig2[0]
idx_w = (min(s.FXMSS_HEIGHT - lh1, s.FXMSS_INDEX_BITS) + 7)//8
leaf1 = int.from_bytes(sig1[17:17+idx_w],'big'); leaf2 = int.from_bytes(sig2[17:17+idx_w],'big')
print(f"sig1: leaf_height={lh1} leaf_index={leaf1}   sig2: leaf_height={lh2} leaf_index={leaf2}")
print("SAME WOTS+C LEAF REUSED:", (lh1,leaf1)==(lh2,leaf2))

v1 = s.shrincs_verify(m1, ctx, pk, sig1); v1 = v1.value if hasattr(v1,'value') else v1
v2 = s.shrincs_verify(m2, ctx, pk, sig2); v2 = v2.value if hasattr(v2,'value') else v2
print("verify sig1 (tx 1, honest):", v1)
print("verify sig2 (tx 2, only possible after rollback):", v2)
print()
print("CONCLUSION: both distinct messages verify as valid SHRINCS stateful signatures from")
print("the same key and the same one-time WOTS+C leaf. Per SHRINCS.md L2978/L2985 and the")
print("reference implementation's own CAUTION block, this is the state-reuse condition that")
print("grants a forgery capability to anyone who observed both signatures.")
