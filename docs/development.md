# Development procedures

> 日本語版は [development.ja.md](development.ja.md) を参照してください。

Procedures that analyze-loudness and analyze-spectrum (the consumers) share with this library: running a consumer's tests from a git worktree, taking test results for each commit of a pull request, driving the real app on macOS without synthesized mouse or keyboard input, making the images of a visual change, and looking into a yt-dlp download that fails. The sections after those say how this library's CI runs, how a consumer is released, how the packages of its release jobs are pinned and what its `ffmpeg-watch.yml` does. Below, `<package>` is `analyze_loudness` or `analyze_spectrum`, and `<product>` is the folder name `settings_dir()` receives (`analyze-loudness` or `analyze-spectrum`).

## Testing a consumer from a worktree

- A new worktree of a consumer has an empty `vendor/py-analyze-common`. Run `git -C <worktree> submodule update --init` first.
- The consumer's `.venv` holds an editable install of the main checkout, so run the tests with `PYTHONPATH=src <main checkout>/.venv/bin/python -m pytest` from the worktree, and print `<package>.gui.__file__` once to confirm which tree was imported.
- To test against a py-analyze-common worktree that is not committed or not merged yet, list its `src` first and the consumer's own vendor path after it: `PYTHONPATH=<shared worktree>/src:<consumer worktree>/vendor/py-analyze-common/src:src`, with absolute paths. The consumer's `src/<package>/__init__.py` inserts the vendor path at the front of `sys.path` only when it is not there already, so with the vendor path listed, the shared worktree stays in front. This reaches the Python imports only. The consumers' frontend tests load the shared files under `web/` by file path from `vendor/py-analyze-common` (`tests/frontend/test_ui.html`), so a change to those files is tested with the overlay below.
- The other way is to lay the shared worktree's files over the submodule: `rsync` the shared worktree's `src/` into the consumer worktree's `vendor/py-analyze-common/src/`. Once the shared pull request is merged, `cmp` the copies against the merge commit before `git -C <consumer worktree>/vendor/py-analyze-common checkout -f --detach <merge commit>` replaces them. Before the consumer's own pull request is opened, the submodule is back at the commit the consumer's `master` points at ([Changes that span this library and the consumers](../AGENTS.md#changes-that-span-this-library-and-the-consumers)).
- The same overlay on a consumer's `master`, with the whole shared branch in `vendor/py-analyze-common`, is the test of the state the Dependabot submodule update makes before the consumer's own change arrives.

## Per-commit test runs

Test results for each commit of a pull request (for its body) come from a tree taken out of that commit, not from the working tree:

1. `git archive <commit> | tar -x -C <dir>`
2. Read the commit's submodule pointer with `git ls-tree <commit> vendor/py-analyze-common`, make a detached py-analyze-common worktree at it, and symlink `<dir>/vendor/py-analyze-common` to that worktree
3. Run `PYTHONPATH=src <main checkout>/.venv/bin/python -m pytest` from `<dir>`. Without `PYTHONPATH=src` the `.venv`'s editable install imports the main checkout's package, not the commit's. Print `<package>.__file__` and `analyze_common.__file__` once to confirm that both come from under `<dir>`

Check `testpaths` in the commit's `pyproject.toml`. With `testpaths = ["tests"]`, the command above collects the consumer's tests under `tests/`. Without that setting, pytest can also collect tests under `vendor/py-analyze-common/`. To check which tests it collects, add `--collect-only -q` to the command. Run the tests again after a rebase.

## Probing the real app on macOS

The real GUI can be driven end to end from inside its own process: the page's own fetch and POST paths run in WKWebView, and no mouse or keyboard input is synthesized.

### Keeping the user's settings out of a probe

- On macOS `settings_dir()` builds the settings folder from `Path.home()`. Start the app with `HOME` pointing at a temp folder that holds `Library/Application Support/<product>/settings.json`, and the user's own settings file is neither read nor written.
- A probe that imports `<package>.gui` into its own process (a script that calls `gui.main()`, or a Playwright probe that serves the handler in-process) writes the real settings file as soon as the page's theme, language or titles button is pressed, because the press POSTs `/settings`. Point `gui._settings.path` at a temp file, or, before importing `gui`, replace both `analyze_common.settings.settings_dir` and `analyze_common.update.settings_dir` with a function that returns a temp folder, as `_isolated_settings` in the consumers' `tests/conftest.py` does. Assert that the store's path is under the temp folder before the page loads.
- Choose stored values opposite to the operating system's (`defaults read -g AppleInterfaceStyle`, `defaults read -g AppleLanguages`). With the same values, a capture cannot tell a stored value from the default the page takes from the operating system.

