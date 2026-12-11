SET DEFINE OFF;
SET SERVEROUTPUT ON;
WHENEVER SQLERROR EXIT FAILURE ROLLBACK;
WHENEVER OSERROR EXIT FAILURE ROLLBACK;

-- ==============================================================================
-- FASE 2 (CORTE LIMPO): REMOCAO DE ENTRADAS LEGADAS E CRIACAO DE UPLOAD_DIRS
-- Owner: OPENRISOW | Prefixo: tbsprd_
-- ==============================================================================

PROMPT 1/4 Removendo tabelas e sequences legadas de Entradas...
BEGIN
    EXECUTE IMMEDIATE 'DROP TABLE OPENRISOW.tbsprd_input_delivery CASCADE CONSTRAINTS PURGE';
EXCEPTION WHEN OTHERS THEN
    IF SQLCODE != -942 THEN RAISE; END IF;
END;
/
BEGIN
    EXECUTE IMMEDIATE 'DROP SEQUENCE OPENRISOW.sq_tbsprd_input_delivery';
EXCEPTION WHEN OTHERS THEN
    IF SQLCODE != -2289 THEN RAISE; END IF;
END;
/
BEGIN
    EXECUTE IMMEDIATE 'DROP TABLE OPENRISOW.tbsprd_input_listing CASCADE CONSTRAINTS PURGE';
EXCEPTION WHEN OTHERS THEN
    IF SQLCODE != -942 THEN RAISE; END IF;
END;
/
BEGIN
    EXECUTE IMMEDIATE 'DROP SEQUENCE OPENRISOW.sq_tbsprd_input_listing';
EXCEPTION WHEN OTHERS THEN
    IF SQLCODE != -2289 THEN RAISE; END IF;
END;
/
BEGIN
    EXECUTE IMMEDIATE 'DROP TABLE OPENRISOW.tbsprd_input_upload CASCADE CONSTRAINTS PURGE';
EXCEPTION WHEN OTHERS THEN
    IF SQLCODE != -942 THEN RAISE; END IF;
END;
/
BEGIN
    EXECUTE IMMEDIATE 'DROP SEQUENCE OPENRISOW.sq_tbsprd_input_upload';
EXCEPTION WHEN OTHERS THEN
    IF SQLCODE != -2289 THEN RAISE; END IF;
END;
/

PROMPT 2/4 Removendo permissoes legadas (UPLOAD_INPUT, FILES_UPLOAD, FILES_DOWNLOAD)...
DELETE FROM OPENRISOW.tbsprd_profile_feature WHERE feature_id IN (
    SELECT id FROM OPENRISOW.tbsprd_features WHERE code IN ('UPLOAD_INPUT', 'FILES_UPLOAD', 'FILES_DOWNLOAD')
);
DELETE FROM OPENRISOW.tbsprd_features WHERE code IN ('UPLOAD_INPUT', 'FILES_UPLOAD', 'FILES_DOWNLOAD');

PROMPT 3/4 Criando tabela, sequence, constraints e comentarios de upload_dirs...
CREATE SEQUENCE OPENRISOW.sq_tbsprd_upload_dirs START WITH 1 INCREMENT BY 1 CACHE 20 NOCYCLE;

CREATE TABLE OPENRISOW.tbsprd_upload_dirs (
    id NUMBER(10) NOT NULL,
    code VARCHAR2(500 CHAR) NOT NULL,
    name VARCHAR2(80 CHAR) NOT NULL,
    path VARCHAR2(500 CHAR) NOT NULL,
    allow_upload CHAR(1) DEFAULT 'Y' NOT NULL,
    allow_download CHAR(1) DEFAULT 'Y' NOT NULL,
    allow_delete CHAR(1) DEFAULT 'N' NOT NULL,
    active CHAR(1) DEFAULT 'Y' NOT NULL,
    created_at DATE DEFAULT SYSDATE NOT NULL,
    created_by VARCHAR2(40 CHAR) NOT NULL,
    updated_at DATE,
    updated_by VARCHAR2(40 CHAR)
);

ALTER TABLE OPENRISOW.tbsprd_upload_dirs ADD CONSTRAINT pk_tbsprd_upload_dirs PRIMARY KEY (id);

ALTER TABLE OPENRISOW.tbsprd_upload_dirs ADD CONSTRAINT uk_tbsprd_upl_code UNIQUE (code);

