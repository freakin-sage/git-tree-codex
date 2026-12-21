"""Worktree-scoped Git operations for the desktop map."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile


class GitError(Exception):
    pass


def run(folder, *args, optional=False, timeout=60):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0",
           "GIT_EDITOR": "true", "LC_ALL": "C"}
    try:
        result = subprocess.run(["git", "-C", str(folder), *args], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                stdin=subprocess.DEVNULL, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise GitError("Git timed out. Review the repository before retrying.")
    if result.returncode:
        if optional:
            return ""
        detail = (result.stderr or result.stdout).decode(errors="replace")
        raise GitError(detail.strip()[-1600:] or "Git could not complete that action.")
    return result.stdout.decode(errors="replace").rstrip("\n")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def identities(commits, branches):
    # Claim first-parent lines before assigning merged histories with deleted refs.
    owner = {}
    parents = {c["id"]: c["parents"] for c in commits}
    for branch in branches:
        oid = branch["tip"]
        while oid in parents and oid not in owner:
            owner[oid] = branch["key"]
            oid = next(iter(parents[oid]), None)
    for c in commits:
        for parent in c["parents"]:
            owner.setdefault(parent, owner[c["id"]])
    return owner


class Repository:
    def __init__(self, folder):
        self.root = Path(folder).resolve(strict=True)
        if not self.root.is_dir():
            raise GitError("Choose a project directory.")
        self.history_key = None
        self.primary = ""

    def git(self, *args, **kwargs):
        return run(self.root, *args, **kwargs)

    def locate(self):
        top = self.git("rev-parse", "--show-toplevel", optional=True)
        if not top:
            if (self.root / ".git").exists() or self.git("rev-parse", "--git-dir", optional=True):
                raise GitError("Open a readable Git working tree.")
            return False
        self.root = Path(top)
        self.directory = Path(self.git("rev-parse", "--absolute-git-dir"))
        self.visit = self.directory / "git-tree-visit"
        return True

    def history(self, refs):
        tips = list(dict.fromkeys(r["tip"] for r in refs if r["tip"]))
        if tips != self.history_key:
            commits = []
            if tips:
                raw = self.git("log", "--date-order", "--format=%H%x00%P%x00%s",
                               "--no-show-signature", *tips, "--")
                for line in raw.split("\n"):
                    oid, parents, message = line.split("\0", 2)
                    commits.append(dict(id=oid, parents=parents.split(), message=message))
            self.commits = commits
            self.history_key = tips
        return self.commits

    def state(self, remote=False):
        if not self.locate():
            return dict(folder=str(self.root), repo=False, version="empty")
        current = self.git("symbolic-ref", "--quiet", "HEAD", optional=True).removeprefix("refs/heads/")
        head = self.git("rev-parse", "--verify", "HEAD", optional=True)
        local, tracking, saved = {}, {}, {}
        default = ""
        raw = self.git("for-each-ref", "--format=%(refname) %(objectname) %(symref)",
                       "refs/heads", "refs/remotes", "refs/git-tree/parked")
        for line in raw.splitlines():
            path, oid, sym = line.split(" ", 2)
            if path.startswith("refs/heads/"):
                local[path[11:]] = oid
            elif path.startswith("refs/git-tree/parked/"):
                saved[path.rsplit("/", 1)[1]] = oid
            elif sym:
                if not default or path == "refs/remotes/origin/HEAD":
                    default = sym.split("/", 3)[-1]
            else:
                tracking[path[13:]] = oid
        if current and not head:
            local[current] = ""
        main = next((n for n in ("main", default, "master", "trunk", self.primary, current) if n in local),
                    next(iter(local), ""))
        self.primary = main
        branch = current
        if not current and self.visit.is_file():
            old, _, name = self.visit.read_text().partition("\n")
            if old == head and name in local:
                branch = name
        refs = [dict(name=n, key=n, tip=local[n], remote=False)
                for n in sorted(local, key=lambda n: n != main)]
        if head and not branch:
            refs.append(dict(name="Detached HEAD", key=":head", tip=head, remote=False))
        if remote:
            refs.extend(dict(name=n, key=":"+n, tip=tip, remote=True) for n, tip in tracking.items())
        commits = self.history(refs)
        if branch and head and not current and not any(c["id"] == head for c in commits):
            branch = ""
            refs.append(dict(name="Detached HEAD", key=":head", tip=head, remote=False))
            commits = self.history(refs)
        owners = identities(commits, refs)
        status = self.git("status", "--porcelain=v1", "-z", "--untracked-files=all")
        changes = []
        for item in status.split("\0"):
            if not item:
                continue
            try:
                stat = (self.root / item[3:]).lstat()
                changes.append((stat.st_mtime_ns, stat.st_size))
            except (OSError, ValueError):
                pass
        merging = (self.directory / "MERGE_HEAD").exists()
        busy = any((self.directory / p).exists() for p in (
            "rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD", "REVERT_HEAD",
            "BISECT_START", "sequencer", "index.lock"))
        remotes = self.git("remote").splitlines()
        origin = "origin" if "origin" in remotes else next(iter(remotes), "")
        differs = bool(origin) and {n: oid for n, oid in local.items() if oid} != {
            n[len(origin)+1:]: oid for n, oid in tracking.items() if n.startswith(origin+"/")}
        version = digest([str(self.root), raw, current, branch, main, head, status, changes,
                          merging, busy, remotes, remote])
        return dict(repo=True, folder=str(self.root), version=version, head=head,
                    branch=branch, detached=not current, main=main, refs=refs,
                    commits=commits, owners=owners, saved=list(saved), dirty=bool(status),
                    merging=merging, busy=busy, origin=origin, differs=differs,
                    removeReason=self.remove_reason(head, branch, local, commits, status, saved))

    def remove_reason(self, head, branch, local, commits, status, saved):
        if status:
            return "Commit your changes first."
        if not head or not branch:
            return "Select a local branch first."
        parents = {c["id"]: c["parents"] for c in commits}
        if not parents.get(head):
            return "The first commit must stay."
        if len(parents[head]) > 1 and local[branch] != head:
            return "Only a merge at the branch tip can be removed."
        if any(name != branch and tip == head for name, tip in local.items()):
            return "Another branch starts here."
        def reachable(tips):
            seen = set()
            stack = list(tips)
            while stack:
                oid = stack.pop()
                if oid and oid not in seen:
                    seen.add(oid)
                    stack.extend(parents.get(oid, ()))
            return seen

        outside = reachable(local.values()) - reachable([local[branch]])
        if any(head in parents[child] for child in outside):
            return "A branch forks directly from here."
        oid = local[branch]
        while oid and oid != head:
            if oid in saved:
                return "Restore saved changes on later commits first."
            oid = next(iter(parents.get(oid, [])), "")
        if not oid:
            return "Remove this commit from its original branch."
        if head in saved:
            return "Restore this commit's saved changes first."
        return ""

    def checked_name(self, name):
        if not name or name.startswith("-") or self.git("check-ref-format", "--branch", name) != name:
            raise GitError("Choose a valid branch name.")
        return name

    def commit(self, state, data):
        message = data.get("message", "").strip()
        if not state["dirty"] or not message:
            raise GitError("A message and changes are required.")
        self.git("var", "GIT_AUTHOR_IDENT")
        self.git("var", "GIT_COMMITTER_IDENT")
        if state["detached"]:
            self.git("switch", "-c", self.checked_name(data.get("name", "")))
        try:
            self.git("add", "-A", "--", ".")
            self.git("commit", "-m", message)
        except GitError as exc:
            raise GitError(f"Commit failed. Review the current branch and staged changes. {exc}")
        return "Committed all changes."

    def park(self, oid):
        if not oid:
            raise GitError("Make the first commit before moving away.")
        ref = "refs/git-tree/parked/" + oid
        if self.git("rev-parse", "--verify", ref, optional=True):
            raise GitError("Changes are already saved here. Commit the current changes first.")
        before = self.git("rev-parse", "--verify", "refs/stash", optional=True)
        self.git("stash", "push", "--include-untracked", "-m", "git-tree " + oid)
        stash = self.git("rev-parse", "--verify", "refs/stash")
        if stash == before or self.git("rev-parse", stash+"^") != oid:
            raise GitError("Could not set aside changes. Check git stash list.")
        self.git("update-ref", ref, stash, "")
        if self.git("rev-parse", "refs/stash") == stash:
            self.git("stash", "drop", "stash@{0}")

    def restore(self, oid):
        ref = "refs/git-tree/parked/" + oid
        stash = self.git("rev-parse", "--verify", ref, optional=True)
        if not stash:
            return ""
        try:
            self.git("stash", "apply", "--index", stash)
        except GitError as exc:
            raise GitError(f"Saved work is still in {ref}. Review the files. {exc}")
        self.git("update-ref", "-d", ref, stash)
        return " Restored your saved changes."

    def checkout(self, name, oid, tip):
        if oid == tip:
            self.git("checkout", "--no-overwrite-ignore", name, "--")
            self.visit.unlink(missing_ok=True)
        else:
            self.git("checkout", "--no-overwrite-ignore", "--detach", oid)
            self.visit.write_text(oid + "\n" + name)

    def move(self, state, data, local):
        oid = data.get("oid")
        name = data.get("target")
        if not oid or name not in local or (
                state["owners"].get(oid) != name and local[name] != oid):
            raise GitError("Select a local commit or branch.")
        if state["dirty"]:
            if data.get("choice") == "commit":
                self.commit(state, data)
                if not state["detached"]:
                    local[state["branch"]] = self.git("rev-parse", "HEAD")
            elif data.get("choice") == "save":
                self.park(state["head"])
            else:
                raise GitError("Choose how to handle uncommitted work.")
        try:
            if self.git("status", "--porcelain"):
                raise GitError("Pending changes remain. Review your working tree before moving.")
            self.checkout(name, oid, local[name])
        except GitError:
            if data.get("choice") == "save" and self.git("rev-parse", "HEAD") == state["head"]:
                self.restore(state["head"])
            raise
        return f"Moved to {name} at {oid[:7]}." + self.restore(oid)

    def promote(self, name, main, local):
        old = "old-main"
        count = 2
        while old in local:
            old = f"old-main-{count}"
            count += 1
        self.git("branch", "-m", main, old)
        try:
            self.git("branch", "-m", name, "main")
        except GitError:
            self.git("branch", "-m", old, main)
            raise
        if self.visit.exists():
            oid, _, branch = self.visit.read_text().partition("\n")
            self.visit.write_text(oid + "\n" + {main: old, name: "main"}.get(branch, branch))
        return f"Promoted {name}. Previous main is {old}."

    def protect_saved(self, state, name, replacement=None):
        if not state["saved"]:
            return
        others = [r["tip"] for r in state["refs"] if r["tip"] and
                  not r["key"].startswith(":") and r["key"] != name]
        if replacement:
            others.append(replacement)
        lost = self.git("rev-list", "refs/heads/" + name, "--not", *others).splitlines()
        if set(lost).intersection(state["saved"]):
            raise GitError("Restore the saved changes on this branch first.")

    def remove(self, state, tip):
        if state["removeReason"]:
            raise GitError(state["removeReason"])
        head, branch = state["head"], state["branch"]
        parent = self.git("rev-parse", head+"^1")
        replacement = parent
        if head != tip:
            # Replay on a disposable worktree. Only a successful replay can update the real ref.
            with tempfile.TemporaryDirectory(prefix="git-tree-") as tmp:
                path = Path(tmp) / "replay"
                self.git("worktree", "add", "--quiet", "--detach", str(path), tip)
                try:
                    run(path, "-c", "rebase.updateRefs=false", "-c", "rerere.enabled=false",
                        "rebase", "--rebase-merges", "--empty=keep", "--onto", parent, head, tip)
                    replacement = run(path, "rev-parse", "HEAD")
                except GitError as exc:
                    raise GitError("Removal cancelled. Later commits could not be replayed. " + str(exc))
                finally:
                    self.git("worktree", "remove", "--force", str(path))
        self.protect_saved(state, branch, replacement)
        if state["detached"]:
            # Git refuses to attach if another worktree has claimed this branch.
            self.checkout(branch, tip, tip)
        if self.git("rev-parse", "HEAD") != tip or self.git("status", "--porcelain"):
            raise GitError("Branch changed during replay. Refresh the map.")
        try:
            self.git("checkout", "--no-overwrite-ignore", "--detach", replacement)
            self.git("update-ref", "-m", "git-tree: remove " + head, "refs/heads/" + branch,
                     replacement, tip)
        finally:
            self.git("checkout", "--no-overwrite-ignore", branch, "--")
        latest = self.git("rev-parse", "HEAD")
        return f"Removed {head[:7]} from {branch}." + self.restore(latest)

    def action(self, data):
        # Serialize panels across worktrees sharing refs and the stash.
        lock = self.root
        if self.locate():
            lock = self.root / self.git("rev-parse", "--git-common-dir")
        fd = os.open(lock, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            state = self.state(data.get("remote", False))
            if state["version"] != data.get("version"):
                raise GitError("Repository changed. Review the updated map and try again.")
            return self.execute(state, data)
        finally:
            os.close(fd)

    def execute(self, state, data):
        action = data["action"]
        if not state["repo"]:
            if action != "init":
                raise GitError("Create a repository first.")
            self.git("init", "-b", "main")
            return "Created a repository on main."
        if state["busy"]:
            raise GitError("Finish the current Git operation first.")
        if state["merging"]:
            if action == "abort":
                self.git("merge", "--abort")
                return "Merge cancelled."
            if action == "finish" and not self.git("ls-files", "-u"):
                self.git("commit", "--no-edit")
                return "Merge completed."
            raise GitError("Resolve and stage the conflicts or cancel the merge.")
        local = {r["key"]: r["tip"] for r in state["refs"] if not r["key"].startswith(":")}
        branch, main = state["branch"], state["main"]
        name = data.get("name", "")
        if action == "fetch" and state["origin"]:
            self.git("fetch", "--prune", "--refmap=", "--no-tags", "--no-recurse-submodules", "--no-write-fetch-head",
                     "--", state["origin"], "+refs/heads/*:refs/remotes/"+state["origin"]+"/*")
            return "Refreshed remote branches."
        if action == "go":
            return self.move(state, data, local)
        if action == "commit":
            return self.commit(state, data)
        if action == "branch":
            self.git("switch", "-c", self.checked_name(name))
            return f"Switched to {name}."
        if action == "restore" and state["head"] in state["saved"] and not state["dirty"]:
            return self.restore(state["head"]).strip()
        if action == "remove":
            return self.remove(state, local.get(branch))
        if name not in local or not local[name]:
            raise GitError("Choose an existing local branch.")
        if action == "merge" and branch != name and not state["dirty"] and not state["detached"]:
            try:
                self.git("merge", "--no-ff", "--no-edit", "--no-overwrite-ignore", "--", "refs/heads/" + name)
            except GitError:
                if (self.directory / "MERGE_HEAD").exists():
                    return "Merge paused. Resolve the conflicts or cancel."
                raise
            return "Already up to date." if self.git("rev-parse", "HEAD") == state["head"] else f"Merged {name}."
        if action == "promote" and name != main:
            return self.promote(name, main, local)
        if action == "delete" and name not in (main, branch):
            self.protect_saved(state, name)
            self.git("branch", "-D", "--", name)
            return f"Deleted {name}."
        raise GitError("That action is unavailable in the current state.")
