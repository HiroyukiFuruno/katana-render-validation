import type { AnyNode, CallExpression, TemplateLiteral } from "acorn";
import { parse as parseLoose } from "acorn-loose";
import { full } from "acorn-walk";

function isIdentifier(node: AnyNode, name: string): boolean {
  return node.type === "Identifier" && node.name === name;
}

function isEvalCall(node: AnyNode): node is CallExpression {
  if (node.type !== "CallExpression") {
    return false;
  }
  const callee = node.callee;
  return (
    isIdentifier(callee, "eval") ||
    (callee.type === "MemberExpression" && isIdentifier(callee.property, "eval"))
  );
}

function isModuleSyntax(node: AnyNode): boolean {
  if (
    node.type === "ImportDeclaration" ||
    node.type === "ImportExpression" ||
    node.type === "ExportNamedDeclaration" ||
    node.type === "ExportDefaultDeclaration" ||
    node.type === "ExportAllDeclaration"
  ) {
    return true;
  }
  return (
    node.type === "MetaProperty" &&
    isIdentifier(node.meta, "import") &&
    isIdentifier(node.property, "meta")
  );
}

function evalStringSource(node: AnyNode): string | undefined {
  if (!isEvalCall(node)) {
    return undefined;
  }
  const [argument] = node.arguments;
  if (argument?.type === "Literal" && typeof argument.value === "string") {
    return argument.value;
  }
  return argument === undefined ? undefined : noSubstitutionTemplateSource(argument);
}

function noSubstitutionTemplateSource(argument: AnyNode): string | undefined {
  if (argument.type !== "TemplateLiteral") {
    return undefined;
  }
  const template = argument as TemplateLiteral;
  if (template.expressions.length !== 0 || template.quasis.length !== 1) {
    return undefined;
  }
  const [quasi] = template.quasis;
  if (quasi === undefined) {
    return undefined;
  }
  return quasi.value.cooked ?? quasi.value.raw;
}

function inspectModuleSyntax(source: string): {
  evaluatedSources: string[];
  found: boolean;
} {
  const file = parseLoose(source, { ecmaVersion: "latest", sourceType: "module" });
  const evaluatedSources: string[] = [];
  let found = false;

  full(file, (node) => {
    if (isModuleSyntax(node)) {
      found = true;
    }
    const evaluatedSource = evalStringSource(node);
    if (evaluatedSource !== undefined) {
      evaluatedSources.push(evaluatedSource);
    }
  });
  return { evaluatedSources, found };
}

export function containsRuntimeModuleSyntax(source: string): boolean {
  const pending = [source];
  const inspected = new Set<string>();
  while (pending.length > 0) {
    const current = pending.pop();
    if (current === undefined || inspected.has(current)) {
      continue;
    }
    inspected.add(current);
    const result = inspectModuleSyntax(current);
    if (result.found) {
      return true;
    }
    pending.push(...result.evaluatedSources);
  }
  return false;
}
