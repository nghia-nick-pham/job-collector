import sqlite3
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from jobcollector.models import Job
from jobcollector.scorer import JobScore
from jobcollector.store import Retention, open_store

JOB = Job("indeed", "Data Engineer", "Acme", "Toronto, ON", "https://x/1", "1")
NO_ID = replace(JOB, external_id=None, url="https://x/redirect")
TODAY = datetime.now(timezone.utc).date().isoformat()  # SQLite's CURRENT_TIMESTAMP is UTC


def add(path: Path, *jobs: Job, dry_run: bool = False) -> list[Job]:
    with open_store(path, dry_run=dry_run) as store:
        return store.add_new(jobs)


def test_same_id_is_new_once_within_and_across_runs(tmp_path: Path) -> None:
    db = tmp_path / "data" / "j.db"
    retitled = replace(JOB, title="Other title")
    assert add(db, JOB, retitled) == [JOB]
    assert add(db, JOB) == []


def test_two_ids_from_one_source_are_distinct(tmp_path: Path) -> None:
    other = replace(JOB, external_id="2")
    assert add(tmp_path / "j.db", JOB, other) == [JOB, other]


def test_cross_source_match_ignores_case_and_province(tmp_path: Path) -> None:
    other = Job("adzuna", "data  engineer", "ACME", "Toronto, Ontario", "https://y", "9")
    assert add(tmp_path / "j.db", JOB, other) == [JOB]


def test_different_city_or_punctuated_title_is_distinct(tmp_path: Path) -> None:
    jobs = [
        replace(JOB, source=f"s{i}", title=title, location=city)
        for i, (title, city) in enumerate(
            [("C Dev", "Toronto"), ("C++ Dev", "Toronto"), ("C Dev", "Ottawa")]
        )
    ]
    assert add(tmp_path / "j.db", *jobs) == jobs


def test_job_without_id_dedupes_on_content(tmp_path: Path) -> None:
    db = tmp_path / "j.db"
    assert add(db, NO_ID) == [NO_ID]
    assert add(db, replace(NO_ID, url="https://x/redirect2")) == []


def test_id_completes_earlier_job_without_one(tmp_path: Path) -> None:
    db = tmp_path / "j.db"
    second = replace(JOB, external_id="2")
    assert add(db, NO_ID) == [NO_ID]
    assert add(db, JOB) == []
    assert add(db, second) == [second]


def test_jobs_without_company_never_match_on_content(tmp_path: Path) -> None:
    a = replace(JOB, company="")
    b = replace(a, source="adzuna")
    assert add(tmp_path / "j.db", a, b) == [a, b]


def test_dry_run_sees_existing_jobs_but_writes_nothing(tmp_path: Path) -> None:
    db = tmp_path / "data" / "j.db"
    assert add(db, JOB, dry_run=True) == [JOB]
    assert not db.parent.exists()
    add(db, JOB)
    other = replace(JOB, external_id="2")
    assert add(db, JOB, other, dry_run=True) == [other]
    assert add(db, other) == [other]


def test_scores_are_cached_by_job_id_and_survive_reopening(tmp_path: Path) -> None:
    db = tmp_path / "j.db"
    second = replace(JOB, external_id="2")
    add(db, JOB, second)
    score = JobScore(job_id=1, score=80, stack_match=30, reasons=["é"], red_flags=[])
    with open_store(db) as store:
        assert [job.job_id for job in store.unscored()] == [2, 1]
        store.save_scores([score], "haiku")
    with open_store(db) as store:
        assert store.unscored() == [replace(second, job_id=2, posted=TODAY)]
        assert store.scores() == {1: score}


def test_score_survives_when_a_job_gains_an_id(tmp_path: Path) -> None:
    db = tmp_path / "j.db"
    add(db, NO_ID)
    with open_store(db) as store:
        store.save_scores(
            [JobScore(job_id=1, score=1, stack_match=1, reasons=[], red_flags=[])], "haiku"
        )
        assert store.add_new([JOB]) == []
        assert store.unscored() == []


