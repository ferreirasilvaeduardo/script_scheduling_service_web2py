# -*- coding: utf-8 -*-
"""Tela de Saidas em disco compartilhado (Fase 3; zero BLOB no banco).

Navega por ambiente -> script -> dia -> ticket diretamente sob [storage] output_base_dir.
Permissao: DOWNLOAD_OUTPUT e o ambiente no perfil (tickets de outras pessoas incluidos).
Todo download grava OUTPUT_DOWNLOAD na auditoria antes do envio em streaming.
"""
import datetime
import json
import threading
from typing import Any, Dict, List, Optional, Tuple

from sss.config import log_paths
from sss.core import rbac
from sss.persistence.repo_errors import RepoNotFound
from sss.platform import output_area
from sss.services import admin_crud
from sss.ui import ui_helpers

FEATURE = "DOWNLOAD_OUTPUT"
AUDIT_ACTION = "OUTPUT_DOWNLOAD"
AUDIT_ENTITY = "tbsss_tickets"
TICKETS_PAGE = 20
FILES_PAGE = 100
SEND_BYTES = output_area.CHUNK_BYTES
NAME_MAX = output_area.NAME_MAX


class InvalidRequest(Exception):
    """Parametro de navegacao fora do formato (o controller responde 404)."""


def _day(value: Any) -> str:
    """Valida 'AAAA-MM-DD' da URL e devolve a string normalizada, ou InvalidRequest."""
    text = str(value or "")
    try:
        dt = datetime.datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise InvalidRequest("dia invalido")
    return dt.strftime("%Y-%m-%d")


def _int(value: Any) -> int:
    try:
        number = int(str(value))
    except (TypeError, ValueError):
        raise InvalidRequest("numero invalido")
    if number < 1:
        raise InvalidRequest("numero invalido")
    return number


def _script_slug(value: Any) -> str:
    slug = str(value or "").strip()
    if not slug or "/" in slug or "\\" in slug or slug in (".", ".."):
        raise InvalidRequest("script invalido")
    if not output_area._RE_SAFE_DIR.fullmatch(slug):  # noqa: SLF001 - valida formato seguro
        raise InvalidRequest("script invalido")
    return slug


def download_name(name: str) -> str:
    """Nome do arquivo para Content-Disposition: ultimo nivel sem aspas, barra nem controle."""
    base = (name or "").rsplit("/", 1)[-1]
    clean = "".join(c for c in base if c.isprintable() and c not in '"\\;')
    return clean or "arquivo"


def _snapshot_script_name(ticket: Dict[str, Any]) -> Optional[str]:
    raw = ticket.get("submitted_params")
    if not raw:
        return None
    try:
        snap = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if isinstance(snap, dict):
        name = snap.get("script_name")
        return str(name) if name else None
    return None


def locate_ticket_output(
    base_dir: Optional[str],
    catalog: Any,
    ticket: Dict[str, Any],
    snap: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[str], Optional[str], List[output_area.OutputFile]]:
    """Localiza (script_dir, ticket_path, arquivos) da saida do ticket em disco compartilhado."""
    if not output_area.is_base_available(base_dir):
        return None, None, []
    try:
        env_dir = log_paths.environment_dir(ticket.get("environment") or "")
    except ValueError:
        return None, None, []
    tid = int(ticket["id"])
    script_name = (snap or {}).get("script_name") if isinstance(snap, dict) else None
    if not script_name:
        script_name = _snapshot_script_name(ticket)
    if not script_name and catalog is not None and ticket.get("script_id") is not None:
        try:
            script_name = catalog.scripts_get(int(ticket["script_id"]))["name"]
        except RepoNotFound:
            script_name = None
    started_at = ticket.get("started_at")
    if started_at is not None and script_name:
        s_dir = log_paths.script_dir(script_name, ticket.get("script_id"))
        yyyy, mm, dd, hh, mi = log_paths.minute_parts(started_at)
        path = output_area.resolve_ticket_dir(
            base_dir, env_dir, s_dir, yyyy, mm, dd, hh, mi, tid
        )
        if path is not None:
            return s_dir, path, output_area.list_ticket_files(base_dir, path)
    found = output_area.find_ticket_dir_in_env(base_dir, env_dir, tid)
    if found is not None:
        s_dir, _day_iso, path = found
        return s_dir, path, output_area.list_ticket_files(base_dir, path)
    return None, None, []


