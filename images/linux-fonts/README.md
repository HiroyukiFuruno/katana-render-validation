# Linux 検証用フォント

[SVG のカバレッジ検査](https://github.com/yukiyukiyukihiro/katana-svg-engine/actions/runs/51582179367/job/159439665331) では、ジョブの 3,585 秒のうち、Ubuntu パッケージの導入に 3,070 秒、検査に 489 秒かかった。[同じコミットの別ジョブ](https://github.com/yukiyukiyukihiro/katana-svg-engine/actions/runs/51582179527/job/159426824561) では導入が 11 秒で済んでいる。毎回のミラーの応答時間に左右されるのを避けるため、大きなフォントをイメージ作成時に取得する。

| タグ | 用途 |
| --- | --- |
| `<revision>` | Ubuntu 26.04 amd64 に IPA ゴシック、IPA 明朝、Noto CJK を導入したベースイメージ |
| `<revision>-archives` | GitHub ホストランナー向け。上と同じ Ubuntu の配布物 3 個だけを格納 |

ホストの検査では既定の書体、コンパイラー、Fontconfig、OS の識別情報を維持するため、後者だけを取得してオフラインで導入する。パッケージをそのまま使うことで設定ファイル、日本語フォントの代替リンク、ライセンス表示を維持する。フォントの描画検査とカバレッジはこれまで通り各リポジトリで行う。

| Ubuntu パッケージ | 検証した版 |
| --- | --- |
| fonts-ipafont-gothic、fonts-ipafont-mincho | `00303-23ubuntu1` |
| fonts-noto-cjk | `1:20240730+repack1-1build1` |

## 作成と検査

Ubuntu 26.04 の更新済み APT インデックスから `apt-get download fonts-ipafont-gothic fonts-ipafont-mincho fonts-noto-cjk` で取得したディレクトリを指定する。

```bash
bash images/linux-fonts/test.sh "$packages"
bash images/linux-fonts/build.sh "$packages" "$repository:$revision"
```

検査では 3 パッケージの SHA-256、書体 8 ファイル、Fontconfig 設定、著作権表示、代替リンクを照合する。専用ランナーでは `test.sh` に第 2 引数 `--check-runner` を渡すと、実際にホストへインストールして日本語のゴシック・明朝の選択先も確認する。

## 更新と利用

1. 新しいパッケージを採用する際は Ubuntu の署名済みインデックスと照合し、同一環境で導入前後のファイル、設定、描画結果を比較する。内容を確認してから `packages.sha256` と `installed.sha256` を一緒にレビューする。
2. 保護された main の検査を通過したコミットを使い、同じ入力から両タグを構築する。公開担当の認証済み環境から Docker Hub の `katana-render-fonts` リポジトリへ配布し、各タグのダイジェストを記録する。PR の検査に公開用の認証情報は不要。
3. ホスト検査では `bash images/linux-fonts/install.sh "$archive_image"` を使用する。引数には `docker.io/<namespace>/katana-render-fonts@sha256:<digest>` の形式で配布物用イメージを指定する。Fontconfig と開発ライブラリはホスト側で用意する。
4. 取得済みイメージのないランナーで、取得・展開・書体の選択確認までの実時間と、同じ検査の結果を記録する。OS 固有の検証証跡を別の OS に転用しない。

GitHub Actions では Ubuntu 26.04 x64 のホストで `yukiyukiyukihiro/katana-render-validation/.github/actions/linux-fonts@<commit>` を呼ぶ。Mac 検査の証跡を扱う場合は `macos-proof` と同じコミットを指定する。処理は開発ライブラリの有無を確認し、[公開イメージ](https://hub.docker.com/r/yukiyukiyukihiro/katana-render-fonts/tags)からパッケージを取り出す。取得したコンテナは起動しない。導入スクリプト、照合用の SHA-256、配布物用イメージのダイジェストはすべてレビュー済みの同一コミットで管理する。

更新時は新しいタグの匿名取得と内容の照合を終えてから、共通 Action の `image` の既定値を新しいダイジェストへ更新する。Ubuntu のパッケージを更新した場合は旧版の照合情報と混ぜず、切り替え前のコミットを利用中のリポジトリに対して以前のタグも維持する。
