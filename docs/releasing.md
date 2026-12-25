# Releasing

`.github/workflows/release.yml` turns a commit into an installable wheel. It builds the React UI, copies it into `src/sift_eval/ui/`, builds the wheel, installs it on Linux and Windows runners (macOS is left out, because GitHub's macOS runners stay queued and would hold back every publish), and only then publishes it with a `latest.json`. `install.py` and `sift update` find a wheel through that file.

## Rolling builds

Each push to `main` publishes to the prerelease tagged `rolling` and moves the tag to the commit. The release keeps the newest 20 wheels. Its `latest.json` has a fixed address:

```
https://github.com/NovusEdge/sift-eval/releases/download/rolling/latest.json
```

## Tagged releases

1. Set the version in `pyproject.toml` and `src/sift_eval/__init__.py`, move the entries of `changelog.d/` into `CHANGELOG.md` with `python3 scripts/collect_changelog.py X.Y.Z`, and merge that.
2. Tag the commit `vX.Y.Z` and push the tag. The workflow fails if the tag and `pyproject.toml` differ, and otherwise publishes the wheel on the release of that tag.
3. Upload the same wheel to Tangled by hand:

```sh
gh release download vX.Y.Z --pattern '*.whl'
tangled artifact upload --tag vX.Y.Z sift_eval-X.Y.Z-py3-none-any.whl
```

## Version

A build of `main` is versioned `X.Y.Z.devN+g<commit>`, where `X.Y.Z` is the version in `pyproject.toml` and `N` counts the commits. `.devN` versions sort below `X.Y.Z`, so after tagging `vX.Y.Z`, raise the version in `pyproject.toml` and `__init__.py` in the next pull request. Later builds of `main` then sort above the release.
