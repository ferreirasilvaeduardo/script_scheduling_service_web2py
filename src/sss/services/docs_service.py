# -*- coding: utf-8 -*-
"""Documentos Markdown em HTML na tela (CR-043, §2 e §5 da especificação; README §2.4.3).

Lista fechada: a rota escolhe uma chave (``manual``, ``readme`` ou ``agents``), nunca um caminho.
Antes de abrir, o caminho real precisa ficar dentro da raiz da aplicação, ser arquivo regular, não
oculto e caber no limite de proteção; senão, ``DocNotFound`` e um WARN (sem o caminho na tela).
O HTML de cada versão do arquivo fica em cache, por chave, invalidado por (mtime, tamanho,
inode) a cada pedido: documento atualizado aparece no pedido seguinte, sem reiniciar o web.

Imagens (CR-044, §4): só o manual tem pasta de imagens. O nome vem do pedido, mas só serve se
casar com ``markdown_html.IMAGE_NAME`` e o caminho real ficar dentro da pasta, sem link simbólico,
como arquivo regular não oculto e dentro de ``IMAGE_MAX_BYTES``; senão, ``ImageNotFound``.
"""
import datetime
import os
import stat
import threading
from typing import Any, Callable, Dict, Iterator, List, Mapping, NamedTuple, Optional, Tuple, cast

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

# CR-044 (D-I1, D-I4): pasta das imagens por documento, relativa à raiz; só o manual tem imagens.
IMAGE_DIRS = {"manual": "docs/manual/img"}
IMAGE_DOC = "manual"
# Proteção contra arquivo trocado, não limite de uso (a maior captura da rodada tem ~1,1 MiB).
IMAGE_MAX_BYTES = 2 * 1024 * 1024
_IMAGE_CHUNK = 64 * 1024

_rbac = cast(Any, rbac)
_StatKey = Tuple[int, int, int]


class DocNotFound(Exception):
    """Chave fora da lista ou arquivo recusado (ausente, fora da raiz, não regular, grande)."""


class DocDenied(Exception):
    """Usuário sem a funcionalidade exigida pelo documento."""


class ImageNotFound(Exception):
    """Imagem recusada: nome fora do padrão, fora da pasta, link, não regular, oculta ou grande."""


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

    def __init__(self, root: str, log: Any, max_bytes: int = DOC_MAX_BYTES,
                 image_max_bytes: int = IMAGE_MAX_BYTES) -> None:
        self._root = os.path.realpath(root)
        self._log = log
        self._max_bytes = max_bytes
        self._image_max_bytes = image_max_bytes
        self._lock = threading.Lock()
        self._cache: Dict[str, Tuple[Any, Dict[str, Any]]] = {}

    def available(self, ctx: Mapping[str, Any]) -> List[Dict[str, str]]:
        """Documentos que o usuário pode abrir, na ordem da barra."""
        return [{"key": doc.key, "title": doc.title} for doc in DOCUMENTS
                if can_read(ctx, doc.key)]

    def document(self, ctx: Mapping[str, Any], key: str, href_for: Callable[[str], str],
                 image_base: Optional[str] = None) -> Dict[str, Any]:
        """Título, data da alteração, sumário, corpo (HTML seguro em str) e a barra do usuário.

        href_for: chave -> endereço da rota do documento (vem do controller, camada web).
        image_base: endereço base da rota das imagens (CR-044); sem ele, imagem vira texto.
        """
        doc = _BY_KEY.get(key)
        if doc is None:
            raise DocNotFound(key)
        if not can_read(ctx, key):
            raise DocDenied(key)
        real, info = self._resolve(doc)
        links = {item.path: href_for(item.key) for item in DOCUMENTS}
        folder = IMAGE_DIRS.get(key)
        images = (folder, image_base) if folder and image_base else None
        version = ((info.st_mtime_ns, info.st_size, info.st_ino), tuple(sorted(links.items())),
                   images)
        with self._lock:
            cached = self._cache.get(key)
        if cached is not None and cached[0] == version:
            converted = cached[1]
        else:
            converted = self._convert(doc, real, info, links, images)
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
                 links: Mapping[str, str],
                 images: Optional[Tuple[str, str]] = None) -> Dict[str, Any]:
        try:
            with open(real, "rb") as handle:
                raw = handle.read(self._max_bytes + 1)
        except OSError:
            raise self._refuse(doc, "leitura falhou")
        if len(raw) > self._max_bytes:
            raise self._refuse(doc, "acima do limite de %d bytes" % self._max_bytes)
        text = raw.decode("utf-8", errors="replace")
        base_dir = doc.path.rsplit("/", 1)[0] if "/" in doc.path else ""
        body, toc = markdown_html.convert(text, links, base_dir, images)
        return {
            "key": doc.key,
            "title": doc.title,
            "modified": datetime.datetime.fromtimestamp(info.st_mtime),
            "toc": toc,
            "body": body,
        }

    def image(self, ctx: Mapping[str, Any], name: str) -> Tuple[str, int]:
        """(caminho real, tamanho) de uma imagem do manual (CR-044, §4); recusa com WARN."""
        if not can_read(ctx, IMAGE_DOC):
            raise DocDenied(IMAGE_DOC)
        if not markdown_html.IMAGE_NAME.match(name):
            raise self._refuse_image("nome fora do padrao")
        folder = os.path.realpath(os.path.join(self._root, *IMAGE_DIRS[IMAGE_DOC].split("/")))
        if os.path.commonpath([self._root, folder]) != self._root:
            raise self._refuse_image("pasta fora da raiz")
        path = os.path.join(folder, name)
        try:
            info = os.lstat(path)
        except OSError:
            raise self._refuse_image("ausente")
        if stat.S_ISLNK(info.st_mode):
            raise self._refuse_image("link simbolico")
        if not stat.S_ISREG(info.st_mode):
            raise self._refuse_image("nao e arquivo regular")
        if info.st_size > self._image_max_bytes:
            raise self._refuse_image("acima do limite de %d bytes" % self._image_max_bytes)
        return path, info.st_size

    def _refuse_image(self, reason: str) -> ImageNotFound:
        self._log.warning("imagem recusada (motivo=%s)", reason, extra={"action": "DOCS"})
        return ImageNotFound(reason)


def read_chunks(path: str, chunk: int = _IMAGE_CHUNK) -> Iterator[bytes]:
    """Conteúdo do arquivo em blocos, para a resposta em fluxo (o arquivo fecha no fim)."""
    with open(path, "rb") as handle:
        while True:
            block = handle.read(chunk)
            if not block:
                return
            yield block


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


def document(ctx: Mapping[str, Any], key: str, href_for: Callable[[str], str],
             image_base: Optional[str] = None) -> Dict[str, Any]:
    return _service().document(ctx, key, href_for, image_base)


def image(ctx: Mapping[str, Any], name: str) -> Tuple[str, int]:
    return _service().image(ctx, name)
