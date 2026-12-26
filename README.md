# orca-dev

요청 하나를 계획, 구현, 검증으로 나눠 서로의 대화를 모르는 새 세션에 차례로 맡기는 스킬입니다. Claude Code, Codex, Antigravity의 모델을 섞어 쓸 수 있고, 지금 대화에는 요청과 결과만 남습니다.

```text
지금 대화     요청을 그대로 넘긴다                        보고를 전한다
                 │                                        ▲
loop.py          ▼                                        │
  계획  heavy    빈칸을 정하고, 지금은 실패하는 확인 스크립트를 쓴다
  구현  light    그 스크립트가 통과할 때까지 만든다. 못 하면 heavy가 이어받는다
  확인  (모델 없음)  스크립트를 직접 돌려서 통과한 것만 커밋한다
  검증  review   요청, 변경, 확인 결과만 보고 판정한다. 다른 회사의 모델이다
  수정  heavy    지적을 한꺼번에 고치고, 재확인은 한 번만 받는다
```

## 쓰는 법

| 부르는 말 | 하는 일 |
|---|---|
| `/orca-dev <요청>` | 계획부터 보고까지 합니다. 사용자가 정할 것이 있으면 구현하기 전에 한 번에 묻습니다. |
| `/orca-dev 이어서` | 끊긴 단계부터 합니다. 새 대화에서 불러도 됩니다. |
| `/orca-dev setup` | 역할마다 어느 모델을 쓸지 고릅니다. 하지 않으면 기본 표를 씁니다. |
| "독립 리뷰 받아 줘" | 이미 커밋한 변경을 검증하고, 지적을 고치고, 재확인받습니다. |

언제 무엇을 부르고 보고에서 무엇을 볼지는 [Orca에서 쓰는 법](docs/orca-guide.md)에 있습니다.

## 막으려는 것과 막는 방법

| 문제 | 방법 |
|---|---|
| 자기가 쓴 코드를 자기가 합격시킨다 | 구현하기 전에 다른 세션이 확인 스크립트를 쓰고, `loop.py`가 그것을 돌려 합격을 정합니다. 리뷰어는 구현한 쪽의 설명도 계획도 받지 않습니다. |
| 대화가 길어질수록 문맥이 흐려진다 | 단계마다 새 세션입니다. 넘기는 것은 파일뿐이고, 전부 워크스페이스의 git 폴더에 남아 어느 대화에서든 이어집니다. |
| 같은 내용을 되풀이해 읽는다 | 세션마다 자기 몫만 받고, 스킬과 플러그인과 MCP 없이 시작합니다. 누구에게 무엇을 넘길지는 모델이 아니라 스크립트가 정합니다. |
| 간단한 일에도 비싼 모델을 쓴다 | 확인 스크립트가 맞고 틀림을 가릴 수 있는 일은 light가 만듭니다. 통과하지 못할 때만 heavy가 이어받습니다. |
| 리뷰가 끝나지 않는다 | 요청과 다르거나 평소 쓰다가 겪을 문제만 고치고, 나머지는 사용자에게 한 줄씩 알립니다. 리뷰 한 번, 재확인 한 번에서 멈춥니다. |

## 모델

역할마다 한 줄이고, 같은 역할이 여러 줄이면 위에서부터 씁니다. 한도나 로그인 문제로 세션이 끝나지 못하면 다음 줄이 이어받습니다. 설치하지 않은 CLI의 줄은 건너뛰고, 검증은 이번에 코드를 쓴 CLI가 아닌 줄부터 씁니다. 기본값은 [`models`](skills/orca-dev/models)에 있습니다.

```text
# 역할    CLI     모델    effort     (-는 그 CLI의 기본값)
plan      claude  opus    -
heavy     claude  opus    -
light     claude  haiku   -
review    codex   -       -
```

바꾸려면 `/orca-dev setup`을 부르거나, 이 파일을 `~/.config/orca-dev/models`로 복사해 고칩니다. CLI는 `claude`, `codex`, `agy`를 쓸 수 있습니다.

## 설치

```bash
npx skills add sjinie/orca-dev -g
```

저장소를 받아 링크로 설치해도 됩니다.

```bash
git clone https://github.com/sjinie/orca-dev ~/orca-dev
ln -s ~/orca-dev/skills/orca-dev ~/.agents/skills/orca-dev
ln -s ../../.agents/skills/orca-dev ~/.claude/skills/orca-dev
```

