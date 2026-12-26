#!/usr/bin/env bash
# 이 변경을 쓰지 않은 새 세션에게 리뷰를 받고, 결과를 이 워크트리의 git 폴더에 남긴다.
#
#   review.sh first <요청 파일> [기준 브랜치나 커밋]   첫 리뷰. 이전 기록은 지운다
#   review.sh recheck                                  재확인. 첫 리뷰의 must_fix와 그 뒤의 수정만 본다
#
# 리뷰어는 Codex다. REVIEWER=claude 를 앞에 붙이면 새 Claude 세션이 리뷰한다.
set -euo pipefail

here=$(cd "$(dirname "$(realpath "$0")")" && pwd)

fail() { echo "$*" >&2; exit 1; }

# 추적하지 않는 파일은 넣지 않는다. 사용자의 메모 같은 파일까지 커밋하게 만들지 않기 위해서다.
uncommitted() { git status --porcelain --untracked-files=no; }

require_committed() {
  [ -z "$(uncommitted)" ] || fail "커밋하지 않은 변경이 있다. 이 작업의 것이면 커밋하고, 아니면 사용자에게 알린다.
$(uncommitted)"
}

branch_point() {
  local b
  for b in "$(git symbolic-ref -q --short refs/remotes/origin/HEAD || true)" main master; do
    [ -n "$b" ] && git merge-base HEAD "$b" 2>/dev/null && return
  done
  return 1
}

# ask <라운드> <기준 커밋> <프롬프트에 덧붙일 글>
ask() {
  local round=$1 base=$2 head reviewer=${REVIEWER:-codex} raw="$state/raw.json" log="$state/reviewer.log"
  cd "$(git rev-parse --show-toplevel)"
  head=$(git rev-parse HEAD)
  rm -f "$raw"
  { cat "$here/reviewer.md"; printf '\n%s\n' "$3"; } > "$state/prompt.md"

  case $reviewer in
    codex)
      codex exec -s workspace-write --color never --output-schema "$here/findings.schema.json" -o "$raw" - \
        < "$state/prompt.md" > "$log" 2>&1 || true ;;
    claude)
      claude -p --permission-mode auto --setting-sources project --strict-mcp-config --tools Bash,Read \
        --output-format json --json-schema "$(cat "$here/findings.schema.json")" \
        < "$state/prompt.md" 2> "$log" | tee -a "$log" | jq '.structured_output // empty' > "$raw" || true ;;
    *) fail "REVIEWER는 codex나 claude다: $reviewer" ;;
  esac

  jq -e '.must_fix and .tell_user and .checked and .not_checked' "$raw" > /dev/null 2>&1 ||
    fail "$reviewer 리뷰가 끝나지 못했다. 리뷰를 받은 것이 아니다.
$(tail -n 15 "$log")"
  [ "$(git rev-parse HEAD)" = "$head" ] && [ -z "$(uncommitted)" ] ||
    fail "리뷰어가 작업 폴더를 바꿨다. 이 리뷰는 쓰지 않는다. 바뀐 것을 확인해 되돌린다.
$(uncommitted)"

  jq --arg reviewer "$reviewer" --arg base "$base" --arg commit "$head" --arg request "$request" \
    '{$reviewer, $base, $commit, $request} + .' "$raw" > "$state/$round.json"
  echo "$state/$round.json"
  jq . "$state/$round.json"
}

first() {
  local base untracked
  require_committed
  request=$(realpath "${1:?요청 파일이 필요하다}")
  [ -s "$request" ] || fail "요청 파일이 비었다: $request"
  if [ -n "${2:-}" ]; then base=$(git merge-base HEAD "$2"); else base=$(branch_point) || fail "기준을 찾지 못했다. 기준 브랜치나 커밋을 함께 준다."; fi
  [ "$base" != "$(git rev-parse HEAD)" ] || fail "기준과 HEAD가 같다. 리뷰할 커밋이 없다."
  rm -rf "$state" && mkdir -p "$state"
  untracked=$(git ls-files --others --exclude-standard)
  ask first "$base" "## 이번 리뷰

변경: \`git diff $base..HEAD\`
${untracked:+
작업 폴더에 커밋되지 않은 파일이 있다. 이 변경에 필요한데 커밋에서 빠졌으면 must_fix다.
$untracked
}
## 요청

$(cat "$request")"
}

recheck() {
  local before=$state/first.json
  require_committed
  [ -f "$before" ] || fail "첫 리뷰가 없다."
  [ ! -f "$state/recheck.json" ] || fail "재확인은 한 번이다. 남은 지적은 사용자에게 알린다."
  [ "$(jq '.must_fix | length' "$before")" -gt 0 ] || fail "첫 리뷰에 must_fix가 없다. 재확인할 것이 없다."
  request=$(jq -r .request "$before")
  ask recheck "$(jq -r .base "$before")" "$(cat "$here/recheck.md")

수정: \`git diff $(jq -r .commit "$before")..HEAD\`

이전 must_fix:

$(jq .must_fix "$before")

## 요청

$(cat "$request")"
}

command=${1:-}
case $command in
  first | recheck) shift ;;
  *) sed -n '2,7s/^# \{0,1\}//p' "$0" >&2; exit 1 ;;
esac
state=$(git rev-parse --absolute-git-dir)/independent-review
"$command" "$@"
