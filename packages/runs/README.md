# Historical run recipes

`index.json` is the generated catalog of 34 run packages. It covers 236 accepted
source paths: 110 moved files, 123 listed companions, one supplemental P-002
companion, and two evidence-merge files. Seven split-file ranges have five
separate full-file source-context hashes. The full path ledger and per-run
manifests retain the distinction between copied source, location-compatibility
overlays, and partial-file context.

Each run manifest records the accepted OpenATCA commit, original source hash,
recipe/toolchain, required input bindings, expected outputs, test commands, and
scope limits. The `UNKNOWN` run-input bindings mean that a
historical result is not reproducible or qualified from this package alone.
No run result is asserted by the catalog.

To verify one package against a separately obtained full source checkout at the
accepted commit, run:

```sh
python3 tools/verify_run_package.py p002-zau --checkout "$PUBLIC_SOURCE_CHECKOUT"
```

The verifier checks the checkout commit and source manifest, each original Git
blob, and each separately pinned compatibility overlay edit/result. It does not
execute a recipe or access run data.
It returns `source_verified_inputs_unqualified` when a required binding remains
unknown. A package can only qualify after an authorized owner supplies exact
input hashes and the listed recipe and tests are run in the declared
environment.

Refresh the discovery index from the separate package manifests with:

```sh
python3 tools/generate_run_packages.py
```

The generator reads package and source manifests; it does not copy the source
tree, execute source tools, fetch data, or produce historical results.
