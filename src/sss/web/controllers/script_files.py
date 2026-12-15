# -*- coding: utf-8 -*-
"""Interface administrativa do modulo Arquivos de Scripts (MANAGE_SCRIPT_FILES)."""
from typing import Any, BinaryIO, Dict, Iterable, List, Optional, Tuple
from urllib.parse import quote

from sss.persistence.repo_errors import RepoError, RepoNotFound
from sss.services import script_files_service as service
from sss.services.admin_crud import AccessDenied
from sss.services.script_files_service import ScriptFileError
from sss.web.app import security as _security
from sss.web.app.context import HTTP, URL, redirect, request, response, session
from sss.web.app.security import client_ip as _client_ip
from sss.web.app.security import denied as _denied
from sss.web.app.security import not_found as _not_found
from sss.web.app.security import require_func as _require_func
from sss.web.app.security import require_method as _require_method
from sss.web.app.security import text as _text

_log = _security.LOG
_FUNC = "MANAGE_SCRIPT_FILES"
_JS = "js/app/script_files.js"
_MSG_NOT_FOUND = u"Pasta, arquivo ou backup não encontrado."
_MSG_LOAD_FAILED = (
    u"Não foi possível carregar os arquivos de scripts. Tente novamente em instantes."
)
_MSG_DOWNLOAD_FAILED = u"Não foi possível iniciar o download. Tente novamente em instantes."


def _back(subpath: Optional[str]) -> None:
    params = {}  # type: Dict[str, str]
    if subpath:
        params["subpath"] = str(subpath)
    redirect(URL(c="script_files", f="index", vars=params))


def _attachment(name: str) -> str:
    ascii_name = "".join(c if 32 <= ord(c) < 127 else "_" for c in name)
    encoded = quote(name.encode("utf-8"), safe="")
    return 'attachment; filename="%s"; filename*=UTF-8\'\'%s' % (ascii_name, encoded)


def _send(
    name: str,
    size: Optional[int],
    parts: Iterable[bytes],
    content_type: str,
) -> Iterable[bytes]:
    response.headers["Content-Type"] = content_type
    response.headers["Content-Disposition"] = _attachment(name)
    if size is not None:
        response.headers["Content-Length"] = str(size)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return parts


def _uploaded_items() -> List[Tuple[str, BinaryIO]]:
    raw = request.post_vars.get("files")
    if raw is None:
        raw = request.post_vars.get("file")
    if raw is None:
        return []
    candidates = raw if isinstance(raw, list) else [raw]
    items = []  # type: List[Tuple[str, BinaryIO]]
    for field in candidates:
        stream = getattr(field, "file", None)
        filename = getattr(field, "filename", None) if stream is not None else None
        if stream is not None and filename:
            items.append((str(filename), stream))
    return items


