# -*- coding: utf-8 -*-
"""Documentos em HTML na tela (CR-043; README §2.4.3): manual do usuário, README e AGENTS.

Uma action por documento da lista fechada (o pedido nunca traz caminho). Só GET e HEAD. O
manual abre para todo usuário autenticado; README e AGENTS exigem VIEW_TECH_DOCS (403 sem ela).
Arquivo recusado pelo serviço dá 404. Leitura não é auditada, como as demais consultas.

Imagens do manual (CR-044, §4): ``docs/image/<nome>``, com a regra de acesso do manual, em fluxo
do disco como ``image/png``; nome ou arquivo recusado dá 404. Única resposta com cache privado no
navegador (``response.private_cache_s``, honrado pelo ``after_request``); o resto segue no-store.
"""
from typing import Any, Dict, cast

from sss.services import docs_service
from sss.ui import ui_helpers
from sss.web.app import security as _security
from sss.web.app.context import URL, request, response
from sss.web.app.security import client_ip as _client_ip
from sss.web.app.security import denied as _denied
from sss.web.app.security import not_found as _not_found
from sss.web.app.security import path_info as _path_info
from sss.web.app.security import require_login as _require_login
from sss.web.app.security import require_method as _require_method
from sss.web.framework import Markup

_log = _security.LOG
_ui = cast(Any, ui_helpers)
_MSG_NOT_FOUND = u"Documento não encontrado."
_MSG_IMAGE_NOT_FOUND = u"Imagem não encontrada."
_VIEW = "docs/view.html"
# Cache privado da imagem no navegador (s): a captura só muda quando o arquivo é trocado.
IMAGE_CACHE_S = 3600


def _href(key: str) -> str:
    return str(URL(c="docs", f=key))


def _image_base() -> str:
    return str(URL(c="docs", f="image")) + "/"


def _page(key: str) -> Dict[str, Any]:
    _require_method("GET", "HEAD")
    ctx = _require_login()
    try:
        data = docs_service.document(ctx, key, _href, _image_base())
    except docs_service.DocDenied:
        _log.warning("acesso negado (login=%s funcionalidade=%s caminho=%s ip=%s)",
                     ctx["login"], docs_service.FEATURE, _path_info(), _client_ip(),
                     extra={"action": "RBAC"})
        _denied()
        raise AssertionError("denied nao retornou")  # pragma: no cover
    except docs_service.DocNotFound:
        _not_found(_MSG_NOT_FOUND)
        raise AssertionError("not_found nao retornou")  # pragma: no cover
    response.title = u"%s — SSS" % data["title"]
    response.view = _VIEW
    # O único Markup montado a partir de arquivo, e só com a saída do conversor (CR-043, §7).
    data["body"] = Markup(data["body"])
    data["modified_label"] = _ui.format_date(data["modified"])
    return data


def manual() -> Dict[str, Any]:
    return _page("manual")


def readme() -> Dict[str, Any]:
    return _page("readme")


def agents() -> Dict[str, Any]:
    return _page("agents")


def image() -> Any:
    """Uma imagem do manual em fluxo do disco (CR-044); só GET e HEAD, sem auditoria."""
    _require_method("GET", "HEAD")
    ctx = _require_login()
    name = request.args(0) or ""
    try:
        path, size = docs_service.image(ctx, name)
    except docs_service.DocDenied:
        _log.warning("acesso negado (login=%s documento=%s caminho=%s ip=%s)",
                     ctx["login"], docs_service.IMAGE_DOC, _path_info(), _client_ip(),
                     extra={"action": "RBAC"})
        _denied()
        raise AssertionError("denied nao retornou")  # pragma: no cover
    except docs_service.ImageNotFound:
        _not_found(_MSG_IMAGE_NOT_FOUND)
        raise AssertionError("not_found nao retornou")  # pragma: no cover
    response.headers["Content-Type"] = "image/png"
    response.headers["Content-Length"] = str(size)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.private_cache_s = IMAGE_CACHE_S
    return docs_service.read_chunks(path)
