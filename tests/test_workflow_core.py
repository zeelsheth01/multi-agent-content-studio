"""Tests for LangGraph core workflow, Reviewer self-correction loop, and human checkpoints."""

from __future__ import annotations

from pathlib import Path

from studio.config import StudioSettings
from studio.graph.workflow import run_core_ideation, run_core_production
from studio.metrics import load_audit_log, load_metrics, update_human_feedback
from studio.packs.profiles import list_profiles
from studio.packs.registry import list_packs


def _demo_settings() -> StudioSettings:
    return StudioSettings(gemini_api_key="", demo_mode=True, max_revision_rounds=3, review_pass_threshold=8)


def test_core_workflow_with_human_checkpoints_and_revision_loop() -> None:
    settings = _demo_settings()
    ideation = run_core_ideation(
        brief="Plan this week's content. Topic area: budget smartphones under Rs 20,000.",
        pack_id="creator",
        profile_id="aarav_ahmedabad",
        settings=settings,
        analytics_context=["Prioritize battery tests over unboxings"],
        require_human_checkpoints=True,
    )
    assert ideation["checkpoint_stage"] == "awaiting_topic_approval"
    assert len(ideation["manager_plan"]["ideation_options"]) >= 2

    chosen_id = ideation["manager_plan"]["ideation_options"][0]["idea_id"]
    completed = run_core_production(ideation, chosen_id, settings)

    # Verify Reviewer self-correction loop ran: Round 1 (7/10) -> rewrite -> Round 2 (9/10)
    assert completed["score_history"] == [7, 9]
    assert completed["reviewer_result"]["approved"] is True
    assert completed["fact_check_report"]["traceable_fact_ratio"] == 1.0
    assert completed["designer_output"]["fixed_style_prefix"]
    assert completed["checkpoint_stage"] == "awaiting_final_approval"

    pub = completed["publisher_output"]
    assert Path(pub["zip_path"]).exists()
    assert (Path(pub["export_dir"]) / "package.md").exists()
    assert (Path(pub["export_dir"]) / "wordpress.html").exists()

    assert update_human_feedback(completed["run_id"], rating=5, approved=True) is True
    metrics = load_metrics()
    assert any(m.run_id == completed["run_id"] and m.human_rating == 5 for m in metrics)
    assert len(load_audit_log()) >= 1


def test_autorun_across_all_five_packs() -> None:
    settings = _demo_settings()
    for pack in list_packs():
        profiles = list_profiles(pack.pack_id)
        out = run_core_ideation(
            brief=pack.sample_briefs[0],
            pack_id=pack.pack_id,
            profile_id=profiles[0].profile_id,
            settings=settings,
            require_human_checkpoints=False,
        )
        assert out["checkpoint_stage"] == "completed"
        assert out["reviewer_result"]["score"] >= 8
        assert out["publisher_output"]["ready_for_publish"] is True