class OutputBrowseService(object):
    """Leituras da tela de Saidas diretamente do disco compartilhado, com auditoria."""

    def __init__(
        self,
        tickets: Any,
        catalog: Any,
        audit: Any,
        log: Any,
        output_base_dir: Optional[str] = None,
    ) -> None:
        self._tickets = tickets
        self._catalog = catalog
        self._audit = audit
        self._log = log
        self._output_base_dir = output_base_dir

    def base_available(self) -> bool:
        """True quando o diretorio base de saidas existe e esta acessivel no servidor Web."""
        return output_area.is_base_available(self._output_base_dir)

    # ------------------------------------------------------------------ escopo e mapas

    @staticmethod
    def _scope(ctx: Dict[str, Any]) -> Optional[Tuple[str, ...]]:
        admin_crud.require_feature(ctx, FEATURE)
        if ctx.get("is_admin") is True:
            return None
        return tuple(ctx.get("environments") or ())

    def _require_environment(self, ctx: Dict[str, Any], environment: str) -> str:
        if (
            not isinstance(environment, str)
            or not environment
            or not rbac.can_view_environment(ctx, environment)
        ):
            self._log.warning(
                "saidas: ambiente fora do escopo (login=%s ambiente=%r)",
                ctx.get("login"), environment, extra={"action": AUDIT_ACTION},
            )
            raise RepoNotFound("ambiente fora do escopo")
        try:
            return log_paths.environment_dir(environment)
        except ValueError:
            raise InvalidRequest("ambiente invalido")

    def _environment_map(self, ctx: Dict[str, Any]) -> Dict[str, str]:
        scope = self._scope(ctx)
        mapping = {}  # type: Dict[str, str]
        if scope is not None:
            for env_name in scope:
                try:
                    mapping[log_paths.environment_dir(env_name)] = env_name
                except ValueError:
                    continue
            return mapping
        page = self._catalog.environments_list(filters=None, page=1, size=1000)
        for env in page.get("items") or ():
            name = env.get("name") or ""
            try:
                mapping[log_paths.environment_dir(name)] = name
            except ValueError:
                continue
        for env_dir in output_area.list_env_dirs(self._output_base_dir):
            if env_dir not in mapping:
                mapping[env_dir] = env_dir.upper()
        return mapping

    def _script_name_map(self) -> Dict[str, str]:
        """Mapa <slug_em_disco> -> nome amigavel do catalogo (fallback: proprio slug)."""
        mapping = {}  # type: Dict[str, str]
        page = self._catalog.scripts_list(filters=None, page=1, size=1000)
        for scr in page.get("items") or ():
            name = scr.get("name") or ""
            slug = log_paths.script_dir(name, scr.get("id"))
            if slug not in mapping or scr.get("active") == "Y":
                mapping[slug] = name
        return mapping

    def _script_name(self, slug: str, name_map: Optional[Dict[str, str]] = None) -> str:
        mapping = self._script_name_map() if name_map is None else name_map
        return mapping.get(slug) or slug

    def _ticket_and_dir(
        self,
        ctx: Dict[str, Any],
        ticket_id: Any,
    ) -> Tuple[Dict[str, Any], str, str, List[output_area.OutputFile]]:
        """Ticket visivel com pasta de saida em disco e ao menos 1 arquivo regular."""
        scope = self._scope(ctx)
        tid = _int(ticket_id)
        ticket = self._tickets.get(tid)
        if scope is not None and ticket.get("environment") not in scope:
            self._log.warning(
                "saidas: ticket fora do escopo (login=%s ticket=%s)",
                ctx.get("login"), ticket["id"], extra={"action": AUDIT_ACTION},
            )
            raise RepoNotFound("ticket fora do escopo")
        s_dir, folder_path, entries = locate_ticket_output(
            self._output_base_dir, self._catalog, ticket
        )
        if folder_path is None or s_dir is None or not entries:
            raise RepoNotFound("saida indisponivel")
        return ticket, s_dir, folder_path, entries

    # ------------------------------------------------------------------ navegacao

    def environments(self, ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
        """[{environment, count, last_at}] lidos do disco no escopo do perfil."""
        env_map = self._environment_map(ctx)
        if not self.base_available():
            return []
        rows = []  # type: List[Dict[str, Any]]
        for env_dir, env_name in sorted(env_map.items(), key=lambda kv: kv[1]):
            found = output_area.scan_env_tickets(self._output_base_dir, env_dir)
            if not found:
                continue
            last_at = datetime.datetime.fromtimestamp(max(item.last_mtime for item in found))
            rows.append({"environment": env_name, "count": len(found), "last_at": last_at})
        return rows

    def scripts(self, ctx: Dict[str, Any], environment: str) -> List[Dict[str, Any]]:
        """[{script_dir, script_name, count, last_at}] por pasta em disco (fallback=slug)."""
        self._scope(ctx)
        env_dir = self._require_environment(ctx, environment)
        if not self.base_available():
            return []
        found = output_area.scan_env_tickets(self._output_base_dir, env_dir)
        grouped = {}  # type: Dict[str, Dict[str, Any]]
        for item in found:
            g = grouped.setdefault(item.script_dir, {"count": 0, "last_mtime": 0.0})
            g["count"] += 1
            if item.last_mtime > g["last_mtime"]:
                g["last_mtime"] = item.last_mtime
        name_map = self._script_name_map()
        rows = []  # type: List[Dict[str, Any]]
        for slug, info in grouped.items():
            rows.append({
                "script_dir": slug,
                "script_name": self._script_name(slug, name_map),
                "count": info["count"],
                "last_at": datetime.datetime.fromtimestamp(info["last_mtime"]),
            })
        rows.sort(key=lambda r: (r["script_name"].lower(), r["script_dir"]))
        return rows

    def days(self, ctx: Dict[str, Any], environment: str, script_dir: str) -> Dict[str, Any]:
        self._scope(ctx)
        env_dir = self._require_environment(ctx, environment)
        slug = _script_slug(script_dir)
        friendly = self._script_name(slug)
        if not self.base_available():
            return {"script_dir": slug, "script_name": friendly, "days": []}
        found = output_area.scan_env_tickets(self._output_base_dir, env_dir, script_dir=slug)
        counts = {}  # type: Dict[str, int]
        for item in found:
            counts[item.day] = counts.get(item.day, 0) + 1
        day_rows = [
            {"day": datetime.datetime.strptime(day_iso, "%Y-%m-%d"), "count": cnt}
            for day_iso, cnt in sorted(counts.items(), reverse=True)
        ]
        return {"script_dir": slug, "script_name": friendly, "days": day_rows}

    def tickets(
        self,
        ctx: Dict[str, Any],
        environment: str,
        script_dir: str,
        day: str,
        page: Any = 1,
    ) -> Dict[str, Any]:
        self._scope(ctx)
        env_dir = self._require_environment(ctx, environment)
        slug = _script_slug(script_dir)
        day_iso = _day(day)
        p = _int(page or 1)
        friendly = self._script_name(slug)
        if not self.base_available():
            return {"items": [], "total": 0, "page": p, "size": TICKETS_PAGE,
                    "script_dir": slug, "script_name": friendly}
        found = output_area.scan_env_tickets(
            self._output_base_dir, env_dir, script_dir=slug, day=day_iso
        )
        found.sort(
            key=lambda item: (item.day, item.hour, item.minute, item.ticket_id),
            reverse=True,
        )
        slice_items = found[(p - 1) * TICKETS_PAGE:p * TICKETS_PAGE]
        rows = []  # type: List[Dict[str, Any]]
        for item in slice_items:
            fallback_dt = datetime.datetime.strptime(
                "%s %s:%s" % (item.day, item.hour, item.minute), "%Y-%m-%d %H:%M"
            )
            try:
                t_row = self._tickets.get(item.ticket_id)
                started_at = t_row.get("started_at") or fallback_dt
                requester = ui_helpers.visible_actor(t_row.get("requested_by"), ctx)
            except RepoNotFound:
                started_at = fallback_dt
                requester = "-"
            rows.append({
                "id": item.ticket_id,
                "started_at": started_at,
                "requested_by": requester,
                "file_count": item.file_count,
                "size_bytes": item.total_bytes,
            })
        return {"items": rows, "total": len(found), "page": p, "size": TICKETS_PAGE,
                "script_dir": slug, "script_name": friendly}

    def files(self, ctx: Dict[str, Any], ticket_id: Any, page: Any = 1) -> Dict[str, Any]:
        """Ticket, metadados e arquivos em disco, ordenados por nome, em paginas de FILES_PAGE."""
        ticket, s_dir, _path, entries = self._ticket_and_dir(ctx, ticket_id)
        p = _int(page or 1)
        total_bytes = sum(e.size for e in entries)
        friendly = self._script_name(s_dir)
        info = {
            "id": ticket["id"],
            "environment": ticket["environment"],
            "script_id": ticket["script_id"],
            "script_dir": s_dir,
            "script_name": friendly,
            "started_at": ticket.get("started_at"),
            "requested_by": ui_helpers.visible_actor(ticket.get("requested_by"), ctx),
        }
        page_entries = [
            {
                "name": e.name,
                "folder": e.folder,
                "base": e.base,
                "size": e.size,
                "date": datetime.datetime.fromtimestamp(e.mtime),
            }
            for e in entries[(p - 1) * FILES_PAGE:p * FILES_PAGE]
        ]
        return {
            "ticket": info,
            "output": {"file_count": len(entries), "size_bytes": total_bytes},
            "total": len(entries),
            "page": p,
            "size": FILES_PAGE,
            "items": page_entries,
        }

    # ------------------------------------------------------------------ downloads

    def _register(self, ctx: Dict[str, Any], ip: Optional[str], ticket_id: int, what: str) -> None:
        detail = admin_crud.free_detail(u"saída do ticket #%s: %s" % (ticket_id, what))
        self._audit.register(ctx.get("login"), ip, AUDIT_ACTION, AUDIT_ENTITY, ticket_id, detail)
        self._log.info(
            "download de saida (login=%s ticket=%s %s)",
            ctx.get("login"), ticket_id, what, extra={"action": AUDIT_ACTION},
        )

    def zip_download(
        self,
        ctx: Dict[str, Any],
        ip: Optional[str],
        ticket_id: Any,
    ) -> Tuple[int, Any]:
        """(ticket_id, gerador de streaming .zip) dos arquivos do ticket; audita antes do envio."""
        ticket, _s_dir, folder_path, entries = self._ticket_and_dir(ctx, ticket_id)
        tid = int(ticket["id"])
        total_bytes = sum(e.size for e in entries)
        detail = u"zip completo (%d arquivo(s), %d bytes)" % (len(entries), total_bytes)
        self._register(ctx, ip, tid, detail)
        return tid, output_area.stream_zip(self._output_base_dir, folder_path, entries)

    def file_download(
        self,
        ctx: Dict[str, Any],
        ip: Optional[str],
        ticket_id: Any,
        name: str,
    ) -> Tuple[str, int, Any]:
        """(nome para download, tamanho, gerador) de um arquivo direto do disco compartilhado."""
        try:
            output_area.validate_rel_name(name)
        except output_area.OutputInvalidPath:
            raise InvalidRequest("nome invalido")
        ticket, _s_dir, folder_path, _entries = self._ticket_and_dir(ctx, ticket_id)
        tid = int(ticket["id"])
        try:
            handle, size = output_area.open_output_file(self._output_base_dir, folder_path, name)
        except output_area.OutputInvalidPath:
            raise InvalidRequest("nome invalido")
        except output_area.OutputNotFound:
            raise RepoNotFound("arquivo fora da pasta de saida")
        self._register(ctx, ip, tid, u"arquivo %s (%d bytes)" % (name, size))
        return download_name(name), size, output_area.stream_file(handle)


_default = None  # type: Optional[OutputBrowseService]
_default_lock = threading.Lock()


def _service() -> OutputBrowseService:
    global _default
    with _default_lock:
        if _default is None:
            from sss.config import app_context
            from sss.config import sss_logging
            from sss.persistence import repo_factory
            cfg = app_context.require_config()
            _default = OutputBrowseService(
                tickets=repo_factory.get("tickets"),
                catalog=repo_factory.get("catalog"),
                audit=repo_factory.get("audit"),
                log=sss_logging.get_logger("sss_web", cfg),
                output_base_dir=cfg.storage.output_base_dir,
            )
        return _default


def base_available() -> bool:
    return _service().base_available()


def environments(ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
    return _service().environments(ctx)


def scripts(ctx: Dict[str, Any], environment: str) -> List[Dict[str, Any]]:
    return _service().scripts(ctx, environment)


def days(ctx: Dict[str, Any], environment: str, script_dir: str) -> Dict[str, Any]:
    return _service().days(ctx, environment, script_dir)


def tickets(
    ctx: Dict[str, Any],
    environment: str,
    script_dir: str,
    day: str,
    page: Any = 1,
) -> Dict[str, Any]:
    return _service().tickets(ctx, environment, script_dir, day, page)


def files(ctx: Dict[str, Any], ticket_id: Any, page: Any = 1) -> Dict[str, Any]:
    return _service().files(ctx, ticket_id, page)


def zip_download(ctx: Dict[str, Any], ip: Optional[str], ticket_id: Any) -> Tuple[int, Any]:
    return _service().zip_download(ctx, ip, ticket_id)


def file_download(
    ctx: Dict[str, Any],
    ip: Optional[str],
    ticket_id: Any,
    name: str,
) -> Tuple[str, int, Any]:
    return _service().file_download(ctx, ip, ticket_id, name)
