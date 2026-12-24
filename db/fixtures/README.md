# Catalog import fixtures

Small synthetic dataset in the format `db/import_catalog.py` expects. Not real
ORU data. It exercises: a multi-meeting section (CSC255 section 01 = MWF + T),
a required-minor relationship (Mathematics is required by Computer Science),
a prerequisite fan-in (CSC255 and CSC300 each have two prerequisites), and day
normalisation (MAT121 is written `WMF`, stored as `MWF`).

Validate only (no database):

    python db/import_catalog.py db/fixtures --dry-run

Write to a throwaway local Postgres (never Supabase; the script refuses
Supabase hosts and does not read `DATABASE_URL` or `.env`):

    docker run -d --rm --name koala-pg -e POSTGRES_PASSWORD=test -p 55432:5432 postgres:16-alpine
    # create a stub auth schema, then apply db/schema.sql (and migration_005 on an older schema)
    IMPORT_DATABASE_URL=postgresql://postgres:test@localhost:55432/postgres \
        python db/import_catalog.py db/fixtures

Format reference: `python db/import_catalog.py --help`.
