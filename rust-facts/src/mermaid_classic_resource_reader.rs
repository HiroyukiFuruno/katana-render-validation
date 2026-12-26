use super::super::tail;
use super::*;

pub(in super::super) fn inspect_reader(source: &Source) -> Result<(), String> {
    let read = method(&source.ast, "MermaidRenderer", "read_resource")?;
    if read.block.stmts.len() != 1 {
        return Err(format!("{ERROR}:reader"));
    }
    let Expr::MethodCall(mapped) = tail(&read.block)? else {
        return Err(format!("{ERROR}:reader"));
    };
    let Some(load) = call(&mapped.receiver) else {
        return Err(format!("{ERROR}:reader"));
    };
    if mapped.method != "map_err"
        || mapped.args.len() != 1
        || !ident(&load.func, "runtime_resource_loader::load")
        || load.args.len() != 2
        || !ident(&load.args[0], "self.runtime_path")
        || !matches!(&load.args[1], Expr::MethodCall(value)
            if value.method == "then_some" && ident(&value.receiver, "self.bundled")
                && value.args.len() == 1 && ident(&value.args[0], "BundledResource::Mermaid"))
    {
        return Err(format!("{ERROR}:reader"));
    }
    Ok(())
}
