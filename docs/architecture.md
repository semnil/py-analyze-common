# Architecture of the analyze apps

> 日本語版は [architecture.ja.md](architecture.ja.md) を参照してください。

analyze-loudness and analyze-spectrum use this library to build their desktop applications. They share frontend code, conventions for requests and streamed responses, a build process and accessibility rules. Each application's own `docs/architecture.md` describes the audio analysis it performs.

- [Project structure](#project-structure) lists the files in this library.
- [Public API](#public-api) lists the names applications can import.
- [How the modules work](#how-the-modules-work) explains the modules. The rules to follow when changing them are in `AGENTS.md` (“Design decisions”).
- [Security model](security-model.md) describes the safeguards.

## Overall structure

```mermaid
graph LR
    A["pywebview<br>(WebView2 / WKWebView)"] -->|"HTTP<br>127.0.0.1, random port"| B["local HTTP server<br>(gui.py)"]
    B -->|"NDJSON stream"| C["analysis"]
    C --> D["yt_dlp.YoutubeDL API / local file"]
    D --> E["ffmpeg / scipy<br>(each app's analysis)"]
    E --> F["JSON result"]
    F --> A
```

Both apps are the same kind of desktop app:

- A native window from pywebview (WebView2 on Windows, WKWebView on macOS)
- A local HTTP server on `127.0.0.1` with a port the operating system picks (port 0)
- Progress shown from a stream of NDJSON (one JSON object per line)
- Audio downloaded with the Python API of yt-dlp (`yt_dlp.YoutubeDL`)
- ffmpeg and ffprobe started as subprocesses

The default window of both apps is 1200 x 900. Pressing Analyze moves the source in the field into the queue; one row makes a single analysis and two or more a comparison.

Both apps have: comparison (up to `MAX_TRACKS` tracks, 6), analysis of a local file (a typed path, the file dialog, a dropped file), a cache of results that lasts for the session (in a temp folder), saving a result as JSON and as an image, auto-update ([auto-update.md](auto-update.md)), the stored theme and language, and a mode that hides the names of the sources.

## GUI endpoints

| Endpoint | Method | What both apps do |
|---|---|---|
| `/analyze` | POST | A URL or a local file goes through the app's analysis; the response is an NDJSON stream |
| `/save` | POST | Saves the result JSON through a native dialog |
| `/save-image` | POST | Saves a PNG sent as base64 through a native dialog |
| `/load` | POST | Picks a JSON through a native dialog and shows it again |

Both apps also have `/compare`, `/browse`, `/upload`, `/settings`, `/update/*` and `/common/*`. The Host and Content-Type checks, `/browse`, `/save-image`, `/settings`, `/update/*` and `/common/*` come from this library's `GuiHandler` ([GUI server (server)](#gui-server-server)). Each app's full list is in its `docs/architecture.md`; the "GUI endpoints" section of its `AGENTS.md` names the section.

## NDJSON protocol

A streamed response is one JSON object per line, each with a `type` (`GuiHandler._send_event()`):

```json
{"type":"progress","stage":"download","message":"..."}
{"type":"result","data":{}}
{"type":"error","error":"..."}
```

- `progress` carries a `stage` and a `message`. The stages, the other fields and the other event types of each app are in its `docs/architecture.md`; the "Response format (GUI NDJSON)" section of its `AGENTS.md` names the section
- A request that fails validation is answered with HTTP 400 and a JSON body, before the stream starts. An error after the stream has started is an `error` event inside the HTTP 200 response, because the status cannot change once the headers are sent
- The stream has no `Content-Length` and is not chunked; `Connection: close` marks its end

## Frontend

The shared scripts and style sheet, the order a page loads them in and what each function does are in [Shared frontend scripts (web)](#shared-frontend-scripts-web) and in [Theme and language settings (ui_settings)](#theme-and-language-settings-ui_settings).

### Charts

| Drawn with | Used for |
|---|---|
| uPlot (`frontend/vendor/` of each app) | The time-series and frequency charts (analyze-loudness's timeline, analyze-spectrum's spectrum) |
| Canvas 2D | The other charts (analyze-loudness's histogram and segment bars; analyze-spectrum's 1/3-octave bands, transfer function, low-end and mid-high charts) |

Each app holds its chart colors in one place (`getTheme()` in analyze-loudness's `frontend/theme.js`, `getThemeColors()` in analyze-spectrum's `frontend/main.js`) and redraws its charts when the theme changes.

### Theme

The theme is switched with CSS variables under `[data-theme="dark"]`. The shared variables are in `common.css` and each app's own in its `frontend/style.css`; both files define the same names for the two themes. The theme button in the toolbar goes light, dark, auto and back to light, and `auto` follows the operating system's `prefers-color-scheme`.

- `common/boot.js`, loaded in `<head>`, sets `data-theme` and `lang` on `<html>` before the first paint, so the page does not start in the other theme
- The accent color is purple (`#9C27B0`) in analyze-loudness and blue (`#1565C0`) in analyze-spectrum
- Icons are SVG made by `_createIcon()` in `common/ui.js`

### Hidden titles

The eye button in the toolbar hides the titles, the URLs and the file paths of the sources, for a screen or an image that other people see. The choice is kept as `titles` in the settings file.

- `_addTitlesToggle(onChange)` in `common/ui.js` makes the button, and `data-titles` on `<html>` says the mode (`show` / `hide`). `onChange` draws the queue and the result again
- "Track n" (`_hiddenTrackName()`) stands for the title of a compared track and for the source of a queue row, and the heading of a single result is the general one. The saved image is drawn from the same names
- The result itself keeps its names: showing the titles again brings them back, and a saved JSON holds the title and the source
- The name of a saved file is the time of the analysis (`_hiddenFileName()`) in place of the title
- A progress event carries the source in `name`, apart from `message`. `_setNamedStatus()` writes the line, and `common.css` leaves the name out while the titles are hidden, so a switch during an analysis takes effect at once
- The URL field shows dots until the user clicks or types there. `_fillUrlInput()` puts a source the user did not type in the field and covers it again, because the page then moves the focus to the field
- Error lines keep the source they name, because the source is what the user has to correct

### Translation (English / Japanese)

Each app's `frontend/i18n.js` hands its dictionary to `window.analyzeI18n.install(DICT)` (`common/i18n.js`), which makes `window.i18n` (`t`, `tr`, `lang`, `setLang`, `onChange`, `applyStatic`).

- The language is the stored setting when there is one, otherwise `navigator.language` (Japanese when it starts with `ja`, English for anything else)
- Static text is looked up through the `data-i18n` attributes (`data-i18n`, `data-i18n-title`, `data-i18n-placeholder`, `data-i18n-aria-label`); text made by script goes through `window.i18n.t(key)`
- The app name stays in English in the `ja` dictionary

### Toolbar

```html
<div class="toolbar"> <!-- after </main>; fixed at the top right -->
  <button id="lang-toggle" class="lang-toggle"></button>
  <button id="theme-toggle" class="theme-toggle"></button>
  <!-- main.js puts the titles button at the start (_addTitlesToggle()) -->
  <!-- common/update.js appends the settings button -->
</div>
```

### Shared components

`common.css` is the source of the sizes and colors; the functions that make the parts are in `common/ui.js`.

- Input bar buttons (`.input-bar button`): at least 44px high, padding 10px 24px
- Compare bar and result buttons (`.compare-bar button`, `.save-btn`, `.copy-btn`): at least 36px high, padding 6px 20px
- Toolbar buttons (`.lang-toggle`, `.theme-toggle`, `.titles-toggle`): at least 44px high, radius 22px
- A disabled button: opacity 0.5, `cursor: not-allowed`
- The Analyze button while it is Cancel (`.cancelling`): `--danger` / `--danger-fg`
- Focus ring: `outline: 2px solid var(--focus-ring); outline-offset: 2px`
- `h1` (each `style.css`): padding 0 120px, font size 1.6rem (1.2rem at 480px wide and narrower). In a window too narrow for the `h1` and the toolbar side by side (1080px wide and narrower in analyze-loudness, 760px in analyze-spectrum), the `h1` goes below the toolbar. The widths leave room for the widest of the fonts measured (Verdana and Hiragino Sans: 1071px and 743px; the page's font on macOS: 951px and 692px)
- The page's font: `-apple-system, "Segoe UI", "Meiryo", system-ui, sans-serif`

## Build

```mermaid
graph LR
    A["build.py"] --> B["fetching the assets<br>(ffmpeg, ffprobe, deno, uPlot)"]
    B --> C["SHA256 check<br>(uPlot, the macOS ffmpeg / ffprobe)"]
    C --> D["PyInstaller<br>(spec file)"]
    D --> E["Inno Setup (Windows)<br>/ DMG (macOS)"]
```

- Each app's `build.py` puts `vendor/py-analyze-common/src` on `sys.path`, makes `App(root, package, display_name, uplot_version)` and passes it to `main()` of this library's `analyze_common.build`. The command line is the same for both apps ([Building a consumer](../README.md#building-a-consumer) lists the flags and says which downloads are checked against a SHA256), and their workflows call `python build.py`
- `App` derives every per-app name from the package and the display name: the spec and the PyInstaller COLLECT directory (`analyze-loudness`), the `.app` and the DMG volume (`Loudness Analyzer`), the DMG file (`Loudness-Analyzer.dmg`)
- `_read_version()` / `_read_mutex_name()` read `__version__` and `UPDATE_CONFIG`'s `mutex_name` from `src/<package>/`; `_build_inno()` passes them to Inno Setup as `/DMyAppVersion=` / `/DMyAppMutex=`
- `check_prerequisites()` stops the build without PyInstaller, without certifi (PyInstaller only warns when it is missing) or without the binaries in `build_assets/bin`
- The bundled ffmpeg / ffprobe are in [Bundled ffmpeg pin](#bundled-ffmpeg-pin-ffmpeg_release). The macOS ones are the arm64 native builds of the releases of semnil/ffmpeg-macos-build, which builds them from source. To check that a built bundle holds no Intel (x86_64) binary (the rule is in `AGENTS.md`, "Building a consumer (build)"), ``find <app> -type f | while read f; do file "$f" | grep x86_64; done`` prints nothing
- yt-dlp is a Python dependency, which PyInstaller bundles
- The spec file takes the project root from the current directory, so the build runs from the app's root
- macOS: `_build_icns_macos()` makes `icon.icns` from `icon.iconset` for the `.app` bundle
- The licenses of the bundled software are in each app's `THIRD_PARTY_LICENSES.txt`

## Accessibility

### Reduced motion

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.001ms !important;
    animation-iteration-count: 1 !important;
    transition: none !important;
    scroll-behavior: auto !important;
  }
}
```

### Tooltips

`_addTip()` in `common/ui.js` gives an element the class `.has-tip` and `tabindex="0"`, and `_showTip()` / `_hideTip()` show and hide one `.tip-popup` at a time.

- The popup has `role="tooltip"` and is tied to its element with `aria-describedby`
- It shows on `mouseenter` and `focus`, and hides on `mouseleave` and `blur`
- It is 300 px wide, and on a page narrower than 316 px as wide as the page less 16 px (`.tip-popup` in `common.css`; the page's width there leaves out the vertical scrollbar)
- It is centred under its element and moved left to end 4 px inside the page's width (`document.documentElement.clientWidth`, which leaves out the vertical scrollbar), but its left edge stays at least 4 px inside the page. It opens above the element when it would end less than 4 px above the bottom of the page's height (`document.documentElement.clientHeight`, which leaves out a horizontal scrollbar)
- Escape hides it (the `keydown` handler of each `main.js`, which does nothing during an input method's composition)

### Error line

`_renderError()` in `common/ui.js` makes the icon (`aria-hidden`), the text and, when the clipboard is available, the Copy button. The status element gets `role="alert"` and `aria-live="assertive"`. Its colors are `--error` / `--error-bg` in `common.css`, with a 4px left border in `--error`.

### Landmarks

Each page has `<header><h1>...</h1></header><main>...</main>`. The toolbar comes after `</main>`, so the first Tab goes to the input field.

## Project structure

The files of this repository.

```mermaid
graph LR
    root["py-analyze-common/"]
    root --> gh_dep[".github/dependabot.yml<br>version updates every day at 00:00 JST of the SHA-pinned actions (github-actions)<br>and of the yt-dlp pin in pyproject.toml (uv)"]
    root --> gh_cc[".github/codecov.yml<br>Codecov posts its statuses once the three uploads of a commit have arrived (after_n_builds)"]
    root --> ght[".github/tests/"]
    ght --> ght_am["dependabot-auto-merge-test.sh<br>test that dependabot-auto-merge.yml runs on every PR, with only its steps limited to Dependabot PRs,<br>and of which updates and commits (their authors, how many, whether the last is the head, who committed it,<br>whether its signature is verified) its step schedules or turns off an auto-merge for, with a fake gh"]
    root --> wf[".github/workflows/"]
    wf --> wf_ci["ci.yml<br>pytest with coverage on Ubuntu and macOS on PRs and on pushes to main<br>(required checks test and test-macos of main).<br>Windows tests cover temporary folders, process startup flags and window placement.<br>The job coverage uploads the three coverage.xml reports to Codecov once all of them exist<br>(codecov/project, which Codecov reports from them, is a required check of main)"]
    wf --> wf_amt["dependabot-auto-merge-test.yml<br>runs .github/tests/dependabot-auto-merge-test.sh on PRs and pushes to main that change it or dependabot-auto-merge.yml"]
    wf --> wf_am["dependabot-auto-merge.yml<br>enables auto-merge on a Dependabot PR that is one commit at the head, written by Dependabot alone,<br>committed by GitHub (web-flow) and with a verified signature, for an update of the Python dependencies (uv)<br>or of a submodule, and for a semver patch or minor update of a GitHub Action (required check auto-merge of main)"]
    root --> r_claude["AGENTS.md"]
    root --> r_readme["README.md<br>English"]
    root --> r_readme_ja["README.ja.md<br>Japanese"]
    root --> r_lic["LICENSE"]
    root --> r_pyproj["pyproject.toml"]
    root --> docs["docs/"]
    docs --> d_up["auto-update.md<br>English: how an update runs, what is verified, the signing key"]
    docs --> d_up_ja["auto-update.ja.md<br>Japanese"]
    docs --> d_dev["development.md<br>English: testing a consumer from a worktree, per-commit test runs, probing the real app on macOS,<br>before and after images of a visual change, a failed yt-dlp download, this library's CI,<br>releasing a consumer, its pinned release dependencies, the automatic patch release"]
    docs --> d_dev_ja["development.ja.md<br>Japanese"]
    docs --> d_arch["architecture.md<br>English: what the two apps have in common (structure, GUI endpoints, NDJSON, frontend, build, accessibility),<br>and this library's file map, public API and how its modules work"]
    docs --> d_arch_ja["architecture.ja.md<br>Japanese"]
    docs --> d_sec["security-model.md<br>English: the entry points, the measures and where each is implemented, the accepted risks"]
    docs --> d_sec_ja["security-model.ja.md<br>Japanese"]
    root --> src["src/analyze_common/"]
    src --> s_init["__init__.py<br>public API (__all__), __version__"]
    src --> s_plat["platform.py<br>IS_WINDOWS / IS_MAC / IS_LINUX / IS_FROZEN, subprocess_kwargs(), find_executable()"]
    src --> s_theme["theme.py<br>is_dark_mode(): OS-native dark mode detection"]
    src --> s_ff["ffmpeg.py<br>ffmpeg_kwargs(), run_ffmpeg(), probe_info()"]
    src --> s_dl["download.py<br>download_audio(), sanitize_filename(), compute_middle(), is_url()"]
    src --> s_prog["programs.py<br>start_program(): starting a program that ends with this process (for ffmpeg and download)"]
    src --> s_json["json_util.py<br>json_safe()"]
    src --> s_upd["update.py<br>auto-update client (UpdateConfig, Updater, hold_instance_mutex)"]
    src --> s_ed["ed25519.py<br>Ed25519 signature verification (RFC 8032, pure Python)"]
    src --> s_man["update_manifest.py<br>for CI: creating and signing latest.json (python -m analyze_common.update_manifest)"]
    src --> s_ffr["ffmpeg_release.py<br>for build.py (analyze_common.build): reading, writing and fetching the bundled ffmpeg pin<br>(build_assets/ffmpeg.json), detecting new builds (python -m analyze_common.ffmpeg_release)"]
    src --> s_net["network.py<br>HTTPS fetching whose failed connection names every address it tried (for ffmpeg_release, update and build)"]
    src --> s_build["build.py<br>the consumer's build (App, main()): bundled assets, PyInstaller, Inno Setup / DMG;<br>the consumer's build.py passes its names"]
    src --> s_icons["icons.py<br>icon.ico / icon.png / icon.iconset from the consumer's build_assets/icon_draft.svg<br>(python -m analyze_common.icons)"]
    src --> s_server["server.py<br>GuiServer, the limits CACHE_MAX_ENTRIES and MAX_TRACKS, and GuiHandler: the GUI servers' shared request handling (Host / Content-Type checks, /common/*, /browse,<br>/save-image, /settings, /update/*, JSON and NDJSON answers), ClientDisconnected"]
    src --> s_win["window.py<br>setup of the process and the window for one OS: set_app_user_model_id() and<br>centered_window_position() (Windows), run_atexit_on_app_quit() (macOS)"]
    src --> s_tmp["tempdirs.py<br>InstanceLock, sweep_orphan_tempdirs(): which instances of a program run,<br>and the sweep of the temp folders a killed one left behind"]
    src --> s_set["settings.py<br>SettingsStore, settings_dir(): per-OS user settings file (JSON)"]
    src --> s_ui["ui_settings.py<br>UiSettings: theme, language and titles settings (value validation, window background color,<br>script handed to the page), show_window_color_until_paint()"]
    src --> s_test["testing/<br>tests the consumers run on their own repository (configure() from the consumer's conftest.py)"]
    s_test --> s_test_init["__init__.py<br>configure()"]
    s_test --> s_test_rw["release_workflow.py<br>release.yaml and requirements/*.txt"]
    s_test --> s_test_tpl["third_party_licenses.py<br>the license THIRD_PARTY_LICENSES.txt states for each platform (macOS: from the host the pin names),<br>where it says the source of the macOS build is, the entries of the libraries the macOS build links,<br>the license texts it names and their bundling, and, when the pin names NOTICES.txt, the bundled copy the libraries' entries point at"]
    s_test --> s_test_ejs["yt_dlp_ejs.py<br>the installed yt-dlp-ejs is the one the installed yt-dlp accepts"]
    s_test --> s_test_font["chart_font.py<br>the consumer's canvas text takes its font family from CHART_FONT_FAMILY"]
    src --> web["web/"]
    web --> w_init["__init__.py<br>WEB_DIR, COMMON_CSS, UPDATE_JS, SETTINGS_JS, I18N_JS, BOOT_JS, UI_JS"]
    web --> w_css["common.css<br>CSS shared by both GUIs (shared variables + shared components)"]
    web --> w_set["settings.js<br>shared by both GUIs: receiving and saving the stored theme, language and titles mode (window.analyzeSettings)"]
    web --> w_i18n["i18n.js<br>shared by both GUIs: window.analyzeI18n.install(DICT), which sets window.i18n<br>(t / tr / lang / setLang / onChange / applyStatic)"]
    web --> w_boot["boot.js<br>shared by both GUIs: the theme and the language on the html element before the CSS paints"]
    web --> w_ui["ui.js<br>shared by both GUIs: the fonts of canvas text, the most tracks of a comparison, icons, the theme toggle's drawing, the titles button,<br>the input bar's button icons, the comparison queue's rows, the result title row, tooltips,<br>reserved button widths, the drop overlay's text, the status area's error line"]
    web --> w_upd["update.js<br>shared by both GUIs: settings button, settings dialog, update check flow"]
    root --> inst["installer/"]
    inst --> inst_iss["auto_update.iss<br>Inno Setup include (waiting and relaunching for an installer started by auto-update)"]
    root --> t["tests/"]
    t --> t_conf["conftest.py<br>Ed25519 test signer, local HTTP server, executable files for find_executable(),<br>faked name resolution and connecting, a program whose writes show that it runs"]
    t --> t_dl["test_download.py"]
    t --> t_ed["test_ed25519.py"]
    t --> t_ff["test_ffmpeg.py"]
    t --> t_json["test_json_util.py"]
    t --> t_plat["test_platform.py"]
    t --> t_prog["test_programs.py<br>a program started around the atexit functions, with both ways to start one<br>and, on macOS, a real terminate:"]
    t --> t_set["test_settings.py"]
    t --> t_theme["test_theme.py"]
    t --> t_ui["test_ui_settings.py"]
    t --> t_upd["test_update.py"]
    t --> t_man["test_update_manifest.py<br>needs openssl (skipped without it)"]
    t --> t_ffr["test_ffmpeg_release.py<br>the semnil/ffmpeg-macos-build release and the BtbN listing are fixtures, zips and their digests come from a local HTTP server"]
    t --> t_net["test_network.py<br>also checks that no other module calls urllib's urlopen / urlretrieve / HTTPSHandler<br>or http.client's HTTPSConnection directly"]
    t --> t_build["test_build.py<br>the names App derives, the version and mutex read from the package,<br>the Inno Setup / create-dmg arguments, the steps each flag runs"]
    t --> t_icons["test_icons.py<br>the sizes and files icons.py renders (resvg-py and Pillow faked)"]
    t --> t_server["test_server.py<br>GuiHandler on a local server with a fake consumer state"]
    t --> t_win["test_window.py<br>the Windows process setup and window position with faked ctypes and, on Windows, the real display;<br>the macOS Quit with faked Cocoa modules and, on macOS, a real terminate:"]
    t --> t_tmp["test_tempdirs.py<br>the lock of a running instance across real processes, and the sweep that reads it"]
    t --> t_web["test_web.py"]
```

## Public API

`__all__` is the single source. Only the following are public:

| Symbol | Module | Description |
|--------|--------|-------------|
| `IS_WINDOWS` | platform | `sys.platform == "win32"` |
| `IS_MAC` | platform | `sys.platform == "darwin"` |
| `IS_LINUX` | platform | `sys.platform.startswith("linux")` |
| `IS_FROZEN` | platform | PyInstaller frozen build detection |
| `subprocess_kwargs()` | platform | per-OS subprocess argument dict (Windows: hidden console, macOS frozen: DYLD_* restored) |
| `find_executable()` | platform | absolute path of a program found in the absolute entries of PATH (Windows: `name.exe`, others: an executable `name`), or `None` |
| `SettingsStore` | settings | reading and writing settings kept in one JSON file (a broken file is read as the defaults with a warning, a write replaces the file from a temporary file) |
| `settings_dir()` | settings | per-product user settings folder (Windows: `%APPDATA%`, macOS: `~/Library/Application Support`, others: `$XDG_CONFIG_HOME` or `~/.config`) |
| `UiSettings` | ui_settings | reading and writing the theme (`theme`), the language (`lang`) and the titles mode (`titles`) kept in `SettingsStore` (`values()` / `update()`), the window's background color (`background_color()`), the body of `/common/settings.js` (`script()`) |
| `show_window_color_until_paint()` | ui_settings | macOS: shows the pywebview window's `background_color` until the page paints (removes WKWebView's white background) |
| `is_dark_mode()` | theme | OS dark mode detection (Win: registry, macOS: defaults, Linux: gsettings/kreadconfig5) |
| `ffmpeg_kwargs()` | ffmpeg | subprocess_kwargs() + LC_ALL=C (for ffmpeg/ffprobe) |
| `run_ffmpeg()` | ffmpeg | `subprocess.run()` (`check`, `capture_output`, `timeout` and `Popen`'s arguments) for a program that is killed when the atexit functions run |
| `probe_info()` | ffmpeg | gets (channels, duration_sec) with ffprobe (started by the path `find_executable()` gives) |
| `download_audio()` | download | audio download with the yt-dlp Python API (ffmpeg and deno passed to yt-dlp by the paths `find_executable()` gives) |
| `sanitize_filename()` | download | file name sanitization (control characters + Windows reserved names) |
| `compute_middle()` | download | computes the start point and length of the middle extraction; `None` for both when the whole source is used |
| `is_url()` | download | HTTP(S) URL check |
| `json_safe()` | json_util | recursive NaN/Infinity → None conversion |
| `UpdateConfig` | update | per-app auto-update identity (product name, repository, current version, public key, temporary directory prefix, mutex name) |
| `Updater` | update | `status()` / `check()` / `install(version)`. `install` returns a `Handoff` |
| `Handoff` | update | how the app ends after the update is applied (`exit_mode`: `"close"` / `"immediate"` / `None`) |
| `UpdateError` | update | a failure to check, download, verify or apply |
| `hold_instance_mutex()` | update | Windows: holds the named mutex the installer waits for |
| `COMMON_CSS` | web | path of the shared CSS that both GUIs load before `style.css` |
| `UPDATE_JS` | web | path of the settings dialog and update check UI that both GUIs serve as `/common/update.js` |
| `SETTINGS_JS` | web | path of the script that receives and saves the theme, the language and the titles mode, which `UiSettings.script()` appends after the stored values |
| `I18N_JS` | web | path of the translation script both GUIs serve as `/common/i18n.js` and load before their own `i18n.js` (the dictionary) |
| `BOOT_JS` | web | path of the script both GUIs serve as `/common/boot.js` and load in `<head>` after their `i18n.js`: the theme and the language on `<html>` before the CSS paints |
| `UI_JS` | web | path of the UI helpers both GUIs serve as `/common/ui.js` and load before their `main.js` |
| `GuiHandler` | server | the GUI server's request handler the consumer's handler extends ([GUI server](#gui-server-server)) |
| `GuiServer` | server | the GUI's HTTP server: a `ThreadingHTTPServer` whose listen backlog holds the connections a webview opens while loading a page |
| `CACHE_MAX_ENTRIES` | server | how many results each result cache of the consumer's GUI holds |
| `MAX_TRACKS` | server | how many tracks a comparison in the consumer's GUI holds (`window.MAX_TRACKS` in `web/ui.js` is a mirror, and `tests/test_web.py` checks that they match) |
| `ClientDisconnected` | server | raised by `GuiHandler._send_event()` when the client closed the connection during an NDJSON stream |
| `set_app_user_model_id()` | window | Windows: sets the process's AppUserModelID (the taskbar shows the EXE's icon) |
| `centered_window_position()` | window | Windows: the `x` and `y` of `webview.create_window()` that put a window of a given size in the middle of the primary display's work area; `(None, None)` on the other OSes |
| `run_atexit_on_app_quit()` | window | macOS: runs the atexit functions when the app quits through `terminate:` (the Quit menu item, Cmd+Q, logging out) |
| `InstanceLock` | tempdirs | marks this process as a running instance of a program until `release()`, the end of a `with` block or the end of the process |
| `sweep_orphan_tempdirs()` | tempdirs | removes the temp folders a killed process left behind, unless another instance of the program runs |
| `__version__` | — | SemVer string |

## How the modules work

How the modules of this library work today. The rules to follow when changing the library or a consumer are in `AGENTS.md` ("Design decisions").

### subprocess_kwargs() returns a new dict every time

Restoring DYLD_* in a frozen build depends on a snapshot of the environment variables at that moment, so the result cannot be cached.

### ffmpeg ends with the app (run_ffmpeg)

The consumers run their analysis's ffmpeg through `run_ffmpeg()`, and `download_audio()` does the same for what yt-dlp starts: every program yt-dlp runs (ffmpeg, ffprobe, deno) goes through `yt_dlp.utils.Popen`, whose `__init__` is wrapped on the first call. Both start through `programs.start_program()`, which keeps each process in a `WeakSet` that one atexit function kills, so closing the app during an analysis, or quitting it with `run_atexit_on_app_quit()` in place, stops the program. It does not cover `probe_info()`, which reads a file's header with a 30-second limit.

- A start and the kill run one at a time under one lock: a program being started when the kill comes is killed as soon as its start returns, and after the kill a start raises `RuntimeError` without starting anything
- The kill is registered at the first start, and `atexit` runs the functions last in, first out, so it comes before the removal of the temp folders the consumer registered earlier. A function registered while the atexit functions run does not run, so the kill is also registered when the module loads, for a first program started in that time

### Temp folders a killed process left behind (tempdirs)

What the sweep is for and who holds the lock are in `AGENTS.md`, under the same heading.

- The lock is `flock` on macOS and Linux and `msvcrt.locking` on Windows, on a file `<prefix>instance_*.lock` in the temp folder. The operating system ends it with the process, however the process ends, and a pid is not used: a pid can come back on another process, and on Windows `os.kill(pid, 0)` sends `CTRL_C_EVENT`. The programs the process starts do not inherit the file. `tests/test_tempdirs.py` holds it in real processes and ends them with a kill, on Windows too
- While another instance runs the sweep removes nothing, so a folder of any kind stays while an instance may use it: the cache, dropped files, an analysis's work folder, an update's folders. One sweep is skipped when another instance is running at that moment, and the next process to end does it
- A lock file counts as running when another process holds its lock, when it cannot be opened, or when it is 5 seconds old or newer (its process may not have locked it yet)
- When the file system takes no locks (`ENOTSUP`, `EOPNOTSUPP`), a lock file counts as running until it is 24 hours old (`_NO_LOCKS_RUNNING_SEC`). The sweep then goes on, so an instance that has run longer than that on such a file system loses a folder that has not changed for an hour
- Any other error of a lock (`ENOLCK`, for one) counts as running, however old the file is
- `InstanceLock()` writes one line to stderr when it cannot lock its file, and goes on
- The sweep removes a lock file it can lock, which is what a killed process leaves. `release()` removes the process's own
- Without another instance, the sweep removes only `prefix*` folders that have not changed for an hour (`ORPHAN_MIN_AGE_SEC`), so the folders of a process that starts during the sweep stay

### Dark mode detection priority (Linux)

1. GNOME `color-scheme` (GNOME 42+)
2. GNOME `gtk-theme` (GNOME <42 fallback)
3. KDE `kreadconfig5` (True if the value contains "dark")
4. All of the above fail → `False`

subprocess runs with `LC_ALL=C`, which avoids substring match failures caused by locale-dependent translations ("Dunkel" etc.).

### sanitize_filename() replaces control characters

Replaces the control characters 0x00-0x1F with `_`, along with the characters Windows does not allow in a file name. yt-dlp metadata can contain control characters, and `open()` fails with `ValueError('embedded null byte')` on a name that holds 0x00.

### compute_middle()

The message is plain text without a prefix (`[info]` etc.). Each consumer controls the display format.

When the source is no longer than the minutes asked for, the start and the length are `None`. The consumer passes them to ffmpeg, which then has no `-ss` and no `-t` and reads to the end of the source. The total the function receives comes from ffprobe, which estimates it from the bit rate for a VBR MP3 without a Xing header and can come out shorter than the source.

### GUI server (server)

The consumer's `AnalyzeHandler` extends `GuiHandler`: it sets `frontend_dir`, `save_image_name`, `_AUDIO_TYPES` and, when they differ from 10 MB / 50 MB, `_MAX_BODY` / `_MAX_IMAGE_BODY`; returns its state from `updater()`, `ui_settings()`, `window()`, `dialog_lock()` and `exit_for_update(exit_mode)`; and its `do_POST` routes `_shared_handlers()` (`/save-image`, `/browse`, `/settings`, `/update/*`) together with its own endpoints. The state is read through these methods on every request, so a consumer that keeps it in module globals (and tests that replace them) needs nothing more. The description before the parentheses of each `_AUDIO_TYPES` entry holds only letters, digits, underscores and spaces, because pywebview (6.2.1) checks it against `[\w ]+` in `parse_file_type()` and raises `ValueError` on anything else (a slash or a hyphen, for example), which `/browse` answers with 500.

- `do_GET` serves `/common/settings.js` (`UiSettings.script()`, `Cache-Control: no-store`), the files of `web/` at `/common/*`, and `frontend_dir`. Every request is refused with 403 unless its Host is `127.0.0.1` or `localhost`, and `_check_content_type()` answers 415 unless a POST is `application/json` (`application/octet-stream` for `/upload`)
- `_read_json_body()` returns `None` for a body that is not JSON or is larger than the limit, and `{}` for an empty one
- `_send_event()` writes one NDJSON line with NaN / Infinity as `null`; when the client has gone, it prints the traceback and raises `ClientDisconnected`
- `finish()` ends the response, then reads what the client still sends until it closes or `_LINGER_SEC` passes. A handler can answer before the request body it does not read has arrived (`/browse`, `/update/status`, `/update/check`, the consumers' `/load`, and any refused request). A body that reaches a closed socket resets the connection, which can take the response from a client that has not read it yet
- `window.py`: `run_atexit_on_app_quit()` does nothing outside macOS; the consumer calls it from `main()`. pywebview's Quit menu item has the action `terminate:`, and AppKit ends the process with C's `exit()`, so the interpreter does not finish and neither the atexit functions nor the finalizers of a `TemporaryDirectory` run; closing the last window returns from `webview.start()` and they do run. The function observes `NSApplicationWillTerminateNotification` and calls `atexit._run_exitfuncs()`, which runs each function once. Before that it arms `faulthandler.dump_traceback_later(_QUIT_LIMIT_SEC, file=2, exit=True)`, whose thread needs no GIL: a process still running at the limit, in an atexit function or in C's `exit()`, writes every thread's stack to file descriptor 2 and ends with exit code 1. `tests/test_window.py` runs a real `terminate:` on macOS, with and without it, and stalled in each of those places
- `window.py`: `set_app_user_model_id()` does nothing outside Windows; the consumer calls it from `main()` ([Window icon](#window-icon)). WebView2's `AllowExternalDrop` (whether files can be dropped into it) is left at its default, true, so the page's drop handler receives dropped files; pywebview (6.2.1) itself turns off WebView2's swipe navigation
- `window.py`: `centered_window_position(width, height)` returns `(None, None)` outside Windows, so a consumer passes the result as `x` and `y` of `webview.create_window()` on every OS. Without `x` and `y`, pywebview (6.2.1) on Windows sets `StartPosition = CenterScreen` after it has read the window's handle, and the window opens at a position that changes from launch to launch, where its lower edge can be below the work area (the display without the taskbar). `create_window()` takes `x` and `y` in pixels at a scale of 100% and multiplies them by the window's scale. The function reads the work area with `SystemParametersInfoW(SPI_GETWORKAREA)` and divides it by `GetDpiForSystem() / 96`: a process that is not DPI aware sees the work area already divided and a DPI of 96, a system DPI aware one sees both in physical pixels, and both get the same result. `tests/test_window.py` gives the function the work area and the DPI that each kind of process sees at 100% and at 150%; on a real display it is checked at 100% only. A window larger than the work area starts at the work area's left or top edge. The work area is the primary display's; a second display and scales other than 100% and 150% are not checked

### Window icon

PyInstaller's `EXE(icon=...)` is only the icon of the EXE file itself (shown in Explorer). The icon of the pywebview window (title bar and taskbar) needs an explicit `webview.start(icon=...)` (`create_window()` has no icon argument).

On macOS the Dock/app icon comes from the `.app` bundle (`CFBundleIconFile` = `icon.icns`). Passing `icon=` there makes pywebview's Cocoa backend call `NSApplication.setApplicationIconImage_`, which overrides the bundle icon with the raw `icon.ico` bitmap. That bitmap carries no icon-grid inset, so on macOS 26 the Dock renders it edge-to-edge (oversized) instead of at the system-masked size the bundle icon gets.

The Windows taskbar groups processes by AppUserModelID. When it is not set, the Python runtime's default ID is used and the icon embedded in the EXE does not show on the taskbar.

### Theme and language settings (ui_settings)

`UiSettings` reads and writes the theme, the language and the titles mode in the `SettingsStore` the consumer also passes to `Updater`. What the consumer does with it and with the page is in `AGENTS.md` ("Theme and language settings"), and the order the page loads the scripts in is in [Shared frontend scripts (web)](#shared-frontend-scripts-web).

- Keys: `theme` (`light` / `dark` / `auto`; `auto` when missing or for any other value), `lang` (`en` / `ja`; `null` when missing or for any other value, and the page follows the OS language) and `titles` (`show` / `hide`; `show` when missing or for any other value). `update()` accepts only one at a time
- The GUI server returns `script()` for GET `/common/settings.js` with `Cache-Control: no-store`, and calls `update()` for POST `/settings` (`ValueError` is 400, `OSError` is 500)
- `script()` prepends `window.analyzeSettingsStored = {...};` to `web/settings.js`. Only values that passed the read validation are included, so rewriting the settings file does not deliver arbitrary strings to the page. `titles` is included only while it is `hide`: the consumers' tests compare the whole line with `theme` and `lang` in it, and they run with this library before the consumer's own change arrives
- `window.analyzeSettings.save()` waits for the previous save's response before sending the next one. The GUI server (`ThreadingHTTPServer`) handles requests concurrently, so when they are sent back to back, a value chosen later can be written first and then be overwritten by the earlier value
- `show_window_color_until_paint()`: pywebview (6.2.1) on macOS attaches WKWebView to the window when the first load finishes, and WKWebView draws a white background until its first paint. `background_color` applies only to the window, so `drawsBackground` of WKWebView is turned off in `events.before_show`, and the window's color shows until the page paints. Windows' WebView2 uses `background_color` as its own background (`DefaultBackgroundColor`), so nothing is done there. WKWebView is touched only on pywebview whose `before_show` runs on the main thread (5.4 and later; `Event(self, True)`). On pywebview without `before_show` (before 5.3) it returns without registering, and on pywebview whose handler runs on another thread (5.3) it changes nothing. In both cases, and when it cannot turn the background off, it writes to stderr and the window opens as is (the consumers' `pyproject.toml` also allow pywebview before 5.3)

### Shared frontend scripts (web)

The consumer's `index.html` loads, in `<head>`: `common/settings.js`, `common/i18n.js`, its own `i18n.js` (which calls `window.analyzeI18n.install(DICT)`), `common/boot.js`, then `common/common.css` before its `style.css`; and at the end of `<body>`: `common/ui.js` and `common/update.js` before its `main.js`. `ui.js` is a classic script whose functions (`_createIcon()`, `_applyThemeMode()`, `_applyButtonIcons()`, `_addTitlesToggle()`, `_fillUrlInput()`, `_setNamedStatus()`, `_createTrackRow()`, `_replaceTrackRows()`, `_redrawKeepingFocus()`, `_afterResize()`, `_createTitleRow()`, `_addTip()`, `_reserveButtonWidth()`, `_classButtonWidth()`, `_renderError()` and the others) are globals that `main.js` calls; it reads `window.i18n` and the i18n keys `theme.title.*`, `theme.aria_state.*`, `track.tag_*`, `track.move_up`, `track.move_down`, `track.remove`, `track.name`, `titles.title.*`, `titles.aria_state.*`, `drop.overlay`, `err.prefix` and `btn.copy*` of the consumer's dictionary.

`common.css` gives every button and field (`button`, `input`, `select`, `textarea`) the page's font with `font-family: inherit`, instead of the engine's default control font.

A canvas does not take the page's font, so `ui.js` holds `CHART_FONT_FAMILY`, the families of the page's font in `common.css` in the same order (`tests/test_web.py` checks that they match). The consumers' charts and PNG export draw their text in it (`ctx.font = "10px " + CHART_FONT_FAMILY`), and their uPlot axes spread `CHART_AXIS_FONTS` into their options, which keeps uPlot's sizes. uPlot's legend is HTML text whose style sheet loads after `common.css` and names a font of its own, so `common.css` gives it the page's font with a selector of higher specificity (`body .uplot`). The consumer's chart scripts load before `ui.js` and read them when they draw. `analyze_common.testing.chart_font` fails when a consumer's script names a font of its own.

The input bar (`#browse-btn`, `#submit-btn`, `#add-btn`, `#load-btn`), the comparison queue (`#track-list`, filled with `_createTrackRow()`) and the compare bar (`#clear-btn`) look the same in both GUIs:

- `common.css` gives every button of the input bar and the compare bar its shape and a face by role: Browse and Clear All neutral (`--neutral-*`), Add Track green (`--add-*`), both defined here; Analyze and Load JSON from the consumer's `style.css` (`--primary-bg` / `--primary-bg-hover` / `--primary-fg`, `--load-bg` / `--load-bg-hover` / `--load-fg`), so each app keeps its accent. In the dark theme hover makes a face lighter. At 900 CSS px wide and narrower the bar wraps: the field takes a row of its own and the buttons share the row below it. The queue rows read `--track-bg`, `--track-tag-bg`, `--track-tag-fg` and `--track-remove` from `style.css`
- `_applyButtonIcons()` puts a folder icon on Browse and a document icon on Load JSON; their labels are `<span data-i18n>` inside the button, so the translation pass keeps the icon. `main.js` calls it before reserving the button widths. The icons appear when `main.js` runs, together with the theme toggle's icon. Chromium (WebView2) can paint the page before that, so on Windows the first frame can show these buttons without their icons
- `_createTrackRow(track, on)` makes one queue row: the track's color, its number, a tag of its kind (URL / FILE / JSON), its source ("Track n" while the titles are hidden), and the move up / move down / remove buttons (`.track-btn` with `data-action` up / down / remove; the slot of a move the row cannot make is a hidden placeholder). The consumer decides the kind of each source, puts the rows in with `_replaceTrackRows(list, rows, move)` (`move` is `{from, to}` after it swapped the tracks of those rows) and redraws them on a change of the theme, the language or the titles mode. `_replaceTrackRows()` hands a focused row button's focus to the button with the same action in the row at the same position (the last row when the queue got shorter), or to that row's remove button when that action has no button there now. After a move the focus follows its track to the other row, and the row itself takes it when the same action has no button there (a move to the top or the bottom), so a further key press does nothing

The status area (`#status`) has the same rule in both GUIs: one line's height reserved, so the results start at the same place.

The result title row, the save buttons and the Copy button of an error line also look the same in both GUIs:

- `common.css` styles the date and source line under the row (`.meta-info`); a source link in it keeps the line's color
- `_createTitleRow(title)` makes the row (`.title-row`) with the title as an `h2.result-title`; the consumer appends its save buttons (`.save-btn`) after it. The title sits on the left and wraps when it is long, and the buttons sit on the right. The title color is `--result-title-fg` from the consumer's `style.css`
- `common.css` gives `.save-btn` the shape of the compare bar's buttons and the primary face (`--primary-*`), and `.copy-btn` (made by `_renderError()`) the same shape, outlined (`--copy-bg`, `--copy-bg-hover`, `--copy-border`, `--copy-fg`, defined here with the error line's `--error-bg`)

`_redrawKeepingFocus(container, redraw)` runs a redraw that rebuilds what is inside `container` (the consumers' `#results`, which has `tabindex="-1"`): when the focus was inside `container` and the redraw took it out, `container` takes it; focus anywhere else stays where it is. The page goes back to the scroll position it had in a microtask queued after the redraw: taking out the old content makes the page shorter than that position while the redraw runs, and a uPlot chart the redraw makes has its final height only in a microtask of its own, queued before that one.

`_afterResize(then)` runs `then()` 200 ms after the last of a run of calls; the consumers call it from their `resize` listener and redraw in `then()`. When an input or a textarea has the focus at the first call of the run, a redraw through `_redrawKeepingFocus()` in `then()` goes back to the scroll position the page had at that call: in WKWebView (macOS), a change of the window's width while the URL field has the focus moves the page to the top before `then()` runs. Until then the page also goes back to that position on each `scroll` event, so a scroll during the run, the user's included, does not stay. The position is dropped when `then()` returns, whether it redrew or not.

### Fetching over HTTPS (network)

`ffmpeg_release._read()`, `update._open()` and the downloads of `build.py` make their HTTPS connections through `network` (`urlopen()`, or `HTTPSHandler` in an opener of their own).

- `connect()` tries the host's addresses in the order `getaddrinfo` returns them, each with the fetch's timeout and with the address as `getaddrinfo` gives it (an IPv6 scope id included), as `socket.create_connection` does. When every address fails, it raises `ConnectError`, an `OSError` that names each address with its own error (`could not connect to HOST port PORT (ADDRESS: ERROR; ...)`); `socket.create_connection` reports the last address's error only. urllib hands it on as the `reason` of a `URLError`
- `HTTPSHandler` is `urllib.request.HTTPSHandler` whose connections connect with `connect()`; TLS still checks the certificate against the host name. Plain `http://` goes through urllib's own handler
- `tests/test_network.py` fails when another module of the package calls `urllib.request.urlopen` / `urlretrieve` / `HTTPSHandler` or `http.client.HTTPSConnection` directly

### Tests the consumers share (testing)

`analyze_common/testing/` holds tests that check a consumer's own repository and environment, not this package: the consumer's `tests/conftest.py` calls `testing.configure(root, package)`, and a one-line test file of the consumer (`from analyze_common.testing.release_workflow import *`) has pytest collect them as the consumer's tests. A module reads `testing.app()` when it is imported, so `configure()` has to run in `conftest.py`. The modules' names do not start with `test_`, so this repository's own pytest does not collect them (they need a consumer's repository, and `yt_dlp_ejs` needs yt-dlp-ejs).

`release_workflow.py` compares the packages and versions in each release lock with uv's constrained resolution. Before comparing environment markers, it expands `and` / `or` groups, sorts the comparisons and removes duplicate or absorbed terms. Grouping and ordering changes such as `A and (B or C)` versus `(A and B) or (A and C)` compare equal; individual comparisons retain their variables, operators and values. It does not evaluate markers against the machine running the test.

### Bundled ffmpeg pin (ffmpeg_release)

The pin is the consumer's `build_assets/ffmpeg.json`: the series of ffmpeg / ffprobe each OS bundles, and the URL and SHA256 of the macOS builds and of their notices. Its form, and the earlier form that is still read, are in the docstring of `src/analyze_common/ffmpeg_release.py`. `analyze_common.build`, which the consumer's `build.py` runs, calls `load_pin()` / `btbn_asset()` / `fetch_macos_binary()`.

- macOS: `build.py` fetches the zips of the semnil/ffmpeg-macos-build release the pin names and checks the binary in each against the pinned SHA256 (a mismatch stops the build)
- The notices: `macos_arm64.notices` is the release's `NOTICES.txt`, the copyright notices and licences of the libopus and dav1d code in the macOS binaries. It is optional: the releases before `NOTICES.txt` have none. When the pin names it, `build.py` also fetches it, checked against its pinned SHA256, as `build_assets/bin/ffmpeg-NOTICES.txt`, and a macOS build stops without it (`check_prerequisites()`). When the pin has no `notices`, the build removes a copy an earlier build left. The consumer's spec bundles the file on macOS next to `THIRD_PARTY_LICENSES.txt` only when it exists, and the libopus and dav1d entries of `THIRD_PARTY_LICENSES.txt` point at `ffmpeg-NOTICES.txt next to this file` in words that hold with and without it. `analyze_common.testing.third_party_licenses` checks the pointer and the spec when the pin names `notices`
- Windows: `build.py` fetches the win64 gpl build of the pin's Windows series from `latest` of BtbN/FFmpeg-Builds. Its contents change daily, so the SHA256 is not pinned. When the series disappears from `latest`, the build stops
- The two series can differ: macOS takes the builds of a new semnil/ffmpeg-macos-build release at once, and Windows takes that release's series only when BtbN has its win64 gpl build (`windows_series()` below says which series it takes until then). A release made before that bundles a different series on each OS, and Windows catching up is a pin update, and a patch release, of its own
- Updates: the consumer's `.github/workflows/ffmpeg-watch.yml` runs `detect` daily and carries a new pin through to a patch release ([Automatic patch release](development.md#automatic-patch-release)). The release's URL holds its tag, which has a build number besides the version (`/releases/download/v9.1-1/ffmpeg.zip`), so the pin is taken from the assets of the latest release, read through the GitHub API
- To update the pin by hand, run the following command in the consumer. When the latest release or BtbN's `latest` gives a different pin, it writes the new one to the `--candidate` file and prints `pin_update=true`; copy that file to `build_assets/ffmpeg.json` then. The command sends `GITHUB_TOKEN` (or `GH_TOKEN`) to the GitHub API when it is set, and reads the API without a token otherwise. It needs the consumer's dependencies (`pip install -e .`), because importing `analyze_common` makes `__init__.py` load yt-dlp

  ```bash
  PYTHONPATH=vendor/py-analyze-common/src .venv/bin/python -m analyze_common.ffmpeg_release detect \
    --pin build_assets/ffmpeg.json --version-file src/<package>/__init__.py --candidate <tmpdir>/ffmpeg.json
  ```

- Verification: the consumer's `tests/test_ffmpeg_binary.py` runs the ffmpeg / ffprobe on PATH through the app's own code; what it compares is in the consumer's own documents. Given the directory of the bundled binaries in `EXPECT_FFMPEG_DIR`, it confirms the ffmpeg / ffprobe there are found first, with `find_executable()`, and fails instead of skipping when they are not. The release build (`.github/workflows/release.yaml`) runs this test on the copies inside the distributables (on Windows `dist/<app>/_internal/bin` collected by PyInstaller, on macOS `Contents/Frameworks/bin` of the `.app` after signing), and on failure it does not proceed to uploading the artifacts and creating the Draft Release. `analyze_common.testing.release_workflow` checks the position of that step and the directory it passes against the spec and `installer.iss`

The parts of `ffmpeg_release.py`:

- The release (`parse_macos_release()`): the release object of semnil/ffmpeg-macos-build that `releases/latest` of the GitHub API returns (`fetch_macos_release()`, with the token `detect` has, when it has one). Its tag is `v<version>-<n>`, where `<version>` is `MAJOR.MINOR` or `MAJOR.MINOR.PATCH` and `<n>` is a build number of digits (what the release workflow of semnil/ffmpeg-macos-build accepts), and it is neither a draft nor a prerelease (`releases/latest` returns neither). It takes the assets `ffmpeg.zip` and `ffprobe.zip`, and fails unless each of them is exactly one asset whose `browser_download_url` is `https://github.com/semnil/ffmpeg-macos-build/releases/download/<tag>/<tool>.zip`. When the release has `NOTICES.txt`, it takes it too, and fails unless it is one asset at `.../<tag>/NOTICES.txt`. The pin's `macos_arm64.series` is the `MAJOR.MINOR` part of the tag, and Windows takes that series when BtbN has it
- The SHA256 (`fetch_macos_build()`): the release publishes the digest of each zip in `<zip URL>.sha256`, one `sha256sum` line naming the zip. It reads that line, downloads the zip, fails when the zip's SHA256 differs, and returns the URL with the SHA256 of the binary inside, which is what the pin holds and what `fetch_macos_binary()` checks in `build.py`. The builds are not reproducible (each build gives the binary another SHA256), so the pin holds the digest of the binary the release published. The downloads send no token: GitHub redirects them to another host. `NOTICES.txt` is checked the same way against `NOTICES.txt.sha256` (`fetch_macos_notices()`), and the pin holds that file's own digest, which `fetch_macos_notices_text()` checks in `build.py`
- The macOS URLs of a pin (`validate_pin()`): each is `https://github.com/semnil/ffmpeg-macos-build/releases/download/<tag>/<tool>.zip` with a tag of the form above, both name the same tag, and the tag's series is `macos_arm64.series`. `macos_arm64.notices`, when present, is `.../<that tag>/NOTICES.txt` with a digest of 64 lowercase hex digits (a pin of the osxexperts.net builds has none). The pin a release tag holds (`pin_at()`, which `released_pin()` reads) may instead name an `https://www.osxexperts.net/` zip, the builds that older releases of the consumers bundle; `load_pin()` fails on such a pin, so `detect` and the macOS download of `build.py` stop on a pin file that still names one. The Windows download of `build.py` reads only the Windows series, with `load_pin(path, released=True)`, so a consumer whose pin is older than this library still builds on Windows
- BtbN (`btbn_asset()`): `ffmpeg-n{series}-latest-win64-gpl-{series}.zip` in `releases/tags/latest`. Fails when it is absent (lgpl builds are not used)
- The Windows series (`windows_series()`): the release's series when `latest` has its build, otherwise the newest series `latest` has a build of from the pin's Windows series up to the release's, compared as numbers (`9.10` is newer than `9.9`). Fails when it has none of them
- `detect` (CLI): reads the latest release and BtbN's `latest` on every run. When the release's series, either URL or the URL of its `NOTICES.txt` differs from the pin (a pin without `notices` differs from a release with one), it fetches both macOS builds with `fetch_macos_build()`, and the release's `NOTICES.txt` with `fetch_macos_notices()`; it does not download them otherwise. When the macOS builds or the Windows series differ from the pin, it writes the new pin to `--candidate`. While the Windows series stays behind the release's, it prints `BtbN/FFmpeg-Builds latest has no win64 gpl build of the <series> series; Windows bundles <series>` to stderr. Its output `series` is the macOS series and `windows_series` the Windows one. Whether a patch release is needed (`bump`) is `true` when `__version__` equals the latest `vX.Y.Z` tag and either the pin changes this time or the current pin differs from the pin that tag released. The pin a tag released (`released_pin()`) is the pin in the pin file at the tag, or, when the tag has none, the pin of the first commit after the tag that added the file. When neither exists, the latter comparison is not made
- `--pyproject` of `detect`, the consumer's `pyproject.toml`: `bump` is also `true` when `__version__` equals the latest `vX.Y.Z` tag and the version of the `yt-dlp==<version>` dependency differs between the file and that tag's copy of it (an older version counts too). `yt_dlp_version` is the file's version and `released_yt_dlp_version` the tag's. It fails when either has no single `yt-dlp==<version>` in `project.dependencies` (`yt_dlp_pin()`). Without the option both outputs are empty and the pins are not compared. It asks no server for newer yt-dlp versions
- `release_sha` of `detect`: when `__version__` is `MAJOR.MINOR.PATCH` and there is no `v{version}` tag, the commit in HEAD's first-parent history that introduced that version (`pending_release()`). The consumer's `ffmpeg-watch.yml` uses it to resume from the state where the version bump was merged but no tag was created, by passing that commit to `tag-release.yml`. Empty otherwise
- Exit status of `detect`: 3 when no address of a host it fetches from accepted the connection (`network.ConnectError`, on its own or as the `reason` of a `URLError`), 1 on any other failure (a timeout or an error after the connection included), 0 otherwise. The consumer's `ffmpeg-watch.yml` runs detect again on another runner on 3 ([Automatic patch release](development.md#automatic-patch-release))
- Fetching (`_read()`: the release, the BtbN listing, the zips' digests and the downloads) goes through `network.urlopen()` ([Fetching over HTTPS](#fetching-over-https-network)). The token goes only with the two GitHub API requests, and not to the address a response redirects to (`add_unredirected_header()`; urllib copies a header added with `add_header()` to the redirected request, whatever its host)
- On HTTP 429, `_read()` retries the same request once after the server's `Retry-After` delay (seconds or an HTTP date, as defined in [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.3)), only when the delay is valid and no longer than the fetch timeout. Leading and trailing spaces or tabs are ignored; HTTP dates accept all three HTTP formats, with obsolete two-digit years interpreted relative to the current time. Duplicate Retry-After fields and trailing data are rejected. It closes the error response before waiting and reports the URL, HTTP status and delay. A second 429, any other HTTP error, or an absent, invalid or longer delay fails with the URL, status and `Retry-After`; no runner retry is requested.