- Python 3.9 이상과, 로그인한 `claude`, `codex`, `agy` 가운데 하나 이상이 필요합니다. 둘 이상이면 검증을 구현과 다른 CLI의 모델이 합니다.
- [Orca](https://github.com/stablyai/orca) 밖에서도 됩니다. Orca 안에서는 워크스페이스 카드에 지금 단계가 보입니다.
- 이전 버전의 `independent-review`와 `next-run`은 이 스킬에 합쳤습니다. 설치돼 있으면 지웁니다.

## 알아 둘 것

- **세션은 화면 없이 돕니다.** `claude -p`, `codex exec`, `agy -p`로 띄우고, 로그인한 계정의 사용량을 씁니다. Orca의 채팅 목록에는 나오지 않습니다. 받은 글과 답은 기록 폴더의 `log/`에 있습니다.
- **확인 스크립트는 macOS에서만 가둡니다.** 저장소와 임시 폴더 밖의 쓰기, `.git` 쓰기, 외부 네트워크를 막습니다. 가둘 수 없으면 돌리지 않고 멈춥니다. 다른 OS에서는 막지 않습니다.
- **세션의 권한은 CLI마다 다릅니다.** Codex와 Antigravity는 각자의 샌드박스 안에서, Claude는 자동 승인 모드로 돕니다. Claude의 구현 세션은 네트워크를 쓰거나 저장소 밖에 쓸 수 있습니다.
- **마지막 수정은 리뷰어가 보지 않습니다.** 확인 명령만 통과한 것입니다. 어느 커밋이 그런지 보고에 나옵니다.
- **Codex 대화에서는 `$orca-dev`로 부르고, 실행 승인을 요청받습니다.** Codex의 샌드박스가 `.git`에 쓰는 것을 막기 때문입니다.
- **해 본 것:** 세 CLI 각각으로 계획부터 검증까지 돌려 봤고, 세 CLI의 대화에서 모두 불러 봤습니다. macOS 밖은 해 보지 않았습니다.

## 참고한 것

| 출처 | 가져온 것 |
|---|---|
| [obra/superpowers](https://github.com/obra/superpowers) | 계획에는 구현하는 쪽이 혼자 정할 수 없는 것만 적는다. 넘기는 것은 파일로 한다. 재확인은 고친 곳만 한 번 본다. |
| [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills) | 종료 코드 0은 끝났다는 증거가 아니다. 리뷰어에게 증거는 주고 해석은 주지 않는다. |
| [pstack](https://github.com/backnotprop/pstack) | 역할마다 모델 한 줄. 확인에 실패했을 때만 더 비싼 모델로 올린다. 판정은 다른 회사의 모델이 한다. |
| [mattpocock/skills](https://github.com/mattpocock/skills) | 확인 명령은 구현 전에 실패해야 한다. 작업은 하나가 기본이다. 사용자가 정할 일이면 기다리지 않고 끝낸다. |
| [EveryInc/compound-engineering-plugin](https://github.com/EveryInc/compound-engineering-plugin) | 구현하는 세션은 커밋하지 않는다. |
| [garrytan/gstack](https://github.com/garrytan/gstack) | 형식에 맞는 답이 없으면 실패다. 세션이 띄운 프로세스까지 정리한다. |

지침에 옮겨 쓴 부분의 라이선스는 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)에 있습니다.

## 이전 버전과 비교

- [`e9a6863`](https://github.com/sjinie/orca-dev/tree/e9a6863): Coordinator, Planner, Worker, Reviewer를 모델이 조율했습니다. 비용의 61%가 조율에 들었습니다.
- [`8a302a3`](https://github.com/sjinie/orca-dev/tree/8a302a3): 한 세션이 계획과 구현을 하고 검증만 새 세션이 했습니다. 대화가 길어지고, 간단한 코드도 비싼 모델이 썼습니다.

시험 저장소에서 같은 요청 둘을 한 대화에 이어서 맡겨 `8a302a3`과 견줬습니다. 한 번씩만 잰 값이고, 비용은 API 정가로 환산했습니다. 대화가 늘어난 양에서 CLI가 싣는 도구 목록은, 비용에서 `8a302a3`의 대화가 설정에 따라 부른 advisor는 뺐습니다.

| | `8a302a3` | 지금, Opus로 연 대화 | 지금, Haiku로 연 대화 |
|---|---|---|---|
| 대화가 늘어난 양 | 44K 토큰 | 20K 토큰 | 22K 토큰 |
| 대화의 비용 | $1.48 (계획과 구현 포함) | $0.90 | $0.03 |
| 대화가 띄운 세션의 비용 | $0.53 (검증) | $0.97 (계획, 구현, 검증) | $0.98 (계획, 구현, 검증) |
| 합계 | $2.01 | $1.87 | $1.00 |
| 보여 주지 않은 테스트 23개 | 모두 통과 | 모두 통과 | 모두 통과 |

작은 저장소라 Opus로 연 대화끼리는 합계가 비슷합니다. 지금 버전에서는 대화가 요청과 결과를 전하기만 하므로 가벼운 모델로 열 수 있고, 줄어드는 비용의 대부분이 거기서 나옵니다. 계획과 검증은 어느 쪽이든 모델 표에 있는 모델이 합니다.
