-- FASE 3: relações que a extração automática usa com frequência em português.
INSERT INTO rel_type(code, label_pt, inverse_code) VALUES
    ('owns', 'é dono de', 'owned_by'),
    ('owned_by', 'pertence a', 'owns'),
    ('family_of', 'é parente de', 'family_of'),
    ('partner_of', 'é sócio de', 'partner_of');
