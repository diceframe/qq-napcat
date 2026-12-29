import json
from pathlib import Path


def test_manifest_declares_minimum_core_version():
    manifest = json.loads((Path(__file__).resolve().parents[1] / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["id"] == "qq-napcat"
    assert manifest["name"] == "OneBot"
    assert manifest["version"] == "1.6.0"
    assert manifest["min_app_version"] == "5.0.7"
