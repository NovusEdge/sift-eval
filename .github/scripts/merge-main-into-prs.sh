#!/usr/bin/env bash
# Merge main into each open pull request that is set to auto-merge and conflicts with
# main only in the docket ledger, and push the result.
#
# GitHub does not run the ledger's merge driver (.gitattributes), so two branches that
# each add a record show as conflicting there, CI does not start, and someone has to
# merge main by hand: four times in one evening on 2026-12-24. A pull request with any
# other conflict is left alone.
#
# Needs: DOCKET (path of docket's bin/docket), GH_TOKEN, and a checkout with the whole
# history. DRY_RUN=1 pushes nothing. STARTS_CI=0 says the pushing token does not start
# workflows (the token GitHub gives a job), so CI is started here for the new commit.
set -euo pipefail

driver="python3 $DOCKET merge-driver %O %A %B"
push_error=$(mktemp)
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git fetch -q origin main

# Only pull requests set to merge by themselves (`gh pr merge N --auto`): their author
# has said they are ready. Each merge to main puts every other branch with a ledger
# record in conflict again, so updating them all restarted CI for all of them each time.
gh pr list --state open --limit 100 \
  --json number,headRefName,isCrossRepository,autoMergeRequest \
  --jq '.[] | select((.isCrossRepository | not) and .autoMergeRequest != null)
        | "\(.number) \(.headRefName)"' |
while read -r number branch; do
  git fetch -q origin "$branch"
  # Without the driver, as GitHub merges: clean here means GitHub can merge it too.
  if git merge-tree --write-tree origin/main "origin/$branch" >/dev/null 2>&1; then
    echo "#$number $branch: merges with main as it is"
    continue
  fi
  git checkout -q --detach "origin/$branch"
  if ! git -c merge.docket.driver="$driver" merge -q --signoff --no-edit origin/main \
      -m "Merge main into $branch (ledger records renumbered)" >/dev/null 2>&1; then
    git merge --abort 2>/dev/null || git reset -q --hard
    echo "#$number $branch: conflicts outside the ledger, left for its author"
    continue
  fi
  if [ "${DRY_RUN:-0}" = 1 ]; then
    echo "#$number $branch: would push $(git rev-parse --short HEAD)"
    continue
  fi
  # Refused when the branch moved meanwhile, or when main brought a workflow change
  # and the token may not write workflow files. Either way the next run tries again.
  if ! git push -q origin "HEAD:refs/heads/$branch" 2>"$push_error"; then
    echo "#$number $branch: push refused: $(tr '\n' ' ' <"$push_error" | cut -c1-200)"
    continue
  fi
  echo "#$number $branch: main merged in, pushed $(git rev-parse --short HEAD)"
  if [ "${STARTS_CI:-1}" = 0 ]; then
    gh workflow run ci.yml --ref "$branch"
  fi
done
