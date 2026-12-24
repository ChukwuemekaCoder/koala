"""Tests for db/import_catalog.py.

Phase one (validation) tests are pure Python. Write-phase and rollback tests
need a throwaway Postgres: set KOALA_IMPORT_TEST_PG_URL to an admin URL for a
disposable server (e.g. postgresql://postgres:test@localhost:55432/postgres).
Each test creates its own scratch database there. They skip when it is unset,
so CI (no Postgres) stays green. Never point it at Supabase.
"""
import asyncio
import importlib.util
import os
import shutil
import sys
import uuid
from datetime import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "db" / "fixtures"

_spec = importlib.util.spec_from_file_location("import_catalog", ROOT / "db" / "import_catalog.py")
ic = importlib.util.module_from_spec(_spec)
sys.modules["import_catalog"] = ic
_spec.loader.exec_module(ic)


@pytest.fixture
def csv_dir(tmp_path):
    d = tmp_path / "csv"
    shutil.copytree(FIXTURES, d)
    return d


def append(d, name, line):
    with open(d / name, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def replace(d, name, old, new):
    p = d / name
    text = p.read_text()
    assert old in text
    p.write_text(text.replace(old, new, 1))


def problems(d):
    return ic.validate(d)[1]


def assert_one_problem(d, *fragments):
    errs = problems(d)
    assert len(errs) == 1, errs
    for f in fragments:
        assert f in errs[0], errs[0]


# ---------- phase one: happy path ----------

def test_fixtures_validate_clean(csv_dir):
    plan, errs = ic.validate(csv_dir)
    assert errs == []
    assert len(plan.courses) == 8 and len(plan.programs) == 3
    assert plan.programs["Mathematics"]["required_by"] == "Computer Science"


def test_multi_meeting_section_collapses_to_one_section(csv_dir):
    plan, _ = ic.validate(csv_dir)
    meetings = plan.sections[("CSC255", "Fall 2026", "01")]
    assert meetings == [("MWF", time(8, 40), time(9, 35)), ("T", time(10, 40), time(11, 55))]
    assert len(plan.sections[("CSC255", "Fall 2026", "02")]) == 1


def test_prerequisite_fan_in_present(csv_dir):
    plan, _ = ic.validate(csv_dir)
    assert {p for c, p in plan.prerequisites if c == "CSC255"} == {"CSC151", "MAT121"}


# ---------- days ----------

@pytest.mark.parametrize("raw,expected", [
    ("MWF", "MWF"), ("WMF", "MWF"), ("RT", "TR"), ("US", "SU"), ("M", "M"),
])
def test_days_normalised(raw, expected):
    assert ic.normalise_days(raw) == expected


@pytest.mark.parametrize("raw", ["", "mwf", "M W F", " MWF", "MWF ", "MXF", "TH", "MM", "MWFM"])
def test_days_rejected(raw):
    with pytest.raises(ValueError):
        ic.normalise_days(raw)


def test_bad_day_letters_reported_with_row(csv_dir):
    replace(csv_dir, "sections.csv", "CSC150,Fall 2026,01,MWF", "CSC150,Fall 2026,01,MXF")
    assert_one_problem(csv_dir, "sections.csv line 2", "invalid characters", "X")


# ---------- times, terms ----------

def test_bad_time_range(csv_dir):
    replace(csv_dir, "sections.csv", "09:00,09:50\nCSC255", "10:00,09:50\nCSC255")
    assert_one_problem(csv_dir, "sections.csv line 2", "must be after")


def test_equal_times_rejected(csv_dir):
    replace(csv_dir, "sections.csv", "09:00,09:50\nCSC255", "09:00,09:00\nCSC255")
    assert_one_problem(csv_dir, "must be after")


@pytest.mark.parametrize("bad", ["9:00", "09:00:00", "24:00", "09:60", "9am", ""])
def test_bad_time_format(csv_dir, bad):
    replace(csv_dir, "sections.csv", "CSC150,Fall 2026,01,MWF,09:00", f"CSC150,Fall 2026,01,MWF,{bad}")
    assert_one_problem(csv_dir, "start_time", "HH:MM")


@pytest.mark.parametrize("bad", ["Fall2026", "fall 2026", "Fall 26", "2026 Fall", "Autumn 2026", ""])
def test_bad_term_format(csv_dir, bad):
    replace(csv_dir, "sections.csv", "CSC150,Fall 2026", f"CSC150,{bad}")
    assert_one_problem(csv_dir, "term")


def test_empty_section_label(csv_dir):
    replace(csv_dir, "sections.csv", "CSC150,Fall 2026,01", "CSC150,Fall 2026,")
    assert_one_problem(csv_dir, "section_label is empty")


def test_duplicate_meeting_rows(csv_dir):
    append(csv_dir, "sections.csv", "CSC150,Fall 2026,01,MWF,09:00,09:50")
    assert_one_problem(csv_dir, "duplicate meeting")


# ---------- enums ----------

def test_unknown_frequency(csv_dir):
    replace(csv_dir, "courses.csv", "every_semester,Computer Science\nCSC151", "weekly,Computer Science\nCSC151")
    assert_one_problem(csv_dir, "courses.csv line 2", "offering_frequency", "weekly")


def test_unknown_category(csv_dir):
    append(csv_dir, "degree_requirements.csv", "Studio Art,ART100,core")
    assert_one_problem(csv_dir, "degree_requirements.csv", "unknown category 'core'")


def test_unknown_program_type(csv_dir):
    append(csv_dir, "programs.csv", "Pre-Law,certificate,Law,")
    assert_one_problem(csv_dir, "unknown type")


@pytest.mark.parametrize("bad", ["0", "7", "three", "3.5", ""])
def test_bad_credit_hours(csv_dir, bad):
    append(csv_dir, "courses.csv", f"XXX1,Bad,{bad},annual,Art")
    assert_one_problem(csv_dir, "credit_hours")


# ---------- references ----------

def test_unmatched_course_in_requirements(csv_dir):
    append(csv_dir, "degree_requirements.csv", "Studio Art,NOPE999,minor")
    assert_one_problem(csv_dir, "degree_requirements.csv", "NOPE999")


def test_unmatched_program_in_requirements(csv_dir):
    append(csv_dir, "degree_requirements.csv", "No Such Program,ART100,minor")
    assert_one_problem(csv_dir, "No Such Program")


def test_unmatched_prerequisite(csv_dir):
    append(csv_dir, "prerequisites.csv", "CSC300,NOPE999")
    assert_one_problem(csv_dir, "prerequisites.csv", "NOPE999")


def test_unmatched_section_course(csv_dir):
    append(csv_dir, "sections.csv", "NOPE999,Fall 2026,01,MWF,09:00,09:50")
    assert_one_problem(csv_dir, "sections.csv", "NOPE999")


def test_unmatched_required_by(csv_dir):
    append(csv_dir, "programs.csv", "Chemistry,minor,Chem,Biology")
    assert_one_problem(csv_dir, "programs.csv", "'Biology'")


def test_fuzzy_match_not_attempted(csv_dir):
    append(csv_dir, "prerequisites.csv", "CSC300,csc150")
    assert_one_problem(csv_dir, "csc150")


# ---------- self reference ----------

def test_self_prerequisite(csv_dir):
    append(csv_dir, "prerequisites.csv", "CSC300,CSC300")
    assert_one_problem(csv_dir, "lists itself")


def test_program_required_by_itself(csv_dir):
    append(csv_dir, "programs.csv", "Chemistry,minor,Chem,Chemistry")
    assert_one_problem(csv_dir, "required by itself")


# ---------- duplicates ----------

def test_duplicate_course_conflicting_credits(csv_dir):
    append(csv_dir, "courses.csv", "CSC150,Intro to Programming,4,every_semester,Computer Science")
    assert_one_problem(csv_dir, "courses.csv line 10", "conflicting credit_hours", "3", "4")


def test_duplicate_course_identical_is_still_failure(csv_dir):
    append(csv_dir, "courses.csv", "CSC150,Intro to Programming,3,every_semester,Computer Science")
    assert_one_problem(csv_dir, "duplicate course code CSC150")


def test_duplicate_program(csv_dir):
    append(csv_dir, "programs.csv", "Studio Art,minor,Art,")
    assert_one_problem(csv_dir, "duplicate program")


def test_duplicate_requirement_and_prerequisite(csv_dir):
    append(csv_dir, "degree_requirements.csv", "Studio Art,ART100,minor")
    append(csv_dir, "prerequisites.csv", "CSC151,CSC150")
    errs = problems(csv_dir)
    assert len(errs) == 2
    assert any("duplicate requirement" in e for e in errs)
    assert any("duplicate prerequisite" in e for e in errs)


# ---------- file structure, collection ----------

def test_missing_file(csv_dir):
    (csv_dir / "sections.csv").unlink()
    assert_one_problem(csv_dir, "sections.csv: file not found")


def test_wrong_header(csv_dir):
    replace(csv_dir, "prerequisites.csv", "prerequisite_course_code", "prereq")
    assert any("header" in e for e in problems(csv_dir))


def test_wrong_column_count(csv_dir):
    append(csv_dir, "prerequisites.csv", "CSC300")
    assert_one_problem(csv_dir, "expected 2 columns")


def test_all_problems_collected_not_just_first(csv_dir):
    append(csv_dir, "prerequisites.csv", "CSC300,CSC300")
    append(csv_dir, "degree_requirements.csv", "Studio Art,NOPE999,core")
    append(csv_dir, "sections.csv", "ART100,Fall 2026,02,MXF,10:00,09:00")
    errs = problems(csv_dir)
    assert len(errs) >= 5


# ---------- CLI ----------

def test_cli_dry_run_ok(capsys):
    assert ic.main([str(FIXTURES), "--dry-run"]) == 0
    assert "nothing written" in capsys.readouterr().out


def test_cli_fails_nonzero_with_full_list(csv_dir, capsys):
    append(csv_dir, "prerequisites.csv", "CSC300,CSC300")
    append(csv_dir, "prerequisites.csv", "CSC300,NOPE999")
    assert ic.main([str(csv_dir), "--dry-run"]) == 1
    err = capsys.readouterr().err
    assert "2 problem(s)" in err and "lists itself" in err and "NOPE999" in err


def test_cli_needs_database_url(monkeypatch, capsys):
    monkeypatch.delenv("IMPORT_DATABASE_URL", raising=False)
    assert ic.main([str(FIXTURES)]) == 2


def test_cli_ignores_database_url_env(monkeypatch):
    monkeypatch.delenv("IMPORT_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://x:y@db.example.supabase.co/postgres")
    assert ic.main([str(FIXTURES)]) == 2


def test_cli_refuses_supabase_host():
    with pytest.raises(SystemExit):
        ic.main([str(FIXTURES), "--database-url", "postgresql://u:p@db.abc.supabase.co:5432/postgres"])


# ---------- phase two (needs a throwaway Postgres) ----------

PG_ADMIN = os.environ.get("KOALA_IMPORT_TEST_PG_URL")
needs_pg = pytest.mark.skipif(
    not PG_ADMIN,
    reason="set KOALA_IMPORT_TEST_PG_URL to a throwaway local Postgres admin URL to run write-phase tests",
)

STUB_AUTH = "create schema auth; create table auth.users (id uuid primary key);"


@pytest.fixture
def scratch_db():
    import asyncpg

    name = "t_" + uuid.uuid4().hex[:12]
    base, _, _ = PG_ADMIN.rpartition("/")
    url = f"{base}/{name}"

    async def setup():
        admin = await asyncpg.connect(PG_ADMIN)
        await admin.execute(f'create database "{name}"')
        await admin.close()
        c = await asyncpg.connect(url)
        await c.execute(STUB_AUTH)
        await c.execute((ROOT / "db" / "schema.sql").read_text())
        await c.close()

    async def teardown():
        admin = await asyncpg.connect(PG_ADMIN)
        await admin.execute(f'drop database "{name}" with (force)')
        await admin.close()

    asyncio.run(setup())
    yield url
    asyncio.run(teardown())


def query(url, sql, *args):
    import asyncpg

    async def go():
        c = await asyncpg.connect(url)
        try:
            return await c.fetch(sql, *args)
        finally:
            await c.close()

    return asyncio.run(go())


def counts(url):
    out = {}
    for t in ("courses", "programs", "degree_requirements", "prerequisites", "sections", "section_meetings"):
        out[t] = query(url, f"select count(*) n from {t}")[0]["n"]
    return out


@needs_pg
def test_write_fixtures(scratch_db, csv_dir):
    assert ic.main([str(csv_dir), "--database-url", scratch_db]) == 0
    assert counts(scratch_db) == {
        "courses": 8, "programs": 3, "degree_requirements": 9,
        "prerequisites": 6, "sections": 7, "section_meetings": 8,
    }
    rows = query(scratch_db, """select p.name, r.name as req from programs p
                                left join programs r on r.id = p.required_by_program_id
                                where p.name = 'Mathematics'""")
    assert rows[0]["req"] == "Computer Science"
    days = query(scratch_db, """select m.days from section_meetings m join sections s on s.id = m.section_id
                                join courses c on c.id = s.course_id where c.code = 'MAT121'""")
    assert [r["days"] for r in days] == ["MWF"]  # WMF normalised
    multi = query(scratch_db, """select count(*) n from section_meetings m join sections s on s.id = m.section_id
                                 join courses c on c.id = s.course_id
                                 where c.code = 'CSC255' and s.section_label = '01'""")
    assert multi[0]["n"] == 2


@needs_pg
def test_rerun_is_idempotent_and_updates(scratch_db, csv_dir):
    assert ic.main([str(csv_dir), "--database-url", scratch_db]) == 0
    first = counts(scratch_db)
    assert ic.main([str(csv_dir), "--database-url", scratch_db]) == 0
    assert counts(scratch_db) == first
    # change a title and drop a meeting from CSC255/01: upsert + wholesale meeting replace
    replace(csv_dir, "courses.csv", "Data Structures", "Data Structures and Algorithms")
    replace(csv_dir, "sections.csv", "CSC255,Fall 2026,01,T,10:40,11:55\n", "")
    assert ic.main([str(csv_dir), "--database-url", scratch_db]) == 0
    assert query(scratch_db, "select title from courses where code='CSC255'")[0]["title"] == \
        "Data Structures and Algorithms"
    after = counts(scratch_db)
    assert after["sections"] == first["sections"]
    assert after["section_meetings"] == first["section_meetings"] - 1


@needs_pg
def test_write_failure_rolls_back_everything(scratch_db, csv_dir):
    # Passes phase one but fails mid-write: pre-seed two same-name DB programs so
    # the write phase raises AFTER courses were already inserted in the transaction.
    import asyncpg

    async def seed():
        c = await asyncpg.connect(scratch_db)
        await c.execute("insert into programs (name, type) values ('Studio Art','minor'),('Studio Art','minor')")
        await c.close()

    asyncio.run(seed())
    before = counts(scratch_db)
    assert ic.validate(csv_dir)[1] == []
    assert ic.main([str(csv_dir), "--database-url", scratch_db]) == 1
    after = counts(scratch_db)
    assert after == before
    assert after["courses"] == 0 and after["sections"] == 0 and after["section_meetings"] == 0


@needs_pg
def test_validation_failure_writes_nothing(scratch_db, csv_dir):
    append(csv_dir, "prerequisites.csv", "CSC300,NOPE999")
    assert ic.main([str(csv_dir), "--database-url", scratch_db]) == 1
    assert all(v == 0 for v in counts(scratch_db).values())