ALTER TABLE OPENRISOW.tbsprd_upload_dirs ADD CONSTRAINT ck_tbsprd_upl_code CHECK (REGEXP_LIKE(code, '^[A-Z][A-Z0-9_]+$') AND LENGTH(code) <= 500);

ALTER TABLE OPENRISOW.tbsprd_upload_dirs ADD CONSTRAINT ck_tbsprd_upl_upl CHECK (allow_upload IN ('Y', 'N'));

ALTER TABLE OPENRISOW.tbsprd_upload_dirs ADD CONSTRAINT ck_tbsprd_upl_dnl CHECK (allow_download IN ('Y', 'N'));

ALTER TABLE OPENRISOW.tbsprd_upload_dirs ADD CONSTRAINT ck_tbsprd_upl_del CHECK (allow_delete IN ('Y', 'N'));

ALTER TABLE OPENRISOW.tbsprd_upload_dirs ADD CONSTRAINT ck_tbsprd_upl_active CHECK (active IN ('Y', 'N'));

ALTER TABLE OPENRISOW.tbsprd_upload_dirs ADD CONSTRAINT ck_tbsprd_upl_upd CHECK ((updated_at IS NULL AND updated_by IS NULL) OR (updated_at IS NOT NULL AND updated_by IS NOT NULL));

CREATE INDEX OPENRISOW.ix_tbsprd_upl_active ON OPENRISOW.tbsprd_upload_dirs (active, code);

-- ==============================================================================
-- TRIGGER: OPENRISOW.tr_tbsprd_upl_bi
-- TABELA ALVO: OPENRISOW.tbsprd_upload_dirs
-- EVENTO: BEFORE INSERT ON OPENRISOW.tbsprd_upload_dirs FOR EACH ROW
-- FINALIDADE DE GOVERNANCA: Atribuicao automatica condicional de PK via sequence
-- OPENRISOW.sq_tbsprd_upload_dirs. Preserva ID explicitamente informado (migracoes/carga).
-- REGRA: AGENTS.md secao 4.2 e README secao 10.
-- ==============================================================================
CREATE OR REPLACE TRIGGER OPENRISOW.tr_tbsprd_upl_bi
BEFORE INSERT ON OPENRISOW.tbsprd_upload_dirs
FOR EACH ROW
BEGIN
    IF :NEW.id IS NULL THEN
        SELECT OPENRISOW.sq_tbsprd_upload_dirs.NEXTVAL INTO :NEW.id FROM DUAL;
    END IF;
END;

COMMENT ON TABLE OPENRISOW.tbsprd_upload_dirs IS 'Diretorios fisicos de Upload em disco gerenciados pela interface Web e injetados no sss_context.env (Fase 2)';
COMMENT ON COLUMN OPENRISOW.tbsprd_upload_dirs.id IS 'Identificador unico sequencial do diretorio de Upload (chave primaria)';
COMMENT ON COLUMN OPENRISOW.tbsprd_upload_dirs.code IS 'Codigo POSIX unico em maiusculas (ex.: CARGA_FISCAL), usado em SSS_UPLOAD_<CODE>_DIR';
COMMENT ON COLUMN OPENRISOW.tbsprd_upload_dirs.name IS 'Nome de exibicao do diretorio na interface Web';
COMMENT ON COLUMN OPENRISOW.tbsprd_upload_dirs.path IS 'Caminho fisico em disco (ou relativo a shared_base_dir resolvido no cadastro)';
COMMENT ON COLUMN OPENRISOW.tbsprd_upload_dirs.allow_upload IS 'Permite enviar arquivos e criar subpastas no explorador (Y/N)';
COMMENT ON COLUMN OPENRISOW.tbsprd_upload_dirs.allow_download IS 'Permite baixar arquivos e subpastas compactadas em zip (Y/N)';
COMMENT ON COLUMN OPENRISOW.tbsprd_upload_dirs.allow_delete IS 'Permite excluir arquivos e subpastas no explorador (Y/N)';
COMMENT ON COLUMN OPENRISOW.tbsprd_upload_dirs.active IS 'Indicador de vigencia do diretorio (Y=Ativo, N=Inativo)';
COMMENT ON COLUMN OPENRISOW.tbsprd_upload_dirs.created_at IS 'Data e hora da criacao do registro no banco de dados (imutavel)';
COMMENT ON COLUMN OPENRISOW.tbsprd_upload_dirs.created_by IS 'Identificador do usuario ou servico responsavel pela criacao (imutavel)';
COMMENT ON COLUMN OPENRISOW.tbsprd_upload_dirs.updated_at IS 'Data e hora da ultima alteracao de negocio (nulo ate a primeira alteracao)';
COMMENT ON COLUMN OPENRISOW.tbsprd_upload_dirs.updated_by IS 'Identificador do usuario ou servico responsavel pela ultima alteracao';

