-- FASE 7: documentos de pastas autorizadas. Os arquivos não são copiados: o banco guarda o
-- caminho, o hash e o texto extraído em trechos (com a página, para a citação).

CREATE TABLE authorized_root (
    id               TEXT PRIMARY KEY,
    path             TEXT NOT NULL,
    path_key         TEXT NOT NULL UNIQUE,      -- caminho normalizado (sem diferenciar maiúsculas)
    recursive        INTEGER NOT NULL DEFAULT 1,
    exclude_globs    TEXT NOT NULL DEFAULT '[]',
    space_id         TEXT REFERENCES node(id),
    project_id       TEXT REFERENCES node(id),
    added_at         TEXT NOT NULL,
    last_scan_at     TEXT,
    last_scan_error  TEXT,
    removed_at       TEXT
);

-- Cada documento é um nó (type='document').
CREATE TABLE document (
    node_id       TEXT PRIMARY KEY REFERENCES node(id),
    root_id       TEXT NOT NULL REFERENCES authorized_root(id),
    path          TEXT NOT NULL,
    path_key      TEXT NOT NULL UNIQUE,
    ext           TEXT NOT NULL,
    size          INTEGER NOT NULL DEFAULT 0,
    mtime         REAL NOT NULL DEFAULT 0,
    file_hash     TEXT,
    page_count    INTEGER,
    index_status  TEXT NOT NULL DEFAULT 'pending'
                  CHECK (index_status IN ('pending','indexed','no_text','needs_ocr','too_large','error','missing')),
    index_error   TEXT,
    indexed_at    TEXT
);
CREATE INDEX ix_document_root ON document(root_id, index_status);
CREATE INDEX ix_document_hash ON document(file_hash);

CREATE TABLE doc_chunk (
    rid          INTEGER PRIMARY KEY,           -- estável também após VACUUM (usado pelo FTS)
    id           TEXT NOT NULL UNIQUE,
    document_id  TEXT NOT NULL REFERENCES document(node_id),
    ord          INTEGER NOT NULL,
    text         TEXT NOT NULL,
    page_from    INTEGER,
    page_to      INTEGER,
    location     TEXT,                          -- título da seção ou planilha/linhas
    token_count  INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX ix_chunk_document ON doc_chunk(document_id, ord);

CREATE VIRTUAL TABLE fts_chunk USING fts5(
    text, content='doc_chunk', content_rowid='rid',
    tokenize = 'unicode61 remove_diacritics 2'
);
CREATE TRIGGER trg_chunk_ai AFTER INSERT ON doc_chunk BEGIN
    INSERT INTO fts_chunk(rowid, text) VALUES (new.rid, new.text);
END;
CREATE TRIGGER trg_chunk_ad AFTER DELETE ON doc_chunk BEGIN
    INSERT INTO fts_chunk(fts_chunk, rowid, text) VALUES ('delete', old.rid, old.text);
    DELETE FROM embedding WHERE owner_kind='chunk' AND owner_id=old.id;
END;

-- Trecho citado na resposta (sem FK: o trecho é recriado quando o arquivo muda).
ALTER TABLE message_source ADD COLUMN source_chunk_id TEXT;

-- Ligação de um documento a um projeto, conteúdo ou outro cadastro.
INSERT INTO rel_type(code, label_pt, inverse_code) VALUES
    ('attached_to', 'é documento de', 'has_attachment'),
    ('has_attachment', 'tem o documento', 'attached_to');
