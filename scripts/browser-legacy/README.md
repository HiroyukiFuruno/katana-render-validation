# PlantUML参照画像のSVG画像化

KRRのコミット `fb7a625dce7a411e3731d7cb2198714b27f67a14` の
`scripts/mermaid/rasterize-svg-dir.ts` から、PlantUMLの参照PNGを生成していた処理を移植しています。
SVGの寸法、フォントと外部画像の待機、Chromiumのキャプチャ処理を保持し、
ブラウザ、SVG入力、フォントURLの抽出は共通モジュールを参照します。

実行ごとに、作成前の出力ディレクトリを指定してください。CIは同じSVGを旧実装と
移植後の実装で画像化し、ファイル一覧とPNGのバイト列を照合します。

```sh
bun run scripts/browser-legacy/rasterize-svg-dir.ts --input path/to/svg --output path/to/new-output --theme dark
```
