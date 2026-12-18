# -*- coding: utf-8 -*-
"""Documentos Markdown em HTML na tela (CR-043, §2 e §5 da especificação; README §2.4.3).

Lista fechada: a rota escolhe uma chave (``manual``, ``readme`` ou ``agents``), nunca um caminho.
Antes de abrir, o caminho real precisa ficar dentro da raiz da aplicação, ser arquivo regular, não
oculto e caber no limite de proteção; senão, ``DocNotFound`` e um WARN (sem o caminho na tela).
O HTML de cada versão do arquivo fica em cache, por chave, invalidado por (mtime, tamanho,
inode) a cada pedido: documento atualizado aparece no pedido seguinte, sem reiniciar o web.
"""
import datetime
import os
import stat
import threading
from typing import Any, Callable, Dict, List, Mapping, NamedTuple, Optional, Tuple, cast

from sss.core import markdown_html, rbac

FEATURE = "VIEW_TECH_DOCS"
# Proteção contra arquivo trocado ou corrompido, não limite de uso: um teste falha quando um
# documento da lista passa da metade, para o limite subir antes de a tela deixar de abrir (§5).
DOC_MAX_BYTES = 10 * 1024 * 1024

Document = NamedTuple("Document", [("key", str), ("title", str), ("path", str),
                                   ("feature", Optional[str])])

# Ordem da barra de documentos. path: relativo à raiz da aplicação, sempre com '/'.
DOCUMENTS = (
    Document("manual", u"Manual do usuário", "docs/manual/MANUAL_DO_USUARIO.md", None),
    Document("readme", u"README (especificação)", "README.md", FEATURE),
    Document("agents", u"AGENTS (regras de código)", "AGENTS.md", FEATURE),
)
_BY_KEY = {doc.key: doc for doc in DOCUMENTS}

_rbac = cast(Any, rbac)
_StatKey = Tuple[int, int, int]


class DocNotFound(Exception):
    """Chave fora da lista ou arquivo recusado (ausente, fora da raiz, não regular, grande)."""


class DocDenied(Exception):
    """Usuário sem a funcionalidade exigida pelo documento."""


def _active(ctx: Mapping[str, Any]) -> bool:
    return bool(ctx.get("active_user")) and bool(ctx.get("active_profile"))


def can_read(ctx: Mapping[str, Any], key: str) -> bool:
    """O manual vale para todo usuário ativo; os técnicos, para quem tem VIEW_TECH_DOCS."""
    doc = _BY_KEY.get(key)
    if doc is None:
        return False
    if doc.feature is None:
        return _active(ctx)
    return bool(_rbac.has_feature(ctx, doc.feature))


class DocsService(object):
    """Lê, confere e converte os documentos da lista fechada, com cache por versão do arquivo."""

    def __init__(self, root: str, log: Any, max_bytes: int = DOC_MAX_BYTES) -> None:
        self._root = os.path.realpath(root)
        self._log = log
        self._max_bytes = max_bytes
        self._lock = threading.Lock()
        self._cache: Dict[str, Tuple[Any, Dict[str, Any]]] = {}

    def available(self, ctx: Mapping[str, Any]) -> List[Dict[str, str]]:
        """Documentos que o usuário pode abrir, na ordem da barra."""
        return [{"key": doc.key, "title": doc.title} for doc in DOCUMENTS
                if can_read(ctx, doc.key)]

    def document(self, ctx: Mapping[str, Any], key: str,
                 href_for: Callable[[str], str]) -> Dict[str, Any]:
        """Título, data da alteração, sumário, corpo (HTML seguro em str) e a barra do usuário.

        href_for: chave -> endereço da rota do documento (vem do controller, camada web).
        """
        doc = _BY_KEY.get(key)
        if doc is None:
            raise DocNotFound(key)
        if not can_read(ctx, key):
            raise DocDenied(key)
        real, info = self._resolve(doc)
        links = {item.path: href_for(item.key) for item in DOCUMENTS}
        version = ((info.st_mtime_ns, info.st_size, info.st_ino), tuple(sorted(links.items())))
        with self._lock:
            cached = self._cache.get(key)
        if cached is not None and cached[0] == version:
            converted = cached[1]
        else:
            converted = self._convert(doc, real, info, links)
            with self._lock:
                self._cache[key] = (version, converted)
        result = dict(converted)
        result["documents"] = self.available(ctx)
        return result

    def _refuse(self, doc: Document, reason: str) -> DocNotFound:
        self._log.warning("documento recusado (chave=%s motivo=%s)", doc.key, reason,
                          extra={"action": "DOCS"})
        return DocNotFound(doc.key)

    def _resolve(self, doc: Document) -> Tuple[str, os.stat_result]:
        """Caminho real conferido e o stat dele; recusa com WARN, sem expor o caminho."""
        real = os.path.realpath(os.path.join(self._root, *doc.path.split("/")))
        if os.path.commonpath([self._root, real]) != self._root:
            raise self._refuse(doc, "fora da raiz")
        if os.path.basename(real).startswith("."):
            raise self._refuse(doc, "oculto")
        try:
            info = os.stat(real)
        except OSError:
            raise self._refuse(doc, "ausente")
        if not stat.S_ISREG(info.st_mode):
            raise self._refuse(doc, "nao e arquivo regular")
        if info.st_size > self._max_bytes:
            raise self._refuse(doc, "acima do limite de %d bytes" % self._max_bytes)
        return real, info

    def _convert(self, doc: Document, real: str, info: os.stat_result,
                 links: Mapping[str, str]) -> Dict[str, Any]:
        try:
            with open(real, "rb") as handle:
                raw = handle.read(self._max_bytes + 1)
        except OSError:
            raise self._refuse(doc, "leitura falhou")
        if len(raw) > self._max_bytes:
            raise self._refuse(doc, "acima do limite de %d bytes" % self._max_bytes)
        text = raw.decode("utf-8", errors="replace")
        base_dir = doc.path.rsplit("/", 1)[0] if "/" in doc.path else ""
        body, toc = markdown_html.convert(text, links, base_dir)
        return {
            "key": doc.key,
            "title": doc.title,
            "modified": datetime.datetime.fromtimestamp(info.st_mtime),
            "toc": toc,
            "body": body,
        }


_default: Optional[DocsService] = None
_default_lock = threading.Lock()


def _service() -> DocsService:
    global _default
    with _default_lock:
        if _default is None:
            # pylint: disable=import-outside-toplevel
            from sss.config import app_context, sss_config, sss_logging
            cfg = app_context.require_config()
            _default = DocsService(sss_config.APP_DIR, sss_logging.get_logger("sss_web", cfg))
        return _default


def available(ctx: Mapping[str, Any]) -> List[Dict[str, str]]:
    return _service().available(ctx)


def document(ctx: Mapping[str, Any], key: str,
             href_for: Callable[[str], str]) -> Dict[str, Any]:
    return _service().document(ctx, key, href_for)
