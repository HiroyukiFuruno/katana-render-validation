pub(super) fn test_asset_index(item: &syn::ItemMacro) -> bool {
    item.ident.is_none()
        && item.mac.path.is_ident("include")
        && item.attrs.len() == 1
        && item.attrs[0].path().is_ident("cfg")
        && item.attrs[0]
            .parse_args::<syn::Path>()
            .is_ok_and(|path| path.is_ident("test"))
        && syn::parse2::<syn::LitStr>(item.mac.tokens.clone())
            .is_ok_and(|path| path.value() == "generated/zenuml-runtime-assets-index.rs")
}
