"""The aggregator adopts the gesetze-im-internet.de backend under the de_ prefix.

    python -m unittest tests.test_bundle
"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import server  # noqa: E402


class GiiBundleTest(unittest.TestCase):
    def setUp(self) -> None:
        # _load_stdlib appends to the gateway's shared lists and puts the backend module in sys.modules.
        # Undo both after the test: otherwise a later test file in the same process (test_profiles) sees
        # two extra de_ tools without title or hints.
        shared = (server._tools, server._failed, server._loaded, server._instructions, server._instruction_parts)
        sizes = [len(items) for items in shared]
        module = sys.modules.get("srv_de_gii")

        def restore() -> None:
            for items, size in zip(shared, sizes):
                del items[size:]
            if module is None:
                sys.modules.pop("srv_de_gii", None)
            else:
                sys.modules["srv_de_gii"] = module

        self.addCleanup(restore)

    def test_de_gii_is_out_of_the_gateway(self) -> None:
        # T105 (A150): gesetze-im-internet.de has no question search; the folder stays, the backend is not loaded.
        self.assertFalse([b for b in server.STDLIB_BACKENDS if b[2] == "srv_de_gii"])
        self.assertTrue(os.path.isdir(os.path.join(os.path.dirname(server.__file__), "de-gii-mcp")))

if __name__ == "__main__":
    unittest.main()
