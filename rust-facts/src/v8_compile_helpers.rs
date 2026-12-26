use super::*;

pub(super) fn delegated_origin<'a>(
    file: &'a syn::File,
    caller: &syn::ImplItemFn,
) -> Option<&'a syn::Expr> {
    let owner = file.items.iter().find_map(|item| {
        let syn::Item::Impl(owner) = item else {
            return None;
        };
        owner.items.iter().any(|member| {
            matches!(member, syn::ImplItem::Fn(method) if std::ptr::eq(method, caller))
        }).then_some(owner)
    })?;
    let method = unique_origin_method(owner)?;
    valid_delegated_signature(file, owner, caller, method).then_some(())?;
    if delegated_parameters(method)?.as_slice() != ["scope", "origin_name"] {
        return None;
    }
    match method.block.stmts.as_slice() {
        [syn::Stmt::Expr(expression, None)] => Some(expression),
        _ => None,
    }
}

fn unique_origin_method(owner: &syn::ItemImpl) -> Option<&syn::ImplItemFn> {
    let mut methods = owner.items.iter().filter_map(|member| match member {
        syn::ImplItem::Fn(method) if method.sig.ident == "origin" => Some(method),
        _ => None,
    });
    let method = methods.next()?;
    methods.next().is_none().then_some(method)
}

fn valid_delegated_signature(
    file: &syn::File,
    owner: &syn::ItemImpl,
    caller: &syn::ImplItemFn,
    method: &syn::ImplItemFn,
) -> bool {
    let Some(source_method) = crate::source::method(file, "ScriptCompiler", "origin").ok() else {
        return false;
    };
    std::ptr::eq(source_method, method)
        && owner.attrs.is_empty()
        && caller.attrs.is_empty()
        && method.attrs.is_empty()
        && matches!(method.vis, syn::Visibility::Inherited)
        && method.sig.asyncness.is_none()
        && matches!(method.sig.safety, syn::Safety::Default)
}

fn delegated_parameters(method: &syn::ImplItemFn) -> Option<Vec<String>> {
    method
        .sig
        .inputs
        .iter()
        .map(|input| match input {
            syn::FnArg::Typed(argument) => match argument.pat.as_ref() {
                syn::Pat::Ident(binding)
                    if binding.by_ref.is_none() && binding.subpat.is_none() =>
                {
                    Some(binding.ident.to_string())
                }
                _ => None,
            },
            _ => None,
        })
        .collect()
}

pub(super) fn private_module(file: &syn::File) -> Result<&syn::ItemMod, String> {
    let modules = file
        .items
        .iter()
        .filter_map(|item| {
            let syn::Item::Mod(module) = item else {
                return None;
            };
            (module.ident == "v8_script").then_some(module)
        })
        .collect::<Vec<_>>();
    match modules.as_slice() {
        [module]
            if matches!(module.vis, syn::Visibility::Inherited) && module.content.is_none() =>
        {
            Ok(module)
        }
        _ => Err("v8-script-origin-helper:module-registration".into()),
    }
}

pub(super) fn require_compiler_import(file: &syn::File) -> Result<(), String> {
    let has_compiler_import = file
        .items
        .iter()
        .any(|item| {
            let syn::Item::Use(item) = item else {
                return false;
            };
            matches!(&item.tree, syn::UseTree::Path(root) if root.ident == "crate" && matches!(&*root.tree, syn::UseTree::Path(module) if module.ident == "v8_script" && matches!(&*module.tree, syn::UseTree::Name(name) if name.ident == "ScriptCompiler")))
        });
    if !has_compiler_import {
        return Err("v8-script-origin-helper:diagram-import".into());
    }
    Ok(())
}
pub(super) fn require_origin_constructor(expression: &syn::Expr) -> Result<(), String> {
    let Some(constructor) = call(expression) else {
        return Err("v8-script-origin-helper:origin".into());
    };
    if crate::source::path_name_from_expr(&constructor.func) != "v8::ScriptOrigin::new"
        || constructor.args.len() != V8_SCRIPT_ORIGIN_ARG_COUNT
        || !ident(&constructor.args[ORIGIN_SCOPE_INDEX], "scope")
        || !is_into(&constructor.args[ORIGIN_NAME_INDEX], "origin_name")
        || !is_integer(&constructor.args[ORIGIN_ZERO_A_INDEX], 0)
        || !is_integer(&constructor.args[ORIGIN_ZERO_B_INDEX], 0)
        || !is_boolean(&constructor.args[ORIGIN_FALSE_A_INDEX], false)
        || !is_integer(&constructor.args[ORIGIN_ZERO_C_INDEX], 0)
        || !is_some_into(&constructor.args[ORIGIN_NAME_INTO_INDEX], "origin_name")
        || !is_boolean(&constructor.args[ORIGIN_FALSE_B_INDEX], false)
        || !is_boolean(&constructor.args[ORIGIN_FALSE_C_INDEX], false)
        || !is_boolean(&constructor.args[ORIGIN_FALSE_D_INDEX], false)
        || !ident(&constructor.args[ORIGIN_NONE_INDEX], "None")
    {
        return Err("v8-script-origin-helper:origin".into());
    }
    Ok(())
}
pub(super) fn require_origin_compile(expression: &syn::Expr) -> Result<(), String> {
    let Some(compile) = call(expression) else {
        return Err("v8-script-origin-helper:compile".into());
    };
    if crate::source::path_name_from_expr(&compile.func) != "v8::Script::compile"
        || compile.args.len() != SCRIPT_COMPILE_ARG_COUNT
        || !ident(&compile.args[0], "scope")
        || !ident(&compile.args[1], "source")
        || !is_some_borrowed(&compile.args[2], "origin")
    {
        return Err("v8-script-origin-helper:compile".into());
    }
    Ok(())
}
fn is_into(expression: &syn::Expr, receiver: &str) -> bool {
    matches!(expression, syn::Expr::MethodCall(value) if value.method == "into" && value.args.is_empty() && ident(&value.receiver, receiver))
}
fn is_some_into(expression: &syn::Expr, receiver: &str) -> bool {
    let Some(some) = call(expression) else {
        return false;
    };
    crate::source::path_name_from_expr(&some.func) == "Some"
        && some.args.len() == 1
        && is_into(&some.args[0], receiver)
}
fn is_some_borrowed(expression: &syn::Expr, receiver: &str) -> bool {
    let Some(some) = call(expression) else {
        return false;
    };
    crate::source::path_name_from_expr(&some.func) == "Some"
        && some.args.len() == 1
        && matches!(&some.args[0], syn::Expr::Reference(value) if ident(&value.expr, receiver))
}
fn is_integer(expression: &syn::Expr, expected: u64) -> bool {
    matches!(expression, syn::Expr::Lit(value) if matches!(&value.lit, syn::Lit::Int(number) if number.base10_parse::<u64>().ok() == Some(expected)))
}
fn is_boolean(expression: &syn::Expr, expected: bool) -> bool {
    matches!(expression, syn::Expr::Lit(value) if matches!(&value.lit, syn::Lit::Bool(boolean) if boolean.value == expected))
}
