-- ==============================================================================
-- Script Scheduling Service (SSS) - Script aditivo do CR-043 (documentos em HTML)
-- Para um banco v1 ja criado: inclui a funcionalidade VIEW_TECH_DOCS e o vinculo
-- com o ADMINISTRADOR. Nao apaga nem altera nada; pode rodar de novo.
-- Rode com autorizacao operacional e confira com o 99_validate_deploy_openrisow_tbsdev.sql.
-- Owner: openrisow
-- Prefixo: tbsdev_
-- ==============================================================================
SET DEFINE OFF;
SET SERVEROUTPUT ON;
WHENEVER SQLERROR EXIT FAILURE ROLLBACK;
WHENEVER OSERROR EXIT FAILURE ROLLBACK;

-- Funcionalidade VIEW_TECH_DOCS e vinculo com o ADMINISTRADOR
MERGE INTO openrisow.tbsdev_features dst
USING (SELECT 'VIEW_TECH_DOCS' AS code FROM DUAL) src
ON (dst.code = src.code)
WHEN MATCHED THEN
  UPDATE SET dst.name = UNISTR('Documenta\00E7\00E3o T\00E9cnica'),
             dst.module = 'ADMIN',
             dst.description = UNISTR('Ler a documenta\00E7\00E3o t\00E9cnica (README e AGENTS) na tela'),
             dst.active = 'Y',
             dst.updated_at = SYSDATE,
             dst.updated_by = 'SYSTEM:init_db'
  WHERE dst.active <> 'Y'
     OR dst.name <> UNISTR('Documenta\00E7\00E3o T\00E9cnica')
     OR dst.module <> 'ADMIN'
     OR dst.description <> UNISTR('Ler a documenta\00E7\00E3o t\00E9cnica (README e AGENTS) na tela')
WHEN NOT MATCHED THEN
  INSERT (id, code, module, name, description, active, created_at, created_by)
  VALUES (openrisow.sq_tbsdev_features.NEXTVAL, 'VIEW_TECH_DOCS', 'ADMIN', UNISTR('Documenta\00E7\00E3o T\00E9cnica'), UNISTR('Ler a documenta\00E7\00E3o t\00E9cnica (README e AGENTS) na tela'), 'Y', SYSDATE, 'SYSTEM:init_db');
MERGE INTO openrisow.tbsdev_profile_feature dst
USING (
  SELECT p.id AS profile_id, f.id AS feature_id
    FROM openrisow.tbsdev_profiles p, openrisow.tbsdev_features f
   WHERE p.name = 'ADMINISTRADOR' AND f.code = 'VIEW_TECH_DOCS'
) src
ON (dst.profile_id = src.profile_id AND dst.feature_id = src.feature_id)
WHEN NOT MATCHED THEN
  INSERT (id, profile_id, feature_id, created_at, created_by)
  VALUES (openrisow.sq_tbsdev_profile_feature.NEXTVAL, src.profile_id, src.feature_id, SYSDATE, 'SYSTEM:init_db');
COMMIT;

PROMPT Script aditivo do CR-043 concluido com sucesso!
EXIT;
