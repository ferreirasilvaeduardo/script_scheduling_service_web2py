# -*- coding: utf-8 -*-
"""Cadastro de grupos de execução (CR-042 G3).

README §4.4; docs/architecture/CR-042-exec-groups.md §8.1.

Segue docs/ADMIN_CRUD_PATTERN.md: não importa o framework web, recebe ctx e ip por parâmetro e o
serviço padrão do processo web é criado sob demanda (_service).

* MANAGE_EXEC_GROUPS cobre só o cadastro (D-G4): quem cadastra não precisa de can_execute nos
  passos; o disparo confere EXEC_SCRIPT e can_execute em todos eles (G5).
* Um passo por vez (D-G11): save grava o cabeçalho do grupo (nome e descrição) e save_step grava
  um passo, novo ou existente. Toda gravação usa a versão do grupo inteiro, que cobre os passos.
* Respostas fixas no formato do params_json dos agendamentos (README §7.6), compiladas no cadastro
  para recusar o que falharia no disparo. Resposta sigilosa nunca vai ao HTML, à versão, ao log
  nem à auditoria; na edição do passo, sigilosa deixada vazia mantém o valor salvo.
* Grupo com execução em andamento pode ser editado e desativado, com aviso (D-G8).
"""
import collections
import json
import re
import threading
from typing import Any, Dict, cast

from sss.core import params_compiler
from sss.persistence.contracts import repo_exec_groups as contract
from sss.persistence.repo_errors import RepoConflict, RepoNotFound, RepoViolation
from sss.services import admin_crud
from sss.services.admin_crud import GENERAL_FIELD, OperationDenied
from sss.ui import ui_helpers

_crud = cast(Any, admin_crud)
_compiler = cast(Any, params_compiler)
_ui = cast(Any, ui_helpers)
_not_found = cast(Any, RepoNotFound)
_conflict = cast(Any, RepoConflict)
_denied = cast(Any, OperationDenied)
FEATURE = "MANAGE_EXEC_GROUPS"
NAME_MAX_LENGTH = contract.NAME_MAX
DESCRIPTION_MAX_LENGTH = contract.DESCRIPTION_MAX
STEP_MAX = contract.STEP_MAX
MASK = u"******"
_SCRIPTS_PAGE = 500
_ENVIRONMENTS_PAGE = 500
_RE_ID = re.compile(r"[0-9]{1,10}")
_RE_ENVIRONMENT = re.compile(r"[A-Z0-9_]{1,30}")
_ARROW = u" -> "  # ASCII: o banco pode não ser AL32UTF8 (README §4.4, decisão D-H2a)

ON_FAILURE_LABELS = collections.OrderedDict((
    ("STOP", u"Parar o grupo"),
    ("CONTINUE", u"Continuar com o próximo passo"),
))
DIRECTIONS = ("up", "down")

MSG_NAME_REQUIRED = u"Informe o nome do grupo."
MSG_NAME_LENGTH = u"O nome deve ter no máximo %d caracteres." % NAME_MAX_LENGTH
MSG_NAME_DUPLICATE = u"Já existe um grupo com este nome."
MSG_DESCRIPTION_LENGTH = u"A descrição deve ter no máximo %d caracteres." % DESCRIPTION_MAX_LENGTH
MSG_SCRIPT = u"Selecione um script ativo."
MSG_ENVIRONMENT = u"Selecione um ambiente ativo e homologado para o script."
MSG_ON_FAILURE = u"Selecione o que fazer se o passo falhar: parar o grupo ou continuar."
MSG_STEP_LIMIT = u"O grupo pode ter no máximo %d passos." % STEP_MAX
MSG_MOVE_LIMIT = u"Este passo já está na ponta da lista."
RUNNING_WARNING = (u"Este grupo tem uma execução em andamento (#%d). "
                   u"A mudança vale para a próxima execução.")

