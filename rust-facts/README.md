# katana-render-rust-facts

KRR `805d199265c015b515af11f3e5db640a59203d04` のRust Facts解析を引き継ぎます。MathJaxの呼び出し経路、Mermaidのclassic scriptとnative-width、Mach-Oの入力を検証します。

所有repoは、論理入力に対応する物理パスを `RustFactsOwnerProfile` へ渡します。`BuildInputs` は所有バイナリがコンパイル時に取り込んだCargo.lock、workspace manifest、バイナリのmanifestです。解析器は現行の入力と照合してからASTを検証します。

所有バイナリから `RustFactsCli::run_cli` を呼ぶ場合、各モードに対応する入力と所有repoのprofile JSONを渡します。組み込み済みのプロファイルには `RustFactsCli::run_cli_with_embedded_profile` を使います。入力の解決と照合は `profile::RustFactsOwnerProfile` が担当します。

共通crateの単体テストは `KATANA_RUST_FACTS_BASELINE` が指す固定checkoutの元ソースを使います。

テスト用のチェックアウトは上記の KRR コミットに固定します。`object` 0.41.1 は、このコミットが要求する 0.41.0 と一致しません。共有解析器も 0.41.0 を使い、バージョンとチェックサムの照合を維持します。
