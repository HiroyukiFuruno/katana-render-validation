import type { BrowserUnusedOrigin } from "./runtime-unused-browser";

export interface BrowserUnusedProgram {
  readonly sourcePath: string;
  readonly sourceSha256: string;
  readonly role:
    | "provider"
    | "callback"
    | "native-test-trace"
    | "rust-result-literal"
    | "node-function-parameters"
    | "node-function-body"
    | "node-function-return"
    | "vm-source"
    | "vm-result-literal";
  readonly mode:
    | "owned-reference"
    | "both"
    | "strictVendorOriginal"
    | "rust-native-test"
    | "node-function-test"
    | "shared-svg-capture"
    | "sequence-vm-test";
  readonly start: number;
  readonly end: number;
  readonly removals: readonly { start: number; end: number }[];
  readonly data: string | null;
  readonly runtimeAstSha256?: string;
  readonly callAstSha256?: string;
  readonly consumerRoute?: readonly { sourcePath: string; sourceSha256: string }[];
  readonly captureCallers?: readonly {
    sourcePath: string;
    sourceSha256: string;
    start: number;
    end: number;
    callAstSha256: string;
    mode: "officialFallback" | "strictViewBox";
    strictSource: string;
  }[];
  readonly callerRange?: { sourcePath: string; sourceSha256: string; start: number; end: number };
}

export function validProjectionProgram(
  program: BrowserUnusedProgram,
  label: BrowserUnusedOrigin["projectionLabel"],
): boolean {
  switch (label) {
    case "sequence-vm-test":
      return (
        program.mode === "sequence-vm-test" &&
        ["vm-source", "vm-result-literal"].includes(program.role)
      );
    case "shared-svg-capture":
      return program.mode === "shared-svg-capture" && program.role === "callback";
    case "node-function":
      return (
        program.mode === "node-function-test" &&
        ["node-function-parameters", "node-function-body", "node-function-return"].includes(
          program.role,
        )
      );
    case "rust-native-width":
      return (
        program.mode === "rust-native-test" &&
        ["native-test-trace", "rust-result-literal"].includes(program.role)
      );
    default:
      return (
        ![
          "rust-native-test",
          "node-function-test",
          "shared-svg-capture",
          "sequence-vm-test",
        ].includes(program.mode) && ["provider", "callback"].includes(program.role)
      );
  }
}
