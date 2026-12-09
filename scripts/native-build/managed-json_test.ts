import { expect, test } from "bun:test";
import { declaresManagedReceipt, parseManagedJson } from "./managed-json";

test("managed JSON preserves valid values and recognizes the declared schema", () => {
  const serialized = '{"schema":"krr-native-cli-managed-build-v3","nested":[{"value":1}]}';
  expect(parseManagedJson(serialized, "unit")).toEqual({
    schema: "krr-native-cli-managed-build-v3",
    nested: [{ value: 1 }],
  });
  expect(declaresManagedReceipt(serialized, "krr-native-cli-managed-build-v3")).toBe(true);
  expect(declaresManagedReceipt(serialized, "krr-native-cli-managed-build-v4")).toBe(false);
});

test.each([
  ['{"schema":"v3","schema":"v4"}', "schema"],
  ['{"environment":{"PATH":"a","P\\u0041TH":"b"}}', "PATH"],
  ['{"items":[{"features":[],"features":[]}]}', "features"],
] as const)("managed JSON rejects decoded duplicate key %s", (serialized, key) => {
  expect(() => parseManagedJson(serialized, "unit")).toThrow(`Duplicate managed JSON key: ${key}`);
});

test("managed receipt declaration preserves the original lexical probe behavior", () => {
  const duplicated = '{"schema":"krr-native-cli-managed-build-v3","schema":"legacy"}';
  expect(declaresManagedReceipt(duplicated, "krr-native-cli-managed-build-v3")).toBe(true);
  expect(() => parseManagedJson(duplicated, "unit")).toThrow("Duplicate managed JSON key: schema");
});
