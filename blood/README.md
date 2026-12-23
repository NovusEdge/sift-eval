# Blood experiments

Two experiments in [Blood](https://github.com/anomalyco/blood), written against Blood 0.0.19. Blood is pre-alpha and makes no compatibility promise before 1.0, so these may stop building on a later release. The Python package does not use, build or ship anything in this directory.

| Package | What it is |
|---|---|
| `diffguard/` | A port of the anti-cheat scan in `src/sift_eval/checkers/diff_guard.py`. `compare.sh` fails if it and the Python scanner disagree on a patch. |
| `formalism/` | Parts 2 and 3 of `docs/formalism.md` (combining observers, the verdict) with property tests. It models the document, not the shipped grader. |

```sh
cd diffguard && blood test && blood build diffguard.main -o ./diffguard --release
./compare.sh path/to/diff.patch

cd ../formalism && blood test
```
