from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.schemas.evals import StageEvaluation
from app.schemas.job import JobStage, JobStatus
from app.schemas.request import CreatePodcastJob
from app.schemas.research import (
    CURRENT_RESEARCH_CONTRACT_VERSION,
    CURRENT_STAGE_CONTRACT_VERSION,
    CURRENT_TOPIC_UNDERSTANDING_VERSION,
    SourceDocument,
)
from app.schemas.script import ScriptDocument
from app.services.script.analysis import script_quality_snapshot


def test_pipeline_generates_fixture_episode(runtime):
    request = runtime.create_job_request(
        CreatePodcastJob(topic="How container shipping changed global trade", target_length_min=8)
    )
    manifest = runtime.run_job_sync(request)
    summary = runtime.repository.get_job_summary(request.job_id)
    assert summary is not None
    assert summary.status == JobStatus.SUCCEEDED
    assert Path(manifest.final_mp3_path).exists()
    assert not Path(manifest.final_wav_path).exists()
    assert manifest.final_wav_available is False
    assert manifest.final_audio_duration_seconds is not None
    assert Path(manifest.srt_path).exists()
    assert Path(manifest.argument_map_json_path).exists()
    assert Path(manifest.argument_map_md_path).exists()
    assert Path(manifest.topic_understanding_path).exists()
    assert manifest.app_build_id == runtime.runtime_fingerprint["app_build_id"]
    assert manifest.research_contract_version == CURRENT_RESEARCH_CONTRACT_VERSION
    assert manifest.topic_understanding_contract_version == CURRENT_TOPIC_UNDERSTANDING_VERSION
    assert manifest.stage_contract_version == CURRENT_STAGE_CONTRACT_VERSION
    assert Path(manifest.research_dossier_path).exists()
    assert Path(manifest.coverage_report_path).exists()
    assert Path(manifest.evidence_graph_path).exists()
    assert Path(manifest.source_clusters_path).exists()
    assert Path(manifest.source_fetch_log_path).exists()
    sources = runtime.repository.get_sources(request.job_id)
    assert len(sources) >= 11
    assert len({source.source_family for source in sources}) >= 4
    assert len({source.domain for source in sources if source.domain}) >= 4
    script = ScriptDocument.model_validate_json(
        Path(manifest.script_json_path).read_text(encoding="utf-8")
    )
    assert 8 <= len(script.turns) <= 18
    quality = script_quality_snapshot(script)
    assert quality["repeated_turn_count"] == 0
    assert quality["unique_turn_ratio"] >= 0.95
    assert quality["generic_filler_turns"] == 0
    assert quality["generic_analogy_turns"] == 0
    assert quality["debate_turn_count"] >= 4
    assert quality["counterargument_present"] is True
    assert quality["host_role_alignment_ok"] is True
    assert quality["reasoning_chain_score"] >= 0.75
    assert {turn.speaker for turn in script.turns} == {"host_a", "host_b"}
    segments = runtime.repository.get_audio_segments(request.job_id)
    assert {segment.voice_id for segment in segments} == {"fixture_host_a", "fixture_host_b"}
    diagnostics_path = Path(manifest.stage_diagnostics_path)
    assert diagnostics_path.exists()
    diagnostics = json.loads(diagnostics_path.read_text(encoding="utf-8"))
    assert any(stage["stage"] == "request_intake" for stage in diagnostics["stages"])
    assert any(stage["stage"] == "topic_understanding" for stage in diagnostics["stages"])
    duration = runtime.pipeline.dependencies.stitcher.probe_duration(Path(manifest.final_mp3_path))
    assert duration <= 600


