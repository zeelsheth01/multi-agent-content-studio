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
    # Mock facts must never count as verified
    assert completed["fact_check_report"]["verification_mode"] == "mock_skipped"
    assert completed["fact_check_report"]["traceable_fact_ratio"] == 0.0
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


def test_writer_receives_previous_edited_draft_on_revision_round_two() -> None:
    """Ensure round-2 Writer prompt receives the Editor's previous draft + Reviewer feedback."""
    from studio.agents.core import editor_node, reviewer_node, writer_node
    from studio.schemas import DraftContent, FactCheckReport, ReviewerResult, ReviewerRubric, StudioState

    class FakeLLM:
        def __init__(self) -> None:
            self.writer_prompts: list[tuple[str, str]] = []
            self.writer_calls = 0

        def generate_structured(self, *, role: str, system_prompt: str, user_prompt: str, response_model, **_kwargs):
            if role == "writer":
                self.writer_calls += 1
                self.writer_prompts.append((system_prompt, user_prompt))
                if self.writer_calls == 1:
                    return (
                        DraftContent(
                            title="Round 1 Raw Title",
                            format_name="Script",
                            body="Round 1 draft body [F1].",
                            social_caption="Round 1 caption",
                            call_to_action="Round 1 CTA",
                            cited_fact_ids=["F1"],
                        ),
                        100,
                    )
                return (
                    DraftContent(
                        title="Edited Round 1 Title (Revised)",
                        format_name="Script",
                        body="Edited round 1 body with sharper CTA [F1].",
                        social_caption="Edited round 1 caption",
                        call_to_action="Comment your top pick!",
                        cited_fact_ids=["F1"],
                    ),
                    100,
                )
            if role == "editor":
                return (
                    FactCheckReport(
                        edited_title="Edited Round 1 Title",
                        edited_body="Polished round 1 body with verified fact [F1].",
                        edited_caption="Polished round 1 caption",
                        edited_cta="Polished weak CTA",
                        changes_made=["Tightened intro"],
                        verifications=[],
                        flagged_issues=[],
                        traceable_fact_ratio=1.0,
                    ),
                    100,
                )
            if role == "reviewer":
                return (
                    ReviewerResult(
                        score=6,
                        rubric=ReviewerRubric(accuracy=9, clarity=8, tone_match=7, originality=7, cta_strength=4),
                        issues=["CTA lacks urgency"],
                        instructions="Rewrite the CTA to ask viewers a specific question.",
                        compliance_passed=True,
                        compliance_warnings=[],
                        approved=False,
                    ),
                    100,
                )
            raise AssertionError(f"Unexpected role {role}")

    fake_llm = FakeLLM()
    state: StudioState = {
        "run_id": "test_rev",
        "brief": "Test brief",
        "pack_id": "creator",
        "profile_id": "aarav_ahmedabad",
        "revision_round": 0,
        "pass_threshold": 8,
        "tokens_used": 0,
        "score_history": [],
        "agent_logs": [],
        "research_notes": {"facts": [{"fact_id": "F1", "claim": "Fact 1"}], "rag_voice_snippets": []},
        "strategy_outline": {"title": "Test", "outline_sections": ["Intro"]},
    }

    # Round 1: Writer -> Editor -> Reviewer (scores 6 -> increments revision_round to 1)
    state.update(writer_node(state, fake_llm))  # type: ignore[arg-type]
    state.update(editor_node(state, fake_llm))  # type: ignore[arg-type]
    state.update(reviewer_node(state, fake_llm))  # type: ignore[arg-type]
    assert state["revision_round"] == 1

    # Round 2: Writer must see the Editor's previous draft + Reviewer's issues & instructions
    state.update(writer_node(state, fake_llm))  # type: ignore[arg-type]
    assert len(fake_llm.writer_prompts) == 2
    sys_r2, user_r2 = fake_llm.writer_prompts[1]
    assert "revising an existing edited draft" in sys_r2
    assert "Edited Round 1 Title" in user_r2
    assert "Polished round 1 body with verified fact [F1]." in user_r2
    assert "Polished round 1 caption" in user_r2
    assert "Polished weak CTA" in user_r2
    assert "CTA lacks urgency" in user_r2
    assert "Rewrite the CTA to ask viewers a specific question." in user_r2
