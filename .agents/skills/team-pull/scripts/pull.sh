#!/bin/sh
# Read only. Pass the team repository explicitly, even when working from a fork.
set -eu
repo=${1:?usage: pull.sh OWNER/REPO}
case "$repo" in
  */*/*|/*|*/|*[!a-zA-Z0-9_./-]*|*..*) exit 2 ;;
  */*) ;;
  *) exit 2 ;;
esac
me=$(gh api user --jq .login)
test -n "$me"
printf '%s · @%s · main\n' "$repo" "$me"
gh api "repos/$repo/commits/main" --jq .sha
printf '\n검토 요청 · 내 제안 · 다른 열린 제안\n'
gh api --paginate "repos/$repo/pulls?state=open&per_page=100" --jq "
  .[] | {pr:.number, author:.user.login, draft:.draft, head:.head.sha, title, url:.html_url,
    requested: [.requested_reviewers[]?.login], teams: [.requested_teams[]?.slug]}
  | . + {group: (if (.requested | index(\"$me\")) != null then \"review\"
                 elif .author == \"$me\" then \"mine\" else \"open\" end)}"
printf '\n열린 목표 · 기한과 최근 변경 시각\n'
gh api --paginate "repos/$repo/milestones?state=open&per_page=100" --jq '
  .[] | {objective:.number, title, due_on, updated_at, url:.html_url}'
printf '\n열린 업무 · 담당자와 최근 변경 시각\n'
gh api --paginate "repos/$repo/issues?state=open&per_page=100" --jq '
  .[] | select(.pull_request == null)
  | {issue:.number, title, milestone:(.milestone | if . then {number,title,state} else null end),
     assignees:[.assignees[].login], updated_at, url:.html_url}'
printf '\nPR·목표·Issue 목록 조회 완료. Projects 상태와 검토 본문은 별도 확인.\n'
