use super::*;

#[test]
fn run_rejects_noncanonical_manifest_and_accepts_verified_fixture() -> Result<(), String> {
    let fixture = write_fixture()?;
    assert_verified_manifest_runs(&fixture)?;
    assert_malformed_manifest_is_rejected(&fixture)?;
    assert!(MachoNoso::records(b"not-mach-o").is_err());
    Ok(())
}

#[test]
fn run_rejects_invalid_manifest_schema_and_file_size() -> Result<(), String> {
    let fixture = write_fixture()?;
    let path = write_verified_manifest(&fixture)?;
    let invalid_schema = json!({"schema": "wrong", "files": []});
    std::fs::write(&path, invalid_schema.to_string()).map_err(|error| error.to_string())?;
    assert_eq!(
        MachoNoso::run(&path).err().as_deref(),
        Some("input-manifest:schema")
    );
    let wrong_size = manifest(&fixture.path, fixture.bytes.len() + 1, &fixture.digest);
    std::fs::write(&path, wrong_size.to_string()).map_err(|error| error.to_string())?;
    assert_eq!(
        MachoNoso::run(&path).err().as_deref(),
        Some("input-file:size-or-type-changed")
    );
    Ok(())
}

#[cfg(unix)]
#[test]
fn run_rejects_unreadable_manifest_and_macho_file() -> Result<(), Box<dyn std::error::Error>> {
    use std::{fs, io::ErrorKind, os::unix::fs::PermissionsExt};

    const NO_FILE_ACCESS: u32 = 0o000;
    let fixture = write_fixture()?;
    let manifest_path = write_verified_manifest(&fixture)?;
    for path in [&manifest_path, &fixture.path] {
        let original = fs::metadata(path)?.permissions();
        fs::set_permissions(path, fs::Permissions::from_mode(NO_FILE_ACCESS))?;
        let expected = fs::read(path);
        let actual = MachoNoso::run(&manifest_path);
        fs::set_permissions(path, original)?;
        let denied = expected.err().ok_or("fixture remained readable")?;
        assert_eq!(denied.kind(), ErrorKind::PermissionDenied);
        assert_eq!(actual, Err(denied.to_string()));
    }
    Ok(())
}

fn assert_verified_manifest_runs(fixture: &super::Fixture) -> Result<(), String> {
    let manifest_path = write_verified_manifest(fixture)?;
    MachoNoso::run(&manifest_path)
}

fn assert_malformed_manifest_is_rejected(fixture: &super::Fixture) -> Result<(), String> {
    let malformed_path = write_malformed_manifest(fixture)?;
    assert!(MachoNoso::run(&malformed_path).is_err());
    Ok(())
}
