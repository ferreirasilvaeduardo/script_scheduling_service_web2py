#!/bin/bash
# Instalacao limpa assistida do SSS a partir de um pacote (DEPLOYMENT-SERVER):
# valida SHA256SUMS, extrai sss-<versao>.tar.gz e utilitarios.tar.gz e gera toda a arvore instance/
# (common.ini, env.sh, secrets.cfg com cookie_key aleatoria e [crypto] master_key vazia, web e agentes) para DEV e/ou PROD.
#
# Uso:
#   ./sss-install.sh [--pkg <pasta_do_pacote>] [--tipo DEV|PROD] [--force]
#
# Seguranca:
#   - recusa execucao como root (codigo 1);
#   - valida SHA256SUMS externo e interno antes de instalar (codigo 2);
#   - nunca sobrescreve instalacao existente sem --force (codigo 3), recomendando bin/sss-update.sh;
#   - mesmo com --force, recusa prosseguir se houver processo do SSS rodando na raiz alvo (codigo 3);
#   - nunca grava senhas reais: secrets.cfg nasce com 0600 e placeholders CHANGE_ME;
#   - cookie_key e gerada aqui e nunca aparece na tela; [crypto] master_key nasce vazia
#     (usa DEFAULT_CRYPTO_MASTER_KEY de src/sss/config/sss_config.py, com WARN na subida).
set -euo pipefail

if [ "$(id -u)" -eq 0 ]; then
    echo "Erro: execucao como root nao e permitida (rode com o usuario dono da aplicacao)." >&2
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd -P)"
PKG_DIR=""
ONLY_TIPO=""
FORCE=0

_usage() {
    echo "Uso: $0 [--pkg <pasta_do_pacote>] [--tipo DEV|PROD] [--force]" >&2
    exit 2
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --pkg)
            [ "$#" -ge 2 ] || _usage
            PKG_DIR="$2"
            shift 2
            ;;
        --tipo)
            [ "$#" -ge 2 ] || _usage
            ONLY_TIPO="$2"
            shift 2
            ;;
        --force)
            FORCE=1
            shift
            ;;
        -h|--help)
            _usage
            ;;
        *)
            echo "Erro: opcao desconhecida: $1" >&2
            _usage
            ;;
    esac
done

# Localiza a pasta do pacote: --pkg, pasta do proprio script, ou diretorio atual.
if [ -z "${PKG_DIR}" ]; then
    if [ -f "${SCRIPT_DIR}/SHA256SUMS" ] && [ -f "${SCRIPT_DIR}/sss_vars.sh" ]; then
        PKG_DIR="${SCRIPT_DIR}"
    elif [ -f "${PWD}/SHA256SUMS" ] && [ -f "${PWD}/sss_vars.sh" ]; then
        PKG_DIR="${PWD}"
    else
        echo "Erro: informe --pkg <pasta_do_pacote> contendo SHA256SUMS, sss_vars.sh e sss-*.tar.gz." >&2
        exit 2
    fi
fi

if [ ! -d "${PKG_DIR}" ]; then
    echo "Erro: pasta do pacote nao encontrada: ${PKG_DIR}" >&2
    exit 2
fi
PKG_DIR="$(cd "${PKG_DIR}" && pwd -P)"

if [ ! -f "${PKG_DIR}/SHA256SUMS" ]; then
    echo "Erro: SHA256SUMS ausente em ${PKG_DIR}." >&2
    exit 2
fi
if [ ! -f "${PKG_DIR}/sss_vars.sh" ]; then
    echo "Erro: sss_vars.sh ausente em ${PKG_DIR}." >&2
    exit 2
fi

PKG_TARS=("${PKG_DIR}"/sss-*.tar.gz)
if [ "${#PKG_TARS[@]}" -ne 1 ] || [ ! -f "${PKG_TARS[0]}" ]; then
    echo "Erro: esperado exatamente um arquivo sss-*.tar.gz em ${PKG_DIR}." >&2
    exit 2
