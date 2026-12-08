-- FASE 6: Central de Conteúdo. Calendário editorial, fluxo de produção configurável (10 etapas da
-- especificação §8.2), histórico de etapas/aprovações e arquivos por referência de caminho.

INSERT INTO workflow(id, applies_to, name, is_default, created_at) VALUES
    ('wf_content', 'content', 'Produção de conteúdo', 1, '2026-12-07T00:00:00Z');
INSERT INTO workflow_stage(id, workflow_id, code, label, color, sort_order, is_terminal) VALUES
    ('st_content_idea', 'wf_content', 'idea', 'Ideia', '#8B9BB4', 10, 0),
    ('st_content_planning', 'wf_content', 'planning', 'Planejamento', '#A0A7B4', 20, 0),
    ('st_content_script', 'wf_content', 'script', 'Roteiro', '#5BA8C9', 30, 0),
    ('st_content_production', 'wf_content', 'production', 'Em produção', '#F26A38', 40, 0),
    ('st_content_editing', 'wf_content', 'editing', 'Em edição', '#D9825B', 50, 0),
    ('st_content_review', 'wf_content', 'review', 'Em revisão', '#B58BD6', 60, 0),
    ('st_content_awaiting_approval', 'wf_content', 'awaiting_approval', 'Aguardando aprovação', '#E0A63A', 70, 0),
    ('st_content_approved', 'wf_content', 'approved', 'Aprovado', '#7C8CF0', 80, 0),
    ('st_content_scheduled', 'wf_content', 'scheduled', 'Agendado', '#4FA3A0', 90, 0),
    ('st_content_published', 'wf_content', 'published', 'Publicado', '#3FAE7A', 100, 1);

-- Título e descrição ficam em node (title, summary); o espaço em node.space_id.
-- Datas são locais: AAAA-MM-DD ou AAAA-MM-DDTHH:MM.
CREATE TABLE content_item (
    node_id          TEXT PRIMARY KEY REFERENCES node(id),
    client_org_id    TEXT REFERENCES node(id),
    project_id       TEXT REFERENCES node(id),
    owner_person_id  TEXT REFERENCES node(id),
    platform         TEXT NOT NULL DEFAULT '',
    format           TEXT NOT NULL DEFAULT '',
    content_type     TEXT NOT NULL DEFAULT '',
    script           TEXT NOT NULL DEFAULT '',
    caption          TEXT NOT NULL DEFAULT '',
    notes            TEXT NOT NULL DEFAULT '',
    planned_at       TEXT,
    publish_at       TEXT,
    published_at     TEXT,
    workflow_id      TEXT NOT NULL REFERENCES workflow(id),
    stage_id         TEXT NOT NULL REFERENCES workflow_stage(id)
);
CREATE INDEX ix_content_stage ON content_item(stage_id);
CREATE INDEX ix_content_client ON content_item(client_org_id);
CREATE INDEX ix_content_project ON content_item(project_id);
CREATE INDEX ix_content_publish ON content_item(publish_at);

CREATE TABLE content_stage_history (
    id          TEXT PRIMARY KEY,
    content_id  TEXT NOT NULL REFERENCES node(id),
    from_stage  TEXT REFERENCES workflow_stage(id),
    to_stage    TEXT NOT NULL REFERENCES workflow_stage(id),
    note        TEXT NOT NULL DEFAULT '',
    at          TEXT NOT NULL,
    by_actor    TEXT NOT NULL DEFAULT 'user'
);
CREATE INDEX ix_content_history ON content_stage_history(content_id, at);

-- Arquivos relacionados: só a referência ao caminho (o arquivo não é copiado nem lido).
CREATE TABLE content_file (
    id          TEXT PRIMARY KEY,
    content_id  TEXT NOT NULL REFERENCES node(id),
    path        TEXT NOT NULL,
    label       TEXT NOT NULL DEFAULT '',
    kind        TEXT NOT NULL DEFAULT 'other',
    created_by  TEXT NOT NULL DEFAULT 'user',
    created_at  TEXT NOT NULL,
    deleted_at  TEXT
);
CREATE INDEX ix_content_file ON content_file(content_id) WHERE deleted_at IS NULL;
