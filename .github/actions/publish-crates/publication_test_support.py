from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


import publication_registry
import publish as publish_crates

MODULE_PATH = Path(__file__).with_name("publish.py")


class PublicationTestSupport(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.owner = self.root / "release-owners.json"
        self.log = self.root / "cargo.log"
        self.published = self.root / "published"
        self.cargo = self.root / "cargo"
        self.cargo.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, pathlib, sys\n"
            "args=sys.argv[1:]\n"
            "pathlib.Path(os.environ['CARGO_LOG']).open('a').write(' '.join(args)+'\\n')\n"
            "if args[:2] == ['metadata','--locked']:\n"
            " file=pathlib.Path(os.environ['CARGO_METADATA'])\n"
            " resolved=file.with_name('resolution.json')\n"
            " if '--all-features' in args and resolved.is_file(): file=resolved\n"
            " print(file.read_text()); raise SystemExit(0)\n"
            "if args[0] == 'package': raise SystemExit(0)\n"
            "if args[0] == 'info': raise SystemExit(0 if args[1].split('@')[0] in pathlib.Path(os.environ['CARGO_PUBLISHED']).read_text().splitlines() else 1)\n"
            "if args[0] == 'publish':\n"
            " p=args[args.index('-p')+1]; pathlib.Path(os.environ['CARGO_PUBLISHED']).open('a').write(p+'\\n'); raise SystemExit(0)\n"
            "raise SystemExit(2)\n",
            encoding="utf-8",
        )
        self.cargo.chmod(0o755)
        self.env = os.environ.copy()
        self.env.update({
            "PATH": f"{self.root}:{self.env['PATH']}",
            "CARGO_LOG": str(self.log),
            "CARGO_METADATA": str(self.root / "metadata.json"),
            "CARGO_PUBLISHED": str(self.published),
            "GITHUB_REPOSITORY": "yukiyukiyukihiro/katana-render-drawio",
            "GITHUB_WORKSPACE": str(self.workspace),
            "GITHUB_SHA": "a" * 40,
            "PUBLISH_VISIBILITY_DELAY_SECONDS": "0",
        })

    def tearDown(self) -> None:
        self.temp.cleanup()

    def write_renderer_workspace(self) -> None:
        self.env["GITHUB_REPOSITORY"] = "yukiyukiyukihiro/katana-svg-engine"
        self.owner.write_bytes(Path(__file__).with_name("release-owners.json").read_bytes())
        bridge = self.workspace / "crates" / "katana-diagram-bridge"
        bridge.mkdir(parents=True)
        (self.workspace / "Cargo.toml").write_text("[package]\n", encoding="utf-8")
        (bridge / "Cargo.toml").write_text(
            '[dependencies]\nkatana-svg-engine = { path = "../..", version = "=0.4.26" }\n',
            encoding="utf-8",
        )
        svg = "path+file:///fixture#katana-svg-engine@0.4.26"
        drawing = "path+file:///fixture#katana-diagram-bridge@0.1.0"
        (self.root / "metadata.json").write_text(json.dumps({
            "workspace_root": str(self.workspace),
            "target_directory": str(self.workspace / "target"),
            "workspace_members": [svg, drawing],
            "packages": [
                {"id": svg, "name": "katana-svg-engine", "version": "0.4.26",
                 "manifest_path": str(self.workspace / "Cargo.toml"), "dependencies": []},
                {"id": drawing, "name": "katana-diagram-bridge", "version": "0.1.0",
                 "manifest_path": str(bridge / "Cargo.toml"),
                 "dependencies": [{"name": "katana-svg-engine", "path": str(self.workspace), "req": "=0.4.26"}]},
            ],
            "resolve": {"nodes": [
                {"id": svg, "deps": []},
                {"id": drawing, "deps": [{
                    "name": "katana-svg-engine", "pkg": svg,
                    "dep_kinds": [{"kind": None, "target": None}],
                }]},
            ]},
        }), encoding="utf-8")

    def write_metadata(self, *, path_dependency: bool = False) -> None:
        package_dir = self.workspace / "crates" / "drawio-assets"
        package_dir.mkdir(parents=True)
        (package_dir / "Cargo.toml").write_text("[package]\n", encoding="utf-8")
        package = {
            "id": "path+file:///fixture#drawio-assets@0.1.0",
            "name": "drawio-assets",
            "version": "0.1.0",
            "manifest_path": str(package_dir / "Cargo.toml"),
            "dependencies": [{"name": "foreign", "path": "../foreign"}] if path_dependency else [],
        }
        (self.root / "metadata.json").write_text(json.dumps({
            "workspace_root": str(self.workspace),
            "workspace_members": [package["id"]],
            "packages": [package],
        }), encoding="utf-8")
        self.owner.write_text(json.dumps({
            "yukiyukiyukihiro/katana-render-drawio": {
                "packages": ["drawio-assets"],
                "checks": ["required-ci"],
                "manifests": ["crates/drawio-assets/Cargo.toml"],
            }
        }), encoding="utf-8")

    def invoke(
        self, command: str, *, token: str | None = None, package: str | None = None, receipt: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        environment = self.env.copy()
        if token is not None:
            environment["CARGO_REGISTRY_TOKEN"] = token
        arguments = ["python3", str(MODULE_PATH), command, "--owners", str(self.owner)]
        if package is not None:
            arguments.extend(["--package", package])
        if receipt is not None:
            arguments.extend(["--coverage-receipt", receipt])
        with patch.dict(os.environ, environment, clear=True):
            output = StringIO()
            errors = StringIO()

            def registry_response(_request: object, **_kwargs: object) -> BytesIO:
                _published_path = self.published
                package_name = str(_request.full_url).rsplit("/", 1)[-1]
                published = _published_path.read_text(encoding="utf-8").splitlines() if _published_path.exists() else []
                if package_name not in published:
                    return BytesIO(json.dumps({
                        "name": package_name,
                        "vers": "0.1.1",
                        "yanked": False,
                        "cksum": "0" * 64,
                    }).encode() + b"\n")
                return BytesIO(json.dumps({
                    "name": package_name,
                    "vers": "0.1.0",
                    "yanked": False,
                    "cksum": "0" * 64,
                }).encode() + b"\n")

            with (patch.object(publication_registry, "urlopen", side_effect=registry_response),
                  redirect_stdout(output), redirect_stderr(errors)):
                code = publish_crates.main(arguments[2:])
        return subprocess.CompletedProcess(arguments, code, output.getvalue(), errors.getvalue())
