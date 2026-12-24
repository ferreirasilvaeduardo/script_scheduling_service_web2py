# Ferramentas de homologação (somente DEV)

Geram e conferem as figuras dos documentos de homologação em `docs/homologation/`. Ficam em `dev/`, fora do pacote de implantação (README §12.2).

**Passo a passo completo** (pré-requisitos, parâmetros da rodada, execução local e remota, conferência, repetição de casos, geração do `.docx`, conferência de senhas e versionamento): `docs/HOMOLOGATION_RUNBOOK.md`.

## Evidências reais no DEV e no PROD (desde 2026-10-22)

`docs/homologation/SSS_Homologation_Evidence_<data>[_r<n>].docx`: os casos de teste do manual de UI Freeze executados de verdade no DEV ou no PROD (banco Oracle, servidor web e agentes reais), com a conferência de cada resultado esperado na própria página.

| Arquivo | Uso |
|---|---|
| `tools/capture_evidence.js` | Executa os casos (PREPARO, CT-01 a CT-47, CT-49 e ENCERRAMENTO; incluindo CT-29 Diretórios de Upload com confirmação `confirm_create`, CT-30 `SSS_WORK_DIR`/`sss_context.env`/`child_umask`, CT-31 caminho relativo, CT-32 interpretadores, CT-33 Módulo Upload em disco, CT-34 Arquivos de Scripts, CT-35 Parâmetros Compartilhados: RBAC, validação, `params.csv`, backups, retenção e `SSS_PARAMS_CSV`, CT-36 Agentes por Ambiente: vínculo pela tela, releitura pelo agente sem reiniciar, auditoria e RBAC, CT-37 segurança transversal: 403 por rota e perfil em 113 rotas, 405, CSRF, Origin e cabeçalhos, CT-38 auditoria minuciosa: login, cadastros, Parâmetros Compartilhados, permissões, agentes e consultas sem trilha, CT-39 Configurações: padrão sem cadastro, recusa fora da faixa, gravação lida sem reiniciar, voltar ao padrão, `SETTINGS_UPDATE` e 403, CT-40 documentos na tela: manual para todos, README e AGENTS com `VIEW_TECH_DOCS`, HTML seguro, `405`, `404` e 403, CT-41 grupos de execução: cadastro, disparo, avanço pelo agente, falha com Continuar, retomada, cancelamento e trilha `GROUP_RUN_*`, CT-42 cadastros: credencial de ambiente sem vazar a senha, validações e limites, conflito de versão com duas abas e listas com página saneada, CT-43 disparo e tickets: recusas do disparo, `403` pela URL, sigiloso mascarado, ticket sem saída, reexecução, cancelamento em cada estado e `/logs/chunk` `400`/`404`, CT-44 agendamentos: uma regra de cada tipo com a prévia, recusas, pausa e retomada na trilha e a política de execução perdida, CT-45 arquivos: diretório de Upload sem envio, download ou exclusão (botões ocultos e `403`), diretório inativo (`404`), limite de 20 níveis inclusive na Nova Pasta e visualização acima de 512 KiB, CT-46 interface: 360 px e tema escuro em 24 telas incluindo `/inputs/index`, árvore de Rodar um script na sessão da aba, ordenação com `aria-sort` e painel de agentes com falha simulada, CT-47 situações do agente sem parar processo: `health`, ambiente sem agente, fila sem atendente e vínculo relido sem reiniciar, e CT-49 Entradas de Scripts: `SCRIPT_INPUT_ACCESS`, explorador POSIX em `script_<id>/`, escopo `404` por perfil, bloqueio de symlinks, limite de 20 níveis, auditoria `SCRIPT_INPUT_*` e `SSS_SCRIPT_INPUT_DIR` no `sss_context.env`; fora da ordem padrão, CT-48 situações disruptivas, só no DEV local com `SSS_HOMOLOG_DISRUPTIVE=1`: parada dos agentes, pausa no keepalive, `AGENT_STOP`/`AGENT_START`, fila sem atendente e regra atrasada) no navegador (Puppeteer), confere o resultado esperado e grava as telas, `results.json`, `state.json` e o log em `evidence_<data>[_r<n>]/` |
| `tools/build_evidence_docx.py` | Gera o `.docx` de evidências de uma rodada, `evidence_<SSS_EVIDENCE_DATE>[_r<SSS_EVIDENCE_ROUND>]/` (`python-docx`) |
| `evidence_20261022/results.json`, `execucao.log` | Resultado de cada verificação e o log da execução que gerou o documento (versionados) |
| `evidence_20261022/*.png`, `state.json` | Capturas e estado da rodada; não versionados, porque as capturas já estão dentro do `.docx` |

