---
name: next-run
description: 다음 작업 프롬프트를 쓰고, 확인받은 뒤 새 Orca 세션에서 시작한다.
disable-model-invocation: true
---
1. 하던 일을 멈추고 프롬프트부터 쓴다. 문서나 공통 지침에 있는 내용은 경로로만 가리킨다.
   - 목표: 끝나면 무엇이 되는지 한 문장
   - 먼저 읽을 것: 파일 경로
   - 정해진 것: 이 대화에서 확정한 결정과 이유
   - 하지 않을 것: 이번 범위 밖
   - 완료 기준: 실행할 명령과 기대 결과
2. 프롬프트를 보여주고, 사용자가 정할 것이 남았으면 이때 한 번에 묻는다.
3. 확인받으면 프롬프트를 `$(git -C <저장소> rev-parse --path-format=absolute --git-common-dir)/orca-dev/requests/<이름>.md`에 저장하고 새 세션을 연다. 새 세션의 리뷰어도 이 파일로 판정한다.
   `orca worktree create --repo <저장소> --name <이름> --agent <에이전트> --model <모델> --prompt '/orca-dev <파일 경로>'`
   에이전트와 모델은 사용자가 말한 것을, 없으면 지금 세션과 같은 것을 쓴다. Codex는 `/orca-dev` 대신 `$orca-dev`로 시작한다. 커밋이 남지 않는 작업이면 `'<파일 경로>를 끝까지 읽고 그대로 따른다.'`로 시작한다.
4. 새 워크스페이스 이름을 알린다.
