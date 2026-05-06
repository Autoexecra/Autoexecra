---
name: ssh-helper
description: Helper-server SSH smoke skill for embedded Linux. Use when the board must verify a remote helper machine before running iperf, log capture, or off-board build/test actions.
---

# SSH Helper

Use this skill when a local embedded board needs to coordinate with an auxiliary Linux server over SSH.

Typical flow:

1. Verify the helper profile is enabled and reachable.
2. Check that the helper workspace exists or can be created.
3. Run the actual remote command with `executor=ssh` and `target_profile=helper_ssh`.
4. If the helper path fails, capture lightweight diagnostics before declaring the case failed.

When generating test steps, prefer a fast remote smoke check first, then attach the real helper workload.
