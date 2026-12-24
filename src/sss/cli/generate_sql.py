# -*- coding: utf-8 -*-
"""Gerador de scripts SQL de implantacao e rollback para o SSS no Oracle 11gR2+.

Gera scripts .sql autocontidos prontos para execucao direta por DBAs via SQL*Plus ou
SQL Developer em ambientes de homologacao e producao, sem depender de execucao Python
no servidor de banco de dados.

Produz (CR-024: owner e prefixo no nome, ex.: 01_deploy_sss_openrisow_tbsdev.sql):
  - 01_deploy_sss_<owner>_<prefixo>.sql      : DDL, DML Seed (ambientes, controle, perfil admin), Estatisticas
  - 02_rollback_sss_<owner>_<prefixo>.sql    : Desinstalacao total e limpa (Drop triggers, tabelas, sequences)
  - 03_grants_sss_<owner>_<prefixo>.sql      : Privilegios minimos por papel (web e agente; CR-032: sem monitor) [opcional]
  - 99_validate_deploy_<owner>_<prefixo>.sql : Conferencia do esquema implantado

Prefixo: so os oficiais, tbsdev_ (DEV) e tbsprd_ (PROD). Precedencia: --prefix, depois o do config
(--name/--config, que ja e o fixo do ambiente), depois o do ambiente (SSS_ENV, senao
SSS_INSTALL_TYPE, senao a pasta <TIPO>; sss_config.table_prefix()). Outro valor em --prefix sai
com codigo 2, sem gravar nada.
"""
import argparse
import os
import sys

from sss.persistence import ddl_builder
from sss.core import sql_ident
from sss.config import sss_config