VERSION_FIELDS = ("name", "description", "active")
HEADER_FIELDS = ("name", "description")
STEP_AUDIT_FIELDS = ("script", "environment", "on_failure", "params")


def _id(value: Any) -> Any:
    if isinstance(value, int) and not isinstance(value, bool):
        return value if value > 0 else None
    value = _crud.text(value, 11)
    if value is None or not _RE_ID.fullmatch(value) or int(value) < 1:
        return None
    return int(value)


def _last(value: Any) -> Any:
    # Campo repetido no POST (hidden + checkbox): vale o último enviado.
    if isinstance(value, (list, tuple)):
        return value[-1] if value else None
    return value


def _empty(value: Any) -> Any:
    return value is None or (isinstance(value, str) and value.strip() == "")


def parameters(step: Any) -> Any:
    """Respostas fixas do passo como dict {código: valor}; JSON inválido vira {}."""
    try:
        obj = json.loads((step or {}).get("params_json") or "{}")
    except ValueError:
        return {}
    return obj if isinstance(obj, dict) else {}


def _serialize(resolved: Any) -> Any:
    """JSON {código: valor} com sort_keys; CHECKBOX vira 'true'/'false' (como nos agendamentos)."""
    obj = {}
    for code, value in resolved.items():
        if value is None:
            continue
        if isinstance(value, bool):
            value = "true" if value else "false"
        obj[code] = value
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _masked_params(step: Any, sensitive: Any) -> Any:
    """params_json com as respostas sigilosas trocadas pelo marcador (entra na versão)."""
    answers = parameters(step)
    for code in sensitive:
        if code in answers:
            answers[code] = _crud.sensitive_marker(answers[code])
    return json.dumps(answers, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def params_text(step: Any, sensitive: Any, compare_with: Any = None) -> Any:
    """Texto 'código=valor' ordenado, sigilosas mascaradas (tela e auditoria, README §4.4)."""
    params = parameters(step)
    previous = parameters(compare_with) if compare_with is not None else None
    parts = []
    for code in sorted(params):
        value = params[code]
        if code in sensitive:
            changed = previous is not None and previous.get(code) != value
            value = MASK + (u" (alterado)" if changed else u"")
        parts.append(u"%s=%s" % (code, value))
    return u", ".join(parts)


def normalize_filters(input_value: Any) -> Any:
    """Filtros da lista vindos do pedido: name (trecho) e active ('Y' | 'N')."""
    input_value = input_value or {}
    filters = {}
    name = _crud.text(input_value.get("name"))
    if name and len(name) <= NAME_MAX_LENGTH and not re.search(u"[\x00-\x1f\x7f]", name):
        filters["name"] = name
    active = _crud.text(input_value.get("active"))
    if active in ("Y", "N"):
        filters["active"] = active
    return filters


class AdminExecGroupsService(object):
    """Cadastro de grupos com repositórios, serviço de disparo, relógio e log injetados."""

    def __init__(self, exec_groups: Any, group_runs: Any, catalog: Any, trigger_service: Any,
                 clock: Any, log: Any) -> None:
        self._groups = exec_groups
        self._runs = group_runs
        self._catalog = catalog
        self._trigger_service = trigger_service
        self._clock = clock
        self._log = log

    # ------------------------------------------------------------- apoio

    def _get(self, group_id: Any) -> Any:
        gid = _id(group_id)
        if gid is None:
            raise _not_found("grupo invalido")
        return self._groups.get(gid)

    def _step(self, group: Any, step_order: Any) -> Any:
        order = _id(step_order)
        for step in group.get("steps") or []:
            if order is not None and int(step["step_order"]) == order:
                return step
        raise _not_found("passo invalido")

    def _sensitive_codes(self, script_id: Any, cache: Any = None) -> Any:
        # Todos os vínculos, ativos ou não: params_json pode guardar resposta de vínculo
        # já desativado.
        if cache is not None and script_id in cache:
            return cache[script_id]
        codes = frozenset(v["code"] for v in self._catalog.script_params_get(script_id)
                          if v.get("sensitive") == "Y")
        if cache is not None:
            cache[script_id] = codes
        return codes

    def _script_name(self, script_id: Any, cache: Any = None) -> Any:
        if cache is not None and script_id in cache:
            return cache[script_id]
        try:
            name = self._catalog.scripts_get(script_id)["name"]
        except RepoNotFound:
            name = u"#%s" % script_id
        if cache is not None:
            cache[script_id] = name
        return name

    def version(self, group: Any, cache: Any = None) -> Any:
        """sha256 dos campos do grupo e da lista de passos, com as sigilosas pelo marcador."""
        cache = {} if cache is None else cache
        steps = [[int(s["step_order"]), int(s["script_id"]), s["environment"], s["on_failure"],
                  _masked_params(s, self._sensitive_codes(s["script_id"], cache))]
                 for s in group.get("steps") or []]
        state = [[c, _crud.normalize(group.get(c))] for c in VERSION_FIELDS]
        state.append(["steps", steps])
        return _crud.state_hash(state)

    def _expected(self, group: Any) -> Any:
        expected = _crud.expected(group, VERSION_FIELDS)
        expected["steps"] = list(group.get("steps") or [])
        return expected

    def _check_version(self, group: Any, version: Any) -> Any:
        return _crud.text(version, 64) == self.version(group)

    def running_warning(self, group_id: Any) -> Any:
        """Aviso da D-G8 quando o grupo tem execução RUNNING; None se não tem."""
        run_id = self._runs.running_for_group(group_id)
        return RUNNING_WARNING % run_id if run_id is not None else None

    def _active_script(self, script_id: Any) -> Any:
        sid = _id(script_id)
        if sid is None:
            return None
        try:
            script = self._catalog.scripts_get(sid)
        except RepoNotFound:
            return None
        return script if script.get("active") == "Y" else None

    def _environments_for(self, script: Any) -> Any:
        """Ambientes ativos e homologados para o script, por nome."""
        homologated = set(self._catalog.homologation_get(script["id"]))
        items = self._catalog.environments_list(page=1, size=_ENVIRONMENTS_PAGE)["items"]
        envs = [e for e in items if e["id"] in homologated and e.get("active") == "Y"]
        envs.sort(key=lambda e: e["name"])
        return envs

    def _environment(self, script: Any, name: Any) -> Any:
        if not isinstance(name, str) or not _RE_ENVIRONMENT.fullmatch(name):
            return None
        for env in self._environments_for(script):
            if env["name"] == name:
                return env
        return None

    def _links(self, script_id: Any) -> Any:
        return [v for v in self._catalog.script_params_get(script_id) if v.get("active") == "Y"]

    def _answers(self, links: Any, answers: Any, previous: Any) -> Any:
        """Respostas dos vínculos ativos; sigilosa vazia mantém o valor salvo do mesmo script."""
        codes = set(v["code"] for v in links)
        if not isinstance(answers, dict):
            answers = {}
        cleaned = dict((k, _last(v)) for k, v in answers.items() if k in codes)
        for v in links:
            code = v["code"]
            if v.get("sensitive") == "Y" and _empty(cleaned.get(code)) and code in previous:
                cleaned[code] = previous[code]
        return cleaned

    def _step_view(self, step: Any, names: Any, sensitive_cache: Any) -> Any:
        return {
            "step_order": int(step["step_order"]),
            "script_id": int(step["script_id"]),
            "script_name": self._script_name(step["script_id"], names),
            "environment": step["environment"],
            "on_failure": step["on_failure"],
            "on_failure_label": ON_FAILURE_LABELS.get(step["on_failure"], step["on_failure"]),
            "params_text": params_text(
                step, self._sensitive_codes(step["script_id"], sensitive_cache)),
        }

    def _step_audit(self, step: Any, names: Any, sensitive_cache: Any,
                    compare_with: Any = None) -> Any:
        sensitive = self._sensitive_codes(step["script_id"], sensitive_cache)
        return {
            "script": u"%s (#%s)" % (self._script_name(step["script_id"], names),
                                     step["script_id"]),
            "environment": step["environment"],
            "on_failure": step["on_failure"],
            "params": params_text(step, sensitive, compare_with) or None,
        }

    def _step_label(self, step: Any, names: Any) -> Any:
        return u"script %s, ambiente %s" % (self._script_name(step["script_id"], names),
                                            step["environment"])

    def _write_steps(self, ctx: Any, ip: Any, group: Any, steps: Any, detail: Any) -> Any:
        """Grava a lista de passos pela versão do grupo; RepoConflict e RepoViolation sobem."""
        self._groups.update(group["id"], {"steps": steps}, expected=self._expected(group),
                            audit=_crud.audit_entry(ctx, ip, "UPDATE",
                                                    _crud.free_detail(detail)))

    # ------------------------------------------------------------ consulta

    def list(self, ctx: Any, filters: Any, page: Any, size: Any) -> Any:
        """Página de grupos (nome, passos, situação) com a última execução de cada um."""
        _crud.require_feature(ctx, FEATURE)
        result = self._groups.list(filters=filters, page=page, size=size)
        last = self._runs.last_by_group([g["id"] for g in result["items"]])
        for item in result["items"]:
            item["last_run"] = last.get(item["id"])
        return result

    def form(self, ctx: Any, group_id: Any = None) -> Any:
        """Dados do grupo: vazio na inclusão; cabeçalho, passos, versão e aviso (D-G8) na edição.

        Lança RepoNotFound para id inexistente ou inválido e AccessDenied.
        """
        _crud.require_feature(ctx, FEATURE)
        if group_id in (None, ""):
            return {"id": None, "name": "", "description": "", "active": "Y", "version": "",
                    "steps": [], "warning": None, "record": None}
        group = self._get(group_id)
        names: Dict[Any, Any] = {}
        sensitive: Dict[Any, Any] = {}
        return {
            "id": group["id"],
            "name": group["name"],
            "description": _crud.normalize(group.get("description")) or "",
            "active": group["active"],
            "version": self.version(group, sensitive),
            "steps": [self._step_view(s, names, sensitive) for s in group.get("steps") or []],
            "warning": self.running_warning(group["id"]),
            "record": _ui.record_info(group, ctx),
        }

    def step_form(self, ctx: Any, group_id: Any, step_order: Any = None, script_id: Any = None,
                  environment: Any = None, values: Any = None, errors: Any = None,
                  choose: Any = None) -> Any:
        """Formulário de um passo em etapas (D-G11): script, ambiente e questionário.

        Na edição, sem script ou ambiente escolhidos, valem os do passo, a não ser que choose
        peça a escolha de novo ('script' ou 'environment', botões "Trocar" da tela, G4). Com um
        ambiente só, vai direto ao questionário. Respostas sigilosas salvas nunca são
        devolvidas: o campo vem com 'kept' verdadeiro. Lança RepoNotFound (grupo ou passo),
        AccessDenied e OperationDenied (script inativo, ambiente não homologado).
        """
        _crud.require_feature(ctx, FEATURE)
        group = self._get(group_id)
        current: Any = None
        if step_order not in (None, ""):
            current = self._step(group, step_order)
        data = {"group": {"id": group["id"], "name": group["name"]},
                "step_order": int(current["step_order"]) if current else None,
                "stage": "script", "scripts": [], "script": None, "environments": [],
                "environment": None, "fields": [],
                "on_failure": current["on_failure"] if current else "STOP",
                "on_failure_options": list(ON_FAILURE_LABELS.items()),
                "version": self.version(group), "warning": self.running_warning(group["id"]),
                "errors": errors or {}}
        if choose == "script":
            script_id = None
        elif script_id in (None, "") and current is not None:
            script_id = current["script_id"]
        if script_id in (None, ""):
            data["scripts"] = self.available_scripts()
            return data
        script = self._active_script(script_id)
        if script is None:
            raise _denied(MSG_SCRIPT)
        envs = self._environments_for(script)
        data.update(stage="environment", script={"id": script["id"], "name": script["name"],
                                                 "description": script.get("description") or ""},
                    environments=[{"name": e["name"], "description": e.get("description") or "",
                                   "production": e.get("is_production") == "Y"} for e in envs])
        same_script = current is not None and int(current["script_id"]) == script["id"]
        if environment in (None, "") and same_script and choose != "environment":
            environment = current["environment"]
        if environment in (None, "") and len(envs) == 1:
            environment = envs[0]["name"]
        if environment in (None, ""):
            return data
        env = self._environment(script, environment)
        if env is None:
            raise _denied(MSG_ENVIRONMENT)
        previous = parameters(current) if same_script else {}
        if values is None:
            values = previous
        fields = self._trigger_service.questionnaire_fields(script, values, errors)
        for field in fields:
            field["kept"] = field["sensitive"] and field["code"] in previous
        data.update(stage="questionnaire", environment=env["name"], fields=fields)
        return data

    def available_scripts(self) -> Any:
        """Scripts ativos com pelo menos um ambiente ativo homologado, na ordem do catálogo."""
        active_envs = set(e["name"] for e in self._catalog.environments_list(
            page=1, size=_ENVIRONMENTS_PAGE)["items"] if e.get("active") == "Y")
        result, page = [], 1
        while True:
            items = self._catalog.scripts_list(page=page, size=_SCRIPTS_PAGE)["items"]
            for s in items:
                homologated = set(s.get("homologated_environments") or ())
                if s.get("active") == "Y" and active_envs & homologated:
                    result.append({"id": s["id"], "name": s["name"],
                                   "description": s.get("description") or ""})
            if len(items) < _SCRIPTS_PAGE:
                return result
            page += 1

    # ----------------------------------------------------------- gravação

    def _header(self, data: Any, errors: Any) -> Any:
        name = _crud.free_text(data.get("name"), errors, "name")
        if name is None:
            errors.setdefault("name", MSG_NAME_REQUIRED)
        elif len(name) > NAME_MAX_LENGTH:
            errors["name"] = MSG_NAME_LENGTH
        description = _crud.free_text(data.get("description"), errors, "description")
        if description is not None and len(description) > DESCRIPTION_MAX_LENGTH:
            errors["description"] = MSG_DESCRIPTION_LENGTH
        return name, description

    def _violation(self, ctx: Any, exc: Any, errors: Any, action: Any) -> Any:
        if exc.constraint == contract.UK_NAME:
            errors["name"] = MSG_NAME_DUPLICATE
        else:
            errors[GENERAL_FIELD] = _crud.MSG_FAILURE
        self._log.warning("cadastro de grupo rejeitado pelo repositorio (login=%s constraint=%s)",
                          ctx.get("login"), exc.constraint, extra={"action": action})

    def save(self, ctx: Any, ip: Any, group_id: Any, data: Any) -> Any:
        """Inclui (group_id vazio, sem passos) ou altera o cabeçalho do grupo (nome e descrição).

        Retorna (id, erros por campo; GENERAL_FIELD para conflito ou falha). Lança RepoNotFound
        (edição de id inexistente) e AccessDenied.
        """
        _crud.require_feature(ctx, FEATURE)
        errors: Dict[str, str] = collections.OrderedDict()
        current = self._get(group_id) if group_id not in (None, "") else None
        name, description = self._header(data, errors)
        if errors:
            return (current["id"] if current else None), dict(errors)
        if current is None:
            new = {"name": name, "description": description, "active": "Y", "steps": []}
            detail = _crud.insert_detail(new, HEADER_FIELDS)
            try:
                created = self._groups.insert(
                    new, audit=_crud.audit_entry(ctx, ip, "CREATE", detail))
            except RepoViolation as exc:
                self._violation(ctx, exc, errors, "CREATE")
                return None, dict(errors)
            self._log.info("grupo incluido (login=%s grupo=%s)", ctx.get("login"), created["id"],
                           extra={"action": "CREATE"})
            return created["id"], {}
        if not self._check_version(current, data.get("version")):
            return current["id"], {GENERAL_FIELD: _crud.MSG_CONFLICT}
        after = dict(current, name=name, description=description)
        detail = _crud.changes_detail(current, after, HEADER_FIELDS)
        if detail is None:
            return current["id"], {}
        try:
            self._groups.update(current["id"], {"name": name, "description": description},
                                expected=self._expected(current),
                                audit=_crud.audit_entry(ctx, ip, "UPDATE", detail))
        except RepoConflict:
            return current["id"], {GENERAL_FIELD: _crud.MSG_CONFLICT}
        except RepoViolation as exc:
            self._violation(ctx, exc, errors, "UPDATE")
            return current["id"], dict(errors)
        self._log.info("grupo alterado (login=%s grupo=%s)", ctx.get("login"), current["id"],
                       extra={"action": "UPDATE"})
        return current["id"], {}

    def save_step(self, ctx: Any, ip: Any, group_id: Any, step_order: Any, data: Any) -> Any:
        """Inclui (step_order vazio, no fim) ou altera um passo do grupo (D-G11).

        dados: version, script_id, environment, on_failure ('STOP' | 'CONTINUE') e answers
        ({código: valor}). Retorna (id do grupo, erros por campo). Lança RepoNotFound (grupo ou
        passo) e AccessDenied.
        """
        _crud.require_feature(ctx, FEATURE)
        group = self._get(group_id)
        current: Any = None
        if step_order not in (None, ""):
            current = self._step(group, step_order)
        steps = list(group.get("steps") or [])
        errors: Dict[str, str] = collections.OrderedDict()
        if current is None and len(steps) >= STEP_MAX:
            return group["id"], {GENERAL_FIELD: MSG_STEP_LIMIT}
        script = self._active_script(data.get("script_id"))
        env: Any = None
        if script is None:
            errors["script_id"] = MSG_SCRIPT
        else:
            env = self._environment(script, _crud.text(data.get("environment")))
            if env is None:
                errors["environment"] = MSG_ENVIRONMENT
        on_failure = _crud.text(_last(data.get("on_failure"))) or "STOP"
        if on_failure not in ON_FAILURE_LABELS:
            errors["on_failure"] = MSG_ON_FAILURE
        params_json = None
        if script is not None and env is not None:
            links = self._links(script["id"])
            same_script = current is not None and int(current["script_id"]) == script["id"]
            previous = parameters(current) if same_script else {}
            answers = self._answers(links, data.get("answers"), previous)
            # Compila só para validar: o disparo recompila do params_json guardado (CR-042 §5).
            _snapshot, resolved, errors_param = _compiler.compile_snapshot(
                script, links, answers, self._clock())
            for code, message in errors_param.items():
                errors.setdefault(code, message)
            params_json = _serialize(resolved)
            if not _compiler.validate_json_size(params_json):
                errors.setdefault(GENERAL_FIELD, _compiler.MSG_JSON_TOO_LONG)
        if errors:
            self._log.info("validacao do passo com erros (login=%s grupo=%s passo=%s campos=%s)",
                           ctx.get("login"), group["id"], step_order, ",".join(sorted(errors)),
                           extra={"action": FEATURE})
            return group["id"], dict(errors)
        if not self._check_version(group, data.get("version")):
            return group["id"], {GENERAL_FIELD: _crud.MSG_CONFLICT}

        order = int(current["step_order"]) if current else len(steps) + 1
        new_step = {"step_order": order, "script_id": script["id"], "environment": env["name"],
                    "on_failure": on_failure, "params_json": params_json}
        names: Dict[Any, Any] = {}
        sensitive: Dict[Any, Any] = {}
        if current is None:
            steps.append(new_step)
            detail = u"passo %d: incluido (%s)" % (
                order, _crud.insert_detail(self._step_audit(new_step, names, sensitive),
                                           STEP_AUDIT_FIELDS))
            action_log = "passo incluido"
        else:
            changes = _crud.changes_detail(
                self._step_audit(current, names, sensitive),
                self._step_audit(new_step, names, sensitive, compare_with=current),
                STEP_AUDIT_FIELDS)
            if changes is None:
                return group["id"], {}
            steps[order - 1] = new_step
            detail = u"passo %d: %s" % (order, changes)
            action_log = "passo alterado"
        try:
            self._write_steps(ctx, ip, group, steps, detail)
        except RepoConflict:
            return group["id"], {GENERAL_FIELD: _crud.MSG_CONFLICT}
        except RepoViolation as exc:
            self._violation(ctx, exc, errors, "UPDATE")
            return group["id"], dict(errors)
        self._log.info("%s (login=%s grupo=%s passo=%d)", action_log, ctx.get("login"),
                       group["id"], order, extra={"action": "UPDATE"})
        return group["id"], {}

    def move_step(self, ctx: Any, ip: Any, group_id: Any, step_order: Any, direction: Any,
                  version: Any) -> Any:
        """Troca o passo com o vizinho de cima ('up') ou de baixo ('down') e renumera.

        Lança RepoConflict (versão divergente), RepoNotFound, AccessDenied e OperationDenied
        (passo já na ponta ou direção inválida).
        """
        _crud.require_feature(ctx, FEATURE)
        group = self._get(group_id)
        step = self._step(group, step_order)
        if not self._check_version(group, version):
            raise _conflict("versao divergente")
        steps = list(group["steps"])
        index = int(step["step_order"]) - 1
        target = index - 1 if direction == "up" else index + 1
        if direction not in DIRECTIONS or target < 0 or target >= len(steps):
            raise _denied(MSG_MOVE_LIMIT)
        steps[index], steps[target] = steps[target], steps[index]
        names: Dict[Any, Any] = {}
        detail = u"passo %d movido para %d (%s)" % (index + 1, target + 1,
                                                    self._step_label(step, names))
        self._write_steps(ctx, ip, group, self._renumber(steps), detail)
        self._log.info("passo movido (login=%s grupo=%s passo=%d->%d)", ctx.get("login"),
                       group["id"], index + 1, target + 1, extra={"action": "UPDATE"})
        return self._groups.get(group["id"])

    def remove_step(self, ctx: Any, ip: Any, group_id: Any, step_order: Any, version: Any) -> Any:
        """Remove o passo e renumera os seguintes.

        Lança RepoConflict, RepoNotFound e AccessDenied.
        """
        _crud.require_feature(ctx, FEATURE)
        group = self._get(group_id)
        step = self._step(group, step_order)
        if not self._check_version(group, version):
            raise _conflict("versao divergente")
        order = int(step["step_order"])
        steps = [s for s in group["steps"] if int(s["step_order"]) != order]
        detail = u"passo %d removido (%s)" % (order, self._step_label(step, {}))
        if order <= len(steps):
            detail += u"; passos seguintes renumerados"
        self._write_steps(ctx, ip, group, self._renumber(steps), detail)
        self._log.info("passo removido (login=%s grupo=%s passo=%d)", ctx.get("login"),
                       group["id"], order, extra={"action": "UPDATE"})
        return self._groups.get(group["id"])

    @staticmethod
    def _renumber(steps: Any) -> Any:
        return [dict(s, step_order=i) for i, s in enumerate(steps, 1)]

    def toggle_active(self, ctx: Any, ip: Any, group_id: Any, version: Any) -> Any:
        """Desativa ou reativa o grupo (D-G8: permitido com execução em andamento).

        Retorna {'group': registro alterado, 'warning': aviso da D-G8 ou None}. Audita
        DEACTIVATE ou ACTIVATE. Lança RepoConflict (versão divergente), RepoNotFound e
        AccessDenied.
        """
        _crud.require_feature(ctx, FEATURE)
        group = self._get(group_id)
        if not self._check_version(group, version):
            raise _conflict("versao divergente")
        new_active = "N" if group["active"] == "Y" else "Y"
        action = "DEACTIVATE" if new_active == "N" else "ACTIVATE"
        detail = _crud.changes_detail(group, dict(group, active=new_active), ("active",))
        changed = self._groups.update(group["id"], {"active": new_active},
                                      expected=self._expected(group),
                                      audit=_crud.audit_entry(ctx, ip, action, detail))
        self._log.info("grupo %s (login=%s grupo=%s)",
                       "desativado" if new_active == "N" else "reativado",
                       ctx.get("login"), group["id"], extra={"action": action})
        return {"group": changed, "warning": self.running_warning(group["id"])}


_default: Any = None
_default_lock = threading.Lock()


def _service() -> Any:
    global _default
    with _default_lock:
        if _default is None:
            from sss.config import app_context
            from sss.config import sss_logging
            from sss.persistence import repo_factory
            from sss.services import ticket_service
            factory = repo_factory
            _default = AdminExecGroupsService(
                exec_groups=factory.get("exec_groups"),
                group_runs=factory.get("group_runs"),
                catalog=factory.get("catalog"),
                trigger_service=cast(Any, ticket_service)._service(),
                clock=factory.get("tickets").now,
                log=sss_logging.get_logger("sss_web", app_context.require_config()),
            )
        return _default


def list_page(ctx: Any, filters: Any, page: Any, size: Any) -> Any:
    """Página de grupos (serviço padrão)."""
    return _service().list(ctx, filters, page, size)


def form(ctx: Any, group_id: Any = None) -> Any:
    """Dados do formulário do grupo (serviço padrão)."""
    return _service().form(ctx, group_id)


def step_form(ctx: Any, group_id: Any, step_order: Any = None, script_id: Any = None,
              environment: Any = None, values: Any = None, errors: Any = None,
              choose: Any = None) -> Any:
    """Formulário de um passo (serviço padrão)."""
    return _service().step_form(ctx, group_id, step_order, script_id, environment, values, errors,
                                choose)


def save(ctx: Any, ip: Any, group_id: Any, data: Any) -> Any:
    """Inclusão ou alteração do cabeçalho do grupo (serviço padrão)."""
    return _service().save(ctx, ip, group_id, data)


def save_step(ctx: Any, ip: Any, group_id: Any, step_order: Any, data: Any) -> Any:
    """Inclusão ou alteração de um passo (serviço padrão)."""
    return _service().save_step(ctx, ip, group_id, step_order, data)


def move_step(ctx: Any, ip: Any, group_id: Any, step_order: Any, direction: Any,
              version: Any) -> Any:
    """Troca de ordem de um passo (serviço padrão)."""
    return _service().move_step(ctx, ip, group_id, step_order, direction, version)


def remove_step(ctx: Any, ip: Any, group_id: Any, step_order: Any, version: Any) -> Any:
    """Remoção de um passo (serviço padrão)."""
    return _service().remove_step(ctx, ip, group_id, step_order, version)


def toggle_active(ctx: Any, ip: Any, group_id: Any, version: Any) -> Any:
    """Desativação ou reativação do grupo (serviço padrão)."""
    return _service().toggle_active(ctx, ip, group_id, version)
