# -*- coding: utf-8 -*-
"""Testes unitarios para ddl_builder.py, sql_ident.normalize_expression e scripts/init_db.py (F7.1).

Cobre a geracao de DDL Oracle 11gR2 fase a fase, triggers, restricoes de seguranca,
normalizacao de expressoes SQL contra textos reais do 11gR2, GRANTs por papel e CLI.
"""
import io
import os
import re
import tempfile
import unittest
from unittest import mock

from tests.support import _testenv  # noqa: F401
from sss.persistence import ddl_builder
from sss.cli import init_db
from sss.core import sql_ident

# CR-029: sem config padrao; o init_db dos testes le o exemplo do formato unico.
_EXAMPLE_CONFIG = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                               "support", "agente0001", "config.ini.example")


class TestDdlBuilder(unittest.TestCase):
    """Testes da geracao declarativa de DDL a partir de sql_ident."""

    def setUp(self):
        self.owner = "openrisow"
        self.prefixo = "tbsss_"
        self.statements = ddl_builder.build_ddl_statements(self.owner, self.prefixo)

    def test_ddl_contem_todos_os_nomes_do_registro(self):
        """O DDL gerado contem todos os nomes de objetos registrados em sql_ident."""
        names_expected = sql_ident.all_identifiers(self.prefixo, include_columns=False)
        names_generated = set(item.name for item in self.statements)

        for name in names_expected:
            self.assertIn(
                name, names_generated,
                "Objeto '%s' registrado em sql_ident nao foi gerado no DDL" % name
            )

    def test_proibicoes_sql_12c_e_tipos_estritos(self):
        """Garante ausencia de sintaxe 12c+ e presenca de VARCHAR2(n CHAR)."""
        forbidden = [
            re.compile(r"\bIDENTITY\b", re.IGNORECASE),
            re.compile(r"\bFETCH\s+FIRST\b", re.IGNORECASE),
            re.compile(r"\bOFFSET\b", re.IGNORECASE),
            re.compile(r"\bJSON_\w+", re.IGNORECASE),
            re.compile(r"\bIS\s+JSON\b", re.IGNORECASE),
            re.compile(r"VARCHAR2\(\d+\)(?! CHAR)", re.IGNORECASE),
        ]

        for item in self.statements:
            sql = item.sql
            for default in forbidden:
                self.assertIsNone(
                    default.search(sql),
                    "Padrao proibido '%s' encontrado no DDL de %s %s:\n%s"
                    % (default.pattern, item.kind, item.name, sql)
                )

    def test_rollback_cobre_todas_as_tabelas_do_registro(self):
        """Toda tabela do registro sai no 02_rollback (a lista e fixa, na ordem de dependencia; CR-020b)."""
        self.assertEqual(sorted(ddl_builder.ROLLBACK_ENTITY_ORDER), sorted(sql_ident.TABLES))
        self.assertEqual(len(set(ddl_builder.ROLLBACK_ENTITY_ORDER)), len(ddl_builder.ROLLBACK_ENTITY_ORDER))

    def test_triggers_bi_e_bu_literais(self):
        """Valida que toda trigger _bi segue o template do AGENTS §4.2 e _bu aplica imutabilidade."""
        triggers = [item for item in self.statements if item.kind == "TRIGGER"]
        self.assertEqual(len(triggers), 26, "Devem existir 24 triggers _bi e 2 _bu")

        bi_triggers = [t for t in triggers if t.name.endswith("_bi")]
        self.assertEqual(len(bi_triggers), 24)

        template_expected = (
            "BEGIN\n"
            "    IF :NEW.id IS NULL THEN\n"
            "        SELECT {owner}.{sequence_name}.NEXTVAL INTO :NEW.id FROM DUAL;\n"
            "    END IF;\n"
            "END;"
        )

        schema = sql_ident.names(self.prefixo)
        for t in bi_triggers:
            entity = t.entity
            seq = schema[entity]["sequence"]
            expected = template_expected.format(owner=self.owner, sequence_name=seq)
            self.assertIn(expected, t.sql)

        # Triggers _bu (ambientes e usuarios)
        bu_triggers = {t.name: t for t in triggers if t.name.endswith("_bu")}
        self.assertEqual(len(bu_triggers), 2)

        tr_env_bu = bu_triggers["tr_tbsss_env_bu"]
        self.assertIn(":NEW.name <> :OLD.name", tr_env_bu.sql)
        self.assertIn("RAISE_APPLICATION_ERROR(-20001, 'name é imutável')", tr_env_bu.sql)

        tr_usr_bu = bu_triggers["tr_tbsss_usr_bu"]
        self.assertIn(":NEW.login <> :OLD.login", tr_usr_bu.sql)
        self.assertIn("RAISE_APPLICATION_ERROR(-20001, 'login é imutável')", tr_usr_bu.sql)

    def test_ordem_estrita_das_fases(self):
        """As fases 1 a 6 respeitam a ordem estrita do README §11.1."""
        phases = [item.phase for item in self.statements]
        # Garante que a lista de fases e nao-decrescente
        for i in range(len(phases) - 1):
            self.assertLessEqual(phases[i], phases[i + 1])

        # Verifica tipo esperado por fase
        kinds_by_phase = {
            1: {"SEQUENCE"},
            2: {"TABLE"},
            3: {"CONSTRAINT"},
            4: {"CONSTRAINT"},
            5: {"INDEX"},
            6: {"TRIGGER"},
        }
        for item in self.statements:
            expected = kinds_by_phase[item.phase]
            self.assertIn(item.kind, expected)

    def test_cr005_path_file_e_cks(self):
        """Valida path_file VARCHAR2(500 CHAR) NOT NULL e CKs do CR-005."""
        tables = {item.name: item.sql for item in self.statements if item.kind == "TABLE"}
        self.assertIn("path_file VARCHAR2(500 CHAR) NOT NULL", tables["tbsss_scripts"])
        self.assertNotIn("pasta_base", tables["tbsss_scripts"])
        self.assertNotIn("pastas_base", tables["tbsss_agents"])

        constraints = {item.name: item.sql for item in self.statements if item.kind == "CONSTRAINT"}
        ck_path = constraints["ck_tbsss_scr_path"]
        # CR-023: absoluto ou relativo a [agent] script_base_dir
        self.assertNotIn("SUBSTR(path_file, 1, 1) = '/'", ck_path)
        self.assertIn("INSTR(path_file, '..') = 0", ck_path)
        self.assertIn("INSTR(path_file, '//') = 0", ck_path)
        self.assertIn("INSTR(path_file, '\\') = 0", ck_path)

        ck_plat = constraints["ck_tbsss_agt_plat"]
        self.assertIn("platform IS NULL OR platform IN ('LINUX','UNIX')", ck_plat)

    def test_credenciais_de_ambiente_sem_lob_ou_indice(self):
        tables = {item.name: item.sql for item in self.statements if item.kind == "TABLE"}
        constraints = {item.name: item.sql for item in self.statements if item.kind == "CONSTRAINT"}
        environment_table = tables["tbsss_environments"]
        self.assertIn("environment_user VARCHAR2(128 CHAR)", environment_table)
        self.assertIn("environment_password_enc VARCHAR2(4000 CHAR)", environment_table)
        self.assertIn("environment_user IS NULL", constraints["ck_tbsss_env_cred"])
        self.assertIn("environment_password_enc IS NOT NULL", constraints["ck_tbsss_env_cred"])
        self.assertIn("environment_password_enc LIKE 'enc1:%'", constraints["ck_tbsss_env_cred"])
        self.assertIn("INSTR(connection, '@') = 0", constraints["ck_tbsss_env_connection"])
        self.assertFalse(any(item.kind == "INDEX" and item.entity == "environments"
                             for item in self.statements))

    def test_cr006_colunas_registro_e_ck_upd(self):
        """Valida que as 15 tabelas (menos auditoria e controle) tem colunas de registro e ck_upd."""
        tables = {item.name: item.sql for item in self.statements if item.kind == "TABLE"}
        constraints = {item.name: item.sql for item in self.statements if item.kind == "CONSTRAINT"}

        schema = sql_ident.names(self.prefixo)
        for ent, t in schema.items():
            t_name = t["tabela"]
            abbr = t["abrev"]
            sql_t = tables[t_name]

            if ent in ("audit", "control"):
                self.assertNotIn("created_by", sql_t)
                self.assertNotIn("updated_at", sql_t)
                self.assertNotIn("updated_by", sql_t)
                self.assertNotIn("ck_{}{}_upd".format(self.prefixo, abbr), constraints)
            else:
                self.assertIn("created_at DATE DEFAULT SYSDATE NOT NULL", sql_t)
                self.assertIn("created_by VARCHAR2(40 CHAR) NOT NULL", sql_t)
                self.assertNotIn("created_by VARCHAR2(40 CHAR) DEFAULT", sql_t)
                self.assertIn("updated_at DATE", sql_t)
                self.assertIn("updated_by VARCHAR2(40 CHAR)", sql_t)

                ck_upd_name = "ck_{}{}_upd".format(self.prefixo, abbr)
                self.assertIn(ck_upd_name, constraints)
                self.assertIn("(updated_at IS NULL AND updated_by IS NULL)", constraints[ck_upd_name])

    def test_cr007_controle_fbi_unico_sha_e_varchar2_4000(self):
        """Valida objetos do CR-007 e uso exclusivo de VARCHAR2(4000 CHAR) sem LOBs (Fase 5)."""
        constraints = {item.name: item.sql for item in self.statements if item.kind == "CONSTRAINT"}
        indexes = {item.name: item.sql for item in self.statements if item.kind == "INDEX"}
        tables = {item.name: item.sql for item in self.statements if item.kind == "TABLE"}

        # tbsss_control
        self.assertIn("ck_tbsss_ctl_id", constraints)
        self.assertIn("id = 1", constraints["ck_tbsss_ctl_id"])
        self.assertIn("schema_version >= 1", constraints["ck_tbsss_ctl_version"])

        # FBI unico ix_tbsss_tck_occur
        self.assertIn("ix_tbsss_tck_occur", indexes)
        self.assertTrue(indexes["ix_tbsss_tck_occur"].startswith("CREATE UNIQUE INDEX"))
        self.assertIn("schedule_id IS NOT NULL", indexes["ix_tbsss_tck_occur"])

        # CR-011: sem CKs de hash
        self.assertNotIn("ck_tbsss_scr_sha", constraints)
        self.assertNotIn("ck_tbsss_tck_sha", constraints)

        # Fase 5: zero LOBs, params_json e submitted_params como VARCHAR2(4000 CHAR)
        self.assertIn("params_json VARCHAR2(4000 CHAR)", tables["tbsss_schedules"])
        self.assertIn("submitted_params VARCHAR2(4000 CHAR) NOT NULL", tables["tbsss_tickets"])
        for sql_tbl in tables.values():
            self.assertNotIn("LOB (", sql_tbl)

    def test_cr008_sessao_epoch_pid_daemon_log_offset(self):
        """Valida campos adicionados e ajustados pelo CR-008."""
        tables = {item.name: item.sql for item in self.statements if item.kind == "TABLE"}
        constraints = {item.name: item.sql for item in self.statements if item.kind == "CONSTRAINT"}

        # tbsss_users.sessao_epoch e ck
        self.assertIn("session_epoch NUMBER(10) DEFAULT 0 NOT NULL", tables["tbsss_users"])
        self.assertIn("ck_tbsss_usr_epoch", constraints)
        self.assertIn("session_epoch >= 0", constraints["ck_tbsss_usr_epoch"])

        # tbsss_agents.daemon_pid
        self.assertIn("daemon_pid NUMBER(10)", tables["tbsss_agents"])

        # tbsss_tickets sem colunas de log no banco (Fase 4)
        self.assertNotIn("log_output", tables["tbsss_tickets"])
        self.assertNotIn("log_offset_chars", tables["tbsss_tickets"])
        self.assertNotIn("log_truncated", tables["tbsss_tickets"])
        self.assertNotIn("ck_tbsss_tck_logoff", constraints)
        self.assertNotIn("ck_tbsss_tck_logtr", constraints)


