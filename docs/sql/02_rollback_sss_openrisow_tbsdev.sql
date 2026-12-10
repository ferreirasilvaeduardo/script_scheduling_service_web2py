-- ==============================================================================
-- Script Scheduling Service (SSS) - Rollback / Desinstalacao Oracle 11gR2+
-- Gerado automaticamente a partir do registro sql_ident.py
-- Owner: OPENRISOW
-- Prefixo: tbsdev_
-- ==============================================================================
SET DEFINE OFF;
SET SERVEROUTPUT ON;
WHENEVER SQLERROR CONTINUE;

-- ------------------------------------------------------------------------------
-- 1. DROP TRIGGERS
-- ------------------------------------------------------------------------------
DROP TRIGGER OPENRISOW.tr_tbsdev_upl_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_tout_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_tans_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_tck_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_sch_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_sprm_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_prm_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_senv_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_pscr_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_penv_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_pfea_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_scr_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_usr_bu;
DROP TRIGGER OPENRISOW.tr_tbsdev_usr_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_fea_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_prf_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_env_bu;
DROP TRIGGER OPENRISOW.tr_tbsdev_env_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_agt_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_aud_bi;
DROP TRIGGER OPENRISOW.tr_tbsdev_ctl_bi;

-- ------------------------------------------------------------------------------
-- 2. DROP TABELAS (CASCADE CONSTRAINTS PURGE)
-- ------------------------------------------------------------------------------
DROP TABLE OPENRISOW.tbsdev_upload_dirs CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_ticket_output CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_ticket_answer CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_tickets CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_schedules CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_script_param CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_parameters CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_script_env CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_profile_script CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_profile_env CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_profile_feature CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_scripts CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_users CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_features CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_profiles CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_environments CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_agents CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_audit CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsdev_control CASCADE CONSTRAINTS PURGE;

-- ------------------------------------------------------------------------------
-- 3. DROP SEQUENCES
-- ------------------------------------------------------------------------------
DROP SEQUENCE OPENRISOW.sq_tbsdev_upload_dirs;
DROP SEQUENCE OPENRISOW.sq_tbsdev_ticket_output;
DROP SEQUENCE OPENRISOW.sq_tbsdev_ticket_answer;
DROP SEQUENCE OPENRISOW.sq_tbsdev_tickets;
DROP SEQUENCE OPENRISOW.sq_tbsdev_schedules;
DROP SEQUENCE OPENRISOW.sq_tbsdev_script_param;
DROP SEQUENCE OPENRISOW.sq_tbsdev_parameters;
DROP SEQUENCE OPENRISOW.sq_tbsdev_script_env;
DROP SEQUENCE OPENRISOW.sq_tbsdev_profile_script;
DROP SEQUENCE OPENRISOW.sq_tbsdev_profile_env;
DROP SEQUENCE OPENRISOW.sq_tbsdev_profile_feature;
DROP SEQUENCE OPENRISOW.sq_tbsdev_scripts;
DROP SEQUENCE OPENRISOW.sq_tbsdev_users;
DROP SEQUENCE OPENRISOW.sq_tbsdev_features;
DROP SEQUENCE OPENRISOW.sq_tbsdev_profiles;
DROP SEQUENCE OPENRISOW.sq_tbsdev_environments;
DROP SEQUENCE OPENRISOW.sq_tbsdev_agents;
DROP SEQUENCE OPENRISOW.sq_tbsdev_audit;
DROP SEQUENCE OPENRISOW.sq_tbsdev_control;

PROMPT Rollback do SSS concluido com sucesso.
EXIT;