# Prefixos aceitos em --prefix: so os oficiais, fixos por ambiente.
OFFICIAL_PREFIXES = (sql_ident.PREFIX_DEV, sql_ident.PREFIX_PROD)


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]

    parser = argparse.ArgumentParser(
        description="Gera scripts SQL (.sql) de implantacao e rollback Oracle para o SSS",
        add_help=True,
    )
    parser.add_argument("--config", dest="config", default=None, help="Caminho do config.ini (opcional)")
    parser.add_argument("--name", dest="name", default=None,
                        help="processo: instance/<nome>/config.ini (opcional; CR-029)")
    parser.add_argument("--owner", dest="owner", default=None, help="Owner do esquema Oracle (ex: OPENRISOW)")
    parser.add_argument("--prefix", dest="prefixo", default=None,
                        help="Prefixo das tabelas: %s (DEV) ou %s (PROD); padrao: o do config ou o do "
                             "ambiente (SSS_ENV, SSS_INSTALL_TYPE ou a pasta <TIPO>)"
                             % (sql_ident.PREFIX_DEV, sql_ident.PREFIX_PROD))
    parser.add_argument("--out-dir", dest="out_dir", default="docs/sql", help="Diretorio de destino dos arquivos .sql")
    parser.add_argument("--grants-to", dest="grants_para", default=None,
                        help="web=u1,agent=u2 (padrao: contas do config.ini; nunca PUBLIC)")
    parser.add_argument("--admin-login", dest="admin_login", default=None, help="Login do administrador inicial no seed")
    parser.add_argument("--admin-name", dest="admin_nome", default=None, help="Nome do administrador inicial")
    parser.add_argument("--admin-password-hash", dest="admin_senha_hash", default=None, help="Hash PBKDF2 da senha admin")
    parser.add_argument(
        "--stdout",
        dest="stdout",
        choices=[
            "deploy", "rollback", "validate", "grants",
            "add_exec_groups", "add_view_tech_docs", "add_script_input_access",
        ],
        default=None,
        help="Imprime no stdout",
    )

    args = parser.parse_args(argv)
    try:
        ddl_builder.seed_users(args.admin_login, args.admin_nome)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    # 1. Carrega configuracoes de owner e prefixo
    owner = args.owner
    prefix = args.prefixo
    if prefix is not None and prefix not in OFFICIAL_PREFIXES:
        print("Prefixo invalido em --prefix: use %s (DEV) ou %s (PROD); nada foi gravado"
              % (sql_ident.PREFIX_DEV, sql_ident.PREFIX_PROD), file=sys.stderr)
        return 2

    cfg = None
    # O config tambem fornece as contas dos papeis quando --grants-to nao e informado (README §11.1).
    # CR-029: sem config padrao; sem --config nem --name, owner e prefixo vem das opcoes ou dos padroes.
    if args.config or args.name:
        try:
            path_cfg = sss_config.config_path(args.config, args.name)
        except sss_config.ConfigError as exc:
            print("Configuracao invalida: %s" % exc, file=sys.stderr)
            return 2
        if not os.path.isfile(path_cfg):
            print("Configuracao invalida: arquivo nao encontrado: %s" % path_cfg, file=sys.stderr)
            return 2
        if path_cfg:
            try:
                cfg = sss_config.load(path_cfg)
                if hasattr(cfg, "oracle"):
                    if not owner:
                        owner = getattr(cfg.oracle, "owner", "OPENRISOW")
                    if not prefix:
                        prefix = getattr(cfg.oracle, "table_prefix", None)
            except Exception as exc:
                # Batimento A4: config invalido nao gera SQL com os padroes (codigo 2, README §12.1)
                print("Configuracao invalida: %s" % exc, file=sys.stderr)
                return 2

    owner = owner or "OPENRISOW"
    prefix = prefix or sss_config.table_prefix()

    try:
        sql_ident.validate_owner(owner)
        sql_ident.validate_prefix(prefix)
        sql_ident.validate_registry(prefix)
    except Exception as exc:
        print("Erro de validacao em identificadores Oracle: %s" % exc, file=sys.stderr)
        return 2

    roles_grants = {}
    if args.grants_para:
        for p in args.grants_para.split(","):
            p = p.strip()
            if not p:
                continue
            if "=" not in p:
                print("Formato invalido em --grants-to: use papel=usuario", file=sys.stderr)
                return 2
            role, usr = p.split("=", 1)
            roles_grants[role.strip().lower()] = usr.strip()
    elif cfg is not None:
        # web e agente usam [oracle] user (cada no le o seu config.ini). CR-030: sem o papel purge; CR-032 (D8):
        # sem o monitor.
        usr_app = getattr(getattr(cfg, "oracle", None), "user", None)
        roles_grants = {"web": usr_app, "agent": usr_app}
    try:
        ddl_builder.build_grants_by_role(owner, prefix, roles_grants)
    except ValueError as exc:
        print("Erro nos GRANTs por papel: %s" % exc, file=sys.stderr)
        return 2

    # 2. Geracao dos scripts
    script_deploy = ddl_builder.build_full_deploy_script(
        owner=owner,
        prefix=prefix,
        admin_login=args.admin_login,
        admin_name=args.admin_nome,
        admin_password_hash=args.admin_senha_hash,
        user_roles=roles_grants,
    )

    script_rollback = ddl_builder.build_rollback_script(
        owner=owner,
        prefix=prefix,
    )

    script_validate = ddl_builder.build_validation_script(owner=owner, prefix=prefix)
    # CR-042 (D-G1): script aditivo dos grupos de execucao para os bancos v1 de 20 tabelas.
    script_add_groups = ddl_builder.build_exec_groups_add_script(owner, prefix, user_roles=roles_grants)
    # CR-043 (D-M1): script aditivo da funcionalidade VIEW_TECH_DOCS para os bancos ja criados.
    script_add_docs = ddl_builder.build_view_tech_docs_add_script(owner, prefix)
    # Script aditivo da funcionalidade SCRIPT_INPUT_ACCESS para os bancos v1 ja criados.
    script_add_inputs = ddl_builder.build_script_input_access_add_script(owner, prefix)

    script_grants = ""
    if args.grants_para:
        grants = ddl_builder.build_grants_by_role(owner, prefix, roles_grants)
        script_grants = "\n".join([
            "-- ==============================================================================",
            "-- Script Scheduling Service (SSS) - Grants por Papel Oracle 11gR2+",
            "-- Owner: {}".format(owner),
            "-- Prefixo: {}".format(prefix),
            "-- ==============================================================================",
            "SET DEFINE OFF;",
            "",
        ] + grants + ["", "PROMPT Grants aplicados com sucesso.", ""])

    # Decisao 16 A: so ASCII (literais com acento em UNISTR), para o sqlplus gravar o mesmo texto com qualquer
    # NLS_LANG do cliente e qualquer conjunto de caracteres do banco.
    (script_deploy, script_rollback, script_validate, script_grants, script_add_groups,
     script_add_docs, script_add_inputs) = (
        ddl_builder.ascii_sql(s)
        for s in (script_deploy, script_rollback, script_validate, script_grants, script_add_groups,
                  script_add_docs, script_add_inputs))

    # 3. Saida stdout se solicitada
    if args.stdout == "deploy":
        print(script_deploy)
        return 0
    elif args.stdout == "rollback":
        print(script_rollback)
        return 0
    elif args.stdout == "validate":
        print(script_validate)
        return 0
    elif args.stdout == "grants":
        print(script_grants)
        return 0
    elif args.stdout == "add_exec_groups":
        print(script_add_groups)
        return 0
    elif args.stdout == "add_view_tech_docs":
        print(script_add_docs)
        return 0
    elif args.stdout == "add_script_input_access":
        print(script_add_inputs)
        return 0

    # 4. Gravacao dos arquivos
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)

    def _file(kind):
        return os.path.join(out_dir, ddl_builder.sql_file_name(kind, owner, prefix))

    file_deploy = _file("deploy")
    file_rollback = _file("rollback")
    file_validate = _file("validate")
    file_add_groups = _file("add_exec_groups")
    file_add_docs = _file("add_view_tech_docs")
    file_add_inputs = _file("add_script_input_access")

    with open(file_deploy, "w", encoding="utf-8") as f:
        f.write(script_deploy)

    with open(file_rollback, "w", encoding="utf-8") as f:
        f.write(script_rollback)

    with open(file_validate, "w", encoding="utf-8") as f:
        f.write(script_validate)

    with open(file_add_groups, "w", encoding="utf-8") as f:
        f.write(script_add_groups)

    with open(file_add_docs, "w", encoding="utf-8") as f:
        f.write(script_add_docs)

    with open(file_add_inputs, "w", encoding="utf-8") as f:
        f.write(script_add_inputs)

    print("Scripts SQL gerados com sucesso:")
    print("  - Implantacao : {}".format(file_deploy))
    print("  - Rollback    : {}".format(file_rollback))
    print("  - Validacao   : {}".format(file_validate))
    print("  - Aditivo     : {}".format(file_add_groups))
    print("  - Aditivo     : {}".format(file_add_docs))
    print("  - Aditivo     : {}".format(file_add_inputs))

    if script_grants:
        file_grants = _file("grants")
        with open(file_grants, "w", encoding="utf-8") as f:
            f.write(script_grants)
        print("  - Grants      : {}".format(file_grants))

    return 0


if __name__ == "__main__":
    sys.exit(main())