def test_unemailed_returns_scored_jobs_until_marked(tmp_path: Path) -> None:
    db = tmp_path / "j.db"
    add(db, JOB, replace(JOB, external_id="2"))
    score = JobScore(job_id=1, score=80, stack_match=30, reasons=[], red_flags=[])
    with open_store(db) as store:
        store.save_scores([score], "haiku")
        assert store.unemailed() == [(replace(JOB, job_id=1, posted=TODAY), score)]
        store.mark_emailed([1])
        store.mark_emailed([1])
    with open_store(db) as store:
        assert store.unemailed() == []


def test_posted_date_is_kept_or_falls_back_to_first_seen(tmp_path: Path) -> None:
    db = tmp_path / "j.db"
    dated = replace(JOB, external_id="2", posted="2026-11-20")
    add(db, JOB, dated)
    with open_store(db) as store:
        assert [job.posted for job in store.unscored()] == ["2026-11-20", TODAY]


def test_old_database_gains_posted_column(tmp_path: Path) -> None:
    db = tmp_path / "j.db"
    old = sqlite3.connect(db)
    old.execute(
        "CREATE TABLE jobs (id INTEGER PRIMARY KEY, source TEXT NOT NULL, external_id TEXT,"
        " fingerprint TEXT, title TEXT NOT NULL, company TEXT NOT NULL,"
        " location TEXT NOT NULL, url TEXT NOT NULL, description TEXT NOT NULL,"
        " first_seen TEXT NOT NULL DEFAULT '2026-11-01 08:00:00', UNIQUE (source, external_id))"
    )
    old.execute(
        "INSERT INTO jobs (source, external_id, title, company, location, url, description)"
        " VALUES ('indeed', '1', 'T', 'C', 'L', 'u', '')"
    )
    old.commit()
    old.close()
    with open_store(db) as store:
        assert [job.posted for job in store.unscored()] == ["2026-11-01"]
    assert add(db, replace(JOB, external_id="2", posted="2026-11-30"))


def test_scored_jobs_returns_newest_scored_first(tmp_path: Path) -> None:
    db = tmp_path / "j.db"
    add(db, *(replace(JOB, external_id=str(i)) for i in range(1, 5)))
    scores = [
        JobScore(job_id=i, score=50, stack_match=10, reasons=[], red_flags=[]) for i in (1, 2, 3)
    ]
    with open_store(db) as store:
        store.save_scores(scores, "haiku")
        assert [job.job_id for job in store.scored_jobs(2)] == [3, 2]


def _age(db: Path, days: int) -> None:
    """Make every saved job look first seen `days` ago."""
    connection = sqlite3.connect(db)
    with connection:
        connection.execute("UPDATE jobs SET first_seen = datetime('now', ?)", (f"-{days} days",))
    connection.close()


def test_prune_deletes_old_jobs_with_their_scores_and_emailed_rows(tmp_path: Path) -> None:
    db = tmp_path / "j.db"
    add(db, JOB)
    with open_store(db) as store:
        job_id = store.unscored()[0].job_id
        assert job_id is not None
        score = JobScore(job_id=job_id, score=70, stack_match=3, reasons=[], red_flags=[])
        store.save_scores([score], "haiku")
        store.mark_emailed([job_id])
    _age(db, 181)
    recent = replace(JOB, external_id="2", title="Other")
    with open_store(db) as store:
        store.add_new([recent])
        assert store.prune(Retention(keep_days=180)) == 1
        assert [job.external_id for job in store.unscored()] == ["2"]
        assert store.scores() == {}
        assert store.unemailed() == []
    # Gone from dedupe too: seen again, it is new.
    assert add(db, JOB) == [JOB]


def test_prune_keeps_jobs_inside_the_window(tmp_path: Path) -> None:
    db = tmp_path / "j.db"
    add(db, JOB)
    _age(db, 179)
    with open_store(db) as store:
        assert store.prune(Retention(keep_days=180)) == 0
    assert add(db, JOB) == []


def test_retention_defaults_and_validates() -> None:
    assert Retention.from_config({}).keep_days == 180
    assert Retention.from_config({"retention": {"keep_days": 90}}).keep_days == 90
    for bad in (29, "180", 90.0):
        with pytest.raises(ValueError):
            Retention.from_config({"retention": {"keep_days": bad}})
