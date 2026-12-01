# Operit2 Android cache verification

## Scope

This change only updates the public builder. It does not merge upstream changes
into the private source repository. Official and Yunji APK builds remain serial
because they share Flutter output paths.

## Fixed defects

* The old V8 release asset contained only `librusty_v8.a`. A successful HTTP
  download was incorrectly counted as a hit even though the source preparation
  script requires `<version>/<target>/{librusty_v8.a,src_binding.rs,args.gn,manifest.json}`.
* V8 now uses the source script's configuration, SHA-256, and GN argument verifier.
  The complete four-file set is saved immediately after preparation, in Actions
  cache and a versioned release asset. Probe/build directories are not archived.
* The NDK is selected from the actual project Flutter SDK and pinned for both V8
  and Gradle. The V8 key includes NDK/configuration and preparation recipe identity.
* Old Gradle hash patterns started with `src/`, outside the checked-out source,
  yielding the empty key suffix. Keys now hash real files under the actual source
  checkout, fail when no files match, and include OS/architecture and source identity.
* Rust caches include Cargo downloads, host workspace targets, and Android bridge
  targets. Rust and Gradle keys end with the source SHA and restore only from the
  corresponding compatible configuration prefix.
* Tool downloads (Flutter/FVM, pub, pnpm, Emsdk, TypeScript) are saved before long
  compilation. Rust and Gradle caches are saved after official APK success, before
  Yunji, so a later failure does not discard completed expensive build work.
* Rust source mtimes change on a fresh checkout, so a restored `target` alone
  does not guarantee workspace compilation reuse. Fixed-version sccache uses
  the GitHub Actions backend to reuse cacheable rustc invocations by content;
  run summaries include actual hit/miss statistics. Linking and non-cacheable
  invocations may still run and must be measured on a second build.
* Gradle's build cache is explicitly enabled. Changing compiler optimization flags
  or release semantics is not part of this change.

## Verification

1. The first build may need one full V8 compilation: the previous single-file
   artifact cannot be promoted to a valid cache by fabricating a manifest.
2. Check `Prepare V8 once and verify complete cache`, then the immediate save and
   release upload steps. A saved archive must contain exactly the four artifacts
   under the version/architecture directory.
3. Dispatch a second run with the same full source SHA. Its preparation log must
   contain `Using verified V8 cache`, not `Building V8 ... (first build takes time)`.
4. Inspect the run summary for the verified V8 hit and restored Rust/Gradle keys.
   Compare per-step times and total wall time; an Actions step marked successful
   is not, by itself, evidence that a cache hit occurred.
5. APK package IDs and signing verification still run through the existing checks.

## Rollback

The pre-change builder main is preserved at `backup/o2-cache-025ee0106c`.
Revert the cache commit on builder main to restore the old workflow. Keep the
private source repository unchanged. Newly saved `o2-v3-*`/`android-v8-v2-*` caches
are separately namespaced and do not overwrite the legacy artifact.
