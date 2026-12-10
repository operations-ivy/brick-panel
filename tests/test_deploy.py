"""deploy/deploy, run for real against throwaway git repos: a bare "origin"
standing in for GitHub, a clone standing in for the Pi, and sudo replaced by a
recorder. Each commit carries a test that passes, so every commit deploys."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PASSING_TEST = "def test_ok():\n    pass\n"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


class Pi:
    def __init__(self, tmp: Path):
        self.origin, self.work, self.device = tmp / "origin.git", tmp / "work", tmp / "device"
        self.config, self.state, self.log = tmp / "config", tmp / "state", tmp / "commands.log"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True)
        subprocess.run(["git", "clone", "-q", str(self.origin), str(self.work)], check=True, capture_output=True)
        for key, value in (("user.email", "t@example.com"), ("user.name", "t")):
            git(self.work, "config", key, value)
        (self.work / "deploy").mkdir()
        shutil.copy2(ROOT / "deploy" / "deploy", self.work / "deploy" / "deploy")
        (self.work / "test_it.py").write_text(PASSING_TEST)
        self.count = 0
        self.commit("first")
        subprocess.run(["git", "clone", "-q", str(self.origin), str(self.device)], check=True, capture_output=True)
        self.env_file = self.config / "brick-panel" / "env"
        self.env_file.parent.mkdir(parents=True)
        self.bin = tmp / "bin"
        self.bin.mkdir()
        (self.bin / "sudo").write_text(f'#!/bin/sh\necho "sudo $*" >> {self.log}\n')
        (self.bin / "sudo").chmod(0o755)

    def commit(self, message: str, branch: str = "main") -> str:
        if branch != "main":
            git(self.work, "checkout", "-q", "-B", branch)
        self.count += 1
        (self.work / "COMMIT").write_text(f"{self.count} {message}\n")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", message)
        git(self.work, "push", "-q", "origin", f"HEAD:{branch}")
        sha = git(self.work, "rev-parse", "HEAD")
        if branch != "main":
            git(self.work, "checkout", "-q", "main")
        return sha

    def follow(self, branch: str) -> None:
        self.env_file.write_text(f"BRICK_PANEL_DEPLOY_BRANCH={branch}\nBRICK_PANEL_NAMES=kept\n")

    def deploy(self) -> subprocess.CompletedProcess[str]:
        """Run the Pi's copy of deploy/deploy; a non-zero exit is an outcome the tests read, not an error."""
        env = {
            **os.environ,
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "XDG_CONFIG_HOME": str(self.config),
            "XDG_STATE_HOME": str(self.state),
        }
        return subprocess.run([str(self.device / "deploy" / "deploy")], capture_output=True, text=True, env=env)

    @property
    def head(self) -> str:
        return git(self.device, "rev-parse", "HEAD")


@pytest.fixture
def pi(tmp_path: Path) -> Pi:
    return Pi(tmp_path)


def test_a_new_commit_on_main_is_deployed_and_the_server_restarted(pi):
    sha = pi.commit("second")
    result = pi.deploy()
    assert result.returncode == 0, result.stderr
    assert pi.head == sha
    assert "sudo systemctl try-restart brick-panel.service" in pi.log.read_text()


def test_a_deleted_trial_branch_falls_back_to_main_for_good(pi):
    # A trial merged and its branch deleted used to leave the Pi on the trial's
    # last commit until someone reset the branch by hand (2026-12-09).
    pi.commit("try me", branch="trial")
    pi.follow("trial")
    assert pi.deploy().returncode == 0
    git(pi.work, "push", "-q", "origin", "--delete", "trial")
    main = pi.commit("merged")
    result = pi.deploy()
    assert result.returncode == 0, result.stderr
    assert "branch 'trial' is gone from GitHub" in result.stderr
    assert pi.head == main
    assert pi.env_file.read_text() == "BRICK_PANEL_DEPLOY_BRANCH=main\nBRICK_PANEL_NAMES=kept\n"


def test_no_main_on_github_stays_put(pi):
    before = pi.head
    git(pi.origin, "branch", "-m", "main", "renamed")
    result = pi.deploy()
    assert result.returncode == 1
    assert "no branch 'main'" in result.stderr
    assert pi.head == before
