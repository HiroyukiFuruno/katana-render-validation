import { z } from "zod";
import { astObject, pageIdentifier } from "./runtime-unused-ast";

export function pagePickEvaluateType(annotation: Record<string, unknown>) {
  const name = pageIdentifier.parse(annotation.typeName);
  const args = z.array(astObject).parse(astObject.parse(annotation.typeParams).params);
  if (name.value !== "Pick" || name.ctxt !== 1 || args.length !== 2)
    throw new Error("unknown PageHandle Pick binding");
  const first = args[0],
    second = args[1];
  if (
    !first ||
    !second ||
    first.type !== "TsTypeReference" ||
    second.type !== "TsLiteralType" ||
    astObject.parse(second.literal).value !== "evaluate"
  )
    throw new Error("unknown PageHandle Pick member");
  return pageIdentifier.parse(first.typeName);
}

export function pagePickCaptureViewportType(annotation: Record<string, unknown>) {
  const name = pageIdentifier.parse(annotation.typeName),
    args = z.array(astObject).parse(astObject.parse(annotation.typeParams).params),
    first = args[0],
    second = args[1];
  const members = second?.type === "TsUnionType" ? z.array(astObject).parse(second.types) : [];
  if (
    name.value !== "Pick" ||
    name.ctxt !== 1 ||
    args.length !== 2 ||
    first?.type !== "TsTypeReference" ||
    members.length !== 2 ||
    members.some(
      (member) =>
        member.type !== "TsLiteralType" || astObject.parse(member.literal).type !== "StringLiteral",
    ) ||
    members.map((member) => astObject.parse(member.literal).value).join("/") !==
      "evaluate/setViewportSize"
  )
    throw new Error("unknown PageHandle capture viewport Pick members");
  return pageIdentifier.parse(first.typeName);
}
