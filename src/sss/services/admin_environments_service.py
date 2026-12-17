# -*- coding: utf-8 -*-
"""Cadastro de ambientes (README §4.1, §4.3.D MANAGE_ENVIRONMENTS, §10 tabela 1).

Segue docs/ADMIN_CRUD_PATTERN.md. Recebe ctx e ip como parametros; o servico padrao do
processo web le a configuracao do app_context (_service). Nao importa gluon.
"""
import re
import threading

from sss.services import admin_crud
from sss.config import log_paths
from sss.config import sss_config
from sss.ui import ui_helpers
from sss.services.admin_crud import GENERAL_FIELD
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation

FEATURE = "MANAGE_ENVIRONMENTS"
EDITABLE_FIELDS = ("description", "connection", "environment_user", "is_production", "active")
VERSION_FIELDS = EDITABLE_FIELDS + ("updated_at",)
INSERT_FIELDS = ("name", "description", "connection", "environment_user", "is_production")
DESCRIPTION_MAX_LENGTH = 100
CONNECTION_MAX_LENGTH = 250
ENVIRONMENT_USER_MAX_LENGTH = 128
ENVIRONMENT_PASSWORD_MIN_LENGTH = 4
ENVIRONMENT_PASSWORD_MAX_BYTES = sss_config.ENVIRONMENT_PASSWORD_MAX_BYTES
_SCRIPTS_PAGE = 500
_COUNT_PAGE_SIZE = 1  # so o total interessa

_RE_ID = re.compile(r"[0-9]{1,10}")
_RE_NAME = re.compile(r"[A-Z0-9_]{1,30}")
# Easy Connect host[:porta]/servico: sem a porta, o Oracle usa a 1521 (CR-018, DSN do seed).
_RE_EASY_CONNECT = re.compile(r"[A-Za-z0-9._-]+(?::[0-9]{1,5})?/[A-Za-z0-9._-]+")
_RE_TNS_ALIAS = re.compile(r"[A-Za-z0-9._-]{1,128}")
_RE_NAME_FILTER = re.compile(r"[A-Za-z0-9_]{1,30}")

MSG_NAME_REQUIRED = u"Informe o nome do ambiente."
MSG_NAME_INVALID = u"Use de 1 a 30 caracteres: letras maiúsculas, dígitos e _ (ex.: PRODUCAO)."
MSG_NAME_DUPLICATE = u"Já existe um ambiente com este nome."
MSG_NAME_RESERVED = u"O nome INTERNAL é reservado aos logs da aplicação. Escolha outro nome."
MSG_CONNECTION_CREDENTIAL = u"Informe apenas o DSN, sem usuário e senha."
MSG_CONNECTION_INVALID = (u"Informe um DSN no formato host[:porta]/serviço (ex.: db01.local:1521/svc ou db01.local/svc) "
                        u"ou um alias TNS.")
MSG_CONNECTION_LENGTH = u"O DSN deve ter no máximo %d caracteres." % CONNECTION_MAX_LENGTH
MSG_DESCRIPTION_LENGTH = u"A descrição deve ter no máximo %d caracteres." % DESCRIPTION_MAX_LENGTH
MSG_ENVIRONMENT_USER_LENGTH = u"O usuário do ambiente deve ter no máximo %d caracteres." % ENVIRONMENT_USER_MAX_LENGTH
MSG_ENVIRONMENT_PASSWORD_REQUIRED = u"Informe uma senha com pelo menos 4 caracteres para salvar o usuário."
MSG_ENVIRONMENT_PASSWORD_LENGTH = u"A senha do ambiente deve ter de 4 a %d bytes UTF-8." % ENVIRONMENT_PASSWORD_MAX_BYTES
MSG_ENVIRONMENT_PASSWORD_INVALID = u"A senha contém caracteres não permitidos ou não pôde ser cifrada."
MSG_ENVIRONMENT_MASTER_KEY = u"A chave mestra do servidor não está configurada; avise o administrador."
MSG_ENVIRONMENT_CREDENTIAL_PAIR = u"Informe o usuário e a senha juntos, ou deixe os dois vazios."
MSG_ENVIRONMENT_REMOVE_CONFLICT = u"Para remover a credencial, deixe a senha vazia e use a opção de remoção."
MSG_ENVIRONMENT_PASSWORD_USER_CHANGED = u"Ao trocar o usuário, informe a senha do novo usuário."
DEACTIVATION_WARNING = u"Agendamentos que usam este ambiente serão pausados no próximo ciclo."

