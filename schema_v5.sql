-- ============================================================
-- schema_v5.sql
-- Conciliacao de Reembolsos Jadlog
-- Estrutura nova. Banco vazio. NAO migra o banco antigo.
-- ============================================================
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- ------------------------------------------------------------
-- CONTROLE DE VERSAO
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS schema_info (
    versao      TEXT NOT NULL,
    aplicado_em TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ============================================================
-- ARQUIVO — identidade do conteudo
-- O UNIQUE na chave e o que impede o mesmo arquivo de entrar
-- duas vezes, mesmo que exista em pastas diferentes ou com
-- nome _1. Um conteudo = um registro.
-- ============================================================
CREATE TABLE arquivo (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    chave           TEXT    NOT NULL UNIQUE,      -- sha256 do conteudo
    tipo_documento  TEXT    NOT NULL,
        -- GUIA_FISCAL | COMPROVANTE_JADLOG | COMPROVANTE_REEMBOLSO
        -- | PLANILHA | DESCONHECIDO
    nome_original   TEXT,
    tamanho_bytes   INTEGER,
    data_criacao    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX ix_arquivo_tipo ON arquivo (tipo_documento);

-- ============================================================
-- ARQUIVO_CAMINHO — onde o conteudo esta no disco
-- O mesmo conteudo pode viver em varias pastas (pagamento que
-- cobre varias remessas). Fica em cada pasta, mas continua
-- sendo um unico arquivo acima.
-- ============================================================
CREATE TABLE arquivo_caminho (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    arquivo_id      INTEGER NOT NULL,
    caminho         TEXT    NOT NULL UNIQUE,
    numero_remessa  TEXT,
    data_visto      TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (arquivo_id) REFERENCES arquivo (id) ON DELETE CASCADE
);

CREATE INDEX ix_ac_remessa ON arquivo_caminho (numero_remessa);
CREATE INDEX ix_ac_arquivo ON arquivo_caminho (arquivo_id);

-- ============================================================
-- ARQUIVO_CAMPO — os campos lidos, um por linha
-- Substitui o campos_json. Sem isto a regra dos grupos nao
-- consegue ser escrita em SQL.
-- ============================================================
CREATE TABLE arquivo_campo (
    arquivo_id          INTEGER NOT NULL,
    campo               TEXT    NOT NULL,
    valor_texto         TEXT,
    valor_num           INTEGER,   -- centavos quando numerico
    valor_data          TEXT,      -- ISO: YYYY-MM-DD
    confianca           INTEGER,
    editado_manualmente INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (arquivo_id, campo),
    FOREIGN KEY (arquivo_id) REFERENCES arquivo (id) ON DELETE CASCADE
);

CREATE INDEX ix_campo_nome ON arquivo_campo (campo);

-- ============================================================
-- TIPO_CAMPO — a regra dos campos, em dados
-- BLOQUEIO      = valor e data. Falta disto gera tarefa.
-- IDENTIFICACAO = o resto. Falta disto NAO gera tarefa.
-- ============================================================
CREATE TABLE tipo_campo (
    tipo_documento TEXT NOT NULL,
    campo          TEXT NOT NULL,
    papel          TEXT NOT NULL,   -- BLOQUEIO | IDENTIFICACAO
    tipo_valor     TEXT NOT NULL,   -- NUMERO | DATA | TEXTO
    PRIMARY KEY (tipo_documento, campo)
);

INSERT INTO tipo_campo VALUES
  ('GUIA_FISCAL','valor_guia',            'BLOQUEIO','NUMERO'),
  ('GUIA_FISCAL','data_vencimento',       'BLOQUEIO','DATA'),
  ('GUIA_FISCAL','cnpj',                  'IDENTIFICACAO','TEXTO'),
  ('GUIA_FISCAL','numero_nf',             'IDENTIFICACAO','TEXTO'),
  ('GUIA_FISCAL','data_emissao',          'IDENTIFICACAO','DATA'),
  ('GUIA_FISCAL','numero_guia',           'IDENTIFICACAO','TEXTO'),

  ('COMPROVANTE_JADLOG','valor_pago_jadlog',      'BLOQUEIO','NUMERO'),
  ('COMPROVANTE_JADLOG','data_pagamento_jadlog',  'BLOQUEIO','DATA'),
  ('COMPROVANTE_JADLOG','cnpj_pagador',           'IDENTIFICACAO','TEXTO'),
  ('COMPROVANTE_JADLOG','beneficiario',           'IDENTIFICACAO','TEXTO'),
  ('COMPROVANTE_JADLOG','autenticacao',           'IDENTIFICACAO','TEXTO'),

  ('COMPROVANTE_REEMBOLSO','valor_reembolso',     'BLOQUEIO','NUMERO'),
  ('COMPROVANTE_REEMBOLSO','data_reembolso',      'BLOQUEIO','DATA'),
  ('COMPROVANTE_REEMBOLSO','cnpj_pagador',        'IDENTIFICACAO','TEXTO'),
  ('COMPROVANTE_REEMBOLSO','nome_pagador',        'IDENTIFICACAO','TEXTO');

-- ============================================================
-- REMESSA — guia e Jadlog sao 1:1 com a remessa
-- status_manual guarda a aprovacao humana (CONFERIDO).
-- E diferente de "tem os tres documentos".
-- ============================================================
CREATE TABLE remessa (
    numero_remessa      TEXT PRIMARY KEY,
    guia_arquivo_id     INTEGER,
    jadlog_arquivo_id   INTEGER,
    numero_nf           TEXT,
    status_manual       TEXT,       -- NULL | CONFERIDO | REVISAO_MANUAL
    observacao          TEXT,
    data_criacao        TEXT NOT NULL DEFAULT (datetime('now')),
    data_atualizacao    TEXT,
    FOREIGN KEY (guia_arquivo_id)   REFERENCES arquivo (id),
    FOREIGN KEY (jadlog_arquivo_id) REFERENCES arquivo (id)
);

CREATE INDEX ix_remessa_status ON remessa (status_manual);

-- ============================================================
-- COMPROVANTE — so o reembolso do cliente
-- O comprovante Jadlog nao entra aqui: e 1:1 com a guia.
-- valor em centavos, nunca float.
-- ============================================================
CREATE TABLE comprovante (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    arquivo_id      INTEGER NOT NULL UNIQUE,
    valor_centavos  INTEGER NOT NULL,
    data_pagamento  TEXT,           -- ISO: YYYY-MM-DD
    cnpj_pagador    TEXT,           -- informativo, nao e filtro de busca
    nome_pagador    TEXT,
    autenticacao    TEXT,
    estado          TEXT NOT NULL DEFAULT 'PENDENTE',
        -- PENDENTE | ALOCADO_PARCIAL | CONFIRMADO | IGNORADO
    data_criacao    TEXT NOT NULL DEFAULT (datetime('now')),
    data_atualizacao TEXT,
    FOREIGN KEY (arquivo_id) REFERENCES arquivo (id) ON DELETE CASCADE
);

CREATE INDEX ix_comprovante_estado ON comprovante (estado);
CREATE INDEX ix_comprovante_valor  ON comprovante (valor_centavos);

-- ============================================================
-- COMPROVANTE_REMESSA — quem paga quem
-- Um comprovante pode cobrir varias remessas.
-- Preenchida a mao hoje, pelo motor amanha: mesma tabela,
-- sem migracao quando a automacao entrar.
-- ============================================================
CREATE TABLE comprovante_remessa (
    comprovante_id          INTEGER NOT NULL,
    numero_remessa          TEXT    NOT NULL,
    valor_alocado_centavos  INTEGER NOT NULL,
    estado                  TEXT NOT NULL DEFAULT 'CONFIRMADA',
        -- CONFIRMADA | REJEITADA
    alocado_por             TEXT NOT NULL DEFAULT 'HUMANO',
        -- HUMANO | AUTO
    ancora_usada            TEXT,
        -- THREAD | DOC | CORPO | VALOR_UNICO | SOMA | HUMANO
    data_alocacao           TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (comprovante_id, numero_remessa),
    FOREIGN KEY (comprovante_id) REFERENCES comprovante (id) ON DELETE CASCADE,
    FOREIGN KEY (numero_remessa) REFERENCES remessa (numero_remessa)
);

CREATE INDEX ix_crem_remessa ON comprovante_remessa (numero_remessa, estado);

-- ============================================================
-- BACKUP: registro do que foi copiado, sem guardar o arquivo
-- ============================================================
CREATE TABLE backup_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    motivo      TEXT,
    caminho     TEXT,
    criado_em   TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ===========================================================SC
-- VIEWS
-- ============================================================

-- Campos de bloqueio ausentes, por arquivo
CREATE VIEW v_arquivo_bloqueio AS
SELECT a.id AS arquivo_id, a.tipo_documento, tc.campo, tc.tipo_valor
FROM arquivo a
JOIN tipo_campo tc
  ON tc.tipo_documento = a.tipo_documento
 AND tc.papel = 'BLOQUEIO'
LEFT JOIN arquivo_campo ac
  ON ac.arquivo_id = a.id AND ac.campo = tc.campo
WHERE ac.campo IS NULL
   OR (tc.tipo_valor = 'NUMERO' AND COALESCE(ac.valor_num, 0) = 0)
   OR (tc.tipo_valor = 'DATA'   AND ac.valor_data IS NULL)
   OR (tc.tipo_valor = 'TEXTO'  AND COALESCE(ac.valor_texto, '') = '');

-- Legibilidade de cada arquivo: OK ou ILEGIVEL
CREATE VIEW v_arquivo_estado AS
SELECT a.id AS arquivo_id,
       a.tipo_documento,
       CASE WHEN COUNT(b.campo) = 0 THEN 'OK' ELSE 'ILEGIVEL' END AS estado_leitura,
       GROUP_CONCAT(b.campo) AS campos_faltando
FROM arquivo a
LEFT JOIN v_arquivo_bloqueio b ON b.arquivo_id = a.id
GROUP BY a.id, a.tipo_documento;

-- Total recebido: conta por comprovante, NUNCA por remessa
CREATE VIEW v_recebido AS
SELECT COUNT(*)               AS qtd_comprovantes,
       COALESCE(SUM(valor_centavos), 0) AS total_centavos
FROM comprovante
WHERE estado = 'CONFIRMADO';

-- Conferencia: a soma alocada tem que fechar com o comprovante
CREATE VIEW v_comprovante_divergente AS
SELECT c.id,
       c.valor_centavos,
       COALESCE(SUM(cr.valor_alocado_centavos), 0) AS alocado_centavos,
       c.valor_centavos - COALESCE(SUM(cr.valor_alocado_centavos), 0) AS diferenca_centavos
FROM comprovante c
LEFT JOIN comprovante_remessa cr
  ON cr.comprovante_id = c.id AND cr.estado = 'CONFIRMADA'
WHERE c.estado <> 'IGNORADO'
GROUP BY c.id, c.valor_centavos
HAVING c.valor_centavos - COALESCE(SUM(cr.valor_alocado_centavos), 0) <> 0;

-- ============================================================
-- A REGRA DOS TRES GRUPOS
-- AGUARDANDO_CLIENTE  = falta so o reembolso. Espera, nao e erro.
-- PRECISA_ACAO        = falta guia/Jadlog, ou documento ilegivel.
-- COMPLETO            = os tres presentes e legiveis.
-- "Acao vence espera": ilegivel entra em acao mesmo que o
-- reembolso ainda nao tenha chegado.
-- ============================================================
CREATE VIEW v_remessa_estado AS
WITH base AS (
    SELECT r.numero_remessa,
           r.guia_arquivo_id,
           r.jadlog_arquivo_id,
           r.status_manual,
           (SELECT estado_leitura FROM v_arquivo_estado
             WHERE arquivo_id = r.guia_arquivo_id)   AS guia_estado,
           (SELECT estado_leitura FROM v_arquivo_estado
             WHERE arquivo_id = r.jadlog_arquivo_id) AS jadlog_estado,
           (SELECT COUNT(*) FROM comprovante_remessa cr
             WHERE cr.numero_remessa = r.numero_remessa
               AND cr.estado = 'CONFIRMADA')         AS qtd_reembolso,
           (SELECT COUNT(*) FROM comprovante_remessa cr
              JOIN comprovante c      ON c.id = cr.comprovante_id
              JOIN v_arquivo_estado va ON va.arquivo_id = c.arquivo_id
             WHERE cr.numero_remessa = r.numero_remessa
               AND cr.estado = 'CONFIRMADA'
               AND va.estado_leitura = 'ILEGIVEL')   AS qtd_reembolso_ilegivel
    FROM remessa r
)
SELECT numero_remessa,
       guia_arquivo_id,
       jadlog_arquivo_id,
       qtd_reembolso,
       status_manual,
       CASE
         WHEN guia_arquivo_id   IS NULL THEN 'PRECISA_ACAO'
         WHEN jadlog_arquivo_id IS NULL THEN 'PRECISA_ACAO'
         WHEN guia_estado   = 'ILEGIVEL' THEN 'PRECISA_ACAO'
         WHEN jadlog_estado = 'ILEGIVEL' THEN 'PRECISA_ACAO'
         WHEN qtd_reembolso > 0 AND qtd_reembolso_ilegivel > 0 THEN 'PRECISA_ACAO'
         WHEN qtd_reembolso = 0 THEN 'AGUARDANDO_CLIENTE'
         ELSE 'COMPLETO'
       END AS grupo,
       CASE
         WHEN guia_arquivo_id   IS NULL THEN 'Falta a guia fiscal'
         WHEN jadlog_arquivo_id IS NULL THEN 'Falta o comprovante Jadlog'
         WHEN guia_estado   = 'ILEGIVEL' THEN 'Guia ilegivel'
         WHEN jadlog_estado = 'ILEGIVEL' THEN 'Comprovante Jadlog ilegivel'
         WHEN qtd_reembolso > 0 AND qtd_reembolso_ilegivel > 0
              THEN 'Comprovante do cliente ilegivel'
         WHEN qtd_reembolso = 0 THEN 'Aguardando reembolso do cliente'
         ELSE NULL
       END AS motivo
FROM base;

-- ============================================================
-- PAINEL: contagem dos tres grupos em uma linha
-- ============================================================
CREATE VIEW v_painel AS
SELECT grupo,
       COUNT(*) AS qtd,
       SUM(CASE WHEN status_manual = 'CONFERIDO' THEN 1 ELSE 0 END) AS conferidas
FROM v_remessa_estado
GROUP BY grupo;

-- ============================================================
INSERT INTO schema_info (versao) VALUES ('v5');