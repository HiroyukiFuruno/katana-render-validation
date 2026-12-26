const SPLIT_WRAPPER_IMPORT_COUNT: usize = 3;

pub(super) fn require_import_group(group: &syn::UseGroup) -> bool {
    group.items.len() == SPLIT_WRAPPER_IMPORT_COUNT
        && group
            .items
            .iter()
            .zip(["BundledScript", "LoadedResource", "RuntimeResourceLoader"])
            .all(|(tree, expected)| {
                matches!(tree, syn::UseTree::Name(name) if name.ident == expected)
            })
}
