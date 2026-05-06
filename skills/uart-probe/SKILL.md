---
name: uart-probe
description: CowAgent-style UART inventory skill for embedded Linux. Use when checking tty device presence and tty class exposure before running serial loopback or console tests.
---

# UART Probe

Use this skill to inventory serial-capable device nodes such as `/dev/ttyS*`, `/dev/ttyUSB*`, or `/dev/ttyAMA*`.

Absence should be reported as inventory data, not treated as a hard failure.