Pré-requisitos: servidor web e os dois agentes no ar (no DEV, `bin/sss-keepalive.sh web0001:18000 agente0001 agente0002`), com o vínculo do seed em Agentes por Ambiente (`agente0001` → `GFPREPROD`; `agente0002` → `CLONE1`, `CLONE2`, `CLONE6`, `CLONE7`), pasta base dos scripts `scripts_ambiente/` (padrão com `[storage] script_base_dir` vazia ou ausente, contendo `utilitarios/` e `diagnostico/`) e a massa de teste em `var/shared/homolog_massa` (`[storage] shared_base_dir`), gerada por `python3 tools/gerar_massa.py` (texto para o `contar_linhas_arquivo` e o `gerar_hash_arquivo` e um lote grande para o ticket longo do `zipar_arquivos`). O roteiro lê o `[app] name` do `instance/<SSS_AGENT_NAME>/config.ini` (padrão `agente0001`) e a `[storage] script_base_dir` do `instance/common.ini` ou desse `config.ini` e monta o agente de cada ambiente pelo seed `DEFAULT_AGENT_ENVS` do `ddl_builder.py` da instalação (Etapa 2: o vínculo fica no banco); vínculo alterado na tela vai em `SSS_AGENT_BY_ENV` (ex.: `GFPREPROD=agente0001,CLONE1=agente0002`). Para o CT-32 (CR-025 a CR-027): os Pythons configurados em `SSS_HOM_*` e o virtualenv `~/.sss_homolog_venv` (`python3 -m venv --without-pip ~/.sss_homolog_venv`). Para o CT-35: o intervalo e a retenção do `params.csv` são os padrões da tela Configurações (30 s e 100 cópias); com outro valor cadastrado, informe-o em `SSS_PARAMS_SYNC_S` e `SSS_PARAMS_MAX_BACKUPS`. Para o CT-39 (CR-040): banco com a tabela `tbsss_settings` (v1 com 20 tabelas) e `upload_max_size_mb` (Global) e `max_parallel_jobs` do agente do `GFPREPROD` sem cadastro (o caso as devolve ao padrão no fim), e o diretório de Upload `CARGA_FISCAL` do CT-29 (num banco recém-criado, rode o CT-29 antes). Para o CT-40 (CR-043): banco com `VIEW_TECH_DOCS` (num banco anterior ao CR-043, o aditivo `05_add_view_tech_docs`). Para o CT-41 (CR-042): banco com as tabelas 21 a 24 (num banco de 20 tabelas, o aditivo `04_add_exec_groups`) e os agentes com o código da fase G6 (o avanço dos grupos), reiniciados depois de uma atualização.

```bash
cd dev/others/homologation/tools
export SSS_EVIDENCE_DATE=20261029 SSS_EVIDENCE_ROUND=2   # a mesma rodada nos dois comandos
node capture_evidence.js                 # todos os casos, na ordem
node capture_evidence.js CT-05 CT-08     # só os casos pedidos (o estado fica em state.json)
python3 build_evidence_docx.py           # precisa da entrada da rodada em RODADAS
```

Variáveis do roteiro (`capture_evidence.js`):