def test_pipeline_builds_rich_fixture_research_for_recent_topic(runtime):
    request = runtime.create_job_request(
        CreatePodcastJob(topic="OpenAI GPT-5.4 release in March 2026", target_length_min=8)
    )

    manifest = runtime.run_job_sync(request)

    summary = runtime.repository.get_job_summary(request.job_id)
    assert summary is not None
    assert summary.status == JobStatus.SUCCEEDED
    dossier = Path(manifest.research_dossier_path).read_text(encoding="utf-8")
    coverage = json.loads(Path(manifest.coverage_report_path).read_text(encoding="utf-8"))
    assert "claim_cards" in dossier
    assert "contradictions" in dossier
    assert coverage["recent_source_count"] >= 4
    assert coverage["coverage_passed"] is True
    sources = runtime.repository.get_sources(request.job_id)
    assert len(sources) >= 12
    assert len({source.source_family for source in sources}) >= 4
    assert (
        sum(
            1
            for source in sources
            if not source.is_social and source.reliability_tier in {"A", "B"}
        )
        >= 4
    )
    assert sum(1 for source in sources if source.freshness_score >= 0.7) >= 4


def test_pipeline_builds_rich_fixture_research_for_breaking_topic(runtime):
    request = runtime.create_job_request(
        CreatePodcastJob(topic="The Atlantic ceasefire talks in March 2026", target_length_min=8)
    )

    manifest = runtime.run_job_sync(request)

    summary = runtime.repository.get_job_summary(request.job_id)
    assert summary is not None
    assert summary.status == JobStatus.SUCCEEDED
    assert Path(manifest.research_dossier_path).exists()
    assert Path(manifest.coverage_report_path).exists()
    coverage = json.loads(Path(manifest.coverage_report_path).read_text(encoding="utf-8"))
    assert coverage["coverage_passed"] is True
    sources = runtime.repository.get_sources(request.job_id)
    assert len(sources) >= 10
    assert len({source.source_family for source in sources}) >= 4
    assert sum(1 for source in sources if source.freshness_score >= 0.7) >= 3
    assert any(source.is_primary for source in sources)


def test_pipeline_handles_insufficient_fixture_topic(runtime):
    request = runtime.create_job_request(
        CreatePodcastJob(
            topic=(
                "The secret history of warehouse label color codes in one small industrial district"
            ),
            target_length_min=8,
        )
    )
    manifest = runtime.run_job_sync(request)
    summary = runtime.repository.get_job_summary(request.job_id)
    assert summary is not None
    assert summary.status == JobStatus.INSUFFICIENT_SOURCES
    assert Path(manifest.request_path).exists()
    assert Path(manifest.research_plan_path).exists()
    coverage_path = Path(manifest.coverage_report_path)
    if coverage_path.exists():
        coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
        assert coverage["coverage_passed"] is False
    assert not Path(manifest.final_mp3_path).exists()


def test_pipeline_proceeds_when_safety_scrub_only_flags_missing_counter_position(
    runtime,
    monkeypatch,
):
    original = runtime.pipeline.dependencies.verifier.verify_with_diagnostic

    def wrapped_verify(*args, **kwargs):  # noqa: ANN002, ANN003
        verified, diagnostic, integrity = original(*args, **kwargs)
        coverage = verified.coverage_report
        assert coverage is not None
        advisory_shortfalls = list(
            dict.fromkeys([*coverage.advisory_shortfalls, "critical_viewpoints"])
        )
        updated_coverage = coverage.model_copy(
            update={
                "blocking_shortfalls": [],
                "coverage_passed": True,
                "proceed_with_warnings": True,
                "insufficiency_reason": None,
                "advisory_shortfalls": advisory_shortfalls,
                "advisory_summary": (
                    "Proceeding with warnings: counter-position material is thin, "
                    "so the outline will compose tension from tradeoffs and unresolved "
                    "disagreements."
                ),
            }
        )
        updated_dossier = (
            verified.dossier.model_copy(update={"coverage_report": updated_coverage})
            if verified.dossier is not None
            else None
        )
        return (
            verified.model_copy(
                update={
                    "coverage_report": updated_coverage,
                    "dossier": updated_dossier,
                    "insufficiency_reason": None,
                }
            ),
            diagnostic,
            integrity,
        )

    monkeypatch.setattr(
        runtime.pipeline.dependencies.verifier,
        "verify_with_diagnostic",
        wrapped_verify,
    )

    request = runtime.create_job_request(
        CreatePodcastJob(topic="How container shipping changed global trade", target_length_min=8)
    )
    manifest = runtime.run_job_sync(request)

    summary = runtime.repository.get_job_summary(request.job_id)
    assert summary is not None
    assert summary.status == JobStatus.SUCCEEDED
    coverage = json.loads(Path(manifest.coverage_report_path).read_text(encoding="utf-8"))
    assert coverage["coverage_passed"] is True
    assert coverage["proceed_with_warnings"] is True
    assert "critical_viewpoints" in coverage["advisory_shortfalls"]


