use super::super::canonical_path::CanonicalPath;
use std::fs;
use std::path::{Component, Path};

pub(super) struct SourcePath;

impl SourcePath {
    pub(super) fn opaque_bytes(root: &Path, relative: &str) -> Result<Vec<u8>, String> {
        let canonical_root = root
            .canonicalize()
            .map_err(|error| format!("missing-source-root:{error}"))?;
        if Path::new(relative)
            .components()
            .any(|component| !matches!(component, Component::Normal(_)))
        {
            return Err(format!("unsafe-source-path:{relative}"));
        }
        let candidate = crate::profile::RustFactsOwnerProfile::resolve(root, relative)?;
        let path = candidate
            .canonicalize()
            .map_err(|error| format!("missing-source:{relative}:{error}"))?;
        if !path.starts_with(&canonical_root)
            || CanonicalPath::for_comparison(&path) != CanonicalPath::for_comparison(&candidate)
        {
            return Err(format!("unsafe-source-path:{relative}"));
        }
        let bytes = fs::read(&path).map_err(|error| format!("read-source:{relative}:{error}"))?;
        crate::profile::RustFactsOwnerProfile::verify_bytes(relative, &bytes)?;
        Ok(bytes)
    }
}

#[cfg(test)]
mod tests {
    use super::SourcePath;

    #[test]
    fn existing_absolute_input_cannot_use_a_missing_source_root() -> std::io::Result<()> {
        let temporary = tempfile::tempdir()?;
        let input = temporary.path().join("source.rs");
        std::fs::write(&input, b"fn example() {}")?;
        let missing_root = temporary.path().join("missing");
        assert!(
            SourcePath::opaque_bytes(&missing_root, input.to_string_lossy().as_ref())
                .is_err_and(|error| error.starts_with("missing-source-root:"))
        );
        Ok(())
    }
}
