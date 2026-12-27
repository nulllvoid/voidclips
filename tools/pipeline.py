"""Validate committed Studio source and deliver the same revision on Windows."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BRANCH = re.compile(r"(?:feature|fix|docs|test|refactor|chore)/[a-z0-9]+(?:-[a-z0-9]+)*")
BINARIES = ("ffmpeg.exe", "ffprobe.exe", "yt-dlp.exe")
APP_FILES = ("Start VOIDCLIPS.cmd", "README.md", "requirements.txt", "docs", "studio")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, encoding="utf-8").strip()


def clean():
    if git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("Commit the intended changes on a separate branch first. Working tree is dirty.")
    for state in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"):
        if (ROOT/git("rev-parse", "--git-path", state)).exists():
            raise ValueError("Finish the pending Git operation first.")


def start(name):
    if not BRANCH.fullmatch(name):
        raise ValueError("Use a fresh name such as feature/short-description or fix/caption-timing.")
    clean()
    git("switch", "-c", name, "refs/heads/master")


def candidate():
    clean()
    if git("remote"):
        raise ValueError("A remote is configured. Use a reviewed pull request to master.")
    branch = git("branch", "--show-current")
    if not BRANCH.fullmatch(branch):
        raise ValueError("Promote only from a named change branch, never from master or detached HEAD.")
    base, head = git("rev-parse", "refs/heads/master"), git("rev-parse", "HEAD")
    if head == base or git("merge-base", base, head) != base:
        raise ValueError("The branch needs new commits based on current master.")
    subprocess.run(["git", "diff", "--check", base, head], cwd=ROOT, check=True)
    return branch, base, head


def run_checks(tree):
    # Run in the extracted commit with no publisher credentials or GitHub tokens.
    allowed = {"SYSTEMROOT","WINDIR","COMSPEC","PATH","PATHEXT","TEMP","TMP","TMPDIR",
               "HOME","USERPROFILE","HOMEDRIVE","HOMEPATH","LOCALAPPDATA","APPDATA",
               "USERNAME","USER","PROGRAMFILES","PROGRAMDATA","LANG","NUMBER_OF_PROCESSORS"}
    env = {k:v for k,v in os.environ.items() if k.upper() in allowed}
    env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", HF_HUB_OFFLINE="1")
    def run(*cmd):
        print("+", *cmd, flush=True)
        subprocess.run(cmd, check=True, cwd=tree, env=env)

    if sys.version_info[:2] != (3,12):
        raise ValueError("Use the Studio Python 3.12 environment.")
    if not (tree/"tests/test_workflow.py").is_file():
        raise ValueError("Studio workflow test missing from the candidate.")
    (tree/".tools").mkdir()
    for name in BINARIES:
        shutil.copyfile(ROOT/".tools"/name, tree/".tools"/name)
    run(sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q")
    for script in sorted((tree/"studio/static").glob("*.js")):
        run("node", "--check", str(script.relative_to(tree)))
    run("node", "tests/test_ui.js")


def archive(sha, path, *files):
    git("archive", "--format=zip", "--output="+str(path), sha, "--", *files)


def package(sha, folder):
    """Export only the app source, launcher, docs and dependency list."""
    path = folder/f"voidclips-{sha}.zip"
    archive(sha, path, *APP_FILES)
    with zipfile.ZipFile(path) as z:
        required = {"studio/server.py", "studio/static/index.html", *APP_FILES[:3]}
        if not required.issubset(z.namelist()) or z.testzip():
            raise ValueError("The Studio package is missing files or failed verification.")
        for entry in z.infolist():
            if entry.is_dir() or entry.filename in APP_FILES[:3]:
                continue
            if not re.fullmatch(r"(?:studio/[\w-]+\.py|studio/static/[\w.-]+\.(?:js|html|css)|docs/[\w.-]+\.(?:md|mmd))", entry.filename):
                raise ValueError(f"Unexpected release file. Review before packaging: {entry.filename}")
    checksum = path.with_suffix(".zip.sha256")
    checksum.write_text(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n", encoding="ascii")
    return path, checksum


def pipeline(mode):
    promote = mode=="promote"
    if promote:
        before = candidate()
        branch, base, sha = before
    else:
        clean()
        sha = git("rev-parse", "HEAD")
    print(f"Testing commit {sha}", flush=True)
    dest = ROOT/"dist"
    with tempfile.TemporaryDirectory(prefix="voidclips-ci-") as tmp:
        folder=Path(tmp)
        snapshot=folder/"commit.zip"
        archive(sha,snapshot)
        with zipfile.ZipFile(snapshot) as z:
            z.extractall(folder/"source")
        run_checks(folder/"source")
        files = package(sha,folder)
        clean()
        if git("rev-parse","HEAD") != sha:
            raise ValueError("HEAD changed during validation. Test the new commit.")
        dest.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest) as stage:
            staged = [Path(shutil.copyfile(f, Path(stage)/f.name)) for f in files]
            if hashlib.sha256(staged[0].read_bytes()).hexdigest() != staged[1].read_text().split()[0]:
                raise ValueError("Package checksum failed.")
            if promote:
                if candidate()!=before:
                    raise ValueError("Branch or master changed during validation. Retry with the current base.")
                git("switch","master")
                if git("rev-parse","HEAD")!=base:
                    raise ValueError("Master changed before promotion. Recheck the candidate.")
                try:
                    git("merge","--ff-only",sha)
                except subprocess.CalledProcessError:
                    git("switch",branch)
                    raise
                if git("rev-parse","refs/heads/master")!=sha:
                    raise ValueError("Master does not point to the validated commit.")
                print(f"Promoted {branch} to master.")
            for f in staged:
                f.replace(dest/f.name)
            print("Verified package:",dest/files[0].name)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="mode",required=True)
    commands.add_parser("start",help="Branch from local master").add_argument("branch")
    commands.add_parser("check",help="Test and package the current commit")
    commands.add_parser("promote",help="Validate and fast-forward local master")
    args=parser.parse_args()
    if args.mode=="start":
        start(args.branch)
    else:
        pipeline(args.mode)


if __name__=="__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        sys.exit(f"Pipeline stopped: {exc}")