class TestGrantsByRole(unittest.TestCase):
    """Testes dos comandos GRANT gerados por papel (README §11.1)."""

    def setUp(self):
        self.roles = {
            "web": "sss_web",
            "agent": "sss_agente",
        }
        self.grants = ddl_builder.build_grants_by_role("openrisow", "tbsss_", self.roles)
        self.grants_text = "\n".join(self.grants)

    def test_param_records_grants(self):
        self.assertIn(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON openrisow.tbsss_param_records TO sss_web;",
            self.grants,
        )
        self.assertIn("GRANT SELECT ON openrisow.tbsss_param_records TO sss_agente;", self.grants)
        self.assertIn("GRANT SELECT ON openrisow.sq_tbsss_param_records TO sss_web;", self.grants)

    def test_agent_envs_grants(self):
        """Etapa 2: a tela insere e exclui o vinculo (nunca altera); o agente so le."""
        self.assertIn("GRANT SELECT, INSERT, DELETE ON openrisow.tbsss_agent_envs TO sss_web;", self.grants)
        self.assertIn("GRANT SELECT ON openrisow.sq_tbsss_agent_envs TO sss_web;", self.grants)
        self.assertIn("GRANT SELECT ON openrisow.tbsss_agent_envs TO sss_agente;", self.grants)
        on_table = [g for g in self.grants if "ON openrisow.tbsss_agent_envs TO" in g]
        self.assertEqual(len(on_table), 2)
        self.assertFalse(any("UPDATE" in g for g in on_table))
        self.assertNotIn("openrisow.sq_tbsss_agent_envs TO sss_agente", self.grants_text)

    def test_settings_grants(self):
        """CR-040 (C1): a tela inclui, altera e apaga (voltar ao padrao); o agente so le."""
        self.assertIn("GRANT SELECT, INSERT, UPDATE, DELETE ON openrisow.tbsss_settings TO sss_web;",
                      self.grants)
        self.assertIn("GRANT SELECT ON openrisow.sq_tbsss_settings TO sss_web;", self.grants)
        self.assertIn("GRANT SELECT ON openrisow.tbsss_settings TO sss_agente;", self.grants)
        on_table = [g for g in self.grants if "ON openrisow.tbsss_settings TO" in g]
        self.assertEqual(len(on_table), 2)
        self.assertNotIn("openrisow.sq_tbsss_settings TO sss_agente", self.grants_text)

    def test_auditoria_protegida_contra_update_e_delete(self):
        """Web e agente nunca tem UPDATE ou DELETE em tbsss_audit (CR-007, D1b)."""
        for g in self.grants:
            if "ON openrisow.tbsss_audit TO" in g:
                if "sss_web" in g or "sss_agente" in g:
                    self.assertNotIn("UPDATE", g)
                    self.assertNotIn("DELETE", g)
                if "sss_agente" in g:
                    self.assertTrue(g.startswith("GRANT INSERT ON"))

    def test_cr032_health_le_com_a_conta_do_web_e_do_agente(self):
        """CR-032 (D8): sem papel monitor; o health.py le agentes, tickets, agendamentos, scripts, ambientes e
        controle com a conta do proprio processo, web ou agente."""
        for user in ("sss_web", "sss_agente"):
            for t in ("tbsss_agents", "tbsss_tickets", "tbsss_schedules", "tbsss_scripts", "tbsss_environments",
                      "tbsss_control"):
                self.assertTrue(any(g.startswith("GRANT SELECT") and "openrisow.%s TO %s;" % (t, user) in g
                                    for g in self.grants), (user, t))
        with self.assertRaises(ValueError):
            ddl_builder.build_grants_by_role("openrisow", "tbsss_", {"monitor": "sss_monitor"})

    def test_sem_grants_saida_em_disco(self):
        """Fase 3: nenhuma referencia ou GRANT para tabela legada de saida em banco."""
        legacy_table = "ticket_" + "output"
        grants = ddl_builder.build_grants_by_role("openrisow", "tbsss_", dict(self.roles))
        self.assertEqual([g for g in grants if legacy_table in g], [])

    def test_nunca_concede_a_public(self):
        """O script de implantacao nao concede nada a PUBLIC (tbsss_users guarda password_hash)."""
        script = ddl_builder.build_full_deploy_script("openrisow", "tbsss_", user_roles=self.roles)
        self.assertNotIn("PUBLIC", script.upper().replace("NENHUM GRANT A PUBLIC", ""))
        self.assertIn("GRANT SELECT ON openrisow.tbsss_agents TO sss_web;", script)
        self.assertNotIn("monitor", script.lower(), "CR-032 (D8): sem papel monitor")
        self.assertFalse(hasattr(ddl_builder, "gerar_grants_public"))

    def test_conta_igual_ao_owner_nao_recebe_grant(self):
        """Papel que usa a conta dona do esquema vira comentario (GRANT a si mesmo e ORA-01749)."""
        grants = ddl_builder.build_grants_by_role(
            "openrisow", "tbsss_", {"web": "OPENRISOW", "agent": "openrisow"})
        self.assertEqual([g for g in grants if not g.startswith("--")], [])
        self.assertIn("-- papel web: usa a conta dona do esquema (openrisow); nenhum GRANT necessario", grants)
        self.assertIn("-- papel agent: usa a conta dona do esquema (openrisow); nenhum GRANT necessario", grants)

    def test_sem_contas_nenhum_grant(self):
        grants = ddl_builder.build_grants_by_role("openrisow", "tbsss_", {})
        self.assertEqual(len(grants), 2)
        self.assertTrue(all(g.startswith("-- papel ") for g in grants))

    def test_conta_ou_papel_invalidos_recusados(self):
        """A conta entra no texto do GRANT: so identificador Oracle valido; papel fora da lista e recusado."""
        for usr in ("sss_web; DROP TABLE x", "1abc", "a" * 31, "PUBLIC x", "PUBLIC", "public"):
            with self.assertRaises(ValueError):
                ddl_builder.build_grants_by_role("openrisow", "tbsss_", {"web": usr})
        with self.assertRaises(ValueError):
            ddl_builder.build_grants_by_role("openrisow", "tbsss_", {"dba": "sss_dba"})

    def test_cr030_sem_papel_purge(self):
        """CR-030: o papel purge saiu; pedir GRANT para ele e recusado e o controle nao tem a concessao."""
        with self.assertRaises(ValueError):
            ddl_builder.build_grants_by_role("openrisow", "tbsss_", {"purge": "sss_purge"})
        self.assertNotIn("purge_owner", "\n".join(self.grants))


