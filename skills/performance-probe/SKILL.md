---
name: performance-probe
description: CowAgent-style performance smoke skill. Use when embedded Linux tests should measure lightweight CPU or filesystem throughput without external benchmarking packages.
---

# Performance Probe

Use this skill when you need low-dependency performance smoke checks that are safe on a generic embedded Linux host.

Focus points:

1. Prefer short CPU-bound hashing or repeated file-write loops.
2. Report elapsed milliseconds instead of pretending to provide full benchmarking.
3. Avoid large disk writes or long-running stress processes by default.