def index() -> Dict[str, Any]:
    """Tela estilo Explorer para gerenciar arquivos, pastas e backups em scripts_ambiente/."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
    response.title = u"Arquivos de Scripts — SSS"
    response.sss_scripts = [_JS]
    subpath = _text(request.get_vars.get("subpath"), 4000)
    error = None  # type: Optional[str]
    view = None  # type: Optional[Dict[str, Any]]
    try:
        view = service.browse(ctx, subpath=subpath)
    except AccessDenied:
        _denied()
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
    except ScriptFileError as exc:
        error = exc.message
    except RepoError:
        _log.exception(
            "falha ao carregar arquivos de scripts (login=%s)",
            ctx["login"],
            extra={"action": _FUNC},
        )
        error = _MSG_LOAD_FAILED
    return dict(view=view, error=error)


def mkdir() -> None:
    """Cria nova subpasta em scripts_ambiente/ (POST com CSRF)."""
    _require_method("POST")
    ctx = _require_func(_FUNC)
    subpath = _text(request.post_vars.get("subpath"), 4000)
    folder_name = _text(request.post_vars.get("folder_name"), 300) or ""
    try:
        service.create_folder(ctx, _client_ip(), subpath, folder_name)
        session.flash = {
            "kind": "success",
            "message": u"Pasta '%s' criada com sucesso." % folder_name,
        }
    except AccessDenied:
        _denied()
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
    except ScriptFileError as exc:
        session.flash = {"kind": "error", "message": exc.message}
    except (RepoError, OSError):
        _log.exception(
            "falha ao criar pasta em scripts_ambiente (login=%s)",
            ctx["login"],
            extra={"action": _FUNC},
        )
        session.flash = {"kind": "error", "message": u"Não foi possível criar a pasta."}
    _back(subpath)


def send() -> None:
    """Recebe upload multiplo atomico para scripts_ambiente/ com backup em .bkp/."""
    _require_method("POST")
    ctx = _require_func(_FUNC)
    subpath = _text(request.post_vars.get("subpath"), 4000)
    replace_val = _text(request.post_vars.get("replace"), 5)
    replace = replace_val in ("1", "Y")
    items = _uploaded_items()
    if not items:
        session.flash = {
            "kind": "error",
            "message": u"Selecione ao menos um arquivo para enviar.",
        }
        _back(subpath)
        return
    try:
        saved = service.upload_files(ctx, _client_ip(), subpath, items, replace=replace)
        if len(saved) == 1:
            one = saved[0]
            verb = u"substituído (backup salvo em %s)" % one["backup_rel_path"] \
                if one["replaced"] else u"enviado"
            msg = u"Arquivo '%s' %s com sucesso (%s)." % (
                one["name"], verb, service.format_size(one["size"])
            )
        else:
            bkp_count = sum(1 for s in saved if s["replaced"])
            extra = (
                u" (%d versão(ões) anterior(es) salva(s) em .bkp/)" % bkp_count
                if bkp_count
                else u""
            )
            msg = u"%d arquivo(s) enviado(s) com sucesso%s." % (len(saved), extra)
        session.flash = {"kind": "success", "message": msg}
    except AccessDenied:
        _denied()
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
    except ScriptFileError as exc:
        session.flash = {"kind": "error", "message": exc.message}
    except (RepoError, OSError):
        _log.exception(
            "falha ao gravar arquivo em scripts_ambiente (login=%s)",
            ctx["login"],
            extra={"action": _FUNC},
        )
        session.flash = {
            "kind": "error",
            "message": u"Não foi possível gravar os arquivos no servidor.",
        }
    _back(subpath)


def view() -> str:
    """Leitura somente texto (ate 512 KiB) em JSON para modal de visualizacao."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
    response.headers["Cache-Control"] = "no-store"
    subpath = _text(request.get_vars.get("subpath"), 4000)
    filename = _text(request.get_vars.get("name"), 300) or ""
    try:
        data = service.view_file(ctx, subpath, filename)
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoNotFound:
        response.status = 404
        return str(response.json({"error": _MSG_NOT_FOUND}))
    except ScriptFileError as exc:
        response.status = exc.http_status
        return str(response.json({"error": exc.message}))
    return str(response.json(data))


def backups() -> str:
    """Lista JSON de backups em .bkp/ para um arquivo ou pasta."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
    response.headers["Cache-Control"] = "no-store"
    subpath = _text(request.get_vars.get("subpath"), 4000)
    filename = _text(request.get_vars.get("name"), 300)
    try:
        items = service.list_backups(ctx, subpath=subpath, filename=filename)
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoNotFound:
        response.status = 404
        return str(response.json({"error": _MSG_NOT_FOUND}))
    except ScriptFileError as exc:
        response.status = exc.http_status
        return str(response.json({"error": exc.message}))
    return str(response.json({"items": items}))


def download() -> Iterable[bytes]:
    """Download individual de arquivo em streaming (GET auditado)."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
    subpath = _text(request.get_vars.get("subpath"), 4000)
    filename = _text(request.get_vars.get("name"), 300) or ""
    try:
        name, size, parts = service.download_file(ctx, _client_ip(), subpath, filename)
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        raise RuntimeError("unreachable")
    except ScriptFileError as exc:
        raise HTTP(exc.http_status, exc.message)
    except (RepoError, OSError):
        _log.exception(
            "falha ao baixar arquivo de scripts_ambiente (login=%s)",
            ctx["login"],
            extra={"action": _FUNC},
        )
        raise HTTP(503, _MSG_DOWNLOAD_FAILED, **response.headers)
    return _send(name, size, parts, "application/octet-stream")


