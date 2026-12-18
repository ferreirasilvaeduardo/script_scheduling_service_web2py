# -*- coding: utf-8 -*-
"""Linhas de tbsss_settings a partir de uma configuração de teste (CR-040 C5).

Desde a C5 o agente e o web usam os valores do banco (ou o padrão do sistema), não os do arquivo
(decisão D-C5b). Os testes que montam a configuração com valores próprios (max_parallel_jobs,
extra_path...) passam esses valores ao banco falso por aqui, e o comportamento testado continua o
mesmo, agora pelo caminho real da leitura.
"""
from sss.config import settings_catalog as catalog


def rows_from_config(cfg, scope):
    """Linhas (escopo, chave, texto canônico) dos valores da configuração diferentes do padrão."""
    kind = catalog.scope_kind(scope)
    rows = []
    for key, item in catalog.CATALOG.items():
        if item.scope_kind not in (catalog.KIND_GLOBAL, kind):
            continue
        section, field = item.origin
        if section == "connection_map":
            value = getattr(cfg, "connection_map", None)
        else:
            holder = getattr(cfg, section, None)
            if holder is None or field not in getattr(holder, "_fields", ()):
                continue
            value = getattr(holder, field)
        if value is None:
            continue
        if item.type == catalog.TYPE_PATH_LIST and isinstance(value, str):
            value = tuple(p for p in value.split(":") if p)
        elif item.type in catalog.LIST_TYPES:
            value = tuple(value)
        text = catalog.to_text(key, value)
        if not text or text == catalog.to_text(key, item.default):
            continue
        global_key = item.scope_kind == catalog.KIND_GLOBAL
        rows.append({"scope": catalog.SCOPE_GLOBAL if global_key else scope,
                     "setting_key": key, "setting_value": text})
    return rows
