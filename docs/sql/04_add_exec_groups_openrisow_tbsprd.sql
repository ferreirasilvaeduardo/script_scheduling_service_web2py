-- ==============================================================================
-- Script Scheduling Service (SSS) - Script aditivo do CR-042 (grupos de execucao)
-- Para um banco v1 de 20 tabelas: cria as tabelas 21 a 24 e a funcionalidade
-- MANAGE_EXEC_GROUPS. Nao apaga nem altera nada; pode rodar de novo.
-- Rode com autorizacao operacional e confira com o 99_validate_deploy_openrisow_tbsprd.sql.
-- Owner: openrisow
-- Prefixo: tbsprd_
-- ==============================================================================
SET DEFINE OFF;
SET SERVEROUTPUT ON;
WHENEVER SQLERROR EXIT FAILURE ROLLBACK;
WHENEVER OSERROR EXIT FAILURE ROLLBACK;

-- SEQUENCE sq_tbsprd_exec_groups
BEGIN
  EXECUTE IMMEDIATE 'CREATE SEQUENCE openrisow.sq_tbsprd_exec_groups START WITH 1 INCREMENT BY 1 CACHE 20 NOCYCLE';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- SEQUENCE sq_tbsprd_exec_group_steps
BEGIN
  EXECUTE IMMEDIATE 'CREATE SEQUENCE openrisow.sq_tbsprd_exec_group_steps START WITH 1 INCREMENT BY 1 CACHE 20 NOCYCLE';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- SEQUENCE sq_tbsprd_group_runs
BEGIN
  EXECUTE IMMEDIATE 'CREATE SEQUENCE openrisow.sq_tbsprd_group_runs START WITH 1 INCREMENT BY 1 CACHE 20 NOCYCLE';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- SEQUENCE sq_tbsprd_group_run_steps
BEGIN
  EXECUTE IMMEDIATE 'CREATE SEQUENCE openrisow.sq_tbsprd_group_run_steps START WITH 1 INCREMENT BY 1 CACHE 20 NOCYCLE';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- TABLE tbsprd_exec_groups