_FIELD_BY_CONSTRAINT = {
    "uk_tbsss_env_name": ("name", MSG_NAME_DUPLICATE),
    "ck_tbsss_env_name": ("name", MSG_NAME_INVALID),
    "ck_tbsss_env_connection": ("connection", MSG_CONNECTION_CREDENTIAL),
    "ck_tbsss_env_cred": ("environment_password", MSG_ENVIRONMENT_CREDENTIAL_PAIR),
}


def _id(value):
    value = admin_crud.text(value, 11)
    if value is None or not _RE_ID.fullmatch(value) or int(value) < 1:
        return None
    return int(value)


def validate_connection(value):
    """Mensagem de erro do DSN (Easy Connect ou alias TNS, nunca credencial); None se valido ou vazio."""
    if value is None:
        return None
    if "@" in value:
        return MSG_CONNECTION_CREDENTIAL
    if len(value) > CONNECTION_MAX_LENGTH:
        return MSG_CONNECTION_LENGTH
    if _RE_EASY_CONNECT.fullmatch(value) or _RE_TNS_ALIAS.fullmatch(value):
        return None
    return MSG_CONNECTION_INVALID


def normalize_filters(input_value):
    """Filtros da lista vindos de request.vars: name (trecho) e active ('Y' | 'N')."""
    input_value = input_value or {}
    filters = {}
    name = admin_crud.text(input_value.get("name"), 30)
    if name and _RE_NAME_FILTER.fullmatch(name):
        filters["name"] = name
    active = admin_crud.text(input_value.get("active"), 1)
    if active in ("Y", "N"):
        filters["active"] = active
    return filters


