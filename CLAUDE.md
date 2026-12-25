# sift-eval

Several agents work on this repository at once, and main can move many times an hour.

## Branches

- Branch from a fresh main, in a worktree of your own: `git fetch origin && git worktree add -b feat/x .worktrees/x origin/main`. The local `main` branch is usually far behind.
- Merge main into your branch only when you need something from it or when `scripts/land.sh` reports a conflict. Each other merge restarts CI for nothing.
- Keep a pull request to one change and land it when it works. The longer a branch lives, the more code conflicts it meets.

## Landing

Land every branch with `scripts/land.sh --title "..." --body-file FILE`. It resolves conflicts in the docket ledger, pushes, opens the pull request, turns on auto-merge and waits, so do not run `gh pr create`, `gh pr merge` or a watch on the checks yourself.

- Run it in the background and act on its exit code: 0 is merged; 1 needs you, and it prints the conflicted files or the failed check; 2 is still waiting. After a fix, commit and run it again.
- A subagent is not woken by a background command. There, run `LAND_LIMIT_SECS=500 scripts/land.sh ...` in the foreground with a 10 minute timeout, and repeat it on exit code 2.
- After exit code 0, remove your own worktree and local branch. Leave the others: another session may be working in them.
- Do not open pull requests on Tangled or run `git push origin`, which also pushes the branch there. The script pushes main to Tangled after the merge.

## Files that every branch touches

- `CHANGELOG.md`: add no entries to it. Write `changelog.d/<slug>.<kind>.md`; see `changelog.d/README.md`.
- `.docket/*.jsonl`: change them only through `docket`. A merge can renumber your records, so do not write a record's id in code, docs or a commit message.
- `ui/src/lib/api.generated.ts`: on a conflict, take either side and generate it again with the `gen:api` script in `ui/package.json`.