class TestOracle11gExpressionNormalization(unittest.TestCase):
    """Testes de normalize_expression com textos reais do Oracle 11gR2 (CR-008, R-14)."""

    def test_fbi_texto_real_11g(self):
        """FBI com CASE e aspas duplas no 11gR2 bate normalizado contra o registro."""
        text_oracle = 'CASE WHEN "STATUS"=\'PENDING\' THEN "PRIORITY" END'
        normalized = sql_ident.normalize_expression(text_oracle)
        self.assertEqual(normalized, "CASE WHEN STATUS='PENDING' THEN PRIORITY END")

        # Texto do registro
        text_reg = "CASE WHEN status = 'PENDING' THEN priority END"
        norm_reg = sql_ident.normalize_expression(text_reg)
        self.assertEqual(normalized, norm_reg)

    def test_data_default_espacos_e_quebras(self):
        """DATA_DEFAULT com espacos e quebras no fim bate com o valor normalizado."""
        self.assertEqual(sql_ident.normalize_expression("'N' \n"), "'N'")
        self.assertEqual(sql_ident.normalize_expression("SYSDATE \n\t"), "SYSDATE")
        self.assertEqual(sql_ident.normalize_expression("0\n"), "0")

    def test_ck_not_null_sistema_ignorada(self):
        """CK de sistema SYS_C% que apenas checa IS NOT NULL eh identificada."""
        self.assertTrue(sql_ident.is_system_not_null_ck("SYS_C0012345", '"STATUS" IS NOT NULL'))
        self.assertTrue(sql_ident.is_system_not_null_ck("SYS_C99999", "NOME IS NOT NULL"))
        self.assertFalse(sql_ident.is_system_not_null_ck("ck_tbsss_tck_stat", "status IN ('PENDING')"))
        self.assertFalse(sql_ident.is_system_not_null_ck("SYS_C0012345", "status IN ('Y','N')"))


class TestInitDbCli(unittest.TestCase):
    """Testes do CLI scripts/init_db.py."""

    def test_cr029_sem_config_padrao(self):
        """CR-029: init_db sem --name nem --config sai com 2; generate_sql com --name invalido tambem; sem
        config, o generate_sql usa as opcoes (owner e prefixo)."""
        with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(init_db.main(["--dry-run"]), 2)
        self.assertIn("Informe o processo", err.getvalue())
        from sss.cli import generate_sql
        with mock.patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(generate_sql.main(["--name", "Nome Invalido", "--stdout", "deploy"]), 2)
            self.assertEqual(generate_sql.main(["--name", "processo_inexistente", "--stdout", "deploy"]), 2)

    def test_dry_run_executavel_sem_conexao(self):
        """--dry-run imprime DDL completo e retorna codigo 0 sem abrir conexao."""
        with mock.patch("sys.stdout", new_callable=io.StringIO) as mock_out:
            code = init_db.main(["--config", _EXAMPLE_CONFIG, "--dry-run"])
        self.assertEqual(code, 0)
        output = mock_out.getvalue()
        self.assertIn("FASE 1: SEQUENCES", output)
        self.assertIn("CREATE SEQUENCE", output)
        self.assertIn("CREATE TABLE", output)
        self.assertIn("ALTER TABLE", output)
        self.assertIn("CREATE OR REPLACE TRIGGER", output)

    def test_argumento_desconhecido_recusado_codigo_2(self):
        """Argumento desconhecido como --recreate eh rejeitado com codigo 2."""
        with mock.patch("sys.stderr", new_callable=io.StringIO) as mock_err:
            code = init_db.main(["--recreate"])
        self.assertEqual(code, 2)
        self.assertIn("Argumentos nao suportados", mock_err.getvalue())

    def test_cr032_esquema_real_so_com_real_schema(self):
        """CR-032 (D11): sem sss_env, o init_db sempre exige o esquema descartavel sem --real-schema; com ele,
        so confere que a sessao e a do dono (revisao do CR-032, achado 14)."""
        conn = mock.MagicMock()
        conn.cursor.return_value.fetchone.return_value = ("OUTRA_CONTA",)
        env = {"SSS_INIT_DB_PASSWORD": "senha-do-dono-de-teste", "SSS_BOOTSTRAP_ADMIN_PASSWORD": "Senha-Forte-2026!"}
        with mock.patch.dict(os.environ, env), mock.patch.object(init_db, "_connect", return_value=conn), \
                mock.patch.object(init_db, "_validate_disposable_schema_dev",
                                  side_effect=RuntimeError("esquema nao descartavel")) as guard, \
                mock.patch("sys.stderr", new_callable=io.StringIO):
            self.assertNotEqual(init_db.main(["--config", _EXAMPLE_CONFIG]), 0)
            self.assertEqual(guard.call_count, 1, "sem --real-schema: trava do esquema descartavel")
            guard.reset_mock()
            self.assertNotEqual(init_db.main(["--config", _EXAMPLE_CONFIG, "--real-schema"]), 0)
            guard.assert_not_called()
        executed = [c[0][0] for c in conn.cursor.return_value.execute.call_args_list]
        self.assertIn("SELECT USER FROM DUAL", executed, "com --real-schema: confere a sessao do dono")

    def test_prefixo_invalido_aborta_com_critical(self):
        """Prefixo que inicia com digito ou excede 8 chars gera log CRITICAL e codigo 2."""
        with tempfile.TemporaryDirectory() as tmp:
            ini_bad = os.path.join(tmp, "config.ini")
            with open(ini_bad, "w", encoding="utf-8") as f:
                f.write("[app]\nname=init_teste\ndata_backend=FAKE\n")
                f.write("[oracle]\nuser=u\ndsn=d\nowner=ow\ntable_prefix=1prefix_\nmodo_driver=auto\n")
                f.write("[secrets]\nsecrets_file=/tmp/secrets.cfg\n")

            with self.assertLogs("sss_init_db", level="CRITICAL") as cm:
                code = init_db.main(["--config", ini_bad, "--dry-run"])

            self.assertEqual(code, 2)
            self.assertTrue(any("CRITICAL" in msg for msg in cm.output))

    def test_cr016a_esquema_1_detectado_pela_tabela_de_controle_antiga(self):
        """CR-016a: tbsss_controle (esquema anterior, em portugues) no owner impede criar o novo ao lado dele."""
        for count, expected in ((1, True), (0, False)):
            conn = mock.MagicMock()
            cur = conn.cursor.return_value
            cur.fetchone.return_value = (count,)
            self.assertIs(init_db._schema_1_exists(conn, "openrisow", "tbsss_"), expected)
            _sql, binds = cur.execute.call_args[0][0], cur.execute.call_args[1]
            self.assertEqual(binds, {"o": "OPENRISOW", "t": "TBSSS_CONTROLE"})
            cur.close.assert_called_once_with()


