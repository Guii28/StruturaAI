-- FASE 2: Gerenciador de Inteligência, central de permissões e auditoria das ações.

-- Perfil de cada função da IA. Campo nulo = usa o valor geral (Configurações > Modelos Ollama).
CREATE TABLE ai_function_profile (
    function          TEXT PRIMARY KEY,
    model             TEXT,
    fallback_model    TEXT,
    temperature       REAL,
    top_p             REAL,
    num_ctx           INTEGER,
    instructions      TEXT,
    extra_params      TEXT NOT NULL DEFAULT '{}',
    last_test_at      TEXT,
    last_test_ok      INTEGER,
    last_test_detail  TEXT,
    updated_at        TEXT NOT NULL
);

-- Regras da central de permissões. Categoria sem linha = padrão definido no código.
CREATE TABLE permission_policy (
    category    TEXT PRIMARY KEY,
    mode        TEXT NOT NULL CHECK (mode IN ('allow','confirm','block')),
    updated_at  TEXT NOT NULL,
    updated_by  TEXT NOT NULL DEFAULT 'user'
);

-- Auditoria: descrição legível, erro e fim de cada ação.
ALTER TABLE operation ADD COLUMN label TEXT;
ALTER TABLE operation ADD COLUMN error TEXT;
ALTER TABLE operation ADD COLUMN finished_at TEXT;
CREATE INDEX ix_operation_conversation ON operation(conversation_id, created_at);
