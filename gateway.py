"""Gateway: decide what goes public before a project is pushed to GitHub.

The private folder is the master. The public folder is generated from it.

  python gateway.py init  <project>             set up <project> and <project>-public
  python gateway.py check <project>             show how every file is labelled
  python gateway.py build <project>             preview what would go public
  python gateway.py build <project> --approved  write the public folder

A pre-push hook in both folders runs "gate". It uses no AI and sends no code anywhere.
"""
import fnmatch
import hashlib
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

RULES = "gateway.json"
MANIFEST = "gateway.manifest.json"
OVERLAY = "_public/"          # hand-made public versions of files, kept in the private folder
HOOK_MARK = "# installed by gateway"

DEFAULT_RULES = {
    "public": ["docs/assets/**"],
    "private": ["CLAUDE.md", "AGENTS.md", ".claude/**", ".cursor/**", "**/*prompt*",
                "prompts/**", "**/prompts/**", "logic/**", "**/logic/**", "data/**", "notes/**"],
    "never": [],
    "private_words": [],
    "trusted_private_remotes": [],
}
NEVER = [".env", ".env.*", "**/.env", "**/.env.*", "*.pem", "**/*.pem", "*.pfx", "**/*.pfx",
         "id_rsa*", "**/id_rsa*", "id_ed25519*", "**/id_ed25519*"]
NEVER_EXCEPT = {".env.example"}
ALWAYS_PRIVATE = {RULES, MANIFEST}

SECRETS = {
    "AWS key": r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
    "GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})",
    "Anthropic/OpenAI key": r"\bsk-[A-Za-z0-9_-]{20,}",
    "Google key": r"\bAIza[0-9A-Za-z_-]{35}",
    "Slack token": r"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "password or key in code":
        r"(?i)(?:api[_-]?key|secret|token|passwd|password)[\"']?\s*[:=]\s*[\"'][A-Za-z0-9_\-+/=.]{16,}[\"']",
}
SECRETS = {name: re.compile(rx.encode()) for name, rx in SECRETS.items()}


class Stop(Exception):
    """A problem the person has to look at. Always blocks."""