def test_pipeline_allows_relevant_single_family_bmw_research_with_warning(
    runtime,
    monkeypatch,
    tmp_path,
):
    request = runtime.create_job_request(
        CreatePodcastJob(
            topic=(
                "Is BMW's EV ix3 - the latest electric car by BMW the most sophisticated "
                "BMW Car ever made? Is it better than BMW petrol cars?"
            ),
            target_length_min=8,
        )
    )

    def fake_execute(request, plan, paths):  # noqa: ANN001
        del request, plan, paths
        return [
            _bmw_source(
                tmp_path,
                source_id=f"src_web_{index:02d}",
                title=f"BMW iX3 vs BMW petrol cars review {index}",
                text=(
                    "BMW's EV iX3 is compared directly with BMW Car petrol models on ride "
                    "quality, software, range, cabin refinement, charging, and whether the EV "
                    "still feels like a true BMW. The comparison argues the iX3 is better than "
                    "some petrol cars for daily sophistication, while critics say petrol BMW "
                    "cars still win on emotional feedback and long-distance ease."
                ),
                stance="supportive" if index % 2 == 0 else "critical",
                content_type="mixed",
            )
            for index in range(10)
        ]

    monkeypatch.setattr(runtime.pipeline.dependencies.research_executor, "execute", fake_execute)
    monkeypatch.setattr(
        runtime.pipeline.dependencies.evaluator,
        "evaluate_script",
        lambda script, verified: StageEvaluation(
            pass_=True,
            score=100,
            weak_claims=[],
            retry_queries=[],
            missing_subtopics=[],
            notes="Script quality forced to pass for safety-gate regression coverage.",
        ),
    )

    manifest = runtime.run_job_sync(request)

    summary = runtime.repository.get_job_summary(request.job_id)
    assert summary is not None
    assert summary.status == JobStatus.SUCCEEDED
    coverage = json.loads(Path(manifest.coverage_report_path).read_text(encoding="utf-8"))
    assert coverage["coverage_passed"] is True
    assert coverage["proceed_with_warnings"] is True
    assert "source_families" in coverage["advisory_shortfalls"]
    assert "off_topic_corpus" not in coverage["blocking_shortfalls"]
    assert (
        "not gather enough different source families"
        not in (coverage["advisory_summary"] or "").lower()
    )
    assert Path(manifest.final_mp3_path).exists()


def test_pipeline_reports_named_side_gap_truthfully_for_bmw_context_only_sources(
    runtime,
    monkeypatch,
    tmp_path,
):
    request = runtime.create_job_request(
        CreatePodcastJob(
            topic=(
                "Is BMW's EV ix3 the latest electric car by BMW the most sophisticated "
                "BMW Car ever made? Is it better than BMW petrol cars?"
            ),
            target_length_min=8,
        )
    )

    def fake_execute(request, plan, paths):  # noqa: ANN001
        del request, plan, paths
        return [
            _bmw_source(
                tmp_path,
                source_id=f"src_web_{index:02d}",
                title=title,
                text=text,
                stance="neutral",
                content_type="analysis",
            )
            for index, (title, text) in enumerate(
                [
                    (
                        "2026 BMW M4 CS review",
                        "The BMW M4 CS sharpens BMW's performance image with a stiffer chassis.",
                    ),
                    (
                        "BMW India sales hit a new high",
                        "BMW posted strong sales across several models in India.",
                    ),
                    (
                        "Why the BMW X5 still feels like a proper BMW",
                        "The BMW X5 blends practicality and performance in familiar BMW fashion.",
                    ),
                    (
                        "BMW M240i review",
                        "The M240i still captures the compact petrol BMW formula well.",
                    ),
                ]
            )
        ]

    monkeypatch.setattr(runtime.pipeline.dependencies.research_executor, "execute", fake_execute)

    manifest = runtime.run_job_sync(request)

    summary = runtime.repository.get_job_summary(request.job_id)
    assert summary is not None
    assert summary.status == JobStatus.INSUFFICIENT_SOURCES
    coverage = json.loads(Path(manifest.coverage_report_path).read_text(encoding="utf-8"))
    assert coverage["failure_category"] == "named_side_coverage_missing"
    assert coverage["named_side_source_count_a"] == 0
    assert "safe enough to narrate as fact" not in (coverage["insufficiency_reason"] or "").lower()
    assert "named topic sides" in (coverage["insufficiency_reason"] or "").lower()


