# -*- coding: utf-8 -*-
"""Servico operacional do explorador de Entradas de Scripts (<input_base_dir>/script_<id>/).

Controle em duas camadas:
  1. RBAC: exige funcionalidade SCRIPT_INPUT_ACCESS (403 Forbidden fora dela);
  2. Escopo de scripts do perfil: administradores acessam qualquer script ativo; perfis nao
     administradores acessam apenas scripts ativos vinculados ao perfil (404 fora do escopo).

Operacoes 100% em disco via sss.platform.input_area (zero BLOB no banco) e auditadas em
tbsss_audit (entidade 'tbsss_scripts', acoes SCRIPT_INPUT_UPLOAD, SCRIPT_INPUT_MKDIR,
SCRIPT_INPUT_DOWNLOAD e SCRIPT_INPUT_DELETE).
"""
import datetime
import os
import threading
import time
import zipfile
from typing import Any, BinaryIO, Dict, IO, Iterator, List, Optional, Tuple, cast

from sss.persistence.contracts.repo_catalog import DEFAULT_SORT_ORDER
from sss.persistence.repo_errors import RepoNotFound
from sss.platform import input_area
from sss.services import admin_crud
from sss.services.admin_crud import AccessDenied  # noqa: F401

FEATURE = "SCRIPT_INPUT_ACCESS"
AUDIT_ENTITY = "tbsss_scripts"
ACTION_UPLOAD = "SCRIPT_INPUT_UPLOAD"
ACTION_MKDIR = "SCRIPT_INPUT_MKDIR"
ACTION_DOWNLOAD = "SCRIPT_INPUT_DOWNLOAD"
ACTION_DELETE = "SCRIPT_INPUT_DELETE"

SEND_BYTES = 262144
_CATALOG_PAGE_SIZE = 1000
_MTIME_MIN = 315705600
_ZIP64_FROM = 1 << 30
MSG_TOO_DEEP = (
    u"O limite é de %d níveis de subpastas; não dá para abrir nem criar pasta além dele."
    % input_area.MAX_SUBPATH_DEPTH
)


class ScriptInputsError(Exception):
    """Erro de operacao no explorador de Entradas de Scripts (mensagem segura para a tela)."""

    def __init__(self, code: str, message: str, http_status: int = 400) -> None:
        super(ScriptInputsError, self).__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


def format_size(size_bytes: int) -> str:
    """Formata tamanho em bytes de forma legivel (B, KiB, MiB, GiB)."""
    val = float(max(0, int(size_bytes)))
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if val < 1024.0 or unit == "TiB":
            if unit == "B":
                return "%d B" % int(val)
            return "%.1f %s" % (val, unit)
        val /= 1024.0
    return "%d B" % int(size_bytes)


def _format_mtime(ts: float) -> str:
    return datetime.datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d %H:%M:%S")


def _file_chunks(handle: BinaryIO) -> Iterator[bytes]:
    with handle:
        while True:
            part = handle.read(SEND_BYTES)
            if not part:
                return
            yield part


class _Collector(object):
    """Buffer sem seek para montar ZIP em streaming."""

    def __init__(self) -> None:
        self._parts = []  # type: List[bytes]
        self._written = 0

    def write(self, data: bytes) -> int:
        self._parts.append(bytes(data))
        self._written += len(data)
        return len(data)

    def tell(self) -> int:
        return self._written

    def flush(self) -> None:
        return None

    def take(self) -> bytes:
        data, self._parts = b"".join(self._parts), []
        return data


def _zip_stream(root: str, subpath: Optional[str]) -> Iterator[bytes]:
    """Gera ZIP em streaming para os arquivos regulares sob root/subpath."""
    out = _Collector()
    with zipfile.ZipFile(cast(IO[bytes], out), "w", zipfile.ZIP_DEFLATED) as zf:
        for _full_path, rel_name in input_area.tree_files(root, subpath):
            rel_parent = os.path.dirname(rel_name).replace(os.sep, "/")
            base_name = os.path.basename(rel_name)
            parts = [p for p in (subpath or "", rel_parent) if p]
            file_subpath = "/".join(parts) if parts else None
            try:
                handle, size = input_area.open_file(root, file_subpath, base_name)
            except input_area.InputAreaError:
                continue
            with handle:
                mtime = max(os.fstat(handle.fileno()).st_mtime, _MTIME_MIN)
                info = zipfile.ZipInfo(rel_name, time.localtime(mtime)[:6])
                info.compress_type = zipfile.ZIP_DEFLATED
                with zf.open(info, "w", force_zip64=size >= _ZIP64_FROM) as dst:
                    while True:
                        chunk = handle.read(SEND_BYTES)
                        if not chunk:
                            break
                        dst.write(chunk)
                        data = out.take()
                        if data:
                            yield data
            data = out.take()
            if data:
                yield data
    data = out.take()
    if data:
        yield data


