"""The image's Codex install at start (item codex-in-docker): docker/ensure-codex.sh does nothing
unless asked to, installs a missing codex with the installer it downloads, updates one that is
there, keeps it when that fails, and ends with 1 only when there is no codex. The network is a fake
`curl` on PATH, as in test_docker_claude.py."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from test_docker_claude import CURL, _executable, curl_calls

pytestmark = pytest.mark.skipif(sys.platform == "win32" or shutil.which("bash") is None,
                                reason="the image's scripts are POSIX shell, run on Linux")

SCRIPT = Path(__file__).resolve().parent.parent / "docker" / "ensure-codex.sh"

# The installer the fake curl hands out: the codex it leaves says the release it was asked for, and
# it notes what else it was given.
INSTALLER = """#!/bin/sh
echo "${CODEX_HOME-unset} ${CODEX_INSTALL_DIR-unset} $CODEX_NON_INTERACTIVE" > "$FAKE_CURL_LOG.given"
mkdir -p "$HOME/.local/bin"
printf '#!/bin/sh\\necho "codex-cli %s"\\n' "$CODEX_RELEASE" > "$HOME/.local/bin/codex"
chmod 755 "$HOME/.local/bin/codex"
"""


def run(tmp_path: Path, fails: int = 0, installer: str = INSTALLER, **variables: str) -> subprocess.CompletedProcess:
    tools = tmp_path / "tools"
    tools.mkdir(exist_ok=True)
    _executable(tools / "curl", CURL)
    (tmp_path / "installer.sh").write_text(installer)
    env = {
        "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path / "home"),
        "FAKE_CURL_LOG": str(tmp_path / "curl.log"),
        "FAKE_CURL_FAILS": str(fails),
        "FAKE_INSTALLER": str(tmp_path / "installer.sh"),
        "AGENTLOOP_CODEX": "1",
        "CODEX_INSTALL_WAITS": "0 0",
        **variables,
    }
    return subprocess.run(["sh", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("switch", ["", "0"])
def test_without_the_switch_nothing_is_done(tmp_path, switch):
    done = run(tmp_path, AGENTLOOP_CODEX=switch)
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
    assert curl_calls(tmp_path) == [] and not (tmp_path / "home").exists()


def test_a_missing_codex_is_installed_in_the_home(tmp_path):
    done = run(tmp_path, CODEX_HOME="/somewhere", CODEX_INSTALL_DIR="/elsewhere")
    assert done.returncode == 0, done.stderr
    assert "codex-cli latest installed in" in done.stdout
    [call] = curl_calls(tmp_path)
    assert call.endswith(" https://chatgpt.com/codex/install.sh")
    assert (tmp_path / "curl.log.given").read_text() == "unset unset 1\n"
    # The folder the installer was downloaded to is gone again.
    assert [p.name for p in (tmp_path / "home").iterdir()] == [".local"]


def test_a_codex_already_there_is_updated_to_the_release_named(tmp_path):
    assert run(tmp_path).returncode == 0
    done = run(tmp_path, CODEX_RELEASE="0.178.0")
    assert done.returncode == 0, done.stderr
    assert "codex-cli latest is in" in done.stdout and "codex-cli 0.178.0 installed in" in done.stdout


def test_a_codex_that_cannot_be_updated_is_kept_after_one_try(tmp_path):
    assert run(tmp_path).returncode == 0
    (tmp_path / "curl.log").unlink()
    done = run(tmp_path, fails=99)
    assert done.returncode == 0
    assert len(curl_calls(tmp_path)) == 1
    assert "could not be updated: codex-cli latest is kept" in done.stderr


def test_a_codex_that_does_not_run_is_installed_again(tmp_path):
    broken = tmp_path / "home" / ".local" / "bin" / "codex"
    broken.parent.mkdir(parents=True)
    _executable(broken, "#!/bin/sh\nexit 1\n")
    done = run(tmp_path, fails=1)
    assert done.returncode == 0, done.stderr
    assert "codex-cli latest installed in" in done.stdout and len(curl_calls(tmp_path)) == 2


def test_every_try_failing_ends_with_1_and_says_so(tmp_path):
    done = run(tmp_path, fails=99)
    assert done.returncode == 1
    assert len(curl_calls(tmp_path)) == 3 and done.stdout.count("trying again") == 2
    assert "codex could not be installed" in done.stderr and "next start tries again" in done.stderr


def test_an_installer_that_leaves_no_codex_is_a_failure(tmp_path):
    done = run(tmp_path, installer="exit 0\n", CODEX_INSTALL_WAITS="")
    assert done.returncode == 1 and "left no codex" in done.stderr
