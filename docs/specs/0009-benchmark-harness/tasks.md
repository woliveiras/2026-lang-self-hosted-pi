# Tasks: 0009 — Benchmark Harness

- [x] T1: Create `benchmark/wrk_post.lua`
- [x] T2: Create `benchmark/benchmark.py` with CLI, server configs, CSV schema
- [x] T3: Test AC1 — `--runs 1 --warmup 0 --languages nodejs` produces 1-row CSV — passed
- [x] T4: Test AC2 — CSV has all 20 columns in correct order — passed
- [x] T5: Test AC3 — `rps_per_mb` equals `rps / ram_peak_mb` (0.0 when rps=0) — passed
- [x] T6: Test AC4 — `is_warmup=false` for all rows when `--warmup 0` — passed
- [x] T7: Test AC5 — exits non-zero if binary missing — passed
- [x] T8: Test AC6 — exits non-zero if server fails to start (ARM binary on macOS) — passed
- [x] T9: Test AC10 — no zombie processes after completion — passed

Note: AC7 (30 measured runs), AC8 (cpu_governor from /sys), AC9 (swap_mb=0) require the Raspberry Pi 5.
AC7-AC9 will be validated during actual benchmark collection on the Pi.
