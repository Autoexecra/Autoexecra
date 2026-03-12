# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 autoexecra contributors
# Licensed under the Apache License, Version 2.0.

import unittest

from autoexecra.board_info import append_board_info_to_system_prompt, collect_board_info


class BoardInfoTests(unittest.TestCase):
    def test_collect_board_info_has_hostname(self) -> None:
        info = collect_board_info()
        self.assertIn("hostname", info)
        self.assertTrue(info["hostname"])

    def test_append_board_info(self) -> None:
        config = {"app": {"append_board_info": True}}
        result = append_board_info_to_system_prompt("base prompt", config)
        self.assertIn("base prompt", result)
        self.assertIn("Board runtime information", result)


if __name__ == "__main__":
    unittest.main()
