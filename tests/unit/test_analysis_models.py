from analysis.models import (
    Run, Domain, Feature, Entrypoint, Section, Evidence,
    SectionStatus, EntrypointKind, TargetKind, Level,
)


def test_section_status_values():
    assert SectionStatus.PENDING.value == "pending"
    assert SectionStatus.IN_PROGRESS.value == "in_progress"
    assert SectionStatus.DONE.value == "done"
    assert SectionStatus.FAILED.value == "failed"
    assert SectionStatus.SKIPPED.value == "skipped"
    assert SectionStatus.INVALIDATED.value == "invalidated"


def test_entrypoint_kind_values():
    assert {k.value for k in EntrypointKind} == {
        "http_api", "batch_job", "scheduler",
        "message_consumer", "cli", "main",
    }


def test_target_kind_values():
    assert {k.value for k in TargetKind} == {
        "system", "domain", "feature", "entrypoint",
    }


def test_level_values():
    assert {l.value for l in Level} == {"L1", "L2", "L3", "L4"}


def test_section_dataclass_roundtrip():
    s = Section(
        id="sec_1", run_id="r1", level=Level.L4,
        target_kind=TargetKind.ENTRYPOINT, target_id="ep_1",
        section_code="L4-04-call-sequence",
        status=SectionStatus.PENDING,
        content_md=None, summary_md=None,
        model=None, tokens_in=None, tokens_out=None,
        error=None, created_at="2026-05-11T00:00:00",
        updated_at="2026-05-11T00:00:00",
    )
    assert s.level == Level.L4
    assert s.status == SectionStatus.PENDING
