#!/usr/bin/env python3
"""계획, 구현, 검증을 서로의 대화를 모르는 새 세션에 차례로 맡긴다.
전달, 확인 명령 실행, 커밋, 기록은 이 스크립트가 한다.

  loop.py start <이름>                  계획을 세운다. 같은 이름으로 다시 부르면 요청에 이어 적고 다시 세운다
      --check <명령이나 스크립트 파일>  이것으로 판정할 작은 일. 계획 세션 없이 시작한다
  loop.py run                          남은 단계를 끝까지 한다. 끊기면 다시 부른다
  loop.py review <이름> [기준]          이미 커밋한 변경을 리뷰하고 고친다
      --check <명령>                   저장소의 검사 명령
  loop.py status                       어디까지 했는지
  loop.py models                       단계마다 누가 맡는지

start와 review는 사용자의 말을 표준 입력으로 받는다.
"""
import argparse
import fcntl
import json
import os
import re
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path.home()
MODELS = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "orca-dev/models"
SESSION_LIMIT, CHECK_LIMIT = 45 * 60, 15 * 60
INLINE_DIFF = 200_000  # 이보다 큰 변경은 리뷰어가 git으로 직접 본다


def stop(message):
    print(message, file=sys.stderr)
    sys.exit(1)


# ── 세션 ─────────────────────────────────────────────────────────────────

ROLES = ("plan", "heavy", "light", "review")
TEXT = {"type": "string"}


def obj(**fields):
    return {"type": "object", "additionalProperties": False, "required": list(fields), "properties": fields}


def many(item):
    return {"type": "array", "items": item}


TASK = obj(title=TEXT, tier={"type": "string", "enum": ["light", "heavy"]}, files=many(TEXT), do=TEXT, check=TEXT)
PLAN = obj(questions=many(obj(question=TEXT, recommended=TEXT)), decisions=many(TEXT), suite=TEXT, tasks=many(TASK), later=many(TEXT), outdated=many(TEXT))
NO_PLAN = {"questions": [], "decisions": [], "suite": "", "tasks": [], "later": [], "outdated": []}
BUILD = obj(summary=TEXT, commit_message=TEXT, decisions=many(TEXT), blocked=TEXT)
FIX = obj(fixed=many(TEXT), declined=many(obj(title=TEXT, reason=TEXT)), commit_message=TEXT, blocked=TEXT)
FINDING = obj(title=TEXT, where=TEXT, why=TEXT, repro=TEXT, output=TEXT, smallest_fix=TEXT)
REVIEW = obj(must_fix=many(FINDING), tell_user=many(TEXT), checked=many(TEXT), not_checked=many(TEXT))

# CLI마다 하나씩: 세션을 띄우는 명령과, 끝난 세션에서 (답, 새로 읽고 쓴 토큰, 실패 이유)를 꺼내는 법.
# 사용자의 스킬, 플러그인, MCP는 싣지 않는다. 세션 하나의 시작이 Claude 51K → 9K, Codex 27K → 11K 토큰이 된다.


def claude(role, prompt, schema, out):
    tools = {"plan": "Bash,Read,WebSearch,WebFetch", "review": "Bash,Read"}.get(role, "Bash,Read,Edit,Write")
    argv = ["claude", "-p", "--output-format", "json", "--json-schema", json.dumps(schema), "--permission-mode", "auto",
            "--setting-sources", "project", "--strict-mcp-config", "--tools", tools]
    rules = HOME / ".claude/CLAUDE.md"  # project만 읽으면 사용자의 공통 지침이 빠진다. 다른 두 CLI는 스스로 읽는다
    if role != "review" and rules.exists():
        argv += ["--append-system-prompt-file", str(rules)]
    return argv, prompt


def read_claude(stdout, out):
    result = json.loads(stdout)
    result = result[-1] if isinstance(result, list) else result
    use = result.get("usage", {})
    fresh = sum(use.get(k, 0) for k in ("input_tokens", "cache_creation_input_tokens", "output_tokens"))
    return result.get("structured_output"), fresh, result.get("result") or result.get("subtype")


def codex(role, prompt, schema, out):
    file = RUN.dir / "schema.json"
    file.write_text(json.dumps(schema))
    return ["codex", "exec", "-s", "workspace-write", "--no-subagents", "--disable", "plugins", "--disable", "apps",
            "-c", "skills.include_instructions=false", "-c", "mcp_servers={}", "--color", "never", "--json",
            "--output-schema", str(file), "-o", str(out), "-"], prompt


def read_codex(stdout, out):
    events = [json.loads(line) for line in stdout.splitlines() if line.startswith("{")]
    use = next((e["usage"] for e in events if e.get("type") == "turn.completed"), {})
    fresh = use.get("input_tokens", 0) - use.get("cached_input_tokens", 0) + use.get("output_tokens", 0)
    why = [e.get("message") or e.get("error") for e in events if e.get("type") in ("error", "turn.failed")]
    return json.loads(out.read_text()) if use and out.exists() else None, fresh, why[-1:] or None