BEGIN
  EXECUTE IMMEDIATE 'CREATE TABLE openrisow.tbsprd_exec_groups (
    id NUMBER(10) NOT NULL,
    name VARCHAR2(60 CHAR) NOT NULL,
    description VARCHAR2(400 CHAR),
    active CHAR(1) DEFAULT ''Y'' NOT NULL,
    created_at DATE DEFAULT SYSDATE NOT NULL,
    created_by VARCHAR2(40 CHAR) NOT NULL,
    updated_at DATE,
    updated_by VARCHAR2(40 CHAR)
)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- TABLE tbsprd_exec_group_steps
BEGIN
  EXECUTE IMMEDIATE 'CREATE TABLE openrisow.tbsprd_exec_group_steps (
    id NUMBER(10) NOT NULL,
    group_id NUMBER(10) NOT NULL,
    step_order NUMBER(3) NOT NULL,
    script_id NUMBER(10) NOT NULL,
    environment VARCHAR2(30 CHAR) NOT NULL,
    on_failure VARCHAR2(10 CHAR) DEFAULT ''STOP'' NOT NULL,
    params_json VARCHAR2(4000 CHAR),
    created_at DATE DEFAULT SYSDATE NOT NULL,
    created_by VARCHAR2(40 CHAR) NOT NULL,
    updated_at DATE,
    updated_by VARCHAR2(40 CHAR)
)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- TABLE tbsprd_group_runs
BEGIN
  EXECUTE IMMEDIATE 'CREATE TABLE openrisow.tbsprd_group_runs (
    id NUMBER(10) NOT NULL,
    group_id NUMBER(10) NOT NULL,
    status VARCHAR2(15 CHAR) DEFAULT ''RUNNING'' NOT NULL,
    priority NUMBER(1) DEFAULT 2 NOT NULL,
    requested_by VARCHAR2(30 CHAR) NOT NULL,
    source_ip VARCHAR2(45 CHAR),
    current_step NUMBER(3) NOT NULL,
    step_count NUMBER(3) NOT NULL,
    started_at DATE DEFAULT SYSDATE NOT NULL,
    finished_at DATE,
    created_at DATE DEFAULT SYSDATE NOT NULL,
    created_by VARCHAR2(40 CHAR) NOT NULL,
    updated_at DATE,
    updated_by VARCHAR2(40 CHAR)
)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- TABLE tbsprd_group_run_steps
BEGIN
  EXECUTE IMMEDIATE 'CREATE TABLE openrisow.tbsprd_group_run_steps (
    id NUMBER(10) NOT NULL,
    run_id NUMBER(10) NOT NULL,
    step_order NUMBER(3) NOT NULL,
    script_id NUMBER(10) NOT NULL,
    environment VARCHAR2(30 CHAR) NOT NULL,
    on_failure VARCHAR2(10 CHAR) NOT NULL,
    submitted_params VARCHAR2(4000 CHAR) NOT NULL,
    ticket_id NUMBER(10),
    status VARCHAR2(15 CHAR) DEFAULT ''WAITING'' NOT NULL,
    created_at DATE DEFAULT SYSDATE NOT NULL,
    created_by VARCHAR2(40 CHAR) NOT NULL,
    updated_at DATE,
    updated_by VARCHAR2(40 CHAR)
)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT pk_tbsprd_exec_groups
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_exec_groups ADD CONSTRAINT pk_tbsprd_exec_groups PRIMARY KEY (id)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT uk_tbsprd_egr_name
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_exec_groups ADD CONSTRAINT uk_tbsprd_egr_name UNIQUE (name)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT ck_tbsprd_egr_active
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_exec_groups ADD CONSTRAINT ck_tbsprd_egr_active CHECK (active IN (''Y'', ''N''))';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT ck_tbsprd_egr_upd
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_exec_groups ADD CONSTRAINT ck_tbsprd_egr_upd CHECK ((updated_at IS NULL AND updated_by IS NULL) OR (updated_at IS NOT NULL AND updated_by IS NOT NULL))';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT pk_tbsprd_exec_group_steps
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_exec_group_steps ADD CONSTRAINT pk_tbsprd_exec_group_steps PRIMARY KEY (id)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT uk_tbsprd_egs_grp_ord
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_exec_group_steps ADD CONSTRAINT uk_tbsprd_egs_grp_ord UNIQUE (group_id, step_order)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT ck_tbsprd_egs_ord
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_exec_group_steps ADD CONSTRAINT ck_tbsprd_egs_ord CHECK (step_order >= 1)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT ck_tbsprd_egs_fail
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_exec_group_steps ADD CONSTRAINT ck_tbsprd_egs_fail CHECK (on_failure IN (''STOP'', ''CONTINUE''))';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT ck_tbsprd_egs_upd
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_exec_group_steps ADD CONSTRAINT ck_tbsprd_egs_upd CHECK ((updated_at IS NULL AND updated_by IS NULL) OR (updated_at IS NOT NULL AND updated_by IS NOT NULL))';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT pk_tbsprd_group_runs
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_runs ADD CONSTRAINT pk_tbsprd_group_runs PRIMARY KEY (id)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT ck_tbsprd_grn_stat
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_runs ADD CONSTRAINT ck_tbsprd_grn_stat CHECK (status IN (''RUNNING'',''SUCCESS'',''FAILED'',''CANCELLED''))';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT ck_tbsprd_grn_prio
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_runs ADD CONSTRAINT ck_tbsprd_grn_prio CHECK (priority BETWEEN 1 AND 4)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT ck_tbsprd_grn_step
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_runs ADD CONSTRAINT ck_tbsprd_grn_step CHECK (current_step >= 1 AND current_step <= step_count)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT ck_tbsprd_grn_upd
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_runs ADD CONSTRAINT ck_tbsprd_grn_upd CHECK ((updated_at IS NULL AND updated_by IS NULL) OR (updated_at IS NOT NULL AND updated_by IS NOT NULL))';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT pk_tbsprd_group_run_steps
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_run_steps ADD CONSTRAINT pk_tbsprd_group_run_steps PRIMARY KEY (id)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT uk_tbsprd_grs_run_ord
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_run_steps ADD CONSTRAINT uk_tbsprd_grs_run_ord UNIQUE (run_id, step_order)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT ck_tbsprd_grs_ord
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_run_steps ADD CONSTRAINT ck_tbsprd_grs_ord CHECK (step_order >= 1)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT ck_tbsprd_grs_fail
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_run_steps ADD CONSTRAINT ck_tbsprd_grs_fail CHECK (on_failure IN (''STOP'', ''CONTINUE''))';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT ck_tbsprd_grs_stat
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_run_steps ADD CONSTRAINT ck_tbsprd_grs_stat CHECK (status IN (''WAITING'',''QUEUED'',''SUCCESS'',''FAILED'',''CANCELLED''))';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT ck_tbsprd_grs_upd
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_run_steps ADD CONSTRAINT ck_tbsprd_grs_upd CHECK ((updated_at IS NULL AND updated_by IS NULL) OR (updated_at IS NOT NULL AND updated_by IS NOT NULL))';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT fk_tbsprd_egs_grp
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_exec_group_steps ADD CONSTRAINT fk_tbsprd_egs_grp FOREIGN KEY (group_id) REFERENCES openrisow.tbsprd_exec_groups (id) ON DELETE CASCADE';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT fk_tbsprd_egs_scr
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_exec_group_steps ADD CONSTRAINT fk_tbsprd_egs_scr FOREIGN KEY (script_id) REFERENCES openrisow.tbsprd_scripts (id)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT fk_tbsprd_egs_env
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_exec_group_steps ADD CONSTRAINT fk_tbsprd_egs_env FOREIGN KEY (environment) REFERENCES openrisow.tbsprd_environments (name)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT fk_tbsprd_grn_grp
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_runs ADD CONSTRAINT fk_tbsprd_grn_grp FOREIGN KEY (group_id) REFERENCES openrisow.tbsprd_exec_groups (id)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT fk_tbsprd_grn_usr
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_runs ADD CONSTRAINT fk_tbsprd_grn_usr FOREIGN KEY (requested_by) REFERENCES openrisow.tbsprd_users (login)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT fk_tbsprd_grs_run
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_run_steps ADD CONSTRAINT fk_tbsprd_grs_run FOREIGN KEY (run_id) REFERENCES openrisow.tbsprd_group_runs (id) ON DELETE CASCADE';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT fk_tbsprd_grs_scr
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_run_steps ADD CONSTRAINT fk_tbsprd_grs_scr FOREIGN KEY (script_id) REFERENCES openrisow.tbsprd_scripts (id)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT fk_tbsprd_grs_env
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_run_steps ADD CONSTRAINT fk_tbsprd_grs_env FOREIGN KEY (environment) REFERENCES openrisow.tbsprd_environments (name)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- CONSTRAINT fk_tbsprd_grs_tck
BEGIN
  EXECUTE IMMEDIATE 'ALTER TABLE openrisow.tbsprd_group_run_steps ADD CONSTRAINT fk_tbsprd_grs_tck FOREIGN KEY (ticket_id) REFERENCES openrisow.tbsprd_tickets (id) ON DELETE SET NULL';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- INDEX ix_tbsprd_egs_scr