### Driving the page

- Run from source: replace `webview.start` with a function that passes a `drive` function to the real one (`lambda **kw: real_start(drive, **kw)`), then call `gui.main()`. `drive` runs outside the window's thread. After `gui._window.events.loaded.wait()` it calls `evaluate_js`, for example to put a value in `#url-input`, call `requestSubmit()` on `#analyze-form` and wait for `#results .title-row`, or to click `#theme-toggle`. `window.destroy()` closes the window.
- A built `.app` takes no `evaluate_js` from outside. Start `Contents/MacOS/<executable>` directly with only `HOME`, `TMPDIR` and `PATH=/usr/bin:/bin` in its environment, which separates it from the user's settings and from an ffmpeg outside the bundle. To operate its page, copy the `.app` and add one script of the same origin to the copy's `frontend/index.html`. The script can hand its results out by sending them to the app's `/upload` under a `.wav` name: the app writes the upload under `TMPDIR`.

### Capturing the window

- Find the window number with Quartz `CGWindowListCopyWindowInfo` by the process ID, then `screencapture -x -l<number> <output>`. The image includes the window's shadow (`-o` leaves it out) and has twice the window's size in pixels on a display with a scale of 2. The process that runs `screencapture` needs the Screen Recording permission.
- For a settled window, repeat the capture once a second until two captures are byte-identical. That does not show what the window looked like while it launched: the colors during a launch are read from the first frames.
- A window that opens under the real pointer shows a tooltip (`.tip-popup`) over the page. Hide it with CSS before the capture.
- With more than one display, choose the display with `webview.create_window(..., screen=webview.screens[i])` and record `window.devicePixelRatio`. A canvas font size includes the scale, so a value that depends on the display differs between displays.

### The README screenshots

`docs/screenshot.png` of each consumer is a capture of the real app's window made this way: dark theme, Japanese, the same source in both apps, the default window size (1200 x 900). Before taking it, confirm that the pull requests of the UI it shows are merged, or that the tree is in the same state.

### Probes whose result depends on the launch

In the real WKWebView window, the page moving to the top when the window's width changes while the URL field has the focus (`_afterResize()` in [Shared frontend scripts](architecture.md#shared-frontend-scripts-web)) happens in some launches of the same build and not in others. Run a probe of it in three or more launches per app; one launch in which the page did not move can read as "fixed".

## Before and after images of a visual change

The before and after images of a pull request that changes the look of the GUIs are drawn from a harness that puts `common.css` and the consumer's `style.css` into one page, rendered in headless Chrome. The before image uses the `common.css` of the submodule commit before the change and the after image the one after it: `common.css` defines `--danger`, `--danger-fg` and `--error`, so their difference shows only between the two versions of the submodule.

## When a yt-dlp download fails

Nothing on the way to a release downloads from YouTube, so a pinned version that cannot download is noticed only when a download fails in the app. When such a failure is reported, find out whether the version is the cause:

1. In a `.venv` with the version the failing release bundles (the pin of the consumer's `pyproject.toml` at that release's tag: the pin on master may have moved since), run a **full-length download**. `--test` (fetches only the first 10 KiB) cannot detect a 403:
   `.venv/bin/python -m yt_dlp -f bestaudio -o "<tmpdir>/%(id)s.%(ext)s" "<URL>"`
   Run it on the reported URL, and on three kinds of video: a normal video, a live archive and a Short
