# Apple Silicon のローカル検査

Draft の作業ツリーをクリーンにして、対象の PR と同じコミットで実行する。
PR の base が先行した場合は最新版を取り込み、影響のある検査を再度行う。
公開するのは所有者が実行した検査の要約だけとし、環境変数や入力資料、出力ログは Mac に置く。

共通基盤のプロセス検証を行う例を示す。Python は対象 workflow と同じ系列を使う。

```sh
rtk proxy python3 -B scripts/macos_proof/collect.py \
  --repo yukiyukiyukihiro/katana-render-validation \
  --pr "$PR" --workflow .github/workflows/native-process-proof.yml
```

- 引数に `--publish` を加えた実行では、検査終了時に同じ Draft のままかを確認し、所有者のコメントを投稿する。投稿後に GitHub から再取得し、一致を確認する。
- 過去の KRR 入力が必要な検査には `--baseline /path/to/katana-render-runtime` を渡す。対象のコミットから必要なファイルだけを一時展開して回収する。
- 利用側では、その workflow が参照する共通基盤と同じコミットの `collect.py` を使い、利用側のルートで実行する。
- `tmp/macos-evidence/owner-*` に各コマンドと終了コード、所要時間、標準出力、標準エラーを記録する。検査に失敗した場合も原因を確認できる。
- 検査を追加または変更するときは、対象の全工程を照合してからコマンド一覧と手順のダイジェストを一緒に更新する。共通 action の参照は利用側の40桁のコミット ID を照合対象に含める。

## リポジトリ単位の実行

対象のリポジトリで PR の HEAD をチェックアウトし、変更が残っていないことを確認する。
`VALIDATION` にはそのリポジトリが固定する共有基盤のディレクトリを指定する。
共有基盤自身の場合は現在のディレクトリを指定する。
例では Mermaid の登録内容を確認した後に、Draft の全対象を順番に実行する。

```sh
rtk proxy python3 -B "$VALIDATION/scripts/macos_proof/collect_all.py" --repo yukiyukiyukihiro/katana-render-mermaid --check
rtk proxy python3 -B "$VALIDATION/scripts/macos_proof/collect_all.py" --repo yukiyukiyukihiro/katana-render-mermaid --pr "$PR" --publish
```

`--check` は手元の登録状況の確認に限る。検査結果を作成・投稿しない。
`--publish` を外すと手元で検査と記録だけを行う。
共有基盤の全件実行では `--baseline /path/to/katana-render-runtime` を付ける。
Python 3.13 と 3.15 の各系列を利用できる状態で実行する。
各 workflow の使用ツールは実行前後に測定する。
KRR 本体は同じ入口で `--repo yukiyukiyukihiro/katana-render-runtime` を指定する。
KRR 固有の範囲と証跡形式を維持するため、既存の `scripts/release/local_macos_evidence.py` に処理を渡す。
KRR の `--check` では既存の入口と workflow の存在のみを確認する。

各リポジトリで投稿を終えてから Ready にする。既にマージされた変更の結果をさかのぼって提出しない。
検査失敗時は失敗した工程を確認する。照合できない場合の通常 CI と、公開済みの配布物を検査する工程は維持する。

## GitHub 側での確認

Linux から対象リポジトリ、PR、base、head、ツリー、手順、検査範囲、所有者、編集の有無と24時間の有効期間を検査する。
マージ後は PR の対応、親コミットとマージ先ツリーも検査する。所有者による結果の申告を信頼する方式で、GitHub は非公開ログを入手しない。
有効な結果が1件に決まる場合に限り、既存の macOS arm64 ジョブ名で確認結果を記録する。
未提出、内容の差異、権限不足や取得失敗の場合はホストされた Apple Silicon で全工程を実行する。
Linux と Windows は従来どおり実行する。公開済みパッケージを取得して行う検査には流用しない。
