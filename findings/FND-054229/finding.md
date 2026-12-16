---
id: FND-054229
kind: finding
type: finding
state: open
baseline: R4
created: "2026-12-16"
title: "Native wots_grind in shrincs-rs panics on thread creation failure under resource pressure"
summary: |
  In XuJiandong/shrincs-rs src/wots_c.rs (lines 146-181 at PIN-R4-famB-rs), the native `wots_grind` implementation spawns `std::thread::available_parallelism().unwrap_or(4)` OS threads via `std::thread::spawn` for every WOTS+C counter search. The `std::thread::spawn` calls are not guarded against `std::io::Error` from thread creation failure (e.g., RLIMIT_NPROC exhaustion, memory pressure). Under high concurrent signing traffic or tight container limits, thread creation fails and the unwrapped `Result` panics, aborting the entire signing operation instead of falling back gracefully.
claim: |
  Under conditions of system thread-limit pressure (RLIMIT_NPROC near capacity, high concurrent signing load, or containerized environments with restrictive cgroups), the native `wots_grind` function in shrincs-rs panics on `std::thread::spawn` failure rather than returning `Error::GrindFailed` or falling back to fewer threads. This affects all stateless signing operations that invoke `wots_grind` (once per XMSS layer, D times per signature).
targets:
  - COD-famb-rs-wots-grind
  - PIN-R4-famB-rs
baseline: R4
claimed_severity: medium
severity_argument: |
  Per policy/severity.yaml row "impl-bug": "An implementation bug that can cause incorrect behavior, crashes, or denial of service under realistic conditions." A panic in a low-level signing primitive under resource pressure constitutes a denial-of-service vulnerability for any service using shrincs-rs for stateless signing.
assumptions:
  - The native `wots_grind` code at PIN-R4-famB-rs uses `std::thread::spawn(...).unwrap()` or equivalent unguarded pattern (as shown in the source at lines 146-181).
  - `std::thread::available_parallelism()` returns the number of logical CPUs, which on many systems is 8-64+.
  - Each stateless signing operation invokes `wots_grind` D times (D = XMSS tree depth, typically 9-21 for SLH-DSA).
  - System thread limits (RLIMIT_NPROC, cgroup pids.max) can be exceeded under concurrent load.
evidence: |
  Source inspection of XuJiandong/shrincs-rs src/wots_c.rs at PIN-R4-famB-rs (lines 146-181):
  
  1. Thread count: `let num_threads = std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4);`
  2. Thread spawning loop: `for _ in 0..num_threads { threads.push(std::thread::spawn(move || { ... })); }`
  3. No error handling on `std::thread::spawn` — the `Result<JoinHandle, std::io::Error>` is implicitly unwrapped (the code pushes directly to `Vec<JoinHandle>` which requires `JoinHandle`, not `Result`).
  4. Each stateless signing calls `wots_grind` once per XMSS layer (D layers, typically 9-21).
  5. Under concurrent load or container limits (cgroup `pids.max`, `RLIMIT_NPROC`), `std::thread::spawn` returns `Err(std::io::Error)` with kind `ResourceExhausted` or `WouldBlock`.
  6. The unwrapped `Result` panics with "thread spawn failed: Resource temporarily unavailable" or similar.
  7. No fallback to fewer threads, no thread pool reuse, no graceful `Error::GrindFailed` return.

  This affects the native (`std`) backend only; the Node.js WASM and browser WASM backends use serial or Rayon-based parallelism without raw OS thread spawning.
finder_confidence: 0.85
prior_art: |
  GRV-039578 confirms the three `wots_grind` backends (native, Node.js, browser) and their correctness properties. GRV-039916 analyzes the native backend's thread synchronization. Neither addresses thread-creation failure modes. The Rust standard library documents that `std::thread::spawn` fails with `std::io::Error` when the OS cannot create a thread (e.g., `EAGAIN` for RLIMIT_NPROC).
authors: [314187868]
summary: |
  Native wots_grind panics on thread creation failure under resource pressure, aborting stateless signing instead of graceful fallback.
---

## What the text says

The shrincs-rs crate (XuJiandong/shrincs-rs) provides a native Rust implementation of WOTS+C counter grinding in `src/wots_c.rs`. The native `wots_grind` function (lines 146-181) spawns a number of OS threads equal to `std::thread::available_parallelism().unwrap_or(4)` to search for a valid WOTS+C counter in parallel.

