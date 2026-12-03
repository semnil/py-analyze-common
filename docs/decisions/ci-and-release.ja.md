# CI and release decisions

> English version: [ci-and-release.md](ci-and-release.md)

analyze-loudness・analyze-spectrum・このライブラリの、ワークフローと Dependabot とリリースの経路について、閉じた判断の記録。今の動きは `AGENTS.md` (「yt-dlp version pin」「Releasing a consumer」) と、それぞれの `.github/dependabot.yml` のコメントにある。この文書には、何を選んだか、理由、却下した案、決定を開け直す条件を残す。`master` は利用側の既定のブランチ。

## ffmpeg-watch lands with a GitHub App's token

- **決定** (2026-10-21、semnil/analyze-loudness#86・semnil/analyze-spectrum#89): 利用側の `ffmpeg-watch.yml` の land ジョブは、Contents と Pull requests の書き込みだけを持つ GitHub App のトークンで push し、プルリクエストを開き、マージする。プルリクエスト自身が起こす `pull_request` と `pull_request_target` のワークフローを待つ。
- **理由**: `GITHUB_TOKEN` では、人の手なしに `master` の必須チェックを満たせない。前提は `docs/development.ja.md` (「Patch release for an ffmpeg update」) にあり、マージが拒まれた記録は上の 2 つのプルリクエストにある。
- **却下した案**:
  - 個人のアクセストークン: プルリクエストとマージが人の名前になり、トークンは期限が来るたびに作り直すことになる。
  - `GITHUB_TOKEN` のまま、人が走行を承認し、`workflow-checks.yml` に `pull_request` を足す案: 無人で出るリリースが無くなり、プルリクエストが検査そのものを書き換えて通せる。
  - `workflow_dispatch` で起こした走行から必須チェックを出す案: ルールセットはそのチェックを数えない。再び提案しない。
- **決定** (2026-11-09、semnil/analyze-loudness#201・semnil/analyze-spectrum#203・semnil/py-analyze-common#63): land は、プルリクエストを自分ではマージしない。プルリクエストで起きた 3 つのワークフローが成功したら、App のトークンで head のコミットに自動マージを有効にし、GitHub がマージするのを待つ。マージの前にステップが終わるときは、出る前にその自動マージを外す。
- **理由**: 同じ日に `codecov/project` が `master` の必須チェックになり、Codecov はそれを CI の走行の後に報告する。`gh pr checks --required` が並べるのは報告済みのチェックなので、その答えを見て行ったマージはルールセットに拒まれた。
- **限界**: ジョブが取り消されると、ランナーは割り込みの 7.5 秒後にステップのシェルを終わらせ、ステップはそのとき走っている呼び出しを待たない。自動マージが、エラーなしで有効のまま残りうる。今の動きは `docs/development.ja.md` (「Patch release for an ffmpeg update」) にある。
- **前提**: App が有効にした自動マージで GitHub が行うマージは、App 自身のマージと同じく、`master` への push の CI を起こす。そのため `tag-release.yml` が続く。その走行が来ないときは、次の `ffmpeg-watch.yml` の走行が、版上げのコミット (`release_sha`) に `tag-release.yml` を起こす。

## What Dependabot updates

- **決定** (2026-10-22、semnil/analyze-loudness#92・semnil/analyze-spectrum#95): 利用側それぞれの `.github/dependabot.yml` は、ワークフローの action、submodule、Python の依存 (`uv`) を更新する。`uv` のエントリは yt-dlp だけでなくすべての依存を対象にし、固定値どうしが食い違うプルリクエストは `test_locks_resolve_with_their_own_pins` (`analyze_common.testing.release_workflow`) が落とす。
- **理由**: Dependabot の `uv` の更新は、ロックファイルを作ったときの extra を付けずに間接の依存を上げるので、ほかのテストが通ったまま、ロックが解けなくなったプルリクエストを開くことがある。実例は上のプルリクエストにある。
- **却下した案**: `uv` を yt-dlp だけに絞る案。Python の依存を Dependabot から外す案。
- **スケジュール** (2026-10-25、semnil/analyze-loudness#114・semnil/analyze-spectrum#119・semnil/py-analyze-common#28): どのエントリも、cron のスケジュールで毎日 00:00 JST に走らせる。`interval: daily` は平日だけ走るため。
- **submodule のエントリは cooldown の外に置く** (2026-10-23、semnil/analyze-loudness#105・semnil/analyze-spectrum#110): Dependabot の既定の cooldown は submodule のコミットも待たせるので、`gitsubmodule` のエントリに `cooldown: exclude: ["*"]` を置く。`default-days: 0` は受け付けられない (1 から 90)。
- **yt-dlp-ejs** (2026-10-25、semnil/analyze-loudness#119・semnil/analyze-spectrum#124): analyze-loudness と analyze-spectrum は、yt-dlp が使う解析用のスクリプト `yt-dlp-ejs` に依存する。yt-dlp は、自分が期待する版のときだけこのスクリプトを使う。Dependabot は 2 つを 1 つのプルリクエストで動かし (`uv` のエントリの `yt-dlp` グループ)、食い違うと `tests/test_yt_dlp_ejs.py` が落ちる。却下した案: テストだけ、またはグループだけにする案 (片方だけがマージされうる)。extra の `yt-dlp[default]` を使う案 (パッケージが 6 つ増え、その影響は調べていない)。
- **このライブラリ** (2026-10-25): このライブラリの Dependabot にも `uv` のエントリを置き、`pyproject.toml` の yt-dlp の固定値を上げる。

## pyee is not updated on its own

- **決定** (2026-10-23、semnil/analyze-spectrum#106・semnil/analyze-loudness#102): 利用側それぞれの `uv` のエントリは、`pyee` を無視する。
- **理由**: pyee は playwright の間接の依存で、playwright は `pyee<15` を要求する。pyee だけを上げるプルリクエストは、`requirements/release.txt` が解けなくなり、必須チェックで落ち、毎日出し直される。pyee は固定していないので、playwright の更新でロックを解き直せば動く。pyee は `dev` の extra の playwright と一緒にだけ入り、出荷するアプリには入らないので、pyee のセキュリティ更新を止めても、出荷するアプリは変わらない。
- **却下した案**: `allow` に `dependency-type: direct` を置く案。間接の依存だけを上げるプルリクエストがすべて止まり、出荷する間接の依存 (pywebview と yt-dlp のもの) のセキュリティ更新も止まる。

## What Dependabot merges by itself

- **決定** (2026-10-22、semnil/analyze-loudness#98・semnil/analyze-spectrum#102・semnil/py-analyze-common#23): 3 つのリポジトリで同じファイルの `dependabot-auto-merge.yml` は、パッケージの種類と更新の種類で、自動マージを有効にするかを決める: `uv` は semver のどの水準でも、submodule は常に、GitHub Action は patch と minor の更新のとき。それ以外では自動マージを無効にする。
- **さらに絞った** (2026-10-23、semnil/analyze-loudness#101・semnil/analyze-spectrum#107・semnil/py-analyze-common#26): プルリクエストが 1 コミットで、それがイベントの head であり、Dependabot が書き、GitHub (`web-flow`) がコミットし、署名が検証済みのときだけにした。更新の情報は先頭のコミットだけから読まれ、amend したコミットは author が残って committer が変わるので、author だけでは、ほかの人の手が入っていないことが分からない。
- **置き換わった旧決定**: 2026-10-22 より前は、どの種類でも patch の更新だけをマージしていた。
- **却下した案**: 人がコミットを足したプルリクエストも、誰がコミットを書いたかを見ずにマージする案。

## The submodule pointer is moved by Dependabot

- **決定** (2026-10-31): 利用側の `vendor/py-analyze-common` の固定値は、Dependabot のプルリクエストとその自動マージが動かす。手で動かすプルリクエストは、そのつど頼まれたときだけ開く。規則とプルリクエストの順番は `AGENTS.md` (「Changes that span this library and the consumers」) にある。

## Detect runs again on another runner when it cannot connect

- **決定** (2026-11-09、semnil/py-analyze-common#60・semnil/analyze-spectrum#202・semnil/analyze-loudness#200): `detect` は、ホストのどのアドレスも接続を受け付けなかったときだけ終了コード 3 を返す。利用側の `ffmpeg-watch.yml` はそのとき自分を起こし直し、detect を別の runner で走らせる (3 回まで)。
- **理由**: ホストへつながらない runner は数分のあいだつながらないままで、その間もほかの runner はつながる (`AGENTS.md`「Patch release for an ffmpeg update」)。
- **却下した案**: 警告だけを出して、翌日の定期実行に任せる案。ワークフローを今のままにする案。同じ runner の中でやり直す案 (待ち時間を延ばす、つなぎ直す)。その runner からは通らない。
- **待つと決めたこと** (2026-11-11): ワークフローが自分を起こし直すことと、`detect_attempt` に渡す数値は、GitHub の上でまだ動いていない。試しにワークフローを起こして確かめることはせず、自然に起きるのを待つ。次に detect が接続に失敗したら、`retry` のジョブが `ffmpeg-watch.yml` を次に起こしたことと、そこで detect が 2 回目として動いたことを確かめる。

## Each OS takes its own ffmpeg series

- **決定** (2026-11-28): 固定値は OS ごとに系列を持つ。macOS は osxexperts.net のビルドをすぐに取り、Windows は BtbN の `latest` のリリースにページの系列の win64 gpl のビルドが出たときにその系列を取り、それまでは、今の系列からページの系列までの間で `latest` にある一番新しい系列を取る。`detect` が失敗するのは、`latest` にそのどれも無いときだけ。仕組みは `AGENTS.md`「Bundled ffmpeg pin (ffmpeg_release)」にある。
- **理由**: 両方の OS で 1 つの系列を持つ形では、osxexperts.net が出した系列のビルドが BtbN に無い間、`detect` が毎日失敗した。9.1 では、2026-11-22 から 2026-11-28 まで、両方の利用側で失敗した。FFmpeg は 2026-11-20 に `n9.1` のタグを付け、osxexperts.net は 2026-11-21 12:57 から 2026-11-22 12:49 (UTC) の間に 9.1 を出し、BtbN は 2026-11-27 にビルドを 9.1 に切り替えた (FFmpeg-Builds/FFmpeg-Builds の commit 36da811)。BtbN が 8.1 に切り替えたのは FFmpeg の `n8.1` のタグの 13 日後 (2026-03-16 から 2026-03-29)、9.0 は `n9.0` の 14 日後 (2026-08-03 から 2026-08-17)。
- **その結果**: Windows が追いつくまでの間のリリースは、OS ごとに違う系列を同梱する。Windows が追いつくことは、それだけで 1 回のパッチリリースになる。
- **却下した案**: BtbN にその系列が無い間は警告を出して成功で終え、FFmpeg のタグから決めた日数が過ぎたら失敗にする案。その期限を持たない案。`detect` を今のままにする案。`latest` にページの系列が出るまで、Windows は今の系列のままにする案 (2026-11-29)。osxexperts.net が 2 つ以上先の系列へ進んだとき、間の系列を使わず、BtbN が Windows の今の系列を消すと失敗する。

## macOS takes the builds of semnil/ffmpeg-macos-build

- **決定** (2026-12-03、操作者): 同梱する macOS の ffmpeg / ffprobe は、osxexperts.net のビルドに代えて、semnil/ffmpeg-macos-build でソースからビルドし、利用側はその公開したリリースの zip を取る。最初のリリース `v9.1-1` は、FFmpeg 9.1 に libopus 1.6.1 と dav1d 1.5.5 を静的にリンクしたもので、GPL の部品を含まず (`--disable-autodetect`)、macOS 11.0 以降で動く。固定値の形は変えず、SHA256 は zip の中のバイナリーの digest のままにする。`detect` は、GitHub API で最新のリリースを読み、新しい zip を、リリースが zip の隣に置く `.sha256` のファイルと照らす。まだ osxexperts.net を指す固定値のファイルは読み込みで失敗する。リリースのタグが持つ固定値だけは、それを指してよい。仕組みは `AGENTS.md`「Bundled ffmpeg pin (ffmpeg_release)」にある。
- **理由**: osxexperts.net は、2026-12-01 の analyze-spectrum の走行 (46765918910) で `detect` に HTTP 429 と `Retry-After: 5` を返し、2026-12-03 には、その時間を待って送り直した要求にも 429 を返した。両方の利用側で起きた (analyze-loudness 47033887846、analyze-spectrum 47033551567)。2026-12-03 に手元の機械から User-Agent `analyze-common` で取得したページは、04:26 から 04:27 (UTC) の 5 回とも 429 で、`ffmpeg91arm.zip` も 429 だった。macOS のリリースのビルドも、固定した zip を取得できない。先に ffmpeg.martin-riedl.de のビルドへ切り替えを作ったが、コミットしなかった。その後、操作者は、自分のリポジトリで ffmpeg をビルドすることにした。そのリポジトリのリリースは、バイナリーを作ったソースの tarball を持ち、ビルドの手順はリリースのタグにある。そのため、同梱する macOS のバイナリーに対応するソースの全部が分かる。
- **測った事実** (2026-12-03): `v9.1-1` のリリースのワークフロー (走行 47068956098) は約 5 分かかった。その ffmpeg は arm64 だけで、つながる先は macOS の `libSystem`・`libz` と、CoreFoundation・CoreVideo・CoreMedia のフレームワークだけ。`minos 11.0` で、署名はリンカーの ad hoc の署名 (利用側のリリースのビルドが `--force` で署名し直す)。大きさは 23 MB (zip は 11 MB)。リリースのアセットは、トークン無しのダウンロードで 200 を返した。16 個のファイル (mp3、AAC、FLAC、Vorbis、Opus、WAV、ALAC、WMA、AC-3、AIFF と、H.264、HEVC、VP9、AV1、VP8、ProRes の映像) で、runner でビルドした ffmpeg は、ffmpeg.martin-riedl.de の 9.1 のビルドと同じ integrated loudness・loudness range・true peak を出し、`-vn` の有無のどちらでも終了コード 0 だった。リサンプルした PCM の差は最大 1.49e-8。これを使って、analyze-loudness の `tests/test_ffmpeg_binary.py` と `tests/test_analysis.py` (45 件)、analyze-spectrum の `test_ffmpeg_binary.py`・`test_pcm.py`・`test_integration.py` (73 件) が通った。
- **その結果**: macOS のバイナリーのライセンスは LGPL version 2.1 以降になる (osxexperts.net のものは GPL version 2 以降)。Windows のものは GPL version 3 以降のまま (BtbN の gpl のビルド)。libopus と dav1d のライセンス (BSD) は、バイナリーの配布に著作権表示を添えることを求めるので、各利用側の `licenses/` に、GPL 3 と LGPL 2.1 の全文と並べて、その全文を置く。ビルドは再現しない (ビルドのたびにバイナリーの SHA256 が変わる) ので、固定値は、リリースが公開したバイナリーの digest を持つ。同じ FFmpeg の版の新しいリリース (`v9.1-2`) も固定値の更新になる。新しい FFmpeg の版が利用側に届くのは、semnil/ffmpeg-macos-build がその版のリリースを公開してからになる。
- **却下した案**: osxexperts.net のまま 429 が止むのを待つ案 (その間、見張りと macOS のリリースのビルドが止まる)。osxexperts.net にブラウザーの User-Agent を送る案 (1 回 200 が返ったが、サイトがほかのクライアントに掛けている制限をすり抜けることになる)。ffmpeg.martin-riedl.de のビルド (9.1 のリリースのビルドの設定は `--enable-gpl --enable-version3`、1 ファイルは約 67 MB、ビルドの手順のリポジトリにタグが無く、あるビルドを作った手順を特定できない)。eugeneware/ffmpeg-static (一番新しいリリース `b6.1.1` (2025-11-14) は ffmpeg 6.1.1)。evermeet.cx (Intel のビルドだけで、ページに Apple Silicon のビルドを作る予定は無いと書いてある)。Homebrew の ffmpeg 9.1 (本体が `/opt/homebrew` の下のライブラリー 18 個につながり、14 個の formula に依存する)。

## The full-length yt-dlp check runs on a local machine

- **決定**: yt-dlp の固定値を確かめる全長のダウンロードは、利用側の版上げの前に、手元の `.venv` で行う。CI で走らせる案は、再び提案しない。
- **理由**: GitHub のホストする runner からは、このダウンロードが最後まで進まない (`AGENTS.md`「yt-dlp version pin」)。