class TestInitDbCheckMock(unittest.TestCase):
    """Testes da conferencia de esquema com conexao simulada."""

    def test_conferencia_detecta_divergencia_coluna_ausente(self):
        """Conferencia de esquema detecta se uma coluna esperada nao existe no banco."""
        mock_conn = mock.MagicMock()
        mock_cursor = mock.MagicMock()
        mock_conn.cursor.return_value = mock_cursor

        def fake_fetchall():
            call = mock_cursor.execute.call_args[0][0]
            if "ALL_OBJECTS" in call:
                return []
            if "ALL_TAB_COLUMNS" in call:
                # Retorna apenas 'id', faltando 'created_by' e outras colunas
                return [("id", "NUMBER", None, 10, 0, "N", None)]
            return []

        mock_cursor.fetchall.side_effect = fake_fetchall
        mock_cursor.fetchone.return_value = None

        ok, divergences = init_db._check_schema(mock_conn, "openrisow", "tbsss_", log_fn=lambda x: None)
        self.assertFalse(ok)
        self.assertTrue(any("Coluna ausente" in d for d in divergences))

    def test_conferencia_detecta_objeto_invalido(self):
        """Conferencia de esquema detecta triggers ou objetos com status INVALID."""
        mock_conn = mock.MagicMock()
        mock_cursor = mock.MagicMock()
        mock_conn.cursor.return_value = mock_cursor

        def fake_fetchall():
            call = mock_cursor.execute.call_args[0][0]
            if "ALL_OBJECTS" in call:
                return [("TRIGGER", "TR_TBSSS_TCK_BI")]
            if "ALL_ERRORS" in call:
                return [(10, 5, "PLS-00103: Encountered symbol")]
            return []

        mock_cursor.fetchall.side_effect = fake_fetchall
        mock_cursor.fetchone.return_value = None

        ok, divergences = init_db._check_schema(mock_conn, "openrisow", "tbsss_", log_fn=lambda x: None)
        self.assertFalse(ok)
        self.assertTrue(any("Objeto invalido" in d for d in divergences))


class TestInitDbSeedMock(unittest.TestCase):
    """Seed do init_db com conexao simulada: ordem dos MERGE e conclusao sem erro."""

    def test_seed_grava_ambientes_antes_de_ligar_aos_perfis(self):
        """A matriz perfil x ambiente liga pelo nome: o ambiente precisa existir antes (bug do seed desde a F7)."""
        mock_conn = mock.MagicMock()
        mock_cursor = mock.MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        init_db._run_seed(mock_conn, "openrisow", "tbsss_", log_fn=lambda x: None)
        mock_conn.commit.assert_called_once_with()
        mock_conn.rollback.assert_not_called()
        schema = sql_ident.names("tbsss_")
        tb_env = "openrisow." + schema["environments"]["tabela"]
        tb_penv = "openrisow." + schema["profile_env"]["tabela"]
        gravados = set()
        ligados = 0
        for chamada in mock_cursor.execute.call_args_list:
            sql, binds = chamada[0][0], (chamada[0][1] if len(chamada[0]) > 1 else {})
            if re.search(r"MERGE INTO %s dst" % re.escape(tb_env), sql):
                self.assertNotIn("environment_user", sql)
                self.assertNotIn("environment_password_enc", sql)
                gravados.add(binds["name"])
            elif re.search(r"MERGE INTO %s dst" % re.escape(tb_penv), sql):
                self.assertIn(binds["env_name"], gravados)
                ligados += 1
        self.assertEqual(gravados, set(n for n, _d, _c, _p in ddl_builder.DEFAULT_ENVIRONMENTS))
        self.assertEqual(ligados, sum(len(p[4]) for p in ddl_builder.DEFAULT_PROFILES))


class TestAdminLogin(unittest.TestCase):
    """Decisao 18 B: --admin-login X cria X no perfil ADMINISTRATOR com a senha informada; o admin fica como os
    demais usuarios do seed. Login invalido ou de outro usuario do seed: codigo 2, antes de pedir senha."""

    def test_seed_users(self):
        padrao = ddl_builder.seed_users()
        self.assertEqual([u[0] for u in padrao], [u[0] for u in ddl_builder.DEFAULT_USERS])
        self.assertEqual([u[0] for u in padrao if u[3]], ["admin"])
        renomeado = ddl_builder.seed_users("admin", "Fulano")
        self.assertEqual(renomeado[0], ("admin", "Fulano", "ADMINISTRADOR", True))
        novo = ddl_builder.seed_users("joao.silva", "Joao Silva")
        self.assertEqual(novo[-1], ("joao.silva", "Joao Silva", "ADMINISTRADOR", True))
        self.assertEqual(novo[0], ("admin", "Super Administrador", "ADMINISTRADOR", False))
        self.assertEqual(ddl_builder.seed_users("ana")[-1][1], "Administrador")
        for login in ("ab", "Joao", "joao silva", "x" * 31, "op.prod", "consulta"):
            with self.assertRaises(ValueError, msg=login):
                ddl_builder.seed_users(login)

    def test_sql_gerado_cria_o_novo_administrador(self):
        hash_novo = "pbkdf2_sha256$200000$" + "a" * 32 + "$" + "b" * 64
        statements = ddl_builder.build_seed_statements("openrisow", "tbsss_", admin_login="joao.silva",
                                                       admin_name="Joao Silva", admin_password_hash=hash_novo)
        sql = "\n".join(statements)
        bloco = [b for b in sql.split("MERGE INTO") if "'joao.silva' AS login" in b]
        self.assertEqual(len(bloco), 1)
        self.assertIn("p.name = 'ADMINISTRADOR'", bloco[0])
        self.assertIn("'Joao Silva', '%s'" % hash_novo, bloco[0])
        admin = [b for b in sql.split("MERGE INTO") if "'admin' AS login" in b][0]
        self.assertIn(ddl_builder.HOMOLOGATION_DEFAULT_PASSWORD_HASH, admin)
        self.assertIn("'Super Administrador'", admin)

    def test_init_db_grava_a_senha_no_novo_administrador(self):
        from sss.core import security
        mock_conn = mock.MagicMock()
        mock_cursor = mock.MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        init_db._run_seed(mock_conn, "openrisow", "tbsss_", admin_login="joao.silva", admin_name="Joao Silva",
                          admin_password="Senha@Forte2026!", log_fn=lambda x: None)
        usuarios = {}
        for chamada in mock_cursor.execute.call_args_list:
            binds = chamada[0][1] if len(chamada[0]) > 1 else {}
            if isinstance(binds, dict) and "password_hash" in binds:
                usuarios[binds["login"]] = binds
        self.assertEqual(sorted(usuarios), sorted(["admin", "op.prod", "consulta", "joao.silva"]))
        self.assertEqual(usuarios["joao.silva"]["profile"], "ADMINISTRADOR")
        self.assertEqual(usuarios["joao.silva"]["name"], "Joao Silva")
        self.assertTrue(security.verify_password("Senha@Forte2026!", usuarios["joao.silva"]["password_hash"]))
        self.assertEqual(usuarios["admin"]["password_hash"], ddl_builder.HOMOLOGATION_DEFAULT_PASSWORD_HASH)

    def test_clis_recusam_login_invalido_com_codigo_2(self):
        from sss.cli import generate_sql
        with tempfile.TemporaryDirectory() as tmp:
            for login in ("op.prod", "AB"):
                with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
                    self.assertEqual(generate_sql.main(["--admin-login", login, "--out-dir", tmp]), 2)
                self.assertIn("--admin-login", err.getvalue())
                with mock.patch("sys.stderr", new_callable=io.StringIO), \
                        mock.patch("getpass.getpass", side_effect=AssertionError("nao pede senha")):
                    self.assertEqual(init_db.main(["--config", _EXAMPLE_CONFIG, "--admin-login", login]), 2)
            self.assertEqual(os.listdir(tmp), [])
            with mock.patch("sys.stdout", new_callable=io.StringIO):
                self.assertEqual(generate_sql.main(["--admin-login", "joao.silva", "--out-dir", tmp]), 0)
            from sss.config import sss_config
            name = "01_deploy_sss_openrisow_%s.sql" % sss_config.table_prefix().rstrip("_")
            with open(os.path.join(tmp, name), encoding="ascii") as f:
                self.assertIn("'joao.silva' AS login", f.read())


