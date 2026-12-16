"""Run Compose build with Git-aware build arguments (no git in the image)."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
version = (ROOT / "VERSION").read_text().strip()
subprocess.run([sys.executable, "scripts/sync-version.py"], cwd=ROOT, check=True)
def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
try:
    revision = git("rev-parse", "HEAD")
    dirty = "true" if git("status", "--porcelain", "--untracked-files=normal") else "false"
except (OSError, subprocess.CalledProcessError):
    revision, dirty = "", "unknown"
# Compose global flags (for example -f compose.watari.yaml --profile managed) precede build.
subprocess.run(["docker","compose",*sys.argv[1:],"build",
                "--build-arg",f"PROJECT_VERSION={version}","--build-arg",f"VCS_REVISION={revision}",
                "--build-arg",f"VCS_DIRTY={dirty}"],cwd=ROOT,check=True)
