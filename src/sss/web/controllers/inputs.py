# -*- coding: utf-8 -*-
"""Interface operacional do explorador de Entradas de Scripts (SCRIPT_INPUT_ACCESS)."""
from typing import Any, Dict, Iterable, Optional
from urllib.parse import quote

from sss.persistence.repo_errors import RepoError, RepoNotFound
from sss.services import script_inputs_service as explorer
from sss.services.admin_crud import AccessDenied
from sss.services.script_inputs_service import ScriptInputsError
from sss.web.app import security as _security
from sss.web.app.context import HTTP, URL, redirect, request, response, session
from sss.web.app.security import client_ip as _client_ip
from sss.web.app.security import denied as _denied
from sss.web.app.security import not_found as _not_found
from sss.web.app.security import require_func as _require_func
from sss.web.app.security import require_method as _require_method
from sss.web.app.security import text as _text

_log = _security.LOG
_FUNC = "SCRIPT_INPUT_ACCESS"
_JS = "js/app/upload_explorer.js"
_MSG_NOT_FOUND = u"Script, pasta ou arquivo de entrada não encontrado."
_MSG_LOAD_FAILED = (
    u"Não foi possível carregar as entradas do script. Tente novamente em instantes."
)
_MSG_DOWNLOAD_FAILED = u"Não foi possível iniciar o download. Tente novamente em instantes."


def _back(script_id: Optional[str], subpath: Optional[str]) -> None:
    params = {}  # type: Dict[str, str]
    if script_id:
        params["script_id"] = str(script_id)
    if subpath:
        params["subpath"] = str(subpath)
    redirect(URL(c="inputs", f="index", vars=params))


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


def index() -> Dict[str, Any]:
    """Tela estilo File Explorer para as pastas de entrada dos scripts liberados."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
    response.title = u"Entradas de Scripts — SSS"
    response.sss_scripts = [_JS]
    script_id = _text(request.get_vars.get("script_id"), 11)
    subpath = _text(request.get_vars.get("subpath"), 4000)
    error = None
    view = None  # type: Optional[Dict[str, Any]]
    try:
        view = explorer.browse(ctx, script_id=script_id, subpath=subpath)
    except AccessDenied:
        _denied()
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
    except ScriptInputsError as exc:
        error = exc.message
    except RepoError:
        _log.exception(
            "falha ao carregar explorador de entradas de scripts (login=%s)",
            ctx["login"],
            extra={"action": _FUNC},
        )
        error = _MSG_LOAD_FAILED
    return dict(view=view, error=error)


def mkdir() -> None:
    """Cria nova subpasta em script_<id>/subpath (POST com CSRF)."""
    _require_method("POST")
    ctx = _require_func(_FUNC)
    script_id = _text(request.post_vars.get("script_id"), 11)
    subpath = _text(request.post_vars.get("subpath"), 4000)
    folder_name = _text(request.post_vars.get("folder_name"), 300) or ""
    try:
        explorer.create_folder(ctx, _client_ip(), script_id, subpath, folder_name)
        session.flash = {
            "kind": "success",
            "message": u"Pasta '%s' criada com sucesso." % folder_name,
        }
    except AccessDenied:
        _denied()
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
    except ScriptInputsError as exc:
        session.flash = {"kind": "error", "message": exc.message}
    except (RepoError, OSError):
        _log.exception(
            "falha ao criar subpasta de entrada (login=%s)",
            ctx["login"],
            extra={"action": _FUNC},
        )
        session.flash = {"kind": "error", "message": u"Não foi possível criar a pasta."}
    _back(script_id, subpath)


def send() -> None:
    """Recebe upload de arquivo em streaming atomico para script_<id> (POST multipart)."""
    _require_method("POST")
    ctx = _require_func(_FUNC)
    script_id = _text(request.post_vars.get("script_id"), 11)
    subpath = _text(request.post_vars.get("subpath"), 4000)
    replace = _text(request.post_vars.get("replace"), 5) == "Y"
    field = request.post_vars.get("file")
    stream = getattr(field, "file", None)
    filename = getattr(field, "filename", None) if stream is not None else None
    if stream is None or not filename:
        session.flash = {"kind": "error", "message": u"Selecione um arquivo para enviar."}
        _back(script_id, subpath)
        return
    try:
        res = explorer.upload_file(
            ctx, _client_ip(), script_id, subpath, filename, stream, replace=replace,
        )
        verb = u"substituído" if res["replaced"] else u"enviado"
        session.flash = {
            "kind": "success",
            "message": u"Arquivo '%s' %s com sucesso (%s)." % (
                res["name"], verb, explorer.format_size(res["size"])
            ),
        }
    except AccessDenied:
        _denied()
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
    except ScriptInputsError as exc:
        session.flash = {"kind": "error", "message": exc.message}
    except (RepoError, OSError):
        _log.exception(
            "falha ao gravar arquivo de entrada (login=%s)",
            ctx["login"],
            extra={"action": _FUNC},
        )
        session.flash = {
            "kind": "error",
            "message": u"Não foi possível gravar o arquivo no servidor.",
        }
    _back(script_id, subpath)


def download() -> Iterable[bytes]:
    """Download individual de arquivo de entrada (GET auditado)."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
    script_id = _text(request.get_vars.get("script_id"), 11)
    subpath = _text(request.get_vars.get("subpath"), 4000)
    filename = _text(request.get_vars.get("name"), 300) or ""
    try:
        name, size, parts = explorer.download_file(
            ctx, _client_ip(), script_id, subpath, filename
        )
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        raise RuntimeError("unreachable")
    except ScriptInputsError as exc:
        raise HTTP(exc.http_status, exc.message)
    except (RepoError, OSError):
        _log.exception(
            "falha ao baixar arquivo de entrada (login=%s)",
            ctx["login"],
            extra={"action": _FUNC},
        )
        raise HTTP(503, _MSG_DOWNLOAD_FAILED, **response.headers)
    return _send(name, size, parts, "application/octet-stream")


