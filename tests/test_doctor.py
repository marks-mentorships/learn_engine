import socket

import pytest

from learn_engine import doctor


def require(root, block):
    path = root / "curriculum.yaml"
    path.write_text(path.read_text() + "\n" + block)


def test_no_requirements(cli):
    assert "declares no prerequisites" in cli("doctor")


def test_all_pass(cli, root, monkeypatch):
    calls = []
    monkeypatch.setattr(doctor, "run_command", lambda args, **kw: calls.append(args))
    monkeypatch.setattr(doctor.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(doctor, "_port_in_use", lambda port: False)
    monkeypatch.setenv("DEMO_KEY", "s3cret")
    require(root, 'requires:\n  python: "3.10"\n  uv: true\n  docker: true\n  ports: [8080]\n'
                  "  commands: [git]\n  env: [DEMO_KEY]\n")
    out = cli("doctor")
    assert out.count("PASS") == 6 and "FAIL" not in out and "s3cret" not in out
    assert calls[0][:2] == ["docker", "version"]


def test_failures_show_the_fix(cli, root, monkeypatch):
    def no_docker(args, **kw):
        raise RuntimeError("daemon not running")

    monkeypatch.setattr(doctor, "run_command", no_docker)
    monkeypatch.setenv("DEMO_KEY", "")
    require(root, 'requires:\n  python: "99.0"\n  docker: true\n  commands: [no-such-program-x]\n'
                  "  env: [DEMO_KEY]\n  dokcer: true\n")
    out = cli("doctor", exit_code=1)
    assert out.count("FAIL") == 5 and out.count("Fix:") == 5
    assert "daemon not running" in out


@pytest.mark.parametrize("version", [3.1, "three"])
def test_python_version_must_be_a_quoted_version(version):
    assert doctor.check_requirements({"python": version})[0][0] is False


def test_busy_port_is_found():
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        assert doctor.check_requirements({"ports": [port]})[0][0] is False
