#!/usr/bin/env python3
"""loop.py의 규칙을 가짜 CLI로 확인한다. 모델은 부르지 않는다.   python3 tests/loop_test.py"""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

LOOP = Path(__file__).resolve().parent.parent / "skills/orca-dev/loop.py"

# 이미 다른 샌드박스 안이면 loop.py는 확인 명령을 돌리지 않는다. 그때는 가두지 않는 가짜로 나머지 규칙을 확인한다.
NESTED = sys.platform == "darwin" and subprocess.run(["sandbox-exec", "-p", "(version 1)(allow default)(deny network*)", "/usr/bin/true"], capture_output=True).returncode != 0

# claude, codex, agy, orca를 흉내 낸다. 부를 때마다 받은 것을 calls에 적고, answers의 다음 답을 그 CLI의 형식으로 낸다.
FAKE = f"""#!{sys.executable}
import json, os, subprocess, sys
name, home = os.path.basename(sys.argv[0]), os.environ["FAKE"]
if name == "orca":
    memo = os.path.join(home, "memo")
    if sys.argv[2] == "set": open(memo, "w").write(sys.argv[sys.argv.index("--comment") + 1])
    print(json.dumps({{"result": {{"worktree": {{"comment": open(memo).read() if os.path.exists(memo) else ""}}}}}})); sys.exit()
prompt = sys.argv[-1] if name == "agy" else sys.stdin.read()
number = len(os.listdir(os.path.join(home, "calls")))
json.dump({{"cli": name, "argv": sys.argv[1:], "prompt": prompt}}, open(os.path.join(home, "calls", f"{{number:02d}}"), "w"))
drafts = prompt.split("확인 스크립트를 쓸 폴더: ")[-1].split("\\n")[0]
turn = json.loads(json.dumps(json.load(open(os.path.join(home, "answers")))[number]).replace("DRAFTS", drafts))
subprocess.run(turn.get("do", ""), shell=True, check=True)
answer, use = turn.get("answer"), {{"input_tokens": 1000, "output_tokens": 500}}
if name == "claude": print(json.dumps({{"structured_output": answer, "result": turn.get("why"), "usage": use}}))
if name == "agy": print(json.dumps({{"status": "SUCCESS", "structured_output": answer, "denied_actions": turn.get("why"), "usage": use}}))
if name == "codex":
    if answer: open(sys.argv[sys.argv.index("-o") + 1], "w").write(json.dumps(answer))
    print(json.dumps({{"type": "turn.completed", "usage": use}} if answer else {{"type": "error", "message": turn.get("why")}}))
sys.exit(turn.get("exit", 0))
"""


def task(title, check, tier="light", do="만든다"):
    return {"title": title, "tier": tier, "files": [], "do": do, "check": check}


def plan(*tasks, suite="", questions=(), outdated=()):
    return {"answer": {"questions": list(questions), "decisions": ["계획이 정한 것"], "suite": suite, "tasks": list(tasks), "later": [], "outdated": list(outdated)}}


def built(do, message="feat: x", blocked="", summary="바꿈"):
    return {"do": do, "answer": {"summary": summary, "commit_message": message, "decisions": ["구현이 정한 것"], "blocked": blocked}}


def fixed(do, *declined, message="fix: x"):
    return {"do": do, "answer": {"fixed": ["고침"], "declined": [{"title": t, "reason": "재현되지 않음"} for t in declined], "commit_message": message, "blocked": ""}}


def reviewed(*bugs, do=""):
    finding = lambda title: dict.fromkeys(("where", "why", "repro", "output", "smallest_fix"), "-") | {"title": title}
    return {"do": do, "answer": {"must_fix": [finding(b) for b in bugs], "tell_user": ["드문 것"], "checked": [], "not_checked": []}}