BEGIN
  EXECUTE IMMEDIATE 'CREATE INDEX openrisow.ix_tbsprd_egs_scr ON openrisow.tbsprd_exec_group_steps (script_id)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- INDEX ix_tbsprd_egs_env
BEGIN
  EXECUTE IMMEDIATE 'CREATE INDEX openrisow.ix_tbsprd_egs_env ON openrisow.tbsprd_exec_group_steps (environment)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- INDEX ix_tbsprd_grn_grp
BEGIN
  EXECUTE IMMEDIATE 'CREATE INDEX openrisow.ix_tbsprd_grn_grp ON openrisow.tbsprd_group_runs (group_id)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- INDEX ix_tbsprd_grn_usr
BEGIN
  EXECUTE IMMEDIATE 'CREATE INDEX openrisow.ix_tbsprd_grn_usr ON openrisow.tbsprd_group_runs (requested_by)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- INDEX ix_tbsprd_grn_crt
BEGIN
  EXECUTE IMMEDIATE 'CREATE INDEX openrisow.ix_tbsprd_grn_crt ON openrisow.tbsprd_group_runs (created_at, id)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- INDEX ix_tbsprd_grn_run
BEGIN
  EXECUTE IMMEDIATE 'CREATE UNIQUE INDEX openrisow.ix_tbsprd_grn_run ON openrisow.tbsprd_group_runs ((CASE WHEN status = ''RUNNING'' THEN group_id END))';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- INDEX ix_tbsprd_grs_scr
