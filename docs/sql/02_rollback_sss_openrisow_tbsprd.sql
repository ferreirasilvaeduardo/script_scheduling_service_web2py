-- ==============================================================================
-- Script Scheduling Service (SSS) - Rollback / Desinstalacao Oracle 11gR2+
-- Gerado automaticamente a partir do registro sql_ident.py
-- Owner: openrisow
-- Prefixo: tbsprd_
-- ==============================================================================
SET DEFINE OFF;
SET SERVEROUTPUT ON;
WHENEVER SQLERROR CONTINUE;

-- ------------------------------------------------------------------------------
-- 1. DROP TRIGGERS
-- ------------------------------------------------------------------------------
DROP TRIGGER openrisow.tr_tbsprd_grs_bi;
DROP TRIGGER openrisow.tr_tbsprd_grn_bi;
DROP TRIGGER openrisow.tr_tbsprd_egs_bi;
DROP TRIGGER openrisow.tr_tbsprd_egr_bi;
DROP TRIGGER openrisow.tr_tbsprd_stg_bi;
DROP TRIGGER openrisow.tr_tbsprd_aenv_bi;
DROP TRIGGER openrisow.tr_tbsprd_prc_bi;
DROP TRIGGER openrisow.tr_tbsprd_upl_bi;
DROP TRIGGER openrisow.tr_tbsprd_tck_bi;
DROP TRIGGER openrisow.tr_tbsprd_sch_bi;
DROP TRIGGER openrisow.tr_tbsprd_sprm_bi;
DROP TRIGGER openrisow.tr_tbsprd_prm_bi;
DROP TRIGGER openrisow.tr_tbsprd_senv_bi;
DROP TRIGGER openrisow.tr_tbsprd_pscr_bi;
DROP TRIGGER openrisow.tr_tbsprd_penv_bi;
DROP TRIGGER openrisow.tr_tbsprd_pfea_bi;
DROP TRIGGER openrisow.tr_tbsprd_scr_bi;
DROP TRIGGER openrisow.tr_tbsprd_usr_bu;
DROP TRIGGER openrisow.tr_tbsprd_usr_bi;
DROP TRIGGER openrisow.tr_tbsprd_fea_bi;
DROP TRIGGER openrisow.tr_tbsprd_prf_bi;
DROP TRIGGER openrisow.tr_tbsprd_env_bu;
DROP TRIGGER openrisow.tr_tbsprd_env_bi;
DROP TRIGGER openrisow.tr_tbsprd_agt_bi;
DROP TRIGGER openrisow.tr_tbsprd_aud_bi;
DROP TRIGGER openrisow.tr_tbsprd_ctl_bi;

-- ------------------------------------------------------------------------------
-- 2. DROP TABELAS (CASCADE CONSTRAINTS PURGE)
-- ------------------------------------------------------------------------------
DROP TABLE openrisow.tbsprd_group_run_steps CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_group_runs CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_exec_group_steps CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_exec_groups CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_settings CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_agent_envs CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_param_records CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_upload_dirs CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_tickets CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_schedules CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_script_param CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_parameters CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_script_env CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_profile_script CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_profile_env CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_profile_feature CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_scripts CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_users CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_features CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_profiles CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_environments CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_agents CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_audit CASCADE CONSTRAINTS PURGE;
DROP TABLE openrisow.tbsprd_control CASCADE CONSTRAINTS PURGE;

-- ------------------------------------------------------------------------------
-- 3. DROP SEQUENCES
-- ------------------------------------------------------------------------------
DROP SEQUENCE openrisow.sq_tbsprd_group_run_steps;
DROP SEQUENCE openrisow.sq_tbsprd_group_runs;
DROP SEQUENCE openrisow.sq_tbsprd_exec_group_steps;
DROP SEQUENCE openrisow.sq_tbsprd_exec_groups;
DROP SEQUENCE openrisow.sq_tbsprd_settings;
DROP SEQUENCE openrisow.sq_tbsprd_agent_envs;
DROP SEQUENCE openrisow.sq_tbsprd_param_records;
DROP SEQUENCE openrisow.sq_tbsprd_upload_dirs;
DROP SEQUENCE openrisow.sq_tbsprd_tickets;
DROP SEQUENCE openrisow.sq_tbsprd_schedules;
DROP SEQUENCE openrisow.sq_tbsprd_script_param;
DROP SEQUENCE openrisow.sq_tbsprd_parameters;
DROP SEQUENCE openrisow.sq_tbsprd_script_env;
DROP SEQUENCE openrisow.sq_tbsprd_profile_script;
DROP SEQUENCE openrisow.sq_tbsprd_profile_env;
DROP SEQUENCE openrisow.sq_tbsprd_profile_feature;
DROP SEQUENCE openrisow.sq_tbsprd_scripts;
DROP SEQUENCE openrisow.sq_tbsprd_users;
DROP SEQUENCE openrisow.sq_tbsprd_features;
DROP SEQUENCE openrisow.sq_tbsprd_profiles;
DROP SEQUENCE openrisow.sq_tbsprd_environments;
DROP SEQUENCE openrisow.sq_tbsprd_agents;
DROP SEQUENCE openrisow.sq_tbsprd_audit;
DROP SEQUENCE openrisow.sq_tbsprd_control;

PROMPT Rollback do SSS concluido com sucesso.
EXIT;
