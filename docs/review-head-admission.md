# レビュー済みHEADの認証

HTMLの性能結果再利用では、変更された検証プログラムを候補自身のハッシュだけで
承認しない。GitHubのレビュー結果を、候補とは独立した共通CLIから照合する。

## 信頼境界

- CLIは共通基盤の公開済み・内容照合済みの版を、対象PRのcheckout外から起動する。
  PRが変更可能な依存ロックやスクリプトを、そのPRの承認根拠にしない。
  信頼された親が公開物から取得したtool source SHAを起動前に検証・指定し、Pythonの
  isolated mode（`-I -B`）で実行する。CLIも全モジュールの実体とSHAを前後で照合し、
  checkout内からの実行を拒否する。SHAを候補側から受け取るだけでは信頼を確立できない。
  GitHub CLIとGitも信頼された実行環境が用意したcheckout外の正規パスとSHAを指定し、
  照合する。候補側のPATHや候補自身が申告するSHAを信頼しない。
  親プロセス、公開済みCLI、GitHub CLI、およびそれらの配置先は、候補から変更できない
  信頼済み実行環境で管理する。実行環境自体を変更できる主体に対する隔離は、この照合の対象外。
- 入力はリポジトリID、PR番号、期待base SHA、期待head SHAとする。名前変更後も
  リポジトリの数値IDをGitHub APIの応答と照合する。
- 対象checkoutは期待headとremote repositoryに一致し、未コミット・未追跡、Git replacement、
  assume-unchangedやskip-worktree等のindex flagがないことを照合前後で確認する。レビューの
  取得前にtracked sourceの内容とmodeをGit tree全件と照合する。
- GitHub APIからPR、全コメント、全formal review、全review threadを取得する。
  信頼するレビューbotのIDとnode ID、完了状態、対象head、未解決threadと
  changes requestedを照合する。APIエラー、曖昧な応答、不完全なページングは拒否する。
- PRのbase/headと識別情報を取得前後で再確認する。承認状態は変化し得るため、
  comments・reviews・threadsも2回取得し、差があれば拒否する。結果を永続的な承認として
  扱わず、利用時とマージ直前に再照会する。
- `validation` はレビュー完了済みDraft上の事前検証にも使えるが、公開を認可しない。
  `release` はDraftを拒否し、別途必要なCIと保護マージを省略しない。
- 出力は認証したrepository、PR番号、base/head、用途、review結果と件数、比較したsnapshotと
  CLIのdigestのみ。認証情報や
  GitHubの生レスポンスは出力しない。ローカルとCIともに同じ検査を使い、
  オフラインや権限不足は成功扱いしない。
- 出力は署名済み証明書ではない。信頼された親プロセスが公開済みCLIを直接実行して
  終了結果を利用し、候補側が渡したJSONや保存済みファイルを承認として受け付けない。
  親は検査から結果の利用終了まで既存のcheckout排他を保持し、変更可能な環境・依存物を
  別の正式validatorで照合する。ignored入力はこのCLIでは認証しない。
- 公開済みsourceから `review_head_package.py` を `-I -B` で実行すると、候補checkout外の
  専用ディレクトリに必要なモジュールだけを配置する。親は出力digestを独立に確認した
  公開物のdigestと照合し、同じディレクトリの `review_head_trusted_runner.py` を `-I -B` で起動する。
  package自身が表示したdigestだけを信頼の根拠にしない。

## 既存契約との関係

KRRの `full_check_admission.py` のレビューreceipt、formal review、thread確認を
共通化する。性能bundleのSHA、source inventory、実行体、環境、84条件の検証は
それぞれ別の既存validatorが担う。レビュー済みHEADの認証だけでそれらを合格としない。

## 完了条件

- bot identity、最新HEAD、未解決指摘、changes requested、ページング、取得失敗、
  PR更新の負例と正常系を自動テストする。
- 既存の共通基盤CIと200行検査を通し、Draftレビュー、必須CI、保護マージを経て公開する。
- HTMLでは公開された共通版をcheckout外の信頼済み入口から利用し、旧証跡の正式validatorと
  全84条件の確認を別途実施する。
