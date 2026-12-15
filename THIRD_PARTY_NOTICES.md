# Third-party notices

orca-dev의 일부 절차와 문장은 아래 MIT 라이선스 저장소의 스킬을 번역하고 orca-dev의 구조에 맞게 고쳐 쓴 것이다. orca-dev는 이 스킬들을 실행 중에 부르지 않는다. 필요한 내용을 옮겨 왔으므로 이 파일이 의존성 대신 출처를 남긴다.

| orca-dev 파일 | 가져온 것 | 원본 |
|---|---|---|
| `stages/1-define.md` | 번호와 추천 답을 붙여 라운드 단위로 묻는 질문 형식 | mattpocock/skills `grilling` |
| `references/domain-docs.md` | 용어집과 ADR의 형식, 쓰는 조건, 인터뷰 중 모델링 | mattpocock/skills `domain-modeling`, `setup-matt-pocock-skills/domain.md` |
| `stages/0-init.md` | 도메인 문서 배치의 기본값 | mattpocock/skills `setup-matt-pocock-skills` |
| `stages/0-init.md`, `project.template.md` | 묻기 전에 읽기, 기본값이 있는 질문, 바닥 기준, 수치 기본값 | addyosmani/agent-skills `constraint-driven-development` |
| `stages/2-plan.md` | 의존 관계, 수직 자르기, Task 형식과 크기 | addyosmani/agent-skills `planning-and-task-breakdown`, `incremental-implementation` |
| `stages/2-plan.md`, `references/design-alternatives.md` | 형태 두 가지 비교, 대안 설계 비교(틀, 후보, 바탕 고르기, 옮겨 붙이기) | backnotprop/pstack `architect`, `arena` |
| `prompts/worker.md`, `SKILL.md`의 커밋 | 조금씩 구현하고 조각마다 커밋하는 규칙, 테스트 먼저, 단계를 건너뛰는 핑계와 실제 | addyosmani/agent-skills `incremental-implementation`, `test-driven-development` |
| `prompts/reviewer.md`, `prompts/reviewer-plan.md`, `prompts/reviewer-code.md` | 증명 규칙, 동작 추적, 명세 대조, 테스트 뒤집기 실험, 영향 범위 | backnotprop/pstack `interrogate`, `how`, `blast-radius`; mattpocock/skills `code-review`; addyosmani/agent-skills `code-review-and-quality` |
| `stages/5-review.md` | 다섯 관점의 검토, 코드 냄새 목록 | addyosmani/agent-skills `code-review-and-quality`; mattpocock/skills `code-review` |
| `references/domains/security.md` | 위협 모델, 입력 검증, 권한, 비밀값, SSRF, 파괴적 경로 확인, 개인정보, LLM 기능, 의존성 감사 | addyosmani/agent-skills `security-and-hardening` |
| `references/domains/performance.md` | 측정 먼저, 증상별 측정, Core Web Vitals, 백엔드·프런트엔드 기준 | addyosmani/agent-skills `performance-optimization` |
| `references/domains/performance.md` | 측정 장치, 가설 하나씩, 유지와 되돌리기, 시도 기록, 숫자를 믿기 전의 점검 | backnotprop/pstack `benchmark-checklist`, `poteto-mode`의 성능 플레이북 |
| `references/domains/accessibility.md` | WCAG 2.2 AA 기준, 키보드와 포커스, 폼, 대비, 자동 검사 명령 | addyosmani/agent-skills `accessibility-engineering` |
| `references/domains/frontend-ui.md` | 화면 설계 계약, 상태 두는 곳, 디자인 시스템, 모든 상태 처리, AI 기본 모양 피하기 | addyosmani/agent-skills `frontend-ui-engineering` |
| `references/domains/interfaces.md` | 계약 먼저, 오류 형식, 더하는 쪽으로 바꾸기, 페이지, 멱등 키 | addyosmani/agent-skills `api-and-interface-design` |
| `references/domains/interfaces.md` | 깊은 모듈, 지우기 시험, 교체 지점, 의존성 네 가지 | mattpocock/skills `codebase-design` |
| `references/domains/observability.md` | 질문 먼저, 구조화 로그, 지표, 추적, 증상 경보 | addyosmani/agent-skills `observability-and-instrumentation` |
| `references/domains/migration.md` | 없애기 전의 질문, 권고와 강제, 옮기는 방식, 확장과 축소 | addyosmani/agent-skills `deprecation-and-migration` |
| `references/debugging.md`, `stages/4-verify.md`의 두 번 실패 | 증거로만 고치기, 재현, 기록에서 가설 얻기, 산출물 해부, 상태의 정당성, 전제 공격, 반복되는 실수를 구조로 막기 | backnotprop/pstack `poteto-mode`의 디버깅 플레이북과 원칙, `correct`, `why` |
| `stages/6-ship.md` | PR 본문의 요약, 증거, 병합 위험 구성. 에이전트가 읽는 기록 쓰기 | mattpocock/skills `pr`, `writing-for-agents` |

## mattpocock/skills

https://github.com/mattpocock/skills

```text
MIT License

Copyright (c) 2026 Matt Pocock

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## addyosmani/agent-skills

https://github.com/addyosmani/agent-skills

```text
MIT License

Copyright (c) 2025 Addy Osmani

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## backnotprop/pstack

https://github.com/backnotprop/pstack

```text
MIT License

Copyright (c) 2026 Lauren Tan

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