def test_pipeline_fails_closed_for_off_topic_brand_sources(runtime, tmp_path):
    request = runtime.create_job_request(
        CreatePodcastJob(
            topic="Why did Audi lose its sheen in the luxury car market?",
            target_length_min=8,
        )
    )

    def fake_execute(request, plan, paths):  # noqa: ANN001
        del request, plan, paths
        audi_path = tmp_path / "audi.txt"
        audi_path.write_text(
            "Audi lost pricing power because rivals improved EV software, interiors, "
            "and perceived value faster.",
            encoding="utf-8",
        )
        movie_path = tmp_path / "movie.txt"
        movie_path.write_text(
            "The movie Amadeus is framed as a story that an old Antonio Salieri tells to a priest.",
            encoding="utf-8",
        )
        return [
            SourceDocument(
                source_id="src_wiki_01",
                platform="wikipedia",
                url="https://en.wikipedia.org/wiki/Amadeus_(film)",
                title="Amadeus (film)",
                source_kind="article",
                content_hash="wiki1",
                text_path=str(movie_path),
                summary=(
                    "The movie Amadeus is framed as a story that an old Antonio "
                    "Salieri tells to a priest."
                ),
                quality_score=0.84,
                cleaned_text=movie_path.read_text(encoding="utf-8"),
            ),
            SourceDocument(
                source_id="src_yt_01",
                platform="youtube",
                url="https://youtube.com/watch?v=audi1",
                title="Why Audi lost its premium edge",
                source_kind="video",
                content_hash="yt1",
                text_path=str(audi_path),
                summary=(
                    "Audi lost pricing power because rivals improved EV software, "
                    "interiors, and perceived value faster."
                ),
                quality_score=0.78,
                cleaned_text=audi_path.read_text(encoding="utf-8"),
                transcript_quality="manual_en",
                transcript_segments=[
                    "Audi lost pricing power because rivals improved EV software, "
                    "interiors, and perceived value faster."
                ],
            ),
        ]

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(runtime.pipeline.dependencies.research_executor, "execute", fake_execute)
    try:
        manifest = runtime.run_job_sync(request)
    finally:
        monkeypatch.undo()
    summary = runtime.repository.get_job_summary(request.job_id)
    assert summary is not None
    assert summary.status == JobStatus.INSUFFICIENT_SOURCES
    assert summary.current_stage == JobStage.EVIDENCE_VERIFICATION
    assert summary.error_message is not None
    assert (
        "not yet safe enough to narrate as fact" in summary.error_message.lower()
        or "accepted source coverage is below target" in summary.error_message.lower()
    )
    assert Path(manifest.research_quality_path).exists()
    assert not Path(manifest.final_mp3_path).exists()


def test_pipeline_preserves_script_evaluation_as_failed_stage(runtime, monkeypatch):
    request = runtime.create_job_request(
        CreatePodcastJob(topic="How container shipping changed global trade", target_length_min=8)
    )

    def fail_script_evaluation(script, verified):  # noqa: ANN001
        del script, verified
        return StageEvaluation(
            pass_=False,
            score=20,
            weak_claims=["The reasoning chain is incomplete or too soft."],
            retry_queries=[],
            missing_subtopics=[],
            notes="Script needs revision.",
        )

    monkeypatch.setattr(
        runtime.pipeline.dependencies.evaluator,
        "evaluate_script",
        fail_script_evaluation,
    )

    with pytest.raises(RuntimeError, match="Script evaluation failed after retries."):
        runtime.run_job_sync(request)

    summary = runtime.repository.get_job_summary(request.job_id)
    assert summary is not None
    assert summary.status == JobStatus.FAILED
    assert summary.current_stage == JobStage.SCRIPT_EVALUATION
    assert summary.metadata["failed_stage"] == JobStage.SCRIPT_EVALUATION.value
    assert summary.metadata["failure_origin"] == "pipeline_exception"


