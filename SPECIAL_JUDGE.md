# Special Judge (SPJ)

A Special Judge is a problem-specific output validator. It is useful when there are multiple valid answers or correctness requires checking constraints rather than comparing text. Problems without a checker continue using the existing `compare` modes and `.ans` files unchanged.

## Configure a checker

Put a trusted Python checker in the problem directory (the same directory as `meta.yml`) and opt in:

```yaml
checker: checker.py
checker_tle_ms: 5000 # optional; default is max(1000, the runner's default time limit)
checker_ml_mb: 256   # optional; default 256 MB
```

A language-specific mapping is also accepted (`checker: {cpp: checker.py}`). The path must be a relative `.py` file within the problem directory. The private problem repository is the source of trusted checker code; do not accept checker files from submissions.

The checker is called once for each normally-terminating contestant run and receives three positional arguments: input file, contestant output file, and answer file. A missing `.ans` is supplied as an empty file, matching the existing convention. Exit with status `0` to accept, `1` for wrong answer; any other exit, timeout, launch error, or network-isolation failure is reported as `IE` (judge/checker error), never as contestant WA. Optional feedback can be written to stderr (or stdout); up to 4096 bytes are captured and at most 2000 characters are included as `tests[].checker_message`. The checker may import sibling `.py` modules from the problem directory.

```python
# checker.py
import sys

input_path, output_path, answer_path = sys.argv[1:]
with open(input_path, encoding="utf-8") as f:
    n = int(f.read())
with open(output_path, encoding="utf-8") as f:
    values = [int(token) for token in f.read().split()]

if len(values) == n and len(set(values)) == n:
    print("valid distinct values")
    raise SystemExit(0)
raise SystemExit(1)
```

The sample illustrates the interface only; replace the validity conditions for each problem. Checker files are trusted judge code and execute with network isolation when available, a clean environment, timeout and memory limits. The checker budget is independent of contestant time/memory accounting.

## Run

CI uses `scripts/run_tests_spj.py` transparently for all submissions. Existing local commands and `scripts/run_tests.py` remain unchanged; for SPJ-enabled tasks, use the same arguments with:

```bash
python scripts/run_tests_spj.py --lang cpp --task TASK --player alice --source /tmp/main.cpp
```

Without a `checker` entry, the wrapper delegates output comparison to the original evaluator, preserving existing behavior.