class TestBatimentoCli(unittest.TestCase):
    """Batimento de 30/10/2026: A4 (generate_sql com config invalido sai com 2) e A6 (init_db com log da aplicacao
    so no modo real)."""

    def test_generate_sql_config_invalido_sai_com_2_sem_gerar(self):
        from sss.cli import generate_sql
        with tempfile.TemporaryDirectory() as tmp:
            bad = os.path.join(tmp, "config.ini")
            with open(bad, "w", encoding="utf-8") as f:
                f.write("[oracle]\nisto nao e ini valido\n")
            out = os.path.join(tmp, "sql")
            with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
                self.assertEqual(generate_sql.main(["--config", bad, "--out-dir", out]), 2)
            self.assertIn("Configuracao invalida", err.getvalue())
            self.assertFalse(os.path.exists(out))

    def test_init_db_configura_o_log_so_no_modo_real(self):
        with mock.patch.object(init_db.sss_logging, "configure") as configure, \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(init_db.main(["--config", _EXAMPLE_CONFIG, "--dry-run"]), 0)
            configure.assert_not_called()
            with mock.patch.dict(os.environ, {"SSS_INIT_DB_PASSWORD": "x"}), \
                    mock.patch.object(init_db, "_connect", side_effect=RuntimeError("ORA-12541: no listener")), \
                    mock.patch("sys.stderr", new_callable=io.StringIO):
                self.assertEqual(init_db.main(["--config", _EXAMPLE_CONFIG, "--real-schema"]), 1)
            configure.assert_called_once()
            self.assertEqual(configure.call_args[0][0], "sss_init_db")