2. If it fails, install a candidate version with `pip install -U yt-dlp`, run the same check, and write the version that passes into the three `pyproject.toml` files, in the form `AGENTS.md` gives ([yt-dlp version pin](../AGENTS.md#yt-dlp-version-pin)). Commit py-analyze-common first; Dependabot then moves the consumers' submodule pointer ([Changes that span this library and the consumers](../AGENTS.md#changes-that-span-this-library-and-the-consumers)). In the consumers, regenerate `requirements/*.txt` in the same commit as the `pyproject.toml` change ([Pinned release dependencies](#pinned-release-dependencies)). Once the passing version is on master, `ffmpeg-watch.yml` makes the next patch release. Delete a draft Release that pins the failing version instead of publishing it

- Run this in a local `.venv`, not in CI: from GitHub's hosted runners a full-length download stops at yt-dlp's `Sign in to confirm you're not a bot` for a version and a URL that download in full from a local machine
- One 403 on one video is not yet a broken version: retry that video, and download another normal video, before concluding
- Whether a build installed the pinned version shows in its CI job log as `Collecting yt-dlp==<version>`

## CI of this library

CI (`.github/workflows/ci.yml`) runs on PRs and on pushes to main: its matrix runs on Ubuntu 24.04 (`test`) and macOS 26 (`test-macos`) with `fail-fast: false`. Each installs `pip install -e . pytest pytest-cov` on Python 3.12, runs `python -m pytest -q --cov --cov-report=xml` and hands `coverage.xml` to the job `coverage` as an artifact. The checks `test` and `test-macos` are required checks of main.

On Windows Server 2025, `test-tempdirs-windows` runs `tests/test_tempdirs.py` and two Windows-only tests. `test_windows_frozen` checks the startup flags for child processes in a bundled app. `test_the_real_display_gives_a_window_position` checks window placement against the work area of the primary display. The job passes its report to `coverage` in the same way. The branch rules for main do not require this check.

Once all three reports exist, `coverage` uploads each to Codecov with `codecov/codecov-action`, and `.github/codecov.yml` sets `codecov.notify.after_n_builds: 3`, so Codecov posts its statuses from all three reports rather than from the ones that arrived first; Codecov combines the uploads for the same commit. The job's `id-token: write` lets the uploads authenticate with GitHub's OIDC token (`use_oidc: true`), so the repository holds no Codecov token. On a pull request a failed upload fails `coverage` (`fail_ci_if_error: true`); on a push to main the step's `continue-on-error` leaves the run green. `codecov/project` is a required check of main, reported by Codecov once the three uploads have arrived; `codecov/patch` is not.

GitHub allows reruns for 30 days after the initial run. If GitHub cannot assign a runner to `test-macos`, use `gh run rerun <run-id> --failed`. GitHub reruns the failed jobs and their dependents, including `coverage`. When Ubuntu and Windows have passed, `coverage` reuses their reports alongside the new macOS report.

GitHub Actions keeps the report artifacts for 90 days (`retention-days` in `.github/workflows/ci.yml`). Codecov compares the `timestamp` that coverage.py writes into each XML file with a cutoff of 90 days ago (`codecov.max_report_age: '90d ago'` in `.github/codecov.yml`). Both limits cover the full rerun window.

## Releasing a consumer

The steps are in `AGENTS.md` ([Release procedure](../AGENTS.md#release-procedure)). What the two workflows of a release do besides those steps:

- `tag-release.yml` does nothing on a push that does not change `__version__`, and does not move a tag of the same name that already exists on another commit. Its `workflow_dispatch` handles the commit of the input `sha`, and tags it only when it is on master and CI succeeded on that commit or on a parent commit with the same tree (the head of a PR merged with the tip of master included)
- `release.yaml` also builds and releases on a tag push and on a `workflow_dispatch` on a tag (a `workflow_dispatch` on a branch only builds)

## Pinned release dependencies

The release jobs of a consumer install nothing that is resolved at build time:

- Python packages: `requirements/release.txt` (the dependencies of `pyproject.toml` and its `gui` and `dev` extras), installed with `--require-hashes --no-deps --no-build-isolation` after `requirements/release-build.txt` (the pip that installs it, and the build backends of its source distributions and of the project). The `sign-manifest` job installs only `requirements/sign-manifest.txt` (yt-dlp, which analyze_common imports) as a wheel
- Build tools: Inno Setup (Windows) is downloaded from its GitHub release and create-dmg (macOS) as GitHub's source archive of its tag, and both are checked against the SHA256 in `release.yaml` (`INNOSETUP_SHA256`, `CREATE_DMG_SHA256`)
- Not pinned: deno and the Windows ffmpeg / ffprobe, which `build.py` downloads ([Bundled ffmpeg pin](architecture.md#bundled-ffmpeg-pin-ffmpeg_release))

`requirements/*.txt` are generated by uv from `pyproject.toml` and `requirements/*.in` (uv is in the `dev` extra of `pyproject.toml`). Run the following from the consumer's root after changing the dependencies of `pyproject.toml` (the yt-dlp pin included); add `--upgrade` to the first command to take newer versions:

```bash
uv pip compile pyproject.toml --extra gui --extra dev --universal --python-version 3.12 --generate-hashes -o requirements/release.txt
uv pip compile requirements/release-build.in -c requirements/release.txt --universal --python-version 3.12 --generate-hashes -o requirements/release-build.txt
uv pip compile requirements/sign-manifest.in -c requirements/release.txt --universal --python-version 3.12 --generate-hashes -o requirements/sign-manifest.txt
```

`--python-version` is the `python-version` of `release.yaml`. The consumer's `tests/test_release_workflow.py` fails in each of these cases, so a branch that changes `pyproject.toml` without regenerating these files does not pass CI, whoever opened it:

- `requirements/release.txt` does not satisfy `pyproject.toml`
- A file was generated with other options
- uv finds no resolution for the command in a file's header with that file's own pins as constraints (a pin that breaks the requirement of another package in the file)
- uv finds a resolution with a package the file does not pin, or pins under another environment marker (the release jobs install with `--no-deps`, so it would be missing on that platform), or without one the file pins

Dependabot updates `pyobjc-core` and `pyobjc-framework-*` together in the `pyobjc` group of the consumer's `.github/dependabot.yml`.

## Automatic patch release

What the consumer's `.github/workflows/ffmpeg-watch.yml` does daily (and on `workflow_dispatch`), job by job, with no human step until the Draft Release is created. The bot merges the PRs without review.

Prerequisite:

- A GitHub App installed on the consumer's repository with the repository permissions Contents (read and write) and Pull requests (read and write), its client ID in the repository variable `FFMPEG_WATCH_APP_CLIENT_ID`, and its private key (the contents of the `.pem`) in the repository secret `FFMPEG_WATCH_APP_PRIVATE_KEY`. The token land creates carries only those two permissions. Without the variable or the secret, land fails at its first step
- The same App is installed on semnil/ffmpeg-macos-build too, which holds the same variable and secret. The consumer's `.github/workflows/ffmpeg-build-dispatch.yml` sends that repository the `repository_dispatch` event `check-upstream` daily with a token of the App limited to that repository and Contents, and that repository's `upstream.yml` opens its pull requests with the App's token (its README, section "Workflows"). Without the installation there, `ffmpeg-build-dispatch.yml` fails at its first step, and ffmpeg-macos-build checks for new upstream releases only when a person runs its `upstream.yml` by hand

The jobs, in order:

1. detect: checks out the current tip of master when the job starts, including its tags and history, then compares `build_assets/ffmpeg.json` with the latest release of semnil/ffmpeg-macos-build and BtbN's `latest` ([Bundled ffmpeg pin](architecture.md#bundled-ffmpeg-pin-ffmpeg_release)). macOS takes that release's builds, each zip checked against the SHA256 the release publishes for it when they change, and Windows takes the release's series when `latest` has it, and otherwise the newest series `latest` has from its series up to the release's. When either of them differs from the pin (a new release, or a Windows series that `latest` now has, with the release unchanged included), it makes a new pin. It makes a patch release when `__version__` equals the latest `vX.Y.Z` tag and either the pin changes this time or the current pin differs from the pin that tag released (the pin file in the tag, or, when the tag has none, the pin from when the file was first added after the tag), or the `yt-dlp==` pin of `pyproject.toml`, which Dependabot's PRs move on master ([yt-dlp version pin](../AGENTS.md#yt-dlp-version-pin)), differs from the one in that tag
2. smoke: checks out the exact commit recorded by detect, then on macOS and Windows runners, runs `tests/test_ffmpeg_binary.py` on the binaries fetched with `build.py --ffmpeg-only` using the pin from that commit, replaced by the candidate artifact when `pin_update=true`
3. land: opens in order the pin PR (`ffmpeg-watch/pin-<macOS series>-<Windows series>-<run id>-<attempt>`) and the bump-only PR (`ffmpeg-watch/bump-v<version>-<run id>-<attempt>`, `chore: update the version to vX.Y.Z`; its body names the ffmpeg series and the yt-dlp version detect read, and the yt-dlp version of the latest release when it differs), pushing and opening them and enabling their auto-merge with the GitHub App's token (the prerequisite above) and reading the PRs and runs with GITHUB_TOKEN. Each PR starts its CI (`Test 🧪`) and `dependabot-auto-merge.yml` (`auto-merge`) runs of `pull_request` and its `workflow-checks.yml` (`action-pins`) run of `pull_request_target`; once the three runs on its head commit succeed, land enables auto-merge on that commit (`gh pr merge --auto --merge --match-head-commit`) and waits for GitHub to merge the PR, which GitHub does once every required check of master's ruleset passes. `gh` merges the PR itself when it reads that the PR can already merge, and GitHub refuses to enable auto-merge on a PR whose last required check passed after `gh` read it (`Pull request is in clean status`), so land makes this call up to three times, ten seconds apart. One of the required checks, `codecov/project`, is reported by Codecov after the CI run, and `gh pr checks --required` lists only the checks already reported, so a merge made on that command's answer can come before `codecov/project` has reported, and the ruleset refuses it. After the bump's merge, `tag-release.yml` tags the merge commit when the CI run of the push to master succeeds (step 2 of the [Release procedure](../AGENTS.md#release-procedure)). GITHUB_TOKEN is not used for these PRs: a PR it opens starts no `pull_request_target` run and its `pull_request` runs wait for an approval, and the checks of runs started with `workflow_dispatch` are not counted as the required checks of master's ruleset (the merge of such a PR was refused with `3 of 3 required status checks are expected.`)
4. A person publishes the Release (step 4 of the [Release procedure](../AGENTS.md#release-procedure))

- When detect exits 3 (no address of a host accepted the connection, [Bundled ffmpeg pin](architecture.md#bundled-ffmpeg-pin-ffmpeg_release)), the detect job passes with a warning and the job `retry` dispatches `ffmpeg-watch.yml` on master with the input `detect_attempt` one higher, which runs detect on another runner; when attempt 3 exits 3, detect fails the run. A runner that cannot connect to a host can stay unable to for minutes while other runners connect
- When a PR from an earlier run (an open PR whose head is `ffmpeg-watch/`) remains, land fails without changing anything. Close or merge that PR, then run again. The branch name differs per run (run id and attempt), so a branch pushed by a run that failed before opening its PR does not collide with the next run's push (that branch stays without a PR). When only the pin PR was merged and the bump remains, the next run's detect resumes from the bump, as "the current pin differs from the pin the latest tag released". When the bump was merged but there is no tag (for example, the CI run of that push failed), the next run's detect reports the master commit that set `__version__` to that value (`release_sha`), and land passes that commit and starts `tag-release.yml`. If the tag already exists, it does nothing
- When smoke, or any of the runs of a PR (CI, auto-merge, action-pins), fails, or a run does not start within three minutes, land stops at that point and does not merge
- land fetches master for each PR's branch and compares the `build_assets/ffmpeg.json` it fetched. It fails before it pushes the pin PR's branch when that pin is not the one detect compared (detect's output `pin_blob`, the blob of the pin at the commit it checked out), so the new pin does not overwrite a pin changed on master after detect. It fails before it pushes the bump's branch when that pin is not the one smoke tested: the new pin when `pin_update=true`, otherwise the pin detect compared. Run it again after either failure: the next run's detect compares the pin on master. A pin changed on master after that fetch, while land pushes the branch or while the PR waits for its merge, is not checked, as the required checks of `master` do not require a branch to be up to date ([Releasing a consumer](../AGENTS.md#releasing-a-consumer))
- While land waits for GitHub to merge a PR, a third failed attempt to enable the auto-merge, a required check that fails, the PR closed without merging, and ten minutes without a merge each stop land. Once land has enabled a PR's auto-merge, whatever ends the land step before the PR is merged or closed (one of those stops, a command that fails, the SIGINT the runner sends the step of a cancelled job) makes the step call GitHub to turn that auto-merge off on the way out, so a check that passes later does not merge the PR; when that call fails, the step fails with the error `could not turn the auto-merge of #<number> off, so it can still merge`. On a cancelled job the runner ends the step's shell with SIGTERM 7.5 seconds after the SIGINT (actions/runner `src/Runner.Sdk/ProcessInvoker.cs`), and the step does not wait for a call still running then: if that call does not complete, the auto-merge stays on and no error is reported