class Loop(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        for folder in ("bin", "calls", "repo", "config/orca-dev"):
            (self.home / folder).mkdir(parents=True)
        for cli in ("claude", "codex", "agy", "orca"):
            (self.home / "bin" / cli).write_text(FAKE)
            (self.home / "bin" / cli).chmod(0o755)
        if NESTED:
            self.script("bin/sandbox-exec", 'shift 2; exec "$@"')
        self.repo = self.home / "repo"
        self.env = {"PATH": f"{self.home}/bin:/usr/bin:/bin:/usr/sbin", "HOME": str(self.home), "FAKE": str(self.home),
                    "XDG_CONFIG_HOME": f"{self.home}/config", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.invalid")
        self.put("code.txt", "base\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.said = "합계를 보여 줘"

    def put(self, name, text):
        (self.repo / name).write_text(text)

    def script(self, name, text):
        file = self.home / name
        file.write_text(f"#!/bin/sh\n{text}\n")
        file.chmod(0o755)

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def answers(self, *turns):
        """지금부터 부를 세션들의 답. 이미 부른 것 뒤에 이어진다."""
        file = self.home / "answers"
        before = json.loads(file.read_text()) if file.exists() else []
        file.write_text(json.dumps(before[:len(self.calls())] + list(turns)))

    def calls(self):
        return [json.loads(f.read_text()) for f in sorted((self.home / "calls").iterdir())]

    def loop(self, *args, code=0, **env):
        said = self.said if args[0] in ("start", "review") else ""
        done = subprocess.run([LOOP, *args], cwd=self.repo, env={**self.env, **env}, input=said, capture_output=True, text=True)
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def start(self, *turns, code=0):
        self.answers(*turns)
        return self.loop("start", "monthly", code=code)

    def log(self):
        return self.git("log", "--reverse", "--format=%s", "main..HEAD").splitlines()

    # ── 정상 흐름 ──

    def test_whole_run(self):
        self.put("note.txt", "사용자의 메모")
        out = self.start(plan(task("하나", "grep -q one code.txt"), task("둘", "test -f new.txt", "heavy"), suite="test -f code.txt"),
                         built("echo one >> code.txt", "feat: one"), built("echo two > new.txt", "feat: two"), reviewed())
        self.assertIn("1. 하나 [light]", out)
        self.assertIn("계획이 정한 것", out)
        self.assertEqual(self.git("branch", "--show-current"), "main")
        out = self.loop("run")
        self.assertEqual(self.git("branch", "--show-current"), "monthly")  # 기본 브랜치에는 커밋하지 않는다
        self.assertEqual(self.log(), ["feat: one", "feat: two"])
        self.assertEqual(self.git("status", "--porcelain"), "?? note.txt")  # 새 파일은 커밋하고 사용자의 파일은 그대로 둔다
        self.assertEqual([c["cli"] for c in self.calls()], ["claude", "claude", "claude", "codex"])
        self.assertEqual([c["argv"][1] for c in self.calls()[:3]], ["opus", "haiku", "opus"])
        for text in ("하나 [claude haiku]: 바꿈", "계획이 정한 것", "구현이 정한 것", "드문 것", "계획 2K, 작업 3K, 리뷰 2K"):
            self.assertIn(text, out)
        self.assertEqual(self.loop("run").count("feat"), 0)  # 끝난 일은 다시 하지 않는다
        self.assertEqual(len(self.calls()), 4)

    def test_each_session_gets_only_its_part(self):
        self.start(plan(task("하나", "grep -q one code.txt", do="첫째 지시"), task("둘", "grep -q two code.txt", do="둘째 지시")),
                   built("echo one >> code.txt", "feat: 비밀 설명", summary="비밀 요약"), built("echo two >> code.txt"), reviewed())
        self.loop("run")
        first, second, review = (c["prompt"] for c in self.calls()[1:])
        self.assertTrue("첫째 지시" in first and "둘째 지시" not in first and "둘째 지시" in second and "첫째 지시" not in second)
        self.assertIn("다른 세션이 맡는 작업:\n- 둘\n\n", first)
        for hidden in ("비밀", "지시", "정한 것"):
            self.assertNotIn(hidden, review.split("## 사용자의 요청")[1])
        for given in ("합계를 보여 줘", "+one", "통과:\n```bash\ngrep -q two code.txt"):
            self.assertIn(given, review)

    def test_small_job_skips_planner(self):
        self.answers(built("echo one >> code.txt"), reviewed())
        out = self.loop("start", "monthly", "--check", "echo 아직 없음; grep -q one code.txt")
        self.assertIn("이렇게 실패한다", out)
        self.assertIn("아직 없음", out)  # 명령이 틀려서 실패한 것인지 세션을 띄우기 전에 안다
        self.loop("run")
        self.assertEqual([c["cli"] for c in self.calls()], ["claude", "codex"])

    def test_small_job_keeps_its_check_script(self):
        script = self.home / "check.sh"
        script.write_text("echo ok: 원래 있던 것\n")
        self.assertIn("판정에 쓸 수 없다", self.loop("start", "monthly", "--check", f"bash {script}", code=1))
        script.write_text("grep -q one code.txt\n")
        self.answers(built("echo one >> code.txt"), reviewed())
        self.loop("start", "monthly", "--check", f"bash {script}")
        script.unlink()  # 임시 폴더는 이어 할 때 없을 수 있다
        self.loop("run")
        self.assertIn("```bash\ngrep -q one code.txt", self.calls()[1]["prompt"])

    def test_small_job_can_be_judged_by_a_python_script(self):
        file = self.home / "check.py"
        for form in ("{}", "python3 {}"):
            with self.subTest(form):
                word = f"w{len(self.calls())}"
                file.write_text(f'"""{word}이 있는지 본다"""\nimport sys\nsys.exit("{word}" not in open("code.txt").read())\n')
                self.answers(built(f"echo {word} >> code.txt"), reviewed())
                self.assertNotIn("command not found", self.loop("start", "monthly", "--check", form.format(file)))
                file.unlink()  # 대화가 임시 파일을 지워도 판정은 그대로다
                self.assertIn("- 통과: monthly", self.loop("run"))

    def test_check_script_runs_with_the_given_runner_and_is_kept_when_quoted(self):
        python, shell = 'assert "{0}" in open("code.txt").read()\n', "[[ $(cat code.txt) == *{0}* ]]\n"
        for number, (name, form, text) in enumerate((("tmp.abc", "python3 {}", python), ("odd.py", "bash {}", shell),
                                                     ("my check.py", 'python3 "{}"', python), ("my check.sh", "'{}'", shell))):
            with self.subTest(form.format(name)):
                file = self.home / name
                file.write_text(text.format(f"w{number}"))
                self.answers(built(f"echo w{number} >> code.txt"), reviewed())
                self.loop("start", "monthly", "--check", form.format(file))
                file.unlink()
                self.assertIn("- 통과: monthly", self.loop("run"))
                self.assertIn(f"w{number}", self.calls()[-2]["prompt"])

    def test_shell_command_with_an_open_quote_is_left_as_it_is(self):
        self.assertIn("이렇게 실패한다", self.loop("start", "monthly", "--check", "cat <<E; false\ndon't\nE"))

    def test_wrong_check_can_be_replaced_after_the_work_is_done(self):
        self.answers(built("echo one >> code.txt", blocked="그런 명령이 없다"), built("", blocked="그런 명령이 없다"))
        self.loop("start", "monthly", "--check", "no-such-command")
        self.assertIn("확인 명령이 틀렸으면", self.loop("run", code=1))
        self.answers(built(""), reviewed())
        self.loop("start", "monthly", "--check", "grep -q one code.txt")
        self.loop("run")
        self.assertEqual(self.log(), ["feat: x"])

    def test_sandboxed_chat_is_told_what_to_do(self):
        (self.repo / ".git").chmod(0o555)
        self.addCleanup((self.repo / ".git").chmod, 0o755)
        self.assertIn("샌드박스 밖에서", self.loop("start", "monthly", code=1))

    # ── 확인 명령이 판정한다 ──

    def test_light_failure_goes_to_heavy(self):
        self.start(plan(task("하나", "echo 아직; grep -q one code.txt")), built("echo wrong >> code.txt"), built("echo one >> code.txt"), reviewed())
        self.assertIn("하나 [claude opus]", self.loop("run"))
        self.assertEqual([c["argv"][1] for c in self.calls()[1:3]], ["haiku", "opus"])
        self.assertIn("출력:\n```text\n아직", self.calls()[2]["prompt"])
        self.assertEqual(len(self.log()), 1)

    def test_two_failures_stop_without_commit(self):
        self.start(plan(task("하나", "grep -q one code.txt")), built("echo a >> code.txt"), built("echo b >> code.txt"))
        self.assertIn("통과하지 못했다", self.loop("run", code=1))
        self.assertEqual((self.log(), self.git("status", "--porcelain")), ([], "M code.txt"))
        self.answers(built("echo one >> code.txt"), reviewed())
        self.loop("run")  # 앞의 변경을 되돌리지 않고 이어서 한다
        self.assertIn("앞 세션의 변경이 남아 있다", self.calls()[3]["prompt"])
        self.assertIn("a\nb\none", (self.repo / "code.txt").read_text())

    def test_check_script_is_the_one_the_planner_tried(self):
        self.start({**plan(task("하나", "DRAFTS/1.sh")), "do": "printf 'grep -q one code.txt\\necho ok: 합계가 나온다' > DRAFTS/1.sh"},
                   built("echo one >> code.txt"), reviewed())
        self.assertIn("- 통과: 하나\n  ok: 합계가 나온다", self.loop("run"))  # 명령이 출력한 증거를 그대로 보인다
        for call in self.calls()[1:]:
            self.assertRegex(call["prompt"], r"`bash -e /\S+/check-1-1.sh`\n```bash\ngrep -q one code.txt\necho ok")

    def test_check_that_already_passes_is_flagged(self):
        self.start(plan(task("하나", "true")), built("echo one >> code.txt"), reviewed())
        self.assertIn("구현 전에도 통과하던 명령", self.loop("run"))
        self.assertIn("새 동작의 증거가 되지 못하니", self.calls()[1]["prompt"])
        self.assertIn("구현 전에도 통과하던 명령", self.calls()[2]["prompt"])

    def test_broken_suite_stops_before_building(self):
        self.start(plan(task("하나", "grep -q one code.txt"), suite="echo 모듈 없음; false"))
        self.assertIn("모듈 없음", self.loop("run", code=1))
        self.assertEqual(len(self.calls()), 1)

    def test_commit_hook_refusal_is_a_failure(self):
        hook = self.repo / ".git/hooks/commit-msg"
        hook.write_text("#!/bin/sh\ngrep -q '^feat' \"$1\" || { echo 형식이 틀림; exit 1; }\n")
        hook.chmod(0o755)
        self.start(plan(task("하나", "grep -q one code.txt")), built("echo one >> code.txt", "bad"), built("", "feat: good"), reviewed())
        self.loop("run")
        self.assertIn("형식이 틀림", self.calls()[2]["prompt"])
        self.assertEqual(self.log(), ["feat: good"])

    def test_formatting_hook_costs_no_extra_session(self):
        self.script("repo/.git/hooks/pre-commit", "grep -q 정리됨 code.txt || { echo 정리됨 >> code.txt; exit 1; }")
        self.script("repo/.git/hooks/post-commit", "echo 훅이 남긴 것 >> code.txt")
        self.start(plan(task("하나", "grep -q one code.txt")), built("echo one >> code.txt"), reviewed())
        self.loop("run")  # 훅이 남긴 변경을 리뷰어가 바꾼 것으로 보지도 않는다
        self.assertEqual(self.git("show", "HEAD:code.txt"), "base\none\n정리됨")

    def test_formatting_hook_that_stages_its_changes_costs_no_extra_session(self):
        self.script("repo/.git/hooks/pre-commit", "grep -q 정리됨 code.txt || { echo 정리됨 >> code.txt; git add code.txt; exit 1; }")
        self.start(plan(task("하나", "grep -q one code.txt")), built("echo one >> code.txt"), reviewed())
        self.loop("run")
        self.assertEqual(self.git("show", "HEAD:code.txt"), "base\none\n정리됨")

    def test_formatting_hook_that_breaks_the_check_is_not_committed(self):
        self.script("repo/.git/hooks/pre-commit", "grep -qx one code.txt && { sed 's/^one$/  one/' code.txt > tmp && mv tmp code.txt; echo 정리함; exit 1; }; exit 0")
        self.start(plan(task("하나", "grep -qx one code.txt")), built("echo one >> code.txt"), built(""))
        self.assertIn("통과하지 못했다", self.loop("run", code=1))
        self.assertIn("커밋 훅이 거절했다:\n```text\n정리함", self.calls()[2]["prompt"])
        self.assertEqual(self.log(), [])

    def test_silent_hook_refusal_is_a_failure(self):
        self.script("repo/.git/hooks/pre-commit", "exit 1")
        self.start(plan(task("하나", "grep -q one code.txt")), built("echo one >> code.txt"), built(""))
        self.assertIn("종료 코드 1", self.loop("run", code=1))
        self.assertIn("· 1. 하나", self.loop("status"))

    def test_later_task_that_breaks_an_earlier_one_is_not_committed(self):
        self.start(plan(task("하나", "grep -q one code.txt"), task("둘", "grep -q two code.txt")),
                   built("echo one > code.txt", "feat: one"), built("echo two > code.txt"), built("echo one >> code.txt", "feat: two"), reviewed())
        self.assertIn("- 통과: 하나\n- 통과: 둘", self.loop("run"))
        self.assertIn("grep -q one code.txt", self.calls()[3]["prompt"])
        self.assertEqual(self.log(), ["feat: one", "feat: two"])

    def test_checks_of_finished_tasks_survive_replanning(self):
        self.start(plan(task("하나", "grep -q one code.txt"), task("둘", "grep -q two code.txt", "heavy")), built("echo one >> code.txt"), built("", blocked="무엇?"))
        self.loop("run", code=1)
        self.start(plan(task("둘", "grep -q two code.txt")), built("echo two > code.txt"), built("echo one >> code.txt"), reviewed())
        self.assertIn("- 통과: 하나\n- 통과: 둘", self.loop("run"))
        self.assertIn("grep -q one code.txt", self.calls()[-1]["prompt"])

    def retired(self, *more):
        """CSV를 만든 뒤, 그 확인을 빼고 JSON으로 바꾸는 계획까지 세운 일."""
        self.start(plan(task("CSV", "grep -q CSV code.txt"), task("제목", "test -f title"), task("메뉴", "false", "heavy")),
                   built("echo CSV > code.txt"), built("touch title"), built("", blocked="무엇?"))
        self.loop("run", code=1)
        self.said = "CSV 대신 JSON으로, 메뉴는 빼"
        self.start(plan(task("JSON", "grep -q JSON code.txt"), *more, outdated=["작업 1-1"]))

    def test_replanning_can_retire_a_check_the_new_request_contradicts(self):
        self.retired()
        self.assertRegex(self.calls()[-1]["prompt"], r"작업 1-1: CSV \(\w+\)\n  확인: `grep -q CSV code.txt`")
        self.answers(built("echo JSON > code.txt; rm title"), built("touch title"), reviewed())
        self.assertIn("- 통과: 제목\n- 통과: JSON", self.loop("run"))  # 어긋나지 않는 확인은 계속 판정한다
        self.assertNotIn("grep -q CSV", self.calls()[-1]["prompt"])

    def test_retired_check_returns_when_the_user_changes_back(self):
        self.retired()
        self.said = "CSV 그대로 유지하고 메뉴만 추가"
        self.start(plan(task("메뉴", "test -f menu")), built("touch menu; echo other > code.txt"), built("echo CSV > code.txt"), reviewed())
        self.assertIn("- 통과: CSV\n- 통과: 제목\n- 통과: 메뉴", self.loop("run"))

    def test_small_job_leaves_a_retired_check_out(self):
        self.retired(task("색", "false", "heavy"))
        self.answers(built("echo JSON > code.txt"), built("", blocked="무엇?"))
        self.loop("run", code=1)
        self.answers(built("touch menu"), reviewed())
        self.said = "메뉴도 추가"
        self.loop("start", "monthly", "--check", "test -f menu")
        self.assertIn("- 통과: 제목\n- 통과: JSON\n- 통과: monthly", self.loop("run"))

    def test_small_job_keeps_the_suite_and_decisions_of_the_plan(self):
        self.start(plan(task("하나", "grep -q one code.txt"), task("둘", "false", "heavy"), suite="grep -q base code.txt"),
                   built("echo one >> code.txt"), built("", blocked="무엇?"))
        self.loop("run", code=1)
        self.said = "둘 대신 개수를 보여 줘"
        self.answers(built("printf 'one\\ncount\\n' > code.txt"), built("echo base >> code.txt"), reviewed("버그"), fixed("echo fix >> code.txt"), reviewed())
        self.assertIn("계획이 정한 것", self.loop("start", "monthly", "--check", "grep -q count code.txt"))
        self.assertIn("- 통과: 저장소의 검사 `grep -q base code.txt`", self.loop("run"))
        self.assertIn("grep -q base code.txt", self.calls()[4]["prompt"])  # 전체 검사를 깬 것은 커밋하지 않고 다시 맡긴다
        self.assertIn("계획이 정한 것", self.calls()[6]["prompt"])

    def test_repository_path_with_a_space(self):
        self.repo = self.repo.rename(self.home / "my project")
        self.start({**plan(task("하나", "DRAFTS/1.sh")), "do": "echo grep -q one code.txt > DRAFTS/1.sh"}, built("echo one >> code.txt"), reviewed())
        self.assertIn("- 통과: 하나", self.loop("run"))

    @unittest.skipIf(sys.platform != "darwin", "macOS가 아니다")
    def test_check_does_not_run_without_a_wall(self):
        self.script("bin/sandbox-exec", "echo 만들 수 없음 >&2; exit 71")
        self.assertIn("만들 수 없음", self.loop("start", "monthly", "--check", "touch probe; false", code=1))
        self.assertFalse((self.repo / "probe").exists())

    @unittest.skipIf(sys.platform != "darwin" or NESTED, "macOS가 아니거나 이미 다른 샌드박스 안이다")
    def test_checks_run_behind_a_wall(self):
        outside = Path.home() / ".orca-dev-wall-test"  # 임시 폴더 안의 가짜 홈은 원래 쓸 수 있다
        self.addCleanup(outside.unlink, missing_ok=True)
        escapes = (f"touch {outside}", "git commit -q --allow-empty -m x", "curl -s -m 3 https://example.com")
        check = "; ".join(["grep -q one code.txt", "rm $(mktemp)", *(f"if {e}; then exit 1; fi" for e in escapes)])
        self.start(plan(task("하나", check)), built("echo one >> code.txt"), reviewed())
        self.loop("run")

    # ── 끝나지 못한 세션은 성공이 아니다 ──

    def test_quota_moves_to_next_line_not_next_tier(self):
        self.start(plan(task("하나", "grep -q one code.txt")), {"why": "usage limit reached", "exit": 1}, built("echo one >> code.txt"), reviewed())
        self.assertIn("하나 [codex]", self.loop("run"))
        self.assertIn("low", self.calls()[2]["argv"])  # heavy가 아니라 light의 다음 줄이다
        self.assertEqual(self.calls()[3]["cli"], "claude")  # 구현이 codex로 넘어갔으니 리뷰는 codex가 아니다

    def test_fix_is_not_rechecked_by_the_cli_that_wrote_it(self):
        (self.home / "bin/agy").unlink()
        self.start(plan(task("하나", "grep -qx one code.txt")), built("echo one >> code.txt"), reviewed("버그"),
                   {"why": "usage limit reached", "exit": 1}, fixed("echo fix >> code.txt"), reviewed())
        self.loop("run")
        self.assertEqual([c["cli"] for c in self.calls()], ["claude", "claude", "codex", "claude", "codex", "claude"])

    def test_light_that_cannot_answer_hands_over_to_heavy(self):
        (self.home / "config/orca-dev/models").write_text("plan claude opus\nheavy claude opus\nlight claude haiku\nreview codex\n")
        self.start(plan(task("하나", "grep -q one code.txt")), {"do": "echo one >> code.txt; touch new.txt", "why": "답의 형식이 틀림"}, built(""), reviewed())
        self.assertIn("하나 [claude opus]", self.loop("run"))
        self.assertNotIn("앞 세션의 변경", self.calls()[1]["prompt"])
        self.assertIn("앞 세션의 변경이 남아 있다", self.calls()[2]["prompt"])  # 해 둔 것을 버리지 않는다
        self.assertRegex(self.loop("status"), r"haiku\) 2K 토큰, 0초, 끝내지 못함")

    def test_exit_zero_without_answer_is_a_failure(self):
        (self.home / "config/orca-dev/models").write_text("plan agy\nheavy agy g x\nlight agy\nreview claude\n")
        self.start(plan(task("하나", "grep -q one code.txt", "heavy")), {"why": [{"action": "write_file"}]})
        self.assertIn("write_file", self.loop("run", code=1))
        self.assertEqual(self.log(), [])
        self.answers(built("echo one >> code.txt"), {"why": "Prompt is too long"})
        self.assertIn("Prompt is too long", self.loop("run", code=1))
        self.answers(reviewed())
        self.assertIn("리뷰", self.loop("run"))
        self.assertEqual(self.log(), ["feat: x"])

    def test_unknown_model_line_is_refused(self):
        (self.home / "config/orca-dev/models").write_text("planner claude\n")
        self.assertIn("모르는 줄", self.loop("models", code=1))

    def test_default_models_work_with_any_single_cli(self):
        for cli in ("claude", "codex", "agy"):
            (self.home / "bin" / cli).rename(self.home / cli)
        for cli in ("claude", "codex", "agy"):
            (self.home / cli).rename(self.home / "bin" / cli)
            self.assertEqual(self.loop("models").count(f" {cli} "), 4)
            (self.home / "bin" / cli).rename(self.home / cli)

    # ── 사용자에게 묻기 ──

    def test_question_waits_for_the_user(self):
        ask = {"question": "빈 달도 보일까?", "recommended": "안 보인다"}
        out = self.start(plan(task("하나", "grep -q one code.txt"), questions=[ask]))
        for shown in (out, self.loop("status")):  # 새 대화에서 이어도 계획과 물을 것을 다 본다
            for text in ("하나 [light]", "계획이 정한 것", "추천: 안 보인다"):
                self.assertIn(text, shown)
        self.assertIn("빈 달도 보일까?", self.loop("run", code=1))
        self.answers(built("echo one >> code.txt"), reviewed())
        self.loop("run", "--agreed")  # 추천대로면 다시 계획하지 않는다
        self.assertIn("빈 달도 보일까? → 안 보인다", self.calls()[-1]["prompt"])

    def test_blocked_light_asks_heavy_then_user(self):
        self.start(plan(task("하나", "grep -q one code.txt")), built("", blocked="둘 중 무엇?"), built("echo half >> code.txt", blocked="사용자가 정해야 함"))
        self.assertIn("사용자가 정해야 함", self.loop("run", code=1))
        self.assertIn("둘 중 무엇?", self.calls()[2]["prompt"])
        self.said = "왼쪽 것으로 해"
        self.start(plan(task("하나", "grep -q one code.txt")), built("echo one >> code.txt"), reviewed())
        first, again = self.calls()[0]["prompt"], self.calls()[-1]["prompt"]
        self.assertRegex(again, "합계를 보여 줘\n\n## 사용자가 뒤에 한 말.*\n\n왼쪽 것으로 해")  # 답만 넘기면 요청에 이어 적는다
        self.assertEqual(["사용자가 이미 본 계획" in p for p in (first, again)], [False, True])
        self.loop("run")
        self.assertIn("왼쪽 것으로 해", self.calls()[-1]["prompt"])  # 리뷰어도 나중에 정한 것을 안다

    def test_agreed_answer_survives_replanning(self):
        self.start(plan(task("하나", "grep -q one code.txt", "heavy"), questions=[{"question": "빈 달?", "recommended": "안 보인다"}]), built("", blocked="모르겠다"))
        self.assertIn("`start monthly`", self.loop("run", "--agreed", code=1))
        self.said = ""  # 할 말 없이 다시 계획해도 요청은 그대로다
        self.start(plan(task("하나", "grep -q one code.txt")))
        self.assertIn("빈 달? → 안 보인다", self.calls()[-1]["prompt"])

    # ── 리뷰 ──

    def test_review_fix_recheck_ends(self):
        self.start(plan(task("하나", "grep -q one code.txt")), built("echo one >> code.txt"), reviewed("틀린 합계", "빈 파일"),
                   fixed("echo two >> code.txt", "빈 파일"), reviewed("남은 문제"), fixed("echo three >> code.txt", message="fix: last"))
        out = self.loop("run")
        recheck = self.calls()[4]["prompt"]
        for text in ("이번은 재확인이다", "틀린 합계", "재현되지 않음", "+two"):
            self.assertIn(text, recheck)
        self.assertNotIn("+one", recheck)  # 고친 부분만 본다
        self.assertEqual(self.calls()[3]["argv"][1], "opus")
        for text in ("계획이 정한 것", "구현이 정한 것"):  # 고치는 쪽은 사용자가 본 결정을 모르고 뒤집지 않는다. 리뷰어는 모른 채 본다
            self.assertEqual([text in self.calls()[n]["prompt"] for n in (2, 3, 4)], [False, True, False])
        self.assertRegex(out, r"리뷰어가 보지 않은 커밋\n\n- \w+ fix: last")
        self.assertIn("빈 파일: 재현되지 않음", out)
        self.assertEqual(len(self.calls()), 6)

    def test_all_declined_is_still_rechecked(self):
        self.start(plan(task("하나", "grep -q one code.txt")), built("echo one >> code.txt"), reviewed("헛것"), fixed("", "헛것", message=""), reviewed())
        self.assertNotIn("리뷰어가 보지 않은 커밋", self.loop("run"))
        self.assertEqual(self.log(), ["feat: x"])

    def test_change_after_the_review_is_reviewed_too(self):
        self.start(plan(task("하나", "grep -q one code.txt")), built("echo one >> code.txt"), reviewed("버그"), {"answer": {**fixed("")["answer"], "blocked": "무엇?"}})
        self.loop("run", code=1)
        self.said = "둘도 더해"
        self.start(plan(task("둘", "grep -q two code.txt")), built("echo two >> code.txt"), reviewed())
        self.loop("run")
        self.assertRegex(self.calls()[-1]["prompt"], r"\+one\n\+two")
        self.assertNotIn("이번은 재확인이다", self.calls()[-1]["prompt"])

    def test_unfinished_change_without_a_task_stops_before_the_review(self):
        blocked = {"blocked": "무엇?"}
        stopped = {"작업": [built("echo partial >> code.txt; touch part.txt", **blocked)],
                   "수정": [built("echo two >> code.txt"), reviewed("버그"), {"do": "echo partial >> code.txt", "answer": {**fixed("")["answer"], **blocked}}]}
        for step, turns in stopped.items():
            with self.subTest(step):
                self.said = f"{step}까지"
                self.start(plan(task("하나", "grep -q one code.txt"), task("둘", "grep -q two code.txt", "heavy")), built("echo one >> code.txt"), *turns)
                self.loop("run", code=1)
                self.said = "하나만 남겨"
                self.start(plan(), reviewed())
                self.assertEqual(["하다 만 변경" in self.calls()[n]["prompt"] for n in (0, -1)], [False, True])
                before = len(self.calls())
                out = self.loop("run", code=1)
                self.assertIn("끝내지 못한 변경", out)
                self.assertIn("`start monthly`", out)
                self.assertEqual(len(self.calls()), before)
                self.assertIn("partial", (self.repo / "code.txt").read_text())  # 임의로 버리지 않는다
                self.said = "남은 변경은 되돌려"
                self.start(plan(task("되돌리기", "! grep -q partial code.txt")), built("git checkout -q code.txt; rm -f part.txt"), reviewed())
                self.assertIn("끝남", self.loop("run"))
                self.assertEqual(self.git("status", "--porcelain"), "")
                self.git("switch", "-q", "main")
                self.git("branch", "-qD", "monthly")

    def test_calling_off_the_only_work_finishes_without_a_review(self):
        undo = plan(task("취소", "! grep -q partial code.txt && test ! -e part.txt"), suite="grep -q base code.txt")
        turns = {"echo partial >> code.txt": (undo, built("git checkout -q code.txt")), "touch part.txt": (undo, built("rm part.txt")),
                 "": (plan(suite="grep -q base code.txt"),)}  # 만든 것 없이 멈췄으면 되돌릴 것도 없다
        for made, after in turns.items():
            with self.subTest(made):
                self.said = f"하나를 만들어 {made}"
                self.start(plan(task("하나", "grep -q one code.txt", "heavy")), built(made, blocked="무엇?"))
                self.loop("run", code=1)
                self.said = "하나는 빼 줘"
                self.start(*after)
                out = self.loop("run")
                for text in ("커밋 0개", "바뀐 것이 없어", "- 통과: 저장소의 검사"):
                    self.assertIn(text, out)
                self.assertIn("끝났다", self.loop("status"))
                self.assertIn("# monthly: 끝남", self.loop("run"))
                self.assertEqual((self.log(), self.git("status", "--porcelain")), ([], ""))

    def test_calling_off_the_only_work_does_not_finish_while_a_check_fails(self):
        self.start(plan(task("하나", "grep -q one code.txt", "heavy")), built("", blocked="무엇?"))
        self.loop("run", code=1)
        self.said = "하나는 빼 줘"
        self.start(plan(suite="cat code.txt; test -f ../ready"))
        for _ in range(2):
            out = self.loop("run", code=1)
            for text in ("test -f ../ready", "base", "plan.json"):
                self.assertIn(text, out)
            self.assertIn("멈춰 있다", self.loop("status"))
        (self.home / "ready").touch()
        self.assertIn("- 통과: 저장소의 검사", self.loop("run"))

    def test_work_that_changes_nothing_stops(self):
        self.start(plan(task("하나", "true")), built(""))
        self.assertIn("바뀐 것이 없다", self.loop("run", code=1))

    def test_review_that_touches_code_is_thrown_away(self):
        self.start(plan(task("하나", "grep -q one code.txt")), built("echo one >> code.txt"), reviewed(do="echo x >> code.txt"))
        self.assertIn("리뷰어가 작업 폴더를 바꿨다", self.loop("run", code=1))
        self.assertIn("커밋하지 않은 변경", self.loop("run", code=1))
        self.git("checkout", "-q", "code.txt")
        self.answers(reviewed())
        self.loop("run")

    def test_review_of_existing_commits(self):
        self.git("switch", "-qc", "work")
        self.put("code.txt", "one\n")
        self.git("commit", "-qam", "feat: mine")
        self.loop("start", "monthly", "--check", "true", code=1)  # 같은 이름의 계획이 실패했어도 리뷰는 된다
        self.answers(reviewed("버그"), fixed("echo two >> code.txt"), reviewed())
        self.put("code.txt", "고치던 것")
        self.loop("review", "monthly", "--check", "test -f code.txt", code=1)
        self.git("checkout", "-q", "code.txt")
        self.assertIn("버그", self.loop("run"))  # 시작하다 막혀도 기준을 잃지 않는다
        self.assertIn("+one", self.calls()[0]["prompt"])
        self.assertEqual(self.log(), ["feat: mine", "fix: x"])

    def test_failing_check_is_never_reported_as_passed(self):
        self.git("switch", "-qc", "work")
        self.put("code.txt", "one\n")
        self.git("commit", "-qam", "feat: mine")
        self.answers(reviewed(), reviewed())
        for _ in range(2):  # 같은 요청으로 다시 리뷰하면 처음부터 새로 한다
            self.assertIn("- 실패: 저장소의 검사 `false`", self.loop("review", "monthly", "--check", "false"))
        self.assertIn("실패:\n```bash\nfalse", self.calls()[1]["prompt"])

    # ── 이어하기 ──

    def test_killed_run_takes_its_session_along_and_resumes(self):
        self.start(plan(task("하나", "grep -q one code.txt"), task("둘", "grep -q two code.txt")),
                   built("echo one >> code.txt"), built("echo half >> code.txt; sleep 30; echo late >> code.txt"))
        loop = subprocess.Popen([LOOP, "run"], cwd=self.repo, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        until = time.time() + 20
        while "half" not in (self.repo / "code.txt").read_text() and time.time() < until:
            time.sleep(0.05)
        self.assertIn("돌고 있다", self.loop("status"))
        self.assertIn("이미 돌고 있다", self.loop("run", code=1))
        loop.send_signal(signal.SIGTERM)
        loop.wait(10)
        self.assertEqual(subprocess.run(["pgrep", "-f", f"{self.home}/bin/claude"], capture_output=True).returncode, 1)
        self.assertRegex(self.loop("status"), r"멈춰 있다[\s\S]*✓ 1. 하나[\s\S]*· 2. 둘")
        self.answers(built("echo two >> code.txt"), reviewed())
        self.loop("run")
        self.assertEqual((self.repo / "code.txt").read_text(), "base\none\nhalf\ntwo\n")
        self.assertEqual(len(self.log()), 2)

    def test_next_request_starts_from_here(self):
        self.start(plan(task("하나", "grep -q one code.txt")), built("echo one >> code.txt"), reviewed())
        self.loop("run")
        self.said = ""
        self.assertIn("사용자의 말이 필요하다", self.loop("start", "monthly", code=1))
        self.said = "이제 평균도"
        self.start(plan(task("평균", "grep -q avg code.txt")), built("echo avg >> code.txt"), reviewed())
        self.loop("run")
        self.assertNotIn("+one", self.calls()[-1]["prompt"])
        self.assertNotIn("합계를 보여 줘", self.calls()[-1]["prompt"])
        self.assertIn("+avg", self.calls()[-1]["prompt"])
        self.assertEqual(self.git("branch", "--show-current"), "monthly")

    def test_workspaces_do_not_share_runs(self):
        self.start(plan(task("하나", "grep -q one code.txt")))
        self.git("worktree", "add", "-q", "-b", "other", str(self.home / "other"))
        self.repo = self.home / "other"
        self.assertIn("시작한 일이 없다", self.loop("status", code=1))
        self.start(plan(task("다른 일", "grep -q two code.txt")), built("echo two >> code.txt"), reviewed())
        self.assertIn("다른 일", self.loop("run"))

    def test_repeated_request_is_not_written_twice(self):
        self.start({"why": "한도", "exit": 1}, {"why": "한도", "exit": 1}, {"why": "한도", "exit": 1}, code=1)
        self.assertIn("`start monthly`부터 다시", self.loop("status"))
        self.said += "\n표로"
        self.start(plan(task("하나", "grep -q one code.txt")))
        self.assertEqual(self.calls()[-1]["prompt"].count("합계를 보여 줘"), 1)

    def test_failed_replanning_does_not_run_the_old_plan(self):
        self.start(plan(task("CSV", "grep -q CSV code.txt")))
        self.said = "CSV 대신 JSON으로"
        limit = {"why": "한도", "exit": 1}
        self.assertIn("말 없이 `start monthly`", self.start(limit, limit, limit, code=1))
        self.assertIn("`start monthly`부터 다시", self.loop("status"))
        self.assertIn("`start monthly`부터 다시", self.loop("run", code=1))
        self.put("code.txt", "고치던 것")
        self.said = ""
        self.loop("start", "monthly", code=1)
        self.git("checkout", "-q", "code.txt")
        self.loop("run", code=1)  # 계획 세션을 띄우기 전에 멈춰도 같다
        self.start(plan(task("JSON", "grep -q JSON code.txt")), built("echo JSON >> code.txt"), reviewed())
        self.assertIn("CSV 대신 JSON으로", self.calls()[-1]["prompt"])
        self.assertIn("- 통과: JSON", self.loop("run"))

    def test_request_for_another_workspace_stays_one_argument(self):
        block = next(b for b in (LOOP.parent / "SKILL.md").read_text().split("```bash\n") if "orca worktree create" in b).split("```")[0].replace("\n  ", "\n").strip()
        said = "버튼 이름을 'Save as'로, don't와 $(echo x)와 \"`y`\"는 그대로"
        self.script("bin/orca", 'for last; do :; done; printf "%s" "$last"')
        command = block.replace("<이름>", "n").replace("<에이전트>", "claude").replace("<사용자의 말>", said)
        for shell in filter(os.path.exists, ("/bin/bash", "/bin/zsh")):
            done = subprocess.run([shell, "-c", command], env=self.env, capture_output=True, text=True)
            self.assertEqual(done.stdout, f"/orca-dev {said}", done.stderr)

    def test_start_without_a_request_does_not_wait_forever(self):
        quiet, _ = os.pipe()
        done = subprocess.run([LOOP, "start", "monthly"], cwd=self.repo, env=self.env, stdin=quiet, capture_output=True, text=True, timeout=20)
        self.assertIn("표준 입력으로 넘긴다", done.stderr)
        self.assertFalse((self.repo / ".git/orca-dev").exists())

    def test_own_changes_and_nested_calls_are_refused(self):
        self.put("code.txt", "사용자가 고치던 것")
        self.assertIn("커밋하지 않은 변경", self.loop("start", "monthly", code=1))
        self.assertIn("맡은 단계만", self.loop("status", code=1, ORCA_DEV_LOOP="1"))
        self.assertEqual(self.calls(), [])

    def test_orca_card_shows_progress_but_keeps_user_memo(self):
        self.start(plan(task("하나", "grep -q one code.txt")), built("echo one >> code.txt"), reviewed())
        self.assertEqual((self.home / "memo").read_text(), "orca-dev: 계획 (claude opus)")
        self.put("code.txt", "고치던 것")
        self.loop("run", code=1)
        self.assertEqual((self.home / "memo").read_text(), "orca-dev: 멈춤")
        self.git("checkout", "-q", "code.txt")
        (self.home / "memo").write_text("내 메모")
        self.loop("run")
        self.assertEqual((self.home / "memo").read_text(), "내 메모")


if __name__ == "__main__":
    tests = list(unittest.defaultTestLoader.loadTestsFromTestCase(Loop))
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda test: test.run(), tests))
    for test, result in zip(tests, results):
        print("건너뜀" if result.skipped else "ok  " if result.wasSuccessful() else "FAIL", test.id().split(".")[-1])
        for _, trace in result.failures + result.errors:
            print(trace)
    sys.exit(not all(result.wasSuccessful() for result in results))
