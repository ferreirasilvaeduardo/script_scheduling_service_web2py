#!/bin/bash
# Utilitario para cifrar e decifrar segredos (formato enc1:) sem dependencias externas.
# Uso:
#   bin/sss-crypto.sh encrypt [--key-file <arquivo>] [--stdin]
#   bin/sss-crypto.sh decrypt [--key-file <arquivo>] [--stdin]
#
# Seguranca:
#   - recusa execucao como root (codigo 1);
#   - le segredo e chave mestra via stdin ou prompt oculto (nunca por argumento CLI).
set -euo pipefail

if [ "$(id -u)" -eq 0 ]; then
    echo "Erro: execucao como root nao e permitida." >&2
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd -P)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd -P)"

umask 077

if [ -f "${ROOT_DIR}/instance/env.sh" ]; then
    set +u
    # shellcheck disable=SC1091
    . "${ROOT_DIR}/instance/env.sh"
    set -u
fi

PYTHON="${PYTHON:-python3}"

MODE="${1:-}"
if [ "${MODE}" != "encrypt" ] && [ "${MODE}" != "decrypt" ]; then
    echo "Uso: $0 <encrypt|decrypt> [--key-file <arquivo>] [--stdin]" >&2
    exit 2
fi
shift

KEY_FILE=""
USE_STDIN=0
while [ "$#" -gt 0 ]; do
    case "$1" in
        --key-file)
            [ "$#" -ge 2 ] || { echo "Erro: informe o caminho apos --key-file." >&2; exit 2; }
            KEY_FILE="$2"
            shift 2
            ;;
        --stdin)
            USE_STDIN=1
            shift
            ;;
        *)
            echo "Erro: opcao desconhecida: $1" >&2
            exit 2
            ;;
    esac
done

export SSS_CRYPTO_MODE="${MODE}"
export SSS_CRYPTO_KEY_FILE="${KEY_FILE}"
export SSS_CRYPTO_USE_STDIN="${USE_STDIN}"

exec "${PYTHON}" - <<'PY'
import base64
import getpass
import hashlib
import hmac
import os
import secrets
import sys


def _derive_keys(master_key, salt, iterations=100000):
    material = hashlib.pbkdf2_hmac(
        "sha256", master_key.encode("utf-8"), salt, iterations, dklen=64
    )
    return material[:32], material[32:]


def _keystream(enc_key, nonce, length):
    blocks = []
    counter = 0
    while sum(len(b) for b in blocks) < length:
        msg = nonce + counter.to_bytes(8, "big")
        blocks.append(hmac.new(enc_key, msg, hashlib.sha256).digest())
        counter += 1
    return b"".join(blocks)[:length]


def encrypt_secret(plaintext, master_key):
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    enc_key, mac_key = _derive_keys(master_key, salt)
    data = plaintext.encode("utf-8")
    stream = _keystream(enc_key, nonce, len(data))
    cipher = bytes(a ^ b for a, b in zip(data, stream))
    tag = hmac.new(mac_key, salt + nonce + cipher, hashlib.sha256).digest()
    token = base64.urlsafe_b64encode(salt + nonce + cipher + tag).decode("ascii")
    return "enc1:" + token


def decrypt_secret(payload, master_key):
    if not payload.startswith("enc1:"):
        raise ValueError("Formato invalido (esperado prefixo enc1:)")
    raw = base64.urlsafe_b64decode(payload[5:].encode("ascii"))
    if len(raw) < 64:
        raise ValueError("Token cifrado truncado")
    salt = raw[:16]
    nonce = raw[16:32]
    tag = raw[-32:]
    cipher = raw[32:-32]
    enc_key, mac_key = _derive_keys(master_key, salt)
    expected_tag = hmac.new(mac_key, salt + nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("Falha de autenticacao ao decifrar (chave incorreta ou token alterado)")
    stream = _keystream(enc_key, nonce, len(cipher))
    return bytes(a ^ b for a, b in zip(cipher, stream)).decode("utf-8")


mode = os.environ["SSS_CRYPTO_MODE"]
key_file = os.environ.get("SSS_CRYPTO_KEY_FILE", "")
use_stdin = os.environ.get("SSS_CRYPTO_USE_STDIN", "0") == "1"

if key_file:
    with open(key_file, "r", encoding="utf-8") as fh:
        master_key = fh.read().strip()
else:
    master_key = os.environ.get("SSS_MASTER_KEY", "")
    if not master_key:
        master_key = getpass.getpass("Chave mestra: ")

if not master_key:
    sys.stderr.write("Erro: chave mestra vazia.\n")
    sys.exit(2)

if use_stdin:
    value = sys.stdin.read().rstrip("\r\n")
else:
    label = "Segredo a cifrar: " if mode == "encrypt" else "Token enc1: "
    value = getpass.getpass(label)

if not value:
    sys.stderr.write("Erro: valor de entrada vazio.\n")
    sys.exit(2)

try:
    if mode == "encrypt":
        print(encrypt_secret(value, master_key))
    else:
        print(decrypt_secret(value, master_key))
except Exception as exc:
    sys.stderr.write("Erro: %s\n" % exc)
    sys.exit(3)
PY
