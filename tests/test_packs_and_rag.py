"""Tests for the 5 modular Packs, brand profiles, and isolated RAG store."""

from __future__ import annotations

from studio.packs.profiles import ensure_seed_profiles, get_profile, list_profiles
from studio.packs.registry import PACKS, list_packs
from studio.rag.store import ProfileRAGStore


def test_all_five_packs_registered() -> None:
    packs = list_packs()
    assert len(packs) == 5
    assert set(PACKS.keys()) == {"creator", "small_business", "education", "real_estate", "agency"}
    for pack in packs:
        assert pack.onboarding_fields
        assert pack.default_outputs
        assert pack.sample_briefs


def test_seed_profiles_and_agency_isolation() -> None:
    ensure_seed_profiles()
    aarav = get_profile("aarav_ahmedabad")
    assert aarav.pack_id == "creator"
    assert "Gujarati" in aarav.languages
    assert aarav.rate_card["bundle_video_plus_reel_inr"] == 420000

    agency_profiles = list_profiles("agency")
    assert len(agency_profiles) >= 2
    ids = {p.profile_id for p in agency_profiles}
    assert {"pulse_agency_fintech", "pulse_agency_skincare"}.issubset(ids)


def test_rag_store_retrieval_and_isolation() -> None:
    ensure_seed_profiles()
    aarav_rag = ProfileRAGStore("aarav_ahmedabad")
    aarav_rag.rebuild_index()
    hits = aarav_rag.retrieve("battery drain Ahmedabad BGMI", top_k=2)
    assert len(hits) >= 1
    assert any("battery" in h["text"].lower() for h in hits)

    fintech_rag = ProfileRAGStore("pulse_agency_fintech")
    fintech_rag.rebuild_index()
    fintech_hits = fintech_rag.retrieve("GSTR-2B reconciliation", top_k=2)
    assert len(fintech_hits) >= 1
    assert all("aarav" not in h["source"].lower() for h in fintech_hits)
