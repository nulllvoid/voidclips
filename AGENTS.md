# VOIDCLIPS development workflow

Use a fresh Git branch for every independent change, including fixes, docs,
tests, and pipeline changes. Keep related work for one change on that branch.
Never commit directly to `master` or reuse a branch from a previous change.

1. Read the current branch, status and remotes before editing. Preserve unrelated
   work. Use a separate worktree if a checkout would disrupt someone else's changes.
2. Base each new branch on the latest integrated master. With a remote, fetch
   first and fast-forward the local base if possible. In this Windows workspace run
   `.tools/venv/Scripts/python.exe tools/pipeline.py start feature/short-description`.
   Use a descriptive `feature/`, `fix/`, `docs/`, `test/`, `refactor/` or `chore/` name.
3. Inspect the diff and commit the intended files on that branch. Keep local
   media, project data, exports, tool binaries, credentials and release ZIPs out
   of Git. Test delivery with mocks. Never publish a Reel as part of CI/CD.
4. Use `tools/pipeline.py check` for validation. For local-only promotion use
   `tools/pipeline.py promote` which repeats validation, delivers the tested
   package and advances master by fast-forward only. Leave the feature branch
   for review if requested. Never bypass a failed check, force-push or reset work.
5. With a remote, use a pull request targeting master and require the Windows
   checks on the current candidate before merging. Respect review requirements
   and authorization for external actions. Do not push directly to master.
   See `docs/Development.md` for the release path.