def download_backup() -> Iterable[bytes]:
    """Download de versao em .bkp/ (GET auditado)."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
    subpath = _text(request.get_vars.get("subpath"), 4000)
    backup_name = _text(request.get_vars.get("backup_name"), 350) or ""
    try:
        name, size, parts = service.download_backup(ctx, _client_ip(), subpath, backup_name)
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        raise RuntimeError("unreachable")
    except ScriptFileError as exc:
        raise HTTP(exc.http_status, exc.message)
    except (RepoError, OSError):
        _log.exception(
            "falha ao baixar backup de script (login=%s)",
            ctx["login"],
            extra={"action": _FUNC},
        )
        raise HTTP(503, _MSG_DOWNLOAD_FAILED, **response.headers)
    return _send(name, size, parts, "application/octet-stream")


def download_zip() -> Iterable[bytes]:
    """Download compactado .zip de uma pasta (GET auditado, exclui .bkp/)."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
    subpath = _text(request.get_vars.get("subpath"), 4000)
    try:
        zip_name, parts = service.download_zip(ctx, _client_ip(), subpath)
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        raise RuntimeError("unreachable")
    except ScriptFileError as exc:
        raise HTTP(exc.http_status, exc.message)
    except (RepoError, OSError):
        _log.exception(
            "falha ao baixar zip de scripts_ambiente (login=%s)",
            ctx["login"],
            extra={"action": _FUNC},
        )
        raise HTTP(503, _MSG_DOWNLOAD_FAILED, **response.headers)
    return _send(zip_name, None, parts, "application/zip")


def restore() -> None:
    """Restaura versao de .bkp/ movendo a atual para .bkp/ (POST com CSRF)."""
    _require_method("POST")
    ctx = _require_func(_FUNC)
    subpath = _text(request.post_vars.get("subpath"), 4000)
    backup_name = _text(request.post_vars.get("backup_name"), 350) or ""
    try:
        res = service.restore_backup(ctx, _client_ip(), subpath, backup_name)
        msg = u"Arquivo '%s' restaurado a partir de '%s'." % (
            res["name"], res["restored_from"]
        )
        if res.get("backup_rel_path"):
            msg += u" Versão anterior preservada em %s." % res["backup_rel_path"]
        session.flash = {"kind": "success", "message": msg}
    except AccessDenied:
        _denied()
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
    except ScriptFileError as exc:
        session.flash = {"kind": "error", "message": exc.message}
    except (RepoError, OSError):
        _log.exception(
            "falha ao restaurar backup de script (login=%s)",
            ctx["login"],
            extra={"action": _FUNC},
        )
        session.flash = {"kind": "error", "message": u"Não foi possível restaurar o backup."}
    _back(subpath)


def delete() -> None:
    """Exclui arquivo, pasta ou symlink apos validar scripts ativos (POST com CSRF)."""
    _require_method("POST")
    ctx = _require_func(_FUNC)
    subpath = _text(request.post_vars.get("subpath"), 4000)
    name = _text(request.post_vars.get("name"), 300) or ""
    try:
        res = service.delete_entry(ctx, _client_ip(), subpath, name)
        if res["is_link"]:
            msg = u"Link simbólico '%s' removido (destino preservado)." % res["name"]
        else:
            label = u"Pasta" if res["was_dir"] else u"Arquivo"
            msg = u"%s '%s' excluído(a) com sucesso." % (label, res["name"])
        if res.get("inactive_scripts"):
            msg += (
                u" Atenção: script(s) inativo(s) ainda apontam para este caminho (%s)."
                % ", ".join(res["inactive_scripts"])
            )
            session.flash = {"kind": "warning", "message": msg}
        else:
            session.flash = {"kind": "success", "message": msg}
    except AccessDenied:
        _denied()
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
    except ScriptFileError as exc:
        session.flash = {"kind": "error", "message": exc.message}
    except (RepoError, OSError):
        _log.exception(
            "falha ao excluir item de scripts_ambiente (login=%s)",
            ctx["login"],
            extra={"action": _FUNC},
        )
        session.flash = {
            "kind": "error",
            "message": u"Não foi possível excluir o item selecionado.",
        }
    _back(subpath)
