# -*- coding: utf-8 -*-
"""Servico operacional do modulo Arquivos de Scripts (MANAGE_SCRIPT_FILES).

Gerencia arquivos, pastas, links simbolicos e versoes de backup (.bkp/) diretamente
em script_base_dir (por padrao scripts_ambiente/) via sss.platform.script_area,
cruzando vinculos com o catalogo de scripts (RepoCatalog) e auditando alteracoes e
downloads em tbsss_audit (entidade 'scripts_ambiente').
"""
import datetime
import os
import threading
import time
import zipfile
from typing import Any, BinaryIO, Dict, IO, Iterator, List, Optional, Tuple, cast

from sss.core import rbac
from sss.persistence.repo_errors import RepoNotFound
from sss.platform import path_guard, script_area
from sss.services import admin_crud
from sss.services.admin_crud import AccessDenied  # noqa: F401

FEATURE = "MANAGE_SCRIPT_FILES"
AUDIT_ENTITY = "scripts_ambiente"
ACTION_UPLOAD = "SCRIPT_FILE_UPLOAD"
ACTION_MKDIR = "SCRIPT_FILE_MKDIR"
ACTION_DOWNLOAD = "SCRIPT_FILE_DOWNLOAD"
ACTION_DELETE = "SCRIPT_FILE_DELETE"
ACTION_RESTORE = "SCRIPT_FILE_RESTORE"

SEND_BYTES = 262144
_CATALOG_PAGE_SIZE = 1000
_MTIME_MIN = 315705600
_ZIP64_FROM = 1 << 30
_EXT_INTERPRETER = {".py": "python3", ".sh": "bash"}


class ScriptFileError(Exception):
    """Erro de operacao em Arquivos de Scripts (mensagem segura para a tela)."""

    def __init__(
        self,
        code: str,
        message: str,
        http_status: int = 400,
        conflicts: Optional[List[str]] = None,
    ) -> None:
        super(ScriptFileError, self).__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.conflicts = conflicts or []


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


def _suggest_interpreter(filename: str) -> str:
    _stem, ext = os.path.splitext(filename.lower())
    return _EXT_INTERPRETER.get(ext, "")


def _file_chunks(handle: BinaryIO) -> Iterator[bytes]:
    with handle:
        while True:
            part = handle.read(SEND_BYTES)
            if not part:
                return
            yield part


class _Collector(object):
    """Buffer em memoria por chunk para montar ZIP em streaming sem seek."""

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
    """Gera ZIP em streaming de root/subpath (excluindo .bkp e temporarios)."""
    out = _Collector()
    with zipfile.ZipFile(cast(IO[bytes], out), "w", zipfile.ZIP_DEFLATED) as zf:
        for full_path, rel_name in script_area.iter_zip_entries(root, subpath):
            parent_dir = os.path.dirname(full_path)
            base_name = os.path.basename(full_path)
            try:
                _clean, handle, size = script_area.open_for_read(parent_dir, None, base_name)
            except script_area.ScriptAreaError:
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


def _all_scripts(catalog: Any) -> List[Dict[str, Any]]:
    """Le todo o catalogo de scripts percorrendo todas as paginas."""
    collected = []  # type: List[Dict[str, Any]]
    page = 1
    while True:
        res = catalog.scripts_list(filters={}, page=page, size=_CATALOG_PAGE_SIZE)
        items = list(res.get("items") or [])
        if not items:
            break
        collected.extend(items)
        total = int(res.get("total") or 0)
        if len(collected) >= total or len(items) < _CATALOG_PAGE_SIZE:
            break
        page += 1
    return collected


def _normalize_script_rel(path_file: Optional[str], base_dir: str) -> Optional[str]:
    """Normaliza path_file para caminho relativo a base_dir, ou None se absoluto externo."""
    if not path_file:
        return None
    raw = str(path_file).strip().replace("\\", "/")
    if not raw:
        return None
    if path_guard.is_relative(raw):
        norm = os.path.normpath(raw).replace(os.sep, "/")
        if norm.startswith("./"):
            norm = norm[2:]
        return None if norm in ("", ".") or norm.startswith("..") else norm.strip("/")
    base_norm = os.path.normpath(base_dir)
    base_real = os.path.realpath(base_dir)
    cand_norm = os.path.normpath(raw)
    cand_real = os.path.realpath(raw)
    for cand, root in ((cand_norm, base_norm), (cand_real, base_real)):
        try:
            if os.path.commonpath([cand, root]) == root:
                rel = os.path.relpath(cand, root).replace(os.sep, "/")
                return None if rel in ("", ".") else rel
        except ValueError:
            pass
    return None


