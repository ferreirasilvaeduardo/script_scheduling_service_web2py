# -*- coding: utf-8 -*-
"""Servico operacional do modulo Upload estilo File Explorer (Fase 2).

Controle em duas camadas:
  1. RBAC: exige funcionalidade UPLOAD_ACCESS (403 Forbidden fora dela);
  2. Flags do diretorio ativo: ALLOW_UPLOAD, ALLOW_DOWNLOAD, ALLOW_DELETE.
Operacoes 100% em disco via sss.platform.upload_area (zero BLOB no banco) e auditadas
em tbsss_audit (UPLOAD_FILE, UPLOAD_MKDIR, UPLOAD_DOWNLOAD, UPLOAD_DELETE).
"""
import datetime
import os
import threading
import time
import zipfile
from typing import Any, BinaryIO, Dict, IO, Iterator, List, Optional, Tuple, cast

from sss.persistence.contracts import repo_upload_dirs
from sss.persistence.repo_errors import RepoNotFound
from sss.platform import upload_area
from sss.services import admin_crud
from sss.services.admin_crud import AccessDenied  # noqa: F401

FEATURE = "UPLOAD_ACCESS"
SEND_BYTES = 262144
_MTIME_MIN = 315705600
_ZIP64_FROM = 1 << 30
MSG_TOO_DEEP = (
    u"O limite é de %d níveis de subpastas; não dá para abrir nem criar pasta além dele."
    % upload_area.MAX_SUBPATH_DEPTH
)


class UploadError(Exception):
    """Erro de operacao no Explorer de Upload (mensagem segura para a tela)."""

    def __init__(self, code: str, message: str, http_status: int = 400) -> None:
        super(UploadError, self).__init__(message)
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
        self._parts: List[bytes] = []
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
        for full_path, rel_name in upload_area.tree_files(root, subpath):
            parent_dir = os.path.dirname(full_path)
            base_name = os.path.basename(full_path)
            try:
                handle, size = upload_area.open_file(parent_dir, None, base_name)
            except upload_area.AreaError:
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


