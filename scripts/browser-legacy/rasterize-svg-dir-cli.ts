import path from "node:path";
import { DiagramTheme, type DiagramThemeName } from "../reference-score/diagram_theme";

export interface CliParsedOptions {
  inputDir: string;
  outputDir: string;
  theme: DiagramThemeName;
}

export const CliOptions = {
  parse(argv: string[]): CliParsedOptions {
    CliOptions.exitIfHelp(argv);
    return {
      inputDir: path.resolve(CliOptions.get(argv, "--input", "tmp/mermaid-sample-official")),
      outputDir: path.resolve(CliOptions.get(argv, "--output", "tmp/mermaid-sample-browser")),
      theme: DiagramTheme.parse(CliOptions.get(argv, "--theme", "dark")).name,
    };
  },

  get(argv: string[], name: string, fallback: string): string {
    const index = argv.indexOf(name);
    return index >= 0 ? (argv.at(index + 1) ?? fallback) : fallback;
  },

  exitIfHelp(argv: string[]) {
    if (argv.includes("--help")) {
      console.log(
        "Usage: bun run scripts/mermaid/rasterize-svg-dir.ts --input DIR --output DIR [--theme dark|light]",
      );
      process.exit(0);
    }
  },
};
