#!/usr/bin/env bash
# review.sh의 규칙을 가짜 리뷰어로 확인한다. 모델은 부르지 않는다.
set -uo pipefail
script=$(cd "$(dirname "$0")/.." && pwd)/skills/independent-review/review.sh
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
failed=0
unset REVIEWER   # 이 테스트를 돌리는 리뷰어 세션의 값을 물려받지 않는다

# expect <이름> <기대 종료 코드> <출력에 있어야 할 글, 없으면 -> <명령...>
expect() {
  local name=$1 code=$2 text=$3 out got; shift 3
  out=$("$@" 2>&1); got=$?
  if [ "$got" = "$code" ] && { [ "$text" = - ] || grep -qF -- "$text" <<< "$out"; }; then echo "ok   $name"
  else echo "FAIL $name (종료 $got, 기대 $code)"; sed 's/^/     /' <<< "$out" | head -8; failed=1; fi
}
prompt_has() { grep -qF -- "$1" .git/independent-review/prompt.md; }
prompt_lacks() { ! prompt_has "$1"; }
commit() { echo "$1" >> code.txt; git add code.txt; git commit -qm "$1"; }

# 가짜 리뷰어: $tmp/result 를 결과로 내고, 없으면 실패한다. codex는 $tmp/act 가 있으면 먼저 실행한다.
mkdir "$tmp/bin"
cat > "$tmp/bin/codex" <<STUB
#!/usr/bin/env bash
while [ \$# -gt 0 ]; do [ "\$1" = -o ] && out=\$2; shift; done
cat > /dev/null
[ -f "$tmp/act" ] && . "$tmp/act"
[ -f "$tmp/result" ] && cp "$tmp/result" "\$out" || { echo "usage limit reached"; exit 1; }
STUB
cat > "$tmp/bin/claude" <<STUB
#!/usr/bin/env bash
cat > /dev/null
[ -f "$tmp/result" ] && jq '{structured_output: .}' "$tmp/result" || { echo '{"is_error":true,"result":"usage limit reached"}'; exit 1; }
STUB
chmod +x "$tmp/bin/codex" "$tmp/bin/claude"; export PATH="$tmp/bin:$PATH"
clean='{"must_fix":[],"tell_user":["드문 것"],"checked":["테스트 통과"],"not_checked":[]}'
dirty='{"must_fix":[{"title":"합계가 틀림","where":"code.txt:1","why":"요청","repro":"cat code.txt","output":"1","smallest_fix":"고친다"}],"tell_user":[],"checked":[],"not_checked":[]}'

git init -q -b main "$tmp/repo" && cd "$tmp/repo" || exit 1
git config user.name t; git config user.email t@example.invalid
commit base; git checkout -qb work
echo "합계를 고쳐 줘" > "$tmp/request.md"

echo "# 첫 리뷰"
echo 메모 > note.txt
echo change >> code.txt
expect "커밋하지 않은 변경은 리뷰하지 않는다" 1 "커밋하지 않은 변경이 있다" "$script" first "$tmp/request.md"
git checkout -q code.txt; commit one
expect "리뷰어가 실패하면 리뷰로 치지 않는다" 1 "usage limit reached" "$script" first "$tmp/request.md"
expect "Claude가 실패한 이유도 보여 준다" 1 "usage limit reached" env REVIEWER=claude "$script" first "$tmp/request.md"
echo "$clean" > "$tmp/result"; echo 'echo x >> code.txt' > "$tmp/act"
expect "작업 폴더를 바꾼 리뷰는 버린다" 1 "작업 폴더를 바꿨다" "$script" first "$tmp/request.md"
git checkout -q code.txt; rm "$tmp/act"; echo "$dirty" > "$tmp/result"
expect "첫 리뷰를 남긴다" 0 independent-review/first.json "$script" first "$tmp/request.md"
expect "Claude 리뷰도 남긴다" 0 '"reviewer": "claude"' env REVIEWER=claude "$script" first "$tmp/request.md"
expect "요청을 그대로 넘긴다" 0 - prompt_has "합계를 고쳐 줘"
expect "변경 범위를 넘긴다" 0 - prompt_has "git diff $(git rev-parse main)..HEAD"
expect "커밋되지 않은 파일을 알린다" 0 - prompt_has "note.txt"

echo "# 재확인"
first=$(git rev-parse HEAD); commit two; echo "$dirty" > "$tmp/result"
expect "재확인을 남긴다" 0 independent-review/recheck.json "$script" recheck
expect "이전 지적을 넘긴다" 0 - prompt_has "합계가 틀림"
expect "수정 범위를 넘긴다" 0 - prompt_has "git diff $first..HEAD"
expect "두 번째 재확인은 거절한다" 1 "재확인은 한 번이다" "$script" recheck

echo "# 통과한 뒤"
echo "$clean" > "$tmp/result"
expect "새 리뷰는 이전 기록을 지운다" 0 '"must_fix": []' "$script" first "$tmp/request.md" "$first"
expect "준 기준부터 본다" 0 - prompt_has "git diff $first..HEAD"
expect "첫 리뷰에는 재확인 규칙이 없다" 0 - prompt_lacks "이번은 재확인이다"
expect "통과했으면 재확인할 것이 없다" 1 "재확인할 것이 없다" "$script" recheck
git checkout -q main
expect "기준과 같으면 리뷰하지 않는다" 1 "리뷰할 커밋이 없다" "$script" first "$tmp/request.md"

[ $failed = 0 ] && echo "모두 통과"
exit $failed