def agy(role, prompt, schema, out):
    # 화면 없이 돌면 허용 규칙에 없는 도구는 거절당하고도 성공으로 끝난다.
    allow = ["command(*)"] + (["write_file(%s)" % ROOT] if role in ("light", "heavy") else [])
    return ["agy", "--mode", "auto", "--sandbox", "--no-server", "--disable-slash-commands", "--output-format", "json",
            "--json-schema", json.dumps(schema), "--settings", json.dumps({"permissions": {"allow": allow}}),
            "-p", prompt], ""


def read_agy(stdout, out):
    result = json.loads(stdout)
    use = result.get("usage", {})
    why = result.get("error") or result.get("denied_actions") or result.get("status")
    return result.get("structured_output"), use.get("input_tokens", 0) + use.get("output_tokens", 0), why


CLIS = {"claude": (claude, read_claude), "codex": (codex, read_codex), "agy": (agy, read_agy)}


def models():
    """역할마다 [(CLI, 모델, effort)]."""
    source, rows = MODELS if MODELS.exists() else HERE / "models", {}
    for line in source.read_text().splitlines():
        cells = line.split("#")[0].split()
        if not cells:
            continue
        role, cli, model, effort = (cells + ["-"] * 3)[:4]
        if role not in ROLES or cli not in CLIS or len(cells) > 4:
            stop(f"{source}에 모르는 줄이 있다: {line}\n역할은 {', '.join(ROLES)}, CLI는 {', '.join(CLIS)}다.")
        if shutil.which(cli):
            rows.setdefault(role, []).append((cli, model, effort))
    rows.setdefault("light", rows.get("heavy"))
    missing = [role for role in ROLES if not rows.get(role)]
    if missing:
        stop(f"{', '.join(missing)}을 맡을 CLI가 없다. {source}를 확인한다.")
    return rows


def execute(argv, text, limit, log):
    """(종료 코드, 표준 출력, 표준 오류). 출력은 log.out과 log.err에 바로 쌓인다."""
    hidden = ("ORCA_AGENT", "ORCA_PANE", "ORCA_TERMINAL", "CLAUDE_CODE_MESSAGING", "CLAUDE_EFFORT")  # 부른 채팅의 신원과 effort
    env = {k: v for k, v in os.environ.items() if not k.startswith(hidden)}
    # Claude의 캐시는 한 시간짜리가 기본인데, 쓰는 값이 5분짜리의 1.6배다. 몇 분 만에 끝나는 세션에는 5분이면 된다.
    env.update(ORCA_DEV_LOOP="1", FORCE_PROMPT_CACHING_5M="1")
    feed, out, err = (Path(f"{log}.{kind}") for kind in ("in", "out", "err"))
    feed.write_text(text)
    with feed.open() as i, out.open("w") as o, err.open("w") as e:
        process = subprocess.Popen(argv, cwd=ROOT, env=env, stdin=i, stdout=o, stderr=e, start_new_session=True)
        try:
            code = process.wait(limit)
        except subprocess.TimeoutExpired:
            code = 124
        finally:  # 시간이 지났거나 이 스크립트가 끝나면, 띄운 것이 남아서 파일을 고치지 않게 자식까지 끝낸다
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
    late = f"\n{limit // 60}분이 지나 끝냈다." if code == 124 else ""
    return code, out.read_text(errors="replace"), err.read_text(errors="replace") + late


def ask(role, step, prompt, schema):
    """새 세션 하나에 맡기고 답을 받는다. 형식에 맞는 답이 없으면 종료 코드와 상관없이 실패고, 다음 줄의 모델이 이어받는다."""
    failed, table = [], models()
    lines = table[role] + (table["heavy"] if role == "light" else [])
    if role == "review":  # 마지막으로 코드를 쓴 CLI는 맨 뒤로. 한도 때문에 다른 회사가 구현이나 수정을 이어받았을 수 있다
        last = next((r["by"].split()[0] for r in reversed(list(RUN.state["steps"].values())) if r.get("commit")), None)
        lines = sorted(lines, key=lambda line: line[0] == last)
    for cli, model, effort in lines:
        who = cli if model == "-" else f"{cli} {model}"
        folder = RUN.dir / "log"
        folder.mkdir(exist_ok=True)
        log = folder / f"{len(list(folder.glob('*.in'))):02d} {step} {cli}"
        out = Path(f"{log}.json")
        launch, read = CLIS[cli]
        left = "\n\n작업 폴더에 앞 세션의 변경이 남아 있다. `git status`와 `git diff`로 확인하고 이어서 한다." if role in ("light", "heavy") and unfinished() else ""
        argv, text = launch(role, prompt + left, schema, out)
        flags = (["--model", model] if model != "-" else []) + (["--effort", effort] if effort != "-" else [])
        at = 2 if cli == "codex" else 1  # codex에서는 exec의 옵션이다
        show(f"{step} ({who})")
        began = time.time()
        code, stdout, stderr = execute(argv[:at] + flags + argv[at:], text, SESSION_LIMIT, log)
        try:
            answer, fresh, why = read(stdout, out)
        except (ValueError, KeyError, IndexError):
            answer, fresh, why = None, 0, None
        done = code == 0 and isinstance(answer, dict) and all(k in answer for k in schema["required"])
        RUN.state["spent"].append({"step": step, "by": who, "tokens": fresh, "seconds": round(time.time() - began), "done": done})
        RUN.save()
        if done:
            return answer, who
        failed.append(f"- {who}: {str(why or tail(stderr) or f'종료 코드 {code}')[:600]}")
    left = f"넘긴 말은 요청에 적어 두었으니 말 없이 `start {RUN.dir.name}`을 다시 부른다." if role == "plan" else "아무것도 되돌리지 않았으니 run을 다시 부르면 여기서 이어진다."
    stop(f"{step}: 맡을 수 있는 모델이 없다. {left}\n" + "\n".join(failed))