class UploadExplorerService(object):
    """Servico do explorador de arquivos de Upload (tbsss_upload_dirs)."""

    def __init__(self, repo: Any, shared_base_dir: str, max_bytes: int, log: Any) -> None:
        self._repo = repo
        self._shared_base_dir = shared_base_dir
        self._max_bytes = int(max_bytes)
        self._log = log

    def set_max_bytes(self, max_bytes: int) -> None:
        """Limite de um envio em bytes (CR-040 C7: vem de tbsss_settings, relido sem reiniciar)."""
        self._max_bytes = int(max_bytes)

    def _resolve_root(self, row: Dict[str, Any]) -> str:
        raw = str(row["path"]).strip()
        if os.path.isabs(raw):
            return os.path.normpath(raw)
        return os.path.normpath(os.path.join(self._shared_base_dir, raw))

    def _active_dir(self, dir_id: Any) -> Tuple[Dict[str, Any], str]:
        try:
            uid = int(str(dir_id).strip())
        except (TypeError, ValueError):
            raise RepoNotFound("diretorio invalido")
        row = self._repo.get(uid)
        if row is None or row.get("active") != "Y":
            raise RepoNotFound("diretorio de upload nao encontrado ou inativo")
        return row, self._resolve_root(row)

    def _audit(
        self,
        ctx: Dict[str, Any],
        ip: str,
        dir_row: Dict[str, Any],
        action: str,
        detail: str,
    ) -> None:
        self._repo.register_operation_audit(
            dir_row["id"], ctx["login"], ip, action, detail[:1000]
        )

    def browse(
        self,
        ctx: Dict[str, Any],
        dir_id: Any = None,
        subpath: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Retorna estado do File Explorer para o diretorio ativo selecionado e subpath."""
        admin_crud.require_feature(ctx, FEATURE)
        active_dirs = self._repo.list_active()
        if not active_dirs:
            return {
                "directories": [],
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
            }

        if dir_id not in (None, ""):
            selected, root = self._active_dir(dir_id)
        else:
            selected = cast(Dict[str, Any], active_dirs[0])
            root = self._resolve_root(selected)

        try:
            parts = upload_area.normalize_subpath(subpath)
            raw_folders, raw_files = upload_area.list_dir(root, "/".join(parts))
            dir_error = None
        except upload_area.PathNotFound:
            if subpath:
                raise RepoNotFound("subpasta nao encontrada")
            parts = ()
            raw_folders, raw_files = [], []
            dir_error = (
                u"O diretório físico cadastrado (%s) não está acessível no servidor." % root
            )
        except upload_area.PermissionDenied:
            parts = ()
            raw_folders, raw_files = [], []
            dir_error = u"Sem permissão de leitura no diretório físico (%s)." % root
        except upload_area.DepthExceeded:
            raise UploadError("TOO_DEEP", MSG_TOO_DEEP, 400)
        except upload_area.AreaError:
            raise UploadError(
                "INVALID_PATH", u"Caminho inválido ou fora do diretório autorizado.", 400
            )

        norm_subpath = "/".join(parts)
        breadcrumbs = [{"label": selected["name"], "subpath": ""}]
        acc: List[str] = []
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

        return {
            "directories": active_dirs,
            "selected": selected,
            "subpath": norm_subpath,
            "parent_subpath": parent_subpath,
            "breadcrumbs": breadcrumbs,
            "folders": folders,
            "files": files,
            "can_upload": selected["allow_upload"] == "Y" and dir_error is None,
            "can_download": selected["allow_download"] == "Y" and dir_error is None,
            "can_delete": selected["allow_delete"] == "Y" and dir_error is None,
            "max_size_mb": self._max_bytes // (1024 * 1024),
            "dir_error": dir_error,
        }

    def create_folder(
        self,
        ctx: Dict[str, Any],
        ip: str,
        dir_id: Any,
        subpath: Optional[str],
        folder_name: str,
    ) -> str:
        """Cria uma nova subpasta no diretorio selecionado (exige ALLOW_UPLOAD = 'Y')."""
        admin_crud.require_feature(ctx, FEATURE)
        row, root = self._active_dir(dir_id)
        if row["allow_upload"] != "Y":
            raise AccessDenied(
                u"Este diretório não permite criação de pastas nem envio de arquivos."
            )
        try:
            parts = upload_area.normalize_subpath(subpath)
            clean_name = upload_area.validate_entry_name(folder_name)
            upload_area.create_folder(root, "/".join(parts), clean_name)
        except upload_area.FileExists:
            raise UploadError(
                "EXISTS", u"Já existe um item com o nome '%s' nesta pasta." % folder_name, 409
            )
        except upload_area.InvalidName:
            raise UploadError(
                "INVALID_NAME",
                u"Nome de pasta inválido. Não use '/', '\\', '..' ou caracteres de controle.",
                400,
            )
        except upload_area.PermissionDenied:
            raise UploadError("NO_WRITE", u"Sem permissão de escrita no sistema de arquivos.", 403)
        except upload_area.DepthExceeded:
            raise UploadError("TOO_DEEP", MSG_TOO_DEEP, 400)
        except upload_area.AreaError:
            raise UploadError(
                "INVALID_PATH", u"Caminho inválido ou fora do diretório autorizado.", 400
            )

        rel = "/".join(list(parts) + [clean_name])
        detail = u"dir=%s subpath=%s pasta=%s" % (row["code"], "/".join(parts) or ".", clean_name)
        self._audit(ctx, ip, row, repo_upload_dirs.ACTION_UPLOAD_MKDIR, detail)
        return rel

    def upload_file(
        self,
        ctx: Dict[str, Any],
        ip: str,
        dir_id: Any,
        subpath: Optional[str],
        filename: str,
        stream: BinaryIO,
        replace: bool = False,
    ) -> Dict[str, Any]:
        """Grava arquivo atomicamente em disco (.sss_upload_tmp.<uuid> -> os.replace)."""
        admin_crud.require_feature(ctx, FEATURE)
        row, root = self._active_dir(dir_id)
        if row["allow_upload"] != "Y":
            raise AccessDenied(u"Este diretório não permite envio de arquivos.")
        base_name = os.path.basename(str(filename or "").replace("\\", "/")).strip()
        try:
            parts = upload_area.normalize_subpath(subpath)
            clean_name = upload_area.validate_entry_name(base_name)
            size, digest, replaced = upload_area.write_file(
                root, "/".join(parts), clean_name, stream, self._max_bytes, replace=replace
            )
        except upload_area.FileExists as exc:
            msg = (
                u"Já existe um link simbólico quebrado com o nome '%s' nesta pasta. "
                u"Marque 'Substituir se já existir' para removê-lo e gravar o arquivo."
                % base_name
            ) if exc.broken_link else (
                u"O arquivo '%s' já existe nesta pasta. Marque 'Substituir se já existir' "
                u"para sobrescrevê-lo." % base_name
            )
            raise UploadError("FILE_EXISTS", msg, 409)
        except upload_area.TooLarge:
            raise UploadError(
                "TOO_LARGE",
                u"O arquivo excede o limite configurado (%d MiB)."
                % (self._max_bytes // (1024 * 1024)),
                413,
            )
        except upload_area.InvalidName:
            raise UploadError("INVALID_NAME", u"Nome de arquivo inválido.", 400)
        except upload_area.PermissionDenied:
            raise UploadError("NO_WRITE", u"Sem permissão de escrita no diretório destino.", 403)
        except upload_area.AreaError:
            raise UploadError(
                "INVALID_PATH", u"Caminho inválido ou fora do diretório autorizado.", 400
            )

        kind = u"sobrescrita" if replaced else u"novo"
        detail = u"dir=%s subpath=%s arquivo=%s tamanho=%d bytes (%s; sha256=%s)" % (
            row["code"], "/".join(parts) or ".", clean_name, size, kind, digest[:16]
        )
        self._audit(ctx, ip, row, repo_upload_dirs.ACTION_UPLOAD_FILE, detail)
        return {"name": clean_name, "size": size, "sha256": digest, "replaced": replaced}

    def download_file(
        self,
        ctx: Dict[str, Any],
        ip: str,
        dir_id: Any,
        subpath: Optional[str],
        filename: str,
    ) -> Tuple[str, int, Iterator[bytes]]:
        """Download individual de arquivo regular (exige ALLOW_DOWNLOAD = 'Y')."""
        admin_crud.require_feature(ctx, FEATURE)
        row, root = self._active_dir(dir_id)
        if row["allow_download"] != "Y":
            raise AccessDenied(u"Este diretório não permite download de arquivos.")
        try:
            parts = upload_area.normalize_subpath(subpath)
            clean_name = upload_area.validate_entry_name(filename)
            handle, size = upload_area.open_file(root, "/".join(parts), clean_name)
        except upload_area.PathNotFound:
            raise RepoNotFound("arquivo nao encontrado")
        except upload_area.AreaError:
            raise UploadError(
                "INVALID_PATH", u"Caminho inválido ou fora do diretório autorizado.", 400
            )

        detail = u"dir=%s subpath=%s arquivo=%s tamanho=%d bytes" % (
            row["code"], "/".join(parts) or ".", clean_name, size
        )
        self._audit(ctx, ip, row, repo_upload_dirs.ACTION_UPLOAD_DOWNLOAD, detail)
        return clean_name, size, _file_chunks(handle)

    def download_zip(
        self,
        ctx: Dict[str, Any],
        ip: str,
        dir_id: Any,
        subpath: Optional[str],
    ) -> Tuple[str, Iterator[bytes]]:
        """Download compactado .zip de subpasta ou raiz (exige ALLOW_DOWNLOAD = 'Y')."""
        admin_crud.require_feature(ctx, FEATURE)
        row, root = self._active_dir(dir_id)
        if row["allow_download"] != "Y":
            raise AccessDenied(u"Este diretório não permite download de pastas.")
        try:
            parts = upload_area.normalize_subpath(subpath)
            target, _p = upload_area.resolve_target(root, "/".join(parts))
            if not os.path.isdir(target):
                raise RepoNotFound("pasta nao encontrada")
        except upload_area.PathNotFound:
            raise RepoNotFound("pasta nao encontrada")
        except upload_area.AreaError:
            raise UploadError(
                "INVALID_PATH", u"Caminho inválido ou fora do diretório autorizado.", 400
            )

        norm = "/".join(parts)
        detail = u"dir=%s subpath=%s arquivo=zip_pasta tamanho=0 bytes" % (
            row["code"], norm or ".",
        )
        self._audit(ctx, ip, row, repo_upload_dirs.ACTION_UPLOAD_DOWNLOAD, detail)
        label = "_".join([row["code"].lower()] + list(parts)) if parts else row["code"].lower()
        return "%s.zip" % label, _zip_stream(root, norm)

    def delete_entry(
        self,
        ctx: Dict[str, Any],
        ip: str,
        dir_id: Any,
        subpath: Optional[str],
        name: str,
    ) -> Dict[str, Any]:
        """Exclui arquivo regular ou subpasta (exige ALLOW_DELETE = 'Y')."""
        admin_crud.require_feature(ctx, FEATURE)
        row, root = self._active_dir(dir_id)
        if row["allow_delete"] != "Y":
            raise AccessDenied(u"Este diretório não permite exclusão de arquivos ou pastas.")
        try:
            parts = upload_area.normalize_subpath(subpath)
            clean_name = upload_area.validate_entry_name(name)
            was_dir, size = upload_area.delete_entry(root, "/".join(parts), clean_name)
        except upload_area.PathNotFound:
            raise RepoNotFound("item nao encontrado")
        except upload_area.InvalidName:
            raise UploadError("INVALID_NAME", u"Nome de item inválido.", 400)
        except upload_area.AreaError:
            raise UploadError("INVALID_PATH", u"Caminho inválido ou operação não permitida.", 400)

        kind = "pasta" if was_dir else "arquivo"
        detail = u"dir=%s subpath=%s %s=%s tamanho=%d bytes" % (
            row["code"], "/".join(parts) or ".", kind, clean_name, size
        )
        self._audit(ctx, ip, row, repo_upload_dirs.ACTION_UPLOAD_DELETE, detail)
        return {"name": clean_name, "was_dir": was_dir, "size": size}


_default = None  # type: Optional[UploadExplorerService]
_default_lock = threading.Lock()


def _service() -> UploadExplorerService:
    global _default
    with _default_lock:
        if _default is None:
            from sss.config import app_context, sss_config, sss_logging
            from sss.persistence import repo_factory
            cfg = app_context.require_config()
            _default = UploadExplorerService(
                repo=repo_factory.get("upload_dirs"),
                shared_base_dir=cfg.storage.shared_base_dir,
                max_bytes=sss_config.upload_max_size_bytes(cfg),
                log=sss_logging.get_logger("sss_web", cfg),
            )
        else:
            # CR-040 C7 (D-C7c): limite em vigor (tbsss_settings), relido sem reiniciar o web.
            from sss.config import app_context, sss_config
            _default.set_max_bytes(sss_config.upload_max_size_bytes(app_context.require_config()))
        return _default


def reset_default() -> None:
    """Descarta o singleton padrao (uso em testes)."""
    global _default
    with _default_lock:
        _default = None


def browse(
    ctx: Dict[str, Any],
    dir_id: Any = None,
    subpath: Optional[str] = None,
) -> Dict[str, Any]:
    """Navega em um diretorio de Upload (servico padrao)."""
    return _service().browse(ctx, dir_id=dir_id, subpath=subpath)


def create_folder(ctx: Dict[str, Any], ip: str, dir_id: Any,
                  subpath: Optional[str], folder_name: str) -> str:
    """Cria nova subpasta (servico padrao)."""
    return _service().create_folder(ctx, ip, dir_id, subpath, folder_name)


def upload_file(ctx: Dict[str, Any], ip: str, dir_id: Any, subpath: Optional[str],
                filename: str, stream: BinaryIO, replace: bool = False) -> Dict[str, Any]:
    """Envia arquivo em streaming atomico para disco (servico padrao)."""
    return _service().upload_file(ctx, ip, dir_id, subpath, filename, stream, replace=replace)


def download_file(ctx: Dict[str, Any], ip: str, dir_id: Any, subpath: Optional[str],
                  filename: str) -> Tuple[str, int, Iterator[bytes]]:
    """Baixa um arquivo individual (servico padrao)."""
    return _service().download_file(ctx, ip, dir_id, subpath, filename)


def download_zip(ctx: Dict[str, Any], ip: str, dir_id: Any,
                 subpath: Optional[str]) -> Tuple[str, Iterator[bytes]]:
    """Baixa pasta compactada em ZIP (servico padrao)."""
    return _service().download_zip(ctx, ip, dir_id, subpath)


def delete_entry(ctx: Dict[str, Any], ip: str, dir_id: Any,
                 subpath: Optional[str], name: str) -> Dict[str, Any]:
    """Exclui arquivo ou subpasta (servico padrao)."""
    return _service().delete_entry(ctx, ip, dir_id, subpath, name)
