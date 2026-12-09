# 参照画像のブラウザ準備

Playwrightのロード、SVG入力の確認、フォントURLの抽出、キャプチャ領域の設定を共有します。
各レンダラーがfixtureの選択、描画、由来検証、正式採点を管理します。

## 移植元

KRRのコミット `805d199265c015b515af11f3e5db640a59203d04` を基準にしています。

| 移植先 | 元ファイルと範囲 |
| --- | --- |
| `browser.ts` | `official-renderer.ts` の `PlaywrightLoader`、`official-renderer-i18n.ts` の `expandHome` |
| `browser-types.ts` | `official-renderer-types.ts` のブラウザ、ページ、CDPとフォント準備の型 |
| `json-types.ts` | `raster-json-input.ts` と `mermaid-pair-manifest.ts` の汎用JSON型 |
| `svg-rasterize-input.ts` | `rasterize_svg_input.ts` 全体 |
| `svg-rasterize-fonts.ts` | `rasterize_svg_fonts.ts` 全体 |
| `raster-capture.ts` | `raster-capture-observation.ts` の `resizeSvgCapture` と寸法計算、`rasterize-svg-dir.ts` の `rasterCaptureHtml` |

元ファイルはいずれも `scripts/mermaid/` にあります。SVG入力とフォント抽出の既存テストは
import先だけを置き換えています。

## 検証

Bun 1.4.5とPlaywright 1.65.2を使い、既存テストと実Chromiumでのキャプチャを実行します。

```sh
bun install --frozen-lockfile
bun run --bun playwright install chromium
bun test --path-ignore-patterns 'tmp/**' ./scripts/browser/
```

レンダラーのCIでは検証済みのGitコミットを開発依存として固定し、`katana-render-validation/browser/*`
と `katana-render-validation/reference-score/*` から必要な関数を参照します。
