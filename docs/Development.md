# Branches and delivery

Use one fresh branch per independent change. Keep `master` as the integrated
version. Branches use a prefix such as `feature/`, `fix/`, `docs/`, `test/`,
`refactor/` or `chore/`, followed by a lowercase, hyphenated name.

## Local Windows workflow

Start from a clean checkout with the existing Studio runtime. The helper uses the
local master as the base, even when you have a different branch checked out.

```powershell
.tools/venv/Scripts/python.exe tools/pipeline.py start fix/caption-timing
```

Review the diff, stage the intended changes and commit them on the new branch.
Run the following to validate the exact commit without moving master.

```powershell
.tools/venv/Scripts/python.exe tools/pipeline.py check
```

For a local-only repository, this command runs the full checks again and
fast-forwards master to the passing commit. It leaves the change branch intact.

```powershell
.tools/venv/Scripts/python.exe tools/pipeline.py promote
```

The helper rejects dirty checkouts, pending merges, missing commits, divergent
bases and changes to the candidate during validation. A configured remote
disables local promotion. If a check fails, correct the issue on the same branch
and commit the fix. If master moved, integrate it on your branch first.

Both commands use a temporary snapshot of the committed source. The pipeline
uses the existing Python 3.12 environment, Node.js and copies of FFmpeg,
FFprobe and yt-dlp. It runs Python test discovery, JavaScript syntax checks
and offline UI tests. Editor and social-service calls are simulated. The
optional transcription test that requires local footage skips on a clean copy.

The deliverables in `dist/` are a commit-named application ZIP and SHA-256
checksum. The ZIP includes the Studio code, launcher, dependencies list and
documentation. It excludes projects, exports, tests, local tools and model
weights. It requires the Windows runtime described in the README. Promotion
does not restart Studio, touch drafts, approve a video or publish to Instagram.
Keep Studio idle when switching branches with runtime changes.

## GitHub workflow

After a GitHub remote is connected and the workflow is pushed, open a pull
request against `master`. GitHub Actions runs **Windows checks** on the
proposed merge. A manual workflow run validates without delivery. After a
merge, a push to master validates the integrated commit again and stores the
ZIP and checksum as workflow artifacts for 30 days.

On the hosted runner only, the job prepares Python, Node and the media tools
in a disposable environment. It needs no Studio or Instagram credentials.
The workflow has read-only repository permissions and never pushes a branch.

For server-side enforcement, a repository administrator can require pull
requests, current **Windows checks**, and review before merging into master.
Those rules are separate from the workflow. Local Git commands can bypass
the helper. The project instructions direct Codex to use it for every change.
