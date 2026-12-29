from pathlib import Path
import json
import os
import platform
import re
import subprocess as sp
import sys
import time


def output(*args):
    return sp.check_output(args, text=True).rstrip("\n")


def git(*args):
    return output("git", "-C", root, *args)


def dependency(path):
    if not (Path(path) / ".git").exists():
        return None
    if output("git", "-C", path, "status", "--porcelain"):
        return None
    return output("git", "-C", path, "rev-parse", "HEAD")


# The two host tests link different libraries in CMakeLists.txt.
suites = ["turn", "ui"]


def inputs():
    return [output("clang", "--version"), output("cmake", "--version"),
            output("pkg-config", "--modversion", "sdl2", "openssl"),
            dependency("lvgl")]


def affected(path):
    if path.startswith("ui/") or path in ("lv_conf.h", "host/test_ui.c"):
        return ["ui"]
    if path in ("voice/turn.c", "voice/turn.h", "host/test_turn.c"):
        return ["turn"]
    if path == "README.md":
        return []
    return None


def run(names):
    for name in names:
        program = {"turn": "kai_turn_test", "ui": "kai_test"}[name]
        sp.run(["./build/" + program], check=True)


def selection():
    if os.environ.get("TEST_SCOPE") == "ci-full":
        return suites, "explicit full run"
    try:
        last = json.loads(record.read_text())
        base = last["head"]
        if not re.fullmatch("[a-f0-9]{40}", base) or None in settings or last["settings"] != settings:
            return suites, "build inputs changed"
        git("merge-base", "--is-ancestor", base, head)
    except (OSError, ValueError, TypeError, KeyError, sp.CalledProcessError):
        return suites, "no verified ancestor"

    state["base"] = base
    changes = [git("diff", "--no-renames", "--name-only", "-z", base, head)]
    if not archived:
        changes += [git("diff", "--no-renames", "--name-only", "-z", "--cached", "HEAD"),
                    git("diff", "--no-renames", "--name-only", "-z"),
                    git("ls-files", "-z", "--others", "--exclude-standard")]
    files = sorted({path for group in changes for path in group.split("\0") if path})
    state["paths"] = files
    selected = set()
    for path in files:
        names = affected(path)
        if names is None:
            return suites, "shared or unmapped input " + path
        selected.update(names)
    return sorted(selected), "affected suites" if selected else "no changed test inputs"


action = sys.argv[1]
if action == "test":
    only = os.environ.get("ONLY")
    if only and only not in suites:
        sys.exit("Choose ONLY from " + ", ".join(suites))
    run([only] if only else suites)
    sys.exit(0)

archived = "TEST_REPO" in os.environ
root = os.environ.get("TEST_REPO", ".")
head = git("rev-parse", "HEAD")
record = Path(git("rev-parse", "--path-format=absolute", "--git-path", "testscope-result.json"))
settings = [platform.platform(), *inputs()]
if action == "record":
    result = json.loads(Path(sys.argv[2]).read_text())
    if result["head"] != head or result["settings"] != settings:
        sys.exit("Commit or build inputs changed during CI")
    if None not in settings:
        record.write_text(json.dumps(result, indent=2) + "\n")
    else:
        print("Uncommitted dependency changes. No reusable result.")
    sys.exit(0)

if archived and head != os.environ["TEST_HEAD"]:
    sys.exit("Commit changed during CI")
state = {"head": head, "settings": settings}
chosen, reason = selection()
state.update(reason=reason, suites=chosen)
print(json.dumps(state, indent=2), flush=True)
if action == "plan":
    sys.exit(0)
if action != "check":
    sys.exit("Use check, plan, test or record")
start = time.monotonic()
if chosen:
    run(chosen)
state["seconds"] = round(time.monotonic() - start, 2)
if archived:
    Path(os.environ["TEST_RESULT"]).write_text(json.dumps(state))
