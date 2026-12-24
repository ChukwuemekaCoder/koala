#!/usr/bin/env python3
"""Import a hand-compiled ORU catalog from CSV files into Postgres.

Two phases (see CLAUDE.md, "Manual dataset import format"):

  1. Validate: parse every CSV, resolve every natural-key reference, and
     collect ALL problems with row context. Pure Python, no database.
  2. Write: only if phase one found zero problems, write everything in a
     single transaction. Any error rolls the whole thing back.

--dry-run stops after phase one. Nothing is ever silently skipped, nulled
or fuzzy-matched.

Input directory must contain all five files (header row required):

  courses.csv              code, title, credit_hours, offering_frequency, department
  programs.csv             name, type, department, required_by_program_name
  degree_requirements.csv  program_name, course_code, category
  prerequisites.csv        course_code, prerequisite_course_code
  sections.csv             course_code, term, section_label, days, start_time, end_time

Formats:
  days        concatenated letters from M T W R F S U (R = Thursday,
              U = Sunday), e.g. MWF, TR. Input order is normalised to
              M T W R F S U order (WMF -> MWF). Invalid letters,
              duplicates, empty, lowercase and whitespace are rejected.
  times       24-hour HH:MM; end_time must be after start_time.
  term        "Fall 2026" or "Spring 2027".
  frequency   every_semester | annual | biennial
  type        major | minor
  category    major_core | major_elective | minor | gen_ed

Several sections.csv rows sharing (course_code, term, section_label) become
one section with one meeting per row (e.g. lecture + lab).

References resolve only against the CSVs in the same directory (programs
referenced by name, courses by code), so a dry run needs no database. Program
names must be unique within programs.csv.

Re-runs are idempotent: programs upserted by (name, type), courses by code,
sections by (course, term, section_label) with that section's meetings
replaced wholesale; prerequisites and degree requirements are
insert-if-missing.

Database URL: pass --database-url, or set IMPORT_DATABASE_URL. This script
deliberately does NOT read DATABASE_URL or any .env file, and refuses Supabase
hosts. Writes are meant for a throwaway local database for now.

Exit status: 0 on success (or clean dry run), 1 on validation/write failure,
2 on usage errors.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import time
from pathlib import Path
from urllib.parse import urlparse

FREQUENCIES = ("every_semester", "annual", "biennial")
PROGRAM_TYPES = ("major", "minor")
CATEGORIES = ("major_core", "major_elective", "minor", "gen_ed")
DAY_ORDER = "MTWRFSU"
TERM_RE = re.compile(r"^(Fall|Spring) \d{4}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

COLUMNS = {
    "courses.csv": ["code", "title", "credit_hours", "offering_frequency", "department"],
    "programs.csv": ["name", "type", "department", "required_by_program_name"],
    "degree_requirements.csv": ["program_name", "course_code", "category"],
    "prerequisites.csv": ["course_code", "prerequisite_course_code"],
    "sections.csv": ["course_code", "term", "section_label", "days", "start_time", "end_time"],
}


@dataclass
class Plan:
    courses: dict[str, dict] = field(default_factory=dict)
    programs: dict[str, dict] = field(default_factory=dict)
    requirements: list[tuple[str, str, str]] = field(default_factory=list)
    prerequisites: list[tuple[str, str]] = field(default_factory=list)
    # (course_code, term, section_label) -> [(days, start, end), ...]
    sections: dict[tuple[str, str, str], list[tuple[str, time, time]]] = field(
        default_factory=dict
    )


def normalise_days(raw: str) -> str:
    """Return days in MTWRFSU order, or raise ValueError."""
    if raw == "":
        raise ValueError("days is empty")
    bad = sorted({c for c in raw if c not in DAY_ORDER})
    if bad:
        raise ValueError(
            f"days {raw!r} has invalid characters {bad}; allowed letters are "
            "uppercase M T W R F S U with no spaces"
        )
    if len(set(raw)) != len(raw):
        raise ValueError(f"days {raw!r} repeats a day")
    return "".join(c for c in DAY_ORDER if c in raw)


def parse_time(raw: str) -> time:
    m = TIME_RE.match(raw)
    if not m:
        raise ValueError(f"time {raw!r} is not 24-hour HH:MM")
    return time(int(m.group(1)), int(m.group(2)))


def _read(path: Path, errors: list[str]) -> list[tuple[int, dict[str, str]]]:
    name = path.name
    if not path.is_file():
        errors.append(f"{name}: file not found")
        return []
    expected = COLUMNS[name]
    rows: list[tuple[int, dict[str, str]]] = []
    with path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        if header != expected:
            errors.append(f"{name}: header must be exactly {expected}, got {header}")
            return []
        for rec in reader:
            if not rec:
                continue
            if len(rec) != len(expected):
                errors.append(
                    f"{name} line {reader.line_num}: expected {len(expected)} "
                    f"columns, got {len(rec)}"
                )
                continue
            rows.append((reader.line_num, dict(zip(expected, rec))))
    return rows


def validate(directory: Path) -> tuple[Plan, list[str]]:
    """Phase one. Returns the plan and every problem found (never raises on data)."""
    errors: list[str] = []
    plan = Plan()

    def err(file: str, line: int, msg: str) -> None:
        errors.append(f"{file} line {line}: {msg}")

    data = {n: _read(directory / n, errors) for n in COLUMNS}

    # courses
    for line, r in data["courses.csv"]:
        f = "courses.csv"
        code = r["code"]
        ok = True
        if not code:
            err(f, line, "code is empty")
            continue
        if not r["title"]:
            err(f, line, f"{code}: title is empty")
            ok = False
        try:
            credits = int(r["credit_hours"])
            if not 1 <= credits <= 6:
                raise ValueError
        except ValueError:
            err(f, line, f"{code}: credit_hours {r['credit_hours']!r} must be an integer 1-6")
            ok = False
            credits = None
        if r["offering_frequency"] not in FREQUENCIES:
            err(f, line, f"{code}: unknown offering_frequency "
                f"{r['offering_frequency']!r}; allowed {list(FREQUENCIES)}")
            ok = False
        if code in plan.courses:
            prev = plan.courses[code]
            if credits is not None and prev["credit_hours"] != credits:
                err(f, line, f"duplicate course code {code} with conflicting "
                    f"credit_hours ({prev['credit_hours']} on line {prev['line']}, "
                    f"{credits} here)")
            else:
                err(f, line, f"duplicate course code {code} (first on line {prev['line']})")
            continue
        if ok:
            plan.courses[code] = {
                "line": line, "title": r["title"], "credit_hours": credits,
                "offering_frequency": r["offering_frequency"],
                "department": r["department"] or None,
            }
        else:
            # Record the code so later references don't pile on "unmatched".
            plan.courses.setdefault(code, {"line": line, "invalid": True})

    # programs
    for line, r in data["programs.csv"]:
        f = "programs.csv"
        name = r["name"]
        if not name:
            err(f, line, "name is empty")
            continue
        if r["type"] not in PROGRAM_TYPES:
            err(f, line, f"{name}: unknown type {r['type']!r}; allowed {list(PROGRAM_TYPES)}")
        if name in plan.programs:
            err(f, line, f"duplicate program name {name!r} "
                f"(first on line {plan.programs[name]['line']})")
            continue
        plan.programs[name] = {
            "line": line, "type": r["type"], "department": r["department"] or None,
            "required_by": r["required_by_program_name"] or None,
        }
    for name, p in plan.programs.items():
        ref = p["required_by"]
        if ref is None:
            continue
        if ref == name:
            err("programs.csv", p["line"], f"{name!r} is required by itself")
        elif ref not in plan.programs:
            err("programs.csv", p["line"],
                f"{name!r}: required_by_program_name {ref!r} matches no program in programs.csv")

    # degree_requirements
    seen_req: dict[tuple[str, str, str], int] = {}
    for line, r in data["degree_requirements.csv"]:
        f = "degree_requirements.csv"
        pn, cc, cat = r["program_name"], r["course_code"], r["category"]
        if pn not in plan.programs:
            err(f, line, f"program_name {pn!r} matches no program in programs.csv")
        if cc not in plan.courses:
            err(f, line, f"course_code {cc!r} matches no course in courses.csv")
        if cat not in CATEGORIES:
            err(f, line, f"unknown category {cat!r}; allowed {list(CATEGORIES)}")
        key = (pn, cc, cat)
        if key in seen_req:
            err(f, line, f"duplicate requirement {key} (first on line {seen_req[key]})")
            continue
        seen_req[key] = line
        plan.requirements.append(key)

    # prerequisites
    seen_pre: dict[tuple[str, str], int] = {}
    for line, r in data["prerequisites.csv"]:
        f = "prerequisites.csv"
        cc, pc = r["course_code"], r["prerequisite_course_code"]
        if cc not in plan.courses:
            err(f, line, f"course_code {cc!r} matches no course in courses.csv")
        if pc not in plan.courses:
            err(f, line, f"prerequisite_course_code {pc!r} matches no course in courses.csv")
        if cc == pc:
            err(f, line, f"{cc!r} lists itself as a prerequisite")
        key = (cc, pc)
        if key in seen_pre:
            err(f, line, f"duplicate prerequisite {key} (first on line {seen_pre[key]})")
            continue
        seen_pre[key] = line
        plan.prerequisites.append(key)

    # sections
    for line, r in data["sections.csv"]:
        f = "sections.csv"
        cc, term, label = r["course_code"], r["term"], r["section_label"]
        row_ok = True
        if cc not in plan.courses:
            err(f, line, f"course_code {cc!r} matches no course in courses.csv")
            row_ok = False
        if not TERM_RE.match(term):
            err(f, line, f"term {term!r} must look like 'Fall 2026' or 'Spring 2027'")
            row_ok = False
        if not label:
            err(f, line, "section_label is empty")
            row_ok = False
        days = None
        try:
            days = normalise_days(r["days"])
        except ValueError as e:
            err(f, line, str(e))
            row_ok = False
        start = end = None
        for col in ("start_time", "end_time"):
            try:
                t = parse_time(r[col])
                if col == "start_time":
                    start = t
                else:
                    end = t
            except ValueError as e:
                err(f, line, f"{col}: {e}")
                row_ok = False
        if start is not None and end is not None and end <= start:
            err(f, line, f"end_time {r['end_time']} must be after start_time {r['start_time']}")
            row_ok = False
        if not row_ok:
            continue
        meetings = plan.sections.setdefault((cc, term, label), [])
        if (days, start, end) in meetings:
            err(f, line, f"duplicate meeting {days} {r['start_time']}-{r['end_time']} "
                f"for section {(cc, term, label)}")
            continue
        meetings.append((days, start, end))

    return plan, errors


async def write(plan: Plan, dsn: str) -> dict[str, int]:
    """Phase two: one transaction; any exception rolls everything back."""
    import asyncpg

    conn = await asyncpg.connect(dsn, statement_cache_size=0)
    try:
        async with conn.transaction():
            course_ids: dict[str, object] = {}
            for code, c in plan.courses.items():
                course_ids[code] = await conn.fetchval(
                    """insert into courses (code, title, credit_hours, offering_frequency, department)
                       values ($1, $2, $3, $4, $5)
                       on conflict (code) do update set title = excluded.title,
                         credit_hours = excluded.credit_hours,
                         offering_frequency = excluded.offering_frequency,
                         department = excluded.department
                       returning id""",
                    code, c["title"], c["credit_hours"], c["offering_frequency"], c["department"],
                )

            program_ids: dict[str, object] = {}
            for name, p in plan.programs.items():
                existing = await conn.fetch(
                    "select id from programs where name = $1 and type = $2", name, p["type"]
                )
                if len(existing) > 1:
                    raise RuntimeError(
                        f"database has {len(existing)} programs named {name!r} of type "
                        f"{p['type']}; refusing to guess which to update"
                    )
                if existing:
                    program_ids[name] = existing[0]["id"]
                    await conn.execute(
                        "update programs set department = $2 where id = $1",
                        existing[0]["id"], p["department"],
                    )
                else:
                    program_ids[name] = await conn.fetchval(
                        "insert into programs (name, type, department) values ($1, $2, $3) returning id",
                        name, p["type"], p["department"],
                    )
            for name, p in plan.programs.items():
                await conn.execute(
                    "update programs set required_by_program_id = $2 where id = $1",
                    program_ids[name],
                    program_ids[p["required_by"]] if p["required_by"] else None,
                )

            for pn, cc, cat in plan.requirements:
                await conn.execute(
                    """insert into degree_requirements (program_id, course_id, category)
                       values ($1, $2, $3) on conflict (program_id, course_id, category) do nothing""",
                    program_ids[pn], course_ids[cc], cat,
                )
            for cc, pc in plan.prerequisites:
                await conn.execute(
                    """insert into prerequisites (course_id, prerequisite_course_id)
                       values ($1, $2) on conflict (course_id, prerequisite_course_id) do nothing""",
                    course_ids[cc], course_ids[pc],
                )

            meeting_count = 0
            for (cc, term, label), meetings in plan.sections.items():
                section_id = await conn.fetchval(
                    "select id from sections where course_id = $1 and term = $2 and section_label = $3",
                    course_ids[cc], term, label,
                )
                if section_id is None:
                    section_id = await conn.fetchval(
                        "insert into sections (course_id, term, section_label) "
                        "values ($1, $2, $3) returning id",
                        course_ids[cc], term, label,
                    )
                else:
                    await conn.execute(
                        "delete from section_meetings where section_id = $1", section_id
                    )
                for days, start, end in meetings:
                    await conn.execute(
                        "insert into section_meetings (section_id, days, start_time, end_time) "
                        "values ($1, $2, $3, $4)",
                        section_id, days, start, end,
                    )
                    meeting_count += 1
    finally:
        await conn.close()
    return {
        "courses": len(plan.courses), "programs": len(plan.programs),
        "degree_requirements": len(plan.requirements),
        "prerequisites": len(plan.prerequisites),
        "sections": len(plan.sections), "section_meetings": meeting_count,
    }


def _refuse_supabase(dsn: str) -> None:
    host = (urlparse(dsn).hostname or "").lower()
    if "supabase" in host:
        raise SystemExit(
            "refusing to write: database host looks like Supabase. This importer is "
            "not authorized to run against Supabase yet."
        )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Import hand-compiled catalog CSVs (two-phase, all-or-nothing).",
        epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("directory", type=Path, help="directory holding the five CSV files")
    ap.add_argument("--dry-run", action="store_true",
                    help="run phase one (validation) only; no database needed")
    ap.add_argument("--database-url", metavar="URL", default=os.environ.get("IMPORT_DATABASE_URL"),
                    help="Postgres URL (default: $IMPORT_DATABASE_URL; DATABASE_URL and .env are never read)")
    args = ap.parse_args(argv)

    plan, errors = validate(args.directory)
    if errors:
        print(f"{len(errors)} problem(s) found; nothing was written:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    print(f"validated: {len(plan.courses)} courses, {len(plan.programs)} programs, "
          f"{len(plan.requirements)} requirements, {len(plan.prerequisites)} prerequisites, "
          f"{len(plan.sections)} sections")
    if args.dry_run:
        print("dry run: nothing written")
        return 0
    if not args.database_url:
        print("no database URL: pass --database-url or set IMPORT_DATABASE_URL", file=sys.stderr)
        return 2
    _refuse_supabase(args.database_url)
    try:
        counts = asyncio.run(write(plan, args.database_url))
    except Exception as e:  # report plainly, transaction already rolled back
        print(f"write failed, transaction rolled back, nothing written: {type(e).__name__}: {e}",
              file=sys.stderr)
        return 1
    print("imported: " + ", ".join(f"{v} {k}" for k, v in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