class AdminEnvironmentsService(object):
    """Regras do cadastro de ambientes com repositorios e log injetados."""

    def __init__(self, catalog, schedules, log, master_key=None):
        self._catalog = catalog
        self._schedules = schedules
        self._log = log
        self._master_key = master_key

    def _get(self, environment_id):
        aid = _id(environment_id)
        if aid is None:
            raise RepoNotFound("ambiente invalido")
        return self._catalog.environments_get(aid)

    def active_schedules(self, name):
        """Quantidade de agendamentos ativos do ambiente (pausados no proximo desdobro se desativado)."""
        return self._schedules.list(filters={"environment": name, "active": "Y"}, page=1,
                                         size=_COUNT_PAGE_SIZE)["total"]

    def homologated_scripts(self, name):
        """Quantidade de scripts homologados no ambiente (deixam de poder rodar nele se for desativado)."""
        total, page = 0, 1
        while True:
            items = self._catalog.scripts_list(page=page, size=_SCRIPTS_PAGE)["items"]
            total += sum(1 for s in items if name in (s.get("homologated_environments") or ()))
            if len(items) < _SCRIPTS_PAGE:
                return total
            page += 1

    def list(self, ctx, filters, page, size):
        """Pagina de ambientes (ordem nome ASC) com a versao de cada linha."""
        admin_crud.require_feature(ctx, FEATURE)
        return self._catalog.environments_list(filters=filters, page=page, size=size)

    def form(self, ctx, environment_id=None):
        """Dados do formulario: vazio para inclusao; registro, versao e agendamentos ativos na edicao.

        Lanca RepoNotFound para id inexistente ou invalido.
        """
        admin_crud.require_feature(ctx, FEATURE)
        if environment_id in (None, ""):
            return {"id": None, "name": "", "description": "", "connection": "", "is_production": "N",
                    "environment_user": "", "environment_credential_set": False,
                    "remove_environment_credential": "N", "active": "Y", "version": "",
                    "active_schedules": 0, "homologated_scripts": 0, "record": None}
        env = self._get(environment_id)
        safe_env = dict(env)
        safe_env.pop("environment_password_enc", None)
        return {
            "id": env["id"],
            "name": env["name"],
            "description": admin_crud.normalize(env.get("description")) or "",
            "connection": admin_crud.normalize(env.get("connection")) or "",
            "environment_user": admin_crud.normalize(env.get("environment_user")) or "",
            "environment_credential_set": bool(env.get("environment_user")
                                                and env.get("environment_password_enc")),
            "remove_environment_credential": "N",
            "is_production": env.get("is_production") or "N",
            "active": env["active"],
            "version": admin_crud.version(env, VERSION_FIELDS),
            "active_schedules": self.active_schedules(env["name"]),
            "homologated_scripts": self.homologated_scripts(env["name"]),
            "record": ui_helpers.record_info(safe_env, ctx),
        }

    def _credential_values(self, current, data, creating, errors):
        user = admin_crud.free_text(data.get("environment_user"), errors, "environment_user")
        if user is not None and len(user) > ENVIRONMENT_USER_MAX_LENGTH:
            errors["environment_user"] = MSG_ENVIRONMENT_USER_LENGTH
        password = data.get("environment_password")
        if password == "":
            password = None
        if password is not None and not isinstance(password, str):
            errors["environment_password"] = MSG_ENVIRONMENT_PASSWORD_INVALID
            password = None
        if password is not None:
            if len(password) < ENVIRONMENT_PASSWORD_MIN_LENGTH:
                errors["environment_password"] = MSG_ENVIRONMENT_PASSWORD_LENGTH
            elif any(ord(char) < 32 or ord(char) == 127 for char in password):
                errors["environment_password"] = MSG_ENVIRONMENT_PASSWORD_INVALID
            elif len(password.encode("utf-8")) > ENVIRONMENT_PASSWORD_MAX_BYTES:
                errors["environment_password"] = MSG_ENVIRONMENT_PASSWORD_LENGTH

        remove = admin_crud.text(data.get("remove_environment_credential"), 1) == "Y"
        if creating and remove:
            errors["environment_password"] = MSG_ENVIRONMENT_REMOVE_CONFLICT
            return None, None, False, None
        if remove:
            if password is not None:
                errors["environment_password"] = MSG_ENVIRONMENT_REMOVE_CONFLICT
                return None, None, False, None
            old_user = current.get("environment_user") if current else None
            old_password = current.get("environment_password_enc") if current else None
            return None, None, bool(old_user or old_password), "removed"

        old_user = current.get("environment_user") if current else None
        old_password = current.get("environment_password_enc") if current else None
        current_set = bool(old_user and old_password)
        new_user = user or (old_user if current_set and not creating else None)
        if password is None:
            if creating and new_user:
                errors["environment_password"] = MSG_ENVIRONMENT_PASSWORD_REQUIRED
            elif new_user and not current_set:
                errors["environment_password"] = MSG_ENVIRONMENT_PASSWORD_REQUIRED
            elif current_set and user and user != old_user:
                errors["environment_password"] = MSG_ENVIRONMENT_PASSWORD_USER_CHANGED
            if errors:
                return None, None, False, None
            password_enc = old_password if current_set else None
        else:
            if not new_user:
                errors["environment_user"] = MSG_ENVIRONMENT_CREDENTIAL_PAIR
                return None, None, False, None
            if errors:
                return None, None, False, None
            if not self._master_key:
                errors["environment_password"] = MSG_ENVIRONMENT_MASTER_KEY
                return None, None, False, None
            try:
                password_enc = sss_config.encrypt_secret(password, self._master_key)
            except sss_config.ConfigError:
                errors["environment_password"] = MSG_ENVIRONMENT_PASSWORD_INVALID
                return None, None, False, None

        changed = new_user != old_user or password_enc != old_password
        action = "configured" if not current_set and password_enc else "updated"
        return new_user, password_enc, changed, action if changed else None

    def _validate(self, data, errors):
        description = admin_crud.free_text(data.get("description"), errors, "description")
        if description is not None and len(description) > DESCRIPTION_MAX_LENGTH:
            errors["description"] = MSG_DESCRIPTION_LENGTH
        connection = admin_crud.text(data.get("connection"))
        error_connection = validate_connection(connection)
        if error_connection:
            errors["connection"] = error_connection
        # Caixa de marcar: so "Y" liga; qualquer outro valor (ou ausente) e "N" (CR-017).
        production = "Y" if admin_crud.text(data.get("is_production"), 1) == "Y" else "N"
        return description, connection, production

    def _violation(self, ctx, exc, errors):
        field, message = _FIELD_BY_CONSTRAINT.get(exc.constraint, (GENERAL_FIELD, admin_crud.MSG_FAILURE))
        errors[field] = message
        self._log.warning("cadastro de ambiente rejeitado pelo repositorio (login=%s constraint=%s)",
                          ctx.get("login"), exc.constraint, extra={"action": "MANAGE_ENVIRONMENTS"})

    def save(self, ctx, ip, environment_id, data):
        """Inclui (environment_id vazio) ou altera um ambiente.

        dados: nome, descricao, conexao, is_production ('Y' marcado) e versao (edicao). Na edicao o nome enviado e ignorado.
        Retorna (id, erros); erros e dict campo -> mensagem (GENERAL_FIELD para conflito/falha).
        Lanca RepoNotFound (edicao de id inexistente) e AccessDenied.
        """
        admin_crud.require_feature(ctx, FEATURE)
        errors = {}
        if environment_id in (None, ""):
            name = admin_crud.identifier(data.get("name"), errors, "name")
            if name is None:
                errors["name"] = MSG_NAME_REQUIRED
            elif "name" in errors:
                pass
            elif not _RE_NAME.fullmatch(name):
                errors["name"] = MSG_NAME_INVALID
            elif log_paths.is_reserved_environment(name):
                # CR-009: a pasta de log 'internal' e dos logs sem ambiente (aplicacao).
                errors["name"] = MSG_NAME_RESERVED
            description, connection, production = self._validate(data, errors)
            environment_user, password_enc, credential_changed, credential_action = self._credential_values(
                None, data, True, errors)
            if errors:
                return None, errors
            new = {"name": name, "description": description, "connection": connection,
                   "environment_user": environment_user, "environment_password_enc": password_enc,
                   "is_production": production, "active": "Y"}
            detail = admin_crud.insert_detail(new, INSERT_FIELDS)
            if credential_action:
                detail = (detail + "; " if detail else "") + "environment_credential: configured"
            audit = admin_crud.audit_entry(ctx, ip, "CREATE", detail)
            try:
                created = self._catalog.environments_insert(new, audit=audit)
            except RepoViolation as exc:
                self._violation(ctx, exc, errors)
                return None, errors
            self._log.info("ambiente incluido (login=%s environment=%s)", ctx.get("login"), created["name"],
                           extra={"action": "CREATE"})
            return created["id"], {}

        current = self._get(environment_id)
        description, connection, production = self._validate(data, errors)
        environment_user, password_enc, credential_changed, credential_action = self._credential_values(
            current, data, False, errors)
        if errors:
            return current["id"], errors
        if admin_crud.text(data.get("version"), 64) != admin_crud.version(current, VERSION_FIELDS):
            errors[GENERAL_FIELD] = admin_crud.MSG_CONFLICT
            return current["id"], errors
        after = dict(current, description=description, connection=connection, environment_user=environment_user,
                     is_production=production)
        detail = admin_crud.changes_detail(current, after, EDITABLE_FIELDS)
        if credential_changed:
            marker = "removed" if credential_action == "removed" else credential_action
            detail = (detail + "; " if detail else "") + "environment_credential: " + marker
        if detail is None:
            return current["id"], {}
        try:
            self._catalog.environments_update(
                current["id"], {"description": description, "connection": connection,
                                "environment_user": environment_user,
                                "environment_password_enc": password_enc,
                                "is_production": production},
                expected=admin_crud.expected(current, VERSION_FIELDS),
                audit=admin_crud.audit_entry(ctx, ip, "UPDATE", detail))
        except RepoConflict:
            errors[GENERAL_FIELD] = admin_crud.MSG_CONFLICT
            return current["id"], errors
        except RepoViolation as exc:
            self._violation(ctx, exc, errors)
            return current["id"], errors
        self._log.info("ambiente alterado (login=%s environment=%s)", ctx.get("login"), current["name"],
                       extra={"action": "UPDATE"})
        return current["id"], {}

    def toggle_active(self, ctx, ip, environment_id, version):
        """Desativa ou reativa o ambiente; retorna o registro alterado.

        Desativar audita DEACTIVATE com a quantidade de agendamentos ativos afetados;
        reativar audita UPDATE. Lanca RepoConflict (versao divergente),
        RepoNotFound e AccessDenied.
        """
        admin_crud.require_feature(ctx, FEATURE)
        current = self._get(environment_id)
        if admin_crud.text(version, 64) != admin_crud.version(current, VERSION_FIELDS):
            raise RepoConflict("versao divergente")
        new_active = "N" if current["active"] == "Y" else "Y"
        detail = admin_crud.changes_detail(current, dict(current, active=new_active), ("active",))
        action = "DEACTIVATE" if new_active == "N" else "UPDATE"
        if new_active == "N":
            detail = u"%s; agendamentos ativos afetados: %d; scripts homologados afetados: %d" % (
                detail, self.active_schedules(current["name"]), self.homologated_scripts(current["name"]))
        changed = self._catalog.environments_update(
            current["id"], {"active": new_active}, expected=admin_crud.expected(current, VERSION_FIELDS),
            audit=admin_crud.audit_entry(ctx, ip, action, detail))
        self._log.info("ambiente %s (login=%s environment=%s)", "desativado" if new_active == "N" else "reativado",
                       ctx.get("login"), current["name"], extra={"action": action})
        return changed


_default = None
_default_lock = threading.Lock()


def _service():
    global _default
    with _default_lock:
        if _default is None:
            from sss.config import app_context
            from sss.persistence import repo_factory
            from sss.config import sss_logging
            master_key = sss_config.get_secrets("sss_web").crypto_master_key
            factory = repo_factory
            _default = AdminEnvironmentsService(
                catalog=factory.get("catalog"),
                schedules=factory.get("schedules"),
                log=sss_logging.get_logger("sss_web", app_context.require_config()),
                master_key=master_key,
            )
        return _default


def list_page(ctx, filters, page, size):
    """Pagina de ambientes (servico padrao)."""
    return _service().list(ctx, filters, page, size)


def form(ctx, environment_id=None):
    """Dados do formulario de ambiente (servico padrao)."""
    return _service().form(ctx, environment_id)


def save(ctx, ip, environment_id, data):
    """Inclusao ou alteracao de ambiente (servico padrao)."""
    return _service().save(ctx, ip, environment_id, data)


def toggle_active(ctx, ip, environment_id, version):
    """Desativacao/reativacao de ambiente (servico padrao)."""
    return _service().toggle_active(ctx, ip, environment_id, version)
