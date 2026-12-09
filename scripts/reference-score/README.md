# 参照画像の比較

KRRのコミット `805d199265c015b515af11f3e5db640a59203d04` から、
Mermaid、Draw.io、PlantUMLが使う画像正規化、crop、ImageMagick比較、レポート生成を移植しています。
各レンダラーのrepoで閾値、例外、専用fixtureとその選択規則を管理します。

## 移植した共通実装

- `reference_image_ops.ts`: 元 `scripts/mermaid/reference_image_ops.ts` 全体。
  `prepare`、SVG/PNG正規化、crop、ImageMagick compare、4指標用の共通処理を保持。
- `reference_compare_options.ts`: 元CLI option parserと`CropRect`全体。
- `reference_report.ts`: 元score JSON/Markdown reportとMermaid/Draw.io/PlantUML label全体。
- `diagram_theme.ts`: 正規化・contact sheetに必要な共有theme実装。
- `official-reference-mode.ts`: mode/scope契約。`official-renderer-types.ts`はこの契約に必要な型だけを隔離。
- `reference_pair.ts`: `ReferencePair`の型だけを移植。fixture列挙・strict provenanceを含む
  Mermaid専用`reference_pair_repository.ts`は候補で重複管理しない。

共通の画像処理、比較オプション、レポート生成の実装は元ソースと同じです。
テーマのソースでは末尾の空行を整理しています。
参照画像ペアの型は、レンダラーが使うファイルの一覧や由来検証から分離しています。

## 採点のrenderer境界

`reference_score.ts` はcanvasとcontentのRMSE・MAE、および4指標の最小値を算出します。
MermaidとPlantUMLは `ReferenceScorePolicy` で合格閾値を、必要に応じて関数で追加の
描画証跡が必要なslugを指定します。Draw.ioは共通の画像比較を使い、画像寸法も含めた
独自の判定式を所有します。

## 元入口と依存

- Mermaid: `Justfile:947-1040` のcompare系。
- PlantUML: `Justfile:1203-1250` のcompare系。
- Draw.io: `scripts/drawio/reference-compare.ts`。
- 共通手順では `MagickOps` で `NormalizedPair[]` を生成し、各レンダラーの採点処理へ渡します。

## CI

固定コミットの旧実装と移植後の実装に同じSVGを渡し、正規化寸法、4指標、最小値、合否、
JSONとMarkdownの比較レポートを照合します。テスト入力は半径が異なる円を含み、
cropなしと部分cropの両方を実行します。各レンダラーの正式な採点はそれぞれのCIで実行します。

```sh
KRR_REFERENCE_SCORE_BASELINE=/path/to/pinned-krr \
  bun test --path-ignore-patterns 'tmp/**' ./scripts/reference-score/reference_image_ops_parity_test.ts
```
