---
name: remote-iperf
description: CowAgent-style helper-server iperf skill. Use when an embedded board should SSH to an auxiliary server, validate iperf availability there, and then prepare concrete local/remote throughput test steps.
metadata: {"cow":{"requires":{"bins":["ssh"],"config":["targets.entries.helper_ssh"]}}}
---

# Remote Iperf

This skill describes how to turn a helper server into an external traffic endpoint for embedded board network validation.

Use it when:

1. The board itself is the client and a remote Linux helper acts as the server.
2. You need a fast pre-check before running a real `iperf3 -c ...` session.
3. The final test-step JSON should separate helper-side SSH commands from board-local commands.

Generation guidance:

1. Start with one remote smoke step using `executor=ssh` and `target_profile=helper_ssh`.
2. Verify `iperf3` or `iperf` exists on the helper host.
3. Keep the final JSON explicit about which steps run locally and which steps run on the helper server.
4. Add failure diagnostics that read `/proc/net/dev`, `ip addr`, or helper-side process state.
