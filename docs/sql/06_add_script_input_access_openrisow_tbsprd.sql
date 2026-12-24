-- ==============================================================================
-- Script Scheduling Service (SSS) - Script aditivo (Entradas de Scripts)
-- Para um banco v1 ja criado: inclui a funcionalidade SCRIPT_INPUT_ACCESS e o
-- vinculo com o ADMINISTRADOR. Nao apaga nem altera nada; pode rodar de novo.
-- Rode com autorizacao operacional e confira com o 99_validate_deploy_openrisow_tbsprd.sql.
-- Owner: openrisow
-- Prefixo: tbsprd_
-- ==============================================================================
SET DEFINE OFF;
SET SERVEROUTPUT ON;
WHENEVER SQLERROR EXIT FAILURE ROLLBACK;
WHENEVER OSERROR EXIT FAILURE ROLLBACK;

-- Funcionalidade SCRIPT_INPUT_ACCESS e vinculo com o ADMINISTRADOR
MERGE INTO openrisow.tbsprd_features dst
USING (SELECT 'SCRIPT_INPUT_ACCESS' AS code FROM DUAL) src
ON (dst.code = src.code)
WHEN MATCHED THEN
  UPDATE SET dst.name = 'Entradas de Scripts',
             dst.module = 'OPERATION',
             dst.description = 'Acessar o explorador de arquivos de entrada dos scripts liberados ao perfil',
             dst.active = 'Y',
             dst.updated_at = SYSDATE,
             dst.updated_by = 'SYSTEM:init_db'
  WHERE dst.active <> 'Y'
     OR dst.name <> 'Entradas de Scripts'
     OR dst.module <> 'OPERATION'
     OR dst.description <> 'Acessar o explorador de arquivos de entrada dos scripts liberados ao perfil'
WHEN NOT MATCHED THEN
  INSERT (id, code, module, name, description, active, created_at, created_by)
  VALUES (openrisow.sq_tbsprd_features.NEXTVAL, 'SCRIPT_INPUT_ACCESS', 'OPERATION', 'Entradas de Scripts', 'Acessar o explorador de arquivos de entrada dos scripts liberados ao perfil', 'Y', SYSDATE, 'SYSTEM:init_db');
MERGE INTO openrisow.tbsprd_profile_feature dst
USING (
  SELECT p.id AS profile_id, f.id AS feature_id
    FROM openrisow.tbsprd_profiles p, openrisow.tbsprd_features f
   WHERE p.name = 'ADMINISTRADOR' AND f.code = 'SCRIPT_INPUT_ACCESS'
) src
ON (dst.profile_id = src.profile_id AND dst.feature_id = src.feature_id)
WHEN NOT MATCHED THEN
  INSERT (id, profile_id, feature_id, created_at, created_by)
  VALUES (openrisow.sq_tbsprd_profile_feature.NEXTVAL, src.profile_id, src.feature_id, SYSDATE, 'SYSTEM:init_db');
COMMIT;

PROMPT Script aditivo de Entradas de Scripts concluido com sucesso!
EXIT;
