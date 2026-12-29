from pathlib import Path

root = Path(__file__).resolve().parents[1]
skill = root / "SKILL.md"
text = skill.read_text(encoding="utf-8")
assert text.startswith("---\n") and "\n---\n" in text
front, body = text.split("\n---\n", 1)
assert "name: quant-stock-selection" in front
assert "description:" in front and "Use when" in front
for heading in ("## Canonical references", "## Workflow", "## Stable interface", "## Output minimum"):
    assert heading in body, heading
for path in (
    root / "references/selection-contract.md",
    root / "references/shape-breakout-v1.md",
    root / "references/breakout-retest-v1.md",
    root / "references/ma20-pullback-continuation-v1.md",
    root / "references/sector-relative-strength-v1.md",
    root / "references/post-pulse-recovery-v1.md",
    root / "references/single-wave-acceleration-v1.md",
    root / "references/right-side-bull-alignment-v1.md",
    root / "scripts/kangxinuo_prebreak.py",
    root / "scripts/breakout_retest.py",
    root / "scripts/ma20_pullback_continuation.py",
    root / "scripts/sector_relative_strength.py",
    root / "scripts/build_sector_panel.py",
    root / "scripts/sync_concept_constituents.py",
    root / "scripts/single_wave_acceleration.py",
    root / "scripts/_duckdb_lock.py",
    root / "scripts/right_side_bull_alignment.py",
    root / "references/research-overlay.md",
    root / "references/verification.md",
):
    assert path.exists(), path
assert "technical_score" in body and "research_score" in body
print(f"ok: {root} ({len(text.splitlines())} SKILL lines)")