# ── 저장소와 기록 ────────────────────────────────────────────────────────


def git(*args):
    done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, errors="replace")
    if done.returncode:
        stop(f"git {' '.join(args)}: {tail(done.stdout + done.stderr)}")
    return done.stdout.strip()


def tail(text, lines=40, size=3000):
    return "\n".join(text.strip().splitlines()[-lines:])[-size:]


def head():
    return git("rev-parse", "HEAD")


def dirty():
    return git("status", "--porcelain", "--untracked-files=no")


def untracked():
    return set(git("ls-files", "--others", "--exclude-standard", "-z").split("\0")) - {""}


def unfinished():
    """이 일이 만들고 아직 커밋하지 않은 변경. 시작할 때 이미 있던 추적하지 않는 파일은 사용자의 것이다."""
    return dirty() or untracked() - set(RUN.state["untracked"])


def default_branch():
    ref = subprocess.run(["git", "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD"], cwd=ROOT, capture_output=True, text=True)
    names = [ref.stdout.strip(), "main", "master"]
    known = git("for-each-ref", "--format=%(refname:short)", "refs/heads", "refs/remotes").split()
    return next((n for n in names if n in known), None)


def stage():
    """이 일의 변경을 모두 담고, 담은 내용의 해시를 준다."""
    git("add", "-u")
    new = sorted(untracked() - set(RUN.state["untracked"]))
    if new:
        git("add", "--", *new)
    return git("write-tree")


def commit(message, commands):
    """확인을 통과한 것만 커밋한다. (커밋, 통과하지 못한 이유)."""
    refused = ""
    for _ in range(2):
        failed = [f"{fence(call(c))}\n출력:\n```text\n{out}\n```" for c, (ok, out) in ((c, check(c)) for c in commands) if not ok]
        if failed:
            return None, "\n\n".join(failed) + refused
        tree = stage()
        if not git("diff", "--cached", "--name-only"):
            return None, ""
        done = subprocess.run(["git", "commit", "-q", "-F", "-"], cwd=ROOT, input=message, capture_output=True, text=True)
        if not done.returncode:
            return head(), ""
        refused = f"\n\n커밋 훅이 거절했다:\n```text\n{tail(done.stdout + done.stderr) or f'출력 없이 종료 코드 {done.returncode}'}\n```"
        if stage() == tree:
            break  # 코드를 정리하는 훅은 고쳐 놓고 거절한다. 그때만 고친 것을 확인하고 담아 한 번 더 한다
    return None, refused.strip()


class Run:
    """이 워크스페이스의 git 폴더 아래 orca-dev/<이름>/. 요청, 계획, 기록이 모두 여기 있어서 어느 대화에서든 이어진다."""

    def __init__(self, folder):
        self.dir = folder
        file = folder / "state.json"
        self.state = json.loads(file.read_text()) if file.exists() else {"plans": 0, "steps": {}, "spent": [], "weak": [], "ran": {}}

    def write(self, name, content):
        part = self.dir / f"{name}.part"
        part.write_text(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=1))
        part.replace(self.dir / name)

    def save(self):
        self.write("state.json", self.state)

    @property
    def request(self):
        file = self.dir / "request.md"
        return file.read_text().strip() if file.exists() else ""

    @property
    def plan(self):
        file = self.dir / "plan.json"
        return json.loads(file.read_text()) if file.exists() else stop(f"지금 요청에 맞는 계획이 없다. `start {self.dir.name}`부터 다시 부른다.")

    def finish(self, step, **record):
        self.state["steps"][step] = record
        self.state["doing"] = None
        self.save()


def show(text):
    """진행 상황. Orca 안이면 사이드바의 워크스페이스 카드에도 적되, 사용자가 적어 둔 메모는 덮지 않는다."""
    print(time.strftime("%H:%M"), text, file=sys.stderr, flush=True)
    orca = os.environ.get("ORCA_CLI_COMMAND") or shutil.which("orca")
    if not orca:
        return
    call = lambda *a: subprocess.run([orca, "worktree", *a, "--worktree", f"path:{ROOT}", "--json"], capture_output=True, text=True, timeout=10)
    try:
        memo = json.loads(call("show").stdout)["result"]["worktree"].get("comment") or ""
        if not memo or memo.startswith("orca-dev: "):
            call("set", "--comment", f"orca-dev: {text}")
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        pass


# ── 확인 명령 ────────────────────────────────────────────────────────────