PROMPT 4/4 Cadastrando funcionalidades UPLOAD_ACCESS e MANAGE_UPLOAD_DIRS...
MERGE INTO OPENRISOW.tbsprd_features tgt
USING (SELECT 'UPLOAD_ACCESS' AS code FROM DUAL) src
ON (tgt.code = src.code)
WHEN MATCHED THEN UPDATE SET
    tgt.name = 'Upload de Arquivos',
    tgt.module = 'OPERATION',
    tgt.description = UNISTR('Acessar o explorador de diret\00F3rios de Upload em disco (enviar, baixar, criar pastas e excluir conforme cadastro)'),
    tgt.active = 'Y',
    tgt.updated_at = SYSDATE,
    tgt.updated_by = 'SYSTEM:seed'
WHEN NOT MATCHED THEN INSERT
    (id, code, name, module, description, active, created_at, created_by)
VALUES
    (OPENRISOW.sq_tbsprd_features.NEXTVAL, 'UPLOAD_ACCESS', 'Upload de Arquivos', 'OPERATION', UNISTR('Acessar o explorador de diret\00F3rios de Upload em disco (enviar, baixar, criar pastas e excluir conforme cadastro)'), 'Y', SYSDATE, 'SYSTEM:seed');

INSERT INTO OPENRISOW.tbsprd_profile_feature (id, profile_id, feature_id, created_at, created_by)
SELECT OPENRISOW.sq_tbsprd_profile_feature.NEXTVAL, p.id, f.id, SYSDATE, 'SYSTEM:seed'
FROM OPENRISOW.tbsprd_profiles p, OPENRISOW.tbsprd_features f
WHERE p.name = 'ADMINISTRADOR' AND f.code = 'UPLOAD_ACCESS'
  AND NOT EXISTS (
      SELECT 1 FROM OPENRISOW.tbsprd_profile_feature pf WHERE pf.profile_id = p.id AND pf.feature_id = f.id
  );

MERGE INTO OPENRISOW.tbsprd_features tgt
USING (SELECT 'MANAGE_UPLOAD_DIRS' AS code FROM DUAL) src
ON (tgt.code = src.code)
WHEN MATCHED THEN UPDATE SET
    tgt.name = UNISTR('Diret\00F3rios de Upload'),
    tgt.module = 'ADMIN',
    tgt.description = UNISTR('Cadastrar e gerenciar diret\00F3rios f\00EDsicos de Upload em disco'),
    tgt.active = 'Y',
    tgt.updated_at = SYSDATE,
    tgt.updated_by = 'SYSTEM:seed'
WHEN NOT MATCHED THEN INSERT
    (id, code, name, module, description, active, created_at, created_by)
VALUES
    (OPENRISOW.sq_tbsprd_features.NEXTVAL, 'MANAGE_UPLOAD_DIRS', UNISTR('Diret\00F3rios de Upload'), 'ADMIN', UNISTR('Cadastrar e gerenciar diret\00F3rios f\00EDsicos de Upload em disco'), 'Y', SYSDATE, 'SYSTEM:seed');

INSERT INTO OPENRISOW.tbsprd_profile_feature (id, profile_id, feature_id, created_at, created_by)
SELECT OPENRISOW.sq_tbsprd_profile_feature.NEXTVAL, p.id, f.id, SYSDATE, 'SYSTEM:seed'
FROM OPENRISOW.tbsprd_profiles p, OPENRISOW.tbsprd_features f
WHERE p.name = 'ADMINISTRADOR' AND f.code = 'MANAGE_UPLOAD_DIRS'
  AND NOT EXISTS (
      SELECT 1 FROM OPENRISOW.tbsprd_profile_feature pf WHERE pf.profile_id = p.id AND pf.feature_id = f.id
  );

COMMIT;
PROMPT Corte limpo da Fase 2 (tbsprd_upload_dirs) concluido com sucesso!
EXIT;
