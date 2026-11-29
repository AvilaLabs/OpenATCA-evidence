# oa-replay-diff historical source package

Source-only historical offline comparison shell at public OpenATCA commit b33323b10572e3ac36c64d1d054a6e8a179acaa8. It is an analyst utility, not a current product command or current-code verification.

Input contract: two caller-supplied tracker digest files; optional canonical row files, expected-difference declaration, and output summary path. All run-input hashes are UNKNOWN.

Output contract: text comparison summary and optional saved summary file. No run output is included.

Toolchain: Rust 1.89.0. The preserved CLI test source is listed in the manifest. Its test command was not run.
