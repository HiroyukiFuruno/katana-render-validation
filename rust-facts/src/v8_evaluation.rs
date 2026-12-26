use crate::consumer::require_direct_call;
use crate::source::{Source, free_function};
use proc_macro2::Span;
use serde_json::Value;
use syn::spanned::Spanned;

pub(crate) struct Evaluation<'a> {
    pub(super) block: &'a syn::Block,
    pub(super) span: Span,
    delegate: &'static str,
}

impl<'a> Evaluation<'a> {
    pub(super) fn standalone(file: &'a syn::File) -> Result<Self, String> {
        let function = free_function(file, "evaluate")?;
        Ok(Self {
            block: &function.block,
            span: function.span(),
            delegate: "script_execution::evaluate",
        })
    }

    /* WHY: 呼び出し先の判定とコンパイル順の検査で同じ定義を参照する。 */
    pub(crate) fn split(file: &'a syn::File) -> Result<Self, String> {
        let methods =
            crate::ast_lookup::matching_methods(file, "ScriptExecution", None, "evaluate");
        match methods.as_slice() {
            [] => Self::standalone(file),
            [method]
                if !file
                    .items
                    .iter()
                    .any(|item| matches!(item, syn::Item::Fn(f) if f.sig.ident == "evaluate")) =>
            {
                Ok(Self {
                    block: &method.block,
                    span: method.span(),
                    delegate: "script_execution::ScriptExecution::evaluate",
                })
            }
            _ => Err("ambiguous-evaluation:script_execution".into()),
        }
    }

    pub(crate) fn require_delegate(&self, expression: &syn::Expr) -> Result<(), String> {
        require_direct_call(
            expression,
            self.delegate,
            &["scope", "script"],
            "mermaid-classic-realm",
        )
    }

    pub(crate) fn inspect_split(
        source: &'a Source,
        path: &str,
        facts: &mut Vec<Value>,
    ) -> Result<(), String> {
        super::inspect_block(source, path, Evaluation::split(&source.ast)?, facts)
    }
}

#[cfg(test)]
mod tests {
    use super::Evaluation;

    #[test]
    fn delegation_tracks_the_definition_for_each_published_runtime() -> Result<(), String> {
        let free = syn::parse_quote!(
            fn evaluate(scope: Scope, script: Script) {
                run();
            }
        );
        let associated = syn::parse_quote!(
            impl ScriptExecution {
                fn evaluate(scope: Scope, script: Script) { run(); }
            }
        );
        let direct = syn::parse_quote!(script_execution::evaluate(scope, script));
        let method = syn::parse_quote!(script_execution::ScriptExecution::evaluate(scope, script));
        let old = Evaluation::split(&free)?;
        let current = Evaluation::split(&associated)?;
        old.require_delegate(&direct)?;
        current.require_delegate(&method)?;
        assert!(old.require_delegate(&method).is_err());
        assert!(current.require_delegate(&direct).is_err());
        assert_eq!(current.block.stmts.len(), 1);
        Ok(())
    }

    #[test]
    fn split_evaluation_must_have_a_single_implementation() {
        let mixed = syn::parse_quote!(
            fn evaluate() {}
            impl ScriptExecution { fn evaluate() {} }
        );
        let duplicate = syn::parse_quote!(
            impl ScriptExecution { fn evaluate() {} fn evaluate() {} }
        );
        assert!(Evaluation::split(&mixed).is_err());
        assert!(Evaluation::split(&duplicate).is_err());
    }
}