def wall():
    """macOS에서 확인 명령을 가두는 벽: 외부 네트워크와, 작업 폴더·임시 폴더·캐시 밖의 쓰기를 막는다."""
    # shortcut: 다른 OS에서는 가두지 않는다. 리눅스에서 쓰게 되면 bwrap을 더한다.
    if sys.platform != "darwin":
        return []
    may = [ROOT, "/private/tmp", "/private/var/folders", "/dev", *(HOME / d for d in (".cache", ".npm", "Library/Caches"))]
    profile = f"""(version 1)(allow default)
(deny file-write*)(allow file-write* {" ".join(f'(subpath "{p}")' for p in may)})(deny file-write* (subpath "{ROOT}/.git"))
(deny network*)(allow network-bind (local ip "localhost:*"))(allow network-inbound (local ip "localhost:*"))
(allow network-outbound (remote ip "localhost:*") (remote unix-socket))"""
    argv = ["sandbox-exec", "-p", profile]
    tried = subprocess.run([*argv, "/usr/bin/true"], capture_output=True, text=True) if shutil.which("sandbox-exec") else None
    if not tried or tried.returncode:  # 바깥의 샌드박스가 같은 것을 막아 준다는 보장이 없다
        stop("확인 명령을 가둘 샌드박스를 만들지 못해 돌리지 않았다. 이미 다른 샌드박스 안이면, 그 밖에서 실행하는 승인을 받아 같은 명령을 다시 부른다.\n"
             + (tail(tried.stderr) if tried else "sandbox-exec이 없다."))
    return argv


def call(command):
    """부르는 법. 계획 세션이나 대화가 쓴 확인 스크립트는 기록 폴더에 있다."""
    runner = "python3" if command.endswith(".py") else "bash -e"
    return f"{runner} {shlex.quote(command)}" if command.startswith(f"{RUN.dir}/") else command


def keep(command, number):
    """임시 폴더의 스크립트로 준 확인 명령은 돌려 본 그대로 기록 폴더에 옮겨 둔다."""
    try:
        *runner, file = shlex.split(command)
    except ValueError:  # 빈 명령이거나, 셸만 읽을 수 있는 명령이다
        return command
    if (runner and (runner[0] not in ("bash", "python3") or not all(word.startswith("-") for word in runner[1:]))
            or not file.startswith("/") or not os.path.isfile(file) or file.startswith(f"{ROOT}/")):
        return command
    python = runner[0] == "python3" if runner else file.endswith(".py")
    kept = RUN.dir / f"check-{RUN.state['plans']}-{number}{'.py' if python else '.sh'}"
    shutil.copyfile(file, kept)
    return str(kept)


def check(command):
    """(통과했는지, 출력의 끝). 명령도 코드도 모델이 쓴 것이라 벽 안에서 돌린다."""
    code, out, err = execute([*wall(), "/bin/bash", "-e", "-c", call(command)], "", CHECK_LIMIT, RUN.dir / "check")
    RUN.state["ran"][command] = {"ok": code == 0, "said": tail(out + "\n" + err, 12, 800)}
    return code == 0, tail(out + "\n" + err)


def checks(upto=None):
    """{명령: 사람이 알아볼 이름}. 다시 계획하기 전에 끝낸 작업, 이 계획의 upto번째까지의 작업, 저장소의 검사."""
    plan, now = RUN.plan, f"작업 {RUN.state['plans']}-"
    named = {r["check"]: r["title"] for step, r in RUN.state["steps"].items() if r.get("check") and not step.startswith(now) and step not in plan["outdated"]}
    named.update((t["check"], t["title"]) for t in plan["tasks"][:upto])
    named.setdefault(plan["suite"], f"저장소의 검사 `{plan['suite']}`")
    return {command: name for command, name in named.items() if command}


# ── 단계 ─────────────────────────────────────────────────────────────────


def prompt(name, *sections):
    return "\n\n".join([(HERE / "prompts" / f"{name}.md").read_text().strip(), *(s for s in sections if s)])


def bullets(items):
    return "\n".join(f"- {item}" for item in items)


def fence(text):
    return f"```bash\n{text}\n```"


def full(command):
    """부르는 법과, 스크립트면 그 내용까지."""
    return fence(command) if call(command) == command else f"`{call(command)}`\n{fence(Path(command).read_text().strip())}"


def work(step, tiers, text, schema, commands, **record):
    """구현이나 수정 한 단계. 확인을 스크립트가 돌려 통과해야 커밋한다. 통과하지 못하면 새 세션이 한 번 더 한다."""
    note = ""
    RUN.state["doing"] = step
    RUN.save()
    for tier in tiers:
        answer, who = ask(tier, step, f"{text}\n\n{note}".strip(), schema)
        if answer["blocked"] and tier == "light":
            note = f"## 앞 세션이 멈춘 이유\n\n{answer['blocked']}\n\n정할 수 있으면 정하고 이어서 한다."
            continue
        if answer["blocked"]:
            stop(f"{step}: {who}이 정하지 못하고 멈췄다.\n{answer['blocked']}\n\n{wrong_check()} 사용자가 정할 일이면 묻고, {again()}")
        show(f"{step} 확인")
        sha, why = commit(answer["commit_message"], commands)
        if not why:
            return RUN.finish(step, by=who, commit=sha, **record, **{k: v for k, v in answer.items() if k not in ("commit_message", "blocked")})
        note = f"## 앞 세션이 통과하지 못한 것\n\n{why}\n\n원인을 찾아 고친다."
    stop(f"{step}: 두 세션이 시도했지만 통과하지 못했다. 그대로 다시 부르면 또 실패한다.\n{wrong_check()} 아니면 사용자에게 알린다.\n\n{why}")


