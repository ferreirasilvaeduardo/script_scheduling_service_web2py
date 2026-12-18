# -*- coding: utf-8 -*-
"""Testes de conformidade do esquema Oracle e identificadores do SSS.

Cobertura obrigatoria (AGENTS.md §7.4):
- Todos os identificadores com len <= 30 com tbsdev_, tbsprd_ e o pior caso 'abcdefg_' (8 caracteres);
- Todos em ASCII casando ^[a-z][a-z0-9_]*$;
- Toda FK com indice ou UK cuja coluna lider e a FK;
- Toda tabela com sequence, trigger _bi e id NUMBER(10) NOT NULL;
- Toda coluna VARCHAR2 com CHAR explicito;
- Toda flag CHAR(1) com CK IN ('S','N');
- 24 tabelas exatas (CR-007: controle; Fase 2: upload_dirs; Fase 3: sem tabela de saida; Etapa 2: agent_envs;
  CR-040: settings; CR-042: os quatro de grupos de execucao);
- Teste negativo de identificador com 31 caracteres;
- Colunas de registro do CR-006 e README §10 igual ao registro.
"""
import copy
import os
import re
import unittest

from tests.support import _testenv  # noqa: F401 - ajusta sys.path sem importar gluon

from sss.core import sql_ident
from sss.core.sql_ident import (
                                TABLES,
                                FBI_TCK_QUEUE_EXPR,
                                FBI_TCK_RUN_EXPR,
                                names,
                                qualify,
                                all_identifiers,
                                validate_name,
                                validate_owner,
                                validate_prefix,
                                validate_registry,
                                )


