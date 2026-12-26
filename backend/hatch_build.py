"""Puts the built interface, the sample and the notices into the package. Not used for development installs."""

from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface

ROOT = Path(__file__).resolve().parent.parent
PARTS = {"frontend/out": "interface", "samples": "samples", "LICENSE": "LICENSE", "NOTICE": "NOTICE", "THIRD_PARTY_NOTICES.md": "THIRD_PARTY_NOTICES.md"}


class Bundle(BuildHookInterface):
    def initialize(self, version: str, build_data: dict) -> None:
        if version == "editable":
            return
        if not (ROOT / "frontend" / "out" / "index.html").is_file():
            raise RuntimeError("The interface is not built. Run: python scripts/build_package.py")
        build_data["force_include"].update({str(ROOT / source): f"repoclew/_bundle/{name}" for source, name in PARTS.items()})