BEGIN
  EXECUTE IMMEDIATE 'CREATE INDEX openrisow.ix_tbsprd_grs_scr ON openrisow.tbsprd_group_run_steps (script_id)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- INDEX ix_tbsprd_grs_env
BEGIN
  EXECUTE IMMEDIATE 'CREATE INDEX openrisow.ix_tbsprd_grs_env ON openrisow.tbsprd_group_run_steps (environment)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- INDEX ix_tbsprd_grs_tck
BEGIN
  EXECUTE IMMEDIATE 'CREATE INDEX openrisow.ix_tbsprd_grs_tck ON openrisow.tbsprd_group_run_steps (ticket_id)';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN
      RAISE;
    END IF;
END;
/

-- TRIGGER tr_tbsprd_egr_bi
-- ==============================================================================
-- TRIGGER: openrisow.tr_tbsprd_egr_bi
-- TABELA ALVO: openrisow.tbsprd_exec_groups
-- EVENTO: BEFORE INSERT ON openrisow.tbsprd_exec_groups FOR EACH ROW
-- FINALIDADE DE GOVERNANCA: Atribuicao automatica condicional de PK via sequence
-- openrisow.sq_tbsprd_exec_groups. Preserva ID explicitamente informado (migracoes/carga).
-- REGRA: AGENTS.md secao 4.2 e README secao 10.
-- ==============================================================================
CREATE OR REPLACE TRIGGER openrisow.tr_tbsprd_egr_bi
BEFORE INSERT ON openrisow.tbsprd_exec_groups
FOR EACH ROW
BEGIN
    IF :NEW.id IS NULL THEN
        SELECT openrisow.sq_tbsprd_exec_groups.NEXTVAL INTO :NEW.id FROM DUAL;
    END IF;
END;
/

-- TRIGGER tr_tbsprd_egs_bi
-- ==============================================================================
-- TRIGGER: openrisow.tr_tbsprd_egs_bi
-- TABELA ALVO: openrisow.tbsprd_exec_group_steps
-- EVENTO: BEFORE INSERT ON openrisow.tbsprd_exec_group_steps FOR EACH ROW
-- FINALIDADE DE GOVERNANCA: Atribuicao automatica condicional de PK via sequence
-- openrisow.sq_tbsprd_exec_group_steps. Preserva ID explicitamente informado (migracoes/carga).
-- REGRA: AGENTS.md secao 4.2 e README secao 10.
-- ==============================================================================
CREATE OR REPLACE TRIGGER openrisow.tr_tbsprd_egs_bi
BEFORE INSERT ON openrisow.tbsprd_exec_group_steps
FOR EACH ROW
BEGIN
    IF :NEW.id IS NULL THEN
        SELECT openrisow.sq_tbsprd_exec_group_steps.NEXTVAL INTO :NEW.id FROM DUAL;
    END IF;
END;
/

