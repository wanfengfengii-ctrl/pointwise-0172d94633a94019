BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS manuals (
    slug TEXT PRIMARY KEY NOT NULL
);

CREATE TABLE IF NOT EXISTS sections (
    id INTEGER PRIMARY KEY,
    manual TEXT NOT NULL REFERENCES manuals(slug),
    slug TEXT NOT NULL,
    ordinal INTEGER NOT NULL CHECK (ordinal > 0),
    generation INTEGER NOT NULL DEFAULT 0 CHECK (generation >= 0),
    UNIQUE (manual, slug),
    UNIQUE (manual, ordinal)
);

CREATE TABLE IF NOT EXISTS sentences (
    id INTEGER PRIMARY KEY,
    section_id INTEGER NOT NULL REFERENCES sections(id),
    body TEXT NOT NULL,
    initial_position INTEGER CHECK (initial_position >= 0),
    UNIQUE (section_id, initial_position)
);

CREATE TABLE IF NOT EXISTS working_text (
    section_id INTEGER PRIMARY KEY REFERENCES sections(id),
    sentence_ids TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS proof_contexts (
    id INTEGER PRIMARY KEY,
    section_id INTEGER NOT NULL REFERENCES sections(id),
    generation INTEGER NOT NULL,
    payload TEXT NOT NULL,
    UNIQUE (section_id, generation)
);

CREATE TABLE IF NOT EXISTS replacements (
    id INTEGER PRIMARY KEY,
    section_id INTEGER NOT NULL REFERENCES sections(id),
    source_proof INTEGER NOT NULL REFERENCES proof_contexts(id),
    before_proof INTEGER NOT NULL REFERENCES proof_contexts(id),
    after_proof INTEGER NOT NULL REFERENCES proof_contexts(id),
    start_position INTEGER NOT NULL CHECK (start_position >= 0),
    removed_ids TEXT NOT NULL,
    inserted_ids TEXT NOT NULL,
    before_ids TEXT NOT NULL,
    after_ids TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS replacements_by_section ON replacements(section_id, id);

CREATE TABLE IF NOT EXISTS withdrawals (
    replacement_id INTEGER PRIMARY KEY REFERENCES replacements(id),
    before_proof INTEGER NOT NULL REFERENCES proof_contexts(id),
    after_proof INTEGER NOT NULL REFERENCES proof_contexts(id)
);

CREATE TABLE IF NOT EXISTS annotations (
    id INTEGER PRIMARY KEY,
    section_id INTEGER NOT NULL REFERENCES sections(id),
    sequence INTEGER NOT NULL CHECK (sequence > 0),
    proof_id INTEGER NOT NULL REFERENCES proof_contexts(id),
    original_choice TEXT NOT NULL,
    body TEXT NOT NULL,
    UNIQUE (section_id, sequence)
);

CREATE TABLE IF NOT EXISTS annotation_dispositions (
    annotation_id INTEGER PRIMARY KEY REFERENCES annotations(id),
    state TEXT NOT NULL,
    target TEXT,
    location_proof INTEGER REFERENCES proof_contexts(id),
    CHECK ((state = 'placed' AND target IS NOT NULL AND location_proof IS NOT NULL)
        OR (state = 'unplaced' AND target IS NULL AND location_proof IS NULL))
);

CREATE TABLE IF NOT EXISTS relocations (
    id INTEGER PRIMARY KEY,
    annotation_id INTEGER NOT NULL REFERENCES annotations(id),
    proof_id INTEGER NOT NULL REFERENCES proof_contexts(id),
    choice TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS editions (
    id INTEGER PRIMARY KEY,
    proof_id INTEGER NOT NULL REFERENCES proof_contexts(id),
    payload TEXT NOT NULL
);


CREATE TABLE IF NOT EXISTS pairing_permits (
    id INTEGER PRIMARY KEY,
    permit TEXT NOT NULL UNIQUE,
    round TEXT NOT NULL,
    desk TEXT NOT NULL CHECK (desk IN ('A', 'B')),
    edition INTEGER NOT NULL,
    sentence INTEGER NOT NULL,
    note_ids TEXT NOT NULL,
    words TEXT NOT NULL,
    manual TEXT NOT NULL,
    section TEXT NOT NULL,
    payload TEXT NOT NULL,
    file TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS pairing_permits_round ON pairing_permits(round, desk, id);

CREATE TABLE IF NOT EXISTS pairing_receipts (
    permit TEXT PRIMARY KEY REFERENCES pairing_permits(permit),
    round TEXT NOT NULL,
    desk TEXT NOT NULL,
    edition INTEGER NOT NULL,
    disposition TEXT NOT NULL CHECK (disposition IN ('handed', 'void')),
    body TEXT NOT NULL,
    received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS pairing_receipts_round ON pairing_receipts(round, desk);

CREATE TABLE IF NOT EXISTS pairing_pairs (
    round TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS desk_permits (
    permit TEXT PRIMARY KEY,
    round TEXT NOT NULL,
    desk TEXT NOT NULL CHECK (desk IN ('A', 'B')),
    edition INTEGER NOT NULL,
    sentence INTEGER NOT NULL,
    note_ids TEXT NOT NULL,
    words TEXT NOT NULL,
    manual TEXT NOT NULL,
    section TEXT NOT NULL,
    payload TEXT NOT NULL,
    file TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS desk_permits_round ON desk_permits(round, desk);

CREATE TABLE IF NOT EXISTS desk_receipts (
    permit TEXT PRIMARY KEY REFERENCES desk_permits(permit),
    round TEXT NOT NULL,
    desk TEXT NOT NULL,
    edition INTEGER NOT NULL,
    disposition TEXT NOT NULL CHECK (disposition IN ('handed', 'void')),
    body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS desk_receipts_round ON desk_receipts(round, desk);

COMMIT;
