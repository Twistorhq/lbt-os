# TW-1863 CI unmask (2026-12-13)
Prepared by Twistor Holdings LLC.

Pulled --log-failed for all 10 hyperdrive runs (PRs #20-25 Trades, #27-29 Social, #26 combined).
- Known-red in all 10: tests/test_map_overlay_router_tw1778.py::test_layers_endpoint_shape_and_ttl, assert 'stale' == 'live'. Sole backend failure in 9 of 10.
- New 1 (TW-1864): combined stack vitest 1/413, SocAccountPanels refused appeal; test fake id mismatch. Fixed on zeke/tw1864-appeals-test-fix, 12/12 locally.
- New 2 (TW-1865): PR #28 backend also 5x test_durable_turns TurnFenced lease expiry (lease_seconds=0.1 class, slow 71s suite). Flake/timing, ticketed separately.
Fix here: ingest at wall clock in the layers test (same fix PR #14 carries, CI green there). Local: 10 passed.
No merges/deploys; merge word founder's. PR #14 or this branch, one suffices.
