import fs from "node:fs";
import path from "node:path";

export class SvgFixtureRepository {
  constructor(private inputDir: string) {}

  list(): string[] {
    return fs
      .readdirSync(this.inputDir)
      .filter((fileName) => fileName.endsWith(".svg"))
      .sort();
  }

  read(fileName: string): string {
    return fs.readFileSync(path.join(this.inputDir, fileName), "utf8");
  }
}
