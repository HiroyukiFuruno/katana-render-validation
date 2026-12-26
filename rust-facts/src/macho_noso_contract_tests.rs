use super::super::{
    MachoNoso, canonical_file, exact_keys, input_rows, inspect_file, is_sha256, sha256,
    validate_read,
};
use super::{
    Fixture, invalid_path_inputs, manifest, write_fixture, write_malformed_manifest,
    write_verified_manifest,
};
use serde_json::{Value, json};

const SIZE_DRIFT_BYTES: usize = 1;
const INVALID_MANIFEST_COUNT: usize = 4;
const EXAMPLE_SHA256: &str = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

#[path = "macho_noso_read_contract_tests.rs"]
mod macho_noso_read_contract_tests;
#[path = "macho_noso_run_contract_tests.rs"]
mod macho_noso_run_contract_tests;