def test_pipeline_allows_balanced_comparison_topic(runtime, monkeypatch, tmp_path):
    request = runtime.create_job_request(
        CreatePodcastJob(
            topic="Who is more famous and a bigger star, Henry Cavill or Chris Hemsworth?",
            target_length_min=8,
        )
    )

    def fake_execute(request, plan, paths):  # noqa: ANN001
        del request, plan, paths
        return [
            _comparison_source(
                tmp_path,
                "src_wiki_01",
                "wikipedia",
                "Henry Cavill",
                (
                    "Henry Cavill is an English actor whose visibility surged through Superman, "
                    "The Witcher, and broad interview-driven fandom."
                ),
            ),
            _comparison_source(
                tmp_path,
                "src_wiki_02",
                "wikipedia",
                "Chris Hemsworth",
                (
                    "Chris Hemsworth is an Australian actor whose fame grew through Thor, "
                    "the Avengers franchise, and sustained blockbuster visibility."
                ),
            ),
            _comparison_source(
                tmp_path,
                "src_yt_01",
                "youtube",
                "Henry Cavill career and franchise analysis",
                (
                    "Henry Cavill became globally visible through Superman and The "
                    "Witcher, but his biggest debate is whether recognition "
                    "translated into wider hit ownership."
                ),
                transcript_segments=[
                    (
                        "Henry Cavill became globally visible through Superman and The "
                        "Witcher, but the harder question is whether that recognition "
                        "translated into broader hit ownership."
                    )
                ],
            ),
            _comparison_source(
                tmp_path,
                "src_yt_02",
                "youtube",
                "Chris Hemsworth franchise reach and box office analysis",
                (
                    "Chris Hemsworth benefited from Thor and the Avengers, giving him "
                    "repeat exposure inside a larger franchise machine and wider "
                    "mainstream reach."
                ),
                transcript_segments=[
                    (
                        "Chris Hemsworth benefited from Thor and the Avengers, giving him "
                        "repeat exposure inside a larger franchise machine and wider "
                        "mainstream reach."
                    )
                ],
            ),
            _comparison_source(
                tmp_path,
                "src_yt_03",
                "youtube",
                "Henry Cavill vs Chris Hemsworth who is the bigger star",
                (
                    "The comparison turns on franchise scale, box office leverage, and whether "
                    "recognition outside fandom favors Hemsworth or Cavill."
                ),
                transcript_segments=[
                    (
                        "The comparison turns on franchise scale, box office leverage, and whether "
                        "recognition outside fandom favors Hemsworth or Cavill."
                    )
                ],
            ),
            _comparison_source(
                tmp_path,
                "src_yt_04",
                "youtube",
                "Cavill and Hemsworth mainstream recognition compared",
                (
                    "Cavill may inspire sharper loyalty, but Hemsworth may have the "
                    "broader mainstream exposure because Marvel kept putting him in "
                    "front of larger global audiences."
                ),
                transcript_segments=[
                    (
                        "Cavill may inspire sharper loyalty, but Hemsworth may have the "
                        "broader mainstream exposure because Marvel kept putting him in "
                        "front of larger global audiences."
                    )
                ],
            ),
        ]

    monkeypatch.setattr(runtime.pipeline.dependencies.research_executor, "execute", fake_execute)

    manifest = runtime.run_job_sync(request)

    summary = runtime.repository.get_job_summary(request.job_id)
    assert summary is not None
    assert summary.status == JobStatus.SUCCEEDED
    assert Path(manifest.final_mp3_path).exists()
    research_quality = Path(manifest.research_quality_path).read_text(encoding="utf-8")
    assert "comparison" in research_quality
    assert "Henry Cavill" in research_quality
    assert "Chris Hemsworth" in research_quality


