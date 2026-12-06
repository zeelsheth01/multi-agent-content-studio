"""Tests for all 7 extension agents and Streamlit UI AppTest smoke check."""

from __future__ import annotations

from studio.agents.extensions import (
    run_analytics_agent,
    run_brand_deal_agent,
    run_comment_agent,
    run_localization_agent,
    run_repurpose_agent,
    run_scheduler_agent,
    run_storyboard_agent,
)
from studio.config import StudioSettings
from studio.packs.profiles import get_sample_data_for_pack


def _demo_settings() -> StudioSettings:
    return StudioSettings(gemini_api_key="", demo_mode=True)


def test_all_seven_extension_agents() -> None:
    settings = _demo_settings()
    sample = get_sample_data_for_pack("creator")

    rep, _ = run_repurpose_agent(
        pack_id="creator",
        profile_id="aarav_ahmedabad",
        approved_title="Budget Phones Test",
        approved_body="68% of buyers care about battery [F1].",
        settings=settings,
    )
    assert len(rep.reel_scripts) == 5
    assert len(rep.story_captions) == 7

    loc, _ = run_localization_agent(
        pack_id="creator",
        profile_id="aarav_ahmedabad",
        approved_title="Budget Phones Test",
        approved_body="68% of buyers care about battery.",
        target_languages=["Hindi (Hinglish)", "Gujarati", "English"],
        settings=settings,
    )
    assert len(loc.variants) == 3
    assert all(v.fact_preservation_passed and v.srt_subtitles for v in loc.variants)

    bd, _ = run_brand_deal_agent(
        pack_id="creator",
        profile_id="aarav_ahmedabad",
        sponsor_email=sample["sponsor_email"],
        settings=settings,
    )
    assert bd.has_required_ad_disclosure is True
    assert len(bd.compliance_issues) >= 1  # Flags sponsor request to omit #ad

    an, _ = run_analytics_agent(
        pack_id="creator",
        profile_id="aarav_ahmedabad",
        metrics_payload=sample["analytics_data"],
        settings=settings,
    )
    assert len(an.planning_directives) >= 1

    sc, _ = run_scheduler_agent(
        pack_id="creator",
        profile_id="aarav_ahmedabad",
        approved_title="Budget Phones Test",
        analytics_summary=an.summary,
        settings=settings,
    )
    assert sc.sandbox_mode is True
    assert all(slot.status == "sandbox" for slot in sc.slots)

    cm, _ = run_comment_agent(
        pack_id="creator",
        profile_id="aarav_ahmedabad",
        comments_payload=sample["comments_json"],
        settings=settings,
    )
    assert cm.personal_attention_count >= 1

    sb, _ = run_storyboard_agent(
        pack_id="creator",
        profile_id="aarav_ahmedabad",
        approved_title="Budget Phones Test",
        approved_body="68% of buyers care about battery.",
        settings=settings,
    )
    assert len(sb.scenes) >= 2
    assert sb.voiceover_script


def test_streamlit_app_renders_cleanly(monkeypatch) -> None:
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    # Ensure UI smoke test runs offline in Demo mode even when GEMINI_API_KEY is set in .env
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("LLM_PROVIDER", "mock")

    app_path = Path(__file__).resolve().parent.parent / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()
    assert not at.exception
    rendered_html = "\n".join(m.value for m in at.markdown)
    assert "DEMO · mock outputs" in rendered_html
    assert "Your Team" in rendered_html
    assert "Live Trace" in rendered_html

    # Click "Launch Content Studio" button in Workspace and verify ideation renders
    launch_btns = [b for b in at.button if "Launch Content Studio" in b.label]
    assert len(launch_btns) == 1
    launch_btns[0].click().run()
    assert not at.exception
    assert any("Approve topic" in b.label for b in at.button)

    # Approve first topic and verify full run + live trace render
    approve_btns = [b for b in at.button if b.label == "Approve topic"]
    assert len(approve_btns) >= 1
    approve_btns[0].click().run()
    assert not at.exception
    rendered_after = "\n".join(m.value for m in at.markdown)
    assert "Round 1: 7/10 → Round 2: 9/10" in rendered_after
