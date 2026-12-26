use super::*;

pub struct RustFactsCli;

impl RustFactsCli {
    pub fn run_cli(build_inputs: BuildInputs) -> Result<(), String> {
        let mut args = env::args_os().skip(1).collect::<Vec<_>>();
        let profile = args.pop().ok_or(CLI_USAGE)?;
        let bytes = fs::read(profile).map_err(|error| format!("owner-profile-read:{error}"))?;
        run_cli_arguments(build_inputs, &args, &bytes)
    }

    /// Runs the analyzer with the profile embedded in the owner binary.
    ///
    /// # Errors
    /// Returns an error when the profile, source, or analyzed facts are invalid.
    pub fn run_cli_with_embedded_profile(
        build_inputs: BuildInputs,
        profile: &str,
    ) -> Result<(), String> {
        let args = env::args_os().skip(1).collect::<Vec<_>>();
        run_cli_arguments(build_inputs, &args, profile.as_bytes())
    }
}

fn print_report(root: &Path) -> Result<(), String> {
    let output = match inspect_root(root) {
        Ok(value) => value,
        Err(error) => json!({
            "schema": "kdr-linter/mathjax-static-facts/v1",
            "status": "rejected",
            "errors": [error]
        }),
    };
    println!("{output}");
    if output["status"] != "verified" {
        return Err("MathJax static route rejected".into());
    }
    Ok(())
}

const CLI_USAGE: &str = "usage: mathjax_consumer_facts [mode] <source> <owner-profile.json>";

fn run_cli_arguments(
    build_inputs: BuildInputs,
    args: &[OsString],
    profile: &[u8],
) -> Result<(), String> {
    if CLI_BUILD_INPUTS.with(|current| current.borrow().is_some()) {
        return Err("a Rust facts invocation is already active".into());
    }
    install_profile(profile)?;
    CLI_BUILD_INPUTS.with(|current| current.borrow_mut().replace(build_inputs));
    let result = run(args);
    CLI_BUILD_INPUTS.with(|current| current.borrow_mut().take());
    result
}

fn run(args: &[OsString]) -> Result<(), String> {
    match args {
        [mode, root] if mode == "--mermaid-classic-scripts" => {
            mermaid_classic_scripts::run(Path::new(root))
        }
        [mode, root] if mode == "--native-width-hash" => native_width_hash::run(Path::new(root)),
        [mode, manifest] if mode == "--macho-noso" => {
            macho_noso::MachoNoso::run(Path::new(manifest))
        }
        [root] => print_report(Path::new(root)),
        _ => Err(CLI_USAGE.into()),
    }
}

fn install_profile(bytes: &[u8]) -> Result<(), String> {
    let value: serde_json::Value =
        serde_json::from_slice(bytes).map_err(|error| format!("owner-profile-json:{error}"))?;
    let object = value
        .as_object()
        .ok_or_else(|| "owner-profile-object-required".to_string())?;
    let package_name = object
        .get("packageName")
        .and_then(serde_json::Value::as_str)
        .ok_or_else(|| "owner-profile-field:packageName".to_string())?
        .to_string();
    let source_layout = match object.get("sourceLayout") {
        None => profile::SourceLayout::Baseline,
        Some(layout) if layout.as_str() == Some("split") => profile::SourceLayout::Split,
        Some(_) => return Err("owner-profile-field:sourceLayout".into()),
    };
    profile::RustFactsOwnerProfile::install(profile::RustFactsOwnerProfile {
        package_name,
        source_layout,
        manifest_path: profile_path(object, "manifestPath")?,
        rust_inputs: parse_paths(object, "rustInputs")?,
        opaque_inputs: parse_paths(object, "opaqueInputs")?,
        cargo_lock: profile_path(object, "cargoLock")?,
        workspace_manifest: profile_path(object, "workspaceManifest")?,
        linter_manifest: profile_path(object, "linterManifest")?,
    })
}

type ProfileObject = serde_json::Map<String, serde_json::Value>;

fn profile_path(object: &ProfileObject, name: &str) -> Result<PathBuf, String> {
    object
        .get(name)
        .and_then(serde_json::Value::as_str)
        .map(PathBuf::from)
        .ok_or_else(|| format!("owner-profile-field:{name}"))
}

fn parse_paths(object: &ProfileObject, name: &str) -> Result<Vec<profile::ProfilePath>, String> {
    object
        .get(name)
        .and_then(serde_json::Value::as_array)
        .ok_or_else(|| format!("owner-profile-array:{name}"))?
        .iter()
        .map(|value| parse_input_path(name, value))
        .collect()
}

fn parse_input_path(name: &str, value: &serde_json::Value) -> Result<profile::ProfilePath, String> {
    let object = value
        .as_object()
        .ok_or_else(|| format!("owner-profile-path:{name}"))?;
    let logical = object
        .get("logical")
        .and_then(serde_json::Value::as_str)
        .ok_or_else(|| format!("owner-profile-logical:{name}"))?
        .to_string();
    let path = object
        .get("path")
        .and_then(serde_json::Value::as_str)
        .map(PathBuf::from)
        .ok_or_else(|| format!("owner-profile-path:{name}"))?;
    let sha256 = object
        .get("sha256")
        .and_then(serde_json::Value::as_str)
        .map(str::to_string);
    Ok(profile::ProfilePath {
        logical,
        path,
        sha256,
    })
}
