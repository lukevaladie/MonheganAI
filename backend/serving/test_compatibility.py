import hashlib
import json

from django.test import SimpleTestCase
from .versions import ROOT, by_version


class ReleasedRuntimeTests(SimpleTestCase):
    def test_first_runtime_and_game_remain_reproducible(self):
        contract = json.loads((ROOT / "scripts/fixtures/v1-runtime.json").read_text())
        runtime = by_version("1")
        self.assertEqual(runtime.protocol, contract["protocol"])
        paths = {runtime.sdk: contract["sdk"]}
        paths.update({runtime.directory / name: digest for name, digest in contract["runtime"].items()})
        paths.update({ROOT / name: digest for name, digest in contract["fixture"].items()})
        for path, expected in paths.items():
            with self.subTest(path=path):
                body = path.read_bytes().replace(b"\r\n", b"\n")
                self.assertEqual(hashlib.sha256(body).hexdigest(), expected)