class TestDdlSeedAndRollback(unittest.TestCase):
    """Testes unitarios da geracao de scripts DML Seed, Rollback e CLI de geracao SQL."""

    def setUp(self):
        self.owner = "openrisow"
        self.prefixo = "tbsss_"

    def test_gerar_script_seed(self):
        """Script de seed contem MERGEs idempotentes, 5 ambientes, estatisticas e COMMIT."""
        sql_seed = ddl_builder.build_seed_script(self.owner, self.prefixo)

        self.assertIn("MERGE INTO openrisow.tbsss_features", sql_seed)
        self.assertIn("MERGE INTO openrisow.tbsss_profiles", sql_seed)
        self.assertIn("MERGE INTO openrisow.tbsss_profile_feature", sql_seed)
        self.assertIn("MERGE INTO openrisow.tbsss_environments", sql_seed)
        self.assertIn("MERGE INTO openrisow.tbsss_control", sql_seed)
        self.assertEqual(len(ddl_builder.FEATURE_CATALOG), 21)
        self.assertIn("'MANAGE_SCRIPT_FILES'", sql_seed)
        admin_features = [p[3] for p in ddl_builder.DEFAULT_PROFILES if p[0] == "ADMINISTRADOR"][0]
        self.assertIn("MANAGE_SCRIPT_FILES", admin_features)
        # Etapa 2 (D3): MANAGE_AGENT_ENVS e a 17a funcionalidade, so do ADMINISTRADOR no seed.
        self.assertIn("'MANAGE_AGENT_ENVS'", sql_seed)
        # CR-040 (C3): MANAGE_SETTINGS e a 18a funcionalidade, so do ADMINISTRADOR no seed.
        self.assertIn("'MANAGE_SETTINGS'", sql_seed)
        self.assertEqual([p[0] for p in ddl_builder.DEFAULT_PROFILES if "MANAGE_SETTINGS" in p[3]],
                         ["ADMINISTRADOR"])
        self.assertEqual([p[0] for p in ddl_builder.DEFAULT_PROFILES if "MANAGE_AGENT_ENVS" in p[3]],
                         ["ADMINISTRADOR"])
        # CR-042 (G1, D-G4): MANAGE_EXEC_GROUPS e a 19a funcionalidade, so do ADMINISTRADOR no seed.
        self.assertIn("'MANAGE_EXEC_GROUPS'", sql_seed)
        self.assertEqual([p[0] for p in ddl_builder.DEFAULT_PROFILES if "MANAGE_EXEC_GROUPS" in p[3]],
                         ["ADMINISTRADOR"])
        # CR-043 (D-M1): VIEW_TECH_DOCS e a 20a funcionalidade, so do ADMINISTRADOR no seed.
        self.assertIn("'VIEW_TECH_DOCS'", sql_seed)
        self.assertEqual([p[0] for p in ddl_builder.DEFAULT_PROFILES if "VIEW_TECH_DOCS" in p[3]],
                         ["ADMINISTRADOR"])
        # Entradas de Scripts: SCRIPT_INPUT_ACCESS e a 21a funcionalidade, so do ADMINISTRADOR no seed.
        self.assertIn("'SCRIPT_INPUT_ACCESS'", sql_seed)
        self.assertEqual(
            [p[0] for p in ddl_builder.DEFAULT_PROFILES if "SCRIPT_INPUT_ACCESS" in p[3]],
            ["ADMINISTRADOR"],
        )
        self.assertEqual(len(admin_features), len(ddl_builder.FEATURE_CATALOG))

        # 5 ambientes padrao
        for env in ("CLONE2", "CLONE1", "CLONE6", "CLONE7", "GFPREPROD"):
            self.assertIn("'%s'" % env, sql_seed)

        # Estatisticas e commit: as 13 tabelas que o seed preenche (README §11.1); tbsss_settings
        # comeca vazia (CR-040) e fica de fora.
        self.assertEqual(sql_seed.count("DBMS_STATS.GATHER_TABLE_STATS"), 13)
        self.assertNotIn("SETTINGS", sql_seed.upper().split("FASE 8")[-1])
        self.assertNotIn("INTO openrisow.tbsss_settings", sql_seed)
        self.assertIn("COMMIT;", sql_seed)

    def test_seed_do_vinculo_agente_ambiente(self):
        """Etapa 2 (D6): agente0001 -> GFPREPROD; agente0002 -> CLONE1, CLONE2, CLONE6 e CLONE7."""
        self.assertEqual(ddl_builder.DEFAULT_AGENT_ENVS, (
            ("agente0001", ("GFPREPROD",)),
            ("agente0002", ("CLONE1", "CLONE2", "CLONE6", "CLONE7")),
        ))
        env_names = set(e[0] for e in ddl_builder.DEFAULT_ENVIRONMENTS)
        stmts = [c for c in ddl_builder.build_seed_statements(self.owner, self.prefixo)
                 if c.startswith("MERGE INTO openrisow.tbsss_agent_envs")]
        self.assertEqual(len(stmts), 5)
        for code, names in ddl_builder.DEFAULT_AGENT_ENVS:
            for name in names:
                self.assertIn(name, env_names)
                self.assertTrue(any("'%s' AS agent_code" % code in c and "a.name = '%s'" % name in c
                                    for c in stmts), (code, name))
        for c in stmts:
            self.assertIn("WHEN NOT MATCHED THEN", c)
            self.assertNotIn("WHEN MATCHED", c.replace("WHEN NOT MATCHED", ""))
        # O seed do vinculo vem depois do MERGE dos ambientes.
        seed = ddl_builder.build_seed_script(self.owner, self.prefixo)
        self.assertLess(seed.index("MERGE INTO openrisow.tbsss_environments"),
                        seed.index("MERGE INTO openrisow.tbsss_agent_envs"))

    def test_gerar_script_rollback(self):
        """Script de rollback contem drop de 26 triggers, 24 tabelas CASCADE PURGE e 24 sequences."""
        sql_rb = ddl_builder.build_rollback_script(self.owner, self.prefixo)

        # 26 triggers (24 _bi e 2 _bu)
        self.assertEqual(sql_rb.count("DROP TRIGGER openrisow.tr_"), 26)

        # 24 tabelas
        self.assertEqual(sql_rb.count("CASCADE CONSTRAINTS PURGE;"), 24)

        # 24 sequences
        self.assertEqual(sql_rb.count("DROP SEQUENCE openrisow.sq_"), 24)
        # CR-042: os passos saem antes da execucao e do grupo, e a execucao antes dos tickets
        order = [sql_rb.index("DROP TABLE openrisow.tbsss_%s " % e) for e in
                 ("group_run_steps", "group_runs", "exec_group_steps", "exec_groups", "tickets")]
        self.assertEqual(order, sorted(order))
        # O vinculo sai antes dos ambientes
        self.assertLess(sql_rb.index("DROP TABLE openrisow.tbsss_agent_envs"),
                        sql_rb.index("DROP TABLE openrisow.tbsss_environments"))

        # Ordem de remocao: tickets antes de ambientes e perfis
        pos_tck = sql_rb.index("DROP TABLE openrisow.tbsss_tickets")
        pos_env = sql_rb.index("DROP TABLE openrisow.tbsss_environments")
        self.assertLess(pos_tck, pos_env)

    def test_hash_do_seed_confere_com_a_senha_documentada(self):
        """Regressao (F7.3): o hash do seed nao conferia com a senha do README §11.1 e nenhum usuario entrava."""
        from sss.core import security
        self.assertTrue(security.verify_password("Sss@Homolog2026!", ddl_builder.HOMOLOGATION_DEFAULT_PASSWORD_HASH))
        seed = "\n".join(ddl_builder.build_seed_statements(self.owner, self.prefixo))
        self.assertIn(ddl_builder.HOMOLOGATION_DEFAULT_PASSWORD_HASH, seed)

    def test_validacao_sem_hash_e_com_owner_prefixo_parametrizados(self):
        """99_validate_deploy: nao mostra password_hash, nao fixa owner/prefixo e respeita o limite de linha do SQL*Plus."""
        sql = ddl_builder.build_validation_script("SSS_APP", "abc_")
        self.assertNotIn("tbsss", sql.lower())
        self.assertNotIn("openrisow", sql.lower())
        self.assertNotIn("user_tables", sql.lower())
        self.assertIn("SSS_APP.abc_users", sql)
        self.assertIn("owner = 'SSS_APP'", sql)
        # password_hash so aparece dentro do CASE que diz se a senha esta definida (AGENTS §3.3).
        uses = [l for l in sql.splitlines() if "password_hash" in l]
        self.assertEqual(uses, ["       CASE WHEN u.password_hash IS NULL THEN 'N' ELSE 'Y' END AS senha_definida"])
        self.assertLessEqual(max(len(l) for l in sql.splitlines()), 2499)
        self.assertIn("GRANTS A PUBLIC", sql)
        self.assertNotIn("SELECT *", sql)

    def test_validacao_espera_o_registro_e_o_seed(self):
        """Os esperados vem do registro (objetos) e do proprio seed (minimo de linhas)."""
        sql = ddl_builder.build_validation_script(self.owner, self.prefixo)
        schema = sql_ident.names(self.prefixo)
        self.assertIn("'TABELAS' AS verificacao, '=' AS regra, {} AS esperado".format(len(schema)), sql)
        self.assertIn("'VERSAO DO ESQUEMA' AS verificacao, '=' AS regra, {} AS esperado".format(
            sql_ident.SCHEMA_VERSION), sql)
        seed = ddl_builder.build_seed_statements(self.owner, self.prefixo)
        count = ddl_builder._seed_rows_by_table(self.owner, self.prefixo)
        self.assertEqual(sum(count.values()), sum(1 for c in seed if c.lstrip().upper().startswith("MERGE INTO")))
        self.assertEqual(count["users"], 3)
        self.assertIn("'LINHAS TBSSS_SCRIPT_ENV' AS verificacao, '>=' AS regra, {} AS esperado".format(
            count["script_env"]), sql)
        # Resumo final com OK/FALHA em cada secao de verificacao.
        self.assertEqual(sql.count("'OK: nenhuma falha'"), 2)

    def test_gerar_scripts_sql_cli_e_init_db_flag(self):
        """CLI gerar_scripts_sql e init_db --generate-sql gravam arquivos validos em disco."""
        from sss.cli import generate_sql as gerar_scripts_sql

        with tempfile.TemporaryDirectory() as tmp_dir:
            ret = gerar_scripts_sql.main([
                "--owner", self.owner,
                "--prefix", sql_ident.PREFIX_PROD,
                "--out-dir", tmp_dir,
            ])
            self.assertEqual(ret, 0)
            suffix = "_%s_%s.sql" % (self.owner.lower(), sql_ident.PREFIX_PROD.rstrip("_"))
            for base in ("01_deploy_sss", "02_rollback_sss", "99_validate_deploy"):
                self.assertTrue(os.path.isfile(os.path.join(tmp_dir, base + suffix)), base)
            self.assertEqual(sorted(os.listdir(tmp_dir)),
                             sorted(b + suffix for b in (
                                 "01_deploy_sss", "02_rollback_sss", "04_add_exec_groups",
                                 "05_add_view_tech_docs", "06_add_script_input_access",
                                 "99_validate_deploy")))

        with tempfile.TemporaryDirectory() as tmp_dir2:
            ret = init_db.main([
                "--config", _EXAMPLE_CONFIG,
                "--owner-user", self.owner,
                "--generate-sql", tmp_dir2,
            ])
            self.assertEqual(ret, 0)
            suffix_cfg = "_%s_%s.sql" % (self.owner.lower(), sql_ident.default_prefix().rstrip("_").lower())
            self.assertTrue(os.path.isfile(os.path.join(tmp_dir2, "01_deploy_sss" + suffix_cfg)))
            self.assertTrue(os.path.isfile(os.path.join(tmp_dir2, "02_rollback_sss" + suffix_cfg)))

    def test_cr024_nome_dos_arquivos_com_owner_e_prefixo(self):
        """CR-024: <base>_<owner>_<prefixo>.sql; esquemas diferentes lado a lado; o deploy cita o seu rollback."""
        self.assertEqual(ddl_builder.sql_file_name("deploy", "OPENRISOW", "tbsss_"),
                         "01_deploy_sss_openrisow_tbsss.sql")
        self.assertEqual(ddl_builder.sql_file_name("grants", "sss_hml", "pfx_"), "03_grants_sss_sss_hml_pfx.sql")
        self.assertEqual(ddl_builder.sql_file_name("validate", "owner_x", "tb"), "99_validate_deploy_owner_x_tb.sql")
        from sss.cli import generate_sql as gerar_scripts_sql
        with tempfile.TemporaryDirectory() as tmp:
            for owner in ("OWNER_A", "OWNER_B"):
                self.assertEqual(gerar_scripts_sql.main(["--owner", owner, "--prefix", "tbsdev_",
                                                         "--out-dir", tmp]), 0)
            names = sorted(os.listdir(tmp))
            self.assertEqual(len(names), 12, names)
            with open(os.path.join(tmp, "01_deploy_sss_owner_b_tbsdev.sql"), encoding="utf-8") as f:
                self.assertIn("rode antes o 02_rollback_sss_owner_b_tbsdev.sql", f.read())

    def test_generate_sql_prefixo_padrao_do_ambiente(self):
        """Sem --prefix nem config, o prefixo e o do ambiente: SSS_ENV, senao SSS_INSTALL_TYPE, senao a pasta."""
        from sss.cli import generate_sql
        casos = (({"SSS_ENV": "PROD"}, "tbsprd"), ({"SSS_ENV": "DEV"}, "tbsdev"),
                 ({"SSS_INSTALL_TYPE": "PROD"}, "tbsprd"),
                 ({"SSS_ENV": "DEV", "SSS_INSTALL_TYPE": "PROD"}, "tbsdev"))
        for env, expected in casos:
            limpo = {k: v for k, v in os.environ.items() if k not in ("SSS_ENV", "SSS_INSTALL_TYPE")}
            limpo.update(env)
            with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, limpo, clear=True), \
                    mock.patch("sys.stdout", new_callable=io.StringIO):
                self.assertEqual(generate_sql.main(["--owner", "openrisow", "--out-dir", tmp]), 0)
                self.assertEqual(sorted(os.listdir(tmp)),
                                 sorted("%s_openrisow_%s.sql" % (b, expected) for b in
                                        ("01_deploy_sss", "02_rollback_sss", "04_add_exec_groups",
                                         "05_add_view_tech_docs", "06_add_script_input_access",
                                         "99_validate_deploy")), env)

    def test_generate_sql_prefix_valido_vence_o_ambiente(self):
        from sss.cli import generate_sql
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"SSS_ENV": "DEV"}), \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(generate_sql.main(["--owner", "openrisow", "--prefix", "tbsprd_",
                                                "--out-dir", tmp]), 0)
            self.assertIn("01_deploy_sss_openrisow_tbsprd.sql", os.listdir(tmp))

    def test_generate_sql_prefix_invalido_sai_com_2_sem_gravar(self):
        from sss.cli import generate_sql
        for prefix in ("tbsss_", "TBSDEV_", "ssdev_", "tbsdev", ""):
            with tempfile.TemporaryDirectory() as tmp:
                out = os.path.join(tmp, "sql")
                with mock.patch("sys.stderr", new_callable=io.StringIO) as err, \
                        mock.patch("sys.stdout", new_callable=io.StringIO) as std:
                    self.assertEqual(generate_sql.main(["--prefix", prefix, "--out-dir", out]), 2)
                    self.assertEqual(generate_sql.main(["--prefix", prefix, "--stdout", "deploy"]), 2)
                self.assertIn("tbsdev_", err.getvalue())
                self.assertIn("tbsprd_", err.getvalue())
                self.assertEqual(std.getvalue(), "")
                self.assertFalse(os.path.exists(out), prefix)


