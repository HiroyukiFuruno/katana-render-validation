import { expect, spyOn, test } from "bun:test";
import { getOptionValue, printHelpIfRequested } from "katana-render-validation/shared/cli-options";

test("reads the first matching argument and preserves empty values", () => {
  expect(getOptionValue(["--input", "first", "--input", "second"], "--input", "default")).toBe(
    "first",
  );
  expect(getOptionValue(["--input", ""], "--input", "default")).toBe("");
  expect(getOptionValue(["--input"], "--input", "default")).toBe("default");
  expect(getOptionValue(["--other", "first"], "--input", "default")).toBe("default");
});

test("prints help only for the explicit flag", () => {
  const log = spyOn(console, "log").mockImplementation(() => {});
  try {
    expect(printHelpIfRequested(["--help=no"], "usage")).toBe(false);
    expect(log).not.toHaveBeenCalled();
    expect(printHelpIfRequested(["--help"], "usage")).toBe(true);
    expect(log).toHaveBeenCalledTimes(1);
    expect(log).toHaveBeenCalledWith("usage");
  } finally {
    log.mockRestore();
  }
});
