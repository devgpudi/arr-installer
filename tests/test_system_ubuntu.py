"""Tests for Docker Compose v2 command detection across Debian and Ubuntu."""

from __future__ import annotations

import subprocess

import pytest

from arr_installer.system import ubuntu


def _result(
    cmd: list[str], returncode: int = 0, stdout: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(
        cmd, returncode, stdout=stdout, stderr=""
    )


def test_compose_argv_prefers_docker_compose_plugin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ubuntu.shutil, "which", lambda name: f"/usr/bin/{name}")

    def fake_run_cmd(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        return _result(cmd, 0, "Docker Compose version v2.29.0\n")

    monkeypatch.setattr(ubuntu, "run_cmd", fake_run_cmd)

    assert ubuntu.compose_argv() == ["docker", "compose"]
    assert ubuntu.is_docker_installed() is True


def test_compose_argv_falls_back_to_debian_standalone_v2(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ubuntu.shutil, "which", lambda name: f"/usr/bin/{name}")

    def fake_run_cmd(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        if cmd == ["docker", "compose", "version"]:
            return _result(cmd, 1)
        return _result(cmd, 0, "Docker Compose version v2.26.1\n")

    monkeypatch.setattr(ubuntu, "run_cmd", fake_run_cmd)

    assert ubuntu.compose_argv() == ["docker-compose"]
    assert ubuntu.is_docker_installed() is True


def test_compose_argv_rejects_legacy_compose_v1(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ubuntu.shutil, "which", lambda name: f"/usr/bin/{name}")

    def fake_run_cmd(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        if cmd == ["docker", "compose", "version"]:
            return _result(cmd, 1)
        return _result(cmd, 0, "docker-compose version 1.29.2, build unknown\n")

    monkeypatch.setattr(ubuntu, "run_cmd", fake_run_cmd)

    assert ubuntu.compose_argv() is None
    assert ubuntu.is_docker_installed() is False


def test_compose_command_raises_when_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ubuntu, "compose_argv", lambda: None)

    with pytest.raises(RuntimeError, match="Docker Compose v2"):
        ubuntu.compose_command()