def build(number, task):
    plan, step = RUN.plan, f"작업 {RUN.state['plans']}-{number}"
    if step in RUN.state["steps"]:
        return
    if task["check"] and not dirty() and check(task["check"])[0]:
        RUN.state["weak"].append(task["check"])
    weak = task["check"] in RUN.state["weak"]
    others = [t["title"] for n, t in enumerate(plan["tasks"], 1) if n != number]
    text = prompt(
        "build",
        f"## 사용자의 요청\n\n{RUN.request}",
        others and f"다른 세션이 맡는 작업:\n{bullets(others)}",
        f"## 맡은 작업: {task['title']}\n\n{task['do']}",
        task["files"] and f"먼저 볼 곳:\n{bullets(task['files'])}",
        task["check"] and f"## 확인 명령\n\n{full(task['check'])}",
        weak and "이 명령은 구현하기 전에도 통과했다. 새 동작의 증거가 되지 못하니, 그것을 증명하는 테스트를 더한다.",
        plan["suite"] and f"저장소의 검사:\n{fence(plan['suite'])}")
    # 가벼운 모델이 통과하지 못하면 판단하는 모델이 넘겨받는다.
    work(step, ["light", "heavy"] if task["tier"] == "light" else ["heavy", "heavy"], text, BUILD,
         checks(number), title=task["title"], check=task["check"])


def judge(step, name, base, *sections):
    """리뷰어에게는 요청, 변경, 스크립트가 돌린 결과만 준다. 구현한 쪽의 설명과 계획은 주지 않는다."""
    if step in RUN.state["steps"]:
        return
    at, before, diff = head(), dirty(), git("diff", f"{base}..HEAD")
    ran = []
    for command in checks():
        ok, out = check(command)
        weak = " (구현 전에도 통과하던 명령이라 새 동작의 증거는 아니다)" if command in RUN.state["weak"] else ""
        ran.append(f"{'통과' if ok else '실패'}{weak}:\n{full(command)}" + ("" if ok else f"\n```text\n{out}\n```"))
    extra = untracked()
    answer, who = ask("review", step, prompt(
        "review", name and prompt(name), *sections,
        f"## 사용자의 요청\n\n{RUN.request}",
        ran and "## 스크립트가 방금 돌린 확인\n\n" + "\n".join(ran),
        extra and f"커밋되지 않은 파일이 있다. 이 변경에 필요한데 빠졌으면 must_fix다:\n{bullets(sorted(extra))}",
        f"## 변경 ({base[:9]}..{at[:9]})\n\n" + (f"```diff\n{diff}\n```" if len(diff) < INLINE_DIFF else f"커서 싣지 않았다. `git diff {base}..{at}`로 본다.")), REVIEW)
    if (head(), dirty()) != (at, before):
        stop(f"리뷰어가 작업 폴더를 바꿨다. 이 리뷰는 쓰지 않는다. 바뀐 것을 확인해 되돌리고 run을 다시 부른다.\n{dirty()}")
    RUN.finish(step, by=who, saw=at, **answer)


def settled():
    """요청에 답이 없어 계획과 구현이 정한 것."""
    return RUN.plan["decisions"] + [d for r in RUN.state["steps"].values() for d in r.get("decisions", [])]


def repair(step, findings):
    if findings and step not in RUN.state["steps"]:
        text = prompt("fix", f"## 사용자의 요청\n\n{RUN.request}", settled() and f"## 요청에 없어 이미 정한 것\n\n{bullets(settled())}",
                      f"## 지적\n\n{json.dumps(findings, ensure_ascii=False, indent=1)}",
                      checks() and "## 확인 명령\n\n" + fence("\n".join(map(call, checks()))))
        work(step, ["heavy", "heavy"], text, FIX, checks())


def review():
    steps = RUN.state["steps"]
    judge("리뷰", None, RUN.state["base"])
    repair("수정", steps["리뷰"]["must_fix"])
    if "수정" in steps:
        # 리뷰는 한 번, 재확인도 한 번이다. 지적이 없을 때까지 되풀이하면 끝나지 않는다.
        judge("재확인", "recheck", steps["리뷰"]["saw"], f"## 이전 must_fix\n\n{json.dumps(steps['리뷰']['must_fix'], ensure_ascii=False, indent=1)}",
              steps["수정"]["declined"] and f"## 고치지 않았다고 한 것과 그 이유\n\n{json.dumps(steps['수정']['declined'], ensure_ascii=False, indent=1)}")
        repair("마지막 수정", steps["재확인"]["must_fix"])


