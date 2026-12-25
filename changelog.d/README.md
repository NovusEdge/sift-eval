# Changelog entries

A pull request that changes what a user of sift sees adds a file here and leaves `CHANGELOG.md` alone, so two pull requests never edit the same lines.

Name it `<slug>.<kind>.md`, where the kind is `added`, `changed`, `deprecated`, `removed`, `fixed` or `security`, such as `batch-names.added.md`. Write the entry as it will read in `CHANGELOG.md`, with links relative to the repository root:

```
- A batch can have a name: `sift run --name NAME`. See [docs/cli.md](docs/cli.md).
```

`scripts/collect_changelog.py` moves the entries into `CHANGELOG.md` at a release. See [releasing.md](../docs/releasing.md).
