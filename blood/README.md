# Blood experiments

Three experiments in [Blood](https://github.com/anomalyco/blood), written against Blood 0.0.19. Blood is pre-alpha and makes no compatibility promise before 1.0, so these may stop building on a later release. The Python package does not use, build or ship anything in this directory.

| Package | What it is |
|---|---|
| `diffguard/` | A port of the anti-cheat scan in `src/sift_eval/checkers/diff_guard.py`. `compare.sh` fails if it and the Python scanner disagree on a patch. |
| `trajectory/` | A port of `src/sift_eval/checkers/trajectory.py`. `compare.py` fails if it and the Python checker disagree on a trace and its rules, and `compare.py --fuzz COUNT` tries random ones. The port refuses input the runners do not write (a tool name that is not a string, a turn that is not an integer) and the comparison skips it. |
| `formalism/` | Parts 2 and 3 of `docs/formalism.md` (combining observers, the verdict) with property tests. It models the document, not the shipped grader. |

```sh
cd diffguard && blood test && blood build diffguard.main -o ./diffguard --release
./compare.sh path/to/diff.patch

cd ../trajectory && blood test && blood build trajectory.main -o ./trajectory --release
./compare.py path/to/config.json path/to/trace.jsonl DURATION_MS [COST_USD]
./compare.py --fuzz 1000

cd ../formalism && blood test
```