def run(agreed=False):
    state, plan = RUN.state, RUN.plan
    if state.get("finished"):
        return print((RUN.dir / "report.md").read_text())
    if plan["questions"]:
        if not agreed:
            stop("사용자가 정할 것이 남았다.\n" + asked(plan))
        RUN.write("request.md", RUN.request + "\n\n## 사용자가 정한 것\n\n" + bullets(f"{q['question']} → {q['recommended']}" for q in plan["questions"]) + "\n")
        plan["questions"] = []
        RUN.write("plan.json", plan)
    if dirty() and not state.get("doing"):
        stop(f"커밋하지 않은 변경이 있다. 이 일의 것이 아니면 사용자에게 알린다.\n{dirty()}")
    branch = git("branch", "--show-current")
    if "base" not in state:
        main = default_branch()
        if plan["tasks"] and (not branch or branch == (main or "").replace("origin/", "")):
            branch = RUN.dir.name
            git("switch", "-c", branch)
        state.update(base=head(), untracked=sorted(untracked()))
    if branch != state.setdefault("branch", branch):
        stop(f"이 일의 브랜치는 {state['branch']}인데 지금은 {branch}다.")
    RUN.save()
    if plan["suite"] and plan["tasks"] and state.get("suite") != plan["suite"]:
        ok, out = check(plan["suite"])
        if not ok:
            stop(f"저장소의 검사가 시작하기 전부터 실패한다. 환경을 고치거나, 원래 실패하는 것이면 {RUN.dir}/plan.json의 suite를 좁힌다.\n{fence(plan['suite'])}\n{out}")
        state["suite"] = plan["suite"]
        RUN.save()

    for number, task in enumerate(plan["tasks"], 1):
        build(number, task)
    if state.get("doing") and "리뷰" not in state["steps"] and unfinished():  # 하다 만 작업을 새 계획이 없앴다. 리뷰어는 커밋만 본다
        stop(f"끝내지 못한 변경이 남았는데 이어받을 작업이 계획에 없다. 버리지 않고 두었다. 되돌릴지 살릴지 사용자에게 묻고, {again()}\n"
             + git("status", "--short"))
    if head() != state["base"]:
        review()
    elif state.get("replanned_over") or state.get("doing"):  # 하다 만 작업을 사용자가 빼서 처음으로 돌아왔다
        for command in checks():
            ok, out = check(command)
            if not ok:
                stop(f"뺀 작업을 되돌린 코드가 확인을 통과하지 못한다. 환경 탓이면 고치고 run을 다시 부른다. {wrong_check()}\n{full(command)}\n{out}")
    else:
        stop("바뀐 것이 없다. 리뷰할 커밋이 없다.")
    show("끝남")
    state["finished"] = True
    RUN.write("report.md", report())
    RUN.save()
    print((RUN.dir / "report.md").read_text())


# ── 명령 ─────────────────────────────────────────────────────────────────


def asked(plan):
    return bullets(f"{q['question']}\n  추천: {q['recommended']}" for q in plan["questions"]) + (
        f"\n추천대로 하기로 하면 `run --agreed`. 아니면: {again()}")


def wrong_check():
    return f"확인 명령이 틀렸으면 {RUN.dir}의 check-* 파일이나 plan.json(다시 계획하기 전의 작업이면 state.json)에서 고치고 run을 다시 부른다."


def again():
    return f"사용자의 답만 표준 입력으로 넘겨 `start {RUN.dir.name}`을 다시 부른다. 요청에 이어 적고 다시 계획한다."


def proof(command, name):
    """마지막 코드에 돌린 결과. 명령이 출력한 것을 그대로 보인다."""
    ran = RUN.state["ran"][command]
    weak = " (구현 전에도 통과하던 명령)" if command in RUN.state["weak"] else ""
    return f"{'통과' if ran['ok'] else '실패'}{weak}: {name}" + "".join(f"\n  {line}" for line in ran["said"].splitlines())


def table(plan):
    rows = []
    for number, task in enumerate(plan["tasks"], 1):
        done = RUN.state["steps"].get(f"작업 {RUN.state['plans']}-{number}")
        rows.append(f"{'✓' if done else '·'} {number}. {task['title']} [{done['by'] if done else task['tier']}]")
    return "\n".join(rows)


