use super::super::bundle::ResourceReader;
use super::super::consumer::require_direct_call;
use super::super::source::{Source, call, free_function, ident, local, method, path_name};
use syn::{Expr, Pat, Stmt};

const ERROR: &str = "mermaid-resource-route";
pub(super) fn inspect(source: &Source) -> Result<(), String> {
    let read =
        super::super::call_binding::ResourceLoaderGuard::require_resource_loader(&source.ast)?;
    inspect_read(read)?;
    inspect_decode(source)
}

pub(super) fn inspect_split(loader: &Source, adapter: &Source) -> Result<(), String> {
    super::super::call_binding::ResourceLoaderGuard::require_split_resource_loader(&loader.ast)?;
    inspect_decode(loader)?;
    let load = method(&adapter.ast, "RuntimeResourceLoader", "load")?;
    super::scripts::parameters(&load.sig, &["path", "bundled"])?;
    let [Stmt::Expr(delegate, None)] = load.block.stmts.as_slice() else {
        return Err(format!("{ERROR}:split-loader"));
    };
    let delegate = call(delegate).ok_or_else(|| format!("{ERROR}:split-loader"))?;
    let (Some(path), Some(Expr::MethodCall(map))) = (delegate.args.first(), delegate.args.get(1))
    else {
        return Err(format!("{ERROR}:split-loader"));
    };
    let Some(Expr::Closure(callback)) = map.args.first() else {
        return Err(format!("{ERROR}:split-loader"));
    };
    let Expr::Block(body) = callback.body.as_ref() else {
        return Err(format!("{ERROR}:split-loader"));
    };
    if !valid_split_delegate(delegate, path, map, callback, body) {
        return Err(format!("{ERROR}:split-loader"));
    }
    inspect_split_bundled(adapter)
}

fn valid_split_delegate(
    delegate: &syn::ExprCall,
    path: &syn::Expr,
    map: &syn::ExprMethodCall,
    callback: &syn::ExprClosure,
    body: &syn::ExprBlock,
) -> bool {
    ident(
        &delegate.func,
        "katana_render_support::runtime_resource_loader::RuntimeResourceLoader::load",
    ) && delegate.args.len() == 2
        && ident(path, "path")
        && map.method == "map"
        && map.args.len() == 1
        && ident(&map.receiver, "bundled")
        && callback.capture.is_none()
        && callback.inputs.len() == 1
        && matches!(callback.inputs.first(), Some(Pat::Wild(_)))
        && matches!(body.block.stmts.as_slice(), [Stmt::Expr(Expr::Cast(value), None)]
            if ident(&value.expr, "read_mermaid_bundled") && matches!(value.ty.as_ref(), syn::Type::Path(ty)
                if ty.qself.is_none() && path_name(&ty.path) == "katana_render_support::runtime_resource_loader::BundledScript"))
}

fn inspect_split_bundled(adapter: &Source) -> Result<(), String> {
    let bundled = free_function(&adapter.ast, "read_mermaid_bundled")?;
    super::scripts::parameters(&bundled.sig, &[])?;
    let bytes = local(&bundled.block, 0, "bytes")?;
    if bundled.block.stmts.len() != 2
        || !matches!(bytes, Expr::Try(value) if matches!(value.expr.as_ref(), Expr::MethodCall(map)
            if map.method == "map_err" && map.args.len() == 1 && ident(&map.args[0], "std::io::Error::other")
                && matches!(map.receiver.as_ref(), Expr::MethodCall(bytes)
                    if bytes.method == "bytes" && bytes.args.is_empty()
                        && super::super::syntax::call_expr_path(&bytes.receiver, "RuntimeAsset::mermaid", &[]))))
    {
        return Err(format!("{ERROR}:split-bundled"));
    }
    require_direct_call(
        super::tail(&bundled.block)?,
        "katana_render_support::runtime_resource_loader::RuntimeResourceLoader::bundled_script_text",
        &["bytes"],
        ERROR,
    )
}

fn inspect_decode(source: &Source) -> Result<(), String> {
    let decode =
        super::super::source::method(&source.ast, "RuntimeResourceLoader", "bundled_script_text")?;
    super::scripts::parameters(&decode.sig, &["source"])?;
    let [syn::Stmt::Expr(tail, None)] = decode.block.stmts.as_slice() else {
        return Err(format!("{ERROR}:utf8"));
    };
    inspect_utf8(tail)
}

fn inspect_read(verified: super::super::bundle::ValidatedResourceRead<'_>) -> Result<(), String> {
    super::scripts::parameters(&verified.read.sig, &["path", "bundled"])?;
    super::scripts::parameters(&verified.bundled_read.sig, &["bundled"])?;
    inspect_bundled(verified.bundled)?;
    let bundled_tail = super::tail(&verified.bundled_read.block)?;
    inspect_external(verified.external, verified.external_map)?;
    require_direct_call(
        bundled_tail,
        "Self::bundled_script_text",
        &["source"],
        ERROR,
    )
}

fn inspect_bundled(first: &syn::Arm) -> Result<(), String> {
    if !ResourceReader::archive_arm_matches(
        first,
        "BundledResource::Mermaid",
        "RuntimeAsset::mermaid",
    ) {
        return Err(format!("{ERROR}:bundled"));
    }
    Ok(())
}

fn inspect_external(arm: &syn::Arm, mapped: &syn::ExprMethodCall) -> Result<(), String> {
    if !matches!(&arm.pat, syn::Pat::Ident(value)
        if value.ident == "None" && value.by_ref.is_none() && value.mutability.is_none()
            && value.subpat.is_none())
    {
        return Err(format!("{ERROR}:external"));
    }
    require_direct_call(&mapped.receiver, "Self::read_file", &["path"], ERROR)
}

fn inspect_utf8(tail: &Expr) -> Result<(), String> {
    let Expr::MethodCall(errors) = tail else {
        return Err(format!("{ERROR}:utf8"));
    };
    if errors.method != "map_err" || errors.args.len() != 1 {
        return Err(format!("{ERROR}:utf8"));
    }
    let Expr::Closure(closure) = &errors.args[0] else {
        return Err(format!("{ERROR}:utf8"));
    };
    if closure.inputs.len() != 1
        || !matches!(&closure.inputs[0], syn::Pat::Ident(value)
            if value.ident == "error" && value.by_ref.is_none() && value.mutability.is_none()
                && value.subpat.is_none())
        || !super::super::syntax::call_expr_path(
            &closure.body,
            "std::io::Error::new",
            &["std::io::ErrorKind::InvalidData", "error"],
        )
    {
        return Err(format!("{ERROR}:utf8"));
    }
    require_direct_call(&errors.receiver, "std::str::from_utf8", &["source"], ERROR)
}
