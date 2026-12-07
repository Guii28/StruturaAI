-- FASE 1: fundação. Ver docs/01-MODELO-DE-DADOS.md.
-- Tabelas das fases seguintes entram em migrações próprias.

CREATE TABLE user_profile (
    id            TEXT PRIMARY KEY,
    display_name  TEXT,
    timezone      TEXT,
    locale        TEXT NOT NULL DEFAULT 'pt-BR',
    preferences   TEXT NOT NULL DEFAULT '{}',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

CREATE TABLE setting (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,              -- JSON
    updated_at  TEXT NOT NULL
);

-- Núcleo do grafo: todo objeto visível no grafo tem uma linha aqui (mesmo ID da tabela tipada).
CREATE TABLE node (
    id             TEXT PRIMARY KEY,
    type           TEXT NOT NULL,
    title          TEXT NOT NULL DEFAULT '',
    summary        TEXT,
    space_id       TEXT REFERENCES node(id),
    status         TEXT,
    verified       INTEGER NOT NULL DEFAULT 0,
    locked_fields  TEXT NOT NULL DEFAULT '[]',
    created_by     TEXT NOT NULL DEFAULT 'user',
    updated_by     TEXT NOT NULL DEFAULT 'user',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    deleted_at     TEXT
);
CREATE INDEX ix_node_type_space ON node(type, space_id) WHERE deleted_at IS NULL;

CREATE TABLE rel_type (
    code               TEXT PRIMARY KEY,
    label_pt           TEXT NOT NULL,
    inverse_code       TEXT,
    allowed_src_types  TEXT NOT NULL DEFAULT '[]',
    allowed_dst_types  TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE edge (
    id              TEXT PRIMARY KEY,
    src_id          TEXT NOT NULL REFERENCES node(id),
    dst_id          TEXT NOT NULL REFERENCES node(id),
    rel_type        TEXT NOT NULL REFERENCES rel_type(code),
    props           TEXT NOT NULL DEFAULT '{}',
    weight          REAL NOT NULL DEFAULT 1.0,
    confidence      REAL,
    source_node_id  TEXT REFERENCES node(id),
    valid_from      TEXT,
    valid_to        TEXT,
    created_by      TEXT NOT NULL DEFAULT 'user',
    created_at      TEXT NOT NULL,
    deleted_at      TEXT
);
CREATE UNIQUE INDEX ux_edge_active ON edge(src_id, dst_id, rel_type) WHERE deleted_at IS NULL;
CREATE INDEX ix_edge_src ON edge(src_id, rel_type) WHERE deleted_at IS NULL;
CREATE INDEX ix_edge_dst ON edge(dst_id, rel_type) WHERE deleted_at IS NULL;

INSERT INTO rel_type(code, label_pt, inverse_code) VALUES
    ('related_to', 'relacionado a', 'related_to'),
    ('mentions', 'menciona', 'mentioned_in'),
    ('mentioned_in', 'mencionado em', 'mentions'),
    ('about', 'sobre', 'subject_of'),
    ('subject_of', 'assunto de', 'about'),
    ('derived_from', 'derivado de', 'source_of'),
    ('source_of', 'origem de', 'derived_from');

-- Conversas
CREATE TABLE conversation (
    node_id          TEXT PRIMARY KEY REFERENCES node(id),
    pinned           INTEGER NOT NULL DEFAULT 0,
    last_message_at  TEXT
);

CREATE TABLE message (
    id                 TEXT PRIMARY KEY,
    conversation_id    TEXT NOT NULL REFERENCES conversation(node_id),
    role               TEXT NOT NULL CHECK (role IN ('user','assistant','system','tool')),
    content            TEXT NOT NULL DEFAULT '',
    status             TEXT NOT NULL DEFAULT 'complete'
                       CHECK (status IN ('complete','streaming','cancelled','error')),
    function_used      TEXT,
    model_used         TEXT,
    routed_by          TEXT,
    token_in           INTEGER,
    token_out          INTEGER,
    error              TEXT,
    meta               TEXT NOT NULL DEFAULT '{}',
    parent_message_id  TEXT REFERENCES message(id),
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);
CREATE INDEX ix_message_conversation ON message(conversation_id, created_at);

-- Busca textual nas mensagens (sem acento e sem diferenciar maiúsculas).
CREATE VIRTUAL TABLE fts_message USING fts5(
    content, content='message', content_rowid='rowid',
    tokenize = 'unicode61 remove_diacritics 2'
);
CREATE TRIGGER trg_message_ai AFTER INSERT ON message BEGIN
    INSERT INTO fts_message(rowid, content) VALUES (new.rowid, new.content);
END;
CREATE TRIGGER trg_message_ad AFTER DELETE ON message BEGIN
    INSERT INTO fts_message(fts_message, rowid, content) VALUES ('delete', old.rowid, old.content);
END;
CREATE TRIGGER trg_message_au AFTER UPDATE OF content ON message BEGIN
    INSERT INTO fts_message(fts_message, rowid, content) VALUES ('delete', old.rowid, old.content);
    INSERT INTO fts_message(rowid, content) VALUES (new.rowid, new.content);
END;

-- Auditoria e desfazer
CREATE TABLE operation (
    id               TEXT PRIMARY KEY,
    tool             TEXT NOT NULL,
    category         TEXT NOT NULL,
    args             TEXT NOT NULL DEFAULT '{}',
    requested_by     TEXT NOT NULL DEFAULT 'user',
    conversation_id  TEXT,
    message_id       TEXT,
    decision         TEXT NOT NULL DEFAULT 'allowed',
    status           TEXT NOT NULL DEFAULT 'done',
    result           TEXT,
    undo_payload     TEXT,
    undone_at        TEXT,
    created_at       TEXT NOT NULL
);
CREATE INDEX ix_operation_created ON operation(created_at);

CREATE TABLE change_log (
    id            TEXT PRIMARY KEY,
    operation_id  TEXT REFERENCES operation(id),
    table_name    TEXT NOT NULL,
    row_id        TEXT NOT NULL,
    op            TEXT NOT NULL CHECK (op IN ('insert','update','delete')),
    before        TEXT,
    after         TEXT,
    actor         TEXT NOT NULL,
    at            TEXT NOT NULL
);
CREATE INDEX ix_change_log_row ON change_log(table_name, row_id, at);

CREATE TABLE job (
    id          TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    payload     TEXT NOT NULL DEFAULT '{}',
    priority    INTEGER NOT NULL DEFAULT 100,
    status      TEXT NOT NULL DEFAULT 'pending',
    attempts    INTEGER NOT NULL DEFAULT 0,
    run_after   TEXT,
    last_error  TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX ix_job_pending ON job(status, priority, run_after);

CREATE TABLE error_log (
    id         TEXT PRIMARY KEY,
    component  TEXT NOT NULL,
    code       TEXT NOT NULL,
    message    TEXT NOT NULL,
    at         TEXT NOT NULL
);
