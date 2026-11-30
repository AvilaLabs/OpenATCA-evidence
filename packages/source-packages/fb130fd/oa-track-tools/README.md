# oa-track-tools historical source package

Source-only historical package pinned to public OpenATCA commit `fb130fd47855750004c2c57903dca36b5cf3fb40`. This entry records source provenance; it carries no current-product verification, executed-test, measurement, or run-result credit.

Contract anchor: `crates/oa-track-tools/Cargo.toml`.

Package source entries are indexed in [`source/fb130fd/manifest.json`](../../../../source/fb130fd/manifest.json#L346-L421) (lines 346–421); shared workspace companions are at lines 6, 11, 426. The package manifest lists each file byte length and SHA-256.

Toolchain: Rust 1.89.0. Suggested package test recipe: `cargo +1.89.0 test --locked --offline -p oa-track-tools`. It was not run for this historical source package.

Caller inputs and input hashes are UNKNOWN. No input/output data is included.

The retired package-boundary regression is a test companion, recorded at `source/fb130fd/manifest.json` line 766; it is historical source, not a current tracker requirement check.

The shell-order oracle `the_total_cpu_is_read_before_the_digests_in_the_shell` is preserved in its original public test file at source-manifest line 896. Its subject was the retired shell; the other realtime helper assertions remain in product.
