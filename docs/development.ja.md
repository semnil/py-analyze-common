# Development procedures

> English version: [development.md](development.md)

analyze-loudness と analyze-spectrum (利用側) が、このライブラリーと共有する開発の手順。利用側のテストを git の worktree から走らせる、プルリクエストのコミットごとのテスト結果を取る、macOS で実アプリをマウスやキーボードの入力の合成なしで動かす、見た目の変更の画像を作る、失敗した yt-dlp のダウンロードを調べる、の順に書く。その後の節には、このライブラリーの CI の動き、利用側のリリースのしかた、リリースのジョブが入れるパッケージの固定のしかた、利用側の `ffmpeg-watch.yml` がすることを書く。以下、`<package>` は `analyze_loudness` か `analyze_spectrum`、`<product>` は `settings_dir()` に渡すフォルダー名 (`analyze-loudness` か `analyze-spectrum`)。

## Testing a consumer from a worktree

- 利用側の新しい worktree では、`vendor/py-analyze-common` が空になっている。先に `git -C <worktree> submodule update --init` を走らせる。
- 利用側の `.venv` には、主チェックアウトを指す editable install が入っている。テストは worktree から `PYTHONPATH=src <主チェックアウト>/.venv/bin/python -m pytest` で走らせ、`<package>.gui.__file__` を 1 回出して、どのツリーが import されたかを確かめる。
- まだコミットしていない、またはマージしていない py-analyze-common の worktree を当ててテストするときは、その `src` を先に、利用側自身の vendor のパスをその後ろに並べる: `PYTHONPATH=<共有の worktree>/src:<利用側の worktree>/vendor/py-analyze-common/src:src` (絶対パスで書く)。利用側の `src/<package>/__init__.py` は、vendor のパスが `sys.path` にまだ無いときだけ先頭に入れるので、vendor のパスを並べておけば、共有の worktree が前に残る。これが届くのは Python の import だけ。利用側のフロントエンドのテストは、`web/` の下の共有のファイルを、`vendor/py-analyze-common` からファイルのパスで読む (`tests/frontend/test_ui.html`)。そのため、それらのファイルの変更は、次の重ねるやり方でテストする。
- もう 1 つのやり方は、共有の worktree のファイルを submodule に重ねること: 共有の worktree の `src/` を、利用側の worktree の `vendor/py-analyze-common/src/` へ `rsync` する。共有のプルリクエストがマージされたら、`git -C <利用側の worktree>/vendor/py-analyze-common checkout -f --detach <マージコミット>` で置き換える前に、重ねた写しをマージコミットと `cmp` で比べる。利用側のプルリクエストを出す前に、submodule は利用側の `master` が指すコミットに戻しておく ([Changes that span this library and the consumers](../AGENTS.md#changes-that-span-this-library-and-the-consumers))。
- 利用側の `master` に同じやり方で共有のブランチ全体を `vendor/py-analyze-common` として重ねると、利用側の変更が届く前に Dependabot の submodule の更新が作る状態をテストできる。

## Per-commit test runs

プルリクエストの本文に載せるコミットごとのテスト結果は、作業ツリーからではなく、そのコミットから取り出したツリーで取る:

1. `git archive <commit> | tar -x -C <dir>`
2. `git ls-tree <commit> vendor/py-analyze-common` でそのコミットの submodule の固定値を読み、その位置で py-analyze-common の detached な worktree を作り、`<dir>/vendor/py-analyze-common` をその worktree への symlink にする
3. `<dir>` から `PYTHONPATH=src <主チェックアウト>/.venv/bin/python -m pytest` を走らせる。`PYTHONPATH=src` が無いと、`.venv` の editable install が、そのコミットのものではなく主チェックアウトのパッケージを import する。`<package>.__file__` と `analyze_common.__file__` を 1 回表示して、どちらも `<dir>` の下から来ていることを確かめる

対象コミットの `pyproject.toml` で `testpaths` を確認する。`testpaths = ["tests"]` があれば、上のコマンドはアプリの `tests/` にあるテストを集める。この設定がないと、pytest は `vendor/py-analyze-common/` の下のテストも集めることがある。どのテストを集めるかは、上のコマンドに `--collect-only -q` を付けて確かめる。rebase の後はテストを走らせ直す。

## Probing the real app on macOS

実際の GUI は、自分のプロセスの中から端から端まで動かせる。ページ自身の fetch と POST の経路が WKWebView の中で走り、マウスやキーボードの入力は合成しない。

### Keeping the user's settings out of a probe

- macOS の `settings_dir()` は、設定のフォルダーを `Path.home()` から決める。`Library/Application Support/<product>/settings.json` を置いた一時フォルダーを `HOME` に指定してアプリを起動すれば、利用者自身の設定ファイルは読まれず、書かれない。
- `<package>.gui` を自分のプロセスに import する probe (`gui.main()` を呼ぶスクリプトや、ハンドラーを同じプロセスで配信する Playwright の probe) は、ページのテーマ・言語・タイトルのボタンが押された時点で本物の設定ファイルを書く (押すと `/settings` へ POST するため)。`gui._settings.path` を一時ファイルへ向けるか、`gui` を import する前に、`analyze_common.settings.settings_dir` と `analyze_common.update.settings_dir` の両方を、一時フォルダーを返す関数に差し替える (利用側の `tests/conftest.py` の `_isolated_settings` と同じ形)。ページを読み込む前に、ストアのパスが一時フォルダーの下にあることを assert する。
- 保存しておく値は、OS の設定 (`defaults read -g AppleInterfaceStyle`、`defaults read -g AppleLanguages`) と逆のものを選ぶ。同じ値だと、撮った画像から、保存した値と、ページが OS から取る既定の値とを区別できない。

### Driving the page

- ソースから起動する場合: `webview.start` を、`drive` という関数を本物の `webview.start` に渡す関数 (`lambda **kw: real_start(drive, **kw)`) に差し替えてから `gui.main()` を呼ぶ。`drive` はウィンドウのスレッドの外で動く。`gui._window.events.loaded.wait()` の後に `evaluate_js` を呼び、たとえば `#url-input` に値を入れて `#analyze-form` の `requestSubmit()` を呼び `#results .title-row` が出るのを待つ、あるいは `#theme-toggle` をクリックする。`window.destroy()` でウィンドウを閉じる。
- ビルドした `.app` は、外からの `evaluate_js` を受け付けない。`Contents/MacOS/<実行ファイル>` を、環境変数を `HOME`・`TMPDIR`・`PATH=/usr/bin:/bin` だけにして直接起動すると、利用者の設定と、バンドルの外の ffmpeg から切り離せる。ページを操作するには、`.app` をコピーし、コピーの `frontend/index.html` に同じオリジンのスクリプトを 1 本足す。スクリプトは、結果をアプリの `/upload` に `.wav` の名前で送れば外へ渡せる (アプリはアップロードを `TMPDIR` の下に書く)。

### Capturing the window

- Quartz の `CGWindowListCopyWindowInfo` でプロセス ID からウィンドウ番号を引き、`screencapture -x -l<番号> <出力先>` で撮る。画像にはウィンドウの影が入り (`-o` を付けると入らない)、倍率 2 の画面ではウィンドウの大きさの 2 倍の画素になる。`screencapture` を走らせるプロセスには、Screen Recording の許可が要る。
- 落ち着いた後のウィンドウを撮るときは、1 秒おきに撮り、2 枚がバイト単位で一致するまで繰り返す。この撮り方では、起動の途中の見た目は分からない。起動の途中の色は、最初のフレームから読む。
- 実ポインターの下にウィンドウが開くと、ページの上にツールチップ (`.tip-popup`) が出る。撮る前に CSS で隠す。
- 画面が 2 つ以上あるときは、`webview.create_window(..., screen=webview.screens[i])` で画面を決め、`window.devicePixelRatio` を記録する。キャンバスのフォントの大きさは倍率込みの値になるので、画面に依る値は画面ごとに変わる。

### The README screenshots

利用側それぞれの `docs/screenshot.png` は、この手順で実アプリのウィンドウを撮ったもの: ダークテーマ、日本語、両アプリで同じ音源、既定のウィンドウの大きさ (1200 x 900)。撮る前に、画像に載る UI のプルリクエストがマージ済みか、ツリーが同じ状態かを確かめる。

### Probes whose result depends on the launch

実際の WKWebView のウィンドウでは、URL 欄にフォーカスがあるままウィンドウの幅が変わるとページが先頭へ動く現象 ([Shared frontend scripts](architecture.ja.md#shared-frontend-scripts-web) の `_afterResize()`) が、同じビルドでも、起動によって起きたり起きなかったりする。この probe は、アプリごとに 3 回以上の起動で行う。動かなかった起動が 1 回あるだけでは、「直った」と読めてしまう。

## Before and after images of a visual change

GUI の見た目を変えるプルリクエストの変更前後の画像は、`common.css` と利用側の `style.css` を 1 つのページに入れるハーネスを、ヘッドレスの Chrome で描いて作る。変更前の画像には変更の前の submodule のコミットの `common.css` を、変更後の画像には変更の後のものを使う: `--danger`、`--danger-fg`、`--error` は `common.css` が定義するので、その違いは、submodule の 2 つの版の間にだけ出る。

## When a yt-dlp download fails

リリースまでの経路には、YouTube からダウンロードするものが無い。そのため、固定した版がダウンロードできないことは、アプリでダウンロードが失敗して初めて分かる。失敗が報告されたら、版が原因かどうかを調べる:

1. 失敗したリリースが同梱する版 (そのリリースのタグの時点の、利用側の `pyproject.toml` の固定値。master の固定値は、その後に動いていることがある) を入れた `.venv` で、**全長のダウンロード**を走らせる。`--test` (先頭の 10 KiB だけを取る) では 403 を見つけられない:
   `.venv/bin/python -m yt_dlp -f bestaudio -o "<tmpdir>/%(id)s.%(ext)s" "<URL>"`
   報告された URL と、3 種類の動画 (普通の動画、ライブのアーカイブ、Short) で走らせる
2. 失敗したら、`pip install -U yt-dlp` で候補の版を入れて同じ確認をし、通った版を 3 つの `pyproject.toml` に、`AGENTS.md` の示す形 ([yt-dlp version pin](../AGENTS.md#yt-dlp-version-pin)) で書く。py-analyze-common を先にコミットする。その後、利用側の submodule の指す先は Dependabot が進める ([Changes that span this library and the consumers](../AGENTS.md#changes-that-span-this-library-and-the-consumers))。利用側では、`requirements/*.txt` を、`pyproject.toml` の変更と同じコミットで生成し直す ([Pinned release dependencies](#pinned-release-dependencies))。通った版が master に入ると、`ffmpeg-watch.yml` が次のパッチリリースを作る。失敗する版を固定した Draft の Release は、公開せずに消す

- この確認は CI ではなく、手元の `.venv` で走らせる: GitHub のホストする runner からは、手元の機械なら最後まで取れる版と URL でも、全長のダウンロードが yt-dlp の `Sign in to confirm you're not a bot` で止まる
- 1 本の動画の 1 回の 403 だけでは、版が壊れているとは言えない: 結論を出す前に、その動画をもう一度試し、別の普通の動画もダウンロードする
- ビルドが固定した版を入れたかどうかは、CI のジョブのログの `Collecting yt-dlp==<version>` で分かる

## CI of this library

CI (`.github/workflows/ci.yml`) は、プルリクエストと main への push で走る: その matrix は、Ubuntu 24.04 (`test`) と macOS 26 (`test-macos`) で、`fail-fast: false` で走る。どちらも Python 3.12 に `pip install -e . pytest pytest-cov` を入れ、`python -m pytest -q --cov --cov-report=xml` を走らせ、`coverage.xml` を artifact としてジョブ `coverage` に渡す。チェック `test` と `test-macos` は、main の必須チェックである。

ジョブ `test-tempdirs-windows` は、Windows Server 2025 で `tests/test_tempdirs.py` と Windows 専用のテスト 2 件を走らせる。`test_windows_frozen` は配布版のアプリが子プロセスを起動するときの設定を確かめる。`test_the_real_display_gives_a_window_position` は、メイン画面の作業領域を使ってウィンドウの位置を確かめる。このジョブも同じやり方でレポートを `coverage` に渡す。main の必須チェックには含まれない。

3 つのレポートが全部そろうと、`coverage` はそれぞれを `codecov/codecov-action` で Codecov へ送る。`.github/codecov.yml` が `codecov.notify.after_n_builds: 3` を設定しているので、Codecov は、先に届いたものからではなく、3 つのレポートの全部からステータスを出す。Codecov は、同じコミットのアップロードをまとめる。このジョブの `id-token: write` によって、アップロードは GitHub の OIDC のトークンで認証できる (`use_oidc: true`) ので、リポジトリは Codecov のトークンを持たない。プルリクエストでは、アップロードの失敗が `coverage` を失敗にする (`fail_ci_if_error: true`)。main への push では、ステップの `continue-on-error` が走行を緑のままにする。`codecov/project` は main の必須チェックで、3 つのアップロードが届いてから Codecov が報告する。`codecov/patch` は必須チェックではない。

GitHub では、初回の実行から 30 日間は再実行できる。`test-macos` にランナー（ジョブを実行するマシン）が割り当てられなかったときは、`gh run rerun <run-id> --failed` を使う。GitHub は失敗したジョブと、その結果を待つ `coverage` などのジョブを再実行する。Ubuntu と Windows が成功済みなら、`coverage` はその 2 つのレポートを再利用し、macOS の新しいレポートと一緒に送る。

GitHub Actions はレポートを成果物として 90 日間保存する（`.github/workflows/ci.yml` の `retention-days`）。Codecov は、coverage.py が各 XML ファイルの `timestamp` に書いた生成時刻を 90 日前の日付と比べる（`.github/codecov.yml` の `codecov.max_report_age: '90d ago'`）。どちらの期限も、GitHub で再実行できる期間をすべて含む。

## Releasing a consumer

手順は `AGENTS.md` ([Release procedure](../AGENTS.md#release-procedure)) にある。リリースの 2 つのワークフローが、その手順のほかにすること:

- `tag-release.yml` は、`__version__` を変えない push では何もせず、同じ名前のタグが別のコミットにすでにあるときは、それを動かさない。`workflow_dispatch` では、入力の `sha` のコミットを扱う。タグを付けるのは、そのコミットが master にあり、そのコミットか、同じツリーを持つ親のコミットで CI が成功しているときだけ (master の先頭を取り込んでからマージしたプルリクエストの head も含む)
- `release.yaml` は、タグの push と、タグに対する `workflow_dispatch` でも、ビルドしてリリースする (ブランチに対する `workflow_dispatch` は、ビルドだけをする)

## Pinned release dependencies

利用側のリリースのジョブは、ビルドのときに版を解決するものを何も入れない:

- Python のパッケージ: `requirements/release.txt` (`pyproject.toml` の依存と、その extra の `gui` と `dev`)。`requirements/release-build.txt` (それを入れる pip と、そのソース配布物とこのプロジェクトのビルドバックエンド) の後に、`--require-hashes --no-deps --no-build-isolation` で入れる。`sign-manifest` のジョブは、`requirements/sign-manifest.txt` (analyze_common が import する yt-dlp) だけを wheel で入れる
- ビルドの道具: Inno Setup (Windows) はその GitHub のリリースから、create-dmg (macOS) は GitHub がタグから作るソースのアーカイブをダウンロードし、どちらも `release.yaml` の SHA256 (`INNOSETUP_SHA256`、`CREATE_DMG_SHA256`) と照らす
- 固定しないもの: `build.py` がダウンロードする deno と、Windows の ffmpeg / ffprobe ([Bundled ffmpeg pin](architecture.ja.md#bundled-ffmpeg-pin-ffmpeg_release))

`requirements/*.txt` は、uv が `pyproject.toml` と `requirements/*.in` から生成する (uv は `pyproject.toml` の extra の `dev` にある)。`pyproject.toml` の依存 (yt-dlp の固定値も含む) を変えたら、利用側のルートで次を走らせる。新しい版を取るときは、最初のコマンドに `--upgrade` を足す:

```bash
uv pip compile pyproject.toml --extra gui --extra dev --universal --python-version 3.12 --generate-hashes -o requirements/release.txt
uv pip compile requirements/release-build.in -c requirements/release.txt --universal --python-version 3.12 --generate-hashes -o requirements/release-build.txt
uv pip compile requirements/sign-manifest.in -c requirements/release.txt --universal --python-version 3.12 --generate-hashes -o requirements/sign-manifest.txt
```

`--python-version` は、`release.yaml` の `python-version` の値。利用側の `tests/test_release_workflow.py` は、次のどの場合にも失敗する。そのため、`pyproject.toml` を変えてこれらのファイルを生成し直していないブランチは、誰が開いたものでも CI を通らない:

- `requirements/release.txt` が `pyproject.toml` を満たさない
- ファイルが、ほかのオプションで生成されている
- ファイルの先頭にあるコマンドを、そのファイル自身の固定値を条件にして走らせると、uv が解決を見つけられない (同じファイルの別のパッケージの要求を破る固定値がある)
- uv の見つけた解決に、ファイルが固定していないパッケージか、別の環境マーカーで固定しているパッケージがある (リリースのジョブは `--no-deps` で入れるので、そのプラットフォームでは入らない)。または、ファイルが固定しているパッケージが、解決に無い

Dependabot は、利用側の `.github/dependabot.yml` の `pyobjc` のグループで、`pyobjc-core` と `pyobjc-framework-*` をまとめて更新する。

## Automatic patch release

利用側の `.github/workflows/ffmpeg-watch.yml` が毎日 (と `workflow_dispatch` で) することを、ジョブごとに書く。Draft の Release ができるまで、人の手は入らない。ボットは、レビュー無しでプルリクエストをマージする。

前提:

- 利用側のリポジトリに GitHub App を入れ、リポジトリの権限 Contents (読み書き) と Pull requests (読み書き) を与える。その client ID をリポジトリの変数 `FFMPEG_WATCH_APP_CLIENT_ID` に、秘密鍵 (`.pem` の中身) をリポジトリの secret `FFMPEG_WATCH_APP_PRIVATE_KEY` に置く。land が作るトークンは、この 2 つの権限だけを持つ。変数か secret が無いと、land は最初のステップで失敗する
- 同じ App を semnil/ffmpeg-macos-build にも入れ、そのリポジトリにも同じ変数と secret を置く。利用側の `.github/workflows/ffmpeg-build-dispatch.yml` は、そのリポジトリと Contents だけに限った App のトークンで、毎日そのリポジトリへ `repository_dispatch` のイベント `check-upstream` を送る。そのリポジトリの `upstream.yml` は、App のトークンでプルリクエストを開く (そのリポジトリの README の「Workflows」の節)。そこに App が入っていないと、`ffmpeg-build-dispatch.yml` は最初のステップで失敗し、ffmpeg-macos-build が上流の新しいリリースを確かめるのは、人が `upstream.yml` を手で走らせたときだけになる

ジョブは、次の順に走る:

1. detect: ジョブが始まった時点の master の先頭を、タグと履歴も含めて checkout し、`build_assets/ffmpeg.json` を semnil/ffmpeg-macos-build の最新のリリースと BtbN の `latest` と比べる ([Bundled ffmpeg pin](architecture.ja.md#bundled-ffmpeg-pin-ffmpeg_release))。macOS はそのリリースのビルドを取り (変わったときは、zip ごとにリリースが載せる SHA256 と照らす)、Windows は `latest` にリリースの系列があればその系列を取り、無ければ、今の系列からリリースの系列までの間で `latest` にある一番新しい系列を取る。そのどちらかが固定値と違うとき (新しいリリースが出たとき、リリースが変わらないまま `latest` に新しい Windows の系列が出たときも含む) に、新しい固定値を作る。`__version__` が最新の `vX.Y.Z` のタグと等しく、かつ、今回固定値が変わるか、今の固定値がそのタグでリリースした固定値 (タグの中の固定値のファイル。タグにファイルが無いときは、タグの後でファイルが最初に足されたときの固定値) と違うか、`pyproject.toml` の `yt-dlp==` の固定値 (master では Dependabot のプルリクエストが動かす。[yt-dlp version pin](../AGENTS.md#yt-dlp-version-pin)) がそのタグのものと違うときに、パッチリリースを作る
2. smoke: detect が記録したコミットそのものを checkout し、macOS と Windows の runner で、そのコミットの固定値 (`pin_update=true` のときは、候補の artifact で置き換える) を使って `build.py --ffmpeg-only` で取得したバイナリーに、`tests/test_ffmpeg_binary.py` を走らせる
3. land: 固定値のプルリクエスト (`ffmpeg-watch/pin-<macOS の系列>-<Windows の系列>-<run id>-<attempt>`) と、版上げだけのプルリクエスト (`ffmpeg-watch/bump-v<version>-<run id>-<attempt>`、`chore: update the version to vX.Y.Z`。本文には、detect の読んだ ffmpeg の系列と yt-dlp の版、最新のリリースの yt-dlp の版 (違うときだけ) を書く) を、この順に開く。push、プルリクエストを開くこと、自動マージを有効にすることは GitHub App のトークン (上の前提) で行い、プルリクエストと走行を読むのは GITHUB_TOKEN で行う。それぞれのプルリクエストは、`pull_request` の CI (`Test 🧪`) と `dependabot-auto-merge.yml` (`auto-merge`) の走行、`pull_request_target` の `workflow-checks.yml` (`action-pins`) の走行を起こす。head のコミットでその 3 つの走行が成功すると、land はそのコミットに自動マージを有効にし (`gh pr merge --auto --merge --match-head-commit`)、GitHub がプルリクエストをマージするのを待つ。GitHub は、master のルールセットの必須チェックが全部通ったときにマージする。`gh` は、プルリクエストがもうマージできると読み取ったときは、自分でマージする。`gh` が読み取った後に最後の必須チェックが通ったプルリクエストには、GitHub が自動マージを有効にすることを拒む (`Pull request is in clean status`)。そのため land は、この呼び出しを 10 秒おきに 3 回まで行う。必須チェックの 1 つの `codecov/project` は、CI の走行の後に Codecov が報告する。`gh pr checks --required` が並べるのは報告済みのチェックだけなので、このコマンドの答えを見て行うマージは、`codecov/project` が報告される前になることがあり、ルールセットがそれを拒む。版上げのマージの後、master への push の CI の走行が成功すると、`tag-release.yml` がマージコミットにタグを付ける ([Release procedure](../AGENTS.md#release-procedure) の手順 2)。これらのプルリクエストに GITHUB_TOKEN は使わない: GITHUB_TOKEN が開くプルリクエストは `pull_request_target` の走行を起こさず、その `pull_request` の走行は承認を待つ。また、`workflow_dispatch` で起こした走行のチェックは、master のルールセットの必須チェックとして数えられない (そういうプルリクエストのマージは、`3 of 3 required status checks are expected.` で拒まれた)
4. 人が Release を公開する ([Release procedure](../AGENTS.md#release-procedure) の手順 4)

- detect が 3 で終わったとき (ホストのどのアドレスも接続を受け付けなかったとき。[Bundled ffmpeg pin](architecture.ja.md#bundled-ffmpeg-pin-ffmpeg_release))、detect のジョブは警告を出して成功で終わり、ジョブ `retry` が、入力 `detect_attempt` を 1 つ増やして master で `ffmpeg-watch.yml` を起こす。これで detect は別の runner で走る。3 回目も 3 で終わると、detect は走行を失敗にする。ホストに接続できない runner は、ほかの runner が接続できる間も、数分のあいだ接続できないままのことがある
- 前の走行のプルリクエスト (head が `ffmpeg-watch/` の、開いているプルリクエスト) が残っているとき、land は何も変えずに失敗する。そのプルリクエストを閉じるかマージしてから、もう一度走らせる。ブランチ名は走行ごとに違う (run id と attempt) ので、プルリクエストを開く前に失敗した走行が push したブランチは、次の走行の push とぶつからない (そのブランチは、プルリクエストの無いまま残る)。固定値のプルリクエストだけがマージされ、版上げが残っているとき、次の走行の detect は、「今の固定値が、最新のタグがリリースした固定値と違う」として、版上げから再開する。版上げがマージされたのにタグが無いとき (たとえば、その push の CI の走行が失敗したとき)、次の走行の detect は、`__version__` をその値にした master のコミットを報告し (`release_sha`)、land がそのコミットを渡して `tag-release.yml` を起こす。タグがすでにあれば、何もしない
- smoke か、プルリクエストの走行のどれか (CI、auto-merge、action-pins) が失敗したとき、または走行が 3 分以内に始まらないとき、land はそこで止まり、マージしない
- land は、PR ごとにブランチを作るために master を fetch し、取った `build_assets/ffmpeg.json` を比べる。その固定値が detect の比べたもの (detect の出力 `pin_blob`。detect が取り出した commit の固定値の blob) でないとき、land は固定値の PR のブランチを push する前に失敗する。そのため、detect の後に master で変わった固定値を、新しい固定値で上書きしない。その固定値が smoke の試したもの (`pin_update=true` のときは新しい固定値、それ以外は detect の比べた固定値) でないときは、版上げのブランチを push する前に失敗する。どちらの失敗でも、もう一度走らせる: 次の走行の detect が、master の固定値と比べる。その fetch の後に master で変わった固定値 (land がブランチを push する間や、PR がマージを待つ間に変わったもの) は確かめない。`master` の必須チェックは、ブランチが最新であることを求めないため ([Releasing a consumer](../AGENTS.md#releasing-a-consumer))
- land が、GitHub がプルリクエストをマージするのを待っている間、自動マージを有効にする呼び出しの 3 回目の失敗、必須チェックの失敗、マージされないまま閉じられたプルリクエスト、マージの無いままの 10 分は、どれも land を止める。land がプルリクエストの自動マージを有効にした後は、プルリクエストがマージされるか閉じられる前に land のステップを終わらせるもの (上のどれかの停止、失敗したコマンド、取り消されたジョブのステップに runner が送る SIGINT) が何であっても、ステップは出る前に GitHub を呼んで、その自動マージを外す。そのため、後から通ったチェックがプルリクエストをマージすることは無い。その呼び出しが失敗すると、ステップはエラー `could not turn the auto-merge of #<number> off, so it can still merge` で失敗する。取り消されたジョブでは、runner は SIGINT の 7.5 秒後に SIGTERM でステップのシェルを終わらせ (actions/runner `src/Runner.Sdk/ProcessInvoker.cs`)、ステップは、そのときまだ走っている呼び出しを待たない: その呼び出しが終わらなければ、自動マージは有効のまま残り、エラーは報告されない
