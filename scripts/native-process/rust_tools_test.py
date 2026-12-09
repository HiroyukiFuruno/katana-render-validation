from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from process_proof import sha256
from rust_tools import resolve_rust_tool, rust_tool_launcher_pin, validate_rust_tool_pin


class RustToolTest(unittest.TestCase):
    def test_rustup_launcher_and_selected_toolchain_are_pinned_separately(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            binary_directory = root / "bin"
            toolchain = root / "toolchain"
            toolchain.mkdir()
            binary_directory.mkdir()
            for name in ("cargo", "rustc"):
                executable = toolchain / name
                executable.write_text(name + " fixture")
                executable.chmod(0o755)
            cargo_selector = root / "selected-cargo"
            rustc_selector = root / "selected-rustc"
            cargo_selector.write_text(str(toolchain / "cargo") + "\n")
            rustc_selector.write_text(str(toolchain / "rustc") + "\n")
            rustup = binary_directory / "rustup"
            rustup.write_text(
                "#!/bin/sh\ncase \"$2\" in\n"
                + "cargo) selector='" + str(cargo_selector) + "' ;;\n"
                + "rustc) selector='" + str(rustc_selector) + "' ;;\n"
                + "*) exit 9 ;;\nesac\n"
                + "IFS= read -r selected < \"$selector\"\nprintf '%s\\n' \"$selected\"\n"
            )
            rustup_source = rustup.read_text()
            rustup.chmod(0o755)
            for name in ("cargo", "rustc"):
                (binary_directory / name).symlink_to(rustup)
            environment = {"PATH": str(binary_directory)}

            first = resolve_rust_tool(root, "cargo", environment)
            proof = {
                "cargoLauncher": rust_tool_launcher_pin(first),
                "cargoExecutable": {"path": str(first.executable), "sha256": sha256(first.executable)},
            }
            validate_rust_tool_pin(proof, "cargo", first)
            self.assertEqual(first.launcher, binary_directory / "cargo")
            self.assertEqual(first.dispatcher, rustup)
            self.assertEqual(first.executable, toolchain / "cargo")
            self.assertEqual(first.resolution_argv, (str(rustup), "which", "cargo"))
            self.assertEqual(proof["cargoLauncher"], rust_tool_launcher_pin(first))
            rustc_tool = resolve_rust_tool(root, "rustc", environment)
            self.assertEqual(rustc_tool.launcher, binary_directory / "rustc")
            self.assertEqual(rustc_tool.dispatcher, rustup)
            self.assertEqual(rustc_tool.executable, toolchain / "rustc")

            rustup.write_text(rustup.read_text() + "# changed dispatcher\n")
            changed_dispatcher = resolve_rust_tool(root, "cargo", environment)
            with self.assertRaisesRegex(ValueError, "cargo executable differs"):
                validate_rust_tool_pin(proof, "cargo", changed_dispatcher)

            alternate = root / "alternate-cargo"
            alternate.write_text("alternate cargo fixture")
            alternate.chmod(0o755)
            rustup.write_text(rustup_source)
            cargo_selector.write_text(str(alternate) + "\n")
            changed = resolve_rust_tool(root, "cargo", environment)
            with self.assertRaisesRegex(ValueError, "cargo executable differs"):
                validate_rust_tool_pin(proof, "cargo", changed)

    def test_relative_rustc_is_resolved_from_each_invocation_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            harness = root / "harness"
            for directory, contents in ((root, "root rustc"), (harness, "harness rustc")):
                tool_directory = directory / "bin"
                tool_directory.mkdir(parents=True)
                rustc = tool_directory / "rustc"
                rustc.write_text(contents)
                rustc.chmod(0o755)

            environment = {"RUSTC": "bin/rustc"}
            root_tool = resolve_rust_tool(root, "rustc", environment, cwd=root)
            harness_tool = resolve_rust_tool(root, "rustc", environment, cwd=harness)

            self.assertEqual(root_tool.launcher, root / "bin/rustc")
            self.assertEqual(harness_tool.launcher, harness / "bin/rustc")
            self.assertNotEqual(root_tool.executable, harness_tool.executable)


if __name__ == "__main__":
    unittest.main()
