#!/usr/bin/env bash
# Land the current branch on main: bring it up to date, push it, open its pull request,
# turn on auto-merge, and wait. Safe to run again at any point; it picks up where the
# branch is.
#
#   scripts/land.sh [arguments for `gh pr create`, such as --title T --body-file F]
#
# Without arguments the pull request takes its title and body from the commits. The
# arguments are ignored when the branch already has an open pull request.
#
# Exit codes: 0 merged. 1 needs you: a conflict, a failed check, a closed pull request.
# 2 still waiting after LAND_LIMIT_SECS (default 3600); auto-merge stays on.
set -euo pipefail

poll_secs=${LAND_POLL_SECS:-20}
limit_secs=${LAND_LIMIT_SECS:-3600}

stop() {
  echo "land: $*" >&2
  exit 1
}

branch=$(git branch --show-current)
[ -n "$branch" ] || stop "no branch is checked out"
[ "$branch" != main ] || stop "main is checked out; work on a branch"
cd "$(git rev-parse --show-toplevel)"

# Also run before each later update: the wait can last an hour, and the worktree may have
# been used for something else by then.
check_worktree() {
  [ "$(git branch --show-current)" = "$branch" ] || stop "$branch is no longer checked out here"
  if git rev-parse -q --verify MERGE_HEAD >/dev/null; then
    stop "a merge is in progress; resolve it, commit, and run this again"
  fi
  [ -z "$(git status --porcelain)" ] || stop "there are uncommitted or untracked files; commit or remove them"
}

merge_in() {
  local ref=$1 message=$2
  if git merge-base --is-ancestor "$ref" HEAD; then return; fi
  if git -c merge.docket.driver="docket merge-driver %O %A %B" \
      merge -q --signoff -m "$message" "$ref" >/dev/null; then
    return
  fi
  echo "land: $ref conflicts with $branch in:" >&2
  git diff --name-only --diff-filter=U | sed 's/^/  /' >&2
  stop "resolve these, commit the merge, and run this again"
}

bring_up_to_date() {
  git fetch -q origin main
  # update-prs.yml may have pushed a merge of main to this branch.
  if git fetch -q origin "+refs/heads/$branch:refs/remotes/origin/$branch" 2>/dev/null; then
    merge_in "origin/$branch" "Merge origin/$branch into $branch"
  fi
  # Main is merged in only when GitHub could not merge the branch itself. GitHub does
  # not run the ledger's merge driver, so here the driver is made to fail.
  if ! git -c merge.docket.driver=false merge-tree --write-tree origin/main HEAD >/dev/null; then
    merge_in origin/main "Merge main into $branch"
  fi
}

# origin's push address also names Tangled, which gets main only. Its fetch address is
# GitHub alone.
github=$(git remote get-url origin)

update_and_push() {
  local attempt
  check_worktree
  for attempt in 1 2 3; do
    bring_up_to_date
    if git push -q "$github" "HEAD:refs/heads/$branch"; then return; fi
    echo "land: push refused (attempt $attempt)" >&2
  done
  stop "could not push $branch"
}

push_main_to_tangled() {
  git remote get-url tangled >/dev/null 2>&1 || return 0
  GIT_SSH_COMMAND="ssh -o BatchMode=yes -o ConnectTimeout=15" \
    git push -q tangled origin/main:refs/heads/main ||
    echo "land: main did not reach Tangled; the next landing pushes it" >&2
}

check_worktree
git fetch -q origin main
if git merge-base --is-ancestor HEAD origin/main; then
  echo "land: every commit of $branch is already on main"
  push_main_to_tangled
  exit 0
fi

update_and_push

number=$(gh pr list --head "$branch" --state open --json number --jq '.[0].number // empty')
if [ -z "$number" ]; then
  [ $# -gt 0 ] || set -- --fill
  gh pr create --base main --head "$branch" "$@"
  number=$(gh pr view "$branch" --json number --jq .number)
fi

conflicting_polls=0
SECONDS=0
while [ "$SECONDS" -lt "$limit_secs" ]; do
  # gh prints a ten-line hint against polling on stderr each time it reads an open pull
  # request, which would fill the context of the agent that waits.
  read -r state mergeable auto < <(gh pr view "$number" --json state,mergeable,autoMergeRequest \
    --jq '"\(.state) \(.mergeable) \(.autoMergeRequest != null)"' 2>/dev/null || echo "UNREAD - -")
  case $state in
    UNREAD) echo "land: could not read #$number from GitHub, trying again" >&2 ;;
    MERGED)
      echo "land: #$number is merged"
      git fetch -q origin main
      push_main_to_tangled
      exit 0
      ;;
    CLOSED) stop "#$number was closed without a merge" ;;
    OPEN)
      if [ "$auto" = false ]; then
        gh pr merge "$number" --auto --merge ||
          echo "land: auto-merge was not turned on, trying again" >&2
      fi
      ;;
  esac
  sleep "$poll_secs"

  failed=$(gh pr checks "$number" --required --json name,bucket \
    --jq '.[] | select(.bucket == "fail" or .bucket == "cancel") | .name' 2>/dev/null || true)
  [ -z "$failed" ] || stop "#$number has failed checks: $(echo "$failed" | paste -sd, -)"

  # After a push to main, update-prs.yml resolves a ledger conflict within a minute.
  # Stepping in sooner would push a second merge and start CI twice.
  if [ "$mergeable" = CONFLICTING ]; then
    conflicting_polls=$((conflicting_polls + 1))
  else
    conflicting_polls=0
  fi
  if [ "$conflicting_polls" -ge 4 ]; then
    update_and_push
    conflicting_polls=0
  fi
done
echo "land: #$number is still waiting; auto-merge is on, run this again to keep watching" >&2
exit 2
