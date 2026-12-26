use sha2::{Digest, Sha256};
use std::cell::RefCell;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone)]
pub struct ProfilePath {
    pub logical: String,
    pub path: PathBuf,
    pub sha256: Option<String>,
}

#[derive(Debug, Clone)]
pub struct RustFactsOwnerProfile {
    pub package_name: String,
    pub source_layout: SourceLayout,
    pub manifest_path: PathBuf,
    pub rust_inputs: Vec<ProfilePath>,
    pub opaque_inputs: Vec<ProfilePath>,
    pub cargo_lock: PathBuf,
    pub workspace_manifest: PathBuf,
    pub linter_manifest: PathBuf,
}

#[derive(Debug, Clone, Copy, Eq, PartialEq)]
pub enum SourceLayout {
    Baseline,
    Split,
}

thread_local! {
    static ACTIVE_PROFILE: RefCell<Option<RustFactsOwnerProfile>> = const { RefCell::new(None) };
}

impl RustFactsOwnerProfile {
    pub fn install(profile: RustFactsOwnerProfile) -> Result<(), String> {
        profile.require_complete()?;
        ACTIVE_PROFILE.with(|active| *active.borrow_mut() = Some(profile));
        Ok(())
    }

    pub fn install_fixture(logical_inputs: &[&str]) -> Result<(), String> {
        let profile = RustFactsOwnerProfile {
            package_name: "fixture".into(),
            source_layout: SourceLayout::Baseline,
            manifest_path: PathBuf::from(logical_inputs.first().copied().unwrap_or("Cargo.toml")),
            rust_inputs: logical_inputs
                .iter()
                .map(|logical| ProfilePath {
                    logical: (*logical).into(),
                    path: PathBuf::from(logical),
                    sha256: None,
                })
                .collect(),
            opaque_inputs: logical_inputs
                .iter()
                .map(|logical| ProfilePath {
                    logical: (*logical).into(),
                    path: PathBuf::from(logical),
                    sha256: None,
                })
                .collect(),
            cargo_lock: PathBuf::from("Cargo.lock"),
            workspace_manifest: PathBuf::from("Cargo.toml"),
            linter_manifest: PathBuf::from("crates/kdr-linter/Cargo.toml"),
        };
        Self::install(profile)
    }

    pub fn active() -> Result<RustFactsOwnerProfile, String> {
        ACTIVE_PROFILE.with(|active| {
            active
                .borrow()
                .clone()
                .ok_or_else(|| "rust facts owner profile is not installed".into())
        })
    }

    pub fn resolve(root: &Path, logical: &str) -> Result<PathBuf, String> {
        #[cfg(test)]
        if Self::active().map_or(true, |profile| profile.package_name == "fixture") {
            return Ok(root.join(PathBuf::from(logical)));
        }
        let profile = Self::active()?;
        let relative = profile
            .rust_inputs
            .iter()
            .chain(profile.opaque_inputs.iter())
            .find(|entry| entry.logical == logical)
            .ok_or_else(|| format!("owner profile does not map logical input: {logical}"))?;
        if relative.path.is_absolute()
            || relative
                .path
                .components()
                .any(|c| matches!(c, std::path::Component::ParentDir))
        {
            return Err(format!("unsafe owner profile path: {logical}"));
        }
        Ok(root.join(&relative.path))
    }

    pub fn manifest_path(root: &Path, logical: &str) -> Result<PathBuf, String> {
        #[cfg(test)]
        if Self::active().is_err() {
            return Self::resolve(root, logical);
        }
        let profile = Self::active()?;
        let relative = match logical {
            "Cargo.lock" => &profile.cargo_lock,
            "Cargo.toml" => &profile.workspace_manifest,
            "crates/kdr-linter/Cargo.toml" => &profile.linter_manifest,
            _ => return Self::resolve(root, logical),
        };
        if relative.is_absolute()
            || relative
                .components()
                .any(|c| matches!(c, std::path::Component::ParentDir))
        {
            return Err(format!("unsafe owner profile path: {logical}"));
        }
        Ok(root.join(relative))
    }

    pub fn verify_bytes(logical: &str, bytes: &[u8]) -> Result<(), String> {
        #[cfg(test)]
        if Self::active().map_or(true, |profile| profile.package_name == "fixture") {
            return Ok(());
        }
        let profile = Self::active()?;
        let entry = profile
            .rust_inputs
            .iter()
            .chain(profile.opaque_inputs.iter())
            .find(|entry| entry.logical == logical)
            .ok_or_else(|| format!("owner profile does not map logical input: {logical}"))?;
        if let Some(expected) = &entry.sha256 {
            let actual = hex(&Sha256::digest(bytes));
            if expected != &actual {
                return Err(format!("owner profile SHA mismatch: {logical}"));
            }
        }
        Ok(())
    }
}

fn hex(bytes: &[u8]) -> String {
    const NIBBLE_BITS: u8 = 4;
    const NIBBLE_MASK: u8 = 15;
    const DIGITS: &[u8] = b"0123456789abcdef";
    bytes
        .iter()
        .flat_map(|byte| {
            [
                DIGITS[(byte >> NIBBLE_BITS) as usize] as char,
                DIGITS[(byte & NIBBLE_MASK) as usize] as char,
            ]
        })
        .collect()
}

impl RustFactsOwnerProfile {
    pub fn require_complete(&self) -> Result<(), String> {
        if self.package_name.is_empty()
            || self.manifest_path.as_os_str().is_empty()
            || self.rust_inputs.is_empty()
            || self.opaque_inputs.is_empty()
        {
            return Err("rust facts owner profile is incomplete".into());
        }
        Ok(())
    }
}
