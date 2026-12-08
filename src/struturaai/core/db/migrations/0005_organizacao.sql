-- FASE 4: organização. Setores, espaços, pessoas, empresas, contatos, campos personalizados,
-- fluxos de status configuráveis e projetos. Ver docs/01-MODELO-DE-DADOS.md §3.3 e §3.4.

CREATE TABLE sector (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    description  TEXT,
    color        TEXT,
    icon         TEXT,
    sort_order   INTEGER NOT NULL DEFAULT 0,
    archived     INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    deleted_at   TEXT
);

-- Espaço: um nó (aparece no grafo). entity_id = empresa, cliente ou projeto que o espaço representa.
CREATE TABLE space (
    node_id          TEXT PRIMARY KEY REFERENCES node(id),
    sector_id        TEXT REFERENCES sector(id),
    kind             TEXT NOT NULL DEFAULT 'other'
                     CHECK (kind IN ('client','company','project','personal','study','group','other')),
    parent_space_id  TEXT REFERENCES node(id),
    entity_id        TEXT REFERENCES node(id),
    notes            TEXT NOT NULL DEFAULT '',
    color            TEXT,
    sort_order       INTEGER NOT NULL DEFAULT 0,
    archived         INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX ix_space_sector ON space(sector_id);
CREATE INDEX ix_space_entity ON space(entity_id);

CREATE TABLE person (
    node_id      TEXT PRIMARY KEY REFERENCES node(id),
    given_name   TEXT,
    family_name  TEXT,
    category     TEXT,
    notes        TEXT NOT NULL DEFAULT ''
);

CREATE TABLE organization (
    node_id     TEXT PRIMARY KEY REFERENCES node(id),
    legal_name  TEXT,
    trade_name  TEXT,
    category    TEXT,
    is_client   INTEGER NOT NULL DEFAULT 0,
    notes       TEXT NOT NULL DEFAULT ''
);

CREATE TABLE contact_point (
    id          TEXT PRIMARY KEY,
    owner_id    TEXT NOT NULL REFERENCES node(id),
    kind        TEXT NOT NULL CHECK (kind IN ('phone','email','address','site','social','other')),
    value       TEXT NOT NULL,
    label       TEXT,
    is_primary  INTEGER NOT NULL DEFAULT 0,
    created_by  TEXT NOT NULL DEFAULT 'user',
    locked      INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    deleted_at  TEXT
);
CREATE INDEX ix_contact_owner ON contact_point(owner_id) WHERE deleted_at IS NULL;

CREATE TABLE custom_field_def (
    id               TEXT PRIMARY KEY,
    applies_to_type  TEXT NOT NULL,
    key              TEXT NOT NULL,
    label            TEXT NOT NULL,
    data_type        TEXT NOT NULL DEFAULT 'text'
                     CHECK (data_type IN ('text','number','date','choice','bool','url')),
    options          TEXT NOT NULL DEFAULT '[]',
    sort_order       INTEGER NOT NULL DEFAULT 0,
    created_at       TEXT NOT NULL,
    deleted_at       TEXT
);
CREATE UNIQUE INDEX ux_custom_field_key ON custom_field_def(applies_to_type, key) WHERE deleted_at IS NULL;

CREATE TABLE custom_field_value (
    node_id     TEXT NOT NULL REFERENCES node(id),
    field_id    TEXT NOT NULL REFERENCES custom_field_def(id),
    value       TEXT NOT NULL,              -- JSON
    updated_by  TEXT NOT NULL DEFAULT 'user',
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (node_id, field_id)
);

-- Fluxos de status configuráveis (projetos aqui; conteúdo e tarefas usam a mesma tabela nas suas fases).
CREATE TABLE workflow (
    id          TEXT PRIMARY KEY,
    applies_to  TEXT NOT NULL CHECK (applies_to IN ('project','content','task')),
    name        TEXT NOT NULL,
    is_default  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);

CREATE TABLE workflow_stage (
    id           TEXT PRIMARY KEY,
    workflow_id  TEXT NOT NULL REFERENCES workflow(id),
    code         TEXT NOT NULL,
    label        TEXT NOT NULL,
    color        TEXT,
    sort_order   INTEGER NOT NULL DEFAULT 0,
    is_terminal  INTEGER NOT NULL DEFAULT 0,
    archived     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX ix_stage_workflow ON workflow_stage(workflow_id, sort_order);

CREATE TABLE project (
    node_id        TEXT PRIMARY KEY REFERENCES node(id),
    workflow_id    TEXT REFERENCES workflow(id),
    stage_id       TEXT REFERENCES workflow_stage(id),
    priority       TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('low','normal','high','urgent')),
    start_date     TEXT,                    -- AAAA-MM-DD (data local)
    due_date       TEXT,                    -- AAAA-MM-DD (data local)
    client_org_id  TEXT REFERENCES node(id),
    sort_order     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX ix_project_stage ON project(stage_id);
CREATE INDEX ix_project_client ON project(client_org_id);

-- Sugestões de criar espaço para um cliente ou projeto citado nas conversas (nunca criado sozinho).
CREATE TABLE space_suggestion (
    id           TEXT PRIMARY KEY,
    entity_id    TEXT NOT NULL REFERENCES node(id),
    kind         TEXT NOT NULL,
    reason       TEXT,
    status       TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','accepted','dismissed')),
    created_at   TEXT NOT NULL,
    resolved_at  TEXT
);
CREATE UNIQUE INDEX ux_space_suggestion_entity ON space_suggestion(entity_id);

INSERT INTO workflow(id, applies_to, name, is_default, created_at) VALUES
    ('wf_project', 'project', 'Projetos', 1, '2026-12-07T00:00:00Z');
INSERT INTO workflow_stage(id, workflow_id, code, label, color, sort_order, is_terminal) VALUES
    ('st_project_planning', 'wf_project', 'planning', 'Planejamento', '#8B9BB4', 10, 0),
    ('st_project_not_started', 'wf_project', 'not_started', 'Não iniciado', '#A0A7B4', 20, 0),
    ('st_project_in_progress', 'wf_project', 'in_progress', 'Em andamento', '#F26A38', 30, 0),
    ('st_project_waiting', 'wf_project', 'waiting', 'Aguardando terceiros', '#E0A63A', 40, 0),
    ('st_project_approval', 'wf_project', 'approval', 'Em aprovação', '#7C8CF0', 50, 0),
    ('st_project_done', 'wf_project', 'done', 'Concluído', '#3FAE7A', 60, 1),
    ('st_project_archived', 'wf_project', 'archived', 'Arquivado', '#6B7385', 70, 1);

INSERT INTO rel_type(code, label_pt, inverse_code) VALUES
    ('space_of', 'é o espaço de', 'has_space'),
    ('has_space', 'tem o espaço', 'space_of'),
    ('in_space', 'está no espaço', 'space_includes'),
    ('space_includes', 'inclui', 'in_space');

-- Toda pessoa, empresa e projeto do grafo tem a sua linha tipada, inclusive os criados pela memória.
INSERT INTO person(node_id) SELECT id FROM node WHERE type = 'person';
INSERT INTO organization(node_id) SELECT id FROM node WHERE type = 'organization';
INSERT INTO project(node_id, workflow_id, stage_id)
    SELECT id, 'wf_project', 'st_project_planning' FROM node WHERE type = 'project';

CREATE TRIGGER trg_node_typed_ai AFTER INSERT ON node BEGIN
    INSERT OR IGNORE INTO person(node_id) SELECT new.id WHERE new.type = 'person';
    INSERT OR IGNORE INTO organization(node_id) SELECT new.id WHERE new.type = 'organization';
    INSERT OR IGNORE INTO project(node_id, workflow_id, stage_id)
        SELECT new.id, w.id, (SELECT s.id FROM workflow_stage s WHERE s.workflow_id = w.id AND s.archived = 0
                              ORDER BY s.sort_order LIMIT 1)
        FROM workflow w WHERE new.type = 'project' AND w.applies_to = 'project' AND w.is_default = 1;
END;
CREATE TRIGGER trg_node_typed_au AFTER UPDATE OF type ON node BEGIN
    INSERT OR IGNORE INTO person(node_id) SELECT new.id WHERE new.type = 'person';
    INSERT OR IGNORE INTO organization(node_id) SELECT new.id WHERE new.type = 'organization';
    INSERT OR IGNORE INTO project(node_id, workflow_id, stage_id)
        SELECT new.id, w.id, (SELECT s.id FROM workflow_stage s WHERE s.workflow_id = w.id AND s.archived = 0
                              ORDER BY s.sort_order LIMIT 1)
        FROM workflow w WHERE new.type = 'project' AND w.applies_to = 'project' AND w.is_default = 1;
END;
