-- ORU Scheduling Engine — Postgres schema (Supabase)
-- students.id references auth.users(id) — Supabase Auth owns identity;
-- this table extends it with profile + academic fields.

create table students (
    id uuid primary key references auth.users(id) on delete cascade,
    email text not null unique,
    first_name text not null,
    last_name text not null,
    class_standing text check (class_standing in
        ('freshman', 'sophomore', 'junior', 'senior')),
    current_term text check (current_term in ('fall', 'spring')),
    target_grad_date date,
    has_completed_tutorial boolean not null default false,
    onboarding_completed_at timestamptz,
    created_at timestamptz not null default now()
);

-- Majors and minors. Self-referencing FK encodes "this minor is
-- structurally required by that major" (e.g. CS -> Math minor),
-- which is how the solver promotes it to major-tier priority.
create table programs (
    id uuid primary key default gen_random_uuid(),
    name text not null,
    type text not null check (type in ('major', 'minor')),
    department text,
    required_by_program_id uuid references programs(id),
    constraint no_self_requirement check (id != required_by_program_id)
);

-- Join table: which programs a student has declared, and their
-- optional manual priority rank for same-tier ties (nullable —
-- v1 default is "equal, let bottleneck score decide").
create table student_programs (
    id uuid primary key default gen_random_uuid(),
    student_id uuid not null references students(id) on delete cascade,
    program_id uuid not null references programs(id),
    priority_rank int check (priority_rank > 0),
    declared_at timestamptz not null default now(),
    unique (student_id, program_id)
);

-- Course catalog. offering_frequency drives the bottleneck score.
create table courses (
    id uuid primary key default gen_random_uuid(),
    code text not null unique,              -- e.g. 'CS210'
    title text not null,
    credit_hours int not null check (credit_hours > 0 and credit_hours <= 6),
    offering_frequency text not null check (offering_frequency in
        ('every_semester', 'annual', 'biennial')),
    department text
);

-- Prerequisite edges — the dependency graph the solver walks for
-- "blast radius" detection on re-solve.
create table prerequisites (
    id uuid primary key default gen_random_uuid(),
    course_id uuid not null references courses(id) on delete cascade,
    prerequisite_course_id uuid not null references courses(id) on delete cascade,
    constraint no_self_prereq check (course_id != prerequisite_course_id),
    unique (course_id, prerequisite_course_id)
);

-- Which courses satisfy which requirement category within a program.
-- A course can appear multiple times here (once per program it
-- satisfies) without being "taken" more than once — see student_progress.
create table degree_requirements (
    id uuid primary key default gen_random_uuid(),
    program_id uuid not null references programs(id) on delete cascade,
    course_id uuid not null references courses(id),
    category text not null check (category in
        ('major_core', 'major_elective', 'minor', 'gen_ed')),
    unique (program_id, course_id, category)
);

-- A specific offering of a course in a specific term. Meeting times
-- live in section_meetings (one-to-many) — a section can meet with
-- genuinely different day/time patterns in the same term (e.g. a
-- lecture block MWF plus a separate discussion/lab block on a
-- different day), which a single days/start_time/end_time column
-- can't represent. See migration_003_section_meetings.sql for the
-- real example that surfaced this.
--
-- No seat capacity tracking — koala has no live connection to ORU's
-- registration system, so seat counts could only ever be stale/manual
-- numbers presented as if live. See migration_004_remove_seat_tracking.sql.
create table sections (
    id uuid primary key default gen_random_uuid(),
    course_id uuid not null references courses(id) on delete cascade,
    term text not null,                     -- e.g. 'Fall 2027'
    -- Natural key within (course, term), e.g. '01'. Nullable so rows made
    -- without one (seed_test_catalog.sql) stay valid; db/import_catalog.py
    -- always sets it. See migration_005_section_label.sql.
    section_label text
);

create unique index uq_sections_course_term_label
    on sections (course_id, term, section_label)
    where section_label is not null;

-- One row per distinct meeting pattern for a section. A section with
-- one meeting time (the common case) has exactly one row here; a
-- section with a lecture-plus-lab split has two or more.
create table section_meetings (
    id uuid primary key default gen_random_uuid(),
    section_id uuid not null references sections(id) on delete cascade,
    days text not null,                     -- e.g. 'MWF', 'T'
    start_time time not null,
    end_time time not null,
    constraint valid_time_range check (end_time > start_time)
);

-- Per-student, per-course status. Confirmed once, satisfies every
-- requirement it applies to (per the double-major decision).
create table student_progress (
    id uuid primary key default gen_random_uuid(),
    student_id uuid not null references students(id) on delete cascade,
    course_id uuid not null references courses(id),
    status text not null check (status in ('done', 'in_progress', 'not_taken')),
    updated_at timestamptz not null default now(),
    unique (student_id, course_id)
);

-- The solver's actual output: one row per student per planned course.
-- is_locked = manual override (hard constraint on re-solve).
-- is_flagged = poor-choice indicator (soft warning, never blocks).
create table semester_plans (
    id uuid primary key default gen_random_uuid(),
    student_id uuid not null references students(id) on delete cascade,
    section_id uuid not null references sections(id),
    term text not null,
    is_locked boolean not null default false,
    is_flagged boolean not null default false,
    flag_reason text,
    created_at timestamptz not null default now(),
    unique (student_id, section_id)
);

-- Indexes for the lookups the solver and re-solve cascade run most:
-- pulling a student's progress/plan, and walking prereqs by course.
create index idx_student_progress_student on student_progress(student_id);
create index idx_semester_plans_student_term on semester_plans(student_id, term);
create index idx_prerequisites_course on prerequisites(course_id);
create index idx_sections_course_term on sections(course_id, term);
create index idx_section_meetings_section on section_meetings(section_id);
