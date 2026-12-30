# py-analyze-common

A utility library shared by analyze-loudness / analyze-spectrum. What the two apps have in common as desktop apps is in `docs/architecture.md`, and their security measures and accepted risks in `docs/security-model.md`.

## Documentation languages

- **Override of the language rule in the global rules' `rules-documents.md`**: this file is written entirely in English, `LICENSE` is English only, and the README and the documents under `docs/` are maintained in both English and Japanese (`README.md` and `README.ja.md`, `docs/auto-update.md` and `docs/auto-update.ja.md`, `docs/development.md` and `docs/development.ja.md`, `docs/architecture.md` and `docs/architecture.ja.md`, and `docs/security-model.md` and `docs/security-model.ja.md`, kept section for section, with the Japanese file under the same headings as the English one)

## Project structure

The map of every file (workflows, documents, modules of `src/analyze_common/`, `web/`, `installer/`, tests) with what each holds is in `docs/architecture.md`, section "Project structure". Read it before adding, moving or looking for a file.

## Public API

`__all__` in `src/analyze_common/__init__.py` is the single source; only the names in it are public. Before adding, removing or changing a public name, read the table of every public name, its module and what it does in `docs/architecture.md`, section "Public API".

## Usage

Placed at `vendor/py-analyze-common` as a git submodule. The consumer's `__init__.py` does `sys.path.insert(0, vendor/py-analyze-common/src)` and imports it. Not listed in pyproject.toml.

## Tests

```bash
python3 -m venv .venv
.venv/bin/pip install -e . pytest pytest-cov
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q --cov --cov-report=term-missing  # with line and branch coverage of src/analyze_common, without testing/, which the consumers' tests run ([tool.coverage.run] in pyproject.toml)
```

