# -*- coding: utf-8 -*-
"""Repositorio Oracle 11gR2 para tbsss_upload_dirs (Fase 2).

SQL 11gR2 estrito (ROWNUM, binds :nome, FOR UPDATE WAIT 5, rowcount checado e auditoria
na mesma transacao). Nenhum driver Oracle e importado diretamente (passa por base/db_conn).
"""
from typing import Any, Dict, List, Optional, Tuple, cast

from sss.persistence import db_conn
from sss.persistence.contracts.repo_upload_dirs import AUDIT_ENTITY, RepoUploadDirs
from sss.persistence.oracle import base
from sss.persistence.repo_errors import RepoConflict, RepoNotFound

_COLS = (
    "id", "code", "name", "path",
    "allow_upload", "allow_download", "allow_delete", "active",
    "created_at", "created_by", "updated_at", "updated_by",
)
_COLS_SQL = ", ".join(_COLS)
_LIMIT_TOTAL = 10001
_base = cast(Any, base)
_db = cast(Any, db_conn)


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _check_expected(
    current: Dict[str, Any], expected: Optional[Dict[str, Any]], uid: int
) -> None:
    """Compara a linha já travada com os valores lidos pela tela; vazio vale NULL."""
    for field, value in (expected or {}).items():
        if current.get(field) != (None if value == "" else value):
            raise RepoConflict(
                "Diretorio de Upload ID %s alterado por outra operacao (%s)" % (uid, field)
            )