class TestDbSchema(unittest.TestCase):
    """Bateria de testes de schema do modelo Oracle 11gR2."""

    def test_environment_credentials_schema(self):
        environment = TABLES["environments"]
        columns = environment["colunas"]
        self.assertEqual(columns["environment_user"]["tipo"], "VARCHAR2(128 CHAR)")
        self.assertEqual(columns["environment_password_enc"]["tipo"], "VARCHAR2(4000 CHAR)")
        self.assertFalse(environment["indices"], "credenciais nao introduzem indice")
        self.assertIn("environment_user IS NULL", environment["cks"]["cred"]["expr"])
        self.assertIn("environment_password_enc IS NOT NULL", environment["cks"]["cred"]["expr"])
        self.assertIn("environment_password_enc LIKE 'enc1:%'", environment["cks"]["cred"]["expr"])
        self.assertIn("INSTR(connection, '@') = 0", environment["cks"]["connection"]["expr"])

    def test_settings_schema(self):
        """CR-040 (C1): chave-valor por escopo, UK escopo+chave, CK do escopo, sem FK, indice ou LOB."""
        settings = TABLES["settings"]
        self.assertEqual(settings["abrev"], "stg")
        self.assertEqual(list(settings["colunas"].keys()), [
            "id", "scope", "setting_key", "setting_value",
            "created_at", "created_by", "updated_at", "updated_by",
        ])
        columns = settings["colunas"]
        self.assertEqual(columns["scope"]["tipo"], "VARCHAR2(30 CHAR)")
        self.assertEqual(columns["setting_key"]["tipo"], "VARCHAR2(64 CHAR)")
        self.assertEqual(columns["setting_value"]["tipo"], "VARCHAR2(1000 CHAR)")
        for name in ("id", "scope", "setting_key", "setting_value"):
            self.assertTrue(columns[name]["not_null"], name)
        self.assertEqual(settings["uks"]["scope_key"]["colunas"], ("scope", "setting_key"))
        self.assertEqual(list(settings["cks"].keys()), ["scope", "upd"])
        self.assertFalse(settings["fks"], "o escopo entra pelo nome, sem FK")
        self.assertFalse(settings["indices"], "so a PK e a UK")
        self.assertIsNone(settings["trigger_bu"])

    def test_settings_scope_rule_matches_boot_names(self):
        """A CK do escopo usa as mesmas regras de nome do boot (agente* e web*) e aceita GLOBAL."""
        from sss.config import sss_config
        self.assertEqual(sql_ident.WEB_NAME_PATTERN, sss_config._RE_WEB_NAME.pattern)
        expr = TABLES["settings"]["cks"]["scope"]["expr"]
        self.assertEqual(expr, sql_ident.SETTINGS_SCOPE_EXPR)
        self.assertTrue(expr.startswith("scope = 'GLOBAL' OR REGEXP_LIKE(scope, '"))
        regex = re.compile(re.search(r"REGEXP_LIKE\(scope, '([^']+)'\)", expr).group(1))
        for ok in ("agente0001", "agente-x_9", "web0001", "web", "agente"):
            self.assertTrue(regex.match(ok), ok)
        for bad in ("GLOBAL", "global", "Agente0001", "web 1", "agente" + "x" * 25, "web" + "x" * 28,
                    "worker01", ""):
            self.assertFalse(regex.match(bad), bad)

    def test_dezessete_tabelas_exatas(self):
        """Verifica presenca e contagem exata das 24 tabelas do README §10 (Fase 5; CR-040; CR-042)."""
        entities_expected = [
            "environments",
            "profiles",
            "features",
            "profile_feature",
            "profile_env",
            "scripts",
            "profile_script",
            "script_env",
            "users",
            "parameters",
            "script_param",
            "schedules",
            "tickets",
            "agents",
            "audit",
            "control",
            "upload_dirs",
            "param_records",
            "agent_envs",
            "settings",
            "exec_groups",
            "exec_group_steps",
            "group_runs",
            "group_run_steps",
        ]
        self.assertEqual(len(TABLES), 24, "Devem existir exatamente 24 tabelas")
        self.assertEqual(list(TABLES.keys()), entities_expected)

    def test_reproducao_exata_readme_9_2(self):
        """Verifica que nomes('tbsss_') reproduz exatamente a tabela do README §9.2."""
        expected_readme = [
            # (entidade, abrev, sequence, trigger, pk)
            ("environments", "env", "sq_tbsss_environments", "tr_tbsss_env_bi", "pk_tbsss_environments"),
            ("profiles", "prf", "sq_tbsss_profiles", "tr_tbsss_prf_bi", "pk_tbsss_profiles"),
            ("features", "fea", "sq_tbsss_features", "tr_tbsss_fea_bi", "pk_tbsss_features"),
            ("profile_feature", "pfea", "sq_tbsss_profile_feature", "tr_tbsss_pfea_bi", "pk_tbsss_profile_feature"),
            ("profile_env", "penv", "sq_tbsss_profile_env", "tr_tbsss_penv_bi", "pk_tbsss_profile_env"),
            ("scripts", "scr", "sq_tbsss_scripts", "tr_tbsss_scr_bi", "pk_tbsss_scripts"),
            ("profile_script", "pscr", "sq_tbsss_profile_script", "tr_tbsss_pscr_bi", "pk_tbsss_profile_script"),
            ("script_env", "senv", "sq_tbsss_script_env", "tr_tbsss_senv_bi", "pk_tbsss_script_env"),
            ("users", "usr", "sq_tbsss_users", "tr_tbsss_usr_bi", "pk_tbsss_users"),
            ("parameters", "prm", "sq_tbsss_parameters", "tr_tbsss_prm_bi", "pk_tbsss_parameters"),
            ("script_param", "sprm", "sq_tbsss_script_param", "tr_tbsss_sprm_bi", "pk_tbsss_script_param"),
            ("schedules", "sch", "sq_tbsss_schedules", "tr_tbsss_sch_bi", "pk_tbsss_schedules"),
            ("tickets", "tck", "sq_tbsss_tickets", "tr_tbsss_tck_bi", "pk_tbsss_tickets"),
            ("agents", "agt", "sq_tbsss_agents", "tr_tbsss_agt_bi", "pk_tbsss_agents"),
            ("audit", "aud", "sq_tbsss_audit", "tr_tbsss_aud_bi", "pk_tbsss_audit"),
            ("control", "ctl", "sq_tbsss_control", "tr_tbsss_ctl_bi", "pk_tbsss_control"),
            ("upload_dirs", "upl", "sq_tbsss_upload_dirs", "tr_tbsss_upl_bi", "pk_tbsss_upload_dirs"),
            ("param_records", "prc", "sq_tbsss_param_records", "tr_tbsss_prc_bi", "pk_tbsss_param_records"),
            ("agent_envs", "aenv", "sq_tbsss_agent_envs", "tr_tbsss_aenv_bi", "pk_tbsss_agent_envs"),
            ("settings", "stg", "sq_tbsss_settings", "tr_tbsss_stg_bi", "pk_tbsss_settings"),
        ]

        schema = names("tbsss_")
        for ent, abbr, seq, trg, pk in expected_readme:
            self.assertIn(ent, schema, "Entidade '{}' ausente no resultado de nomes()".format(ent))
            t = schema[ent]
            self.assertEqual(t["abrev"], abbr, "Abrev divergente em {}".format(ent))
            self.assertEqual(t["sequence"], seq, "Sequence divergente em {}".format(ent))
            self.assertEqual(t["trigger"], trg, "Trigger divergente em {}".format(ent))
            self.assertEqual(t["trigger_bi"], trg, "Trigger_bi divergente em {}".format(ent))
            self.assertEqual(t["pk"], pk, "PK divergente em {}".format(ent))
            self.assertEqual(t["tabela"], "tbsss_" + sql_ident.physical(ent), "Nome de tabela divergente em {}".format(ent))

    def test_limite_30_caracteres_config_example_e_pior_caso(self):
        """Valida len <= 30 com os prefixos fixos tbsdev_ e tbsprd_ e com o pior caso de 8 caracteres."""
        self.assertEqual(sql_ident.PREFIX_DEV, "tbsdev_")
        self.assertEqual(sql_ident.PREFIX_PROD, "tbsprd_")
        self.assertEqual(sql_ident.default_prefix("DEV"), sql_ident.PREFIX_DEV)
        self.assertEqual(sql_ident.default_prefix("PROD"), sql_ident.PREFIX_PROD)
        worst = "abcdefg_"
        self.assertEqual(len(worst), 8)
        self.assertEqual(validate_prefix(worst), worst)
        prefixes_for_test = [sql_ident.PREFIX_DEV, sql_ident.PREFIX_PROD, worst]

        for pref in prefixes_for_test:
            self.assertTrue(
                validate_registry(pref),
                "Registro deve ser valido com prefixo '{}'".format(pref),
            )
            all_value = all_identifiers(pref)
            for ident in all_value:
                self.assertLessEqual(
                    len(ident),
                    30,
                    "Identificador '{}' com prefixo '{}' excede 30 caracteres (len={})".format(
                        ident, pref, len(ident)
                    ),
                )

    def test_todos_identificadores_ascii_lowercase(self):
        """Verifica se todos os identificadores casam com ^[a-z][a-z0-9_]*$."""
        all_value = all_identifiers("tbsss_")
        re_default = re.compile(r"^[a-z][a-z0-9_]*$")
        for ident in all_value:
            self.assertIsNotNone(
                re_default.fullmatch(ident),
                "Identificador '{}' nao atende ao padrao ASCII lowercase ^[a-z][a-z0-9_]*$".format(
                    ident
                ),
            )

    def test_estrutura_padrao_id_sequence_trigger_bi(self):
        """Garante que toda tabela tem sequence, trigger _bi e coluna 'id NUMBER(10) NOT NULL'."""
        schema = names("tbsss_")
        for entity, t in schema.items():
            cols = t["colunas"]
            self.assertIn("id", cols, "Tabela '{}' deve possuir coluna 'id'".format(entity))
            id_col = cols["id"]
            self.assertEqual(id_col["tipo"], "NUMBER(10)", "id em '{}' deve ser NUMBER(10)".format(entity))
            self.assertTrue(id_col["not_null"], "id em '{}' deve ser NOT NULL".format(entity))
            self.assertEqual(t["pk"], "pk_tbsss_" + sql_ident.physical(entity))
            self.assertEqual(t["sequence"], "sq_tbsss_" + sql_ident.physical(entity))
            self.assertTrue(t["trigger_bi"].startswith("tr_tbsss_"))
            self.assertTrue(t["trigger_bi"].endswith("_bi"))

    def test_fks_possuem_indice_ou_uk_com_coluna_lider(self):
        """Garante que toda FK filha tem indice (ou UK/PK) cuja coluna lider e a FK (AGENTS §4.7)."""
        schema = names("tbsss_")
        for entity, t in schema.items():
            for fk_name, fk_info in t["fks"].items():
                fk_col_leader = fk_info["colunas"][0]
                covered = False

                # Verifica se a PK cobre
                if TABLES[entity]["pk"]["colunas"][0] == fk_col_leader:
                    covered = True

                # Verifica se alguma UK cobre
                if not covered:
                    for uk_info in t["uks"].values():
                        if uk_info["colunas"][0] == fk_col_leader:
                            covered = True
                            break

                # Verifica se algum indice cobre
                if not covered:
                    for ix_info in t["indices"].values():
                        if ix_info["colunas"] and ix_info["colunas"][0] == fk_col_leader:
                            covered = True
                            break

                self.assertTrue(
                    covered,
                    "FK '{}' em '{}' (coluna lider '{}') nao possui indice/UK/PK com coluna lider correspondente".format(
                        fk_name, entity, fk_col_leader
                    ),
                )

    def test_varchar2_com_char_explicito(self):
        """Garante que toda coluna VARCHAR2 declara 'CHAR' explicitamente (AGENTS §4.6)."""
        re_varchar = re.compile(r"^VARCHAR2\(\d+ CHAR\)$")
        for entity, defn in TABLES.items():
            for col_name, col_info in defn["colunas"].items():
                kind = col_info["tipo"]
                if kind.startswith("VARCHAR2"):
                    self.assertIsNotNone(
                        re_varchar.fullmatch(kind),
                        "Coluna '{}.{}' tem tipo '{}' sem 'CHAR' explicito".format(
                            entity, col_name, kind
                        ),
                    )

    def test_flags_char1_com_ck_sn(self):
        """Garante que toda coluna CHAR(1) possui CK IN ('Y','N') correspondente."""
        for entity, defn in TABLES.items():
            cks_of_table = [ck["expr"] for ck in defn["cks"].values()]
            for col_name, col_info in defn["colunas"].items():
                if col_info["tipo"] == "CHAR(1)":
                    has_ck = False
                    for expr in cks_of_table:
                        if col_name in expr and ("'Y'" in expr and "'N'" in expr):
                            has_ck = True
                            break
                    self.assertTrue(
                        has_ck,
                        "Coluna flag '{}.{}' CHAR(1) deve possuir CK IN ('Y','N')".format(
                            entity, col_name
                        ),
                    )

    def test_triggers_extras_imutabilidade(self):
        """Verifica configuracao de triggers _bu para chaves naturais imutaveis."""
        self.assertIsNotNone(TABLES["environments"]["trigger_bu"])
        self.assertEqual(TABLES["environments"]["trigger_bu"]["coluna_imutavel"], "name")
        self.assertIsNotNone(TABLES["users"]["trigger_bu"])
        self.assertEqual(TABLES["users"]["trigger_bu"]["coluna_imutavel"], "login")

        # Nenhuma outra tabela deve ter trigger_bu
        for ent, defn in TABLES.items():
            if ent not in ("environments", "users"):
                self.assertIsNone(
                    defn["trigger_bu"],
                    "Tabela '{}' nao deve possuir trigger_bu".format(ent),
                )

    def test_colunas_registro_cr006(self):
        """CR-006 (README §10): 22 tabelas com created/updated at/by no fim e CK _upd; auditoria sem."""
        expected = [
            ("created_at", "DATE", True, "SYSDATE"),
            ("created_by", "VARCHAR2(40 CHAR)", True, None),
            ("updated_at", "DATE", False, None),
            ("updated_by", "VARCHAR2(40 CHAR)", False, None),
        ]
        schema = names("tbsss_")
        for entity, defn in TABLES.items():
            cols = list(defn["colunas"].items())
            if entity in sql_ident.TABLES_WITHOUT_RECORD:
                names_cols = [c for c, _ in cols]
                for c in ("created_by", "updated_at", "updated_by"):
                    self.assertNotIn(c, names_cols, "{} nao recebe {}".format(entity, c))
                self.assertNotIn("upd", defn["cks"])
                continue
            got = [(n, c["tipo"], c["not_null"], c["default"]) for n, c in cols[-4:]]
            self.assertEqual(got, expected, "Colunas de registro em {}".format(entity))
            self.assertEqual(defn["cks"]["upd"]["expr"], sql_ident.CK_RECORD_EXPR)
            abbr = defn["abrev"]
            self.assertIn("ck_tbsss_{}_upd".format(abbr), schema[entity]["cks"])
        self.assertEqual(sql_ident.TABLES_WITHOUT_RECORD, ("audit", "control"))
        self.assertEqual(
            sum(1 for e in TABLES if "upd" in TABLES[e]["cks"]), 22)

    def test_registro_cr042_grupos_de_execucao(self):
        """CR-042 (G1): FKs e cascatas, estados, uma execucao em andamento por grupo (D-G3) e passos sem buraco."""
        egs, grn, grs = TABLES["exec_group_steps"], TABLES["group_runs"], TABLES["group_run_steps"]
        self.assertEqual(egs["fks"]["grp"]["on_delete"], "CASCADE")
        self.assertIsNone(grn["fks"]["grp"]["on_delete"], "grupo com execucao nunca e apagado")
        self.assertEqual(grs["fks"]["run"]["on_delete"], "CASCADE")
        self.assertEqual(grs["fks"]["tck"]["on_delete"], "SET NULL")
        self.assertEqual(egs["uks"]["grp_ord"]["colunas"], ("group_id", "step_order"))
        self.assertEqual(grs["uks"]["run_ord"]["colunas"], ("run_id", "step_order"))
        run = grn["indices"]["run"]
        self.assertTrue(run["fbi"] and run["unico"])
        self.assertEqual(run["expr"], "((CASE WHEN status = 'RUNNING' THEN group_id END))")
        self.assertIn(sql_ident.FBI_GRN_RUN_GROUP_CASE, run["expr"])
        self.assertEqual(grn["cks"]["stat"]["expr"], "status IN ('RUNNING','SUCCESS','FAILED','CANCELLED')")
        self.assertEqual(grs["cks"]["stat"]["expr"],
                         "status IN ('WAITING','QUEUED','SUCCESS','FAILED','CANCELLED')")
        for t in (egs, grs):
            self.assertEqual(t["cks"]["fail"]["expr"], "on_failure IN ('STOP', 'CONTINUE')")
        self.assertEqual(egs["colunas"]["on_failure"]["default"], "'STOP'")
        self.assertEqual(grs["colunas"]["status"]["default"], "'WAITING'")
        self.assertEqual(grs["colunas"]["submitted_params"]["tipo"],
                         TABLES["tickets"]["colunas"]["submitted_params"]["tipo"])
        self.assertEqual(egs["colunas"]["params_json"]["tipo"], TABLES["schedules"]["colunas"]["params_json"]["tipo"])

    def test_registro_cr007(self):
        """CR-007: versao do esquema, controle de linha unica, indice unico da ocorrencia, colunas e tamanhos."""
        self.assertIsInstance(sql_ident.SCHEMA_VERSION, int)
        self.assertGreaterEqual(sql_ident.SCHEMA_VERSION, 1)
        ctl = TABLES["control"]
        self.assertEqual(ctl["cks"]["id"]["expr"], "id = 1")
        # CR-030: sem as colunas da concessao do purge.
        self.assertEqual(list(ctl["colunas"]), ["id", "schema_version", "version_applied_at", "version_applied_by"])
        schema = names("tbsss_")
        occ = schema["tickets"]["indices"]["ix_tbsss_tck_occur"]
        self.assertTrue(occ["unico"] and occ["fbi"])
        self.assertEqual(occ["expr"], sql_ident.FBI_TCK_OCCUR_EXPR)
        self.assertFalse(schema["tickets"]["indices"]["ix_tbsss_tck_queue"]["unico"])
        self.assertEqual(schema["tickets"]["indices"]["ix_tbsss_tck_hist"]["colunas"], ("script_id", "created_at"))
        self.assertEqual(schema["schedules"]["indices"]["ix_tbsss_sch_next"]["colunas"],
                         ("active", "next_run_at", "id"))
        self.assertIn("'INTERNAL_ERROR'", TABLES["schedules"]["cks"]["pause"]["expr"])
        self.assertEqual(TABLES["tickets"]["colunas"]["process_id"]["tipo"], "NUMBER(10)")
        self.assertEqual(TABLES["agents"]["colunas"]["hostname"]["tipo"], "VARCHAR2(255 CHAR)")
        self.assertEqual(TABLES["agents"]["colunas"]["environments"]["tipo"], "VARCHAR2(1000 CHAR)")
        self.assertIn("critical_config", TABLES["agents"]["colunas"])
        # CR-011: sem hash do script.
        for ent, col in (("scripts", "sha256_homologado"), ("tickets", "arquivo_sha256")):
            self.assertNotIn(col, TABLES[ent]["colunas"])
            self.assertNotIn("sha", TABLES[ent]["cks"])

    def test_param_records_index_avoids_large_text_columns(self):
        indexes = TABLES["param_records"]["indices"]
        self.assertEqual(indexes["active"]["colunas"], ("active", "sort_order", "id"))
        self.assertFalse(any("group_code" in index["colunas"] for index in indexes.values()))

    def test_readme_10_colunas_iguais_ao_registro(self):
        """README §10 lista exatamente as colunas do registro, na mesma ordem (fonte unica)."""
        app_dir = _testenv.APP_DIR
        with open(os.path.join(app_dir, "README.md"), "r", encoding="utf-8") as f:
            text = f.read()
        section = text[text.index("## 10. Modelo de Dados"):text.index("## 11. Bootstrap")]
        chunks = re.split(r"\n### \d+\. `tbsss_(\w+)`[^\n]*\n", section)
        read = {}
        for i in range(1, len(chunks), 2):
            body = chunks[i + 1]
            m = re.search(r"\* \*\*Colunas:\*\*([^\n]*)\n((?:  \*[^\n]*\n)*)", body)
            self.assertIsNotNone(m, "Bloco de colunas ausente em {}".format(chunks[i]))
            if m.group(1).strip():
                cols = re.findall(r"`(\w+)(?: [^`]*)?`", m.group(1))
            else:
                cols = re.findall(r"^  \* `(\w+)", m.group(2), re.M)
            read[chunks[i]] = cols
        self.assertEqual(list(read.keys()), [defn["fisico"] for defn in TABLES.values()])
        for entity, defn in TABLES.items():
            self.assertEqual(read[defn["fisico"]], list(defn["colunas"].keys()),
                             "README §10 diverge do registro em {}".format(entity))

    def test_sem_lobs_e_varchar2_4000(self):
        """Verifica ausencia total de colunas LOB e uso de VARCHAR2(4000 CHAR) (Fase 5)."""
        self.assertEqual(TABLES["schedules"]["colunas"]["params_json"]["tipo"], "VARCHAR2(4000 CHAR)")
        self.assertEqual(TABLES["tickets"]["colunas"]["submitted_params"]["tipo"], "VARCHAR2(4000 CHAR)")
        for ent, defn in TABLES.items():
            self.assertNotIn("colunas_" + "lob", defn, "Tabela '{}' nao deve declarar LOB".format(ent))
            for col_name, col_info in defn["colunas"].items():
                self.assertNotIn("LOB", col_info["tipo"].upper(), "{}.{}".format(ent, col_name))

    def test_expressoes_fbi_literais(self):
        """Verifica que as constantes de FBI sao strings unicas identicas ao README."""
        # CR-013: colunas simples na frente e o inicio da espera (sem CASE: o Oracle elimina o sort).
        self.assertEqual(FBI_TCK_QUEUE_EXPR,
                         "(status, environment, priority, GREATEST(scheduled_at, created_at), id, script_id)")
        self.assertIn("CASE WHEN status = 'RUNNING' THEN agent_id END", FBI_TCK_RUN_EXPR)

        schema = names("tbsss_")
        tck_indexes = schema["tickets"]["indices"]
        self.assertIn("ix_tbsss_tck_queue", tck_indexes)
        self.assertEqual(tck_indexes["ix_tbsss_tck_queue"]["expr"], FBI_TCK_QUEUE_EXPR)
        self.assertTrue(tck_indexes["ix_tbsss_tck_queue"]["fbi"])

        self.assertIn("ix_tbsss_tck_run", tck_indexes)
        self.assertEqual(tck_indexes["ix_tbsss_tck_run"]["expr"], FBI_TCK_RUN_EXPR)
        self.assertTrue(tck_indexes["ix_tbsss_tck_run"]["fbi"])

    def test_validadores_owner_prefixo_e_qualificar(self):
        """Testa validacoes de owner, prefixo e qualificacao com casos validos e invalidos."""
        # Casos validos
        self.assertEqual(validate_owner("openrisow"), "openrisow")
        self.assertEqual(validate_owner("OWNER_123"), "OWNER_123")
        self.assertEqual(validate_prefix("tbsss_"), "tbsss_")
        self.assertEqual(validate_prefix("a1_"), "a1_")
        self.assertEqual(qualify("openrisow", "tbsss_tickets"), "openrisow.tbsss_tickets")
        self.assertEqual(
            qualify("openrisow", "tbsss_tickets", prefix="tbsss_"),
            "openrisow.tbsss_tickets",
        )

        # Casos invalidos em owner
        with self.assertRaises(ValueError):
            validate_owner("1owner")  # comeca com digito
        with self.assertRaises(ValueError):
            validate_owner("owner-invalido!")  # hifen/caractere especial
        with self.assertRaises(ValueError):
            validate_owner("a" * 31)  # excede 30 chars

        # Casos invalidos em prefixo
        with self.assertRaises(ValueError):
            validate_prefix("123456789")  # 9 caracteres excede 8
        with self.assertRaises(ValueError):
            validate_prefix("")  # vazio
        with self.assertRaises(ValueError):
            validate_prefix("tb-sss_")  # caractere especial

        # Casos invalidos em qualificar
        with self.assertRaises(ValueError):
            qualify("owner; DROP TABLE", "tbsss_tickets")
        with self.assertRaises(ValueError):
            qualify("openrisow", "tabela; DROP TABLE")

        # Nao ecoa se valor > 64 caracteres
        value_long = "x" * 70
        try:
            validate_owner(value_long)
            self.fail("Deveria lancar ValueError")
        except ValueError as e:
            self.assertNotIn(value_long, str(e), "Erro nao deve conter valor bruto longo")

    def test_negativo_identificador_31_caracteres_falha(self):
        """Prova deteccao: registro temporario com 31 caracteres faz validacao falhar."""
        # 1. Coluna com 31 caracteres
        reg_col_invalid = copy.deepcopy(TABLES)
        col_31 = "coluna_com_trinta_e_um_chars_xy"  # len = 31
        self.assertEqual(len(col_31), 31)
        reg_col_invalid["environments"]["colunas"][col_31] = {
            "name": col_31,
            "tipo": "VARCHAR2(10 CHAR)",
            "not_null": False,
            "default": None,
        }
        with self.assertRaises(ValueError) as ctx:
            validate_registry("tbsss_", tables=reg_col_invalid)
        self.assertIn("excede 30 caracteres", str(ctx.exception))

        # 2. Constraint UK que gera nome com 31 caracteres
        reg_uk_invalid = copy.deepcopy(TABLES)
        # uk_ + tbsss_ (6) + amb (3) + _ (1) = 13. Se sufixo tiver 18 chars -> total 31 chars
        suffix_18 = "sufixo_com_18_char"  # len = 18
        self.assertEqual(len("uk_tbsss_amb_" + suffix_18), 31)
        reg_uk_invalid["environments"]["uks"]["invalido"] = {
            "sufixo": suffix_18,
            "colunas": ("name",),
        }
        with self.assertRaises(ValueError) as ctx:
            validate_registry("tbsss_", tables=reg_uk_invalid)
        self.assertIn("excede 30 caracteres", str(ctx.exception))

    def test_scripts_grupo_categoria_etapa_obrigatorios_50_chars(self):
        """tbsss_scripts exige grupo, categoria e etapa NOT NULL VARCHAR2(50 CHAR) com TRIM."""
        scr = TABLES["scripts"]
        for col in ("script_group", "category", "stage"):
            meta = scr["colunas"][col]
            self.assertEqual(meta["tipo"], "VARCHAR2(50 CHAR)")
            self.assertTrue(meta["not_null"], col)
        for ck_key, col in (("grp", "script_group"), ("cat", "category"), ("stg", "stage")):
            self.assertIn(ck_key, scr["cks"])
            self.assertEqual(scr["cks"][ck_key]["expr"], "LENGTH(TRIM(%s)) > 0" % col)


if __name__ == "__main__":
    unittest.main()
