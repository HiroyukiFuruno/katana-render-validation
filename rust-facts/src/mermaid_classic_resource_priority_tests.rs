use super::*;

struct LoaderPriorityCase {
    replacements: [Replacement; 2],
    expected: &'static str,
}

const WRONG_ASSET: Replacement = ("RuntimeAsset::mermaid()", "RuntimeAsset::drawio()");
const TERMINATED_TAIL: Replacement = (
    "Self::bundled_script_text(source)",
    "Self::bundled_script_text(source);",
);
const LOADER_PRIORITY_CASES: &[LoaderPriorityCase] = &[
    LoaderPriorityCase {
        replacements: [
            ("let source = match bundled {", "let source = match other {"),
            WRONG_ASSET,
        ],
        expected: "resource-loader:read-dispatch",
    },
    LoaderPriorityCase {
        replacements: [WRONG_ASSET, TERMINATED_TAIL],
        expected: "mermaid-resource-route:bundled",
    },
    LoaderPriorityCase {
        replacements: [
            (
                "None => Self::read_file(path).map(Cow::Owned),",
                "ref None => Self::read_file(path).map(Cow::Owned),",
            ),
            TERMINATED_TAIL,
        ],
        expected: "mermaid-classic-route:tail",
    },
];

#[test]
fn resource_loader_preserves_multi_error_priority() -> Result<(), Box<dyn std::error::Error>> {
    let fixture = Fixture::copy_mermaid_classic_inputs(INPUTS)?;
    for case in LOADER_PRIORITY_CASES {
        for (original, changed) in case.replacements {
            fixture.replace(INPUTS[6], original, changed)?;
        }
        fixture.reject(case.expected)?;
        fixture.restore(INPUTS[6])?;
        mermaid_classic_scripts::inspect_root(fixture.root())?;
    }
    Ok(())
}
