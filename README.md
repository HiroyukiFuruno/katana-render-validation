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

## 参照画像cache（Issue #92）

`reference-cache/official-reference-cache` は、公式参照画像を同一条件で再利用するための
薄いadapterです。cacheは品質判定の依存ではありません。利用側はlock競合やcache missを
扱い、従来の公式画像生成を実行できます。ownerの異常終了や権限エラーは原因を確認できる
形で報告します。

既定のowner rootは `~/.cache/katana/reference-images/v1` です。利用側で変更する場合は
`KATANA_REFERENCE_CACHE_DIR` に絶対パスを指定します。cache entryはPython owner
`scripts/reference-cache/reference_cache.py` が作成し、同一owner process内のbatch全体で
OS lockを一度だけ取得します。

利用例（少数entryをgroup単位でまとめる）:

```ts
import { OfficialReferenceCache } from "katana-render-validation/reference-cache/official-reference-cache";

const cache = new OfficialReferenceCache();
const inputs = {
  renderer: "drawio",
  fixture: "basic/a",
  fixtureSha256: fixtureSha256,
  inventorySha256: inventorySha256,
  assets: { officialJs: officialJsSha256 },
  environment: { browser: browserSha256, fonts: fontIdentity },
  slot: { renderer: "drawio", fixture: "basic/a", environment: environmentIdentity },
};
const [key, hit] = await cache.runBatch([
  { op: "key", inputs },
  { op: "materialize", inputs, destination: runOfficialDirectory, expectedFiles: ["a.png", "a.svg"] },
]);
if (typeof key !== "string" || typeof hit !== "boolean") throw new Error("invalid cache result");
if (!hit) {
  // 公式rendererで生成し、cacheは再利用可能な成果物だけをpublishする。
  await cache.publish(inputs, [
    { name: "a.png", source: generatedPngPath },
    { name: "a.svg", source: generatedSvgPath },
  ], protectedKeys, key);
}
```

`inputs`のidentityはconsumerが責任を持って作成します。fixtureの正規化済みsource、
公式JS/JAR、runtime/config/rasterizer、browser、font、theme、viewport、deviceScaleFactor、
inventoryを含め、再利用条件が変わるたびにdigestを変えます。cacheはversion文字列だけで
同一性を判断しません。`source`は既存の管理済みrunにある絶対ファイルを渡し、任意の未検証
生成物やcache内のpathを再入力しません。

容量回収は、正式証跡・実行中run・materialize registryから保護keyを作り、maintenance
処理として明示的に実行します。

```ts
await cache.prune(maxBytes, new Set(protectedKeys));
```

`prune`は自動期限を持ちません。`maxBytes`を超えた場合に、protected keyを除く古い完全
entryから回収します。中断後の所有済みtemp/markerだけを回収する場合は、ownerへ
`{"operations":[{"op":"recover"}]}`をstdinで渡します。recoverはcache entryを消さず、
所有確認できる一時出力だけを対象にします。