def report():
    state, plan, steps = RUN.state, RUN.plan, RUN.state["steps"]
    built = [r for name, r in steps.items() if name.startswith("작업")]
    reviews = [steps[n] for n in ("리뷰", "재확인") if n in steps]
    repairs = [steps[n] for n in ("수정", "마지막 수정") if n in steps]
    unseen = git("log", "--reverse", "--format=%h %s", f"{reviews[-1]['saw']}..HEAD").splitlines() if reviews else []
    tokens = {}
    for s in state["spent"]:
        kind = s["step"].split()[0]
        tokens[kind] = tokens.get(kind, 0) + s["tokens"]
    sections = {
        "한 일": [f"{r['title']} [{r['by']}]: {r['summary']}" for r in built],
        "스크립트가 마지막 코드에 돌린 확인": [proof(*named) for named in checks().items()],
        "리뷰": [f"{r['by']}: 고칠 것 {len(r['must_fix'])}개" + "".join(f"\n  - {f['title']}" for f in r["must_fix"]) for r in reviews]
            or ["시작할 때와 바뀐 것이 없어 하지 않았다"],
        "고친 것": [f for r in repairs for f in r["fixed"]],
        "고치지 않은 지적과 이유": [f"{d['title']}: {d['reason']}" for r in repairs for d in r["declined"]],
        "리뷰어가 보지 않은 커밋": unseen,
        "요청에 없어 정한 것": settled(),
        "리뷰어가 사용자에게 알리는 것": [t for r in reviews for t in r["tell_user"]],
        "확인하지 못한 것": [t for r in reviews for t in r["not_checked"]],
        "이번에 하지 않은 것": plan["later"],
    }
    return "\n\n".join([
        f"# {RUN.dir.name}: 끝남\n\n브랜치 {state['branch']}, 커밋 {git('rev-list', '--count', state['base'] + '..HEAD')}개 ({state['base'][:9]}..{head()[:9]})",
        *(f"## {title}\n\n{bullets(items)}" for title, items in sections.items() if items),
        f"토큰(캐시에서 읽은 것 제외): {', '.join(f'{k} {v / 1000:.0f}K' for k, v in tokens.items())}. 기록: {RUN.dir}"]) + "\n"


def lock():
    """이 일을 혼자 잡는다. 돌려준 파일이 열려 있는 동안만 잠긴다. 이미 돌고 있으면 None."""
    held = (RUN.dir / "lock").open("w")
    try:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return held
    except OSError:
        return None


def heard():
    """표준 입력으로 넘겨받은 사용자의 말. 열려 있기만 하고 아무것도 오지 않으면 기다리지 않는다."""
    ready = not sys.stdin.isatty() and select.select([sys.stdin], [], [], 3)[0]
    return sys.stdin.read().strip() if ready else ""


def open_run(name, fresh=False):
    """이 이름의 일을 연다. 끝나지 않은 일이면 넘겨받은 말을 요청에 이어 적고, 끝난 일은 옆으로 옮기고 새로 시작한다."""
    global RUN
    name, said = re.sub(r"[^\w.-]+", "-", name).strip("-."), heard()
    RUN = Run(RECORDS / name)
    before = "" if RUN.state.get("finished") else RUN.request
    if not name or not (said or before):
        stop("이름과 사용자의 말이 필요하다. 말은 표준 입력으로 넘긴다: start <이름> <<'END_OF_REQUEST'")
    RUN.dir.mkdir(parents=True, exist_ok=True)
    held = lock() or stop(f"{name}은 이미 돌고 있다. status로 본다.")
    if RUN.state.get("finished") or fresh and RUN.state["steps"]:
        RUN.dir.rename(next(p for p in (RECORDS / f"{name}.{n}" for n in range(1, 1000)) if not p.exists()))
        RUN = Run(RECORDS / name)
        RUN.dir.mkdir()
        held = lock()
        said, before = said or before, ""
    if said:
        RUN.write("request.md", said if before in said else f"{before}\n\n## 사용자가 뒤에 한 말 (앞과 다르면 이것을 따른다)\n\n{said}")
    (RECORDS / ".current").write_text(name)
    return held


def start(command):
    state, plan_file, seen = RUN.state, RUN.dir / "plan.json", RUN.dir / "plan-before.json"
    if plan_file.exists():
        plan_file.replace(seen)  # 새 계획이 설 때까지 run이 옛 계획으로 만들지 못한다
    if dirty() and not state.get("doing"):
        stop(f"커밋하지 않은 변경이 있다. 이 일의 것이 아니면 사용자에게 알린다.\n{dirty()}")
    if state.get("doing") and unfinished():
        state["replanned_over"] = True  # 되돌리는 작업은 커밋을 남기지 않아서, 끝난 뒤에는 알 수 없다
    state["plans"] += 1
    state["steps"] = {step: r for step, r in state["steps"].items() if step.startswith("작업")}  # 달라진 코드는 리뷰도 처음부터 받는다
    RUN.save()
    if command:
        plan = {**(json.loads(seen.read_text()) if seen.exists() else NO_PLAN), "questions": [], "tasks": [
            {"title": RUN.dir.name, "tier": "light", "files": [], "do": "요청 전체를 구현한다.", "check": keep(command, 1)}]}
        ok, out = check(plan["tasks"][0]["check"])
        if ok and not state.get("doing"):
            stop(f"확인 명령이 지금도 통과해서 판정에 쓸 수 없다. 구현하기 전에는 실패하는 명령으로 다시 부른다.\n{out}")
        if not ok:
            print(f"확인 명령은 지금 이렇게 실패한다. 구현이 없어서가 아니면 명령을 고쳐 start를 다시 부른다.\n{out}\n")
    else:
        at, before = head(), dirty()
        done = bullets(f"{step}: {r['title']} ({(r['commit'] or '바뀐 것 없음')[:9]})" + (f"\n  확인: `{call(r['check'])}`" if r["check"] else "")
                       for step, r in state["steps"].items() if r.get("title"))
        with tempfile.TemporaryDirectory(prefix="orca-dev-") as drafts:  # 기록 폴더는 .git 안이라 샌드박스가 있는 CLI는 쓰지 못한다
            plan, _ = ask("plan", "계획", prompt(
                "plan", f"## 사용자의 요청\n\n{RUN.request}", done and f"이미 끝난 작업. 남은 것만 계획한다. 여기 적힌 확인은 뒤 작업에도 계속 돌린다:\n{done}",
                seen.exists() and f"사용자가 이미 본 계획: {seen}. 확인 스크립트의 경로도 그 안에 있다. 뒤에 한 말 때문에 달라지는 것만 고치고 나머지는 그대로 둔다.",
                state.get("doing") and unfinished() and "작업 폴더에 앞 세션이 하다 만 변경이 있다. `git status`와 `git diff`로 보고, 이어받을 작업이 없으면 되돌리는 작업을 넣는다.",
                f"확인 스크립트를 쓸 폴더: {os.path.realpath(drafts)}"), PLAN)
            for number, task in enumerate(plan["tasks"], 1):
                task["check"] = keep(task["check"], number)
        if (head(), dirty()) != (at, before):
            stop(f"계획하는 세션이 작업 폴더를 바꿨다. 이 계획은 쓰지 않는다.\n{dirty()}")
    RUN.write("plan.json", plan)
    print(f"{outline(plan)}\n\n요청과 기록: {RUN.dir}")


