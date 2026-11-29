# oa-compass historical source package

Source-only historical package at public OpenATCA commit b33323b10572e3ac36c64d1d054a6e8a179acaa8. This records an offline ASTERIX export and radar-replay shell; it is not current-product verification.

Input contract: caller-supplied OAF clip or ordered CAT048 ASTERIX stream with a date/window, sensor settings, and output path. No recording or run-specific input hash is included; bindings are UNKNOWN.

Output contract: generated ASTERIX files and metadata/README in the requested output directory. No run output is included.

Toolchain: Rust 1.89.0. Preserved test source files are listed in the manifest. Tests were not run for this package.