class RepoUploadDirsOracle(base.BaseRepoOracle, RepoUploadDirs):
    """Implementacao Oracle 11gR2 de RepoUploadDirs."""

    def __init__(self, cfg: Any = None, secrets: Any = None) -> None:
        _base.BaseRepoOracle.__init__(self, cfg=cfg, secrets=secrets)
        me = cast(Any, self)
        self._tbl = str(me.qualify_table("upload_dirs"))
        self._seq = str(me.qualify_sequence("upload_dirs"))
        self._aud = str(me.qualify_table("audit"))
        self._seq_aud = str(me.qualify_sequence("audit"))

    def _row_to_dict(self, row: Tuple[Any, ...]) -> Dict[str, Any]:
        return dict(cast(Any, self).tuple_to_dict(_COLS, row))

    def list(
        self,
        filters: Optional[Dict[str, Any]] = None,
        page: int = 1,
        size: int = 20,
    ) -> Dict[str, Any]:
        f = filters or {}
        clauses = []  # type: List[str]
        binds = {}  # type: Dict[str, Any]
        if f.get("code"):
            clauses.append("UPPER(code) LIKE :code ESCAPE '\\'")
            binds["code"] = "%" + _escape_like(str(f["code"]).strip().upper()) + "%"
        if f.get("name"):
            clauses.append("UPPER(name) LIKE :name ESCAPE '\\'")
            binds["name"] = "%" + _escape_like(str(f["name"]).strip().upper()) + "%"
        if f.get("active") in ("Y", "N"):
            clauses.append("active = :active")
            binds["active"] = f["active"]
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        p = max(1, int(page or 1))
        t = max(1, int(size or 20))
        start = (p - 1) * t
        end = p * t
        sql_count = (
            "SELECT COUNT(*) FROM (SELECT 1 FROM " + self._tbl + where
            + " ) WHERE ROWNUM <= :cap"
        )
        sql_page = (
            "SELECT * FROM (SELECT q.*, ROWNUM AS rn FROM ("
            "SELECT " + _COLS_SQL + " FROM " + self._tbl + where + " ORDER BY code ASC"
            ") q WHERE ROWNUM <= :row_end) WHERE rn > :row_start"
        )
        with self.read_context() as conn:
            cur = conn.cursor()
            try:
                cur.execute(sql_count, dict(binds, cap=_LIMIT_TOTAL))
                total = int(cur.fetchone()[0])
                total_capped = total >= _LIMIT_TOTAL
                cur.execute(sql_page, dict(binds, row_end=end, row_start=start))
                items = [self._row_to_dict(r[:len(_COLS)]) for r in cur.fetchall()]
                return {
                    "items": items,
                    "total": total,
                    "page": p,
                    "size": t,
                    "total_capped": total_capped,
                }
            finally:
                cur.close()

    def list_active(self) -> List[Dict[str, Any]]:
        sql = (
            "SELECT " + _COLS_SQL + " FROM " + self._tbl
            + " WHERE active = 'Y' ORDER BY code ASC"
        )
        with self.read_context() as conn:
            cur = conn.cursor()
            try:
                cur.execute(sql)
                return [self._row_to_dict(r) for r in cur.fetchall()]
            finally:
                cur.close()

    def get(self, dir_id: int) -> Optional[Dict[str, Any]]:
        sql = "SELECT " + _COLS_SQL + " FROM " + self._tbl + " WHERE id = :id"
        with self.read_context() as conn:
            cur = conn.cursor()
            try:
                cur.execute(sql, {"id": int(dir_id)})
                row = cur.fetchone()
                return self._row_to_dict(row) if row is not None else None
            finally:
                cur.close()

    def get_by_code(self, code: str) -> Optional[Dict[str, Any]]:
        sql = "SELECT " + _COLS_SQL + " FROM " + self._tbl + " WHERE code = :code"
        with self.read_context() as conn:
            cur = conn.cursor()
            try:
                cur.execute(sql, {"code": str(code or "").strip().upper()})
                row = cur.fetchone()
                return self._row_to_dict(row) if row is not None else None
            finally:
                cur.close()

    def insert(
        self,
        data: Dict[str, Any],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
    ) -> Dict[str, Any]:
        rec_actor = _base.validate_record_actor(audit=audit, actor=actor)
        with self.write_transaction() as conn:
            cur = conn.cursor()
            try:
                new_id = int(_db.next_id(conn, self._seq))
                binds = {
                    "id": new_id,
                    "code": str(data["code"]).strip().upper(),
                    "name": str(data["name"]).strip(),
                    "path": str(data["path"]).strip(),
                    "allow_upload": data.get("allow_upload", "Y"),
                    "allow_download": data.get("allow_download", "Y"),
                    "allow_delete": data.get("allow_delete", "N"),
                    "active": data.get("active", "Y"),
                    "actor": rec_actor,
                }
                cur.execute(
                    "INSERT INTO " + self._tbl + " ("
                    "id, code, name, path, allow_upload, allow_download, allow_delete, "
                    "active, created_at, created_by) VALUES ("
                    ":id, :code, :name, :path, :allow_upload, :allow_download, :allow_delete, "
                    ":active, SYSDATE, :actor)",
                    binds,
                )
                if cur.rowcount != 1:
                    raise RuntimeError("INSERT em upload_dirs sem efeito")
                _base.write_audit(conn, self._aud, self._seq_aud, audit, AUDIT_ENTITY, new_id)
                cur.execute(
                    "SELECT " + _COLS_SQL + " FROM " + self._tbl + " WHERE id = :id",
                    {"id": new_id},
                )
                return self._row_to_dict(cur.fetchone())
            finally:
                cur.close()

    def update(
        self,
        dir_id: int,
        data: Dict[str, Any],
        audit: Optional[Dict[str, Any]] = None,
        actor: Optional[str] = None,
        expected: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        rec_actor = _base.validate_record_actor(audit=audit, actor=actor)
        uid = int(dir_id)
        with self.write_transaction() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    "SELECT " + _COLS_SQL + " FROM " + self._tbl
                    + " WHERE id = :id FOR UPDATE WAIT 5",
                    {"id": uid},
                )
                row = cur.fetchone()
                if row is None:
                    raise RepoNotFound("Diretorio de Upload nao encontrado: %s" % uid)
                current = self._row_to_dict(row)
                _check_expected(current, expected, uid)
                binds = {
                    "id": uid,
                    "code": str(data.get("code", current["code"])).strip().upper(),
                    "name": str(data.get("name", current["name"])).strip(),
                    "path": str(data.get("path", current["path"])).strip(),
                    "allow_upload": data.get("allow_upload", current["allow_upload"]),
                    "allow_download": data.get("allow_download", current["allow_download"]),
                    "allow_delete": data.get("allow_delete", current["allow_delete"]),
                    "active": data.get("active", current["active"]),
                    "actor": rec_actor,
                }
                cur.execute(
                    "UPDATE " + self._tbl + " SET "
                    "code = :code, name = :name, path = :path, "
                    "allow_upload = :allow_upload, allow_download = :allow_download, "
                    "allow_delete = :allow_delete, active = :active, "
                    "updated_at = SYSDATE, updated_by = :actor "
                    "WHERE id = :id",
                    binds,
                )
                if cur.rowcount != 1:
                    raise RepoNotFound("Diretorio de Upload nao encontrado: %s" % uid)
                _base.write_audit(conn, self._aud, self._seq_aud, audit, AUDIT_ENTITY, uid)
                cur.execute(
                    "SELECT " + _COLS_SQL + " FROM " + self._tbl + " WHERE id = :id",
                    {"id": uid},
                )
                return self._row_to_dict(cur.fetchone())
            finally:
                cur.close()

    def register_operation_audit(
        self,
        dir_id: Optional[int],
        actor: str,
        ip: Optional[str],
        action: str,
        detail: str,
    ) -> None:
        _base.validate_audit_fields(actor, detail)
        with self.write_transaction() as conn:
            _base.write_audit(
                conn,
                self._aud,
                self._seq_aud,
                {"actor": actor, "ip": ip, "action": action, "detail": detail},
                AUDIT_ENTITY,
                int(dir_id) if dir_id is not None else None,
            )
