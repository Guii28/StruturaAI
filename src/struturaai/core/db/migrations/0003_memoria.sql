-- FASE 3: memória inteligente (entidades, fatos com versões e origem, apelidos, sugestões de
-- mesclagem, embeddings e busca textual dos nós).

-- Apelidos e grafias de uma entidade ("Deivis", "Deivis CG"), usados na resolução de entidades.
CREATE TABLE alias (
    id                TEXT PRIMARY KEY,
    node_id           TEXT NOT NULL REFERENCES node(id),
    alias             TEXT NOT NULL,
    alias_normalized  TEXT NOT NULL,
    kind              TEXT NOT NULL DEFAULT 'name',
    created_by        TEXT NOT NULL DEFAULT 'user',
    created_at        TEXT NOT NULL
);
CREATE UNIQUE INDEX ux_alias_node ON alias(node_id, alias_normalized);
CREATE INDEX ix_alias_normalized ON alias(alias_normalized);

-- Fatos, preferências, decisões, ideias e anotações. Cada um é um nó (type='memory').
CREATE TABLE memory_item (
    node_id             TEXT PRIMARY KEY REFERENCES node(id),
    kind                TEXT NOT NULL CHECK (kind IN ('fact','preference','decision','idea','note',
                                                       'contact_info','task','event')),
    text                TEXT NOT NULL,
    subject_id          TEXT REFERENCES node(id),
    attribute           TEXT,              -- chave do atributo (ex.: 'telefone'); permite versões
    confidence          REAL,
    status              TEXT NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active','superseded','rejected','suggested')),
    supersedes_id       TEXT REFERENCES memory_item(node_id),
    reinforced          INTEGER NOT NULL DEFAULT 0,
    source_message_id   TEXT REFERENCES message(id),
    source_document_id  TEXT,
    event_date          TEXT,
    valid_from          TEXT,
    valid_to            TEXT
);
CREATE INDEX ix_memory_subject ON memory_item(subject_id, status);
CREATE INDEX ix_memory_source ON memory_item(source_message_id);

CREATE TABLE merge_suggestion (
    id          TEXT PRIMARY KEY,
    node_a      TEXT NOT NULL REFERENCES node(id),
    node_b      TEXT NOT NULL REFERENCES node(id),
    score       REAL NOT NULL,
    reason      TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','merged','dismissed')),
    created_at  TEXT NOT NULL,
    resolved_at TEXT
);
CREATE UNIQUE INDEX ux_merge_pair ON merge_suggestion(node_a, node_b) WHERE status = 'open';

-- De onde a resposta tirou cada informação.
CREATE TABLE message_source (
    message_id      TEXT NOT NULL REFERENCES message(id),
    source_node_id  TEXT NOT NULL REFERENCES node(id),
    score           REAL,
    PRIMARY KEY (message_id, source_node_id)
);

-- Vetores: fonte canônica (o índice sqlite-vec é derivado e pode ser reconstruído).
CREATE TABLE embedding (
    id            INTEGER PRIMARY KEY,
    owner_kind    TEXT NOT NULL,           -- 'node' (por enquanto)
    owner_id      TEXT NOT NULL,
    model         TEXT NOT NULL,
    dim           INTEGER NOT NULL,
    content_hash  TEXT NOT NULL,
    vector        BLOB NOT NULL,           -- float32, normalizado
    created_at    TEXT NOT NULL
);
CREATE UNIQUE INDEX ux_embedding_owner ON embedding(owner_kind, owner_id, model);

-- Busca textual dos nós (mantida pelo repositório de memória).
CREATE VIRTUAL TABLE fts_node USING fts5(
    node_id UNINDEXED, title, aliases, body,
    tokenize = 'unicode61 remove_diacritics 2'
);

-- Mensagens já analisadas pela extração automática.
ALTER TABLE message ADD COLUMN memory_status TEXT;   -- NULL | done | skipped | failed

INSERT INTO rel_type(code, label_pt, inverse_code) VALUES
    ('works_at', 'trabalha em', 'employs'),
    ('employs', 'emprega', 'works_at'),
    ('client_of', 'é cliente de', 'has_client'),
    ('has_client', 'tem como cliente', 'client_of'),
    ('participates_in', 'participa de', 'has_participant'),
    ('has_participant', 'tem participante', 'participates_in'),
    ('part_of', 'faz parte de', 'has_part'),
    ('has_part', 'contém', 'part_of'),
    ('located_in', 'fica em', 'location_of'),
    ('location_of', 'local de', 'located_in'),
    ('knows', 'conhece', 'knows'),
    ('responsible_for', 'é responsável por', 'responsibility_of'),
    ('responsibility_of', 'responsabilidade de', 'responsible_for');
