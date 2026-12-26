import { SvgBrowserRasterizer } from "./rasterize-svg-dir-browser";
import { CliOptions } from "./rasterize-svg-dir-cli";

new SvgBrowserRasterizer(CliOptions.parse(process.argv.slice(2))).run().catch((error: Error) => {
  console.error(error.message);
  process.exit(1);
});
