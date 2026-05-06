---
name: gpio-probe
description: CowAgent-style GPIO inventory skill for embedded Linux. Use when validating whether /sys/class/gpio or gpiochip interfaces are present, even on boards without exported GPIO lines.
---

# GPIO Probe

Use this skill to perform presence-oriented GPIO inspection that does not assume a specific board or line numbering scheme.

Guidelines:

1. Report whether `/sys/class/gpio` exists.
2. Count visible `gpiochip*` entries when present.
3. Treat absence as a capability report, not an automatic failure.
