use super::super::test_support::Fixture;
use std::fs;

#[path = "source_parser_pin_io_tests.rs"]
mod source_parser_pin_io_tests;

const INPUT_PATHS: &[&str] = &["Cargo.toml", "Cargo.lock", "crates/kdr-linter/Cargo.toml"];
const WORKSPACE: &str = "[workspace]\n[workspace.dependencies]\nsyn = { version = \"3\", features = [\"full\", \"visit\"] }\n";
const LINTER: &str = "[dependencies]\nsyn = { workspace = true }\n";
const LOCK: &str = "[[package]]\nname = \"syn\"\nversion = \"3.0.10\"\n";

#[test]
fn parsed_block_rejects_missing_function_and_invalid_rust() {
    assert!(super::parsed_block("fn present() {}", "missing").is_err());
    assert!(super::parsed_block("fn broken( {}", "broken").is_err());
}
#[path = "source_ast_lookup_tests.rs"]
mod source_ast_lookup_tests;
#[path = "source_parser_pin_tests.rs"]
mod source_parser_pin_tests;
