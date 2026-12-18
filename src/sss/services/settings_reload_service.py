# -*- coding: utf-8 -*-
"""Configurações do banco no nó web (tbsss_settings, CR-040 fase C5; README §8.12 e §12.1).

Subida (decisão D-C5a): com o banco no ar, lê GLOBAL e o nome do nó; valor inválido recusa a
subida (código 11). Com o banco fora, o web sobe com os padrões do sistema, avisa e lê quando o
banco voltar. Depois, relê no início das requisições, no máximo a cada 30 segundos por processo
(cache), e troca a configuração em vigor no app_context; valor inválido mantém o último válido.
"""
import threading
import time
from typing import Any, Callable, Optional, cast

from sss.config import app_context, settings_catalog, settings_runtime, sss_logging
from sss.persistence.repo_errors import RepoError

_context = cast(Any, app_context)

CACHE_S = 30
LOG_NAME = "sss_web"


class SettingsReloader(object):
    """Leitura e releitura das configurações de um processo web."""

    def __init__(self, repo: Any, log: Any, scope: str,
                 clock: Optional[Callable[[], float]] = None) -> None:
        self._repo = repo
        self._log = log
        self.scope = scope
        self._clock = clock or time.monotonic
        self._state = settings_runtime.SettingsState(scope, log)
        self._lock = threading.Lock()
        self._next = 0.0
        self._failed = False

    def _rows(self) -> Any:
        return self._repo.list([settings_catalog.SCOPE_GLOBAL, self.scope])

    def _install(self, cfg: Any) -> None:
        _context.set_config(cfg)
        sss_logging.apply_settings(LOG_NAME, cfg)

    def boot(self) -> Any:
        """Primeira leitura (D-C5a). SettingsInvalid sobe para quem chamou (código 11)."""
        cfg = settings_runtime.with_defaults(app_context.require_config())
        ignored = settings_runtime.ignored_file_keys(cfg)
        if ignored:
            self._log.warning("chaves que agora vem do banco ainda escritas no arquivo, valor "
                              "ignorado: %s; configure na tela Administracao > Configuracoes "
                              "(CR-040)",
                              ", ".join(ignored), extra={"action": "INICIO"})
        try:
            rows = list(self._rows())
        except RepoError as exc:
            self._log.warning("configuracoes do banco indisponiveis na subida (%s): valem os "
                              "padroes do sistema ate o banco responder (CR-040, D-C5a)",
                              exc.__class__.__name__, extra={"action": "INICIO"})
            self._failed = True
            self._next = 0.0  # tenta de novo na primeira requisicao
            self._install(cfg)
            return cfg
        cfg = self._state.boot(cfg, rows)
        self._next = self._clock() + CACHE_S
        self._install(cfg)
        self._log.info("configuracoes do banco: %d valor(es) cadastrado(s); as demais seguem o "
                       "padrao do sistema", len(rows), extra={"action": "INICIO"})
        return cfg

    def refresh_if_due(self) -> bool:
        """Relê se o cache venceu; outra thread já relendo: segue sem esperar. True se releu."""
        if self._clock() < self._next or not self._lock.acquire(False):
            return False
        try:
            if self._clock() < self._next:
                return False
            self._next = self._clock() + CACHE_S
            try:
                rows = list(self._rows())
            except RepoError as exc:
                if not self._failed:
                    self._log.warning("releitura das configuracoes falhou: mantidos os ultimos "
                                      "valores (%s)", exc.__class__.__name__,
                                      extra={"action": "CONFIG"})
                self._failed = True
                return False
            if self._failed:
                self._log.info("releitura das configuracoes voltou", extra={"action": "CONFIG"})
            self._failed = False
            cfg, changes = self._state.refresh(app_context.require_config(), rows)
            if changes:
                self._install(cfg)
                for change in changes:
                    self._log.info("configuracao em vigor: %s", change, extra={"action": "CONFIG"})
            return True
        finally:
            self._lock.release()


_default = None  # type: Optional[SettingsReloader]
_default_lock = threading.Lock()


def _reloader() -> Optional[SettingsReloader]:
    with _default_lock:
        return _default


def boot() -> Any:
    """Cria o leitor do processo e faz a primeira leitura (run_web, depois do --check)."""
    global _default
    # pylint: disable=import-outside-toplevel
    from sss.persistence import repo_factory
    cfg = app_context.require_config()
    reloader = SettingsReloader(repo_factory.get("settings"),
                                sss_logging.get_logger(LOG_NAME, cfg),
                                settings_runtime.process_scope(cfg))
    with _default_lock:
        _default = reloader
    return reloader.boot()


def refresh_if_due() -> None:
    """Releitura com cache de 30 s (before_request); sem leitor (testes, --check), nada faz."""
    reloader = _reloader()
    if reloader is not None:
        reloader.refresh_if_due()


def reset_default() -> None:
    """Descarta o leitor do processo (uso em testes)."""
    global _default
    with _default_lock:
        _default = None
