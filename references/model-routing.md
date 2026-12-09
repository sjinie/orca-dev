# 모델 라우팅

Role 명세를 정할 때 읽는다. 어느 역할에 어느 등급의 모델을 두는지와 그 이유, 한도가 찼을 때의 규칙, 한 사용자의 구성 예시가 있다. Task를 누구에게 줄지는 `stages/2-plan.md`의 "담당 나누기"에, 실패가 되풀이될 때 어디서 끊는지는 `coordinator.md`의 "실패 한도"에 있다.

## 왜 이렇게 나누나

- **설계는 한 번, 조율은 여러 번이다.** 설계가 틀리면 모든 Task가 틀어지므로 Planner에는 고성능 모델과 높은 Effort를 쓴다. 한 번만 쓰므로 비용이 작다. 조율은 턴이 많고 판단이 가벼우므로 Coordinator는 한 등급 낮은 모델과 낮은 Effort로 둔다. 조율 세션은 Run 내내 살아 있어서, 여기에 비싼 모델을 두면 쌓인 컨텍스트를 매 턴 그 단가로 다시 읽는다. 그래서 사용자가 여는 세션이 Coordinator이고, Planner는 Coordinator가 띄웠다가 인계 뒤에 끝나는 세션이다.
- **드는 양은 단가보다 턴 수가 정한다.** 워커는 턴마다 지금까지의 컨텍스트 전체를 다시 읽는다. 턴마다 컨텍스트가 비슷하게 늘면 읽는 양은 턴 수의 제곱에 가깝게 는다. 약한 모델이 에러를 붙잡고 서른 턴을 도는 것이 강한 모델이 열두 턴에 끝내는 것보다 비싸다. 그래서 실제 코드와 실행 결과를 다루는 구현에는 강한 모델을 쓴다.
- **판단이 없는 일은 강한 모델의 이득이 없다.** 읽고 나열하는 일, 규칙대로 바꾸는 일은 경량 모델에게 준다.

## 등급과 Effort 힌트

정해진 값이 아니라 힌트다. 실제 값은 사용자가 정해 `roles.md`에 적는다.

| 등급 | 뜻 |
|---|---|
| 고성능 | 그 프로바이더의 최상위 모델. 가장 정확하지만 한도를 가장 빨리 쓴다. 틀리면 뒤의 모든 작업이 틀어지는 자리에만 쓴다. |
| 가성비 | 최상위 바로 아래의 주력 모델. 구현과 리뷰처럼 양이 많고 정확도도 필요한 자리에 쓴다. |
| 경량 | 빠르고 한도 부담이 작은 모델. 읽기 위주이거나 판단이 적은 자리에 쓴다. |

| 역할 | 등급 힌트 | Effort 힌트 | 이유 | 역할 문서 |
|---|---|---|---|---|
| Planner | 고성능 | high | 정의와 설계가 틀리면 전부 틀린다. Run에 한 번 하는 일이라 높여도 드는 것이 작다. | prompts/planner.md |
| Coordinator | 가성비 | low, 검증과 검토에서 medium | 띄우고, 상태를 보고, 명령으로 검사하는 일이라 판단이 가볍다. Run 내내 살아 있는 세션이라, 비싼 모델을 두면 쌓인 컨텍스트를 매 턴 그 단가로 다시 읽는다. | 이 파일 |
| Worker (2개 병렬) | 고성능 | medium | 실제 코드와 실행 결과를 다룬다. 약한 모델이 에러를 붙잡고 턴을 늘리는 것이 강한 모델이 몇 턴에 끝내는 것보다 비싸다. Effort를 높이면 요청받지 않은 구현이 늘어난다. | prompts/worker.md |
| Reviewer | 가성비 | medium, Hard면 high | 진행을 막을 문제를 놓치지 않는 것이 일이다. Effort를 높이면 사소한 지적이 늘어 검증이 길어지므로, 놓치면 대가가 큰 Hard에서만 높인다. | prompts/reviewer.md와 모드별 문서 |
| Researcher | 경량 | medium | 웹 검색, 구조 인덱싱, 파일 탐색처럼 읽고 정리하는 일이라 큰 모델의 이득이 작다. | prompts/researcher.md |
| Documenter | 경량 | medium | 이미 정해진 내용을 사람이 읽기 좋게 쓰는 일이다. | prompts/documenter.md |
| Utility | 경량 | low | 이름 변경, 폴더 이동, 보일러플레이트, 단순 인덱싱처럼 세부 구현이 필요 없는 일만 맡는다. | prompts/utility.md |