def git(*args, cwd=None, data=None):
    r = subprocess.run(["git", *args], cwd=cwd, input=data, capture_output=True)
    if r.returncode:
        raise Stop(f"git {args[0]} failed: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout


def config(key, cwd=None):
    r = subprocess.run(["git", "config", "--local", "--get", key], cwd=cwd, capture_output=True)
    return r.stdout.decode().strip()


# ---------- labels ----------

def matches(path, patterns):
    # Case-insensitive, so Claude.md is caught as well as CLAUDE.md. "*" also crosses folders.
    p = path.lower()
    for pat in patterns:
        pat = pat.lower()
        if fnmatch.fnmatchcase(p, pat):
            return True
        if pat.startswith("**/") and fnmatch.fnmatchcase(p, pat[3:]):
            return True
    return False


def is_never(path, rules):
    if path.rsplit("/", 1)[-1].lower() in NEVER_EXCEPT:
        return False
    return matches(path, NEVER + rules["never"])


def label(path, rules):
    """never > named public file > private > public pattern > unlabelled"""
    if is_never(path, rules):
        return "never"
    if path in ALWAYS_PRIVATE:
        return "private"
    if path in rules["public"]:
        return "public"
    if matches(path, rules["private"]):
        return "private"
    if matches(path, rules["public"]):
        return "public"
    return "unlabelled"


def load_rules(project):
    f = project / RULES
    if not f.exists():
        raise Stop(f"{f} is missing. Run: gateway.py init \"{project}\"")
    try:
        return {**DEFAULT_RULES, **json.loads(f.read_text(encoding="utf-8"))}
    except ValueError as e:
        raise Stop(f"{f} is not valid JSON: {e}")


def load_manifest(project):
    f = project / MANIFEST
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except ValueError as e:
        raise Stop(f"{f} is not valid JSON: {e}")


def problems_in(data, words=()):
    found = [name for name, rx in SECRETS.items() if rx.search(data)]
    low = data.lower()
    found += [f'private word "{w}"' for w in words if w.lower().encode() in low]
    return found


def digest(data):
    # Git on Windows may change line endings, so compare without them.
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


# ---------- commands ----------

def public_dir(project):
    return project.with_name(project.name + "-public")


def listed(folder):
    out = git("ls-files", "-z", "-c", "-o", "--exclude-standard", cwd=folder).decode()
    return sorted({p for p in out.split("\0") if p and (folder / p).is_file()})


def sort_files(project, rules):
    groups = {k: [] for k in ("public", "private", "never", "unlabelled")}
    outgoing = {}
    overlay = []
    for p in listed(project):
        if p.startswith(OVERLAY):
            overlay.append(p)
        else:
            groups[label(p, rules)].append(p)
    for p in groups["public"]:
        outgoing[p] = project / p
    for p in overlay:                       # a public version replaces the real file
        target = p[len(OVERLAY):]
        if is_never(target, rules) or target in ALWAYS_PRIVATE:
            raise Stop(f"{p} can never go public")
        outgoing[target] = project / p
    return groups, outgoing


def check_outgoing(project, rules, outgoing):
    bad = []
    for target, src in sorted(outgoing.items()):
        if src.is_symlink() or not src.resolve().is_relative_to(project):
            bad.append(f"{target}: is a link to another place")
            continue
        bad += [f"{target}: {w}" for w in problems_in(src.read_bytes(), rules["private_words"])]
    return bad


def cmd_init(project):
    public = public_dir(project)
    project.mkdir(parents=True, exist_ok=True)
    public.mkdir(exist_ok=True)
    for folder, role in ((project, "private"), (public, "public")):
        if not (folder / ".git").exists():
            git("init", "-q", "-b", "main", cwd=folder)
        install_hook(folder)
        git("config", "--local", "gateway.role", role, cwd=folder)
        git("config", "--local", "gateway.project", project.as_posix(), cwd=folder)
    if not (project / RULES).exists():
        (project / RULES).write_text(json.dumps(DEFAULT_RULES, indent=2) + "\n", encoding="utf-8")
    print(f"Private (work here): {project}\nPublic (generated):  {public}\nGate installed in both.")


def install_hook(folder):
    hooks = Path(git("rev-parse", "--git-path", "hooks", cwd=folder).decode().strip())
    hooks = hooks if hooks.is_absolute() else folder / hooks
    hook = hooks / "pre-push"
    if hook.exists() and HOOK_MARK not in hook.read_text(encoding="utf-8", errors="replace"):
        raise Stop(f"{hook} already exists and is not ours. Merge it by hand.")
    hooks.mkdir(parents=True, exist_ok=True)
    python, tool = Path(sys.executable).as_posix(), Path(__file__).resolve().as_posix()
    hook.write_text(f'#!/bin/sh\n{HOOK_MARK}\nexec "{python}" "{tool}" gate "$@"\n',
                    encoding="utf-8", newline="\n")
    hook.chmod(0o755)


def cmd_check(project):
    rules = load_rules(project)
    groups, outgoing = sort_files(project, rules)
    show("GOING PUBLIC", [t + ("   (public version)" if OVERLAY + t == s.relative_to(project).as_posix() else "")
                          for t, s in sorted(outgoing.items())])
    show("PRIVATE", groups["private"])
    show("NEVER PUSH (not even to the private repo)", groups["never"])
    show("UNLABELLED (blocks the build)", groups["unlabelled"])
    bad = check_outgoing(project, rules, outgoing)
    show("PROBLEMS in public files", bad)
    return groups, outgoing, bad


def show(title, items, limit=40):
    if items:
        print(f"\n{title}: {len(items)}")
        for i in items[:limit]:
            print("  " + i)
        if len(items) > limit:
            print(f"  ... and {len(items) - limit} more")


def cmd_build(project, approved):
    groups, outgoing, bad = cmd_check(project)
    if groups["unlabelled"] or bad:
        raise Stop("Label every file and fix the problems first. Nothing was written.")
    public, manifest = public_dir(project), load_manifest(project)
    if config("gateway.role", public) != "public":
        raise Stop(f"{public} is not set up. Run init first.")

    # Never overwrite or remove something this tool did not write.
    for p in listed(public):
        if p not in manifest:
            raise Stop(f"{public / p} was not made by gateway. Move it into {project / OVERLAY} or remove it.")
        if digest((public / p).read_bytes()) != manifest[p]:
            raise Stop(f"{public / p} was edited by hand. Make the change in the private folder instead.")
    removed = [p for p in manifest if p not in outgoing]
    show("WILL BE REMOVED from public", removed)
    if not approved:
        print("\nPreview only. Nothing was written. Add --approved once the list above is agreed.")
        return
    new = {}
    for target, src in outgoing.items():
        data = src.read_bytes()
        (public / target).parent.mkdir(parents=True, exist_ok=True)
        (public / target).write_bytes(data)
        new[target] = digest(data)
    for p in removed:
        (public / p).unlink(missing_ok=True)
    (project / MANIFEST).write_text(json.dumps(new, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"\nPublic folder written: {public} ({len(new)} files). Nothing was committed or pushed.")


# ---------- the gate ----------

def visibility(url):
    """'public', 'private' or 'unknown', from what a signed-out visitor sees on GitHub."""
    m = re.match(r"(?:https?://(?:[^@/]+@)?|ssh://git@|git@)github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", url)
    if not m:
        return "unknown"
    req = urllib.request.Request(f"https://github.com/{m[1]}/{m[2]}", method="HEAD",
                                 headers={"User-Agent": "pre-push-check"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return "public" if r.status == 200 else "unknown"
    except urllib.error.HTTPError as e:
        return "private" if e.code == 404 else "unknown"
    except OSError:
        return "unknown"


def tree(commit):
    """{path: blob} for one commit"""
    out = {}
    for line in git("ls-tree", "-r", "-z", commit).decode().split("\0"):
        if line:
            meta, path = line.split("\t", 1)
            mode, kind, sha = meta.split()
            out[path] = sha if kind == "blob" and mode != "120000" else None
    return out


def read_blobs(shas):
    if not shas:
        return
    raw, pos = git("cat-file", "--batch", data="\n".join(shas).encode() + b"\n"), 0
    for sha in shas:
        end = raw.index(b"\n", pos)
        size = int(raw[pos:end].split()[2])
        yield sha, raw[end + 1:end + 1 + size]
        pos = end + 1 + size + 1


def gate(remote, url, lines):
    role, project = config("gateway.role"), Path(config("gateway.project"))
    if role not in ("public", "private"):
        raise Stop("This folder is not set up. Run init again.")
    rules = load_rules(project)
    pushes = [l.split() for l in lines if l.strip()]
    tips = [p[1] for p in pushes if set(p[1]) != {"0"}]
    if not tips:
        return
    if role == "private" and url not in rules["trusted_private_remotes"]:
        seen = visibility(url)
        if seen == "public":
            raise Stop("This is the PRIVATE folder, but the GitHub repo is PUBLIC.\n"
                       "Make the repo private on GitHub, then push again.")
        if seen != "private":
            raise Stop("Could not confirm that the GitHub repo is private. Check your connection and try again.")

    manifest = load_manifest(project) if role == "public" else {}
    # Every commit being sent is checked, because a file deleted later still sits in the history.
    not_yet_sent = ["--not", f"--remotes={remote}"] if remote != url else []
    commits = git("rev-list", *tips, *not_yet_sent).decode().split()
    bad, blobs = set(), {}
    for c in dict.fromkeys(commits + tips):
        for path, sha in tree(c).items():
            if is_never(path, rules):
                bad.add(f"{path}: must never be pushed")
            if role == "public":
                if path not in manifest:
                    bad.add(f"{path}: not on the approved public list")
                if sha is None:
                    bad.add(f"{path}: is a link or nested repo")
            if sha:
                blobs.setdefault(sha, path)
    if role == "public":
        for tip in tips:
            files = {p: s for p, s in tree(tip).items() if s and p in manifest}
            data = dict(read_blobs(list(dict.fromkeys(files.values()))))
            bad |= {f"{p}: changed since you approved it" for p, s in files.items() if digest(data[s]) != manifest[p]}
    words = rules["private_words"] if role == "public" else ()
    for sha, data in read_blobs(list(blobs)):
        bad |= {f"{blobs[sha]}: {w}" for w in problems_in(data, words)}
    if bad:
        raise Stop("\n".join(f"  - {b}" for b in sorted(bad)[:30]) +
                   "\nIf the file was in an earlier commit, deleting it is not enough: the history needs cleaning.")


def main(argv):
    if len(argv) >= 3 and argv[0] == "gate":
        try:
            gate(argv[1], argv[2], sys.stdin.read().splitlines())
        except Exception as e:              # anything unexpected blocks the push
            print(f"\nGATEWAY BLOCKED THIS PUSH\n{e or type(e).__name__}\n", file=sys.stderr)
            return 1
        print("Gateway: checked, nothing private found.", file=sys.stderr)
        return 0
    if len(argv) < 2 or argv[0] not in ("init", "check", "build"):
        print(__doc__)
        return 2
    project = Path(argv[1]).resolve()
    try:
        if project.name.endswith("-public"):
            raise Stop("Point this at the private folder, not the -public one.")
        if argv[0] == "init":
            cmd_init(project)
        elif argv[0] == "check":
            cmd_check(project)
        else:
            cmd_build(project, "--approved" in argv[2:])
    except Stop as e:
        print(f"\nSTOPPED: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