fi
PKG_TAR="${PKG_TARS[0]}"

echo "[1/4] Validando integridade do pacote (SHA256SUMS)..."
if ! (cd "${PKG_DIR}" && sha256sum -c SHA256SUMS); then
    echo "Erro: falha na conferencia de SHA256SUMS em ${PKG_DIR}. Abortando sem alterar nada." >&2
    exit 2
fi

chmod 600 "${PKG_DIR}/sss_vars.sh"
set +u
# shellcheck disable=SC1091
. "${PKG_DIR}/sss_vars.sh"
set -u

# Etapa 2 (D6): SSS_AGENTES traz so os codigos; os ambientes de cada agente vem do banco
# (tbsss_agent_envs, tela Administracao > Agentes por Ambiente). O formato antigo nome:AMB e recusado.
SSS_AGENTES="${SSS_AGENTES:-agente0001 agente0002}"
for a in ${SSS_AGENTES}; do
    case "${a}" in
        *:*)
            echo "Erro: SSS_AGENTES com '${a}': o formato nome:AMBIENTE nao e mais aceito (Etapa 2)." >&2
            echo "      Deixe so os codigos (ex.: SSS_AGENTES=\"agente0001 agente0002\"); os ambientes de cada" >&2
            echo "      agente sao definidos no banco, pela tela Administracao > Agentes por Ambiente." >&2
            exit 2
            ;;
    esac
done

PYTHON="${PYTHON:-python3}"
if ! command -v "${PYTHON}" >/dev/null 2>&1; then
    echo "Erro: Python nao encontrado (${PYTHON}). Ajuste PYTHON em sss_vars.sh." >&2
    exit 2
fi

if [ -n "${ONLY_TIPO}" ]; then
    case " ${SSS_TIPOS} " in
        *" ${ONLY_TIPO} "*) TARGET_TIPOS="${ONLY_TIPO}" ;;
        *) echo "Erro: tipo invalido '${ONLY_TIPO}' (disponiveis em sss_vars.sh: ${SSS_TIPOS})." >&2; exit 2 ;;
    esac
else
    TARGET_TIPOS="${SSS_TIPOS}"
fi