class TestExecGroupsAddScript(unittest.TestCase):
    """CR-042 (G1, D-G1): script aditivo 04_add_exec_groups para os bancos v1 de 20 tabelas."""

    def setUp(self):
        self.sql = ddl_builder.ascii_sql(ddl_builder.build_exec_groups_add_script(
            "openrisow", "tbsdev_", {"web": "sss_web", "agent": "sss_agt"}))

    def test_nome_do_arquivo(self):
        self.assertEqual(ddl_builder.sql_file_name("add_exec_groups", "OPENRISOW", "tbsdev_"),
                         "04_add_exec_groups_openrisow_tbsdev.sql")

    def test_so_ascii_e_nada_apagado(self):
        self.assertTrue(all(ord(c) < 128 for c in self.sql))
        # ON DELETE das FKs e o privilegio DELETE dos GRANTs nao apagam nada; o resto nao pode aparecer.
        sem_fk = "\n".join(l for l in self.sql.splitlines() if not l.startswith("GRANT "))
        sem_fk = sem_fk.replace("ON DELETE CASCADE", "").replace("ON DELETE SET NULL", "")
        for word in ("DROP", "DELETE", "TRUNCATE", "MODIFY", "RENAME"):
            self.assertNotIn(word, sem_fk.upper(), word)
        self.assertNotIn("ALTER TABLE openrisow.tbsdev_tickets", self.sql)
        self.assertIn("WHENEVER SQLERROR EXIT FAILURE ROLLBACK;", self.sql)
        self.assertTrue(self.sql.rstrip().endswith("EXIT;"))

    def test_cria_so_os_objetos_das_tabelas_novas_e_todos(self):
        novas = set(ddl_builder.EXEC_GROUP_ENTITIES)
        esperados = [item for item in ddl_builder.build_ddl_statements("openrisow", "tbsdev_")
                     if item.entity in novas]
        outros = [item for item in ddl_builder.build_ddl_statements("openrisow", "tbsdev_")
                  if item.entity not in novas]
        for item in esperados:
            self.assertIn("-- %s %s\n" % (item.kind, item.name), self.sql)
        for item in outros:
            self.assertNotIn("-- %s %s\n" % (item.kind, item.name), self.sql)
        self.assertIn("CREATE UNIQUE INDEX openrisow.ix_tbsdev_grn_run ON openrisow.tbsdev_group_runs "
                      "((CASE WHEN status = ''RUNNING'' THEN group_id END))", self.sql)

    def test_todo_create_e_alter_protegido_contra_ja_existe(self):
        blocos = self.sql.count("EXECUTE IMMEDIATE '")
        criados = [item for item in ddl_builder.build_ddl_statements("openrisow", "tbsdev_")
                   if item.entity in ddl_builder.EXEC_GROUP_ENTITIES and item.kind != "TRIGGER"]
        self.assertEqual(blocos, len(criados))
        self.assertEqual(self.sql.count("IF SQLCODE NOT IN (-955, -2260, -2261, -2264, -2275, -1408) THEN"), blocos)
        self.assertEqual(self.sql.count("CREATE OR REPLACE TRIGGER"), 4)
        for line in self.sql.splitlines():
            if line.startswith(("CREATE ", "ALTER ")) and not line.startswith("CREATE OR REPLACE TRIGGER "):
                self.fail("comando fora do bloco protegido: %s" % line)

    def test_merge_da_funcionalidade_e_do_vinculo_do_administrador(self):
        self.assertIn("USING (SELECT 'MANAGE_EXEC_GROUPS' AS code FROM DUAL)", self.sql)
        self.assertIn("WHERE p.name = 'ADMINISTRADOR' AND f.code = 'MANAGE_EXEC_GROUPS'", self.sql)
        self.assertEqual(self.sql.count("MERGE INTO"), 2)
        self.assertLess(self.sql.index("MERGE INTO"), self.sql.index("COMMIT;"))

    def test_grants_so_das_tabelas_novas(self):
        grants = [l for l in self.sql.splitlines() if l.startswith("GRANT ")]
        self.assertTrue(grants)
        for g in grants:
            self.assertTrue(any("openrisow.%s " % n in g for e in ddl_builder.EXEC_GROUP_ENTITIES
                                for n in ("tbsdev_" + e, "sq_tbsdev_" + e)), g)
        self.assertIn("GRANT SELECT, UPDATE ON openrisow.tbsdev_group_runs TO sss_agt;", grants)
        self.assertIn("GRANT SELECT, INSERT, UPDATE ON openrisow.tbsdev_group_runs TO sss_web;", grants)
        self.assertNotIn("PUBLIC", self.sql)

    def test_comentarios_so_das_tabelas_novas(self):
        comments = [l for l in self.sql.splitlines() if l.startswith("COMMENT ON")]
        self.assertTrue(comments)
        for c in comments:
            self.assertRegex(c, r"openrisow\.tbsdev_(exec_groups|exec_group_steps|group_runs|group_run_steps)[ .]")


