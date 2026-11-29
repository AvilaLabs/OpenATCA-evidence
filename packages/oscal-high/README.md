# OSCAL HIGH control inventory package

**Classification:** public engineering inventory. **Label:** EXACT-SOURCE HISTORICAL.

The package pins the control map from OpenATCA source commit
`64c44e714bc47bdeb956e671d7e15aa4f06edfde` and the resolved NIST SP 800-53 Rev. 5
HIGH catalog from upstream commit `78650f02ad9321bb7b817846f8fbd4f2bcd620de`.
The exact input paths, hashes, recipe, toolchain, output contract, and test status are
in [manifest.json](manifest.json).

Neither input is vendored here. The control map is read from the exact public source
checkout named by `PUBLIC_SOURCE_CHECKOUT`; the fetch helper accepts only the pinned
URL and verifies exact byte length and SHA-256 before placing the catalog in the
ignored local cache. The package runner temporarily stages only that verified catalog
in the disposable checkout, runs the pinned generator and tests, then removes files
it created. It preserves matching caller-provided files and refuses conflicts or
symlinked inputs.

No generated result is claimed in this package until the catalog is fetched and the
offline package procedure succeeds. Counts describe mapped engineering evidence;
they are not a compliance assessment, authorization, or current-product qualification.
