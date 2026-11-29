# oa-ca-run historical source package

Source-only historical conflict-alert shell at public OpenATCA commit b33323b10572e3ac36c64d1d054a6e8a179acaa8. The shared oa-ca library remains product source; this separate run shell and its command tests are historical and receive no current-product verification.

Input contract: caller-supplied OAF clip, explicit required conflict-alert configuration, and output directory. Input hashes are UNKNOWN; no clip or configuration is included.

Output contract: alerts.csv, altitude_lost.csv, and summary.txt. No output or run result is included.

Toolchain: Rust 1.89.0. The source tree at this commit contains no nas_hour example or test target. Its older source locator in the separate 64c44e7 manifest (lines 426 and 431) is not a b333 target or run-result binding.

Tests: the package source manifest pins the existing command test files. The command in the manifest was not run.
