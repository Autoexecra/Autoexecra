# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

import tempfile
import unittest

from autoexecra.sessions import SessionStore


class SessionStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.store = SessionStore(self.temp_dir.name)

    def test_append_and_load_session(self) -> None:
        self.store.append_message("main", role="user", content="hello")
        self.store.append_message("main", role="assistant", content="world")
        session = self.store.load_session("main")
        self.assertEqual(session["id"], "main")
        self.assertEqual(len(session["messages"]), 2)
        self.assertEqual(self.store.transcript("main")[0]["content"], "hello")

    def test_list_sessions_contains_message_count(self) -> None:
        self.store.append_message("alpha", role="user", content="one")
        listing = self.store.list_sessions()
        self.assertEqual(listing[0]["id"], "alpha")
        self.assertEqual(listing[0]["message_count"], 1)

    def test_export_and_import_session_bundle(self) -> None:
        self.store.append_message("lab", role="user", content="hello")
        self.store.append_message("lab", role="assistant", content="world")

        bundle = self.store.export_session("lab")
        imported = self.store.import_session(bundle)

        self.assertNotEqual(imported["id"], "")
        self.assertEqual(len(imported["messages"]), 2)
        self.assertIn("memory", imported)

    def test_transcript_includes_long_term_memory_for_long_sessions(self) -> None:
        for index in range(32):
            role = "user" if index % 2 == 0 else "assistant"
            self.store.append_message("long", role=role, content=f"message {index}")

        transcript = self.store.transcript("long")

        self.assertGreaterEqual(len(transcript), 2)
        self.assertEqual(transcript[0]["role"], "system")
        self.assertIn("长期记忆", transcript[0]["content"])
        self.assertLess(len(transcript), 33)
        session = self.store.load_session("long")
        self.assertTrue(session["memory"]["checkpoints"])
        self.assertTrue(session["memory"]["summaries"])


if __name__ == "__main__":
    unittest.main()
