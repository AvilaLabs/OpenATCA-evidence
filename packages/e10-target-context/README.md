# E10 target-context diagnostic

This is a historical engineering comparison of Kani proof runs that reused one
Cargo target directory versus runs that received a fresh target directory for
each proof. It is not an automatic product or release gate, and it is not a
proof claim for the current product source.

The controller is pinned to OpenATCA commit
`0b93616488b3925817ddb11c849f606029b2445a`. It compared source commit
`82009cde336ab3f2cf5db3bd8897df90b2c2bdcb`. The controller and test are referenced by exact commit and blob in the manifest;
full source checkouts are required for the listed unit test because the controller
imports proof-suite helpers and the registry.

`data/e10-target-context/matrix.json` is a frozen, path-free historical artifact
bound to the exact digest in the manifest. It retains per-proof status, exit code,
elapsed time, registry-entry hash, configured timeout/memory limits, and the
resource-sampling completeness flag. GitHub run URLs and expiring artifact
bindings are in the package manifest. The artifact archives themselves are not
included.

The manifest records the two historical context-manifest SHA-256 values and the
exact matrix schema, path and output digest. The input manifests are not
included, and this package provides no import or matrix-regeneration route. The
checked-in matrix is the only retained result. The historical workflow records Cargo
1.89.0, Rust 1.89.0, Kani 0.68.0/CBMC 6.11.0, and the `nightly-2026-08-21`
Kani installer toolchain. It invoked `python3` but did not record a Python
minor or patch version; this package does not infer one. A diagnostic rerun
must write to a new child of `RUNNER_TEMP`, producing its context manifest,
registry subsets, suite outputs, logs and resource samples there. Those raw
outputs are not included; the checked-in normalized matrix is the package
output.

## Historical source

The controller source and its unit test are pinned by public commit and blob in
the manifest. Their historical test result is not a rerun of this package or a
claim about the frozen matrix. The source unit test can be checked in a clean
checkout at the controller pin with:

```sh
python3 -m unittest discover -s tools -p 'test_e10_kani_diagnostic.py'
```

To repeat the historical proof comparison itself, run the pinned controller
from its clean public checkout and set `PUBLIC_SOURCE_CHECKOUT` to a clean
checkout at the compared source revision:

```sh
python3 tools/e10_kani_diagnostic.py --repo "$PUBLIC_SOURCE_CHECKOUT" --target-context shared --source-revision 82009cde336ab3f2cf5db3bd8897df90b2c2bdcb --out "$RUNNER_TEMP/e10-shared"
python3 tools/e10_kani_diagnostic.py --repo "$PUBLIC_SOURCE_CHECKOUT" --target-context fresh --source-revision 82009cde336ab3f2cf5db3bd8897df90b2c2bdcb --out "$RUNNER_TEMP/e10-fresh"
```

That proof comparison does not regenerate the frozen matrix and is not run by
this package.

## Limits of the historical measurements

The shared context result is historical, at 82009cde336ab3f2cf5db3bd8897df90b2c2bdcb, not a check on current code: two PASS and three FAIL proof rows. The fresh context result is historical, at 82009cde336ab3f2cf5db3bd8897df90b2c2bdcb, not a check on current code: five PASS rows. Both context manifests report incomplete
resource summaries, and both top-level diagnostic exit codes are nonzero.
Sampled high-water and process metrics are observations, not complete peak
memory bounds.

The controller polls the runner, sleeps, and then samples process-tree memory.
The runner can exit between that poll and the subsequent sample, making the
terminal `/proc` process metrics unavailable. The manifests mark all ten row
summaries incomplete. This terminal-sample race is recorded here without
modifying the historical driver or treating the data as complete resource
qualification.