def outline(plan):
    parts = {"작업": table(plan), "요청에 없어 정한 것": bullets(plan["decisions"]), "이번에 하지 않는 것": bullets(plan["later"]),
             "사용자가 정할 것": plan["questions"] and asked(plan)}
    return "\n\n".join(f"{title}\n{text}" for title, text in parts.items() if text)


def status():
    state, planned = RUN.state, (RUN.dir / "plan.json").exists()
    left = "run으로 이어진다" if planned else f"지금 요청에 맞는 계획이 없으니 `start {RUN.dir.name}`부터 다시 부른다"
    print(f"{RUN.dir.name}: {'돌고 있다' if not lock() else '끝났다' if state.get('finished') else f'멈춰 있다. {left}'}\n")
    for s in state["spent"]:
        print(f"  {s['step']} ({s['by']}) {s['tokens'] / 1000:.0f}K 토큰, {s['seconds']}초{'' if s['done'] else ', 끝내지 못함'}")
    print(f"\n{outline(RUN.plan) if planned else ''}\n\n요청과 기록: {RUN.dir}")


def main():
    global ROOT, RECORDS, RUN
    if os.environ.get("ORCA_DEV_LOOP"):
        stop("이 세션은 loop.py가 띄웠다. 맡은 단계만 하고 답한다.")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True, metavar="명령")
    p = sub.add_parser("start")
    p.add_argument("name")
    p.add_argument("--check", default="")
    p = sub.add_parser("run")
    p.add_argument("--agreed", action="store_true")
    p = sub.add_parser("review")
    p.add_argument("name")
    p.add_argument("base", nargs="?")
    p.add_argument("--check", default="")
    sub.add_parser("status")
    sub.add_parser("models")
    args = parser.parse_args()
    if args.command == "models":
        print(f"지금 쓰는 표: {MODELS if MODELS.exists() else HERE / 'models'}\n고칠 때 쓸 파일: {MODELS}\n")
        return print("\n".join(f"{role:7} {' → '.join(' '.join(line) for line in lines)}" for role, lines in models().items()))

    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if top.returncode:
        stop("git 저장소 안에서 부른다.")
    ROOT = Path(top.stdout.strip())
    RECORDS = Path(git("rev-parse", "--absolute-git-dir")) / "orca-dev"
    for name in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(name, lambda *_: sys.exit(143))  # execute의 finally가 띄운 세션을 끝낸다

    if args.command in ("start", "review"):
        held = open_run(args.name, fresh=args.command == "review")
    elif (RECORDS / ".current").exists():
        RUN = Run(RECORDS / (RECORDS / ".current").read_text())
        if args.command == "status":
            return status()
        held = lock() or stop(f"{RUN.dir.name}은 이미 돌고 있다. status로 본다.")
    else:
        stop("이 작업 폴더에서 시작한 일이 없다.")
    try:
        if args.command == "start":
            start(args.check)
        elif args.command == "review":
            base = args.base or default_branch() or stop("기준을 찾지 못했다. 기준 브랜치나 커밋을 함께 준다.")
            RUN.state.update(base=git("merge-base", "HEAD", base), untracked=sorted(untracked()))
            RUN.save()
            RUN.write("plan.json", {**NO_PLAN, "suite": args.check})
            run()
        else:
            run(args.agreed)
    except SystemExit:
        show("멈춤")
        raise
    finally:
        held.close()


if __name__ == "__main__":
    try:
        main()
    except PermissionError as error:
        stop(f"{error.filename}에 쓸 수 없다. 이 대화의 샌드박스가 막은 것이면, 샌드박스 밖에서 실행하는 승인을 받아 같은 명령을 다시 부른다.")