-- TRIGGER tr_tbsprd_grn_bi
-- ==============================================================================
-- TRIGGER: openrisow.tr_tbsprd_grn_bi
-- TABELA ALVO: openrisow.tbsprd_group_runs
-- EVENTO: BEFORE INSERT ON openrisow.tbsprd_group_runs FOR EACH ROW
-- FINALIDADE DE GOVERNANCA: Atribuicao automatica condicional de PK via sequence
-- openrisow.sq_tbsprd_group_runs. Preserva ID explicitamente informado (migracoes/carga).
-- REGRA: AGENTS.md secao 4.2 e README secao 10.
-- ==============================================================================
CREATE OR REPLACE TRIGGER openrisow.tr_tbsprd_grn_bi
BEFORE INSERT ON openrisow.tbsprd_group_runs
FOR EACH ROW
BEGIN
    IF :NEW.id IS NULL THEN
        SELECT openrisow.sq_tbsprd_group_runs.NEXTVAL INTO :NEW.id FROM DUAL;
    END IF;
END;
/

-- TRIGGER tr_tbsprd_grs_bi
-- ==============================================================================
-- TRIGGER: openrisow.tr_tbsprd_grs_bi
-- TABELA ALVO: openrisow.tbsprd_group_run_steps
-- EVENTO: BEFORE INSERT ON openrisow.tbsprd_group_run_steps FOR EACH ROW
-- FINALIDADE DE GOVERNANCA: Atribuicao automatica condicional de PK via sequence
-- openrisow.sq_tbsprd_group_run_steps. Preserva ID explicitamente informado (migracoes/carga).
-- REGRA: AGENTS.md secao 4.2 e README secao 10.
-- ==============================================================================
CREATE OR REPLACE TRIGGER openrisow.tr_tbsprd_grs_bi
BEFORE INSERT ON openrisow.tbsprd_group_run_steps
FOR EACH ROW
BEGIN
    IF :NEW.id IS NULL THEN
        SELECT openrisow.sq_tbsprd_group_run_steps.NEXTVAL INTO :NEW.id FROM DUAL;
    END IF;
END;
/