def _script_sort_key(script: Dict[str, Any]) -> Tuple[int, str, int]:
    order = script.get("sort_order")
    order_int = int(order) if order is not None else int(DEFAULT_SORT_ORDER)
    return (order_int, str(script.get("name") or "").lower(), int(script["id"]))


class ScriptInputsService(object):
    """Servico do explorador de entradas exclusivas por script (script_<id>)."""

    def __init__(
        self,
        catalog: Any,
        audit: Any,
        input_base_dir: str,
        max_bytes: int,
        log: Any,
    ) -> None:
        self._catalog = catalog
        self._audit_repo = audit
        self._input_base_dir = input_base_dir
        self._max_bytes = int(max_bytes)
        self._log = log

    def set_max_bytes(self, max_bytes: int) -> None:
        """Limite de um envio em bytes (tbsss_settings, relido sem reiniciar o web)."""
        self._max_bytes = int(max_bytes)

    def _all_active_scripts(self) -> List[Dict[str, Any]]:
        collected = []  # type: List[Dict[str, Any]]
        page = 1
        while True:
            res = self._catalog.scripts_list(filters={}, page=page, size=_CATALOG_PAGE_SIZE)
            items = list(res.get("items") or [])
            if not items:
                break
            collected.extend(items)
            total = int(res.get("total") or 0)
            if len(collected) >= total or len(items) < _CATALOG_PAGE_SIZE:
                break
            page += 1
        return [s for s in collected if s.get("active") == "Y"]

    def _allowed_scripts(self, ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
        is_admin = ctx.get("is_admin") is True
        allowed_ids = set(ctx.get("scripts") or ())
        scripts = [
            s for s in self._all_active_scripts()
            if is_admin or s["id"] in allowed_ids
        ]
        scripts.sort(key=_script_sort_key)
        return scripts

    def _require_script(self, ctx: Dict[str, Any], script_id: Any) -> Dict[str, Any]:
        admin_crud.require_feature(ctx, FEATURE)
        try:
            sid = int(str(script_id).strip())
        except (TypeError, ValueError):
            raise RepoNotFound("script invalido")
        if sid <= 0:
            raise RepoNotFound("script invalido")
        is_admin = ctx.get("is_admin") is True
        if not is_admin and sid not in set(ctx.get("scripts") or ()):
            raise RepoNotFound("script fora do escopo do perfil")
        row = self._catalog.scripts_get(sid)
        if row is None or row.get("active") != "Y":
            raise RepoNotFound("script nao encontrado ou inativo")
        return cast(Dict[str, Any], row)

    def _ensure_root(self, script: Dict[str, Any]) -> str:
        root, _created = input_area.ensure_script_input_dir(self._input_base_dir, script["id"])
        return root

    def _audit(
        self,
        ctx: Dict[str, Any],
        ip: str,
        script: Dict[str, Any],
        action: str,
        detail: str,
    ) -> None:
        self._audit_repo.register(
            actor=ctx["login"],
            ip=ip,
            action=action,
            entity=AUDIT_ENTITY,
            entity_id=script["id"],
            detail=detail[:1000],
        )

    def browse(
        self,
        ctx: Dict[str, Any],
        script_id: Any = None,
        subpath: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Retorna estado do explorador de entradas para o script selecionado e subpath."""
        admin_crud.require_feature(ctx, FEATURE)
        scripts = self._allowed_scripts(ctx)
        if script_id not in (None, ""):
            selected = self._require_script(ctx, script_id)
        elif not scripts:
            return {
                "scripts": [],
                "selected": None,
                "subpath": "",
                "parent_subpath": None,
                "breadcrumbs": [],
                "folders": [],
                "files": [],
                "can_upload": False,
                "can_download": False,
                "can_delete": False,
                "max_size_mb": self._max_bytes // (1024 * 1024),
                "dir_error": None,
                "input_dir_name": None,
                "input_dir_path": None,
            }
        else:
            selected = scripts[0]

        try:
            parts = input_area.normalize_subpath(subpath)
        except input_area.DepthExceeded:
            raise ScriptInputsError("TOO_DEEP", MSG_TOO_DEEP, 400)
        except input_area.InputAreaError:
            raise ScriptInputsError(
                "INVALID_PATH", u"Caminho inválido ou fora do diretório autorizado.", 400
            )

        dir_name = input_area.script_dir_name(selected["id"])
        try:
            expected_path = input_area.script_input_path(self._input_base_dir, selected["id"])
        except input_area.InputAreaError:
            expected_path = None

        dir_error = None  # type: Optional[str]
        raw_folders = []  # type: List[input_area.Entry]
        raw_files = []  # type: List[input_area.Entry]
        resolved_root = expected_path

        try:
            root = self._ensure_root(selected)
            resolved_root = root
            raw_folders, raw_files = input_area.list_dir(root, "/".join(parts))
        except input_area.PathNotFound:
            if parts:
                raise RepoNotFound("subpasta nao encontrada")
            dir_error = (
                u"O diretório de entrada (%s) não está acessível no servidor."
                % (expected_path or dir_name)
            )
        except input_area.PermissionDenied:
            dir_error = (
                u"Sem permissão de leitura no diretório de entrada (%s)."
                % (expected_path or dir_name)
            )
        except input_area.DepthExceeded:
            raise ScriptInputsError("TOO_DEEP", MSG_TOO_DEEP, 400)
        except input_area.InputAreaError:
            if parts:
                raise ScriptInputsError(
                    "INVALID_PATH", u"Caminho inválido ou fora do diretório autorizado.", 400
                )
            self._log.warning(
                "diretorio de entrada do script #%d invalido ou restrito: %s",
                selected["id"], expected_path or dir_name,
            )
            dir_error = (
                u"Não foi possível preparar o diretório de entrada (%s)."
                % (expected_path or dir_name)
            )
        except OSError:
            self._log.exception(
                "falha de disco ao preparar diretorio de entrada do script #%d",
                selected["id"],
            )
            dir_error = (
                u"Não foi possível acessar o diretório de entrada (%s) no servidor."
                % (expected_path or dir_name)
            )

        norm_subpath = "/".join(parts)
        breadcrumbs = [{"label": dir_name, "subpath": ""}]
        acc = []  # type: List[str]
        for seg in parts:
            acc.append(seg)
            breadcrumbs.append({"label": seg, "subpath": "/".join(acc)})
        parent_subpath = "/".join(parts[:-1]) if parts else None

        folders = [{
            "name": e.name,
            "subpath": "/".join(list(parts) + [e.name]),
            "mtime": _format_mtime(e.mtime),
            "is_link": e.is_link,
        } for e in raw_folders]
        files = [{
            "name": e.name,
            "size": e.size,
            "size_label": format_size(e.size),
            "mtime": _format_mtime(e.mtime),
            "is_link": e.is_link,
        } for e in raw_files]

        ready = dir_error is None
        return {
            "scripts": scripts,
            "selected": selected,
            "subpath": norm_subpath,
            "parent_subpath": parent_subpath,
            "breadcrumbs": breadcrumbs,
            "folders": folders,
            "files": files,
            "can_upload": ready,
            "can_download": ready,
            "can_delete": ready,
            "max_size_mb": self._max_bytes // (1024 * 1024),
            "dir_error": dir_error,
            "input_dir_name": dir_name,
            "input_dir_path": resolved_root,
        }

    def create_folder(
        self,
        ctx: Dict[str, Any],
        ip: str,
        script_id: Any,
        subpath: Optional[str],
        folder_name: str,
    ) -> str:
        """Cria uma nova subpasta em script_<id>/subpath."""
        script = self._require_script(ctx, script_id)
        try:
            parts = input_area.normalize_subpath(subpath)
            clean_name = input_area.validate_entry_name(folder_name)
            root = self._ensure_root(script)
            input_area.create_folder(root, "/".join(parts), clean_name)
        except input_area.FileExists:
            raise ScriptInputsError(
                "EXISTS", u"Já existe um item com o nome '%s' nesta pasta." % folder_name, 409
            )
        except input_area.InvalidName:
            raise ScriptInputsError(
                "INVALID_NAME",
                u"Nome de pasta inválido. Não use '/', '\\', '..' ou caracteres de controle.",
                400,
            )
        except input_area.PermissionDenied:
            raise ScriptInputsError(
                "NO_WRITE", u"Sem permissão de escrita no sistema de arquivos.", 403
            )
        except input_area.DepthExceeded:
            raise ScriptInputsError("TOO_DEEP", MSG_TOO_DEEP, 400)
        except input_area.PathNotFound:
            raise RepoNotFound("pasta pai nao encontrada")
        except input_area.InputAreaError:
            raise ScriptInputsError(
                "INVALID_PATH", u"Caminho inválido ou fora do diretório autorizado.", 400
            )
        except OSError:
            self._log.exception(
                "falha de disco ao criar subpasta de entrada no script #%d", script["id"]
            )
            raise ScriptInputsError(
                "IO_ERROR", u"Não foi possível criar a pasta no servidor.", 500
            )

        rel = "/".join(list(parts) + [clean_name])
        dir_name = input_area.script_dir_name(script["id"])
        detail = u"dir=%s script=%s subpath=%s pasta=%s" % (
            dir_name, script["name"], "/".join(parts) or ".", clean_name
        )
        self._audit(ctx, ip, script, ACTION_MKDIR, detail)
        return rel

    def upload_file(
        self,
        ctx: Dict[str, Any],
        ip: str,
        script_id: Any,
        subpath: Optional[str],
        filename: str,
        stream: BinaryIO,
        replace: bool = False,
    ) -> Dict[str, Any]:
        """Grava arquivo atomicamente em script_<id> (.sss_upload_tmp.<uuid> -> os.replace)."""
        script = self._require_script(ctx, script_id)
        base_name = os.path.basename(str(filename or "").replace("\\", "/")).strip()
        try:
            parts = input_area.normalize_subpath(subpath)
            clean_name = input_area.validate_entry_name(base_name)
            root = self._ensure_root(script)
            size, digest, replaced = input_area.write_file(
                root, "/".join(parts), clean_name, stream, self._max_bytes, replace=replace
            )
        except input_area.FileExists:
            msg = (
                u"O arquivo '%s' já existe nesta pasta. Marque 'Substituir se já existir' "
                u"para sobrescrevê-lo." % base_name
            )
            raise ScriptInputsError("FILE_EXISTS", msg, 409)
        except input_area.TooLarge:
            raise ScriptInputsError(
                "TOO_LARGE",
                u"O arquivo excede o limite configurado (%d MiB)."
                % (self._max_bytes // (1024 * 1024)),
                413,
            )
        except input_area.InvalidName:
            raise ScriptInputsError("INVALID_NAME", u"Nome de arquivo inválido.", 400)
        except input_area.PermissionDenied:
            raise ScriptInputsError(
                "NO_WRITE", u"Sem permissão de escrita no diretório destino.", 403
            )
        except input_area.DepthExceeded:
            raise ScriptInputsError("TOO_DEEP", MSG_TOO_DEEP, 400)
        except input_area.PathNotFound:
            raise RepoNotFound("pasta de destino nao encontrada")
        except input_area.InputAreaError:
            raise ScriptInputsError(
                "INVALID_PATH", u"Caminho inválido ou fora do diretório autorizado.", 400
            )
        except OSError:
            self._log.exception(
                "falha de disco ao gravar arquivo de entrada no script #%d", script["id"]
            )
            raise ScriptInputsError(
                "IO_ERROR", u"Não foi possível gravar o arquivo no servidor.", 500
            )

        kind = u"sobrescrita" if replaced else u"novo"
        dir_name = input_area.script_dir_name(script["id"])
        detail = u"dir=%s script=%s subpath=%s arquivo=%s tamanho=%d bytes (%s; sha256=%s)" % (
            dir_name, script["name"], "/".join(parts) or ".", clean_name, size, kind, digest[:16]
        )
        self._audit(ctx, ip, script, ACTION_UPLOAD, detail)
        return {"name": clean_name, "size": size, "sha256": digest, "replaced": replaced}

    def download_file(
        self,
        ctx: Dict[str, Any],
        ip: str,
        script_id: Any,
        subpath: Optional[str],
        filename: str,
    ) -> Tuple[str, int, Iterator[bytes]]:
        """Download individual de arquivo regular em script_<id>/subpath."""
        script = self._require_script(ctx, script_id)
        try:
            parts = input_area.normalize_subpath(subpath)
            clean_name = input_area.validate_entry_name(filename)
            root = self._ensure_root(script)
            handle, size = input_area.open_file(root, "/".join(parts), clean_name)
        except input_area.PathNotFound:
            raise RepoNotFound("arquivo nao encontrado")
        except input_area.PermissionDenied:
            raise ScriptInputsError(
                "NO_READ", u"Sem permissão de leitura no arquivo solicitado.", 403
            )
        except input_area.DepthExceeded:
            raise ScriptInputsError("TOO_DEEP", MSG_TOO_DEEP, 400)
        except input_area.InputAreaError:
            raise ScriptInputsError(
                "INVALID_PATH", u"Caminho inválido ou fora do diretório autorizado.", 400
            )
        except OSError:
            self._log.exception(
                "falha de disco ao ler arquivo de entrada do script #%d", script["id"]
            )
            raise ScriptInputsError(
                "IO_ERROR", u"Não foi possível ler o arquivo no servidor.", 500
            )

        dir_name = input_area.script_dir_name(script["id"])
        detail = u"dir=%s script=%s subpath=%s arquivo=%s tamanho=%d bytes" % (
            dir_name, script["name"], "/".join(parts) or ".", clean_name, size
        )
        self._audit(ctx, ip, script, ACTION_DOWNLOAD, detail)
        return clean_name, size, _file_chunks(handle)

    def download_zip(
        self,
        ctx: Dict[str, Any],
        ip: str,
        script_id: Any,
        subpath: Optional[str],
    ) -> Tuple[str, Iterator[bytes]]:
        """Download compactado .zip de script_<id> ou de uma subpasta."""
        script = self._require_script(ctx, script_id)
        try:
            parts = input_area.normalize_subpath(subpath)
            root = self._ensure_root(script)
            target, _p = input_area.resolve_target(root, "/".join(parts))
            if not os.path.isdir(target):
                raise RepoNotFound("pasta nao encontrada")
        except input_area.PathNotFound:
            raise RepoNotFound("pasta nao encontrada")
        except input_area.DepthExceeded:
            raise ScriptInputsError("TOO_DEEP", MSG_TOO_DEEP, 400)
        except input_area.InputAreaError:
            raise ScriptInputsError(
                "INVALID_PATH", u"Caminho inválido ou fora do diretório autorizado.", 400
            )
        except OSError:
            self._log.exception(
                "falha de disco ao compactar pasta de entrada do script #%d", script["id"]
            )
            raise ScriptInputsError(
                "IO_ERROR", u"Não foi possível preparar o download da pasta.", 500
            )

        norm = "/".join(parts)
        dir_name = input_area.script_dir_name(script["id"])
        detail = u"dir=%s script=%s subpath=%s arquivo=zip_pasta tamanho=0 bytes" % (
            dir_name, script["name"], norm or ".",
        )
        self._audit(ctx, ip, script, ACTION_DOWNLOAD, detail)
        label = "_".join([dir_name] + list(parts)) if parts else dir_name
        return "%s.zip" % label, _zip_stream(root, norm)

    def delete_entry(
        self,
        ctx: Dict[str, Any],
        ip: str,
        script_id: Any,
        subpath: Optional[str],
        name: str,
    ) -> Dict[str, Any]:
        """Exclui arquivo regular ou subpasta dentro de script_<id>/subpath."""
        script = self._require_script(ctx, script_id)
        try:
            parts = input_area.normalize_subpath(subpath)
            clean_name = input_area.validate_entry_name(name)
            root = self._ensure_root(script)
            was_dir, size = input_area.delete_entry(root, "/".join(parts), clean_name)
        except input_area.PathNotFound:
            raise RepoNotFound("item nao encontrado")
        except input_area.InvalidName:
            raise ScriptInputsError("INVALID_NAME", u"Nome de item inválido.", 400)
        except input_area.PermissionDenied:
            raise ScriptInputsError(
                "NO_WRITE", u"Sem permissão para excluir o item.", 403
            )
        except input_area.DepthExceeded:
            raise ScriptInputsError("TOO_DEEP", MSG_TOO_DEEP, 400)
        except input_area.InputAreaError:
            raise ScriptInputsError(
                "INVALID_PATH", u"Caminho inválido ou operação não permitida.", 400
            )
        except OSError:
            self._log.exception(
                "falha de disco ao excluir item de entrada no script #%d", script["id"]
            )
            raise ScriptInputsError(
                "IO_ERROR", u"Não foi possível excluir o item no servidor.", 500
            )

        kind = "pasta" if was_dir else "arquivo"
        dir_name = input_area.script_dir_name(script["id"])
        detail = u"dir=%s script=%s subpath=%s %s=%s tamanho=%d bytes" % (
            dir_name, script["name"], "/".join(parts) or ".", kind, clean_name, size
        )
        self._audit(ctx, ip, script, ACTION_DELETE, detail)
        return {"name": clean_name, "was_dir": was_dir, "size": size}


_default = None  # type: Optional[ScriptInputsService]
_default_lock = threading.Lock()


def _service() -> ScriptInputsService:
    global _default
    with _default_lock:
        if _default is None:
            from sss.config import app_context, sss_config, sss_logging
            from sss.persistence import repo_factory
            cfg = app_context.require_config()
            _default = ScriptInputsService(
                catalog=repo_factory.get("catalog"),
                audit=repo_factory.get("audit"),
                input_base_dir=sss_config.web_input_base_dir(cfg),
                max_bytes=sss_config.upload_max_size_bytes(cfg),
                log=sss_logging.get_logger("sss_web", cfg),
            )
        else:
            from sss.config import app_context, sss_config
            _default.set_max_bytes(
                sss_config.upload_max_size_bytes(app_context.require_config())
            )
        return _default


def reset_default() -> None:
    """Descarta o singleton padrao (uso em testes)."""
    global _default
    with _default_lock:
        _default = None


def browse(
    ctx: Dict[str, Any],
    script_id: Any = None,
    subpath: Optional[str] = None,
) -> Dict[str, Any]:
    """Navega na pasta de entrada do script (servico padrao)."""
    return _service().browse(ctx, script_id=script_id, subpath=subpath)


def create_folder(
    ctx: Dict[str, Any],
    ip: str,
    script_id: Any,
    subpath: Optional[str],
    folder_name: str,
) -> str:
    """Cria subpasta na pasta de entrada do script (servico padrao)."""
    return _service().create_folder(ctx, ip, script_id, subpath, folder_name)


def upload_file(
    ctx: Dict[str, Any],
    ip: str,
    script_id: Any,
    subpath: Optional[str],
    filename: str,
    stream: BinaryIO,
    replace: bool = False,
) -> Dict[str, Any]:
    """Envia arquivo em streaming atomico para a pasta de entrada do script."""
    return _service().upload_file(
        ctx, ip, script_id, subpath, filename, stream, replace=replace
    )


def download_file(
    ctx: Dict[str, Any],
    ip: str,
    script_id: Any,
    subpath: Optional[str],
    filename: str,
) -> Tuple[str, int, Iterator[bytes]]:
    """Baixa um arquivo individual da pasta de entrada do script."""
    return _service().download_file(ctx, ip, script_id, subpath, filename)


def download_zip(
    ctx: Dict[str, Any],
    ip: str,
    script_id: Any,
    subpath: Optional[str],
) -> Tuple[str, Iterator[bytes]]:
    """Baixa pasta de entrada compactada em ZIP."""
    return _service().download_zip(ctx, ip, script_id, subpath)


def delete_entry(
    ctx: Dict[str, Any],
    ip: str,
    script_id: Any,
    subpath: Optional[str],
    name: str,
) -> Dict[str, Any]:
    """Exclui arquivo ou subpasta da pasta de entrada do script."""
    return _service().delete_entry(ctx, ip, script_id, subpath, name)
