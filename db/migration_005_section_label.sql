-- Adds sections.section_label so db/import_catalog.py can upsert a section
-- by natural key (course, term, section_label). Nullable so existing rows
-- (e.g. seed_test_catalog.sql) stay valid. The partial unique index only
-- constrains labelled sections.
--
-- NOT applied automatically. A human applies this to Supabase.

alter table sections add column section_label text;

create unique index uq_sections_course_term_label
    on sections (course_id, term, section_label)
    where section_label is not null;
