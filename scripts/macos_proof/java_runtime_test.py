"""Regression tests for binding JNI to the Java selected by PATH."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import collect
from java_runtime import bind_java_home, java_runtime_identity
from plantuml_plan import plantuml_plan


class JavaRuntime(unittest.TestCase):
    def make_jdk(self, root: Path) -> tuple[Path, Path, Path]:
        home = root.resolve() / "jdk"
        java = home / "bin/java"
        libjvm = home / "lib/server/libjvm.dylib"
        java.parent.mkdir(parents=True)
        libjvm.parent.mkdir(parents=True)
        java.write_bytes(b"java-one")
        libjvm.write_bytes(b"jvm-one")
        java.chmod(0o755)
        return home, java, libjvm

    def test_collection_binds_jni_before_inspecting_tools(self):
        class StopBeforeExecution(Exception):
            pass

        with tempfile.TemporaryDirectory() as directory:
            home, java, _ = self.make_jdk(Path(directory))
            with (
                patch.dict(os.environ, PATH=str(java.parent), JAVA_HOME=directory),
                patch.object(collect.platform, "system", return_value="Darwin"),
                patch.object(collect.platform, "machine", return_value="arm64"),
                patch.object(collect.platform, "mac_ver", return_value=("27.0", (), "")),
                patch.object(collect, "inspect_source"),
                patch.object(collect, "tool_identity", side_effect=StopBeforeExecution) as inspect,
                self.assertRaises(StopBeforeExecution),
            ):
                collect.measure(plantuml_plan(), {}, home, None)
            self.assertEqual(inspect.call_args.args[1]["JAVA_HOME"], str(home))

    def test_bind_uses_path_java_and_replaces_wrong_java_home(self):
        with tempfile.TemporaryDirectory() as directory:
            home, java, _ = self.make_jdk(Path(directory))
            other = Path(directory) / "other/bin"
            other.mkdir(parents=True)
            env = {
                "PATH": os.pathsep.join((str(other), str(java.parent))),
                "JAVA_HOME": str(Path(directory) / "wrong-jdk"),
            }

            bind_java_home(env)

            self.assertEqual(env["JAVA_HOME"], str(home.resolve()))
            self.assertEqual(java.resolve(), home / "bin/java")

    def test_identity_rejects_non_executable_java_and_external_jvm(self):
        with tempfile.TemporaryDirectory() as directory:
            home, java, libjvm = self.make_jdk(Path(directory))
            env = {"PATH": str(java.parent), "JAVA_HOME": str(home)}
            java.chmod(0o644)
            with self.assertRaises(ValueError):
                bind_java_home(env)

            java.chmod(0o755)
            outside = Path(directory) / "outside/libjvm.dylib"
            outside.parent.mkdir()
            outside.write_bytes(b"outside")
            libjvm.unlink()
            libjvm.symlink_to(outside)
            with self.assertRaises(ValueError):
                bind_java_home(env)

    def test_identity_rechecks_home_and_changes_when_java_or_jvm_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            home, java, libjvm = self.make_jdk(Path(directory))
            env = {"PATH": str(java.parent), "JAVA_HOME": str(home)}
            first = java_runtime_identity(env)

            java.write_bytes(b"java-two")
            java.chmod(0o755)
            second = java_runtime_identity(env)
            self.assertNotEqual(first, second)

            libjvm.write_bytes(b"jvm-two")
            third = java_runtime_identity(env)
            self.assertNotEqual(second, third)

            env["JAVA_HOME"] = str(Path(directory) / "wrong-jdk")
            with self.assertRaises(ValueError):
                java_runtime_identity(env)

    def test_identity_requires_java_home_and_jvm_file(self):
        with tempfile.TemporaryDirectory() as directory:
            home, java, libjvm = self.make_jdk(Path(directory))
            env = {"PATH": str(java.parent)}
            with self.assertRaises(ValueError):
                java_runtime_identity(env)

            libjvm.unlink()
            env["JAVA_HOME"] = str(home)
            with self.assertRaises(ValueError):
                java_runtime_identity(env)


if __name__ == "__main__":
    unittest.main()