def download_zip() -> Iterable[bytes]:
    """Download compactado .zip de script_<id> ou subpasta (GET auditado)."""
    _require_method("GET", "HEAD")
    ctx = _require_func(_FUNC)
    script_id = _text(request.get_vars.get("script_id"), 11)
    subpath = _text(request.get_vars.get("subpath"), 4000)
    try:
        zip_name, parts = explorer.download_zip(ctx, _client_ip(), script_id, subpath)
    except AccessDenied:
        _denied()
        raise RuntimeError("unreachable")
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
        raise RuntimeError("unreachable")
    except ScriptInputsError as exc:
        raise HTTP(exc.http_status, exc.message)
    except (RepoError, OSError):
        _log.exception(
            "falha ao baixar zip de entrada (login=%s)",
            ctx["login"],
            extra={"action": _FUNC},
        )
        raise HTTP(503, _MSG_DOWNLOAD_FAILED, **response.headers)
    return _send(zip_name, None, parts, "application/zip")


def delete() -> None:
    """Exclui arquivo ou subpasta de script_<id> com confirmacao (POST com CSRF)."""
    _require_method("POST")
    ctx = _require_func(_FUNC)
    script_id = _text(request.post_vars.get("script_id"), 11)
    subpath = _text(request.post_vars.get("subpath"), 4000)
    name = _text(request.post_vars.get("name"), 300) or ""
    try:
        res = explorer.delete_entry(ctx, _client_ip(), script_id, subpath, name)
        label = u"Pasta" if res["was_dir"] else u"Arquivo"
        session.flash = {
            "kind": "success",
            "message": u"%s '%s' excluído(a) com sucesso." % (label, res["name"]),
        }
    except AccessDenied:
        _denied()
    except RepoNotFound:
        _not_found(_MSG_NOT_FOUND)
    except ScriptInputsError as exc:
        session.flash = {"kind": "error", "message": exc.message}
    except (RepoError, OSError):
        _log.exception(
            "falha ao excluir item de entrada (login=%s)",
            ctx["login"],
            extra={"action": _FUNC},
        )
        session.flash = {
            "kind": "error",
            "message": u"Não foi possível excluir o item selecionado.",
        }
    _back(script_id, subpath)
