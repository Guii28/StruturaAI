-- FASE 5: produtividade. Tarefas e subtarefas, calendários, eventos, lembretes e sincronização externa.
-- Ver docs/01-MODELO-DE-DADOS.md. A descrição de tarefas e eventos fica em node.summary (busca textual).
-- Prazos e horários: instante em UTC (ISO 8601 com Z) ou, quando é só a data, AAAA-MM-DD (data local).

CREATE TABLE task (
    node_id           TEXT PRIMARY KEY REFERENCES node(id),
    parent_task_id    TEXT REFERENCES node(id),
    project_id        TEXT REFERENCES node(id),
    priority          TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('low','normal','high','urgent')),
    status            TEXT NOT NULL DEFAULT 'pending'
                      CHECK (status IN ('pending','in_progress','waiting','done','cancelled')),
    due_at            TEXT,
    due_tz            TEXT,
    due_is_date_only  INTEGER NOT NULL DEFAULT 1,
    completed_at      TEXT,
    recurrence_rule   TEXT,
    sort_order        INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX ix_task_status_due ON task(status, due_at);
CREATE INDEX ix_task_project ON task(project_id);
CREATE INDEX ix_task_parent ON task(parent_task_id);

CREATE TABLE calendar (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    color         TEXT NOT NULL DEFAULT '#F26A38',
    source        TEXT NOT NULL DEFAULT 'local' CHECK (source IN ('local','google')),
    account_id    TEXT,
    external_id   TEXT,
    read_only     INTEGER NOT NULL DEFAULT 0,
    sync_enabled  INTEGER NOT NULL DEFAULT 0,
    visible       INTEGER NOT NULL DEFAULT 1,
    is_default    INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);
CREATE UNIQUE INDEX ux_calendar_external ON calendar(source, external_id) WHERE external_id IS NOT NULL;

INSERT INTO calendar(id, name, color, source, is_default, created_at)
VALUES ('cal_local', 'Meu calendário', '#F26A38', 'local', 1, '2026-12-07T00:00:00Z');

CREATE TABLE event (
    node_id               TEXT PRIMARY KEY REFERENCES node(id),
    calendar_id           TEXT NOT NULL REFERENCES calendar(id),
    project_id            TEXT REFERENCES node(id),
    starts_at             TEXT NOT NULL,
    ends_at               TEXT NOT NULL,          -- dia inteiro: data final exclusiva
    all_day               INTEGER NOT NULL DEFAULT 0,
    tz                    TEXT NOT NULL,
    rrule                 TEXT,
    exdates               TEXT NOT NULL DEFAULT '[]',
    location              TEXT NOT NULL DEFAULT '',
    category              TEXT NOT NULL DEFAULT '',
    recurrence_parent_id  TEXT REFERENCES node(id),
    original_start        TEXT,
    external_id           TEXT,
    etag                  TEXT,
    dirty                 INTEGER NOT NULL DEFAULT 1,   -- alteração local ainda não enviada
    remote_deleted        INTEGER NOT NULL DEFAULT 0    -- exclusão já refletida no serviço externo
);
CREATE INDEX ix_event_calendar_start ON event(calendar_id, starts_at);
CREATE INDEX ix_event_external ON event(calendar_id, external_id);

CREATE TABLE reminder (
    id                TEXT PRIMARY KEY,
    target_id         TEXT NOT NULL REFERENCES node(id),
    minutes_before    INTEGER NOT NULL DEFAULT 0,
    fire_at           TEXT,                 -- próximo disparo em UTC; NULL = não há mais
    occurrence_start  TEXT,                 -- ocorrência a que o próximo disparo se refere
    channel           TEXT NOT NULL DEFAULT 'toast',
    status            TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','fired','dismissed')),
    snoozed_until     TEXT,
    created_at        TEXT NOT NULL
);
CREATE INDEX ix_reminder_fire ON reminder(status, fire_at);
CREATE INDEX ix_reminder_target ON reminder(target_id);

CREATE TABLE ext_sync_state (
    calendar_id          TEXT PRIMARY KEY REFERENCES calendar(id),
    sync_token           TEXT,
    last_full_sync_at    TEXT,
    last_incremental_at  TEXT,
    last_error           TEXT
);

CREATE TABLE sync_conflict (
    id               TEXT PRIMARY KEY,
    local_id         TEXT NOT NULL REFERENCES node(id),
    remote_snapshot  TEXT NOT NULL,
    local_snapshot   TEXT NOT NULL,
    detected_at      TEXT NOT NULL,
    resolution       TEXT CHECK (resolution IN ('local','remote')),
    resolved_at      TEXT
);
CREATE UNIQUE INDEX ux_sync_conflict_open ON sync_conflict(local_id) WHERE resolution IS NULL;

INSERT INTO rel_type(code, label_pt, inverse_code) VALUES
    ('involves', 'envolve', 'involved_in'),
    ('involved_in', 'está envolvido em', 'involves');
