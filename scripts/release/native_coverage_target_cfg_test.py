from __future__ import annotations

import unittest

from native_coverage_target_cfg import CargoTargetCfg


LINUX_CFG = """\
debug_assertions
target_arch="x86_64"
target_endian="little"
target_env="gnu"
target_family="unix"
target_feature="sse"
target_feature="sse2"
target_os="linux"
target_pointer_width="64"
target_vendor="unknown"
unix
"""


class CargoTargetCfgTest(unittest.TestCase):
    def test_from_rustc_requires_a_complete_target_identity(self) -> None:
        cfg = CargoTargetCfg.from_rustc("x86_64-unknown-linux-gnu", LINUX_CFG)
        self.assertTrue(cfg.includes(""))
        self.assertTrue(cfg.includes("x86_64-unknown-linux-gnu"))
        self.assertFalse(cfg.includes("x86_64-pc-windows-msvc"))
        self.assertFalse(cfg.includes("unix"))
        self.assertFalse(cfg.includes('cfg(target_os = "windows")'))

    def test_nested_all_any_not_and_bare_flags(self) -> None:
        cfg = CargoTargetCfg.from_rustc("x86_64-unknown-linux-gnu", LINUX_CFG)
        self.assertTrue(cfg.includes('cfg(all(unix, target_arch = "x86_64", target_os = "linux"))'))
        self.assertTrue(cfg.includes('cfg(any(target_os = "windows", all(unix, target_env = "gnu")))'))
        self.assertTrue(cfg.includes('cfg(not(target_os = "windows"))'))
        self.assertTrue(cfg.includes("cfg(all(unix, not(windows)))"))
        self.assertFalse(cfg.includes('cfg(all(unix, target_env = "msvc"))'))
        self.assertTrue(cfg.includes('cfg(all(target_feature = "sse", target_feature = "sse2",))'))
        self.assertTrue(cfg.includes("cfg(all())"))
        self.assertFalse(cfg.includes("cfg(any())"))
        self.assertTrue(cfg.includes("cfg(true)"))
        self.assertFalse(cfg.includes("cfg(false)"))

    def test_rustix_raw_only_and_windows_libc_contrast(self) -> None:
        cfg = CargoTargetCfg.from_rustc("x86_64-unknown-linux-gnu", LINUX_CFG)
        self.assertTrue(cfg.includes('cfg(all(unix, target_os = "linux"))'))
        self.assertFalse(cfg.includes('cfg(any(windows, target_env = "msvc"))'))
        self.assertFalse(cfg.includes('cfg(all(target_os = "linux", target_env = "msvc"))'))

    def test_rejects_malformed_predicates_and_rustc_facts(self) -> None:
        malformed_facts = (
            "target_arch=",
            "target_arch=\"x86_64\"\nnot a cfg fact",
            "target_arch=\"x86_64\"\ntarget_arch=\"aarch64\"",
        )
        for facts in malformed_facts:
            with self.subTest(facts=facts):
                with self.assertRaises(ValueError):
                    CargoTargetCfg.from_rustc("x86_64-unknown-linux-gnu", facts)

        cfg = CargoTargetCfg.from_rustc("x86_64-unknown-linux-gnu", LINUX_CFG)
        for predicate in (
            "cfg(maybe(unix))",
            "cfg(all(unix",
            "cfg(target_arch =)",
            "cfg(target_arch == \"x86_64\")",
            "cfg(not(unix,))",
            "cfg(cfg(unix))",
        ):
            with self.subTest(predicate=predicate):
                with self.assertRaises(ValueError):
                    cfg.includes(predicate)


if __name__ == "__main__":
    unittest.main()