def test_pipeline_fails_closed_for_one_sided_comparison_coverage(runtime, monkeypatch, tmp_path):
    request = runtime.create_job_request(
        CreatePodcastJob(
            topic="Who is more famous and a bigger star, Henry Cavill or Chris Hemsworth?",
            target_length_min=8,
        )
    )

    def fake_execute(request, plan, paths):  # noqa: ANN001
        del request, plan, paths
        return [
            _comparison_source(
                tmp_path,
                "src_wiki_01",
                "wikipedia",
                "Henry Cavill",
                "Henry Cavill is an English actor with major franchise visibility.",
            ),
            _comparison_source(
                tmp_path,
                "src_wiki_02",
                "wikipedia",
                "Chris Hemsworth",
                "Chris Hemsworth is an Australian actor with major franchise visibility.",
            ),
            _comparison_source(
                tmp_path,
                "src_yt_01",
                "youtube",
                "Henry Cavill fandom compilation",
                (
                    "Henry Cavill dominates this one-sided video corpus with no real "
                    "Chris Hemsworth comparison."
                ),
                transcript_segments=[
                    (
                        "Henry Cavill dominates this one-sided video corpus with no real "
                        "Chris Hemsworth comparison."
                    )
                ],
            ),
            _comparison_source(
                tmp_path,
                "src_yt_02",
                "youtube",
                "Henry Cavill franchise discussion",
                "Another Henry Cavill only analysis that does not really cover Chris Hemsworth.",
                transcript_segments=[
                    "Another Henry Cavill only analysis that does not really cover Chris Hemsworth."
                ],
            ),
        ]

    monkeypatch.setattr(runtime.pipeline.dependencies.research_executor, "execute", fake_execute)

    manifest = runtime.run_job_sync(request)

    summary = runtime.repository.get_job_summary(request.job_id)
    assert summary is not None
    assert summary.status == JobStatus.INSUFFICIENT_SOURCES
    assert summary.current_stage == JobStage.EVIDENCE_VERIFICATION
    assert summary.error_message is not None
    assert (
        "one-sided" in summary.error_message.lower()
        or "much more strongly" in summary.error_message.lower()
        or "direct comparison coverage" in summary.error_message.lower()
    )
    assert Path(manifest.research_quality_path).exists()


def _comparison_source(
    tmp_path: Path,
    source_id: str,
    platform: str,
    title: str,
    text: str,
    transcript_segments: list[str] | None = None,
) -> SourceDocument:
    path = tmp_path / f"{source_id}.txt"
    path.write_text(text, encoding="utf-8")
    return SourceDocument(
        source_id=source_id,
        platform=platform,  # type: ignore[arg-type]
        url=f"https://example.com/{source_id}",
        title=title,
        source_kind="video" if platform == "youtube" else "article",
        content_hash=source_id,
        text_path=str(path),
        summary=text,
        quality_score=0.82,
        cleaned_text=text,
        transcript_quality="manual_en" if transcript_segments else None,
        transcript_segments=transcript_segments or [],
    )


def _bmw_source(
    tmp_path: Path,
    *,
    source_id: str,
    title: str,
    text: str,
    stance: str,
    content_type: str,
) -> SourceDocument:
    path = tmp_path / f"{source_id}.txt"
    path.write_text(text, encoding="utf-8")
    return SourceDocument(
        source_id=source_id,
        platform="web",
        url=f"https://bmw-news.example.com/{source_id}",
        title=title,
        source_kind="article",
        content_hash=source_id,
        text_path=str(path),
        summary=text,
        quality_score=0.86,
        cleaned_text=text,
        source_family="news",
        reliability_tier="B",
        domain=f"{source_id}.bmw-news.example.com",
        canonical_url=f"https://bmw-news.example.com/{source_id}",
        freshness_score=0.85,
        published_at=datetime.now(UTC),
        stance=stance,
        content_type=content_type,  # type: ignore[arg-type]
        speaker_name="Auto reviewer",
        attribution_text="An auto reviewer argues",
    )
