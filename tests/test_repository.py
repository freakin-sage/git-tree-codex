"""Exercise the panel's mutation boundary against real, disposable Git worktrees."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/git-tree/scripts"))
from repository import Repository, GitError


class PanelTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        env.start()
        self.addCleanup(env.stop)
        self.root = Path(temp.name).resolve()
        self.repo = Repository(self.root)
        self.git = self.repo.git
        self.state = self.repo.state
        self.act("init")
        self.git("config", "user.name", "Panel Test")
        self.git("config", "user.email", "test@example.com")
        self.base = self.commit("file", "base")

    def act(self, action, **fields):
        return self.repo.action(dict(action=action, version=self.state()["version"], **fields))

    def commit(self, name, text):
        (self.root / name).write_text(text)
        self.act("commit", message=text)
        return self.git("rev-parse", "HEAD")

    def move(self, target, oid, **fields):
        self.act("go", target=target, oid=oid, **fields)

    def test_round_trip_and_stale_selection(self):
        tip = self.commit("file", "changed")
        file = self.root / "file"
        file.write_text("staged")
        self.git("add", "file")
        file.write_text("working")
        new = self.root / "extra"
        new.write_text("untracked")
        stale = self.state()["version"]
        new.write_text("new content")
        with self.assertRaises(GitError):
            self.repo.action(dict(version=stale, action="commit", message="stale"))
        self.move("main", self.base, choice="save")
        self.assertEqual(self.state()["saved"], [tip])
        self.assertFalse(new.exists())
        self.move("main", tip)
        self.assertEqual(self.git("show", ":file"), "staged")
        self.assertEqual(file.read_text(), "working")
        self.assertEqual(new.read_text(), "new content")
        self.assertFalse(self.state()["saved"])

    def test_replay_conflict_and_success(self):
        middle = self.commit("file", "two")
        tip = self.commit("file", "three")
        self.move("main", middle)
        with self.assertRaises(GitError):
            self.act("remove")
        self.assertEqual(self.git("rev-parse", "HEAD"), middle)
        self.assertEqual(self.git("rev-parse", "main"), tip)
        self.assertFalse(self.state()["dirty"])
        self.move("main", tip)
        self.act("remove")
        self.commit("other", "four")
        self.move("main", middle)
        self.act("remove")
        self.assertEqual(self.git("rev-parse", "main^"), self.base)
        self.assertEqual((self.root / "other").read_text(), "four")
        self.assertEqual((self.root / "file").read_text(), "base")

    def test_ignored_file_survives_removal(self):
        file = self.root / "file"
        file.unlink()
        self.act("commit", message="delete file")
        tip = self.git("rev-parse", "HEAD")
        (self.root / ".git/info/exclude").write_text("/file\n")
        file.write_text("local data")
        with self.assertRaises(GitError):
            self.act("remove")
        self.assertEqual(file.read_text(), "local data")
        self.assertEqual(self.git("rev-parse", "HEAD"), tip)
        self.assertFalse(self.state()["detached"])

    def test_disallow_orphaning_saved_work(self):
        self.act("branch", name="side")
        tip = self.commit("side", "new")
        (self.root / "file").write_text("draft")
        self.move("main", self.base, choice="save")
        with self.assertRaises(GitError):
            self.act("delete", name="side")
        self.move("side", tip)
        self.assertEqual((self.root / "file").read_text(), "draft")

    def test_merge_with_same_named_tag_and_undo(self):
        self.git("tag", "main")
        self.git("tag", "topic")
        self.act("branch", name="topic")
        tip = self.commit("other", "side commit")
        self.move("main", self.base)
        self.assertEqual(self.state()["branch"], "main")
        self.act("merge", name="topic")
        self.assertEqual(self.git("rev-parse", "HEAD^2"), tip)
        self.act("remove")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertEqual(self.git("rev-parse", "refs/heads/topic"), tip)

    def test_conflict_cancel_and_promote(self):
        self.act("branch", name="topic")
        tip = self.commit("file", "theirs")
        self.move("main", self.base)
        mine = self.commit("file", "ours")
        self.act("merge", name="topic")
        self.assertTrue(self.state()["merging"])
        self.act("abort")
        self.assertFalse(self.state()["dirty"])
        self.act("promote", name="topic")
        self.assertEqual(self.git("rev-parse", "old-main"), mine)
        self.assertEqual(self.git("rev-parse", "main"), tip)
        self.assertEqual(self.state()["branch"], "old-main")
        self.act("promote", name="old-main")
        self.assertEqual(self.git("rev-parse", "old-main-2"), tip)
        self.assertEqual(self.state()["branch"], "main")

    def test_remote_refresh(self):
        with tempfile.TemporaryDirectory() as folder:
            remote = Repository(folder)
            remote.git("init", "-b", "main")
            remote.git("config", "user.name", "Remote Test")
            remote.git("config", "user.email", "test@example.com")
            remote.git("commit", "--allow-empty", "-m", "remote root")
            remote.git("branch", "side")
            self.git("remote", "add", "origin", folder)
            self.act("fetch")
            self.assertEqual(len(self.state()["refs"]), 1)
            self.assertEqual(len(self.state(True)["refs"]), 3)
            remote.git("branch", "-d", "side")
            self.act("fetch")
            self.assertEqual(len(self.state(True)["refs"]), 2)