class TestViewTechDocsAddScript(unittest.TestCase):
    """Script aditivo do CR-043 (D-M1): so o MERGE de VIEW_TECH_DOCS e do vinculo com o ADMINISTRADOR."""

    def setUp(self):
        self.sql = ddl_builder.ascii_sql(ddl_builder.build_view_tech_docs_add_script("openrisow", "tbsdev_"))

    def test_nome_do_arquivo(self):
        self.assertEqual(ddl_builder.sql_file_name("add_view_tech_docs", "OPENRISOW", "tbsdev_"),
                         "05_add_view_tech_docs_openrisow_tbsdev.sql")

    def test_so_merge_da_funcionalidade_e_do_vinculo(self):
        self.assertTrue(all(ord(c) < 128 for c in self.sql))
        self.assertIn("USING (SELECT 'VIEW_TECH_DOCS' AS code FROM DUAL)", self.sql)
        self.assertIn("WHERE p.name = 'ADMINISTRADOR' AND f.code = 'VIEW_TECH_DOCS'", self.sql)
        self.assertEqual(self.sql.count("MERGE INTO"), 2)
        self.assertLess(self.sql.rindex("MERGE INTO"), self.sql.index("COMMIT;"))
        for word in ("DROP", "DELETE", "TRUNCATE", "ALTER", "CREATE", "GRANT", "MODIFY", "RENAME"):
            self.assertIsNone(re.search(r"\b%s\b" % word, self.sql.upper()), word)
        self.assertIn("WHENEVER SQLERROR EXIT FAILURE ROLLBACK;", self.sql)
        self.assertTrue(self.sql.rstrip().endswith("EXIT;"))

    def test_mesmo_merge_do_seed(self):
        seed = [s for s in ddl_builder.build_seed_statements("openrisow", "tbsdev_") if "'VIEW_TECH_DOCS'" in s]
        self.assertEqual(len(seed), 2)
        for statement in seed:
            self.assertIn(ddl_builder.ascii_sql(statement), self.sql)

    def test_versionados_em_docs_sql_iguais_ao_gerador(self):
        for prefix in ("tbsdev_", "tbsprd_"):
            name = ddl_builder.sql_file_name("add_view_tech_docs", "openrisow", prefix)
            with open(os.path.join(_testenv.APP_DIR, "docs", "sql", name), encoding="ascii") as f:
                self.assertEqual(f.read(), ddl_builder.ascii_sql(
                    ddl_builder.build_view_tech_docs_add_script("openrisow", prefix)), name)


class TestScriptInputAccessAddScript(unittest.TestCase):
    """Script aditivo: MERGE de SCRIPT_INPUT_ACCESS e vinculo somente com o ADMINISTRADOR."""

    def setUp(self):
        self.sql = ddl_builder.ascii_sql(
            ddl_builder.build_script_input_access_add_script("openrisow", "tbsdev_")
        )

    def test_nome_do_arquivo(self):
        self.assertEqual(
            ddl_builder.sql_file_name("add_script_input_access", "OPENRISOW", "tbsdev_"),
            "06_add_script_input_access_openrisow_tbsdev.sql",
        )

    def test_so_merge_da_funcionalidade_e_do_vinculo(self):
        self.assertTrue(all(ord(c) < 128 for c in self.sql))
        self.assertIn("USING (SELECT 'SCRIPT_INPUT_ACCESS' AS code FROM DUAL)", self.sql)
        self.assertIn(
            "WHERE p.name = 'ADMINISTRADOR' AND f.code = 'SCRIPT_INPUT_ACCESS'", self.sql
        )
        self.assertEqual(self.sql.count("MERGE INTO"), 2)
        self.assertLess(self.sql.rindex("MERGE INTO"), self.sql.index("COMMIT;"))
        for word in ("DROP", "DELETE", "TRUNCATE", "ALTER", "CREATE", "GRANT", "MODIFY", "RENAME"):
            self.assertIsNone(re.search(r"\b%s\b" % word, self.sql.upper()), word)
        self.assertIn("WHENEVER SQLERROR EXIT FAILURE ROLLBACK;", self.sql)
        self.assertTrue(self.sql.rstrip().endswith("EXIT;"))

    def test_versionados_em_docs_sql_iguais_ao_gerador(self):
        for prefix in ("tbsdev_", "tbsprd_"):
            name = ddl_builder.sql_file_name("add_script_input_access", "openrisow", prefix)
            with open(os.path.join(_testenv.APP_DIR, "docs", "sql", name), encoding="ascii") as f:
                self.assertEqual(f.read(), ddl_builder.ascii_sql(
                    ddl_builder.build_script_input_access_add_script("openrisow", prefix)), name)


def _decode_unistr(sql):
    """Volta cada UNISTR('...') do script ao literal '...' original (o que o Oracle faz ao executar)."""
    def literal(match):
        body = re.sub(r"\\([0-9A-F]{4})", lambda m: chr(int(m.group(1), 16)), match.group(1))
        body = body.encode("utf-16-le", "surrogatepass").decode("utf-16-le")
        return "'%s'" % body
    return re.sub(r"UNISTR\('((?:[^']|'')*)'\)", literal, sql)


class TestAsciiSql(unittest.TestCase):
    """Decisao 16 A: o SQL gerado para o DBA sai so com ASCII, com os literais acentuados em UNISTR."""

    def test_literal_acentuado_vira_unistr_e_volta_igual(self):
        sql = "INSERT INTO t VALUES ('Gest\u00e3o d''\u00c1gua \\ x', 'ascii', '\U0001F600');\n"
        out = ddl_builder.ascii_sql(sql)
        self.assertEqual(out, "INSERT INTO t VALUES (UNISTR('Gest\\00E3o d''\\00C1gua \\005C x'), 'ascii', "
                              "UNISTR('\\D83D\\DE00'));\n")
        self.assertEqual(_decode_unistr(out), sql)

    def test_comentario_e_prompt_sem_acento_e_ascii_identico(self):
        sql = ("PROMPT Cria\u00e7\u00e3o das tabelas\n"
               "-- REGRA: AGENTS.md \u00a7 4.2 \u2014 n\u00ba 1\n"
               "SELECT 'a' FROM dual; -- coment\u00e1rio com 'aspas\n")
        self.assertEqual(ddl_builder.ascii_sql(sql),
                         "PROMPT Criacao das tabelas\n"
                         "-- REGRA: AGENTS.md secao  4.2 - no 1\n"
                         "SELECT 'a' FROM dual; -- comentario com 'aspas\n")
        ascii_only = "SELECT 'it''s' FROM dual;\n-- ok\nPROMPT fim\n"
        self.assertEqual(ddl_builder.ascii_sql(ascii_only), ascii_only)

    def test_scripts_gerados_so_ascii_e_seed_preservado(self):
        from sss.cli import generate_sql
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(generate_sql.main(["--owner", "openrisow", "--prefix", "tbsdev_",
                                                "--out-dir", tmp]), 0)
            for name in os.listdir(tmp):
                with open(os.path.join(tmp, name), "rb") as f:
                    data = f.read()
                self.assertEqual([b for b in data if b > 127], [], name)
            with open(os.path.join(tmp, "01_deploy_sss_openrisow_tbsdev.sql"), encoding="ascii") as f:
                deploy = f.read()
        self.assertIn("UNISTR(", deploy)
        seed = "\n".join(ddl_builder.build_seed_statements("openrisow", "tbsdev_"))
        accented = sorted(set(re.findall(r"'((?:[^']|'')*[^\x00-\x7f](?:[^']|'')*)'", seed)))
        self.assertTrue(accented, "o seed tem textos com acento")
        decoded = _decode_unistr(deploy)
        for text in accented:
            self.assertIn("'%s'" % text, decoded)

    def test_seed_scripts_tem_grupo_categoria_etapa_validos(self):
        """Todos os 14 utilitarios de DEFAULT_SCRIPTS tem grupo, categoria e etapa <= 50 chars."""
        self.assertEqual(len(ddl_builder.DEFAULT_SCRIPTS), 14)
        for scr in ddl_builder.DEFAULT_SCRIPTS:
            name, _desc, grp, cat, stg = scr[0], scr[1], scr[2], scr[3], scr[4]
            for field_val in (grp, cat, stg):
                self.assertTrue(isinstance(field_val, str) and field_val.strip(), name)
                self.assertLessEqual(len(field_val.strip()), 50, name)


if __name__ == "__main__":
    unittest.main()