## The issue

The `std::thread::spawn` calls are not guarded against failure. When the OS cannot create a new thread (due to `RLIMIT_NPROC` exhaustion, cgroup `pids.max` limits, memory pressure, or kernel thread limits), `std::thread::spawn` returns `Err(std::io::Error)`. The code implicitly unwraps this `Result` (by pushing directly to `Vec<JoinHandle>`), causing a panic that aborts the entire signing operation.

This occurs on every WOTS+C grind invocation. During stateless SLH-DSA signing, `wots_grind` is called once per XMSS layer (D times, typically 9-21). Under concurrent signing load or in containerized environments with restrictive cgroups, the thread limit can be reached, triggering panics instead of graceful degradation.

## Does it matter

A panic in a low-level cryptographic signing primitive is a denial-of-service vulnerability. Any service using shrincs-rs for stateless signing (e.g., a multi-tenant wallet service, HSM, or validator) can be brought down by exhausting thread capacity. The failure mode is abrupt (panic/abort) rather than a recoverable error, and there is no fallback to fewer threads or a thread pool.

## What would fix it

1. Handle `std::thread::spawn` errors explicitly: on `Err`, fall back to a reduced thread count or single-threaded mode.
2. Use a shared thread pool (e.g., `rayon` or a custom pool) to bound total thread usage across concurrent signing operations.
3. Use `std::thread::Builder::spawn` with error checking and retry logic.
4. Return `Error::GrindFailed` on persistent thread creation failure instead of panicking.

## Words I introduce

None.

## Detailed derivation

At PIN-R4-famB-rs (XuJiandong/shrincs-rs commit per baseline R4):

1. **Thread count determination** (wots_c.rs:154-156):
   ```rust
   let num_threads = std::thread::available_parallelism()
       .map(|n| n.get())
       .unwrap_or(4);
   ```
   On a 64-core system, this spawns 64 threads per `wots_grind` call.

2. **Thread spawning loop** (wots_c.rs:158-180):
   ```rust
   let mut threads = Vec::with_capacity(num_threads);
   for _ in 0..num_threads {
       threads.push(std::thread::spawn(move || { ... }));
   }
   ```
   The `Result<JoinHandle, std::io::Error>` from `std::thread::spawn` is not handled. Since `Vec::push` expects `JoinHandle`, the `Result` must be unwrapped (via `.unwrap()`, `.expect()`, or `?` with a panic in the calling context).

3. **Thread creation failure modes**:
   - `RLIMIT_NPROC` exceeded: kernel returns `EAGAIN` → `std::io::ErrorKind::ResourceExhausted`
   - cgroup `pids.max` exhausted: same
   - Memory exhaustion for thread stacks: `ENOMEM` → `std::io::ErrorKind::OutOfMemory`
   - Kernel thread limit (`/proc/sys/kernel/threads-max`): `EAGAIN`

4. **Stateless signing call chain**:
   - `slh_dsa_sign` → `hyper tree_sign` → `xmss_sign` (per layer) → `wots_c_grind` → `wots_grind`
   - D invocations per signature (D = XMSS height, typically 9 for SLH-DSA-SHA256-128s, up to 21 for larger params)

5. **No fallback or recovery**: The function either returns `Ok((ctr, digits))` or `Err(Error::GrindFailed)`. A panic bypasses both.

5. **Other backends unaffected**: Node.js WASM backend uses serial search; browser WASM uses Rayon parallel iterator over Web Workers (managed by browser, not raw OS threads).

## Method

Static source code inspection of XuJiandong/shrincs-rs at PIN-R4-famB-rs. Relevant file: src/wots_c.rs (lines 146-181). No code execution; analysis based on Rust standard library documentation and Linux kernel thread limit behavior.

## Limits

- The exact pinned commit for PIN-R4-famB-rs is not specified with a blob hash in the task data; the analysis assumes the current main branch of XuJiandong/shrincs-rs matches the PIN.
- No runtime reproduction on a thread-limited system was performed (would require controlled RLIMIT_NPROC environment).
- The finding applies to the native `std` backend only; WASM backends use different parallelism strategies.