use super::*;

#[test]
fn mermaid_classic_ast_linter_derives_actual_source_manifests()
-> Result<(), Box<dyn std::error::Error>> {
    let fixture = Fixture::copy_mermaid_classic_inputs(INPUTS)?;
    let report = mermaid_classic_scripts::inspect_root(fixture.root())?;
    verify_report_contract(&report)?;
    verify_manifest_order(&report)?;
    assert_eq!(
        report["manifest"]["formatProducer"]["semanticTemplate"],
        "katanaRunMermaidRuntime({request_json});"
    );
    verify_source_identity(&fixture, &report)?;
    assert!(report.get("requestJson").is_none());
    assert!(report.get("projectedJavaScript").is_none());
    Ok(())
}

fn verify_report_contract(report: &Value) -> Result<(), Box<dyn std::error::Error>> {
    assert_eq!(
        report["schema"],
        "kdr-linter/mermaid-classic-script-facts/v1"
    );
    assert_eq!(report["status"], "verified");
    assert_eq!(report["sourceProofVerified"], true);
    let facts = report["facts"].as_array().ok_or("facts array")?;
    assert_eq!(facts.len(), 9);
    let pins = report["inputSha256"].as_object().ok_or("pins")?;
    assert_eq!(pins.len(), INPUTS.len());
    for name in [
        "requestBytesVerified",
        "materializedScriptsVerified",
        "vendorBytesVerified",
        "pluginBytesVerified",
        "nativeExecutionVerified",
        "performanceVerified",
        "acceptedConsumerClosure",
    ] {
        assert_eq!(report[name], false, "unobserved boundary: {name}");
    }
    Ok(())
}

fn verify_manifest_order(report: &Value) -> Result<(), Box<dyn std::error::Error>> {
    let base = [
        "mermaid-runtime.min.js",
        "mermaid.min.js",
        "mermaid-zenuml.min.js",
    ];
    for (mode, extra) in [
        ("normal", &[][..]),
        ("zenuml", &["zenuml-runtime.min.js"][..]),
    ] {
        let names = base
            .iter()
            .copied()
            .chain(extra.iter().copied())
            .chain(["render-mermaid.js"])
            .collect::<Vec<_>>();
        let entries = report["manifest"][mode]
            .as_array()
            .ok_or("script entries")?;
        let actual = entries
            .iter()
            .map(|entry| entry["name"].as_str().ok_or("script name"))
            .collect::<Result<Vec<_>, _>>()?;
        assert_eq!(actual, names);
    }
    Ok(())
}

fn verify_source_identity(
    fixture: &Fixture,
    report: &Value,
) -> Result<(), Box<dyn std::error::Error>> {
    let facts = report["facts"].as_array().ok_or("facts array")?;
    let identity = facts
        .iter()
        .find(|fact| fact["id"] == "mermaid-classic-source-identities")
        .ok_or("identity fact")?;
    let [start, end] = ["lineStart", "lineEnd"].map(|key| {
        identity["range"][key]
            .as_u64()
            .and_then(|line| usize::try_from(line).ok())
            .ok_or("range line")
    });
    let source = std::fs::read_to_string(fixture.root().join(INPUTS[0]))?;
    let selected = source
        .lines()
        .skip(start? - 1)
        .take(end? - start? + 1)
        .collect::<Vec<_>>()
        .join("\n");
    assert!(
        selected.contains("const MERMAID_RUNTIME:")
            && selected.contains("const ZENUML_RUNTIME:")
            && selected.contains("const MERMAID_ZENUML_RUNTIME:")
            && !selected.contains("#[cfg(test)]")
    );
    Ok(())
}
#[test]
fn mermaid_classic_ast_linter_rejects_actual_script_producer_mutations()
-> Result<(), Box<dyn std::error::Error>> {
    let fixture = Fixture::copy_mermaid_classic_inputs(INPUTS)?;
    mermaid_classic_scripts::inspect_root(fixture.root())?;
    reject_mutations(&fixture, INPUTS[0], SCRIPT_PRODUCER_MUTATIONS)?;
    Ok(())
}
#[test]
fn mermaid_classic_cli_reports_verified_and_rejected_sources()
-> Result<(), Box<dyn std::error::Error>> {
    let fixture = Fixture::copy_mermaid_classic_inputs(INPUTS)?;
    assert_eq!(mermaid_classic_scripts::run(fixture.root()), Ok(()));
    let (original, replacement, _) = SCRIPT_PRODUCER_MUTATIONS[0];
    fixture.replace(INPUTS[0], original, replacement)?;
    assert_eq!(
        mermaid_classic_scripts::run(fixture.root()),
        Err("Mermaid classic source route rejected".to_string())
    );
    Ok(())
}