-- Comentarios
COMMENT ON TABLE openrisow.tbsprd_exec_groups IS 'Grupos de execucao: scripts que rodam em sequencia, cada passo como um ticket comum (CR-042)';
COMMENT ON COLUMN openrisow.tbsprd_exec_groups.id IS 'Identificador unico sequencial do grupo (chave primaria)';
COMMENT ON COLUMN openrisow.tbsprd_exec_groups.name IS 'Nome unico do grupo de execucao';
COMMENT ON COLUMN openrisow.tbsprd_exec_groups.description IS 'Finalidade do grupo, mostrada na tela';
COMMENT ON COLUMN openrisow.tbsprd_exec_groups.active IS 'Indicador de vigencia do grupo; inativo nao e disparado nem retomado (Y/N)';
COMMENT ON COLUMN openrisow.tbsprd_exec_groups.created_at IS 'Data e hora da criacao do registro no banco de dados (imutavel)';
COMMENT ON COLUMN openrisow.tbsprd_exec_groups.created_by IS 'Identificador do usuario ou servico responsavel pela criacao (imutavel)';
COMMENT ON COLUMN openrisow.tbsprd_exec_groups.updated_at IS 'Data e hora da ultima alteracao de negocio (nulo ate a primeira alteracao)';
COMMENT ON COLUMN openrisow.tbsprd_exec_groups.updated_by IS 'Identificador do usuario ou servico responsavel pela ultima alteracao';
COMMENT ON TABLE openrisow.tbsprd_exec_group_steps IS 'Passos ordenados de cada grupo de execucao: script, ambiente, regra de falha e respostas fixas';
COMMENT ON COLUMN openrisow.tbsprd_exec_group_steps.id IS 'Identificador unico sequencial do passo (chave primaria)';
COMMENT ON COLUMN openrisow.tbsprd_exec_group_steps.group_id IS 'Grupo ao qual o passo pertence';
COMMENT ON COLUMN openrisow.tbsprd_exec_group_steps.step_order IS 'Posicao do passo no grupo, de 1 em diante, sem buracos';
COMMENT ON COLUMN openrisow.tbsprd_exec_group_steps.script_id IS 'Script executado no passo';
COMMENT ON COLUMN openrisow.tbsprd_exec_group_steps.environment IS 'Ambiente em que o passo roda';
COMMENT ON COLUMN openrisow.tbsprd_exec_group_steps.on_failure IS 'O que fazer quando o passo falha: STOP encerra a execucao, CONTINUE segue para o proximo';
COMMENT ON COLUMN openrisow.tbsprd_exec_group_steps.params_json IS 'Respostas fixas do passo, no formato do params_json dos agendamentos';
COMMENT ON COLUMN openrisow.tbsprd_exec_group_steps.created_at IS 'Data e hora da criacao do registro no banco de dados (imutavel)';
COMMENT ON COLUMN openrisow.tbsprd_exec_group_steps.created_by IS 'Identificador do usuario ou servico responsavel pela criacao (imutavel)';
COMMENT ON COLUMN openrisow.tbsprd_exec_group_steps.updated_at IS 'Data e hora da ultima alteracao de negocio (nulo ate a primeira alteracao)';
COMMENT ON COLUMN openrisow.tbsprd_exec_group_steps.updated_by IS 'Identificador do usuario ou servico responsavel pela ultima alteracao';
COMMENT ON TABLE openrisow.tbsprd_group_runs IS 'Execucoes de grupo; uma em andamento por grupo, avancada pelo ciclo do orquestrador (CR-042)';
COMMENT ON COLUMN openrisow.tbsprd_group_runs.id IS 'Identificador unico sequencial da execucao (chave primaria)';
COMMENT ON COLUMN openrisow.tbsprd_group_runs.group_id IS 'Grupo executado';
COMMENT ON COLUMN openrisow.tbsprd_group_runs.status IS 'Situacao da execucao (RUNNING, SUCCESS, FAILED, CANCELLED)';
COMMENT ON COLUMN openrisow.tbsprd_group_runs.priority IS 'Prioridade dos tickets da execucao (1 a 4)';
COMMENT ON COLUMN openrisow.tbsprd_group_runs.requested_by IS 'Login de quem disparou; solicitante dos tickets da execucao';
COMMENT ON COLUMN openrisow.tbsprd_group_runs.source_ip IS 'IP de origem do disparo';
COMMENT ON COLUMN openrisow.tbsprd_group_runs.current_step IS 'Passo em andamento ou o ultimo que rodou';
COMMENT ON COLUMN openrisow.tbsprd_group_runs.step_count IS 'Numero de passos do snapshot da execucao';
COMMENT ON COLUMN openrisow.tbsprd_group_runs.started_at IS 'Data e hora do disparo ou da ultima retomada';
COMMENT ON COLUMN openrisow.tbsprd_group_runs.finished_at IS 'Data e hora do fim da execucao; limpa na retomada';
COMMENT ON COLUMN openrisow.tbsprd_group_runs.created_at IS 'Data e hora da criacao do registro no banco de dados (imutavel)';
COMMENT ON COLUMN openrisow.tbsprd_group_runs.created_by IS 'Identificador do usuario ou servico responsavel pela criacao (imutavel)';
COMMENT ON COLUMN openrisow.tbsprd_group_runs.updated_at IS 'Data e hora da ultima alteracao de negocio (nulo ate a primeira alteracao)';
COMMENT ON COLUMN openrisow.tbsprd_group_runs.updated_by IS 'Identificador do usuario ou servico responsavel pela ultima alteracao';
COMMENT ON TABLE openrisow.tbsprd_group_run_steps IS 'Passos de cada execucao de grupo, com o snapshot do disparo e o ticket atual do passo';
COMMENT ON COLUMN openrisow.tbsprd_group_run_steps.id IS 'Identificador unico sequencial do passo da execucao (chave primaria)';
COMMENT ON COLUMN openrisow.tbsprd_group_run_steps.run_id IS 'Execucao a qual o passo pertence';
COMMENT ON COLUMN openrisow.tbsprd_group_run_steps.step_order IS 'Posicao do passo na execucao';
COMMENT ON COLUMN openrisow.tbsprd_group_run_steps.script_id IS 'Script do passo, copiado do cadastro no disparo';
COMMENT ON COLUMN openrisow.tbsprd_group_run_steps.environment IS 'Ambiente do passo, copiado do cadastro no disparo';
COMMENT ON COLUMN openrisow.tbsprd_group_run_steps.on_failure IS 'Regra de falha do passo, copiada do cadastro no disparo (STOP ou CONTINUE)';
COMMENT ON COLUMN openrisow.tbsprd_group_run_steps.submitted_params IS 'Snapshot do passo compilado no disparo, copiado para o ticket na criacao';
COMMENT ON COLUMN openrisow.tbsprd_group_run_steps.ticket_id IS 'Ticket atual do passo; na retomada, o ticket novo';
COMMENT ON COLUMN openrisow.tbsprd_group_run_steps.status IS 'Situacao do passo (WAITING = nao rodou, QUEUED, SUCCESS, FAILED, CANCELLED)';
COMMENT ON COLUMN openrisow.tbsprd_group_run_steps.created_at IS 'Data e hora da criacao do registro no banco de dados (imutavel)';
COMMENT ON COLUMN openrisow.tbsprd_group_run_steps.created_by IS 'Identificador do usuario ou servico responsavel pela criacao (imutavel)';
COMMENT ON COLUMN openrisow.tbsprd_group_run_steps.updated_at IS 'Data e hora da ultima alteracao de negocio (nulo ate a primeira alteracao)';
COMMENT ON COLUMN openrisow.tbsprd_group_run_steps.updated_by IS 'Identificador do usuario ou servico responsavel pela ultima alteracao';

