Sem problema — o alvo [`package-local`](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/Makefile#L125-L150) do [Makefile](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/Makefile) foi criado exatamente para isso: empacota diretamente a partir da pasta local (via `rsync` + [`tools/package.py`](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/tools/package.py)), **sem depender do Git**, aplicando exatamente as mesmas travas de segurança (recusa `secrets.cfg` real, senhas fora de `CHANGE_ME`, FAKE, código de DEV, testes, bytecode e links simbólicos).

Abaixo estão a **Fase 1** e a **Fase 2** ajustadas para fluxo **100% local e manual com `make package-local`** (a **Fase 3** no servidor de PROD permanece idêntica, adicionando apenas `cat ORIGEM` na conferência inicial):

---

## Fase 1 — Geração do Pacote Local (`make package-local`, sem Git)

- [ ] **1.1 Gerar o pacote a partir dos arquivos locais da raiz:**
  ```bash
  cd /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service

  # Opcional: se o sss_vars.sh estiver em outro caminho (padrao: ~/sss_pacote/sss_vars.sh)
  # export SSS_VARS=/caminho/para/sss_vars.sh

  make package-local
  ```
  *O que o `make package-local` faz:*
  1. Copia para um diretório temporário apenas os diretórios/arquivos da lista de permissão (`bin`, `docs`, `instance/exemplos`, `scripts`, `src`, `tools`, `AGENTS.md`, `README.md`), excluindo `__pycache__/`, `*.pyc`, `*.pyo`, `.mypy_cache/` e `docs/homologation/`.
  2. Executa `python3 -B tools/package.py --build <AAMMDDHHMM>` (a versão gravada em `src/sss/BUILD` fica `1.0.0-dev+<AAMMDDHHMM>`, sem usar hash de commit).
  3. Empacota `scripts_ambiente/utilitarios` local em `utilitarios.tar.gz`.
  4. Copia `sss_vars.sh` (modo `0600`) se existir em `$SSS_VARS` ou `~/sss_pacote/sss_vars.sh`.
  5. Gera `ORIGEM` (pasta local e data/hora da geração) e valida todos os hashes com `sha256sum -c --quiet SHA256SUMS`.

- [ ] **1.2 Conferir a pasta gerada em `./.bkp/pacote_local_<AAAAMMDD_HHMMSS>/`:**
  ```bash
  PKG="$(ls -dt ./.bkp/pacote_local_* | head -n 1)"
  echo "Pasta do pacote: $PKG"
  ls -la "$PKG"
  (cd "$PKG" && sha256sum -c SHA256SUMS && cat ORIGEM)
  ```

- [ ] **1.3 (Opcional) Inspecionar a lista de arquivos dentro do tar gerado:**
  ```bash
  make list-deploy
  ```

#### Os 5 arquivos gerados em `./.bkp/pacote_local_<data>/`

| Arquivo | Entra no `SHA256SUMS`? | Levar ao servidor? | Finalidade |
|---|---|---|---|
| `sss-<versao>.tar.gz` | Sim | **Sim** | Código da aplicação (`bin/`, `docs/`, `scripts/`, `src/`, `AGENTS.md`, `README.md`, `instance/exemplos/`, `src/sss/BUILD` = `AAMMDDHHMM`, `SHA256SUMS` interno). |
| `utilitarios.tar.gz` | Sim | **Sim** | Scripts locais de `scripts_ambiente/utilitarios/` (sem caches). |
| `sss_vars.sh` | Sim (se gerado) | **Sim** (se existir) | Variáveis da implantação (`0600`, sem senhas). |
| `SHA256SUMS` | — | **Sim** | Hashes SHA-256 dos arquivos acima. |
| `ORIGEM` | Não | **Sim** | Registro da pasta local e data/hora em que o pacote foi montado ([DEPLOYMENT-SERVER.md](file:///z:/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/docs/DEPLOYMENT-SERVER.md) §5). |

---

## Fase 2 — Transporte Manual para o Servidor de Produção

- [ ] **2.1 Levar os 5 arquivos de `$PKG` para `~/sss_pacote` no servidor de destino** (via `scp`/`sftp`, Bastion SSH ou transferência manual pela equipe):
  ```bash
  # Exemplo via SCP (direto ou com -J <user>@<bastion>):
  ssh <CONTA_SSS>@<SERVIDOR_PROD> 'mkdir -m 0700 -p ~/sss_pacote'
  scp -p "$PKG"/sss-*.tar.gz "$PKG"/utilitarios.tar.gz "$PKG"/SHA256SUMS \
      "$PKG"/ORIGEM <CONTA_SSS>@<SERVIDOR_PROD>:~/sss_pacote/
  # Se houver sss_vars.sh em $PKG, leve-o tambem:
  [ -f "$PKG/sss_vars.sh" ] && scp -p "$PKG/sss_vars.sh" <CONTA_SSS>@<SERVIDOR_PROD>:~/sss_pacote/
  ```

---

## Fase 3 — Conferência e Aplicação no Servidor de Produção (Resumo)

Na sessão SSH do servidor de PROD (como `<CONTA_SSS>`, nunca `root`), execute:

```bash
# 1. Conferir integridade e origem do pacote local transferido
cd ~/sss_pacote && ls -l && sha256sum -c SHA256SUMS && cat ORIGEM

# 2. Ir para a raiz de PROD e parar os processos
export R="/portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service"
cd "$R"
bin/sss-ctl.sh stop; echo "stop=$?"

# 3. Aplicar a atualizacao preservando instance/, var/ e scripts_ambiente/
bin/sss-update.sh ~/sss_pacote/sss-*.tar.gz; echo "update=$?"
sha256sum -c --quiet SHA256SUMS && echo "PROD: conteudo confere"

# 4. Pre-checagem, subida e saude
"${PYTHON:-python3}" scripts/run_web.py --name web0001 --check
"${PYTHON:-python3}" scripts/check_env.py --name agente0001
bin/sss-ctl.sh start; echo "start=$?"
bin/sss-ctl.sh status
"${PYTHON:-python3}" scripts/health.py --name agente0001; echo "health=$?"
```

*(Para rollback imediato, execute `bin/sss-ctl.sh stop`, depois `bin/sss-update.sh` apontando para o pacote de retorno impresso em `var/update/<data>/sss-retorno-<data>.tar.gz`, e `bin/sss-ctl.sh start`.)*

Se desejar, posso executar `make package-local` agora mesmo para já deixar o pacote pronto em `./.bkp/pacote_local_<data>/`.

```text
==================================================
RELATÓRIO DE EXECUÇÃO
==================================================
1. Arquivos Criados:
   - (nenhum — ajuste do roteiro operacional para uso de make package-local)

2. Arquivos Alterados:
   - (nenhum)

3. Testes Executados:
   - (nenhum — etapa documental/orientação operacional sem alteração de código)

4. Checklist §8:
   - Todos os itens OK | Itens não aplicáveis: alteração de código, SQL, migrações e execução de testes | Itens violados: nenhum

5. Veredito:
   - PASS

6. Observações / Anomalias:
   - O alvo `make package-local` (Makefile L125-150) não depende do Git para empacotar: usa `rsync` local + `tools/package.py --build AAMMDDHHMM`, mantendo todas as validações de segurança do pacote oficial.
==================================================
```