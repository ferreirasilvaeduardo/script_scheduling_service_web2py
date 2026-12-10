-- ==============================================================================
-- Script Scheduling Service (SSS) - Rollback / Desinstalacao Oracle 11gR2+
-- Gerado automaticamente a partir do registro sql_ident.py
-- Owner: OPENRISOW
-- Prefixo: tbsprd_
-- ==============================================================================
SET DEFINE OFF;
SET SERVEROUTPUT ON;
WHENEVER SQLERROR CONTINUE;

-- ------------------------------------------------------------------------------
-- 1. DROP TRIGGERS
-- ------------------------------------------------------------------------------
DROP TRIGGER OPENRISOW.tr_tbsprd_upl_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_tout_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_tans_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_tck_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_sch_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_sprm_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_prm_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_senv_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_pscr_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_penv_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_pfea_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_scr_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_usr_bu;
DROP TRIGGER OPENRISOW.tr_tbsprd_usr_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_fea_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_prf_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_env_bu;
DROP TRIGGER OPENRISOW.tr_tbsprd_env_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_agt_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_aud_bi;
DROP TRIGGER OPENRISOW.tr_tbsprd_ctl_bi;

-- ------------------------------------------------------------------------------
-- 2. DROP TABELAS (CASCADE CONSTRAINTS PURGE)
-- ------------------------------------------------------------------------------
DROP TABLE OPENRISOW.tbsprd_upload_dirs CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_ticket_output CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_ticket_answer CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_tickets CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_schedules CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_script_param CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_parameters CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_script_env CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_profile_script CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_profile_env CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_profile_feature CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_scripts CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_users CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_features CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_profiles CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_environments CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_agents CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_audit CASCADE CONSTRAINTS PURGE;
DROP TABLE OPENRISOW.tbsprd_control CASCADE CONSTRAINTS PURGE;

-- ------------------------------------------------------------------------------
-- 3. DROP SEQUENCES
-- ------------------------------------------------------------------------------
DROP SEQUENCE OPENRISOW.sq_tbsprd_upload_dirs;
DROP SEQUENCE OPENRISOW.sq_tbsprd_ticket_output;
DROP SEQUENCE OPENRISOW.sq_tbsprd_ticket_answer;
DROP SEQUENCE OPENRISOW.sq_tbsprd_tickets;
DROP SEQUENCE OPENRISOW.sq_tbsprd_schedules;
DROP SEQUENCE OPENRISOW.sq_tbsprd_script_param;
DROP SEQUENCE OPENRISOW.sq_tbsprd_parameters;
DROP SEQUENCE OPENRISOW.sq_tbsprd_script_env;
DROP SEQUENCE OPENRISOW.sq_tbsprd_profile_script;
DROP SEQUENCE OPENRISOW.sq_tbsprd_profile_env;
DROP SEQUENCE OPENRISOW.sq_tbsprd_profile_feature;
DROP SEQUENCE OPENRISOW.sq_tbsprd_scripts;
DROP SEQUENCE OPENRISOW.sq_tbsprd_users;
DROP SEQUENCE OPENRISOW.sq_tbsprd_features;
DROP SEQUENCE OPENRISOW.sq_tbsprd_profiles;
DROP SEQUENCE OPENRISOW.sq_tbsprd_environments;
DROP SEQUENCE OPENRISOW.sq_tbsprd_agents;
DROP SEQUENCE OPENRISOW.sq_tbsprd_audit;
DROP SEQUENCE OPENRISOW.sq_tbsprd_control;

PROMPT Rollback do SSS concluido com sucesso.
EXIT;