def _script_links_map(
    catalog: Any,
    base_dir: str,
) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """Mapeia caminho_rel -> {'active': [...], 'inactive': [...]} em todo RepoCatalog."""
    mapping = {}  # type: Dict[str, Dict[str, List[Dict[str, Any]]]]
    for scr in _all_scripts(catalog):
        rel = _normalize_script_rel(scr.get("path_file"), base_dir)
        if not rel:
            continue
        bucket = mapping.setdefault(rel, {"active": [], "inactive": []})
        entry = {"id": scr["id"], "name": scr["name"]}
        key = "active" if scr.get("active") == "Y" else "inactive"
        bucket[key].append(entry)
    for bucket in mapping.values():
        bucket["active"].sort(key=lambda s: str(s["name"]).lower())
        bucket["inactive"].sort(key=lambda s: str(s["name"]).lower())
    return mapping


def _folder_linked_scripts(
    links_map: Dict[str, Dict[str, List[Dict[str, Any]]]],
    folder_rel: str,
) -> Tuple[List[str], List[str]]:
    """Devolve (nomes_ativos, nomes_inativos) de scripts dentro de folder_rel."""
    prefix = folder_rel.strip("/") + "/"
    active = []  # type: List[str]
    inactive = []  # type: List[str]
    for rel, bucket in links_map.items():
        if rel == folder_rel or rel.startswith(prefix):
            active.extend(str(s["name"]) for s in bucket["active"])
            inactive.extend(str(s["name"]) for s in bucket["inactive"])
    return sorted(set(active)), sorted(set(inactive))