| Variável | Uso |
|---|---|
| `SSS_APP_ROOT` | Raiz da instalação homologada (padrão este repositório, o DEV); para o PROD, a raiz do PROD |
| `SSS_BASE_URL` | Endereço do web (padrão `http://127.0.0.1:18000/script_scheduling_service`; o PROD usa a porta 18100) |
| `SSS_EVIDENCE_DATE`, `SSS_EVIDENCE_ROUND` | Data (`AAAAMMDD`, padrão a do dia) e número da rodada: carimbo `HOMOLOG_<data>[R<n>]` e pasta `evidence_<data>[_r<n>]` |
| `SSS_EVIDENCE_DIR` | Pasta de saída, no lugar da `evidence_<data>[_r<n>]` |
| `SSS_ADMIN_START=new` | O admin já está com a senha nova (rodada repetida no mesmo banco) |
| `SSS_AGENT_NAME` | Agente principal (padrão `agente0001`) |
| `SSS_ADMIN_RESET=seed` | No encerramento, o `admin` volta à senha inicial do seed e o roteiro confere com um login (instalação que mantém os usuários do seed na senha inicial, como o 3067) |
| `SSS_REMOTE_HOST`, `SSS_REMOTE_JUMP` | Instalação em outro servidor (`conta@servidor` e, com salto, `conta@bastion`): o disco da instalação (configs, pastas do agente) é lido por `ssh`, só com chave e com até 3 tentativas na falha de conexão; o `SSS_APP_ROOT` é a raiz no servidor e o `SSS_BASE_URL` chega ao web por um túnel (`dev/others/notas/sss-tunel-local-109/sss-tunel-local-109.sh`) |
| `SSS_HOM_SHEBANG` (+`_VER`), `SSS_HOM_TYPED` (+`_VER`), `SSS_HOM_NAME` (+`_PATH`), `SSS_HOM_ENV_PYTHON3`, `SSS_HOM_VENV` | Interpretadores do CT-32 no servidor homologado: o `#!` do `diagnostico/interp_py36.py` (o script copiado ao servidor leva esse `#!`), o caminho completo digitado, o nome digitado (achado no `PATH` do agente), o `python3` que o `#!/usr/bin/env python3` acha (vazio quando não há: o caso passa a esperar a falha) e o virtualenv. Padrão: os desta máquina (pyenv) |
| `SSS_CHROME`, `PUPPETEER_MODULE` | Navegador e módulo do Puppeteer |

O `build_evidence_docx.py` usa as mesmas `SSS_EVIDENCE_DATE` (padrão a data do dia) e `SSS_EVIDENCE_ROUND`; numa rodada de outro dia, passe a data.

Senhas: nunca no código nem no log. A senha inicial dos usuários do seed vem do `docs/DEPLOYMENT.md` (§5.3, documentada); a senha nova do admin, usada a partir da troca válida do CT-01, vem do arquivo `SSS_ADMIN_NEW_PASSWORD_FILE` (padrão `~/.sss_homolog_pw`, permissão 0600).

## Manual de UI Freeze (2026-10-18, histórico)

Figuras do `docs/homologation/SSS_Homologation_Manual_UI_Freeze.docx`, capturadas sobre o backend FAKE.

| Arquivo | Uso |
|---|---|
| `tools/capture_all_screens.js` | Executa os 25 casos de teste no navegador (Puppeteer) e grava as 68 telas em `screens/` |
| `tools/capture_remaining.js`, `tools/capture_ct25.js` | Recapturam só as figuras que faltaram ou só as do CT-25 |
| `tools/test_step.js`, `tools/test_step2.js` | Depuração de um passo isolado (login e formulário de ambientes) |
| `tools/update_docx_images.py` | Troca as figuras do `.docx` pelas de `screens/` (cria um `.bak` antes) |
| `tools/verify_docx_images.py` | Lista as figuras do `.docx` com as dimensões |
| `all_cts_steps.txt`, `all_figures.txt` | Texto dos casos de teste e mapa figura → imagem, extraídos do manual |
| `screens/` | As 68 capturas (`image<n>.png`); não versionadas, porque já estão dentro do `.docx` |

Uso, com o servidor de DEV em `http://127.0.0.1:8000`:

```bash
cd dev/others/homologation/tools
read -s -p "Senha do admin do DEV: " SSS_HOMOLOG_PASSWORD && export SSS_HOMOLOG_PASSWORD && echo
node capture_all_screens.js
python3 update_docx_images.py && python3 verify_docx_images.py
```

A senha nunca fica no código: sem `SSS_HOMOLOG_PASSWORD`, os scripts param com código 2. O caminho do Chrome do Puppeteer está fixo nos `.js` (`executablePath`); ajuste-o na sua máquina.
