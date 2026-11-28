# ego-browser fallback acceptance

Run the live acceptance from the skill root:

```bash
RUN_EGO_BROWSER_ACCEPTANCE=1 uv run pytest tests/test_ego_browser_acceptance.py -q -s
```

The test opens the public 铭海阅读 profile through the installed ego-browser CLI, collects currently rendered video links, verifies candidate videos with the discovered `douyin-parser`, then runs `monitor latest` with `fetch_mode=auto` and no Cookie in a temporary SQLite home. It asserts the target video `7710991668547259686` is present, results are marked `partial`, the successfully verified sample is persisted, and the latest-seen watermark is not advanced. It does not modify the user's configured monitor database.

This is a bounded acceptance: the sample is limited to five candidates and does not prove full profile pagination, complete extraction, or transcribing media. Ego results are intentionally partial because this capture does not scroll or detect end-of-list.
