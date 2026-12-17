# -*- coding: utf-8 -*-
"""Gera SQL idempotente das credenciais dos ambientes padrao, so com tokens enc1:."""
import argparse
import os
import sys
import tempfile
from typing import Any, List, Optional, cast

from sss.config import sss_config
from sss.core import sql_ident
from sss.persistence import ddl_builder

OFFICIAL_PREFIXES = (sql_ident.PREFIX_DEV, sql_ident.PREFIX_PROD)


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def build_environment_seed_sql(owner: str, prefix: str, secrets_value: Any) -> str:
    """Retorna SQL de UPDATE seguro para os cinco ambientes do seed; nao inclui senha ou chave."""
    sql_ident.validate_owner(owner)  # type: ignore[no-untyped-call]
    sql_ident.validate_prefix(prefix)  # type: ignore[no-untyped-call]
    sql_ident.validate_registry(prefix)  # type: ignore[no-untyped-call]
    if prefix not in OFFICIAL_PREFIXES:
        raise ValueError("Prefixo invalido: use tbsdev_ ou tbsprd_.")
    master_key = getattr(secrets_value, "crypto_master_key", None)
    if not master_key:
        raise ValueError("[crypto] master_key ausente em secrets.cfg; nenhum SQL foi gravado.")

    credentials = []
    missing = []
    for name, _description, _connection, _production in ddl_builder.DEFAULT_ENVIRONMENTS:
        credential = secrets_value.get_environment(name)
        if credential is None:
            missing.append(name)
            continue
        if not credential.user or len(credential.user) > 128:
            raise ValueError("Usuario de ambiente invalido para %s." % name)
        password_bytes = credential.password.encode("utf-8")
        if len(credential.password) < 4 or len(password_bytes) > 2930:
            raise ValueError("Senha de ambiente fora do limite seguro para %s." % name)
        token = sss_config.encrypt_secret(  # type: ignore[no-untyped-call]
            credential.password, master_key)
        credentials.append((name, credential.user, credential.password, token))
    if missing:
        raise ValueError("Credenciais ausentes em secrets.cfg para: %s." % ", ".join(missing))

    table_name = sql_ident.table(owner, prefix, "environments")  # type: ignore[no-untyped-call]
    lines = [
        "-- Credenciais padrao dos ambientes; tokens enc1: cifrados fora do repositorio.",
        "-- Requer a mesma [crypto] master_key em todos os nos que usarao estes tokens.",
        "WHENEVER SQLERROR EXIT SQL.SQLCODE ROLLBACK;",
        "SET DEFINE OFF;",
        "",
    ]
    for name, user, password, token in credentials:
        if password in user:
            raise ValueError("SQL conteria senha em claro no usuario do ambiente %s." % name)
        name_sql = _literal(name)
        user_sql = _literal(user)
        token_sql = _literal(token)
        lines.extend([
            "DECLARE",
            "    environment_count NUMBER;",
            "BEGIN",
            "    SELECT COUNT(*) INTO environment_count "
            "FROM %s WHERE name = %s;" % (table_name, name_sql),
            "    IF environment_count <> 1 THEN",
            "        RAISE_APPLICATION_ERROR(-20001, 'Ambiente padrao ausente ou duplicado: %s');"
            % name,
            "    END IF;",
            ("    UPDATE %s SET environment_user = %s, environment_password_enc = %s, "
             "updated_at = SYSDATE, updated_by = 'SYSTEM:seed' "
             "WHERE name = %s AND (environment_user IS NULL OR environment_user <> %s "
             "OR environment_password_enc IS NULL OR environment_password_enc <> %s);" %
             (table_name, user_sql, token_sql, name_sql, user_sql, token_sql)),
            "END;",
            "/",
            "",
        ])
    lines.extend(["COMMIT;", "PROMPT Credenciais padrao dos ambientes aplicadas.", ""])
    script = cast(str, ddl_builder.ascii_sql("\n".join(lines)))  # type: ignore[no-untyped-call]
    for _name, _user, password, _token in credentials:
        if password in script:
            raise ValueError("SQL gerado conteria senha em claro; nenhum arquivo foi gravado.")
    return script


def _write_atomic(path: str, text: str) -> None:
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, 0o755, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".environment_seed_", dir=directory)
    try:
        with os.fdopen(descriptor, "w", encoding="ascii") as output:
            output.write(text)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main(argv: Optional[List[str]] = None) -> int:
    """Carrega secrets.cfg local e grava SQL contendo apenas usuarios e tokens enc1:."""
    parser = argparse.ArgumentParser(description="Gera SQL de credenciais padrao dos ambientes")
    parser.add_argument("--secrets-file", required=True,
                        help="secrets.cfg local; nunca e copiado para o SQL")
    parser.add_argument("--owner", default="OPENRISOW", help="Owner Oracle do esquema")
    parser.add_argument("--prefix", choices=OFFICIAL_PREFIXES, required=True,
                        help="tbsdev_ ou tbsprd_")
    parser.add_argument("--out-file", default=None,
                        help="Arquivo SQL destino (padrao: docs/sql)")
    args = parser.parse_args(argv)
    destination = args.out_file or os.path.join(
        "docs", "sql", "03_seed_environment_credentials_%s_%s.sql" %
        (args.owner.lower(), args.prefix))
    try:
        secrets_value = sss_config.load_secrets(  # type: ignore[no-untyped-call]
            args.secrets_file, role="agent")
        script = build_environment_seed_sql(args.owner, args.prefix, secrets_value)
        _write_atomic(destination, script)
    except (OSError, ValueError, sss_config.ConfigError) as exc:
        print("SQL de credenciais nao gerado: %s" % exc, file=sys.stderr)
        return 2
    print("SQL de credenciais gerado: %s (somente tokens enc1:)" % destination)
    return 0


if __name__ == "__main__":
    sys.exit(main())