`tests/` reads `analyze_common` with a normal import, so `pip install -e .` (or `PYTHONPATH=src`) is needed. `test_update_manifest.py` skips when the `openssl` on PATH cannot create Ed25519 keys (the LibreSSL 3.3 that ships with macOS cannot; put Homebrew's `openssl@3` first on PATH). macOS-only tests (`hdiutil` / `renamex_np` / `ps`) skip on other OSes, and the tests of a real `terminate:` in `test_window.py` and `test_programs.py` also skip without `pyobjc-framework-Cocoa`, which CI installs on macOS.

The procedures the consumers share with this library (testing a consumer from a worktree, test runs for each commit of a pull request, probing the real app on macOS) are in `docs/development.md` (Japanese: `docs/development.ja.md`).

CI (`.github/workflows/ci.yml`) runs on PRs and on pushes to main. The checks `test` (Ubuntu), `test-macos` and `codecov/project` are required checks of main; `test-tempdirs-windows` and `codecov/patch` are not. Before changing `ci.yml` or `.github/codecov.yml`, or re-running a failed `coverage` job, read `docs/development.md`, section "CI of this library".

## Design decisions

The sections below hold the rules for each part of the library and of a consumer, and name the document that says how the part works today.

How the modules below work is in `docs/architecture.md`, under "How the modules work" (Japanese: `docs/architecture.ja.md`). Before changing one of them, read its section there:

- `subprocess_kwargs()`: "subprocess_kwargs() returns a new dict every time"
- `programs.py`, `run_ffmpeg()` and the programs yt-dlp starts: "ffmpeg ends with the app (run_ffmpeg)"
- `is_dark_mode()` on Linux: "Dark mode detection priority (Linux)"
- `sanitize_filename()`: "sanitize_filename() replaces control characters"
- `compute_middle()`: "compute_middle()"
- `server.py` (`GuiHandler`) and `window.py`: "GUI server (server)". Descriptions in pywebview's `file_types` use only letters, digits, underscores and spaces: `parse_file_type()` raises `ValueError` on anything else
- `web/` (the order a page loads the shared scripts in, what each function of `ui.js` does, what `common.css` styles): "Shared frontend scripts (web)"
- `network.py`: "Fetching over HTTPS (network)". Every HTTPS connection of the package goes through `network`; `tests/test_network.py` fails on a direct call of urllib or `http.client`
- `testing/`: "Tests the consumers share (testing)"

### Programs start by absolute path (find_executable)

ffmpeg, ffprobe and yt-dlp's deno start by the absolute path `find_executable()` returns, never by a bare name: on Windows a bare name is looked up in the current directory before `PATH`. The search, how each path reaches yt-dlp and what happens when a program is not found are in `README.md`, section "Platform notes". Read it before changing `find_executable()`, `probe_info()`, `download_audio()` or how a consumer starts one of these programs.

### Temp folders a killed process left behind (tempdirs)

A process that is killed leaves its temp folders. The consumer's GUI removes them when it ends, with `sweep_orphan_tempdirs(prefix, lock, keep)` in an atexit function, where `keep` holds its own folders. The consumer's GUI holds an `InstanceLock(prefix)` while it runs, and its CLI holds one while its work folder exists.

What the sweep leaves in place, how the lock works, when a lock file counts as running and what the sweep does on a file system without locks are in `docs/architecture.md`, under the same heading. Read it before changing `tempdirs.py`.

### Auto-update

How an update runs, what the user sees, what is verified, how each OS applies it and the signing key are in `docs/auto-update.md` (Japanese: `docs/auto-update.ja.md`). The consumers' documents point there.

The consumer puts `PUBLIC_KEY` and `UPDATE_CONFIG` in `src/<pkg>/update.py`, gets `/update/status` / `/update/settings` / `/update/check` / `/update/install` on the GUI server from `GuiHandler`, and `window.analyzeUpdate.init({appName, isBusy, setBusy, setStatus, showError})` in the frontend. Its `main()` holds `hold_instance_mutex(UPDATE_CONFIG.mutex_name)`, and its `exit_for_update(exit_mode)` ends the app for the `Handoff`.

- `launch_check()` / `set_launch_check()` read and write the "Check at launch" setting, and `status()` returns it as `launch_check`
- The strings of `web/update.js` (en / ja) are held by update.js and follow `window.i18n.lang()` and `onChange`. They are not put in the dictionary of the consumer's i18n.js

### Window icon

- The consumer bundles `build_assets/icon.ico` through PyInstaller's `datas`, resolves it through `_ICON_PATH` and passes it as `webview.start(icon=...)` only on Windows (`sys.platform == "win32"`). On macOS that argument would replace the icon of the `.app` bundle in the Dock
- The consumer's `main()` sets its own AppUserModelID with `set_app_user_model_id()`; without it the Windows taskbar does not show the icon of the EXE
- Before changing an icon or where it is passed, read `docs/architecture.md`, section "Window icon"

### Theme and language settings

- The consumer creates exactly one `SettingsStore` and passes it to both `Updater(config, store)` and `UiSettings(store)`, so both read and write the same file under the same lock
- pywebview's `background_color` gets `UiSettings.background_color()`, and the consumer calls `show_window_color_until_paint(window)` right after `webview.create_window()`
- The page loads `common/settings.js` in the `<head>` of `index.html` before `common/i18n.js` and its own `i18n.js`, starts drawing with `window.analyzeSettings.theme` / `.lang` / `.titles`, and saves with `window.analyzeSettings.save(name, value)` on every switch. The consumer owns how a failed save is shown
- `BG_LIGHT` / `BG_DARK` mirror `--bg` in `web/common.css` (`:root` and `[data-theme="dark"]`), and `tests/test_ui_settings.py` checks that they match
- The keys and their values, what `script()` hands to the page, the order of the saves and how the window's color stays until the page paints are in `docs/architecture.md`, section "Theme and language settings (ui_settings)". Read it before changing `ui_settings.py`, `web/settings.js`, the `/settings` endpoint or how a consumer uses them

### Contrast criteria of the GUIs

The UI of both GUIs meets all of the following, in what is added later as well:

- Body text and button labels: WCAG AA, 4.5:1 or more
- Dim text (`--text-secondary` / `--text-muted`): APCA Lc 60 or more as well
- An accent button whose white label on a mid-tone face falls below 4.5:1 gets a light face with a dark label instead. In the dark theme hover makes a face lighter, not darker: darker lowers the dark label's contrast, or sinks the face into the background
- Disabled buttons are outside WCAG's scope. Icon glyphs such as the remove mark are non-text content, 3:1
- Pass or fail is decided by the computed WCAG ratio and the APCA value (0.0.98G), not by eye

Before a change made for accessibility reasons is proposed or made, measure whether it changes the appearance or an output file (a saved PNG and the like), and give the result with the proposal.

The behavior of an engine is measured in that engine before it is written down, never inferred from a specification such as ARIA. What cannot be measured is written as not measured, with what would settle it.

Before making the before and after images of a pull request that changes the look, read `docs/development.md`, section "Before and after images of a visual change".

### Building a consumer (build)

- The consumer's `build.py` passes its `App` to `main()` of `analyze_common.build`. The command line is the same for both consumers and is in `README.md`, section "Building a consumer"
- macOS is Apple Silicon (arm64) only, and the bundle holds no Intel (x86_64) binary: an Intel Mach-O in the bundle makes macOS 26 show the warning that support for apps for Intel processors is ending
- The names `App` derives, what is passed to Inno Setup, what stops a build and the command that finds an Intel binary in a built bundle are in `docs/architecture.md`, section "Build". Read it before changing `build.py`, a consumer's spec or a bundled binary

### Bundled ffmpeg pin (ffmpeg_release)

- The consumer's `build_assets/ffmpeg.json` (the pin) holds what a build bundles of ffmpeg / ffprobe: the series for each OS, and the URL and SHA256 of the macOS builds and of their notices. The series of the two OSes can differ
- macOS takes the semnil/ffmpeg-macos-build release the pin names. The build stops when a SHA256 does not match, and when the pin names the release's `NOTICES.txt` and the file is missing
- Windows takes the win64 gpl build of its series in `latest` of BtbN/FFmpeg-Builds, which changes daily and has no pinned SHA256. The build stops when the series disappears from `latest`
- The consumer's `ffmpeg-watch.yml` updates the pin daily ([Automatic patch release](#automatic-patch-release)). To do it by hand, run `detect` and, when it prints `pin_update=true`, copy the `--candidate` file to `build_assets/ffmpeg.json`
- The release build runs the consumer's `tests/test_ffmpeg_binary.py` on the copies inside the distributables, and does not go on to uploading the artifacts and creating the Draft Release when it fails
- The command of `detect`, how the notices are bundled, why the series differ, what the release build tests and what each part of `ffmpeg_release.py` reads and returns are in `docs/architecture.md`, under the same heading. Read it before changing the pin, `ffmpeg_release.py`, how a spec bundles ffmpeg, or the steps of `ffmpeg-watch.yml` that read `detect`

### yt-dlp version pin

- `pyproject.toml` has an exact-match pin `yt-dlp==<version>`, and the `pyproject.toml` of the consumers (analyze-loudness / analyze-spectrum) have the same pin. A manual version bump updates all three, this library first (`docs/development.md`, section "When a yt-dlp download fails"); in the consumers, `requirements/*.txt` are regenerated in the same commit ([Pinned release dependencies](#pinned-release-dependencies))
- Write the pin in the form PyPI lists the version in (`2026.8.19`); the module's own `__version__` is zero-padded (`2026.08.19`)
- Why it is pinned: PyInstaller bakes yt-dlp into the PYZ of the shipped app, so it cannot be updated after installation. Unpinned, the version would depend on the resolution at build time, and the version inside a shipped app could not be identified afterwards
- Dependabot's update of the Python dependencies (the `uv` entry of each repository's `.github/dependabot.yml`) is merged automatically here and in the consumers at any semver level once its required checks pass, unless someone other than Dependabot pushed a commit to its PR (`.github/workflows/dependabot-auto-merge.yml`). Each repository merges its own, so the three values may not match until all three have
- In the consumers, Dependabot moves yt-dlp and `yt-dlp-ejs` (the challenge solver scripts yt-dlp reads) in one pull request (the `yt-dlp` group), and `tests/test_yt_dlp_ejs.py` fails when the two disagree. The checks pass only when the update also keeps `requirements/release.txt` in step with `pyproject.toml`
- A consumer's shipped build takes the pin of the consumer's `pyproject.toml`, not the one here (the submodule is read through `sys.path` injection). When the pin on a consumer's master differs from the one its latest `vX.Y.Z` tag has, `ffmpeg-watch.yml` makes a patch release with it ([Automatic patch release](#automatic-patch-release))
- When a download failure is reported, follow `docs/development.md`, section "When a yt-dlp download fails". The check there is a full-length download (not `--test`) in a local `.venv`, never in CI. Delete a draft Release that pins a failing version instead of publishing it

## Changes that span this library and the consumers

A change that needs both this library and a consumer (analyze-loudness / analyze-spectrum) goes in this order:

1. Check it locally, with this library's working branch laid over the consumer's submodule ("Testing a consumer from a worktree" in `docs/development.md`)
2. Open this library's pull request on its own; it is reviewed and merged before anything is opened in a consumer
3. Dependabot's submodule update (`gitsubmodule`) opens in each consumer and is merged by `.github/workflows/dependabot-auto-merge.yml`; wait for it
4. From the consumer's `master` after that merge, open a pull request that holds only the consumer's change and does not move the submodule pointer

- No pull request moves the submodule pointer by hand, unless one is asked for at that time
- A consumer's pull request opened first would point at a commit of this library that is not merged yet. A change here reaches both consumers, so it is reviewed on its own, and the pointer is left to Dependabot and its auto-merge
- The submodule update reaches a consumer's `master` before the consumer's own change does. Before opening this library's pull request, also run each consumer's whole test suite on its `master` with this library's whole branch as `vendor/py-analyze-common`. A check on the consumer's working branch does not see that state: a `const` in `web/ui.js` under a name a consumer's `main.js` still declares makes that whole script a `SyntaxError` with the submodule update alone
- Before a consumer's pull request is opened, the files laid over its submodule are put back, so the pointer is the one `master` has
- When work goes on in more than one of the repositories at once, the session that needs a change in this library makes it, tells the session working in the other consumer which shared files and which of that consumer's files it will touch, and passes the new API on once this library's pull request exists. Each session changes its own consumer
- GitHub deletes a pull request's head branch when it is merged, in this repository and in both consumers; after `git fetch --prune` no remote branch of a merged pull request is left

## Releasing a consumer

Each consumer's AGENTS.md names only its own files. `master` below is the consumer's default branch.

The required checks of `master`, and of this repository's `main`, do not require a pull request's branch to be up to date, so a pull request whose head is older than `master` can be merged. What it makes together with the commits merged in between is then tested for the first time by the CI run of the push to `master`.

### Release procedure

`ffmpeg-watch.yml` takes step 1 without a person when a pin changes ([Automatic patch release](#automatic-patch-release)).

1. Open a PR that raises `__version__` in `src/<package>/__init__.py` (a version bump contains no other change)
2. After the merge, when the CI run of the push to master succeeds, `.github/workflows/tag-release.yml` detects the change of `__version__`, puts a `vX.Y.Z` tag on the merge commit, and starts `.github/workflows/release.yaml` with `workflow_dispatch` on that tag
3. `release.yaml` builds the Windows installer and the macOS DMG and creates the Release (`draft: true`) together with the signed `latest.json` (`docs/auto-update.md`). Before uploading the artifacts, the build runs the ffmpeg / ffprobe inside the distributables through `tests/test_ffmpeg_binary.py` ([Bundled ffmpeg pin](#bundled-ffmpeg-pin-ffmpeg_release))
4. A person publishes the Release. The published Release becomes `releases/latest`, and the update check of installed apps reads its `latest.json` (a prerelease does not become `latest`, so it does not show up)

The merge of the version bump PR is the starting point of a release. Before starting `tag-release.yml` or `release.yaml` by hand, pushing a tag or changing either workflow, read `docs/development.md`, section "Releasing a consumer".

### Pinned release dependencies

- The release jobs install nothing that is resolved at build time: the Python packages come from the hash-pinned `requirements/*.txt`, and Inno Setup and create-dmg are checked against the SHA256 in `release.yaml`. Not pinned: deno and the Windows ffmpeg / ffprobe, which `build.py` downloads
- After changing the dependencies of a consumer's `pyproject.toml` (the yt-dlp pin included), regenerate `requirements/*.txt` in the same commit with the commands in `docs/development.md`, section "Pinned release dependencies". A branch that does not is failed by the consumer's `tests/test_release_workflow.py`, whoever opened it
- Read that section also when `tests/test_release_workflow.py` fails on a lock, and before changing what a release job installs

### Automatic patch release

The consumer's `.github/workflows/ffmpeg-watch.yml` runs daily (and on `workflow_dispatch`). It takes a newer ffmpeg into the pin, and makes a patch release when the ffmpeg pin or the yt-dlp pin differs from the one the latest `vX.Y.Z` tag has, with no human step until the Draft Release is created: land opens the pin PR and the bump-only PR, and the bot merges them without review. A yt-dlp update has no pin PR here: Dependabot's PR moves that pin, and the next run opens the bump.

- A person publishes the Release (step 4 of the [Release procedure](#release-procedure))
- When land fails because an open PR whose head is `ffmpeg-watch/` remains from an earlier run, close or merge that PR, then run again
- Before changing `ffmpeg-watch.yml` or `ffmpeg-build-dispatch.yml`, setting up the GitHub App they need, or acting on a failed run, read `docs/development.md`, section "Automatic patch release": the App with its variable and secret, what each job does, why these PRs are not opened with GITHUB_TOKEN, when detect runs again on another runner, when land stops and turns the auto-merge off and how the next run resumes

## Compatibility policy

SemVer. Symbols outside `__all__` are internal. See README.md for details.