- **두 Worker는 기본으로 같은 모델로 둔다.** 결과가 고르고, 함께 띄우면 캐시를 나눠 쓸 수 있다. 서로 다른 프로바이더로 두면 한도가 분산되고 Hard에서 테스트와 구현을 다른 모델이 쓰게 된다. 한도가 좁으면 그쪽을 고른다. 어느 쪽인지는 사용자가 정한다.
- **부하를 한 프로바이더에 몰지 않는다.** 사용자의 요금제 한도가 가장 큰 곳에 Worker를, 가장 작은 곳에 호출 횟수가 적은 역할을 둔다.

## 한도가 찼을 때

- **대신할 모델은 Role 명세의 "폴백" 칸에 미리 적어 둔 것만 쓴다.** 쓰기 전에 사용자에게 알린다. 칸이 비어 있으면 사용자가 정할 때까지 그 역할을 멈춘다.
- **폴백이 배치 원칙을 깨면 쓰지 않는다.** Reviewer의 폴백이 Planner나 Worker와 같은 프로바이더가 되는 경우다.
- **새 워커를 띄우기 전에 한도를 본다.** 그 프로바이더의 한도가 거의 찼으면 Task 도중에 끊긴다. CLI가 남은 한도를 알려 주면 띄우기 전에 확인한다.

## 예시 구성

실제 값은 사용자가 정해 `roles.md`에 적는다. 아래는 한 사용자의 2026년 12월 구성이고, 형식을 보여 주려는 것이다. 모델과 요금제는 바뀌므로 그대로 옮기지 말고 `references/role-setup.md`대로 조회해 정한다.

- 요금제: Claude Max 5x, ChatGPT Plus, Google AI Pro
- 사용자가 매긴 만족도: Gemini 4 Neon > Claude Opus 5.5 > Claude Fable 5.2 > Gemini 4 Hydrogen > GPT-6.2 Astra > GPT-6.2 Sol

| 역할 | 에이전트 | 모델 | Effort | 올릴 때 | 폴백 |
|---|---|---|---|---|---|
| Planner | Claude Code | Claude Fable 5.2 | high | 없음 | Claude Opus 5.5, high |
| Coordinator | Claude Code | Claude Sonnet 5.5 | low | 검증과 검토 단계: medium | Claude Opus 5.5, low |
| Worker 1, Worker 2 | Antigravity | Gemini 4 Neon | medium | 진단 Task: Claude Opus 5.5, high | Claude Opus 5.5, medium |
| Reviewer | Codex | GPT-6.2 Astra | Medium Run: medium / Hard Run: high | 없음 | GPT-6.2 Sol, high |
| Researcher | Antigravity | Gemini 4 Hydrogen | medium | 없음 | Claude Haiku 5.5, medium |
| Documenter | Antigravity | Gemini 4 Hydrogen | medium | 없음 | Claude Haiku 5.5, medium |
| Utility | Antigravity | Gemini 4 Hydrogen | low | 없음 (중단하면 Worker로) | Claude Haiku 5.5, low |

이렇게 둔 이유:

- **세 프로바이더가 쓰기, 구현, 리뷰를 나눠 맡는다.** 명세와 계획은 Claude가, 코드는 Gemini가 쓰고, 둘 다 OpenAI가 리뷰한다. 작성자와 리뷰어가 언제나 다르다.
- **가장 좁은 한도에 호출이 가장 적은 역할을 둔다.** ChatGPT Plus의 상위 모델 한도가 가장 좁고, Reviewer는 Run에 많아야 네 번 불린다.
- **가장 좁지 않은 한도에 구현을 둔다.** Max 5x는 설계와 조율에 쓰고, 토큰을 가장 많이 쓰는 구현은 따로 계산되는 Gemini 한도로 보낸다.
- **두 Worker가 같은 모델이다.** 결과가 고르고, 함께 띄우면 캐시를 나눠 쓴다.
- **Fable은 Planner에만 쓴다.** 주간 한도의 절반까지만 쓸 수 있는 모델이다. Planner는 Run에 한 번 띄우고 인계하면 끝나므로 그 한도 안에서 쓸 수 있다. 수준과 관계없이 항상 Fable인 것은, 수준을 정하는 것이 Planner 자신이라 띄울 때는 고를 수 없기 때문이다. 한도가 차면 폴백인 Opus 5.5로 띄운다.
- **확인이 필요한 것:** Antigravity의 모델 ID는 `agy models`로 조회해 적는다. ID에 Effort가 들어 있는 형식이면 Effort 칸은 `없음`이다. Neon과 Hydrogen은 같은 Gemini 한도를 함께 쓴다.
