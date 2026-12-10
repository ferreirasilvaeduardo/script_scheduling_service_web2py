Analyzed sss-ctl.sh:L1-90

No servidor, logado com a **conta dona do SSS** (nunca `root`), entre na raiz da instalação (`PROD` ou `DEV`) e rode:

### 1. Jeito padrão (com `bin/sss-ctl.sh`)

```bash
# Se usa o sss_vars.sh (troque PROD por DEV se for o ambiente DEV):
. ~/sss_pacote/sss_vars.sh
sss_tipo PROD && cd "$R"

# OU indo direto para a pasta:
# cd /portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service

# Parar tudo (pausa no keepalive para o cron não subir, cria .stop nos agentes, envia SIGTERM ao web e aguarda sair):
bin/sss-ctl.sh stop
echo "codigo=$?"
```

Depois confirme que está tudo parado (e pausado):
```bash
bin/sss-ctl.sh status
```
* Esperado: todos os processos (`web0001` e `agente000*`) aparecem como **parado / pausado** e `codigo=0`.
* **Importante:** o `sss-ctl.sh stop` já pausa o keepalive, então o `crontab` **não** vai subir o SSS de volta sozinho enquanto você atualiza (ele só volta quando você rodar `bin/sss-ctl.sh start`).

---

### 2. Se quiser parar **apenas um** processo (sem parar o resto)

```bash
# Exemplo: parar só o agente0001
bin/sss-keepalive.sh --pause agente0001
bin/sss-stop.sh agente0001
```
*(Para voltar depois: `bin/sss-keepalive.sh --resume agente0001` ou `bin/sss-ctl.sh start`.)*

---

### 3. Se a versão antiga no servidor ainda **não** tiver `bin/sss-ctl.sh`

```bash
cd /portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service

# 1. Pausar todos no keepalive (para o cron não subir de volta)
for p in web0001 agente0001 agente0002 agente0003 agente0004 agente0005; do
    [ -d "instance/$p" ] && bin/sss-keepalive.sh --pause "$p"
done

# 2. Parar os agentes de forma controlada (.stop)
for a in agente0001 agente0002 agente0003 agente0004 agente0005; do
    [ -d "instance/$a" ] && bin/sss-stop.sh "$a"
done

# 3. Parar o web desta raiz (SIGTERM, conferindo o cwd para não tocar na outra raiz)
RAIZ="$(pwd -P)"
for pid in $(pgrep -f "scripts/run_web.py" || true); do
    [ "$(readlink "/proc/$pid/cwd" 2>/dev/null)" = "$RAIZ" ] && kill -TERM "$pid"
done

# 4. Conferir se ainda sobrou algum processo rodando a partir desta raiz
ps -ef | grep -E "run_web\.py|run_scheduler\.py" | grep -v grep
```

*(Nota: se você também quiser retirar o bloco do `crontab` permanentemente — por exemplo, para deixar a instância desligada de vez — rode `bin/sss-ctl.sh cron remove` após o `stop`.)*

```text
==================================================
RELATÓRIO DE EXECUÇÃO
==================================================
1. Arquivos Criados:
   - (nenhum)

2. Arquivos Alterados:
   - (nenhum — orientação operacional)

3. Testes Executados:
   - (nenhum — orientação operacional sem alteração de código)

4. Checklist §8:
   - Todos os itens OK | Itens não aplicáveis: alteração de código, SQL, migrações e testes | Itens violados: nenhum

5. Veredito:
   - PASS

6. Observações / Anomalias:
   - Procedimentos alinhados com bin/sss-ctl.sh, bin/sss-keepalive.sh, bin/sss-stop.sh e docs/DEPLOYMENT-SERVER.md §15.
==================================================
```