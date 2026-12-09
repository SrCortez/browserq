"""Hermetic tests. Run: python -m unittest discover -s tests"""

import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from browserq import hook, state  # noqa: E402

A = {"pid": 101, "created": 1}
B = {"pid": 202, "created": 2}
C = {"pid": 303, "created": 3}


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.environ["BROWSERQ_HOME"] = self.dir
        self.dead = set()

    def tearDown(self):
        os.environ.pop("BROWSERQ_HOME", None)
        shutil.rmtree(self.dir, ignore_errors=True)

    def alive(self, s):
        return bool(s) and s["pid"] not in self.dead


class Queue(Base):
    def test_first_session_gets_the_browser(self):
        self.assertEqual(state.step(A, "a", self.alive)[0], "owner")

    def test_second_session_waits_in_order(self):
        state.step(A, "a", self.alive)
        self.assertEqual(state.step(B, "b", self.alive), ("waiting", 1))
        self.assertEqual(state.step(C, "c", self.alive), ("waiting", 2))
        self.assertEqual(state.step(B, "b", self.alive), ("waiting", 1))  # place kept

    def test_turn_passes_on_release(self):
        state.step(A, "a", self.alive)
        state.step(B, "b", self.alive)
        state.step(C, "c", self.alive)
        ok, _ = state.release(A, alive=self.alive)
        self.assertTrue(ok)
        self.assertEqual(state.step(C, "c", self.alive), ("waiting", 2))  # B is still first
        self.assertEqual(state.step(B, "b", self.alive)[0], "owner")

    def test_dead_holder_frees_the_browser(self):
        state.step(A, "a", self.alive)
        state.step(B, "b", self.alive)
        self.dead.add(101)
        self.assertEqual(state.step(B, "b", self.alive)[0], "owner")

    def test_dead_waiter_leaves_the_queue(self):
        state.step(A, "a", self.alive)
        state.step(B, "b", self.alive)
        state.step(C, "c", self.alive)
        self.dead.add(202)
        self.assertEqual(state.step(C, "c", self.alive), ("waiting", 1))

    def test_release_refuses_another_sessions_lock(self):
        state.step(A, "a", self.alive)
        ok, msg = state.release(B, alive=self.alive)
        self.assertFalse(ok)
        self.assertIn("another session", msg)
        self.assertTrue(state.release(B, force=True, alive=self.alive)[0])

    def test_recycled_pid_is_not_the_owner(self):
        state.step(A, "a", self.alive)
        impostor = {"pid": 101, "created": 99}
        self.assertEqual(state.step(impostor, "x", self.alive), ("waiting", 1))


class Hook(Base):
    def ev(self, tool, **inp):
        return {"tool_name": "mcp__claude-in-chrome__" + tool, "tool_input": inp}

    def test_other_tools_pass(self):
        self.assertTrue(hook.decide({"tool_name": "Bash"}, session=A, holder=None)[0])
        self.assertTrue(hook.decide({"tool_name": "mcp__Claude_Browser__navigate"}, session=A, holder=None)[0])

    def test_reads_pass_without_lock(self):
        self.assertTrue(hook.decide(self.ev("read_page"), session=A, holder=None)[0])
        self.assertTrue(hook.decide(self.ev("computer", action="screenshot"), session=A, holder=None)[0])

    def test_write_needs_the_lock(self):
        ok, reason = hook.decide(self.ev("computer", action="left_click"), session=A, holder=None)
        self.assertFalse(ok)
        self.assertIn("acquire", reason)

    def test_write_by_holder_passes(self):
        holder = {"session": A, "task": "a"}
        self.assertTrue(hook.decide(self.ev("navigate", url="x"), session=A, holder=holder)[0])

    def test_write_by_other_session_is_blocked(self):
        holder = {"session": A, "task": "a"}
        ok, reason = hook.decide(self.ev("navigate", url="x"), session=B, holder=holder)
        self.assertFalse(ok)
        self.assertIn("another session", reason)

    def test_unknown_tool_takes_the_strict_path(self):
        self.assertFalse(hook.decide(self.ev("brand_new_tool"), session=A, holder=None)[0])

    def test_unmapped_profile_is_blocked_when_a_map_exists(self):
        holder = {"session": A, "task": "a"}
        known = {"dev-1": {"label": "Work"}}
        self.assertFalse(hook.decide(self.ev("select_browser", deviceId="dev-2"), A, holder, known)[0])
        self.assertTrue(hook.decide(self.ev("select_browser", deviceId="dev-1"), A, holder, known)[0])

    def test_bad_json_blocks(self):
        self.assertEqual(hook.main("not json"), 2)

    def test_main_allows_reads(self):
        self.assertEqual(hook.main(json.dumps(self.ev("read_page"))), 0)


class Profiles(Base):
    def test_set_and_read(self):
        state.set_profile("dev-1", "Work", "client dashboards", "2026-12-08")
        self.assertEqual(state.profiles()["dev-1"]["purpose"], "client dashboards")


if __name__ == "__main__":
    unittest.main()


# --- hook_guard: fail closed -------------------------------------------------
import subprocess as _sp, shutil as _sh, tempfile as _tf, pathlib as _pl

_ROOT = _pl.Path(__file__).resolve().parent.parent


def _guard(stdin, guard_path, env_home):
    env = dict(os.environ, BROWSERQ_HOME=env_home, BROWSERQ_SESSION=str(os.getpid()))
    return _sp.run([sys.executable, str(guard_path)], input=stdin, capture_output=True,
                   text=True, env=env, cwd=_tf.gettempdir())


def test_guard_blocks_without_lock(tmp_path):
    r = _guard('{"tool_name":"mcp__claude-in-chrome__tabs_create_mcp","tool_input":{}}',
               _ROOT / "hook_guard.py", str(tmp_path))
    assert r.returncode == 2


def test_guard_blocks_bad_json(tmp_path):
    r = _guard("not json", _ROOT / "hook_guard.py", str(tmp_path))
    assert r.returncode == 2


def test_guard_blocks_when_package_missing(tmp_path):
    lone = tmp_path / "lone"
    lone.mkdir()
    _sh.copy(_ROOT / "hook_guard.py", lone / "hook_guard.py")  # no browserq next to it
    r = _guard('{"tool_name":"mcp__claude-in-chrome__tabs_create_mcp","tool_input":{}}',
               lone / "hook_guard.py", str(tmp_path))
    assert r.returncode == 2
    assert "could not run" in r.stderr


def test_version_flag(capsys):
    import pytest
    import browserq
    from browserq import cli
    with pytest.raises(SystemExit):
        cli.main(["--version"])
    assert browserq.__version__ in capsys.readouterr().out
