# orca-dev

코딩 에이전트가 자기가 쓴 코드를 스스로 합격시키는 일을 막는 스킬 세 개입니다. 코드는 한 세션이 끝까지 쓰고, 다 됐다는 판정은 그 대화를 보지 않은 새 세션이 합니다.

```text
/next-run                다음 작업을 요청 파일로 쓰고, 확인받은 뒤 새 세션을 연다
    │
/orca-dev <요청>         세션 하나, 브랜치 하나
    1. 요청을 파일로 고정한다
    2. 구현하고 커밋한다
    3. 독립 리뷰         첫 리뷰 → 고치기 → 재확인 한 번
    4. 보고한다          푸시와 PR은 여기서 묻는다
```

| 스킬 | 부르는 법 | 하는 일 |
|---|---|---|
| [`orca-dev`](skills/orca-dev/SKILL.md) | `/orca-dev <요청 또는 요청 파일>` | 작업 하나를 위 순서로 끝냅니다. |
| [`independent-review`](skills/independent-review/SKILL.md) | "독립 리뷰 받아 줘" | 커밋한 변경에 리뷰 단계만 돌립니다. `/orca-dev`도 이 스킬을 부릅니다. |
| [`next-run`](skills/next-run/SKILL.md) | `/next-run` | 지금 대화에서 정한 것을 요청 파일로 옮기고 새 Orca 워크트리에서 `/orca-dev`를 시작합니다. |

여러 작업을 동시에 하려면 `/next-run`을 여러 번 부릅니다. 작업마다 세션과 브랜치가 따로라 서로의 맥락이 섞이지 않습니다.

한 시간 넘게 쉬었으면 하던 대화를 잇지 말고, 같은 브랜치에서 새 세션을 열어 같은 요청 파일로 `/orca-dev`를 다시 부릅니다. 커밋을 보고 남은 것부터 합니다. 캐시가 사라진 긴 대화를 이으면 대화 전체를 다시 읽는 비용이 듭니다.

## 리뷰

- **쓴 쪽은 리뷰어에게 설명하지 못합니다.** 리뷰어의 프롬프트는 [`review.sh`](skills/independent-review/review.sh)가 요청 파일, 커밋 범위, [고정된 지침](skills/independent-review/reviewer.md)으로만 만듭니다.
- **실행한 것만 지적합니다.** 지적마다 재현 명령과 실제 출력이 붙고, 고치는 쪽도 재현부터 합니다.
- **고칠 것과 알릴 것을 나눕니다.** 요청과 다르게 동작하는 것과 평소 쓰다가 겪을 문제만 고칩니다. 특별한 조건을 만들어야 나는 문제와 요청에 답이 없는 것은 사용자에게 한 줄씩 알립니다. 재현된다고 모두 고치면 구현이 요청보다 커집니다.
- **두 번에서 멈춥니다.** 두 번째는 앞의 지적이 해결됐는지와, 고치다가 깨뜨린 것이 있는지만 봅니다. 지적이 없을 때까지 되풀이하면 끝나지 않을 수 있습니다. 위의 구분이 없던 시험에서는 세 번째 리뷰에서도 새 지적이 3건 나왔습니다.
- **끊긴 리뷰는 리뷰로 치지 않습니다.** 사용량 한도로 끝나지 못했거나 리뷰어가 파일을 바꿨으면 오류로 끝납니다.

리뷰어는 Codex이고, 한도나 로그인 문제로 쓸 수 없으면 새 Claude 세션이 대신합니다. 모델은 각 CLI의 설정을 따릅니다. 결과는 워크트리의 git 폴더에 `independent-review/first.json`과 `recheck.json`으로 남으므로, 세션의 보고와 맞는지 직접 볼 수 있습니다.

## 설치

```bash
npx skills add sjinie/orca-dev -g
```

저장소를 받아 링크로 설치해도 됩니다.

```bash
git clone https://github.com/sjinie/orca-dev ~/orca-dev
for s in orca-dev independent-review next-run; do
  ln -s ~/orca-dev/skills/$s ~/.agents/skills/$s
  ln -s ../../.agents/skills/$s ~/.claude/skills/$s
done
```

- 리뷰에는 `jq`와 로그인된 `codex` CLI가 필요합니다. `claude` CLI만 있어도 됩니다.
- `/next-run`은 [Orca](https://github.com/stablyai/orca) 안에서만 됩니다. 나머지 둘은 어디서나 됩니다.
- 요청 파일과 리뷰 기록은 `.git` 안에 둡니다. Claude Code의 `acceptEdits` 모드와 Codex의 기본 샌드박스는 이곳에 쓰는 것을 막으므로, 그때는 쓰기를 승인해야 합니다.
- Codex에서는 `/orca-dev` 대신 `$orca-dev`로 부릅니다. Codex가 구현을 맡아 끝까지 도는 것은 아직 확인하지 않았습니다. Codex를 리뷰어로 쓰는 것은 확인했습니다.

## 알아 둘 것

- 두 번째 리뷰 뒤에 고친 것은 리뷰어가 보지 않습니다. 세션이 재현 명령으로 확인하고, 어느 커밋이 그런지 보고에 적습니다.
- 리뷰어가 파일을 고치지 못하게 막지는 않습니다. 추적하는 파일이 바뀌면 그 리뷰를 버립니다.

## 여러 에이전트로 나누지 않는 이유

이전 버전은 Coordinator, Planner, Worker, Reviewer를 따로 띄웠습니다. 실제 작업 아홉 번의 Claude 사용량을 재 보니 비용의 61%가 조율에, 13%가 계획에 들었고, 코드를 쓴 Worker의 몫은 25%였습니다. 작업 하나에 든 비용은 한 세션이 혼자 끝낸 다른 작업들과 비슷했습니다.

필요했던 것은 분업이 아니라 독립된 판정이었습니다. 그래서 판정만 남겼습니다. 이전 버전은 [e9a6863](https://github.com/sjinie/orca-dev/tree/e9a6863)에서 볼 수 있습니다.
