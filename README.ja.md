# py-analyze-common

[![テストカバレッジ](https://codecov.io/gh/semnil/py-analyze-common/branch/main/graph/badge.svg)](https://codecov.io/gh/semnil/py-analyze-common)

> For the English version, see [README.md](README.md).

analyze-loudness / analyze-spectrum (以下 consumer) で共有するユーティリティライブラリー。
プラットフォーム抽象化、ffmpeg/ffprobe ラッパー、yt-dlp ダウンロード、JSON 安全化、アプリの自動更新、テーマ・言語・タイトルの表示の設定の保存、2 つのグラフィカルな画面 (GUI) のアプリが共有するリクエスト処理とフロントエンドのファイル、consumer のビルド、consumer が自分のリポジトリに対して走らせるテストを提供する。

## Modules

パスは `src/analyze_common/` からの相対パス。`installer/auto_update.iss` だけはリポジトリのルートからの相対パス。

- `__init__.py` — 公開 API (`__all__`) と `__version__`
- `platform.py` — OS 判定、subprocess kwargs、frozen build 検出、`find_executable()` (PATH 上のプログラムの絶対パス)
- `theme.py` — ダークモード検出 (Windows レジストリ / macOS `defaults` / Linux `gsettings` + `kreadconfig5`)
- `ffmpeg.py` — `ffmpeg_kwargs()` (LC_ALL=C 付き subprocess kwargs)、`run_ffmpeg()` (プロセスと一緒に終わるプログラムのための `subprocess.run()`)、`probe_info()` (ffprobe JSON パース)
- `download.py` — `download_audio()` (yt-dlp)、`sanitize_filename()`、`compute_middle()`、`is_url()`
- `programs.py` — `start_program()`: プロセスと一緒に終わるプログラムを起動する。`run_ffmpeg()` と yt-dlp が走らせるプログラムはこれを通して起動する
- `json_util.py` — `json_safe()` (NaN/Infinity を None に変換)
- `update.py` — 自動更新のクライアント (`UpdateConfig`、`Updater`、`hold_instance_mutex()`)。GitHub の最新の Release の `latest.json` を確認し、インストーラーを取得して Ed25519 署名を検証し、Windows はインストーラー、macOS は `.app` の入れ替えで適用する。更新の流れは [docs/auto-update.ja.md](docs/auto-update.ja.md) にある
- `settings.py` — 製品ごとのユーザー設定ファイル (JSON) の読み書き (`SettingsStore`、`settings_dir()`)。自動更新の「起動時に確認」と、テーマ・言語・タイトルの表示を置く
- `ui_settings.py` — テーマ・言語・タイトルの表示の設定 (`UiSettings`)。値の検証、pywebview のウィンドウの背景色、ページへ保存値を渡すスクリプト。`show_window_color_until_paint()` は macOS で、ページが描かれるまでウィンドウの背景色を見せる
- `ed25519.py` — Ed25519 署名の検証 (RFC 8032、純 Python。検証のみ)
- `update_manifest.py` — 継続的インテグレーション (CI) で `latest.json` を作って署名するコマンドラインツール (CLI) (`python -m analyze_common.update_manifest sign | public-key`)。署名は `openssl pkeyutl -rawin`
- `ffmpeg_release.py` — 同梱する ffmpeg / ffprobe の固定値 (consumer の `build_assets/ffmpeg.json`) の読み書き、semnil/ffmpeg-macos-build のリリース (macOS) と BtbN/FFmpeg-Builds (Windows) からの取得と SHA256 の照合、新しいビルドの検出 (`python -m analyze_common.ffmpeg_release detect`)
- `server.py` — 両 GUI が起動する HTTP サーバー `GuiServer`、両 GUI が共有する上限 `CACHE_MAX_ENTRIES` と `MAX_TRACKS`、両 GUI のサーバーが共有するリクエスト処理 `GuiHandler` (Host と Content-Type の検査、`/common/*`、`/browse`、`/save-image`、`/settings`、`/update/*`、JSON と改行区切りの JSON (NDJSON) の応答)。consumer のハンドラーはこれを継承して自分の状態とエンドポイントを足す
- `window.py` — OS ごとのプロセスとウィンドウの設定: Windows では AppUserModelID (`set_app_user_model_id()`)。タスクバーに EXE のアイコンが出る。ウィンドウを作業領域の中央に置く位置 (`centered_window_position()`) も Windows で返す。macOS では Quit のときに atexit の関数を走らせる (`run_atexit_on_app_quit()`)
- `tempdirs.py` — プロセスをプログラムの動作中のインスタンスとして示す `InstanceLock` と、強制終了されたプロセスが残した一時フォルダーを、他のインスタンスが動いていなければ消す `sweep_orphan_tempdirs()`
- `network.py` — 接続に失敗したとき、試した全てのアドレスとそれぞれのエラーを示す HTTPS の取得 (`urlopen()`、`HTTPSHandler`、接続できなかったときの `ConnectError`)。`ffmpeg_release.py`、`update.py`、`build.py` はこれを通して取得する
- `build.py` — consumer のビルド: 同梱する素材 (deno、ffmpeg / ffprobe、uPlot) の取得、uPlot と `checksums.json` の照合、PyInstaller、Inno Setup のインストーラーとディスクイメージ (DMG)。consumer の `build.py` は自分の名前 (`App`) を `main()` に渡す
- `icons.py` — consumer の `build_assets/icon_draft.svg` から `icon.ico`、`icon.png`、`icon.iconset/` を作る (`python -m analyze_common.icons build_assets`。resvg-py と Pillow が必要)
- `testing/` — consumer が自分のリポジトリに対して走らせるテスト: `release.yaml` と `requirements/*.txt` (`release_workflow`)、`THIRD_PARTY_LICENSES.txt` が書く OS ごとの ffmpeg のライセンスと、そこが挙げるライセンスの全文とその同梱、macOS のビルドのライブラリーの通知の同梱 (`third_party_licenses`)、yt-dlp に対する yt-dlp-ejs (`yt_dlp_ejs`)、canvas の文字のフォントファミリー (`chart_font`)。consumer の `tests/conftest.py` が `testing.configure()` を呼ぶ
- `web/__init__.py` — `web/` のファイルのパス (`WEB_DIR`、`COMMON_CSS`、`SETTINGS_JS`、`UPDATE_JS`、`I18N_JS`、`BOOT_JS`、`UI_JS`)
- `web/common.css` — 両 GUI 共通の CSS 変数と部品のスタイル。パスは `COMMON_CSS`
- `web/settings.js` — 両 GUI 共通の、保存したテーマ・言語・タイトルの表示の受け取りと保存 (`window.analyzeSettings`)。パスは `SETTINGS_JS`
- `web/update.js` — 両 GUI 共通の設定ボタン・設定ダイアログ・更新の確認の流れ。パスは `UPDATE_JS`
- `web/i18n.js` — 両 GUI が共有する en / ja の翻訳。GUI の `i18n.js` が辞書を `window.analyzeI18n.install()` に渡し、`window.i18n` ができる。パスは `I18N_JS`
- `web/boot.js` — CSS を描く前に、テーマと言語を `<html>` に付ける。パスは `BOOT_JS`
- `web/ui.js` — 両 GUI の `main.js` が呼ぶ UI の部品: canvas の文字のフォント (`CHART_FONT_FAMILY`、`CHART_AXIS_FONTS`)、比較のトラック数の上限 (`MAX_TRACKS`)、アイコン、テーマ切り替えボタンの描画、タイトルを伏せるボタン、入力欄の横のボタンのアイコン、比較の待ち行列の行、描き直しでのフォーカスとスクロール位置の維持、ウィンドウの大きさが変わった後の描き直し、結果のタイトル行、ツールチップ、ボタン幅の確保、ドロップ時の表示の文言、ステータス欄のエラー行。パスは `UI_JS`
- `installer/auto_update.iss` — Inno Setup の include。自動更新で起動されたインストーラーがアプリの終了を待ち、インストール後にアプリを起動する

## Usage (as a git submodule)

```bash
git submodule add https://github.com/semnil/py-analyze-common vendor/py-analyze-common
```

consumer は `vendor/py-analyze-common/src` を `sys.path` に追加し、`analyze_common` からインポートする。

## Building a consumer

consumer の `build.py` は、自分の名前を渡して `analyze_common.build` を走らせる:

```bash
python build.py              # アセットのダウンロード + PyInstaller バンドル
python build.py --installer  # + Inno Setup インストーラー (.exe) / DMG (macOS)
```

前提条件:

- PyInstaller (`pip install pyinstaller`、または `dev` extra) と certifi (`pip install -e ".[gui]"`)。無いとビルドは止まる
- Inno Setup 6 (Windows のインストーラーを生成するときのみ)
- create-dmg (macOS の DMG を生成するときのみ: `brew install create-dmg`)

`build.py` が以下を自動ダウンロード:

- ffmpeg / ffprobe (Windows: BtbN/FFmpeg-Builds、macOS: semnil/ffmpeg-macos-build のリリース。OS ごとの系列と macOS の URL と SHA256 は `build_assets/ffmpeg.json`)
- deno (GitHub の最新リリース。yt-dlp の YouTube JavaScript 抽出に必要)
- uPlot (jsDelivr CDN)

yt-dlp は Python 依存 (`pyproject.toml`) として管理され、PyInstaller が自動的にバンドルする。

uPlot は `build_assets/checksums.json` の SHA256 と照合し (`python build.py --update-checksums` で更新)、macOS の ffmpeg / ffprobe は `build_assets/ffmpeg.json` の SHA256 と照合する。deno と Windows の ffmpeg / ffprobe は固定しない。

| フラグ | 説明 |
|---|---|
| `--installer` | インストーラー (Inno Setup / DMG) も作る |
| `--skip-download` | アセットのダウンロードを省く |
| `--skip-build` | PyInstaller を省く (`dist/` がある前提) |
| `--update-checksums` | アセットをダウンロードし、`build_assets/checksums.json` を更新して止まる |
| `--ffmpeg-only` | ffmpeg / ffprobe だけを `build_assets/bin/` にダウンロードして止まる |

## Platform notes

- Linux ダークモード検出の優先順位:
  1. GNOME: `gsettings get org.gnome.desktop.interface color-scheme`
  2. GNOME: `gsettings get org.gnome.desktop.interface gtk-theme`
  3. KDE: `kreadconfig5 --group General --key ColorScheme` (値に "dark" を含めば True)
- 上記いずれも利用できない環境 (XFCE / Cinnamon 等で kreadconfig5 未インストール) では `False` フォールバック。
- `subprocess_kwargs()` の戻り値は呼び出しごとに新規 `dict` を生成する。呼び出し側でキャッシュ・再利用しないこと (frozen ビルドの DYLD_* 復元は環境変数の現時点スナップショットに依存する)。
- `probe_info()` は ffprobe を、`download_audio()` は yt-dlp に渡す ffmpeg (`ffmpeg_location`。yt-dlp は同じフォルダーの ffprobe を使う) と deno (`js_runtimes={"deno": {"path": ...}}`) を、`find_executable()` が返す絶対パスで起動する。`find_executable()` は `PATH` のうち絶対パスの項目だけを順に探すので、現在のフォルダーを探すのは `PATH` がそのフォルダーを絶対パスで挙げているときだけになる。Windows では、パスを付けないプログラム名は、実行中の EXE のフォルダー、現在のフォルダー、システムのフォルダーの順に探され、`PATH` は最後になる ([CreateProcessW](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-createprocessw))。Windows では、yt-dlp 自身が deno を探すときも、`PATH` より先に現在のフォルダーを見る (`yt_dlp/utils/_jsruntime.py` の `_find_exe()`)。
- Windows の `find_executable(name)` が探すのは `name + ".exe"` だけ。`CreateProcess` がパスを付けない名前に足す拡張子で、`.bat` や `.cmd` だと `cmd.exe` を通して動く。ほかの OS では、実行できるファイルでなければならない。
- `PATH` に ffprobe が無いと、`probe_info()` はプロセスを起動せずに `FileNotFoundError` を送出する。ffmpeg が無いと、`download_audio()` は yt-dlp を呼ばずに `FileNotFoundError` を送出する。deno が無いときは yt-dlp を JavaScript の実行環境なしで動かす (`js_runtimes={}`)。

## Compatibility policy

- 公開 API は `src/analyze_common/__init__.py` の `__all__` が唯一のソース。`__all__` に無いシンボルは internal 扱いで予告なく変更・削除される可能性がある。
- Semantic Versioning に準ずる:
  - `MINOR` (x.y.z から x.y+1.0) では後方互換を保つ。新規 API 追加のみ。
  - `MAJOR` (x.y.z から x+1.0.0) で破壊的変更を許可。破壊的変更を含むコミットはメッセージ本文に内容を書く。
- 変更履歴は `git log` を参照。

## License

MIT
