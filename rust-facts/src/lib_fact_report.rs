use super::*;

pub(super) fn inspect_facts(
    sources: &BTreeMap<&'static str, source::Source>,
) -> Result<Vec<serde_json::Value>, String> {
    let mut facts = Vec::new();
    bundle::inspect_scripts(&sources[RUST_INPUTS[2]], &mut facts)?;
    consumer::inspect_callers(sources, &mut facts)?;
    let profile = profile::RustFactsOwnerProfile::active()?;
    if profile.source_layout == profile::SourceLayout::Split
        && profile.package_name == "katana-mathjax-rust-facts"
    {
        call_binding::ResourceLoaderGuard::require_split_wrapper(
            &sources[MATHJAX_SPLIT_WRAPPER_INPUT].ast,
        )?;
    }
    default_route::inspect_overrides(sources, &mut facts)?;
    sort_facts(&mut facts);
    Ok(facts)
}

pub(super) fn input_hashes(
    root: &Path,
    sources: &BTreeMap<&'static str, source::Source>,
) -> Result<BTreeMap<&'static str, String>, String> {
    let mut hashes = BTreeMap::new();
    for (path, source) in sources {
        hashes.insert(*path, source.sha256.clone());
    }
    for path in OPAQUE_INPUTS {
        hashes.insert(*path, source::opaque_sha256(root, path)?);
    }
    Ok(hashes)
}

pub(super) fn sort_facts(facts: &mut [serde_json::Value]) {
    facts.sort_by(|left, right| {
        left["id"]
            .as_str()
            .cmp(&right["id"].as_str())
            .then(left["path"].as_str().cmp(&right["path"].as_str()))
    });
}

pub(super) fn static_report(
    parser_version: String,
    facts: Vec<serde_json::Value>,
    hashes: BTreeMap<&'static str, String>,
) -> serde_json::Value {
    json!({
        "schema": "kdr-linter/mathjax-static-facts/v1",
        "status": "verified",
        "parser": {"crate": "syn", "resolvedVersion": parser_version, "features": ["full", "visit"], "spanLocations": true},
        "facts": facts,
        "inputSha256": hashes,
        "generatedGlobalVerified": false,
        "overrideContentVerified": false
    })
}