class ScriptFilesService(object):
    """Servico de gerenciamento de arquivos de scripts em disco (scripts_ambiente)."""

    def __init__(
        self,
        catalog: Any,
        audit: Any,
        script_base_dir: str,
        max_bytes: int,
        log: Any,
    ) -> None:
        self._catalog = catalog
        self._audit = audit
        self._script_base_dir = script_base_dir
        self._max_bytes = int(max_bytes)
        self._log = log

    def set_max_bytes(self, max_bytes: int) -> None:
        """Limite de um envio em bytes (CR-040 C7: vem de tbsss_settings, relido sem reiniciar)."""
        self._max_bytes = int(max_bytes)

    def _register_audit(
        self,
        ctx: Dict[str, Any],
        ip: str,
        action: str,
        detail: str,
    ) -> None:
        self._audit.register(
            actor=ctx["login"],
            ip=ip,
            action=action,
            entity=AUDIT_ENTITY,
            entity_id=None,
            detail=detail[:1000],
        )

    def _map_area_error(self, exc: Exception, name: str = "") -> ScriptFileError:
        if isinstance(exc, script_area.TooLarge):
            return ScriptFileError(
                "TOO_LARGE",
                u"O arquivo '%s' excede o limite configurado (%d MiB)."
                % (name, self._max_bytes // (1024 * 1024)),
                413,
            )
        if isinstance(exc, script_area.NotTextFile):
            return ScriptFileError("NOT_TEXT", str(exc), 415)
        if isinstance(exc, script_area.DepthExceeded):
            return ScriptFileError(
                "TOO_DEEP",
                u"O limite é de %d níveis de subpastas; não dá para abrir nem criar pasta "
                u"além dele." % script_area.MAX_SUBPATH_DEPTH,
                400,
            )
        if isinstance(exc, script_area.FileExists):
            if exc.is_link:
                return ScriptFileError(
                    "SYMLINK_CONFLICT",
                    u"Já existe um link simbólico com o nome '%s'. Exclua o atalho antes "
                    u"de enviar outro arquivo com esse nome." % (name or str(exc)),
                    409,
                )
            return ScriptFileError(
                "FILE_EXISTS",
                u"O item '%s' já existe nesta pasta. Confirme a sobrescrita para "
                u"substituí-lo preservando backup em .bkp/." % (name or str(exc)),
                409,
                conflicts=[name or str(exc)],
            )
        if isinstance(exc, script_area.InvalidName):
            return ScriptFileError(
                "INVALID_NAME",
                u"Nome inválido ('%s'). Não use '/', '\\', '..', '.bkp' nem caracteres "
                u"de controle." % name,
                400,
            )
        if isinstance(exc, script_area.PermissionDenied):
            return ScriptFileError(
                "PERMISSION_DENIED",
                u"Sem permissão no sistema de arquivos para concluir a operação (%s)."
                % self._script_base_dir,
                403,
            )
        return ScriptFileError(
            "INVALID_PATH",
            u"Caminho inválido ou fora da área autorizada de scripts.",
            400,
        )

    def browse(self, ctx: Dict[str, Any], subpath: Optional[str] = None) -> Dict[str, Any]:
        """Lista pastas, arquivos, vinculos com scripts e contagem de backups em .bkp/."""
        admin_crud.require_feature(ctx, FEATURE)
        root = self._script_base_dir
        try:
            parts = script_area.normalize_subpath(subpath)
            raw_folders, raw_files, bkp_counts = script_area.list_dir(root, "/".join(parts))
            dir_error = None  # type: Optional[str]
        except script_area.PathNotFound:
            if subpath:
                raise RepoNotFound("subpasta nao encontrada")
            parts = ()
            raw_folders, raw_files, bkp_counts = [], [], {}
            dir_error = (
                u"O diretório base de scripts (%s) não existe no servidor." % root
            )
        except script_area.PermissionDenied:
            parts = ()
            raw_folders, raw_files, bkp_counts = [], [], {}
            dir_error = u"Sem permissão de leitura no diretório base (%s)." % root
        except script_area.ScriptAreaError as exc:
            raise self._map_area_error(exc)

        norm_subpath = "/".join(parts)
        breadcrumbs = [{"label": "scripts_ambiente", "subpath": ""}]
        acc = []  # type: List[str]
        for seg in parts:
            acc.append(seg)
            breadcrumbs.append({"label": seg, "subpath": "/".join(acc)})
        parent_subpath = "/".join(parts[:-1]) if parts else None

        links_map = _script_links_map(self._catalog, root)
        folders = []  # type: List[Dict[str, Any]]
        for entry in raw_folders:
            folder_rel = script_area.join_rel_path(parts, entry.name)
            act_names, inact_names = _folder_linked_scripts(links_map, folder_rel)
            folders.append({
                "name": entry.name,
                "subpath": folder_rel,
                "mtime": _format_mtime(entry.mtime),
                "is_link": entry.is_link,
                "active_script_names": act_names,
                "inactive_script_names": inact_names,
                "has_active_scripts": bool(act_names),
                "mode_octal": "%04o" % entry.mode,
            })

        files = []  # type: List[Dict[str, Any]]
        for entry in raw_files:
            file_rel = script_area.join_rel_path(parts, entry.name)
            bucket = links_map.get(file_rel, {"active": [], "inactive": []})
            act_list = bucket["active"]
            inact_list = bucket["inactive"]
            is_reg = bool(act_list or inact_list)
            files.append({
                "name": entry.name,
                "rel_path": file_rel,
                "size": entry.size,
                "size_label": format_size(entry.size),
                "mtime": _format_mtime(entry.mtime),
                "is_link": entry.is_link,
                "mode_octal": "%04o" % entry.mode,
                "backup_count": bkp_counts.get(entry.name, 0),
                "can_view": entry.size <= script_area.VIEW_MAX_BYTES,
                "scripts_active": act_list,
                "scripts_inactive": inact_list,
                "active_script_names": [str(s["name"]) for s in act_list],
                "inactive_script_names": [str(s["name"]) for s in inact_list],
                "is_registered": is_reg,
                "suggested_interpreter": _suggest_interpreter(entry.name),
            })

        return {
            "base_dir": root,
            "subpath": norm_subpath,
            "parent_subpath": parent_subpath,
            "breadcrumbs": breadcrumbs,
            "folders": folders,
            "files": files,
            "max_size_mb": self._max_bytes // (1024 * 1024),
            "view_max_kb": script_area.VIEW_MAX_BYTES // 1024,
            "can_manage_scripts": rbac.has_feature(ctx, "MANAGE_SCRIPTS"),
            "dir_error": dir_error,
        }

    def create_folder(
        self,
        ctx: Dict[str, Any],
        ip: str,
        subpath: Optional[str],
        folder_name: str,
    ) -> str:
        """Cria subpasta em script_base_dir/subpath (0750) e audita SCRIPT_FILE_MKDIR."""
        admin_crud.require_feature(ctx, FEATURE)
        try:
            parts = script_area.normalize_subpath(subpath)
            clean_name = script_area.validate_entry_name(folder_name)
            script_area.create_folder(self._script_base_dir, "/".join(parts), clean_name)
        except script_area.PathNotFound:
            raise RepoNotFound("pasta pai nao encontrada")
        except script_area.ScriptAreaError as exc:
            raise self._map_area_error(exc, folder_name)

        rel = script_area.join_rel_path(parts, clean_name)
        detail = u"subpath=%s pasta=%s caminho=%s" % ("/".join(parts) or ".", clean_name, rel)
        self._register_audit(ctx, ip, ACTION_MKDIR, detail)
        return rel

    def upload_files(
        self,
        ctx: Dict[str, Any],
        ip: str,
        subpath: Optional[str],
        items: List[Tuple[str, BinaryIO]],
        replace: bool = False,
    ) -> List[Dict[str, Any]]:
        """Upload multiplo atomico tudo-ou-nada (Decisoes 2A e 3A) com backup .bkp/."""
        admin_crud.require_feature(ctx, FEATURE)
        if not items:
            raise ScriptFileError("EMPTY", u"Selecione ao menos um arquivo para enviar.", 400)

        normalized = []  # type: List[Tuple[str, BinaryIO]]
        for raw_name, stream in items:
            base_name = os.path.basename(str(raw_name or "").replace("\\", "/")).strip()
            normalized.append((base_name, stream))

        try:
            parts = script_area.normalize_subpath(subpath)
            norm_sub = "/".join(parts)
            conflicts = script_area.check_conflicts(
                self._script_base_dir,
                norm_sub,
                [name for name, _stream in normalized],
                allow_replace=replace,
            )
        except script_area.PathNotFound:
            raise RepoNotFound("pasta de destino nao encontrada")
        except script_area.ScriptAreaError as exc:
            raise self._map_area_error(exc, getattr(exc, "args", [""])[0])

        if conflicts:
            raise ScriptFileError(
                "CONFLICT",
                u"Os seguintes arquivos já existem nesta pasta e nada foi gravado: %s. "
                u"Marque 'Substituir se já existir' para gerar backup em .bkp/ e substituí-los."
                % ", ".join(conflicts),
                409,
                conflicts=conflicts,
            )

        results = []  # type: List[Dict[str, Any]]
        for base_name, stream in normalized:
            try:
                saved = script_area.save_file_atomic(
                    self._script_base_dir,
                    norm_sub,
                    base_name,
                    stream,
                    self._max_bytes,
                    replace=replace,
                )
            except script_area.PathNotFound:
                raise RepoNotFound("pasta de destino nao encontrada")
            except script_area.ScriptAreaError as exc:
                raise self._map_area_error(exc, base_name)

            kind = u"sobrescrita" if saved["replaced"] else u"novo"
            bkp_part = (
                u" backup=%s" % saved["backup_rel_path"]
                if saved.get("backup_rel_path")
                else u""
            )
            detail = (
                u"caminho=%s tamanho=%d bytes (%s; sha256=%s)%s"
                % (saved["rel_path"], saved["size"], kind, saved["sha256"][:16], bkp_part)
            )
            self._register_audit(ctx, ip, ACTION_UPLOAD, detail)
            results.append(saved)
        return results

    def view_file(
        self,
        ctx: Dict[str, Any],
        subpath: Optional[str],
        filename: str,
    ) -> Dict[str, Any]:
        """Leitura somente texto ate 512 KiB para exibicao em modal (sem alterar estado)."""
        admin_crud.require_feature(ctx, FEATURE)
        try:
            parts = script_area.normalize_subpath(subpath)
            return script_area.read_text_preview(self._script_base_dir, "/".join(parts), filename)
        except script_area.PathNotFound:
            raise RepoNotFound("arquivo nao encontrado")
        except script_area.ScriptAreaError as exc:
            raise self._map_area_error(exc, filename)

    def download_file(
        self,
        ctx: Dict[str, Any],
        ip: str,
        subpath: Optional[str],
        filename: str,
    ) -> Tuple[str, int, Iterator[bytes]]:
        """Download individual em streaming (auditado com SCRIPT_FILE_DOWNLOAD)."""
        admin_crud.require_feature(ctx, FEATURE)
        try:
            parts = script_area.normalize_subpath(subpath)
            clean_name, handle, size = script_area.open_for_read(
                self._script_base_dir, "/".join(parts), filename
            )
        except script_area.PathNotFound:
            raise RepoNotFound("arquivo nao encontrado")
        except script_area.ScriptAreaError as exc:
            raise self._map_area_error(exc, filename)

        rel = script_area.join_rel_path(parts, clean_name)
        detail = u"caminho=%s tamanho=%d bytes" % (rel, size)
        self._register_audit(ctx, ip, ACTION_DOWNLOAD, detail)
        return clean_name, size, _file_chunks(handle)

    def download_backup(
        self,
        ctx: Dict[str, Any],
        ip: str,
        subpath: Optional[str],
        backup_name: str,
    ) -> Tuple[str, int, Iterator[bytes]]:
        """Download de versao historica em .bkp/ (auditado com SCRIPT_FILE_DOWNLOAD)."""
        admin_crud.require_feature(ctx, FEATURE)
        try:
            parts = script_area.normalize_subpath(subpath)
            clean_bkp, handle, size = script_area.open_backup_for_read(
                self._script_base_dir, "/".join(parts), backup_name
            )
        except script_area.PathNotFound:
            raise RepoNotFound("backup nao encontrado")
        except script_area.ScriptAreaError as exc:
            raise self._map_area_error(exc, backup_name)

        prefix = script_area.join_rel_path(parts)
        rel_bkp = (
            "%s/%s/%s" % (prefix, script_area.BACKUP_DIR_NAME, clean_bkp)
            if prefix
            else "%s/%s" % (script_area.BACKUP_DIR_NAME, clean_bkp)
        )
        detail = u"backup=%s tamanho=%d bytes" % (rel_bkp, size)
        self._register_audit(ctx, ip, ACTION_DOWNLOAD, detail)
        return clean_bkp, size, _file_chunks(handle)

    def download_zip(
        self,
        ctx: Dict[str, Any],
        ip: str,
        subpath: Optional[str],
    ) -> Tuple[str, Iterator[bytes]]:
        """Download .zip em streaming de pasta (sem .bkp e temporarios; auditado)."""
        admin_crud.require_feature(ctx, FEATURE)
        try:
            parts = script_area.normalize_subpath(subpath)
            script_area.resolve_target(self._script_base_dir, "/".join(parts))
        except script_area.PathNotFound:
            raise RepoNotFound("pasta nao encontrada")
        except script_area.ScriptAreaError as exc:
            raise self._map_area_error(exc)

        norm = "/".join(parts)
        detail = u"caminho=%s arquivo=zip_pasta tamanho=0 bytes" % (norm or ".")
        self._register_audit(ctx, ip, ACTION_DOWNLOAD, detail)
        label = "_".join(["scripts_ambiente"] + list(parts)) if parts else "scripts_ambiente"
        return "%s.zip" % label, _zip_stream(self._script_base_dir, norm)

    def list_backups(
        self,
        ctx: Dict[str, Any],
        subpath: Optional[str] = None,
        filename: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Lista versoes em .bkp/ da pasta ou arquivo especificado."""
        admin_crud.require_feature(ctx, FEATURE)
        try:
            parts = script_area.normalize_subpath(subpath)
            raw = script_area.list_backups(
                self._script_base_dir, "/".join(parts), filename=filename
            )
        except script_area.PathNotFound:
            raise RepoNotFound("pasta nao encontrada")
        except script_area.ScriptAreaError as exc:
            raise self._map_area_error(exc, filename or "")

        return [{
            "name": b.name,
            "original_name": b.original_name,
            "timestamp": b.timestamp,
            "size": b.size,
            "size_label": format_size(b.size),
            "mtime": _format_mtime(b.mtime),
        } for b in raw]

    def restore_backup(
        self,
        ctx: Dict[str, Any],
        ip: str,
        subpath: Optional[str],
        backup_name: str,
    ) -> Dict[str, Any]:
        """Restaura arquivo de .bkp/ movendo a versao atual (se existir) para .bkp/."""
        admin_crud.require_feature(ctx, FEATURE)
        try:
            parts = script_area.normalize_subpath(subpath)
            res = script_area.restore_backup(self._script_base_dir, "/".join(parts), backup_name)
        except script_area.PathNotFound:
            raise RepoNotFound("backup nao encontrado")
        except script_area.ScriptAreaError as exc:
            raise self._map_area_error(exc, backup_name)

        prev_bkp = (
            u" backup_atual=%s" % res["backup_rel_path"]
            if res.get("backup_rel_path")
            else u""
        )
        detail = u"caminho=%s restaurado_de=%s tamanho=%d bytes (sha256=%s)%s" % (
            res["rel_path"],
            res["restored_from"],
            res["size"],
            res["sha256"][:16],
            prev_bkp,
        )
        self._register_audit(ctx, ip, ACTION_RESTORE, detail)
        return res

    def delete_entry(
        self,
        ctx: Dict[str, Any],
        ip: str,
        subpath: Optional[str],
        name: str,
    ) -> Dict[str, Any]:
        """Exclui arquivo, pasta ou symlink (bloqueia se houver script ativo em tbsss_scripts)."""
        admin_crud.require_feature(ctx, FEATURE)
        try:
            parts = script_area.normalize_subpath(subpath)
            clean_name = script_area.validate_entry_name(name)
            target_dir, _p = script_area.resolve_target(self._script_base_dir, "/".join(parts))
        except script_area.PathNotFound:
            raise RepoNotFound("item nao encontrado")
        except script_area.ScriptAreaError as exc:
            raise self._map_area_error(exc, name)

        full_target = os.path.join(target_dir, clean_name)
        if not os.path.lexists(full_target):
            raise RepoNotFound("item nao encontrado")
        is_link = os.path.islink(full_target)
        is_dir_target = os.path.isdir(full_target)

        rel_path = script_area.join_rel_path(parts, clean_name)
        links_map = _script_links_map(self._catalog, self._script_base_dir)
        if is_dir_target:
            active_names, inactive_names = _folder_linked_scripts(links_map, rel_path)
        else:
            bucket = links_map.get(rel_path, {"active": [], "inactive": []})
            active_names = [str(s["name"]) for s in bucket["active"]]
            inactive_names = [str(s["name"]) for s in bucket["inactive"]]

        if active_names:
            raise ScriptFileError(
                "SCRIPT_ACTIVE",
                u"Não é possível excluir '%s': há script(s) ativo(s) apontando para este "
                u"caminho (%s). Desative o(s) script(s) primeiro em Gestão de Scripts."
                % (clean_name, ", ".join(active_names)),
                409,
            )

        try:
            was_dir, size = script_area.delete_entry(
                self._script_base_dir, "/".join(parts), clean_name
            )
        except script_area.PathNotFound:
            raise RepoNotFound("item nao encontrado")
        except script_area.ScriptAreaError as exc:
            raise self._map_area_error(exc, clean_name)

        kind = "link_simbolico" if is_link else ("pasta" if was_dir else "arquivo")
        inact_note = (
            u" scripts_inativos=%s" % ",".join(inactive_names) if inactive_names else u""
        )
        detail = u"caminho=%s tipo=%s tamanho=%d bytes%s" % (rel_path, kind, size, inact_note)
        self._register_audit(ctx, ip, ACTION_DELETE, detail)
        return {
            "name": clean_name,
            "rel_path": rel_path,
            "was_dir": was_dir,
            "is_link": is_link,
            "size": size,
            "inactive_scripts": inactive_names,
        }


_default = None  # type: Optional[ScriptFilesService]
_default_lock = threading.Lock()


def _service() -> ScriptFilesService:
    global _default
    with _default_lock:
        if _default is None:
            from sss.config import app_context, sss_config, sss_logging
            from sss.persistence import repo_factory
            cfg = app_context.require_config()
            _default = ScriptFilesService(
                catalog=repo_factory.get("catalog"),
                audit=repo_factory.get("audit"),
                script_base_dir=sss_config.web_script_base_dir(cfg),
                max_bytes=sss_config.script_upload_max_size_bytes(cfg),
                log=sss_logging.get_logger("sss_web", cfg),
            )
        else:
            # CR-040 C7 (D-C7c): limite em vigor (tbsss_settings), relido sem reiniciar o web.
            from sss.config import app_context, sss_config
            _default.set_max_bytes(
                sss_config.script_upload_max_size_bytes(app_context.require_config()))
        return _default


def reset_default() -> None:
    """Descarta o singleton padrao (uso em testes)."""
    global _default
    with _default_lock:
        _default = None


def browse(ctx: Dict[str, Any], subpath: Optional[str] = None) -> Dict[str, Any]:
    """Navega em script_base_dir/subpath (servico padrao)."""
    return _service().browse(ctx, subpath=subpath)


def create_folder(
    ctx: Dict[str, Any],
    ip: str,
    subpath: Optional[str],
    folder_name: str,
) -> str:
    """Cria subpasta em script_base_dir/subpath (servico padrao)."""
    return _service().create_folder(ctx, ip, subpath, folder_name)


def upload_files(
    ctx: Dict[str, Any],
    ip: str,
    subpath: Optional[str],
    items: List[Tuple[str, BinaryIO]],
    replace: bool = False,
) -> List[Dict[str, Any]]:
    """Upload multiplo atomico para script_base_dir (servico padrao)."""
    return _service().upload_files(ctx, ip, subpath, items, replace=replace)


def view_file(
    ctx: Dict[str, Any],
    subpath: Optional[str],
    filename: str,
) -> Dict[str, Any]:
    """Leitura somente texto ate 512 KiB (servico padrao)."""
    return _service().view_file(ctx, subpath, filename)


def download_file(
    ctx: Dict[str, Any],
    ip: str,
    subpath: Optional[str],
    filename: str,
) -> Tuple[str, int, Iterator[bytes]]:
    """Download individual em streaming (servico padrao)."""
    return _service().download_file(ctx, ip, subpath, filename)


def download_backup(
    ctx: Dict[str, Any],
    ip: str,
    subpath: Optional[str],
    backup_name: str,
) -> Tuple[str, int, Iterator[bytes]]:
    """Download de backup em .bkp/ (servico padrao)."""
    return _service().download_backup(ctx, ip, subpath, backup_name)


def download_zip(
    ctx: Dict[str, Any],
    ip: str,
    subpath: Optional[str],
) -> Tuple[str, Iterator[bytes]]:
    """Download .zip em streaming da pasta (servico padrao)."""
    return _service().download_zip(ctx, ip, subpath)


def list_backups(
    ctx: Dict[str, Any],
    subpath: Optional[str] = None,
    filename: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Lista backups em .bkp/ (servico padrao)."""
    return _service().list_backups(ctx, subpath=subpath, filename=filename)


def restore_backup(
    ctx: Dict[str, Any],
    ip: str,
    subpath: Optional[str],
    backup_name: str,
) -> Dict[str, Any]:
    """Restaura backup de .bkp/ (servico padrao)."""
    return _service().restore_backup(ctx, ip, subpath, backup_name)


def delete_entry(
    ctx: Dict[str, Any],
    ip: str,
    subpath: Optional[str],
    name: str,
) -> Dict[str, Any]:
    """Exclui arquivo, pasta ou symlink (servico padrao)."""
    return _service().delete_entry(ctx, ip, subpath, name)
