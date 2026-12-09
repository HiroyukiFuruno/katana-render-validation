# katana-render-validation

KatanAの描画処理を検証するために、複数repoで使う検査実装を管理します。
最初の移植対象は、Python標準ライブラリで動く検証時間計測です。

## 開発フロー

保護された `main` をトランクとし、機能単位の短命ブランチからPRを通して取り込みます。
利用側は、検証済みのトランクcommitを固定して使います。

## 移植元と照合

| 候補内 | 現行KRR | SHA-256 |
| --- | --- | --- |
| `scripts/validation-timing/measure.py` | `scripts/validation-timing/measure.py` | `4af10d49e6dff6e84a4b9f7e7a5905c9a79eb09fd340e494b6301fd835d13361` |
| `scripts/validation-timing/test_measure.py` | `scripts/validation-timing/test_measure.py` | `4f112e600671b21f5eb13cded7faaa18d4d8ad3661b696bd8aa0230b91bdf380` |
| `docs/validation-timing.md` | `docs/validation-timing.md` | `f6a8e0119d7c9ae754309f88ea78d8dcd78036c96adac76f209462bbe2a7665e` |

依存は Python 標準ライブラリ（`argparse`、`datetime`、`hashlib`、`json`、
`pathlib`、`platform`、`subprocess`、`tempfile`、`time`、`unittest`等）のみです。
KRRのCargo、HTML、renderer、registry、native receiptには依存しません。

## 限定入口

候補内で実行する unit test:

```text
python3 -m unittest discover -s scripts/validation-timing -p test_measure.py --failfast
```

候補内の一時出力へ保存する自己計測:

```text
python3 scripts/validation-timing/measure.py \
  --output .tmp/validation-timing/self-test.json \
  --check-id validation-timing \
  --input scripts/validation-timing/measure.py \
  --input scripts/validation-timing/test_measure.py -- \
  python3 -m unittest discover -s scripts/validation-timing -p 'test_*.py'
```

元のKRR入口は `Justfile:658-659` の
`automation-validation-timing-test` です。移植後もテスト内容・assert・record
schema・非shell実行契約は変更していません。

## TOML読み込み

`scripts/release/toml_loader.py` と `toml_loader_test.py`、ライセンスと由来を含む
`_tomli/` はKRRの `805d199265c015b515af11f3e5db640a59203d04` から移しました。

Ubuntuの必須CIは、固定したKRRから実際の利用スクリプト2本とそのimport先を取得し、
一時ディレクトリで `toml_loader_test.py` の既存13件を実行します。利用スクリプトの
正本はKRRにあります。

## runtime bundleのmodule構文

`scripts/runtime-module-syntax/` は、KRRの `runtime-bundle-checks.ts` から
module構文を検出する処理と既存4テストを移したものです。実装とテストの本体はKRRの
`805d199265c015b515af11f3e5db640a59203d04` と一致します。

Linux x64とmacOS Apple Siliconで、KRRと同じBunとacorn依存の解決版を使って実行します。
生成済みbundleやchecksumを使う統合検査は利用側が実行します。