-- Funcionalidade MANAGE_EXEC_GROUPS e vinculo com o ADMINISTRADOR
MERGE INTO openrisow.tbsprd_features dst
USING (SELECT 'MANAGE_EXEC_GROUPS' AS code FROM DUAL) src
ON (dst.code = src.code)
WHEN MATCHED THEN
  UPDATE SET dst.name = UNISTR('Grupos de Execu\00E7\00E3o'),
             dst.module = 'ADMIN',
             dst.description = UNISTR('Cadastrar grupos de scripts que rodam em sequ\00EAncia, com a regra de falha de cada passo'),
             dst.active = 'Y',
             dst.updated_at = SYSDATE,
             dst.updated_by = 'SYSTEM:init_db'
  WHERE dst.active <> 'Y'
     OR dst.name <> UNISTR('Grupos de Execu\00E7\00E3o')
     OR dst.module <> 'ADMIN'
     OR dst.description <> UNISTR('Cadastrar grupos de scripts que rodam em sequ\00EAncia, com a regra de falha de cada passo')
WHEN NOT MATCHED THEN
  INSERT (id, code, module, name, description, active, created_at, created_by)
  VALUES (openrisow.sq_tbsprd_features.NEXTVAL, 'MANAGE_EXEC_GROUPS', 'ADMIN', UNISTR('Grupos de Execu\00E7\00E3o'), UNISTR('Cadastrar grupos de scripts que rodam em sequ\00EAncia, com a regra de falha de cada passo'), 'Y', SYSDATE, 'SYSTEM:init_db');
MERGE INTO openrisow.tbsprd_profile_feature dst
USING (
  SELECT p.id AS profile_id, f.id AS feature_id
    FROM openrisow.tbsprd_profiles p, openrisow.tbsprd_features f
   WHERE p.name = 'ADMINISTRADOR' AND f.code = 'MANAGE_EXEC_GROUPS'
) src
ON (dst.profile_id = src.profile_id AND dst.feature_id = src.feature_id)
WHEN NOT MATCHED THEN
  INSERT (id, profile_id, feature_id, created_at, created_by)
  VALUES (openrisow.sq_tbsprd_profile_feature.NEXTVAL, src.profile_id, src.feature_id, SYSDATE, 'SYSTEM:init_db');
COMMIT;

-- GRANTs das tabelas novas por papel (README secao 11.1)
-- papel web: conta nao informada; nenhum GRANT gerado
-- papel agent: conta nao informada; nenhum GRANT gerado

PROMPT Script aditivo do CR-042 concluido com sucesso!
EXIT;
