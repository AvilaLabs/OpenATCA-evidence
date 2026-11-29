# oa-perf and candidate-evaluator historical source package

Source-only historical package at public OpenATCA commit b33323b10572e3ac36c64d1d054a6e8a179acaa8. The performance shell, candidate validator, and companion tests were retired from current product CI. This package is not current-product verification.

Input contract: synthetic workload settings or caller-provided OAF clip; candidate validation also needs selected source/reference revisions and output locations. Run-specific bindings are UNKNOWN. No data or results are included.

Output contract: historical CSV/KV reports or candidate-validation JSON. Neither is included, and no result is asserted.

Toolchain: Rust 1.89.0 and Python 3.14.4 for the historical Python suite. All listed tests are NOT RUN for this package.

The three retired validator-specific guard cases reference original tools/test_sealed_guard.py blob cd67cb3f3bafeff319227bde84f0b31119c6d9ab: test_each_argument_of_each_python_tool_is_refused_on_its_own; test_validate_candidate_guards_every_path_it_takes_from_the_reference_env; test_the_python_tools_refuse_a_sealed_path_with_exit_2_and_write_nothing. These are historical source references, not current test results.