# Confere se ha processo Python do SSS rodando a partir da raiz alvo antes de qualquer --force.
_check_not_running() {
    local target="$1" proc args arg sss cwd py_base
    [ -d "${target}" ] || return 0
    target="$(cd "${target}" && pwd -P)"
    py_base="$(basename "${PYTHON}")"
    for proc in /proc/[0-9]*; do
        args=()
        while IFS= read -r -d '' arg; do args+=("${arg}"); done < <(cat "${proc}/cmdline" 2>/dev/null || true)
        [ "${#args[@]}" -ge 2 ] || continue
        case "$(basename "${args[0]}")" in python*|"${py_base}") ;; *) continue ;; esac
        sss=""
        for arg in "${args[@]:1}"; do
            case "${arg}" in
                scripts/run_web.py|scripts/run_scheduler.py|"${target}"/scripts/*.py) sss=1 ;;
            esac
        done
        [ -n "${sss}" ] || continue
        cwd="$(readlink "${proc}/cwd" 2>/dev/null || true)"
        if [ "${cwd}" = "${target}" ]; then
            echo "Erro: ha processo do SSS em execucao em ${target} (pid ${proc#/proc/}). Pare antes com bin/sss-ctl.sh stop." >&2
            return 3
        fi
    done
    return 0
}

umask 027
INSTALLED_ROOTS=()

echo "[2/4] Instalando e configurando: ${TARGET_TIPOS}..."
for t in ${TARGET_TIPOS}; do
    set +u
    sss_tipo "${t}"
    set -u

    if [ -e "${R}" ]; then
        if [ "${FORCE}" -ne 1 ]; then
            echo "Erro: ${R} ja existe." >&2
            echo "  - Para atualizar preservando configuracoes e dados, use: ${R}/bin/sss-update.sh" >&2
            echo "  - Para reinstalar do zero, pare os servicos e rode com --force." >&2
            exit 3
        fi
        _check_not_running "${R}" || exit 3
        echo "  [${T}] Removendo instalacao anterior (--force): ${R}"
        chmod -R u+w "${R}" 2>/dev/null || true
        rm -rf "${R}"
    fi

    PARENT_DIR="$(dirname "${R}")"
    mkdir -p "${PARENT_DIR}"

    STAGE="$(mktemp -d "${PARENT_DIR}/.sss-install-XXXXXX")"
    tar -xzf "${PKG_TAR}" -C "${STAGE}"
    TOPS=("${STAGE}"/*)
    if [ "${#TOPS[@]}" -ne 1 ] || [ ! -d "${TOPS[0]}" ] || [ ! -f "${TOPS[0]}/SHA256SUMS" ]; then
        rm -rf "${STAGE}"
        echo "Erro: pacote invalido (esperada uma unica pasta sss-<versao>/ com SHA256SUMS)." >&2
        exit 2
    fi
    mv "${TOPS[0]}" "${R}"
    rmdir "${STAGE}"
    chmod 0750 "${R}"

    if ! (cd "${R}" && sha256sum -c --quiet SHA256SUMS); then
        echo "Erro: SHA256SUMS interno falhou em ${R}." >&2
        exit 2
    fi

    if [ -f "${PKG_DIR}/utilitarios.tar.gz" ]; then
        tar -xzf "${PKG_DIR}/utilitarios.tar.gz" -C "${R}"
        if [ -d "${R}/scripts_ambiente/utilitarios" ]; then
            find "${R}/scripts_ambiente/utilitarios" -type d -exec chmod 0555 {} +
            find "${R}/scripts_ambiente/utilitarios" -type f -exec chmod 0444 {} +
            find "${R}/scripts_ambiente/utilitarios" -type f \( -name '*.py' -o -name '*.sh' \) -exec chmod 0555 {} +
        fi
    fi

    mkdir -p -m 0750 "${R}/var/shared/carga_fiscal"

    # instance/common.ini (0640)
    cat > "${R}/instance/common.ini" <<EOF
[oracle]
user = ${SSS_DB_USER}
dsn = ${DSN}
owner = ${SSS_OWNER}
driver_mode = ${SSS_DRIVER_MODE:-thick}

[storage]
work_dir_retention_days = 365
shared_base_dir = var/shared
upload_max_size_mb = 15360
output_base_dir = var/outputs
output_retention_days = 730
log_base_dir = var/logs
log_retention_days = 730
script_base_dir = scripts_ambiente
script_upload_max_size_mb = 1024
EOF
    chmod 0640 "${R}/instance/common.ini"

    # instance/env.sh (0600) — carregado automaticamente por bin/sss-ctl.sh e launchers
    {
        printf 'export PYTHON="%s"\n' "${PYTHON}"
        [ -n "${ORACLE_HOME:-}" ] && printf 'export ORACLE_HOME="%s"\n' "${ORACLE_HOME}"
        [ -n "${SSS_IC_DIR:-}" ] && printf 'export SSS_IC_DIR="%s"\n' "${SSS_IC_DIR}"
        [ -n "${SSS_IC_DIR:-}" ] && printf 'export LD_LIBRARY_PATH="%s:$LD_LIBRARY_PATH"\n' "${SSS_IC_DIR}"
        [ -n "${SSS_TZ:-}" ] && printf 'export SSS_TZ="%s"\n' "${SSS_TZ}"
        if [ -n "${SSS_LOCALE:-}" ]; then
            printf 'export SSS_LOCALE="%s"\n' "${SSS_LOCALE}"
            printf 'export LC_ALL="%s"\n' "${SSS_LOCALE}"
            printf 'export LANG="%s"\n' "${SSS_LOCALE}"
        fi
    } > "${R}/instance/env.sh"
    chmod 0600 "${R}/instance/env.sh"

    # instance/secrets.cfg (0600) — cookie_key aleatoria, [crypto] master_key vazia (chave padrao do codigo),
    # senhas em CHANGE_ME
    COOKIE_KEY="$("${PYTHON}" -c 'import secrets; print(secrets.token_urlsafe(48))')"
    (
        umask 077
        {
            printf '[oracle]\npassword = CHANGE_ME\n\n[web]\ncookie_key = %s\n' "${COOKIE_KEY}"
            printf '\n[crypto]\n'
            printf '# Vazia = usa DEFAULT_CRYPTO_MASTER_KEY de src/sss/config/sss_config.py (WARN na subida).\n'
            printf '# Para chave propria (recomendada no 3067/PROD), preencha com pelo menos 32 bytes.\n'
            printf 'master_key =\n'
            for e in $(printf '%s\n' ${SSS_AMBIENTES} | tr ',' ' '); do
                printf '\n[environment:%s]\nuser = CHANGE_ME\npassword = CHANGE_ME\n' "${e}"
            done
        } > "${R}/instance/secrets.cfg"
    )
    chmod 0600 "${R}/instance/secrets.cfg"

    # instance/<web>/config.ini (0640)
    mkdir -p -m 0750 "${R}/instance/${SSS_WEB}"
    cat > "${R}/instance/${SSS_WEB}/config.ini" <<EOF
[app]
name = ${SSS_WEB}

[web]
allowed_origins = http://127.0.0.1:${PORT}
EOF
    chmod 0640 "${R}/instance/${SSS_WEB}/config.ini"

    # instance/<agente>/config.ini (0640). Sem [agent] environments: o vinculo agente <-> ambiente
    # vem do banco (seed do 01_deploy: agente0001 -> GFPREPROD; agente0002 -> CLONE1,2,6,7).
    for name in ${SSS_AGENTES}; do
        mkdir -p -m 0750 "${R}/instance/${name}"
        cat > "${R}/instance/${name}/config.ini" <<EOF
[app]
name = ${name}

[agent]
max_parallel_jobs = ${SSS_MAX_PARALLEL:-8}
env_passthrough = ORACLE_HOME,TNS_ADMIN,NLS_LANG,LD_LIBRARY_PATH,PYTHONPATH
EOF
        chmod 0640 "${R}/instance/${name}/config.ini"
    done

    INSTALLED_ROOTS+=("${R}")
    echo "  [${T}] Instalado e configurado em: ${R}"
done

echo "[3/4] Conferencia de arquivos criados:"
for root in "${INSTALLED_ROOTS[@]}"; do
    printf '  - %s (secrets.cfg: %s)\n' "${root}" "$(stat -c '%a %U' "${root}/instance/secrets.cfg")"
done

echo ""
echo "[4/4] Proximos passos (somente 3 comandos por ambiente):"
echo "  1. Preencha as senhas (substituindo CHANGE_ME) em:"
for root in "${INSTALLED_ROOTS[@]}"; do
    echo "       ${root}/instance/secrets.cfg"
done
echo "     A [crypto] master_key ficou vazia: vale a chave padrao do codigo (WARN na subida). Para chave propria,"
echo "     preencha-a com a mesma chave que gerou os tokens enc1: do banco (DEPLOYMENT §7.2)."
echo "  2. Valide o ambiente e suba os processos (instance/env.sh ja e carregado automaticamente pelo sss-ctl.sh):"
for root in "${INSTALLED_ROOTS[@]}"; do
    echo "       cd ${root} && . instance/env.sh && \"\$PYTHON\" scripts/check_env.py --name ${SSS_WEB} && bin/sss-ctl.sh start"
done
echo "  3. Instale o crontab de keepalive e confira o status:"
for root in "${INSTALLED_ROOTS[@]}"; do
    echo "       cd ${root} && bin/sss-ctl.sh cron install && bin/sss-ctl.sh status"
done
