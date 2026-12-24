# Manual de Casos de Teste Manuais — Roteiro Passo a Passo de Homologação em DEV

**Sistema:** Script Scheduling Service (SSS) — Versão `1.0.0-dev` (Fases 1 a 5 + Arquivos de Scripts, Entradas de Scripts, Parâmetros Compartilhados, Agentes por Ambiente da Etapa 2, Configurações, ordem dos scripts, grupos de execução e documentos/imagens na tela)
**Ambiente Alvo:** DEV no servidor `brtlvlty3067sl` (`10.129.164.55`), esquema Oracle fixo `tbsdev_*` (24 tabelas · zero LOBs · 21 funcionalidades RBAC).
**URL Base no Navegador (Google Chrome via túnel):** `http://127.0.0.1:18000/script_scheduling_service/`
**Evidência de referência:** `docs/homologation/SSS_Homologation_Evidence_2026-12-24.docx` e `docs/homologation/SSS_HOMOLOGATION_EVIDENCE_2026-12-24.md` (**51 casos · 919/919 verificações OK · 188 figuras**, DEV local na porta `18000` com `agente0001` e `agente0002` sobre o `tbsdev_`; as figuras citadas em cada caso são as dessa rodada; o `CT-48`, disruptivo, fica fora dela). Valores próprios do 3067 (interpretadores, caminhos) aparecem nos passos; na evidência local valem os equivalentes desta máquina.

---

## Orientações Gerais antes de Iniciar a Homologação Manual

**Agentes por Ambiente (Etapa 2):** o caso `CT-36` verifica a tela do vínculo agente ↔ ambiente (`MANAGE_AGENT_ENVS`), a releitura pelo agente sem reiniciar, a auditoria `AGENT_ENVS_UPDATE` e o `403` sem a funcionalidade; o caso devolve o vínculo do seed ao final.

**Segurança transversal (H1):** o caso `CT-37` confere, rota a rota, o `403` sem permissão (GET e POST), o `405` por método errado, a recusa de POST sem token CSRF, com token errado, com Origin externo ou sem Origin, e os cabeçalhos de segurança. Ele entrou depois da rodada de 17/12/2026. Homologado na rodada oficial de 19/12/2026 (22/22; Figura 136).

**Auditoria minuciosa (H2):** o caso `CT-38` confere, linha a linha, a trilha de login (inclusive bloqueio e desbloqueio), do padrão dos cadastros, dos Parâmetros Compartilhados, das permissões e da subida dos agentes, e que consultas não auditam. Ele mudou a seta do `detail` para `->` em ASCII (decisão D-H2a, 18/12/2026). Entrou depois da rodada de 17/12/2026. Homologado na rodada oficial de 19/12/2026 (33/33; Figuras 137 a 139).

**Configurações (CR-040):** o caso `CT-39` confere a tela **Configurações** (`MANAGE_SETTINGS`): todos os parâmetros do catálogo com o padrão do sistema, a recusa fora da faixa, a gravação que vale sem reiniciar (limite do Upload em até 30 s), a volta ao padrão, a auditoria `SETTINGS_UPDATE` e o `403` sem a funcionalidade. Ele roda depois da recriação do banco com a tabela `tbsss_settings` (P2). Homologado na rodada oficial de 19/12/2026 (31/31; Figuras 140 a 144).

**Documentos na tela (CR-043 / CR-044):** o caso `CT-40` confere o menu **Ajuda**, o manual do usuário para todo usuário autenticado, o `README.md` e o `AGENTS.md` só com `VIEW_TECH_DOCS`, o HTML seguro (só as marcas da lista fechada, sem script, `style=` nem evento), as âncoras do sumário, os métodos (`HEAD` aceito, `POST` `405`), o `404` fora da lista, o `403` sem a funcionalidade e as imagens locais do manual via `/docs/image/<nome>` (CR-044). Ele roda depois do aditivo `05_add_view_tech_docs` no banco (P5). Homologado na rodada oficial de 24/12/2026 (52/52; Figuras 145 a 148).

**Grupos de execução (CR-042):** o caso `CT-41` confere o cadastro dos grupos pela tela **Grupos de Execução** (`MANAGE_EXEC_GROUPS`), o disparo e o acompanhamento em **Execuções de Grupos**, o avanço de um passo para o seguinte pelo agente, a regra **Continuar** de um passo que falha, a retomada com os tickets novos ligados aos anteriores, o cancelamento de um passo em andamento, a trilha `GROUP_RUN_*` e a lista para quem só consulta. Ele roda com as tabelas 21 a 24 no banco e os agentes com o código da fase G6. Homologado na rodada oficial de 19/12/2026 (26/26; Figuras 149 a 155).

**Cadastros (H3):** o caso `CT-42` confere a credencial do ambiente (a senha é cifrada e nunca volta à tela, ao HTML nem à auditoria), as recusas e os limites de cada cadastro sem gravar nada, desativar e reativar parâmetro, o conflito de versão com dois editores em seis cadastros e as listas com página e tamanho fora do padrão. Homologado na rodada oficial de 19/12/2026 (44/44; Figuras 156 a 160).

**Disparo e tickets (H4):** o caso `CT-43` confere as recusas do disparo (cada tipo de parâmetro, agendamento e prioridade 1), o `403` pela URL (script não homologado, ambiente inativo, script inativo), o parâmetro sigiloso mascarado na confirmação, no detalhe, no log e na auditoria, o ticket sem saída, a reexecução, o cancelamento em cada estado (com o `CONSULTA` sem `CANCEL_TICKET`) e o `/logs/chunk` `400`/`404`. Homologado na rodada oficial de 19/12/2026 (38/38; Figuras 161 a 164).

**Agendamentos (H5):** o caso `CT-44` confere uma regra de cada tipo com a prévia, a descrição e a próxima execução (inclusive o dia 31 nos meses curtos), as recusas de cada campo sem gravar, pausar e retomar com a trilha e os avisos de repetição, e a política de execução perdida na tela **Configurações**. Homologado na rodada oficial de 19/12/2026 (30/30; Figuras 165 a 168).

**Arquivos (H6):** o caso `CT-45` confere o diretório de Upload sem envio, download ou exclusão (os botões somem e a rota responde `403`), cada permissão sozinha, o diretório inativo (fora do seletor e `404` pela URL), o limite de 20 níveis de subpastas no Upload e em **Arquivos de Scripts** (o nível 20 abre; a **Nova Pasta** nele e o nível 21 são recusados com a mensagem do limite) e a visualização acima de 512 KiB e de arquivo binário. Homologado na rodada oficial de 19/12/2026 (37/37; Figuras 169 a 174).

**Interface (H7):** o caso `CT-46` confere 24 telas principais em 360 px sem rolagem lateral e no tema escuro sem bloco claro, a árvore de **Rodar um script** com o estado guardado só na aba, a ordenação da lista de tickets (`aria-sort`) mantida na atualização automática e o painel de agentes atualizando sozinho, inclusive com uma falha simulada. Homologado na rodada oficial de 24/12/2026 (22/22; Figuras 175 a 179).

**Situações do agente (H8a):** o caso `CT-47` confere, sem parar nenhum processo, o `health` (plugin do Nagios) OK, um ambiente ativo sem agente (aviso na tela e `health` CRITICAL), um ticket que espera na **Fila sem atendente** e o vínculo pela tela, que o agente relê e roda o ticket sem reiniciar. Homologado na rodada oficial de 24/12/2026 (16/16; Figuras 180 a 182).

**Entradas de Scripts:** o caso `CT-49` confere a funcionalidade `SCRIPT_INPUT_ACCESS`, a pasta exclusiva `<input_base_dir>/script_<id>/` (`0750`), a criação sem tocar em `tbsss_upload_dirs`, o explorador operacional (`OPERAÇÃO → Entradas de Scripts`), envio atômico (`0640`), substituição com confirmação modal, download individual e `.zip` em streaming, bloqueio de path traversal e symlinks, limite de 20 níveis, entrega de `SSS_SCRIPT_INPUT_DIR` no `sss_context.env` (sem `SSS_INPUT_DIR`), escopo de scripts ativos (`404` fora do perfil ou inativo) e trilha de auditoria `SCRIPT_INPUT_*`. Homologado na rodada oficial de 24/12/2026 (45/45; Figuras 183 a 187).

**Situações disruptivas (H8b, fora da sequência):** o caso `CT-48` para os agentes de propósito e por isso não entra na rodada padrão: roda à parte, só no DEV local e com `SSS_HOMOLOG_DISRUPTIVE=1` (decisão H-1). Ele confere a parada controlada (pausa no keepalive e `sss-stop`), o painel **Offline**, `AGENT_STOP` e `AGENT_START`, o `health`, a fila sem atendente, a regra atrasada na **Agenda** e a execução perdida rodando uma vez só na volta. Está descrito no fim do documento, antes do anexo; o ensaio passou.

**Parâmetros Compartilhados:** o caso `CT-35` verifica consulta com `VIEW_PARAM_RECORDS`, alterações apenas com `MANAGE_PARAM_RECORDS`, rejeição de `|`/CR/LF/controles, propagação, backup e retenção em `params.csv`, além de `SSS_PARAMS_CSV`. O módulo foi homologado na rodada de 17/12/2026 e de novo na de 19/12/2026 (Figuras 127 a 130).

### 1. Conexão e Acesso pelo Navegador (Túnel SSH em Duas Pernas)
1. Confirme com a equipe que a **Perna 1** está ativa no bastion **Clone 7 (`10.238.10.109`)**, encaminhando a porta `18000` para `127.0.0.1:18000` no servidor destino `10.129.164.55`.
2. Na sua estação de trabalho, abra um terminal e inicie a **Perna 2**:
   ```bash
   ssh -N -L 18000:127.0.0.1:18000 <seu_usuario>@10.238.10.109
   ```
3. Abra o **Google Chrome** em `http://127.0.0.1:18000/` e confirme que o topo exibe a **faixa amarela** `AMBIENTE DEV — DADOS E EXECUÇÕES NÃO PRODUTIVOS` e o rodapé mostra `Ambiente DEV`.

### 2. Pré-condições do Ambiente DEV (3067)
* **Processos no ar:** `web0001`, `agente0001` e `agente0002` (`max_parallel_jobs` = 8, padrão da tela **Configurações**), com o vínculo do seed na tela **Agentes por Ambiente** (`agente0001` → `GFPREPROD`; `agente0002` → `CLONE1`, `CLONE2`, `CLONE6`, `CLONE7`), todos com status `OK` no painel **Agentes** e em `scripts/health.py --name agente0001` (`SSS OK - 0 problemas | healthy_agents=2`).
* **Scripts em disco (`<RAIZ>/scripts_ambiente/`):** pasta `utilitarios/` (14 utilitários do seed, permissões `0444`/`0555`) e pasta `diagnostico/` (`gerar_saida.sh`, `pasta_trabalho.sh`, `esperar.sh`, `nao_existe.sh`, `interp_py36.py`, `interp_info.py`, `interp_sem_shebang.sh`, `interp_env.py`, `interp_shebang_ausente.py`, `upload_dirs.sh`, `entrada_script.sh`).
* **Massa de arquivos em disco (`var/shared/homolog_massa/`):**
  * `clientes_20261022.txt` (5.000 linhas)
  * `notas_20261022.txt` (3.000 linhas)
  * `extrato_20261022.csv` (2.000 linhas)
  * `lote_20261022/` (lote de 2 GB para tickets longos dos CT-06 a CT-08)
* **Convenção de senhas neste roteiro:**
  * `<SENHA_INICIAL>`: senha inicial dos usuários do seed (`admin`, `op.prod`, `consulta`), documentada em `docs/DEPLOYMENT.md` §5.3.
  * `<SENHA_NOVA_ADMIN>`: nova senha forte definida pelo responsável pela homologação para testar a troca no `CT-01` (nunca grave senhas em planilhas públicas ou capturas de tela).
* **Convenção de carimbo:** substitua `<AAAAMMDD>` pela data da execução (ex.: `20261207`) e `<HHMM>` pela hora de início (ex.: `1436`).

> **ATENÇÃO — Ordem de Execução:** Execute os **51 casos na sequência exata** (`PREPARO` → `CT-01` → `CT-02` → `CT-03` → `MASSA` → `CT-04` a `CT-47` → `CT-49` → `ENCERRAMENTO`). Vários casos reutilizam registros (perfil `HOMOLOG_RESTRITO`, usuário `homolog.restrito`, tickets da `MASSA` e regra do `CT-17`) criados em etapas anteriores.

---

## Caso 01 — `PREPARO` — Preparação: Perfil Restrito e Usuário de Teste (Massa Própria pela Tela)

### 1. Identificador e Título
`PREPARO — Preparação: perfil restrito e usuário de teste da homologação (massa própria, pela tela)`

### 2. Objetivo
Criar (ou reaproveitar e normalizar) exclusivamente pela interface web o perfil restrito `HOMOLOG_RESTRITO` e o usuário `homolog.restrito`, garantindo a massa controlada necessária para testar isolamento de escopo por ambiente, script e funcionalidade nos casos seguintes, sem alterar os 3 perfis oficiais do seed (`ADMINISTRADOR`, `OPERADOR`, `CONSULTA`).

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/`
* **Usuário logado:** `admin` (perfil `ADMINISTRADOR`, com `<SENHA_INICIAL>`).
* **Massa prévia:** Banco DEV com os 5 ambientes ativos (`CLONE1`, `CLONE2`, `CLONE6`, `CLONE7`, `GFPREPROD`), os 14 utilitários do seed liberados na matriz do perfil `OPERADOR` e os 3 usuários do seed (`admin`, `op.prod`, `consulta`).

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Faça login como `admin`.
2. **Consultar os 14 scripts liberados ao `OPERADOR`:**
   * No menu superior, clique em **ADMINISTRAÇÃO** → **Gestão de Perfis**.
   * Na linha do perfil `OPERADOR`, clique em **Permissões** → abra a aba **Scripts** e confirme que os 14 utilitários do seed estão marcados (`compactar_targz`, `contar_linhas_arquivo`, `converter_encoding`, `descompactar_targz`, `descompactar_zip`, `filtrar_linhas`, `gerar_hash_arquivo`, `juntar_arquivos`, `limpar_linhas_vazias`, `ordenar_arquivo`, `quebrar_arquivo`, `remover_duplicadas`, `substituir_texto`, `zipar_arquivos`).
3. **Criar (ou reativar) o perfil `HOMOLOG_RESTRITO`:**
   * Volte em **ADMINISTRAÇÃO** → **Gestão de Perfis**.
   * Se `HOMOLOG_RESTRITO` ainda não existir, clique em **Novo perfil**:
     * **Nome:** `HOMOLOG_RESTRITO`
     * **Descrição:** `Perfil operacional restrito para homologação`
     * **Perfil de administrador:** deixe **desmarcado** (`Operacional`).
     * Clique em **Salvar** (o sistema abre automaticamente a matriz de permissões do perfil recém-criado).
   * Se já existir de rodada anterior, clique em **Editar** (garanta que esteja **Ativo** e não administrativo) e depois em **Permissões**.
4. **Configurar a matriz de permissões de `HOMOLOG_RESTRITO`:**
   * **Aba Funcionalidades:** marque **exatamente as 5 funcionalidades de operação** (`EXEC_SCRIPT` / Rodar Scripts, `VIEW_LOGS` / Consultar Tickets, `CANCEL_TICKET` / Cancelar Tickets, `DOWNLOAD_OUTPUT` / Baixar Saídas, `UPLOAD_ACCESS` / Upload de Arquivos). Deixe **todas as funcionalidades de administração desmarcadas**.
   * **Aba Ambientes:** marque **apenas** `CLONE6`, `CLONE7` e `GFPREPROD`. Deixe **`CLONE1` e `CLONE2` desmarcados**.
   * **Aba Scripts:** marque exatamente os **14 utilitários do seed**.
   * Clique em **Revisar e salvar** → confira o resumo na modal de revisão → clique em **Confirmar e salvar**.
5. **Criar (ou reativar) o usuário `homolog.restrito`:**
   * No menu superior, clique em **ADMINISTRAÇÃO** → **Gestão de Usuários**.
   * Clique em **Novo usuário** (ou **Editar**, se já existir):
     * **Login:** `homolog.restrito`
     * **Nome:** `Operador Restrito Homologacao`
     * **Perfil:** selecione `HOMOLOG_RESTRITO`
     * **Senha** e **Confirmação:** preencha com `<SENHA_INICIAL>` (se estiver reativando, use a seção de redefinição de senha para garantir `<SENHA_INICIAL>` e zerar tentativas).
   * Clique em **Salvar**.
6. **Validar o acesso de `homolog.restrito`:**
   * Clique em **Sair** no topo direito.
   * Faça login com `homolog.restrito` e `<SENHA_INICIAL>`.

### 5. Resultado Esperado (Critérios de Aceite)
* Perfil `HOMOLOG_RESTRITO` salvo, listado como `Operacional` e `Ativo`, contendo exatamente as 5 funcionalidades operacionais, os 3 ambientes (`CLONE6`, `CLONE7`, `GFPREPROD`) e os 14 utilitários.
* Usuário `homolog.restrito` salvo e vinculado ao perfil `HOMOLOG_RESTRITO`.
* Login de `homolog.restrito` bem-sucedido, redirecionando para o Painel Inicial (`/default/index`), **sem** o menu **ADMINISTRAÇÃO**.

### 6. Ações de Limpeza / Rollback
* **Não desfazer agora:** o perfil e o usuário permanecem ativos durante toda a rodada e serão finalizados no caso `ENCERRAMENTO` (o usuário `homolog.restrito` será desativado e o perfil `HOMOLOG_RESTRITO` permanecerá cadastrado para reaproveitamento em futuras rodadas).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 1** (`PREPARO_1.png`) — Matriz do perfil restrito `HOMOLOG_RESTRITO` (aba Ambientes).
* **Figura 2** (`PREPARO_2.png`) — Usuário de teste `homolog.restrito` cadastrado no perfil restrito.

---

## Caso 02 — `CT-01` — Login, Sessão e Troca de Senha

### 1. Identificador e Título
`CT-01 — Login, sessão e troca de senha`

### 2. Objetivo
Validar redirecionamento inicial para login, faixa de identificação do ambiente DEV, proteção contra enumeração de usuários em falhas de login, limpeza de espaços no login, troca de senha pessoal (`Minha senha`), proteção contra logout via HTTP `GET` e encerramento seguro via `POST`.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/`
* **Usuário logado:** Nenhum (inicie deslogado ou em aba anônima).
* **Massa prévia:** `homolog.restrito` (ativo, `<SENHA_INICIAL>`) e `admin` (`<SENHA_INICIAL>`).

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Redirecionamento da raiz:** acesse `http://127.0.0.1:18000/` na barra de endereços do Chrome.
2. **Tentativa com senha incorreta:**
   * Preencha **Usuário:** `homolog.restrito` e **Senha:** `SenhaErrada123!`.
   * Clique em **Entrar**.
   > **ATENÇÃO:** Execute apenas **1 tentativa incorreta** com `homolog.restrito` (5 falhas seguidas bloqueiam a conta por 15 minutos).
3. **Login com espaços em volta:**
   * Preencha **Usuário:** `  homolog.restrito  ` (dois espaços antes e dois depois) e **Senha:** `<SENHA_INICIAL>`.
   * Clique em **Entrar**.
   * Ao entrar, clique em **Sair** no topo direito.
4. **Login como `admin` e teste de confirmação divergente:**
   * Faça login com `admin` e `<SENHA_INICIAL>`.
   * No topo direito, clique em **Minha senha**.
   * Preencha **Senha atual:** `<SENHA_INICIAL>`, **Nova senha:** `<SENHA_NOVA_ADMIN>`, **Confirmação da nova senha:** `OutraSenhaDiferente99!`.
   * Clique em **Trocar senha**.
5. **Troca válida de senha do `admin`:**
   * Preencha **Senha atual:** `<SENHA_INICIAL>`, **Nova senha:** `<SENHA_NOVA_ADMIN>`, **Confirmação da nova senha:** `<SENHA_NOVA_ADMIN>`.
   * Clique em **Trocar senha**.
6. **Bloqueio de logout via `GET`:**
   * Com o `admin` ainda logado, digite diretamente na barra de endereços `http://127.0.0.1:18000/script_scheduling_service/default/logout` e pressione Enter.
7. **Logout normal (`POST`) e novo login:**
   * Volte para `http://127.0.0.1:18000/script_scheduling_service/default/index` e clique no botão **Sair** no topo direito.
   * Faça login novamente com `admin` e `<SENHA_NOVA_ADMIN>`.

### 5. Resultado Esperado (Critérios de Aceite)
* Passo 1: redireciona para `/script_scheduling_service/default/login?next=%2Fscript_scheduling_service%2F` exibindo a faixa amarela `AMBIENTE DEV — DADOS E EXECUÇÕES NÃO PRODUTIVOS`.
* Passo 2: permanece na tela de login exibindo a mensagem genérica literal **`Usuário ou senha incorretos. Confira o que digitou e tente de novo.`** (sem indicar se o erro foi no login ou na senha).
* Passo 3: os espaços são removidos automaticamente e o acesso é concedido, abrindo `/default/index`.
* Passo 4: permanece em **Minha senha** com o campo **Confirmação da nova senha** marcado em vermelho (`is-invalid`) e mensagem em português explicando a divergência.
* Passo 5: exibe mensagem de sucesso, redireciona para `/default/index` e mantém a sessão ativa.
* Passo 6: retorna **HTTP 405 (Method Not Allowed)** sem encerrar a sessão.
* Passo 7: clicar em **Sair** volta à tela de login com a mensagem literal **`Você saiu do sistema.`**; o login seguinte com `<SENHA_NOVA_ADMIN>` entra normalmente.

### 6. Ações de Limpeza / Rollback
* O `admin` permanece com `<SENHA_NOVA_ADMIN>` durante o restante da rodada (a devolução para `<SENHA_INICIAL>` ocorre no caso `ENCERRAMENTO`).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 3** (`CT-01_1.png`) — Tela de login.
* **Figura 4** (`CT-01_2.png`) — Mensagem genérica após senha incorreta.
* **Figura 5** (`CT-01_3.png`) — Tela `Minha senha` com a confirmação divergente.

---

## Caso 03 — `CT-02` — Painel Inicial por Perfil

### 1. Identificador e Título
`CT-02 — Painel inicial por perfil`

### 2. Objetivo
Confirmar que o Painel Inicial (`/default/index`) e a barra de navegação se adaptam estritamente às funcionalidades de cada perfil (`ADMINISTRADOR`, `OPERADOR`, `HOMOLOG_RESTRITO` e `CONSULTA`), sem repetir atalhos de disparo no corpo do painel (CR-017b).

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/default/login`
* **Usuários necessários:** `admin` (`<SENHA_NOVA_ADMIN>`), `op.prod` (`<SENHA_INICIAL>`), `homolog.restrito` (`<SENHA_INICIAL>`) e `consulta` (`<SENHA_INICIAL>`).

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Faça login como **`admin`** e inspecione os cartões do painel e os itens das faixas **OPERAÇÃO** e **ADMINISTRAÇÃO** do menu superior. Clique em **Sair**.
2. Faça login como **`op.prod`** e inspecione os cartões e o menu superior. Clique em **Sair**.
3. Faça login como **`homolog.restrito`** e inspecione os cartões e o menu superior. Clique em **Sair**.
4. Faça login como **`consulta`** e inspecione os cartões e o menu superior. Clique em **Sair**.

### 5. Resultado Esperado (Critérios de Aceite)
* **`admin`:** vê os 4 cartões (`Tickets nas últimas 24 horas`, `Meus últimos tickets`, `Próximos agendamentos` e `Saúde dos agentes`) e os atalhos rápidos no cabeçalho conforme RBAC (`Rodar um script`, `Fila de tickets`, `Upload`, `Saídas`); menu exibe **OPERAÇÃO** (`Rodar um script`, `Tickets`, `Saídas`, `Upload`, `Agenda`, `Agentes`) e **ADMINISTRAÇÃO** completo (incluindo **`Diretórios de Upload`**). Não há cartão de atalho de disparo duplicado no corpo do painel.
* **`op.prod`:** vê `Tickets nas últimas 24 horas` e `Meus últimos tickets`; menu exibe `Rodar um script`, `Tickets` e `Saídas` (e `Upload` caso `UPLOAD_ACCESS` seja concedida ao perfil). **Não** exibe `Próximos agendamentos`, `Saúde dos agentes`, `Agenda`, `Agentes` nem **ADMINISTRAÇÃO**.
* **`homolog.restrito`:** exibe `Rodar um script`, `Tickets`, `Saídas` e `Upload` (com contadores restritos aos seus 3 ambientes), sem **ADMINISTRAÇÃO**.
* **`consulta`:** vê `Tickets nas últimas 24 horas` e `Meus últimos tickets`; menu exibe **apenas `Tickets`**. **Não** exibe `Rodar um script`, `Saídas`, `Upload` nem **ADMINISTRAÇÃO**.

### 6. Ações de Limpeza / Rollback
* Nenhuma (caso somente leitura).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 6** (`CT-02_1.png`) — Painel inicial do `admin`.
* **Figura 7** (`CT-02_2.png`) — Painel inicial do `op.prod`.
* **Figura 8** (`CT-02_3.png`) — Painel inicial do `homolog.restrito`.
* **Figura 9** (`CT-02_4.png`) — Painel inicial do `consulta`.

---

## Caso 04 — `CT-03` — Tela "O Que Eu Posso Fazer"

### 1. Identificador e Título
`CT-03 — O que eu posso fazer`

### 2. Objetivo
Validar a tela de autodiagnóstico de permissões (`/default/permissions`), conferindo a nomenclatura atualizada (`Rodar Scripts` e `Consultar Tickets`, CR-018b), o isolamento dos ambientes do perfil restrito e o atalho direto para os cartões de `Rodar um script`.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/default/permissions`
* **Usuários:** `homolog.restrito`, `consulta` e `admin`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Entre como **`homolog.restrito`** e clique no botão **O que eu posso fazer** no canto superior direito.
2. Leia os quadros exibidos (perfil, telas/funcionalidades, ambientes e scripts que pode rodar).
3. Clique no link/botão **Abrir Rodar um script** e confirme o redirecionamento. Clique em **Sair**.
4. Entre como **`consulta`**, clique em **O que eu posso fazer** e leia o conteúdo do quadro de scripts. Clique em **Sair**.
5. Entre como **`admin`**, clique em **O que eu posso fazer** e verifique o destaque de acesso administrativo. Clique em **Sair**.

### 5. Resultado Esperado (Critérios de Aceite)
* **`homolog.restrito`:** exibe os quadros do perfil e a frase de orientação para pedir mais acesso; lista **apenas** `CLONE6`, `CLONE7` e `GFPREPROD` (`CLONE1` e `CLONE2` **não aparecem**); funcionalidades com os nomes atuais **`Rodar Scripts`** e **`Consultar Tickets`**; seção de scripts mostra apenas a contagem (`14`) e o link **Abrir Rodar um script** (sem botões repetidos `Rodar em…`), que leva a `/tickets/catalog`.
* **`consulta`:** informa que ainda não pode rodar scripts e não exibe o termo legado `Disparar Scripts`.
* **`admin`:** exibe a frase indicando acesso irrestrito de administrador.

### 6. Ações de Limpeza / Rollback
* Nenhuma (caso somente leitura).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 10** (`CT-03_1.png`) — Tela `O que eu posso fazer` (`homolog.restrito`).

---

## Caso 05 — `MASSA` — Preparação da Massa: Tickets Reais Executados pelos Agentes

### 1. Identificador e Título
`MASSA — Preparação da massa: tickets reais criados pelas telas e executados pelo agente`

### 2. Objetivo
Criar pela interface web 5 tickets reais de perfis e ambientes distintos (incluindo 4 casos de sucesso e 1 caso de erro real) para servirem de base nos casos de filtragem, visualização de log, reexecução, controle de escopo e quadro Registro (`CT-04` a `CT-25`).

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/tickets/catalog`
* **Massa em disco (`var/shared/homolog/`):** arquivos `clientes_20261022.txt`, `notas_20261022.txt` e `extrato_20261022.csv` presentes no 3067.
* **Usuários:** `admin`, `homolog.restrito` e `op.prod`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Conferir catálogo:** entre como `admin`, abra **OPERAÇÃO** → **Rodar um script** e confirme a presença dos 14 utilitários do seed. Clique em **Sair**.
2. **Criar os 3 tickets do `homolog.restrito`:** entre como `homolog.restrito` e crie via **OPERAÇÃO** → **Rodar um script** (anote os números `#<id>` gerados):
   * **Ticket `ok_hml`:** script `contar_linhas_arquivo`, ambiente `GFPREPROD`, parâmetro **Caminho do arquivo:** `/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/var/shared/homolog/clientes_20261022.txt` → **Criar ticket** → confirmar no modal.
   * **Ticket `erro_hml`:** script `contar_linhas_arquivo`, ambiente `GFPREPROD`, parâmetro **Caminho do arquivo:** `/tmp/arquivo_inexistente_homolog.txt` → **Criar ticket** → confirmar no modal.
   * **Ticket `ok_clone6`:** script `contar_linhas_arquivo`, ambiente `CLONE6`, parâmetro **Caminho do arquivo:** `/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/var/shared/homolog/notas_20261022.txt` → **Criar ticket** → confirmar no modal.
   * Clique em **Sair**.
3. **Criar ticket `ok_prod` do `op.prod`:** entre como `op.prod`, abra **Rodar um script** → `gerar_hash_arquivo` → ambiente `CLONE2` → **Arquivo ou Pasta de Origem:** `/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/var/shared/homolog/extrato_20261022.csv` → **Algoritmo de Hash:** `sha256` → **Criar ticket** → confirmar no modal. Anote o `#<id>` (`ok_prod`) e clique em **Sair**.
4. **Criar ticket `ok_admin` do `admin`:** entre como `admin`, abra **Rodar um script** → `gerar_hash_arquivo` → ambiente `CLONE2` → mesmos parâmetros acima → **Criar ticket** → confirmar no modal. Anote o `#<id>` (`ok_admin`).
5. **Aguardar conclusão:** abra **OPERAÇÃO** → **Tickets** e aguarde os 5 tickets terminarem no agente executor (`agente0001`, que atende todos os ambientes).

### 5. Resultado Esperado (Critérios de Aceite)
* Os 14 utilitários aparecem nos cartões de `Rodar um script`.
* Todos os 5 tickets são processados pelos agentes reais:
  * `ok_hml`, `ok_clone6`, `ok_prod` e `ok_admin` terminam com selo verde **`Deu certo`** (código de retorno `0`).
  * `erro_hml` termina com selo vermelho **`Deu erro`** (código de retorno diferente de `0`, arquivo inexistente).

### 6. Ações de Limpeza / Rollback
* Nenhuma: os 5 tickets permanecem no histórico como massa base e evidência para os testes seguintes.

### 7. Referência à Evidência Oficial (15/12/2026)
* Sem figura própria (os tickets criados aqui, identificados pelos IDs anotados durante a `MASSA`, aparecem nas telas dos **CT-04** a **CT-09**, **CT-21** e **CT-23**).

---

## Caso 06 — `CT-04` — Rodar um Script (Cartões) e Histórico do Script

### 1. Identificador e Título
`CT-04 — Rodar um script (cartões) e histórico do script`

### 2. Objetivo
Validar a árvore expansível em 3 níveis (**Grupo** → **Categoria** → **Etapa**, recolhida por padrão), o filtro rápido por situação e a busca instantânea com auto-expansão e preservação de estado, a exibição condicional do botão **Agendar** conforme permissão, a tela de **Histórico** (resumo + gráfico SVG de 30 dias + tabela numérica) e o bloqueio `403` para o perfil `CONSULTA`.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/tickets/catalog`
* **Massa prévia:** Tickets da `MASSA` já concluídos.
* **Usuários:** `homolog.restrito`, `admin` e `consulta`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Entre como **`homolog.restrito`** e clique em **OPERAÇÃO** → **Rodar um script**.
2. Confira que a árvore inicia **recolhida por padrão**, exibindo os cabeçalhos com contagem de rotinas e o resumo compacto das situações simples (ícone + texto). Clique em **`Expandir tudo`** (e depois **`Recolher tudo`**) para conferir os níveis **Grupo** → **Categoria** → **Etapa** (trilha `em ...`).
3. Abra manualmente o ramo do grupo **`ARQUIVOS`** e insira `gerar_hash_arquivo` (ou a etapa `UTILITARIO`) no campo de busca; verifique a **auto-expansão** automática dos ramos correspondentes, a descrição dos cartões, a contagem de perguntas, a última execução e se existe botão **Agendar**.
4. Combine o filtro rápido **`Situação`** (por exemplo, **`Deu erro`** e depois **`Todas`**) com a busca para `nao_existe_xyz_999` e observe a mensagem de retorno; ao limpar a busca e recarregar a página, confira que os ramos abertos manualmente permaneceram preservados.
5. No cartão de `contar_linhas_arquivo`, clique em **Histórico** e confira resumo, gráfico de 30 dias e tabela de números. Clique em **Sair**.
6. Entre como **`admin`**, clique em **OPERAÇÃO** → **Rodar um script**, clique em **`Expandir tudo`** e conte se todos os 14 cartões exibem o botão **Agendar**. Clique em **Sair**.
7. Entre como **`consulta`** e tente abrir diretamente na barra de endereços `http://127.0.0.1:18000/script_scheduling_service/tickets/catalog`.

### 5. Resultado Esperado (Critérios de Aceite)
* A árvore inicia recolhida, responde a **`Expandir tudo`** / **`Recolher tudo`**, exibe contagem e resumo de situações simples por ramo (sem depender apenas de cor) e preserva o estado manual do usuário via `sessionStorage`.
* Cartões exibem grupo, categoria, etapa, descrição, número de perguntas, última execução e botões de ação.
* Para `homolog.restrito` (sem permissão `MANAGE_SCHEDULES`), o botão **Agendar** **não** aparece; para `admin`, aparece nos **14 cartões**.
* Busca por nome/etapa e filtro rápido por **`Situação`** filtram instantaneamente no navegador com auto-expansão dos ramos correspondentes; filtro sem correspondência exibe a mensagem literal **`Nenhuma rotina corresponde aos filtros informados.`** (ou texto equivalente de vazio do catálogo).
* Tela de **Histórico** exibe resumo de execuções, gráfico de barras empilhadas de 30 dias (com legenda e `<title>`) e tabela com os mesmos números.
* Para `consulta`, o acesso direto retorna **HTTP 403** com a mensagem **`Você não tem permissão para abrir esta página.`**

### 6. Ações de Limpeza / Rollback
* Nenhuma (caso somente leitura).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 11** (`CT-04_1.png`) — `Rodar um script` (`homolog.restrito`).
* **Figura 12** (`CT-04_2.png`) — Histórico do `contar_linhas_arquivo`.

---

## Caso 07 — `CT-05` — Disparo de Script (Criação de Ticket)

### 1. Identificador e Título
`CT-05 — Disparo de script (criação de ticket)`

### 2. Objetivo
Validar o fluxo completo em 3 etapas de criação de ticket (script → ambiente → questionário), restrição de prioridade por perfil (`op.prod` não pode usar prioridade 1), alerta visual e botão vermelho para ambiente de produção, confirmação modal com comando montado, reaproveitamento de respostas da última execução e não criação do ticket quando a modal é cancelada.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/tickets/new`
* **Usuário logado:** `op.prod` (`<SENHA_INICIAL>`).
* **Massa prévia:** Ticket `ok_prod` (`gerar_hash_arquivo` em `CLONE2`) já criado pelo `op.prod` na `MASSA`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Entre como **`op.prod`** e acesse diretamente `http://127.0.0.1:18000/script_scheduling_service/tickets/new` (sem informar `script_id`).
2. **Etapa 1:** na tela **Rodar um script** aberta, localize o cartão `gerar_hash_arquivo` e clique em **Rodar** (ou no link do script).
3. **Etapa 2:** observe os 5 ambientes listados (`CLONE1`, `CLONE2`, `CLONE6`, `CLONE7`, `GFPREPROD`) com o selo vermelho **`Produção`**. Clique em **`CLONE2`**.
4. **Etapa 3:**
   * Confira a lista de opções do campo **Prioridade** e o texto de ajuda abaixo dele (regra de envelhecimento da fila).
   * Confirme que **não existe** botão separado "Pré-visualizar comando" no formulário (o comando aparece na modal).
   * Preencha **Arquivo ou Pasta de Origem:** `/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/var/shared/homolog/extrato_20261022.csv` e **Algoritmo de Hash:** `sha256`.
   * Clique em **Criar ticket**.
   > **ATENÇÃO — Ambiente de Produção:** `CLONE2` está marcado como ambiente de produção no cadastro; a janela modal exibirá alerta vermelho e botão de confirmação vermelho.
5. **Modal de confirmação:** confira a frase-resumo, o alerta **`Ambiente de produção`**, o comando com o caminho relativo do script (`utilitarios/gerar_hash_arquivo.py`), a presença dos dois botões de destino (**`Criar e ver detalhe`** em vermelho e **`Criar e ir para a lista`**) e clique em **`Criar e ver detalhe`** dentro da modal.
6. Acompanhe o ticket criado (anote o `#<id>`) até terminar em **`Deu certo`**.
7. **Reaproveitamento da última execução e cancelamento da modal:**
   * Volte a **Rodar um script** → `gerar_hash_arquivo` → `CLONE2`.
   * Clique no botão **Usar as respostas da minha última execução**.
   * Confira que os campos foram preenchidos automaticamente.
   * Clique em **Criar ticket** para abrir a modal, mas clique em **Cancelar** / **Fechar** (X) sem confirmar.

### 5. Resultado Esperado (Critérios de Aceite)
* Passo 1: redireciona para `/tickets/catalog` (`Rodar um script`) listando os 14 utilitários ativos e homologados.
* Passo 3: os 5 ambientes exibem o selo vermelho **`Produção`**.
* Passo 4: lista de **Prioridade** do `op.prod` oferece apenas `2, 3, 4` (a prioridade `1` é exclusiva de administradores); texto de ajuda menciona o envelhecimento automático da fila.
* Passo 5: modal exibe resumo, comando com caminho relativo `utilitarios/gerar_hash_arquivo.py`, alerta vermelho **`Ambiente de produção`** e botão vermelho.
* Passo 6: exibe mensagem literal **`Ticket #<N> criado com sucesso.`**, abre o detalhe com *O que aconteceu*, *O que fazer agora*, barra de etapas e caminho do script, e conclui com **`Deu certo`** no `agente0001`.
* Passo 7: exibe o aviso **`Carregamos as respostas da sua última execução. Confira antes de criar; valores sigilosos precisam ser digitados de novo.`** com o caminho `extrato_20261022.csv` preenchido; ao fechar a modal sem confirmar, **nenhum ticket é criado** e a página permanece no formulário de disparo.

### 6. Ações de Limpeza / Rollback
* Nenhuma (o ticket criado serve de referência para o `CT-31`).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 13** (`CT-05_1.png`) — Etapa 1: escolha do script nos cartões.
* **Figura 14** (`CT-05_2.png`) — Etapa 2: escolha do ambiente.
* **Figura 15** (`CT-05_3.png`) — Etapa 3: questionário.
* **Figura 16** (`CT-05_4.png`) — Confirmação do disparo, com resumo e alerta de produção.
* **Figura 17** (`CT-05_5.png`) — Ticket criado (detalhe).
* **Figura 18** (`CT-05_6.png`) — Questionário preenchido com a última execução.

---

## Caso 08 — `CT-06` — Lista de Tickets, Filtros e Escopo

### 1. Identificador e Título
`CT-06 — Lista de tickets, filtros e escopo`

### 2. Objetivo
Validar a fila de tickets (`/tickets/index`), coluna `Situação` com nomes simples de erro, ordenação interativa no navegador ao clicar nos cabeçalhos das colunas (`Limpar ordenação` e preservação em recargas), filtro por situação `Rodando` sobre um ticket real em execução, atualização automática (`Atualizada às HH:MM:SS`), isolamento de ambientes para `homolog.restrito` e ocultação/ignoração de filtro `Solicitante (login)` para o perfil `consulta`.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/tickets/index`
* **Massa prévia:** Lote de 2 GB em `var/shared/homolog/lote_20261022/` e tickets da `MASSA`.
* **Usuários:** `admin`, `homolog.restrito` e `consulta`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Iniciar um ticket longo rodando:** entre como **`admin`**, abra **OPERAÇÃO** → **Rodar um script** → `zipar_arquivos` → `GFPREPROD`:
   * **Pasta de Origem:** `/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/var/shared/homolog/lote_20261022`
   * **Arquivo ZIP de Destino:** `/tmp/homolog_ct06.zip`
   * **Nível de Compressão:** `9`
   * Clique em **Criar ticket** → confirme na modal. Aguarde ~5–10 s até ficar **`Rodando`** (anote o `#<id>`, usado também no `CT-07`).
2. **Inspecionar lista como `admin`:**
   * Clique em **OPERAÇÃO** → **Tickets**.
   * Confira o nome da coluna (**`Situação`**, não `Status`), a presença do filtro **`Solicitante (login)`** e a descrição em linguagem simples na linha do ticket `erro_hml` (sem código técnico `EXIT_ERROR`).
   * **Testar ordenação interativa por coluna:** clique no cabeçalho **`#`** (alternando crescente `▲` / decrescente `▼` com atualização de `aria-sort`) e depois em **`Duração`** ou **`Script`**; confirme o aparecimento do botão **`Limpar ordenação`** no topo da tabela, clique nele para voltar à ordem padrão do servidor e, caso haja mais de uma página, confira o aviso informando que a ordenação atua apenas sobre a página atual.
   * Em **Situação**, marque apenas **`Rodando`** e clique em **Filtrar**.
   * No combo **`Atualizar automaticamente`** do cabeçalho da tabela, confirme que inicia em **`Não atualizar`** (selo **`Desligada`**) com as opções `3, 5, 10, 30, 60, 120 e 180 segundos`; ordene uma coluna, selecione **`3 segundos`**, confirme o selo **`Ligada (3 s)`**, **`Atualizada às HH:MM:SS`** e que a ordenação ativa permanece preservada após a recarga, clique em **`Atualizar agora`** e volte para **`Não atualizar`** (`Desligada`).
   * Teste também um disparo imediato clicando em **`Criar e ir para a lista`** no modal e confirme o redirecionamento para `/tickets/index` com a mensagem `Ticket #<N> criado com sucesso.`. Clique em **Sair**.
3. **Conferir escopo do `homolog.restrito`:**
   * Entre como **`homolog.restrito`** e abra **OPERAÇÃO** → **Tickets**.
   * Confirme que nenhum ticket de `CLONE1` ou `CLONE2` aparece na tabela. Clique em **Sair**.
4. **Conferir mascaramento de solicitante no `consulta`:**
   * Entre como **`consulta`** e abra **OPERAÇÃO** → **Tickets**.
   * Verifique que o campo **Solicitante (login)** **não** existe no formulário de filtros e anote quantas linhas aparecem.
   * Acrescente `?requested_by=op.prod` à URL (`http://127.0.0.1:18000/script_scheduling_service/tickets/index?requested_by=op.prod`) e pressione Enter.

### 5. Resultado Esperado (Critérios de Aceite)
* Ticket longo de `zipar_arquivos` aparece como **`Rodando`** no agente `agente0001`.
* `admin` visualiza tickets de todos os ambientes, coluna **`Situação`**, filtro **`Solicitante (login)`** e motivo do erro em texto simples (sem código técnico); clicar nos cabeçalhos das colunas ordena corretamente os valores numéricos, de data e de duração (vazios sempre ao final), exibe **`Limpar ordenação`** e preserva a ordenação ativa durante o **`Atualizar automaticamente`**.
* Filtro `Rodando` exibe apenas o ticket em execução; combo **`Atualizar automaticamente`** oferece `0, 3, 5, 10, 30, 60, 120, 180 s`, exibe selo **`Ligada (3 s)`** / **`Desligada`** e **`Atualizada às HH:MM:SS`**; disparo imediato via **`Criar e ir para a lista`** redireciona para `/tickets/index`.
* `homolog.restrito` não enxerga nenhum ticket de `CLONE1` ou `CLONE2`.
* `consulta` não tem o filtro **Solicitante**, vê solicitantes mascarados como `outra pessoa`, e a URL com `?requested_by=op.prod` é ignorada silenciosamente (devolve exatamente a mesma contagem de linhas).

### 6. Ações de Limpeza / Rollback
* Mantenha o ticket longo rodando para iniciar imediatamente o `CT-07` (ou cancele-o ao terminar o `CT-07` se ainda estiver executando).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 19** (`CT-06_1.png`) — Lista de tickets (`admin`).
* **Figura 20** (`CT-06_2.png`) — Filtro pela situação `Rodando`.
* **Figura 21** (`CT-06_3.png`) — Lista de tickets com atualização automática ligada (`3 s`).
* **Figura 22** (`CT-06_4.png`) — Lista de tickets do `homolog.restrito` (só ambientes do perfil).
* **Figura 23** (`CT-06_5.png`) — Lista do `consulta` com login alheio na URL (ignorado).

---

## Caso 09 — `CT-07` — Detalhe do Ticket e Visualizador de Log

### 1. Identificador e Título
`CT-07 — Detalhe do ticket e visualizador de log`

### 2. Objetivo
Validar a tela de detalhe de ticket em execução e encerrado com erro, o resumo com `Último sinal do servidor`, a leitura incremental e o download em streaming do arquivo `.log` diretamente do disco compartilhado (`[storage] log_base_dir`, sem gravação no banco e com mascaramento em tempo real), a proteção contra XSS na exibição do log (marcação HTML escapada como texto puro) e o marcador final `Log completo.` em tickets encerrados.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/tickets/detail/<id>`
* **Massa prévia:** Ticket longo rodando do `CT-06` e ticket `erro_hml` da `MASSA`.
* **Usuários:** `admin` e `homolog.restrito`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Detalhe do ticket rodando:** entre como **`admin`** e abra o detalhe do ticket longo do `CT-06` (se já terminou, dispare um novo `zipar_arquivos` com nível `9`).
   * Confira a frase no quadro superior, as 4 etapas (`Pedido criado`, `Na fila`, `Rodando`, `Terminou`) e o campo **`Último sinal do servidor`** no quadro **Resumo**.
   * No quadro **Log de execução**, clique em **`Baixar log`**.
2. **Teste de escape HTML (anti-XSS) no log:**
   * Entre como **`homolog.restrito`** e abra **OPERAÇÃO** → **Rodar um script** → `contar_linhas_arquivo` → `GFPREPROD`.
   * No parâmetro **Caminho do arquivo**, informe `/tmp/<script>alert(1)</script><b>teste_xss</b>.txt`.
   * Clique em **Criar ticket** → confirme na modal → aguarde o ticket encerrar (`Deu erro`) e abra o quadro **Log de execução**.
3. **Detalhe do ticket com erro (`erro_hml`) e validação da Fase 4 (logs 100% em disco):**
   * Abra o detalhe do ticket `erro_hml` da `MASSA`.
   * Confira os textos de **O que aconteceu**, **O que fazer agora**, **Detalhe técnico** (`FAILED / EXIT_ERROR`) e o status do quadro **Log de execução**.
   * No servidor, confirme a criação física do arquivo `var/logs/gfpreprod/contar_linhas_arquivo/AAAA/MM/DD/HH/MI/ticket_<id>_<PID>.log` (permissão `0600`) e o isolamento dos logs de aplicação em `var/logs/internal/app/agente0001/` e `var/logs/internal/app/web0001/`.

### 5. Resultado Esperado (Critérios de Aceite)
* Ticket rodando: exibe a frase **`Está rodando agora. Começou há …`**, barra de etapas única (sem linha do tempo duplicada) e **`Último sinal do servidor`** no **Resumo**.
* **Baixar log** faz download em streaming direto do disco (`GET /logs/download`, `text/plain`, `nosniff`, arquivo nomeado `ticket_<id>.log`), e a leitura fatiada (`GET /logs/chunk?offset=0`) retorna `next_offset > 0`, `terminal = true` e `unavailable = false`.
* No ticket com payload `<script>alert(1)</script><b>teste_xss</b>`, nenhum alerta JavaScript é disparado e nenhum texto fica em negrito: as tags aparecem literalmente como texto plano no log.
* No ticket `erro_hml`, aparecem **O que aconteceu**, **O que fazer agora**, o detalhe técnico (`FAILED / EXIT_ERROR`) e a indicação **`Log completo.`** no rodapé do visualizador; arquivo físico `.log` em `var/logs/` com permissão `0600` e logs internos isolados por instância em `var/logs/internal/app/<instância>/`.

### 6. Ações de Limpeza / Rollback
* Se o ticket longo do `CT-06` ainda estiver rodando, cancele-o pelo botão **Cancelar este pedido** (ou aguarde concluir) antes do `CT-08`.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 24** (`CT-07_1.png`) — Detalhe do ticket rodando, com log.
* **Figura 25** (`CT-07_2.png`) — Detalhe de ticket que deu erro.

---

## Caso 10 — `CT-08` — Cancelamento de Ticket

### 1. Identificador e Título
`CT-08 — Cancelamento de ticket`

### 2. Objetivo
Validar o cancelamento de um ticket em execução (`Rodando`), o comportamento idempotente quando uma segunda aba tenta cancelar o mesmo ticket, o encerramento real do processo pelo agente, o desaparecimento do botão de cancelamento após o término e o cancelamento imediato de um ticket agendado (`Esperando`).

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/tickets/`
* **Usuário logado:** `admin`.
* **Massa prévia:** Lote de 2 GB em `var/shared/homolog/lote_20261022/`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Criar um ticket longo (`Rodando`):** dispare `zipar_arquivos` em `GFPREPROD` (origem `.../lote_20261022`, destino `/tmp/homolog_ct08.zip`, nível `9`) e aguarde ficar **`Rodando`**.
2. **Abrir duas abas no mesmo ticket:** duplique a aba do Chrome na URL `/tickets/detail/<id>` antes de clicar em cancelar.
3. **Na Aba 1:**
   * Clique em **`Cancelar este pedido`**.
   * Leia o texto da janela modal (**`Cancelar o pedido #<id>`**) explicando que o servidor vai parar a execução em alguns segundos.
   * Clique em **`Sim, cancelar`**.
4. **Na Aba 2 (aberta antes do cancelamento):**
   * Clique também em **`Cancelar este pedido`** → **`Sim, cancelar`**.
5. **Aguardar término no agente:** volte à Aba 1 e aguarde alguns segundos até o status mudar para **`Cancelado`**. Confira que o botão **Cancelar este pedido** não aparece mais.
6. **Cancelar um ticket agendado (`Esperando`):**
   * Entre como `op.prod` e dispare `gerar_hash_arquivo` em `CLONE2` preenchendo **Agendar para (opcional)** com uma data/hora **2 horas no futuro**.
   * No modal de confirmação, verifique que o botão **`Criar e ver detalhe`** fica oculto, aparece o aviso de redirecionamento para a lista e o botão **`Criar e ir para a lista`** fica em destaque vermelho (produção). Confirme e verifique o redirecionamento automático para `/tickets/index` com `Ticket #<N> criado com sucesso.` e a etiqueta **`Agendado p/ DD/MM HH:MM`** abaixo de `Esperando`.
   * Abra o detalhe do ticket criado (status **`Esperando`**), clique em **`Cancelar este pedido`** → leia o texto ("será cancelado na hora") → clique em **`Sim, cancelar`**.

### 5. Resultado Esperado (Critérios de Aceite)
* Passo 3 (Aba 1): exibe a mensagem literal **`Cancelamento solicitado ao agente; ele vai encerrar a execução.`**
* Passo 4 (Aba 2): exibe **`O cancelamento já havia sido solicitado.`** (ou **`O ticket já estava encerrado.`**), sem erro 500.
* Passo 5: o processo no `agente0001` é encerrado, o ticket muda para **`Cancelado`** (`CANCELLED / CANCEL_USER`) e o botão **Cancelar este pedido** desaparece.
* Passo 6: o modal do disparo agendado oculta a opção de detalhe, redireciona automaticamente para a listagem geral (`/tickets/index`), e ao abrir o detalhe o ticket inicia como **`Esperando`** e muda **imediatamente** para **`Cancelado`** após a confirmação.
* Cada cancelamento grava um evento `TICKET_CANCEL` na Auditoria (validado no `CT-19`).

### 6. Ações de Limpeza / Rollback
* Nenhuma (os dois tickets já encerram como `Cancelado`).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 26** (`CT-08_1.png`) — Confirmação de cancelamento.
* **Figura 27** (`CT-08_2.png`) — Ticket após o pedido de cancelamento.

---

## Caso 11 — `CT-09` — Reexecução de Ticket

### 1. Identificador e Título
`CT-09 — Reexecução de ticket`

### 2. Objetivo
Validar a reexecução direta de um ticket concluído (`Rodar de novo com as mesmas respostas`), a criação do vínculo `Ticket original ↔ Reexecuções deste ticket`, o bloqueio com retorno ao formulário quando o cadastro do script ganha um novo parâmetro obrigatório e a ocultação do botão em tickets de terceiros.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/tickets/detail/<id>`
* **Massa prévia:** Ticket `ok_prod` (criado por `op.prod` na `MASSA`, `gerar_hash_arquivo` em `CLONE2`) e ticket `ok_admin` (criado por `admin`).
* **Usuários:** `op.prod` e `admin`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Reexecução direta válida:**
   * Entre como **`op.prod`** e abra o detalhe do ticket `ok_prod`.
   * Clique em **`Rodar de novo com as mesmas respostas`**.
   * Confira na modal o aviso de que um novo pedido será criado com as mesmas respostas e clique em **`Sim, rodar de novo`**.
   * Volte ao detalhe do ticket original `ok_prod` e confira a seção **Reexecuções**. Clique em **Sair**.
2. **Simular alteração incompatível no cadastro do script:**
   * Entre como **`admin`**, abra **ADMINISTRAÇÃO** → **Gestão de Scripts** → na linha de `gerar_hash_arquivo`, clique em **Parâmetros**.
   * Adicione o vínculo do parâmetro `termo_busca` marcado como **Obrigatório** e clique em **Salvar**. Clique em **Sair**.
3. **Tentar reexecutar após mudança no cadastro:**
   * Entre como **`op.prod`**, abra novamente o detalhe de `ok_prod` e clique em **`Rodar de novo com as mesmas respostas`** → **`Sim, rodar de novo`**.
4. **Verificar ocultação em ticket de terceiros:**
   * Ainda como `op.prod`, abra o detalhe do ticket `ok_admin` (criado por `admin` em `CLONE2`) e confira os botões no topo direito. Clique em **Sair**.
5. **Restaurar o cadastro (rollback obrigatório):**
   * Entre como **`admin`**, abra **ADMINISTRAÇÃO** → **Gestão de Scripts** → **Parâmetros** de `gerar_hash_arquivo` → remova o vínculo temporário de `termo_busca` (mantendo apenas `arq_origem` e `tipo_hash`) → clique em **Salvar**.

### 5. Resultado Esperado (Critérios de Aceite)
* Passo 1: cria o novo ticket imediatamente (lendo as respostas diretamente do snapshot JSON `submitted_params` `VARCHAR2(4000 CHAR)` em `tbsss_tickets`, sem `tbsss_ticket_answer` — Fase 5) com a mensagem literal **`Ticket #<N> criado como reexecução do ticket #<orig>.`**; o ticket original passa a listar `#<N>` na seção **Reexecuções**.
* Passo 3: detecta o novo parâmetro obrigatório ausente, **não cria ticket** e redireciona para o formulário de disparo (`/tickets/new?rerun=<orig>`) com aviso explicativo e respostas anteriores pré-carregadas.
* Passo 4: em ticket criado por outro usuário (`ok_admin`), o botão **Rodar de novo com as mesmas respostas** **não** aparece.

### 6. Ações de Limpeza / Rollback
* **Obrigatório (Passo 5):** remover o vínculo temporário `termo_busca` do script `gerar_hash_arquivo`, deixando apenas `arq_origem` e `tipo_hash`.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 28** (`CT-09_1.png`) — Confirmação de reexecução.
* **Figura 29** (`CT-09_2.png`) — Ticket criado por reexecução.

---

## Caso 12 — `CT-10` — Perfil Somente Leitura (`consulta`)

### 1. Identificador e Título
`CT-10 — Perfil somente leitura (consulta)`

### 2. Objetivo
Confirmar que um usuário do perfil `CONSULTA` visualiza tickets e logs dos seus ambientes liberados, mas não possui nenhuma ação de escrita (cancelamento, reexecução ou disparo) nem pela interface nem por acesso direto à URL.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/`
* **Usuário logado:** `consulta` (`<SENHA_INICIAL>`).
* **Massa prévia:** Tickets da `MASSA` concluídos.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Faça login como **`consulta`**.
2. Clique em **OPERAÇÃO** → **Tickets** e verifique que os tickets dos ambientes liberados aparecem na lista.
3. Clique no ticket `ok_hml` (use o `#<id_ok_hml>` anotado durante a `MASSA`) para abrir o detalhe e verifique o quadro **Log de execução** e os botões do cabeçalho.
4. Digite diretamente na barra de endereços `http://127.0.0.1:18000/script_scheduling_service/tickets/new` e pressione Enter.

### 5. Resultado Esperado (Critérios de Aceite)
* Lista de tickets carrega normalmente nos ambientes liberados ao perfil `CONSULTA`.
* Tela de detalhe exibe o log completo, porém **sem** o botão **Cancelar este pedido** e **sem** o botão **Rodar de novo com as mesmas respostas**.
* Acesso direto a `/tickets/new` retorna **HTTP 403** com a mensagem **`Você não tem permissão para abrir esta página.`**

### 6. Ações de Limpeza / Rollback
* Nenhuma (caso somente leitura).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 30** (`CT-10_1.png`) — Lista de tickets do `consulta`.
* **Figura 31** (`CT-10_2.png`) — Detalhe sem ações para o `consulta`.
* **Figura 32** (`CT-10_3.png`) — Página de acesso negado (`403`) no disparo.

---

## Caso 13 — `CT-11` — Gestão de Ambientes

### 1. Identificador e Título
`CT-11 — Gestão de Ambientes`

### 2. Objetivo
Validar o ciclo CRUD completo de ambientes (`/admin_environments/`): validação de espaços no identificador, unicidade de nome traduzida pelo nome lógico da constraint, flag `Ambiente de produção`, edição sem mudança preservando o quadro `Registro`, aceitação de DSN no formato `host/serviço` (sem porta, CR-018g) e confirmação de impacto na desativação.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/admin_environments/index`
* **Usuário logado:** `admin` (`<SENHA_NOVA_ADMIN>`).

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Entre como **`admin`** e clique em **ADMINISTRAÇÃO** → **Gestão de Ambientes**. Observe os 5 ambientes ativos e a coluna **Produção**.
2. **Testar identificador inválido com espaços:**
   * Clique em **Novo ambiente**.
   * Em **Nome**, digite `  AMBIENTE_ESPACO  ` (com espaços ao redor) ou `AMB COM ESPACO`, preencha **Descrição:** `Teste invalido` e clique em **Salvar**.
3. **Incluir ambiente válido:**
   * Preencha **Nome:** `HOMOLOG_<AAAAMMDD>_<HHMM>` (ex.: `HOMOLOG_20261207_1436`), **Descrição:** `Ambiente de teste da homologação`, **Conexão:** `10.129.177.188:1521/GFPR`.
   * Observe que a caixa **Ambiente de produção** nasce **desmarcada** (CR-017a). Clique em **Salvar**.
4. **Testar nome duplicado:**
   * Clique novamente em **Novo ambiente**, informe o **mesmo nome** `HOMOLOG_<AAAAMMDD>_<HHMM>`, preencha **Descrição:** `Duplicado` e clique em **Salvar**.
5. **Alterar e salvar sem mudança (teste do quadro Registro):**
   * Volte à lista, clique em **Editar** no ambiente `HOMOLOG_<AAAAMMDD>_<HHMM>`, altere **Descrição** para `Ambiente alterado na homologação` e clique em **Salvar**.
   * Abra **Editar** novamente, anote data/hora de **Última alteração** no quadro **Registro** e clique em **Salvar** **sem alterar nenhum campo**. Reabra **Editar** e compare **Última alteração**.
6. **Validar DSN sem porta e flag `Ambiente de produção` em `GFPREPROD`:**
   * Na lista, clique em **Editar** em `GFPREPROD` (observe que **Conexão** está no formato `10.129.177.188/GFPR`, sem porta, e **Ambiente de produção** está marcada).
   * **Desmarque** `Ambiente de produção` e clique em **Salvar**.
   * Reabra `GFPREPROD`, **marque novamente** `Ambiente de produção` e clique em **Salvar**.
7. **Testar modal de desativação e desativar o ambiente temporário:**
   * Abra `GFPREPROD` → clique em **Desativar** → confira a janela modal mostrando o impacto (scripts/perfis/regras) → clique em **Cancelar** (não desative `GFPREPROD`!).
   * Abra `HOMOLOG_<AAAAMMDD>_<HHMM>` → clique em **Desativar** → confirme na modal.

### 5. Resultado Esperado (Critérios de Aceite)
* Passo 2: recusa o nome com espaços e exibe alerta no topo (**`Alguns campos precisam de correção.`**) e no campo.
* Passo 3: ambiente `HOMOLOG_<AAAAMMDD>_<HHMM>` salvo com sucesso, com `Ambiente de produção` desmarcada.
* Passo 4: recusa a duplicidade exibindo mensagem de campo traduzida (`Já existe um ambiente com este nome.`), sem exibir erro `ORA-00001`.
* Passo 5: alteração grava normalmente; salvar sem nenhuma mudança **não** altera o carimbo de **Última alteração** no quadro **Registro**.
* Passo 6: `GFPREPROD` salva normalmente nos dois sentidos com DSN `host/serviço` sem porta (CR-018g) e volta marcado como **Produção**.
* Passo 7: modal de desativação lista o impacto antes de confirmar; `HOMOLOG_<AAAAMMDD>_<HHMM>` fica `Inativo` (preservado como evidência para o `CT-23`).

### 6. Ações de Limpeza / Rollback
* Garanta que `GFPREPROD` voltou marcado como **Ambiente de produção** e **Ativo**, e que `HOMOLOG_<AAAAMMDD>_<HHMM>` foi deixado **Inativo**.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 33** (`CT-11_1.png`) — Lista de ambientes.
* **Figura 34** (`CT-11_2.png`) — Identificador com espaços recusado.
* **Figura 35** (`CT-11_3.png`) — Nome de ambiente repetido recusado.
* **Figura 36** (`CT-11_4.png`) — Ambiente com a caixa `Ambiente de produção`.
* **Figura 37** (`CT-11_5.png`) — Confirmação de desativação de ambiente.

---

## Caso 14 — `CT-12` — Gestão de Perfis e Matriz de Permissões

### 1. Identificador e Título
`CT-12 — Gestão de Perfis e matriz de permissões`

### 2. Objetivo
Validar a listagem dos perfis do seed em português (`ADMINISTRADOR`, `OPERADOR`, `CONSULTA`) + `HOMOLOG_RESTRITO`, a proteção contra auto-desativação ou remoção de acesso administrativo do próprio perfil, a pré-visualização de alterações na Matriz de Permissões (`+código` / `-amb:nome`) e a abertura automática da matriz ao criar um novo perfil (CR-018b).

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/admin_profiles/index`
* **Usuário logado:** `admin` (`<SENHA_NOVA_ADMIN>`).

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Clique em **ADMINISTRAÇÃO** → **Gestão de Perfis** e confira que aparecem `ADMINISTRADOR`, `OPERADOR`, `CONSULTA` e `HOMOLOG_RESTRITO`.
2. **Conferir impacto de desativação:** clique em **Editar** no perfil `CONSULTA` → clique em **Desativar** → leia na modal quem será afetado (usuário `consulta`) → clique em **Cancelar** (não desative!).
3. **Testar Matriz de Permissões sem salvar (revisão cancelada):**
   * Na lista, clique em **Permissões** na linha do perfil `HOMOLOG_RESTRITO`.
   * Na aba **Funcionalidades**, marque `VIEW_AUDIT` (`Auditoria`).
   * Na aba **Ambientes**, desmarque `CLONE7`.
   * Observe o contador de alterações pendentes (`2 alterações pendentes`) e clique em **Revisar e salvar**.
   * Confira o resumo na janela modal (`+VIEW_AUDIT`, `-amb:CLONE7`) e clique em **Cancelar** para manter a matriz inalterada.
4. **Testar proteções do próprio perfil (`ADMINISTRADOR`):**
   * Na lista, clique em **Editar** em `ADMINISTRADOR`.
   * Tente desmarcar **Perfil de administrador** e salvar, e verifique que não é permitido desativar o próprio perfil nem remover o último acesso administrativo.
5. **Incluir novo perfil (abertura imediata da matriz) e desativar ao final:**
   * Clique em **Novo perfil**, preencha **Nome:** `HOMOLOG_<AAAAMMDD>_P<HHMM>`, **Descrição:** `Perfil temporário da homologação`, clique em **Salvar**.
   * Confirme o redirecionamento automático para `/admin_profiles/matrix/<id>` com mensagem de perfil criado.
   * Volte à lista de perfis, abra **Editar** em `HOMOLOG_<AAAAMMDD>_P<HHMM>`, clique em **Desativar** e confirme.

### 5. Resultado Esperado (Critérios de Aceite)
* Lista exibe `ADMINISTRADOR`, `OPERADOR`, `CONSULTA` e `HOMOLOG_RESTRITO`.
* Modal de desativação informa exatamente quantos e quais usuários ativos serão afetados.
* Matriz de permissões exibe o contador de pendências ao vivo e a modal de revisão lista as alterações no formato `+VIEW_AUDIT` / `-amb:CLONE7`.
* O sistema bloqueia remover o acesso administrativo ou desativar o próprio perfil (`Não pode ficar sem nenhum administrador ativo.`).
* Incluir um perfil redireciona imediatamente para a matriz de permissões daquele perfil (CR-018b).

### 6. Ações de Limpeza / Rollback
* Garanta que a revisão da matriz do `HOMOLOG_RESTRITO` foi **cancelada** (sem salvar) e que o perfil temporário `HOMOLOG_<AAAAMMDD>_P<HHMM>` foi **desativado**.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 38** (`CT-12_1.png`) — Lista de perfis.
* **Figura 39** (`CT-12_2.png`) — Desativação de perfil com usuários afetados.
* **Figura 40** (`CT-12_3.png`) — Matriz de permissões (aba Ambientes).
* **Figura 41** (`CT-12_4.png`) — Revisão das alterações da matriz.
* **Figura 42** (`CT-12_5.png`) — Perfil incluído: matriz aberta na hora.

---

## Caso 15 — `CT-13` — Tela "Quem Pode o Quê"

### 1. Identificador e Título
`CT-13 — Quem pode o quê`

### 2. Objetivo
Validar o relatório de auditoria de acessos (`/admin_profiles/who_can`) nas visões **Por script** e **Por ambiente**, os textos atualizados (`tem Rodar Scripts…`, sem `Disparar Scripts`), o link direto do perfil para sua matriz e o bloqueio `403` para não administradores.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/admin_profiles/who_can`
* **Usuários:** `admin` e `op.prod`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Entre como **`admin`**, abra **ADMINISTRAÇÃO** → **Gestão de Perfis** e clique no botão **Quem pode o quê** (canto superior direito).
2. **Consulta por script:** selecione o script `contar_linhas_arquivo` e clique em **Consultar**.
   * Observe os perfis ativos listados, o motivo (`tem Rodar Scripts…`), os ambientes e os usuários ativos.
   * Clique no nome do perfil `HOMOLOG_RESTRITO` na tabela e confirme que abre a matriz de permissões daquele perfil.
3. **Consulta por ambiente:** volte para **Quem pode o quê**, troque para a aba/modo **Por ambiente**, selecione `GFPREPROD` e clique em **Consultar**. Clique em **Sair**.
4. **Bloqueio de não administrador:** entre como **`op.prod`** e acesse diretamente `http://127.0.0.1:18000/script_scheduling_service/admin_profiles/who_can`.

### 5. Resultado Esperado (Critérios de Aceite)
* Consulta por script lista `ADMINISTRADOR`, `OPERADOR` e `HOMOLOG_RESTRITO`, motivo usando **`Rodar Scripts`** (nunca `Disparar Scripts`), ambientes e usuários ativos.
* Clicar no nome do perfil redireciona para `/admin_profiles/matrix/<id>`.
* Consulta por ambiente lista corretamente quem pode rodar quais scripts em `GFPREPROD`.
* Para `op.prod`, retorna **HTTP 403** (`Você não tem permissão para abrir esta página.`).

### 6. Ações de Limpeza / Rollback
* Nenhuma (caso somente leitura).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 43** (`CT-13_1.png`) — `Quem pode o quê`: perfis que podem rodar `contar_linhas_arquivo`.

---

## Caso 16 — `CT-14` — Gestão de Usuários (Bloqueio, Desbloqueio e Redefinição de Senha)

### 1. Identificador e Título
`CT-14 — Gestão de Usuários`

### 2. Objetivo
Validar o bloqueio automático de conta após 5 falhas consecutivas de login, o filtro `Bloqueados`, a redefinição de senha com política de complexidade, a rejeição de caracteres de controle em texto livre, o desbloqueio administrativo, a confirmação de desativação e a ausência de botão `Desativar` no próprio usuário logado.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/default/login` e `/admin_users/index`
* **Usuários:** `consulta` (`<SENHA_INICIAL>`), `admin` (`<SENHA_NOVA_ADMIN>`) e `op.prod`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Provocar bloqueio real da conta `consulta`:**
   > **ATENÇÃO:** Este passo bloqueia propositalmente o usuário `consulta` por 15 minutos e em seguida o desbloqueia como `admin`. Nunca faça isso com o único `admin` ativo!
   * Na tela de login, tente entrar com **Usuário:** `consulta` e **Senha:** `SenhaErrada01!` **5 vezes seguidas**. Na 5ª (ou 6ª) tentativa, observe a mensagem de conta bloqueada.
2. **Inspecionar lista e filtro `Bloqueados` como `admin`:**
   * Entre como **`admin`** e abra **ADMINISTRAÇÃO** → **Gestão de Usuários**.
   * Confira os 4 usuários (`admin`, `op.prod`, `consulta`, `homolog.restrito`).
   * Em filtros, selecione **Situação / Bloqueio:** `Bloqueados` e clique em **Filtrar**. Confirme que `consulta` aparece como bloqueado.
3. **Desbloquear `consulta`:**
   * Clique em **Editar** em `consulta` (ou no botão **Desbloquear**), clique em **Desbloquear** e confirme.
4. **Testar validações em `op.prod`:**
   * Abra **Editar** no usuário `op.prod`.
   * Clique em **Desativar** → observe a modal de confirmação → clique em **Cancelar** (não desative!).
   * Na seção **Redefinir senha**, informe uma senha fraca (`123`) e clique em **Redefinir senha** — observe a recusa explicativa.
   * Redefina a senha de `op.prod` para a própria **`<SENHA_INICIAL>`** (para manter a senha documentada intacta) e confirme que a senha não aparece em texto claro na tela.
   * No campo **Nome**, tente salvar texto com caractere de controle (ex.: quebra/tabulação via colagem) se testável, confirmando a rejeição de controle.
5. **Confirmar proteção do próprio usuário:**
   * Abra **Editar** no próprio usuário `admin` e confirme que **não existe** o botão **Desativar**. Clique em **Sair**.
6. **Confirmar retorno do `consulta`:**
   * Na tela de login, entre com `consulta` e `<SENHA_INICIAL>`. Clique em **Sair**.

### 5. Resultado Esperado (Critérios de Aceite)
* Após 5 falhas, o `consulta` recebe mensagem de conta bloqueada (**`Houve muitas tentativas com a senha errada. Espere … minutos ou peça ao administrador para desbloquear.`**).
* Filtro `Bloqueados` exibe o usuário `consulta`; botão **Desbloquear** libera a conta imediatamente com mensagem de sucesso.
* Senha fora da política é recusada com explicação dos requisitos; senha válida é aceita sem nunca aparecer na tela.
* Próprio usuário `admin` não exibe botão **Desativar**.
* Usuário `consulta` volta a entrar normalmente com `<SENHA_INICIAL>`.

### 6. Ações de Limpeza / Rollback
* Garanta que `consulta` foi **desbloqueado** e testado no login, e que `op.prod` permanece **Ativo** com `<SENHA_INICIAL>`.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 44** (`CT-14_1.png`) — Lista de usuários.
* **Figura 45** (`CT-14_2.png`) — Edição de usuário.

---

## Caso 17 — `CT-15` — Dicionário de Parâmetros

### 1. Identificador e Título
`CT-15 — Dicionário de Parâmetros`

### 2. Objetivo
Validar a listagem do Dicionário de Parâmetros (`/admin_parameters/`), a criação de parâmetro sigiloso (`sensitive = Y`) com alerta de credenciais, o testador interativo de regex (`Testar`) e o bloqueio de desativação para parâmetros em uso por scripts ativos.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/admin_parameters/index`
* **Usuário logado:** `admin` (`<SENHA_NOVA_ADMIN>`).

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Entre como **`admin`** e clique em **ADMINISTRAÇÃO** → **Gestão de Parâmetros**. Confira os parâmetros do seed (`arq_origem`, `caminho_arquivo`, `tipo_hash`, etc.).
2. **Criar um parâmetro sigiloso com regex (e validar limite de 100 caracteres):**
   * Clique em **Novo parâmetro** e confira que **Código** e **Flag** aceitam até **100 caracteres** (`maxlength="100"`).
   * Preencha:
     * **Código:** `documento_cliente_hml`
     * **Rótulo:** `Documento do Cliente (Homolog)`
     * **Tipo de componente:** `TEXT` (Texto)
     * **Expressão regular de validação:** `^[0-9]{11}$`
     * Marque a caixa **Valor sigiloso** (observe o aviso explicando que parâmetros sigilosos vão exclusivamente em memória via `SSS_PARAM_<CÓDIGO>`, ficam visíveis no banco e não devem guardar credenciais de ambiente — use `secrets.cfg` — além da irreversibilidade).
   * Clique em **Salvar**.
3. **Testar a regex na tela de edição:**
   * Reabra **Editar** em `documento_cliente_hml`.
   * No campo de teste da regex, digite `12345678901` e clique em **Testar** (valor válido).
   * Troque para `abc123` e clique em **Testar** (valor inválido).
4. **Verificar proteção de parâmetro em uso:**
   * Volte à lista e abra **Editar** no parâmetro `caminho_arquivo` (vinculado ao script ativo `contar_linhas_arquivo`).

### 5. Resultado Esperado (Critérios de Aceite)
* Parâmetro `documento_cliente_hml` salvo com sucesso e exibindo o aviso de parâmetro sigiloso.
* Botão **Testar** aceita `12345678901` e recusa `abc123` com mensagem clara.
* Em `caminho_arquivo`, o botão **Desativar** **não** aparece e há um aviso explicando que ele é usado por script ativo (e o que fazer antes de desativar).

### 6. Ações de Limpeza / Rollback
* O parâmetro `documento_cliente_hml` fica cadastrado sem vínculo com scripts como evidência (será reutilizado no `CT-24` para validar que `Valor sigiloso` não volta atrás).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 46** (`CT-15_1.png`) — Lista de parâmetros.
* **Figura 47** (`CT-15_2.png`) — Parâmetro sigiloso.
* **Figura 48** (`CT-15_3.png`) — Parâmetro usado por script ativo (sem `Desativar`, com aviso).

---

## Caso 18 — `CT-16` — Gestão de Scripts, Homologação e Vínculo de Parâmetros

### 1. Identificador e Título
`CT-16 — Gestão de Scripts, homologação e vínculo de parâmetros`

### 2. Objetivo
Validar a obrigatoriedade e o limite de **50 caracteres** de **Grupo** (`script_group`), **Categoria** (`category`) e **Etapa** (`stage`), a coluna **Código** (`#id`) antes de **Nome** na lista, o bloco informativo da pasta exclusiva `script_<id>` e o atalho **`Entradas do script`** na edição (criação idempotente em `0750` sem criar `SSS_ENTRADA_*` em `tbsss_upload_dirs`), as regras de segurança de caminho de arquivo de script (`path_file` relativo à pasta base `scripts_ambiente/`, CR-023), a recusa de caminhos inseguros (`./`, `..`, diretórios do sistema, pasta do SSS, barra final), a recusa do nome reservado `App`, a nota de conferência pelo agente em caminho inexistente no nó web, a tela de **Homologação** por ambiente, a tela de **Parâmetros** com prévia do comando e a **Ordem de exibição** (`sort_order`, CR-041): coluna **Ordem** na lista, que continua por nome; padrão 100; faixa de 0 a 99999; efeito em **Rodar um script**; e auditoria.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/admin_scripts/index`
* **Usuário logado:** `admin` (`<SENHA_NOVA_ADMIN>`).

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Clique em **ADMINISTRAÇÃO** → **Gestão de Scripts**. Confira que a lista exibe a coluna **Código** (`#id`) antes de **Nome** e que os 14 utilitários aparecem com caminho relativo (`utilitarios/...`).
2. Abra **Editar** em `contar_linhas_arquivo` (caminho atual: `utilitarios/contar_linhas_arquivo.sh`), confirme a exibição do código `#<id>`, da pasta exclusiva `script_<id>` e do atalho **`Entradas do script`**, e leia os textos de ajuda dos campos **Nome** (limite de 60 caracteres e exemplo), **Arquivo do script** (exemplos de caminho relativo e absoluto) e **Montagem dos argumentos** (exemplos de `NOMEADO`, `POSICIONAL` e `NENHUM`).
3. **Testar caminhos inválidos/proibidos (um por vez, clicando em Salvar):**
   * `./contar_linhas_arquivo.sh`
   * `/opt/automacoes/../scripts/contar.sh`
   * `utilitarios/../contar.sh`
   * `/etc/passwd`
   * `/opt/automacoes/scripts/`
   * `/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/x.py`
4. **Testar nome reservado e obrigatoriedade de Grupo / Categoria / Etapa (até 50 caracteres):**
   * Abra **Novo script**, digite **Nome:** `App`, preencha **Grupo:** `DIAGNOSTICO`, **Categoria:** `HOMOLOGACAO`, **Etapa:** `TESTE` e os demais obrigatórios e clique em **Salvar**.
   * Em **Novo script** (ou **Editar** em `contar_linhas_arquivo`), tente salvar com **Grupo**, **Categoria** ou **Etapa** vazio/apenas espaços, e depois com **51 caracteres**; confirme a recusa sem truncamento, verificando que exatamente **50 caracteres** são aceitos.
5. **Testar arquivo inexistente no nó web:** reabra **Editar** em `contar_linhas_arquivo`, troque **Arquivo do script** para `/opt/automacoes/scripts/nao_existe_neste_no.sh` e clique em **Salvar**.
6. **Restaurar caminho original (obrigatório):**
   * Reabra **Editar** em `contar_linhas_arquivo`, volte **Arquivo do script** para `utilitarios/contar_linhas_arquivo.sh` e clique em **Salvar**.
7. **Conferir Homologação e Vínculo de Parâmetros:**
   * Na lista, clique em **Homologação** em `contar_linhas_arquivo` e confirme os 5 ambientes ativos marcados.
   * Clique em **Parâmetros** em `contar_linhas_arquivo` e confira os parâmetros vinculados e a prévia do comando montado.
8. **Conferir a Ordem de exibição (CR-041):**
   * Na lista de **Gestão de Scripts**, confira a coluna **Ordem** e que a lista continua em ordem alfabética do nome.
   * Em **OPERAÇÃO** → **Rodar um script**, anote o script do **último** cartão (no seed, `substituir_texto`).
   * Abra **Editar** nesse script: o campo **Ordem de exibição** mostra `100`. Digite `100000` e clique em **Salvar**; depois digite `10` e clique em **Salvar**.
   * Volte a **Rodar um script** e confira que o script passou a ser o **primeiro** cartão, com o ramo dele no topo da árvore.
   * Em **ADMINISTRAÇÃO** → **Auditoria**, filtre a entidade **Scripts** e a ação `UPDATE` e confira a linha do script.
   * Reabra **Editar** no script, volte a **Ordem de exibição** para `100` e clique em **Salvar**.

### 5. Resultado Esperado (Critérios de Aceite)
* Cada caminho proibido do Passo 3 é recusado com mensagem literal específica:
  * `./...` e `.../`: **`Escreva o caminho sem // repetida, sem ./ e sem / no fim.`**
  * `..`: **`O caminho não pode conter '..'.`**
  * `/etc/passwd`: **`Scripts não podem ficar em pastas do sistema (/bin, /sbin, /usr, /lib, /etc, /boot, /proc, /sys, /dev, /root).`**
  * Pasta da aplicação: **`Scripts não podem ficar na pasta da aplicação do SSS, que é trocada a cada atualização. Use outra pasta.`**
* Nome `App` é recusado com **`Este nome é reservado pelo sistema. Escolha outro.`**; **Grupo**, **Categoria** e **Etapa** vazios ou acima de **50 caracteres** são recusados com mensagem específica no campo (sem truncamento silencioso), aceitando até **50 caracteres**.
* Caminho válido que não existe no nó web (`/opt/automacoes/scripts/nao_existe_neste_no.sh`) **é salvo** exibindo a nota informativa de que o agente confere o arquivo na execução (CR-011).
* Ao salvar `contar_linhas_arquivo`, a pasta exclusiva `script_<id>` existe em disco (`0750`) sob `<input_base_dir>` e nenhum diretório automático `SSS_ENTRADA_*` é criado em **Diretórios de Upload** (`tbsss_upload_dirs`).
* A lista de **Gestão de Scripts** mostra **Código** antes de **Nome**, e o formulário de edição mostra `#<id>`, `script_<id>` e o botão **`Entradas do script`**.
* Telas **Homologação** (5 ambientes ativos) e **Parâmetros** (com prévia do comando) carregam corretamente.
* **Ordem de exibição:** `100000` é recusado com **`Informe um número de 0 a 99999, ou deixe em branco para o padrão (100).`**, sem gravar; `10` é salvo (**`Script salvo com sucesso.`**) e o script passa a ser o primeiro em **Rodar um script**; a auditoria `UPDATE` traz **`sort_order: 100 -> 10`**; a lista do cadastro continua por nome; com `100` de volta, **Rodar um script** volta à ordem de antes.

### 6. Ações de Limpeza / Rollback
* **Obrigatório (Passo 6):** restaurar **Arquivo do script** de `contar_linhas_arquivo` para `utilitarios/contar_linhas_arquivo.sh`.
* **Obrigatório (Passo 8):** devolver a **Ordem de exibição** do script alterado para `100`.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 49** (`CT-16_1.png`) — Lista de scripts.
* **Figura 50** (`CT-16_2.png`) — Edição de script com caminho completo.
* **Figura 51** (`CT-16_3.png`) — Script salvo com a nota de conferência pelo agente.
* **Figura 52** (`CT-16_4.png`) — Homologação por ambiente.
* **Figura 53** (`CT-16_5.png`) — Vínculo de parâmetros.
* **Figura 54** (`CT-16_6.png`) — Gestão de Scripts: script com a ordem de exibição 10 (CR-041).
* **Figura 55** (`CT-16_7.png`) — Rodar um script: o script primeiro pela ordem de exibição (CR-041).

---

## Caso 19 — `CT-17` — Regras de Agendamento

### 1. Identificador e Título
`CT-17 — Regras de Agendamento`

### 2. Objetivo
Validar criação de regra de agendamento em etapas (script → ambiente → recorrência/parâmetros), validação de expressões CRON inválidas e datas impossíveis (`31/02`), cálculo em tempo real da prévia `Próximas execuções`, filtro de ambiente em lista suspensa, pausa com confirmação e retomada com recálculo da próxima execução.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/schedules/index`
* **Usuário logado:** `admin` (`<SENHA_NOVA_ADMIN>`).

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Clique em **ADMINISTRAÇÃO** → **Regras de Agendamento** e clique em **Nova regra**.
2. **Etapa 1:** use a busca e selecione o script `contar_linhas_arquivo`.
3. **Etapa 2:** na lista de ambientes clicáveis (5 ambientes), selecione **`GFPREPROD`**.
4. **Testar validações CRON:**
   * Preencha **Nome da regra:** `HOMOLOG_<AAAAMMDD>_DIARIA_<HHMM>`.
   * Em **Tipo de recorrência**, escolha **`CRON`**.
   * Em **Expressão CRON**, digite `61 * * * *` e observe a prévia/erro (ou clique em **Incluir regra**).
   * Troque **Expressão CRON** para `0 8 31 2 *` (31 de fevereiro) e observe o erro.
5. **Criar regra diária válida para disparar em 3–5 minutos:**
   * Troque **Tipo de recorrência** para **`Diária` (`DAILY`)**.
   * Em **Horário**, informe o horário atual do servidor somado de **4 minutos** (ex.: se agora são `14:46`, informe `14:50`).
   * Confira o quadro **Próximas execuções** exibindo as datas calculadas.
   * No cartão **Parâmetros**, preencha **Caminho do arquivo:** `/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/var/shared/homolog/clientes_20261022.txt`.
   * Clique em **Incluir regra**.
6. **Validar lista, filtro, pausa e retomada:**
   * Na lista de **Regras de Agendamento**, verifique que o filtro **Ambiente** é uma lista suspensa (`select`) e não texto livre.
   * Filtre pela regra criada, clique em **Pausar** → leia a modal de confirmação → clique em **Confirmar** (observe a situação mudar para `Pausado`).
   * Clique em **Ativar** (retomar) para deixar a regra ativa novamente antes do horário programado (usada no `CT-18`).

### 5. Resultado Esperado (Critérios de Aceite)
* `61 * * * *` recusado com **`Campo minuto: 61 fora da faixa 0–59.`**
* `0 8 31 2 *` recusado com **`A expressão não ocorre nos próximos 1461 dias a partir do início.`**
* Prévia **Próximas execuções** exibe datas/horários coerentes com a regra diária.
* Regra `HOMOLOG_<AAAAMMDD>_DIARIA_<HHMM>` salva com sucesso; pausar muda status para **`Pausado`** com mensagem de confirmação; retomar recalcula `Próxima execução` e reativa a regra.

### 6. Ações de Limpeza / Rollback
* **Deixe a regra ATIVA** para o `CT-18` (ela será pausada definitivamente no `ENCERRAMENTO`).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 56** (`CT-17_1.png`) — Nova regra: escolha do script.
* **Figura 57** (`CT-17_2.png`) — Nova regra: escolha do ambiente.
* **Figura 58** (`CT-17_3.png`) — Edição de regra com prévia.
* **Figura 59** (`CT-17_4.png`) — Lista de regras de agendamento.
* **Figura 60** (`CT-17_5.png`) — Confirmação de pausa.

---

## Caso 20 — `CT-18` — Agenda dos Próximos 7 Dias e Disparo Automático

### 1. Identificador e Título
`CT-18 — Agenda dos próximos 7 dias`

### 2. Objetivo
Validar a tela **OPERAÇÃO** → **Agenda** (`/schedules/agenda`), o link da regra para seu formulário, o bloqueio `403` para perfis sem `MANAGE_SCHEDULES` (`op.prod`) e o desdobro real da regra do `CT-17` pelo agente, gerando um ticket automático com selo `agend.` na fila.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/schedules/agenda`
* **Massa prévia:** Regra ativa `HOMOLOG_<AAAAMMDD>_DIARIA_<HHMM>` criada no `CT-17` programada para rodar nos próximos minutos.
* **Usuários:** `admin` e `op.prod`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Entre como **`admin`** e clique em **OPERAÇÃO** → **Agenda**.
2. Confira que a regra `HOMOLOG_<AAAAMMDD>_DIARIA_<HHMM>` aparece listada nos próximos 7 dias com a recorrência em palavras e o aviso de que a agenda é uma previsão.
3. Clique no nome da regra e confirme que abre `/schedules/form/<id>`. Clique em **Sair**.
4. **Testar bloqueio para `op.prod`:** entre como **`op.prod`** e acesse diretamente `http://127.0.0.1:18000/script_scheduling_service/schedules/agenda`. Clique em **Sair**.
5. **Confirmar geração real do ticket agendado:**
   * Aguarde passar o horário configurado no `CT-17` (+ ~15 segundos).
   * Entre como **`admin`**, clique em **OPERAÇÃO** → **Tickets**, filtre por **Origem:** `Agendamento` e clique em **Filtrar**.

### 5. Resultado Esperado (Critérios de Aceite)
* Tela **Agenda** exibe a regra ativa com recorrência legível em português e link funcional para `/schedules/form/<id>`.
* Acesso direto de `op.prod` a `/schedules/agenda` retorna **HTTP 403**.
* Na fila de tickets filtrada por **Origem = Agendamento**, aparece o ticket criado automaticamente no horário exato da regra, exibindo o selo **`agend.`** e terminando em **`Deu certo`** no `agente0001`.

### 6. Ações de Limpeza / Rollback
* Nenhuma agora (a regra permanece ativa até o `CT-24` / `CT-27` e é pausada no `ENCERRAMENTO`).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 61** (`CT-18_1.png`) — Agenda dos próximos 7 dias.
* **Figura 62** (`CT-18_2.png`) — Ticket criado pela regra de agendamento (selo `agend.`).

---

## Caso 21 — `CT-19` — Auditoria: Trilha, Filtros e Exportação CSV

### 1. Identificador e Título
`CT-19 — Auditoria: trilha, filtros e exportação CSV`

### 2. Objetivo
Validar a tela **ADMINISTRAÇÃO** → **Auditoria** (`/audit/index`) separada do painel **Agentes**, os nomes simples de ações/entidades com código ao lado (CR-018b), os registros `TICKET_CANCEL` do `CT-08`, a trava de período acima de 90 dias sem filtro seletivo, a exportação CSV (`;` e cabeçalho em português) e a auto-auditoria da exportação (`AUDIT_EXPORT`).

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/audit/index`
* **Usuário logado:** `admin` (`<SENHA_NOVA_ADMIN>`).
* **Massa prévia:** Cancelamentos realizados no `CT-08`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Clique em **ADMINISTRAÇÃO** → **Auditoria**. Confirme que não há aba `Agentes` aqui (ela fica em **OPERAÇÃO** → **Agentes**) e que a lista exibe ações em nome simples com o código técnico ao lado.
2. **Filtrar por cancelamento:** no campo **Ação**, selecione **`Cancelamento de ticket`** (`TICKET_CANCEL`) e clique em **Filtrar**. Confira os cancelamentos do `CT-08`.
3. **Testar limite de 90 dias:** clique em **Limpar**, preencha **De** com uma data **120 dias atrás** (deixando **Ator** vazio) e clique em **Filtrar**.
4. **Período longo com filtro seletivo:** mantendo a data de 120 dias atrás, preencha **Ator:** `admin` e clique em **Filtrar**.
5. **Exportar CSV:** clique no botão **Exportar CSV**, salve o arquivo baixado e abra-o em um editor de texto simples.
6. **Confirmar auto-auditoria:** limpe os filtros, filtre **Ação** por `Exportação de auditoria` (`AUDIT_EXPORT`) e clique em **Filtrar**.

### 5. Resultado Esperado (Critérios de Aceite)
* Cancelamentos do `CT-08` aparecem como `Cancelamento de ticket` (`TICKET_CANCEL`), um registro por pedido.
* Período acima de 90 dias sem filtro seletivo é recusado com mensagem clara; informando `Ator = admin`, a consulta é aceita.
* Arquivo exportado tem o nome `auditoria_AAAAMMDD_HHMMSS.csv`, separador `;`, cabeçalho exato `ID;Data/hora;Ator;IP de origem;Ação;Entidade;ID da entidade;Detalhe` e mantém os códigos técnicos das ações (`LOGIN_OK`, `TICKET_CANCEL`, etc.).
* A própria exportação fica gravada na trilha como **`AUDIT_EXPORT`**, registrando os filtros aplicados e a quantidade de linhas exportadas.

### 6. Ações de Limpeza / Rollback
* Nenhuma (caso somente leitura).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 63** (`CT-19_1.png`) — Trilha de auditoria.
* **Figura 64** (`CT-19_2.png`) — Filtro por ação `TICKET_CANCEL`.
* **Figura 65** (`CT-19_3.png`) — Período acima do limite.
* **Figura 66** (`CT-19_4.png`) — Exportação registrada na trilha.

---

## Caso 22 — `CT-20` — Painel de Agentes

### 1. Identificador e Título
`CT-20 — Painel de agentes`

### 2. Objetivo
Validar a tela dedicada **OPERAÇÃO** → **Agentes** (`/audit/agents`), exibindo o(s) agente(s) real(is) do servidor 3067 (`agente0001` atendendo todos os 5 ambientes), saúde (`OK`), último heartbeat, ambientes atendidos, pasta base de scripts, legenda de limiares e atualização automática ao vivo.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/audit/agents`
* **Usuário logado:** `admin` (`<SENHA_NOVA_ADMIN>`).

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Clique em **OPERAÇÃO** → **Agentes**.
2. Confira se o item **Agentes** aparece destacado como ativo no menu e o título da página é `Agentes`.
3. Inspecione a linha do `agente0001` (`GFPREPROD,CLONE2,CLONE1,CLONE6,CLONE7`), verificando saúde `OK`, hostname `brtlvlty3067sl`, versão `1.0.0-dev+...`, heartbeat e pasta base `/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/scripts_ambiente`.
4. Leia a legenda de saúde/limiares e aguarde ~10 segundos na página sem recarregar, observando o texto de atualização automática.

### 5. Resultado Esperado (Critérios de Aceite)
* O agente aparece saudável (`OK`), com os 5 ambientes atendidos, heartbeat recente e pasta base correta.
* Legenda de estados (`OK`, `Atrasado`, `Em risco`, `Offline`) e limiares visível.
* Texto **`Atualizado às HH:MM:SS`** atualiza sozinho sem recarregar a página.

### 6. Ações de Limpeza / Rollback
* Nenhuma (caso somente leitura).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 67** (`CT-20_1.png`) — Painel de agentes.

---

## Caso 23 — `CT-21` — Controle de Acesso Direto pela URL e Proteção contra Open Redirect

### 1. Identificador e Título
`CT-21 — Controle de acesso direto pela URL`

### 2. Objetivo
Garantir que a autorização RBAC é aplicada estritamente no servidor (não apenas ocultando itens de menu), retornando `403` para funcionalidades proibidas, `404` para recursos fora do escopo (sem vazar sua existência) e ignorando URLs externas no parâmetro `next` do login (proteção contra Open Redirect).

### 3. Pré-requisitos e Ambiente
* **URL Base:** `http://127.0.0.1:18000/script_scheduling_service`
* **Massa prévia:** Ticket `ok_prod` (use o `#<id_ok_prod>` anotado durante a `MASSA`, ambiente `CLONE2`, fora do escopo do `homolog.restrito`).
* **Usuários:** `op.prod`, `homolog.restrito` e `consulta`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Como `op.prod`:** acesse diretamente na barra de endereços (um por vez):
   * `/admin_users/index`
   * `/audit/index`
   * `/schedules/agenda`
   * `/admin_profiles/who_can`
   * Clique em **Sair**.
2. **Como `homolog.restrito`:**
   * Acesse diretamente `/tickets/detail/<id_do_ok_prod>` (ticket do ambiente `CLONE2`, fora do perfil).
   * Abra `/tickets/index` e inspecione o código-fonte da página (`Ctrl+U`), buscando por `CLONE1` e `CLONE2`.
   * Clique em **Sair**.
3. **Como `consulta`:** acesse diretamente `/tickets/catalog`. Clique em **Sair**.
4. **Teste de Open Redirect no login:**
   * Deslogado, acesse `http://127.0.0.1:18000/script_scheduling_service/default/login?next=https://evil.example/roubo`.
   * Faça login como `homolog.restrito` (`<SENHA_INICIAL>`).

### 5. Resultado Esperado (Critérios de Aceite)
* Passo 1: todas as 4 URLs administrativas retornam **HTTP 403** (`Você não tem permissão para abrir esta página.`).
* Passo 2: ticket de `CLONE2` retorna **HTTP 404** (`Não encontramos o que você procurou.`); `CLONE1` e `CLONE2` não aparecem no HTML das listas do `homolog.restrito`.
* Passo 3: `/tickets/catalog` retorna **HTTP 403** para `consulta`.
* Passo 4: após o login, o SSS ignora `https://evil.example/roubo` e redireciona seguramente para `http://127.0.0.1:18000/script_scheduling_service/default/index`.

### 6. Ações de Limpeza / Rollback
* Nenhuma (caso somente leitura).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 68** (`CT-21_1.png`) — Erro `404` em ticket fora do escopo.

---

## Caso 24 — `CT-22` — Tema Escuro e Uso em Celular (360 px)

### 1. Identificador e Título
`CT-22 — Tema escuro e uso em celular`

### 2. Objetivo
Validar a adaptação automática ao tema escuro (`prefers-color-scheme: dark`), incluindo contraste de tabelas e gráficos SVG, e a responsividade sem rolagem horizontal em telas estreitas de celular (`360 px`).

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/`
* **Usuário logado:** `homolog.restrito` (ou `admin`) no Google Chrome com DevTools (`F12`).

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Simular tema escuro no Chrome:** abra o DevTools (`F12`) → `Ctrl+Shift+P` → digite `Emulate CSS prefers-color-scheme: dark` e pressione Enter.
2. Abra o detalhe de um ticket concluído (`/tickets/detail/<id>`) e depois o histórico de `contar_linhas_arquivo` (com o gráfico de 30 dias). Confira contraste, legibilidade e cores das barras do gráfico.
3. Desative a emulação de tema escuro (`Emulate CSS prefers-color-scheme: light`).
4. **Simular celular (`360 × 780 px`):** no DevTools, clique no ícone de dispositivo móvel (`Toggle device toolbar`, `Ctrl+Shift+M`) e defina a largura para **`360`** px.
5. Navegue para o **Painel Inicial** (`/default/index`) e depois para **OPERAÇÃO** → **Rodar um script** (`/tickets/catalog`), tentando rolar a página horizontalmente.

### 5. Resultado Esperado (Critérios de Aceite)
* No tema escuro, fundos, textos, selos e barras do gráfico SVG trocam para a paleta escura mantendo alto contraste legível.
* Em `360 px`, tanto o Painel Inicial quanto os cartões de `Rodar um script` se reorganizam verticalmente **sem barra de rolagem horizontal** (`scrollWidth <= clientWidth`), sem cortar botões nem campos.

### 6. Ações de Limpeza / Rollback
* Feche o modo responsivo / emulação no DevTools do Chrome.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 69** (`CT-22_1.png`) — Tema escuro (detalhe do ticket).
* **Figura 70** (`CT-22_2.png`) — Tema escuro (histórico com gráfico).
* **Figura 71** (`CT-22_3.png`) — Painel inicial em `360 px`.
* **Figura 72** (`CT-22_4.png`) — `Rodar um script` em `360 px`.

---

## Caso 25 — `CT-23` — Quadro "Registro": Quem Criou e Quem Alterou

### 1. Identificador e Título
`CT-23 — Quadro Registro: quem criou e quem alterou`

### 2. Objetivo
Validar as colunas de registro (`CR-006`) exibidas no quadro **Registro** nas telas de edição e detalhe: item criado na instalação (`Sistema (instalação)` / `Nunca alterado`), item alterado pela tela (`admin`), ticket finalizado pelo agente (`op.prod` → `Sistema (agente agente0001)`) e ausência do quadro em formulários de inclusão.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/`
* **Usuário logado:** `admin` (`<SENHA_NOVA_ADMIN>`).
* **Massa prévia:** Perfil `CONSULTA` (nunca alterado), ambiente `HOMOLOG_<AAAAMMDD>_<HHMM>` (alterado no `CT-11`) e ticket `ok_prod` (criado por `op.prod` e finalizado por `agente0001`).

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Item nunca alterado (seed):** abra **ADMINISTRAÇÃO** → **Gestão de Perfis** → **Editar** em `CONSULTA` e leia o quadro **Registro**.
2. **Item alterado pela tela:** abra **ADMINISTRAÇÃO** → **Gestão de Ambientes** → **Editar** em `HOMOLOG_<AAAAMMDD>_<HHMM>` (desativado no `CT-11`) e leia o quadro **Registro**.
3. **Ticket finalizado por agente:** abra **OPERAÇÃO** → **Tickets** → detalhe de `ok_prod` e leia o quadro **Registro**.
4. **Inclusão sem quadro Registro:** clique em **ADMINISTRAÇÃO** → **Gestão de Ambientes** → **Novo ambiente** e confirme que o quadro **Registro** não é exibido.

### 5. Resultado Esperado (Critérios de Aceite)
* Perfil `CONSULTA`: `Criado em <data> por Sistema (instalação)` e `Última alteração: Nunca alterado`.
* Ambiente `HOMOLOG_<AAAAMMDD>_<HHMM>`: `Criado em <data> por admin` e `Última alteração <data> por admin`.
* Ticket `ok_prod`: `Criado em <data> por op.prod` e `Última alteração <data> por Sistema (agente agente0001)`.
* Tela de inclusão (`Novo ambiente`) **não** exibe o quadro **Registro**.

### 6. Ações de Limpeza / Rollback
* Nenhuma (caso somente leitura).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 73** (`CT-23_1.png`) — Perfil nunca alterado (`CONSULTA`).
* **Figura 74** (`CT-23_2.png`) — Ambiente alterado pela tela.
* **Figura 75** (`CT-23_3.png`) — Quadro `Registro` no detalhe do ticket.

---

## Caso 26 — `CT-24` — Robustez do Scheduler e Validações de Segurança na Interface (CR-007)

### 1. Identificador e Título
`CT-24 — Robustez do scheduler na interface`

### 2. Objetivo
Validar as proteções anti-ReDoS no Dicionário de Parâmetros, a irreversibilidade da flag `Valor sigiloso`, o horizonte máximo de 366 dias no agendamento pontual de ticket, a concorrência otimista ao pausar a mesma regra em duas abas simultâneas e o mascaramento do ator no quadro `Registro` conforme o perfil (`outra pessoa` vs. `você`).

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/`
* **Massa prévia:** Parâmetro `documento_cliente_hml` (`CT-15`), regra ativa `HOMOLOG_<AAAAMMDD>_DIARIA_<HHMM>` (`CT-17`) e ticket `ok_prod` (`MASSA`).
* **Usuários:** `admin`, `consulta` e `op.prod`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Proteção anti-ReDoS no Dicionário de Parâmetros (`admin`):**
   * Abra **ADMINISTRAÇÃO** → **Gestão de Parâmetros** → **Novo parâmetro** (ou edição de um teste sem salvar).
   * Preencha **Expressão regular de validação** com `(a|a)*b` e clique em **Salvar**.
   * Troque para `^(\w|\d)+$` e clique em **Salvar**.
   * Troque para `^\d+(\.\d{1,2})?$` e clique em **Testar** (ou valide que é aceita).
2. **Irreversibilidade de `Valor sigiloso`:**
   * Abra **Editar** em `documento_cliente_hml` (criado como sigiloso no `CT-15`) e confirme que a caixa **Valor sigiloso** não permite ser desmarcada.
3. **Limite de 366 dias em `Agendar para`:**
   * Abra **OPERAÇÃO** → **Rodar um script** → `contar_linhas_arquivo` → `GFPREPROD`.
   * Em **Agendar para (opcional)**, digite uma data **400 dias no futuro** e clique em **Criar ticket** → confirme na modal.
4. **Concorrência em duas abas ao pausar regra:**
   * Abra **ADMINISTRAÇÃO** → **Regras de Agendamento** filtrando `HOMOLOG_<AAAAMMDD>_DIARIA_<HHMM>` em **duas abas simultâneas**.
   * Na **Aba 1**, clique em **Pausar** → confirme na modal.
   * Na **Aba 2** (aberta antes da pausa), clique também em **Pausar** → confirme na modal.
   * Abra **Editar** na regra pausada e confira o aviso de quem pausou e o motivo.
   * Volte à lista e clique em **Ativar** (retomar a regra para o `CT-27`). Clique em **Sair**.
5. **Mascaramento do quadro `Registro` por perfil:**
   * Entre como **`consulta`**, abra o detalhe de `ok_prod` e leia o quadro **Registro**. Clique em **Sair**.
   * Entre como **`op.prod`**, abra o detalhe de `ok_prod` e leia o quadro **Registro**. Clique em **Sair**.

### 5. Resultado Esperado (Critérios de Aceite)
* Regexes perigosas `(a|a)*b` e `^(\w|\d)+$` recusadas com **`A expressão regular foi recusada: grupo entre parênteses repetido por quantificador (use só ? depois de parênteses).`**; `^\d+(\.\d{1,2})?$` aceita.
* `documento_cliente_hml` mantém `Valor sigiloso` travado (não volta atrás).
* Data além de 366 dias recusada com **`Escolha uma data até <DD/MM/AAAA>.`**
* Aba 1 pausa a regra com sucesso; Aba 2 responde graciosamente **`A regra já está pausada.`**; o formulário da regra pausada exibe quem pausou e o motivo.
* No quadro `Registro` de `ok_prod`: `consulta` vê **`Criado em ... por outra pessoa`**; `op.prod` vê **`Criado em ... por você`**.

### 6. Ações de Limpeza / Rollback
* Garanta que a regra `HOMOLOG_<AAAAMMDD>_DIARIA_<HHMM>` foi **reativada** ao final do Passo 4 (necessária ativa para os testes de aviso do `CT-27`).

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 76** (`CT-24_1.png`) — Regex recusada no Dicionário de Parâmetros.
* **Figura 77** (`CT-24_2.png`) — Quadro `Registro` visto pelo perfil `consulta`.
* **Figura 78** (`CT-24_3.png`) — Quadros de atenção da tela de agentes.

---

## Caso 27 — `CT-25` — Correções da Auditoria Final (CR-008)

### 1. Identificador e Título
`CT-25 — Correções da auditoria final`

### 2. Objetivo
Validar que um usuário não administrador com `MANAGE_USERS` não pode atribuir o perfil `ADMINISTRADOR` nem redefinir a senha de um administrador, que regexes com mais de 2 quantificadores largos são recusadas, que nenhum login de terceiros vaza no detalhe do ticket para `consulta` e que encerrar ou alterar o acesso revoga imediatamente a sessão em um segundo navegador (`session_epoch`).

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/`
* **Navegadores:** duas sessões independentes (ex.: janela normal do Chrome + janela anônima `Ctrl+Shift+N`).
* **Usuários:** `admin`, `op.prod` e `consulta`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Conceder `MANAGE_USERS` temporariamente ao perfil `OPERADOR`:**
   * Entre como **`admin`**, abra **ADMINISTRAÇÃO** → **Gestão de Perfis** → **Permissões** de `OPERADOR` → aba **Funcionalidades** → marque **`MANAGE_USERS` (`Gestão de Usuários`)** → **Revisar e salvar** → **Confirmar e salvar**. Clique em **Sair**.
2. **Testar proteção de administrador com `op.prod`:**
   * Entre como **`op.prod`**, abra **ADMINISTRAÇÃO** → **Gestão de Usuários** → **Novo usuário** e inspecione a lista suspensa **Perfil** (confirme que `ADMINISTRADOR` não está disponível).
   * Volte à lista, clique em **Editar** no usuário `admin` e tente **Redefinir senha** — observe a recusa. Clique em **Sair**.
3. **Revogar `MANAGE_USERS` do `OPERADOR` (rollback imediato):**
   * Entre como **`admin`**, abra **Gestão de Perfis** → **Permissões** de `OPERADOR` → desmarque **`MANAGE_USERS`** → **Revisar e salvar** → **Confirmar e salvar**.
4. **Testar regex com mais de 2 quantificadores ilimitados:**
   * Abra **ADMINISTRAÇÃO** → **Gestão de Parâmetros** → **Novo parâmetro**, preencha **Expressão regular:** `^a+b+c+$` (3 quantificadores `+`) e clique em **Salvar**.
5. **Confirmar ausência de login de terceiros para `consulta`:**
   * Entre como **`consulta`**, abra o detalhe de `ok_prod` e confira o subtítulo do cabeçalho e todo o conteúdo da tela.
6. **Validar invalidação imediata de sessão em segundo navegador (`session_epoch`):**
   * Na **Janela 1** (normal), faça login como **`op.prod`**.
   * Na **Janela 2** (anônima), faça login também como **`op.prod`**.
   * Na **Janela 1**, troque a senha de `op.prod` (para a mesma ou outra) ou peça ao `admin` para redefinir a senha de `op.prod` (e depois clique em **Sair** na Janela 1).
   * Na **Janela 2**, recarregue a página (`F5`) ou clique em qualquer link do menu.

### 5. Resultado Esperado (Critérios de Aceite)
* `op.prod` com `MANAGE_USERS` vê apenas `CONSULTA`, `HOMOLOG_RESTRITO` e `OPERADOR` (nunca `ADMINISTRADOR`) e tem a tentativa de redefinir senha do `admin` recusada.
* Regex com 3 quantificadores ilimitados (`^a+b+c+$`) recusada com **`A expressão regular foi recusada: mais de 2 quantificadores ilimitados (*, +, {n,} ou {m,n} com mais de 10 de diferença).`**
* No detalhe do ticket aberto por `consulta`, o cabeçalho mostra **`solicitado por outra pessoa`** e nenhum login alheio (`op.prod`, `admin`) aparece na página.
* Na Janela 2 (anônima), após a revogação de sessão, qualquer clique redireciona para `/default/login` com a mensagem literal **`Seu acesso mudou e a sessão foi encerrada.`**

### 6. Ações de Limpeza / Rollback
* **Obrigatório:** confirmar que `MANAGE_USERS` foi removida do perfil `OPERADOR` e que a senha de `op.prod` permanece como `<SENHA_INICIAL>`.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 79** (`CT-25_1.png`) — Redefinição de senha de administrador recusada.
* **Figura 80** (`CT-25_2.png`) — Solicitante mascarado para o perfil `consulta`.

---

## Caso 28 — `CT-26` — CR-017: Menu de Tickets sem `VIEW_LOGS` e Atalho de Um Ambiente Só

### 1. Identificador e Título
`CT-26 — CR-017: menu de tickets e um ambiente só`

### 2. Objetivo
Validar que um perfil com `EXEC_SCRIPT` mas sem `VIEW_LOGS` continua vendo o item **Tickets** no menu (exibindo apenas seus próprios tickets, CR-017a) e que tanto o disparo quanto a criação de regra de agendamento pulam a Etapa 2 quando o script está homologado em apenas 1 ambiente (CR-017b/c).

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/`
* **Usuários:** `admin` e `homolog.restrito`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Remover `VIEW_LOGS` temporariamente do `HOMOLOG_RESTRITO`:**
   * Entre como **`admin`**, abra **ADMINISTRAÇÃO** → **Gestão de Perfis** → **Permissões** de `HOMOLOG_RESTRITO` → desmarque **`VIEW_LOGS` (`Consultar Tickets`)** → **Revisar e salvar** → **Confirmar e salvar**. Clique em **Sair**.
2. **Conferir menu e lista de tickets do `homolog.restrito`:**
   * Entre como **`homolog.restrito`**. Confira que o item **Tickets** continua visível em **OPERAÇÃO**.
   * Clique em **OPERAÇÃO** → **Tickets** e confirme que aparecem **apenas os tickets criados pelo próprio `homolog.restrito`**. Clique em **Sair**.
3. **Devolver `VIEW_LOGS` ao `HOMOLOG_RESTRITO` (rollback 1):**
   * Entre como **`admin`**, reative **`VIEW_LOGS`** na matriz de `HOMOLOG_RESTRITO` → **Revisar e salvar** → **Confirmar e salvar**.
4. **Restringir temporariamente `limpar_linhas_vazias` a 1 ambiente (`GFPREPROD`):**
   * Abra **ADMINISTRAÇÃO** → **Gestão de Scripts** → **Homologação** de `limpar_linhas_vazias` → deixe marcado **apenas `GFPREPROD`** (desmarque os outros 4) → clique em **Salvar**.
5. **Validar salto da Etapa 2 no Disparo e em Nova Regra:**
   * Abra **OPERAÇÃO** → **Rodar um script** → clique em `limpar_linhas_vazias` e verifique se abre diretamente na Etapa 3 (**Questionário**, já com `GFPREPROD` fixado).
   * Abra **ADMINISTRAÇÃO** → **Regras de Agendamento** → **Nova regra** → escolha `limpar_linhas_vazias` e verifique se abre diretamente na etapa de **Recorrência**.
6. **Restaurar homologação de `limpar_linhas_vazias` (rollback 2):**
   * Abra **ADMINISTRAÇÃO** → **Gestão de Scripts** → **Homologação** de `limpar_linhas_vazias` → marque novamente todos os **5 ambientes** (`CLONE1`, `CLONE2`, `CLONE6`, `CLONE7`, `GFPREPROD`) → clique em **Salvar**.

### 5. Resultado Esperado (Critérios de Aceite)
* Mesmo sem `VIEW_LOGS`, o item **Tickets** permanece no menu de `homolog.restrito` e lista exclusivamente seus próprios tickets.
* Com `limpar_linhas_vazias` homologado apenas em `GFPREPROD`, tanto o disparo quanto a nova regra pulam a escolha de ambiente e abrem diretamente no formulário principal (sem botão `Trocar ambiente`).

### 6. Ações de Limpeza / Rollback
* **Obrigatórios:** (1) devolver `VIEW_LOGS` ao perfil `HOMOLOG_RESTRITO` e (2) restaurar a homologação de `limpar_linhas_vazias` nos 5 ambientes.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 81** (`CT-26_1.png`) — Menu de quem só dispara scripts.
* **Figura 82** (`CT-26_2.png`) — Disparo direto nas perguntas (um ambiente só).

---

## Caso 29 — `CT-27` — CR-018: Cancelar Só Quem Enxerga, Avisos de Impacto no Cadastro e Desempenho

### 1. Identificador e Título
`CT-27 — CR-018: cancelar só quem enxerga, avisos ao mudar o cadastro e desempenho`

### 2. Objetivo
Validar que um usuário com `CANCEL_TICKET` sem `VIEW_LOGS` não enxerga nem cancela ticket de terceiros (`404`), mas cancela seu próprio ticket; que devolvendo `VIEW_LOGS` pode cancelar o ticket alheio; que alterar a regex de um parâmetro usado por regra ativa exibe aviso da regra que será pausada; que trocar o arquivo de um script com ticket na fila exibe aviso do ticket que será recusado; e medir o tempo de abertura de `Rodar um script` e `O que eu posso fazer`.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/`
* **Massa prévia:** Regra ativa `HOMOLOG_<AAAAMMDD>_DIARIA_<HHMM>` (usa o parâmetro `caminho_arquivo` em `contar_linhas_arquivo`).
* **Usuários:** `admin` e `homolog.restrito`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Criar dois tickets agendados (`Esperando`, +2 h) em `GFPREPROD`:**
   * Como **`admin`**, crie um ticket de `contar_linhas_arquivo` em `GFPREPROD` agendado para daqui a 2 horas (anote o `#<id_admin>`).
   * Como **`homolog.restrito`**, crie outro ticket de `contar_linhas_arquivo` em `GFPREPROD` agendado para daqui a 2 horas (anote o `#<id_restrito>`).
2. **Testar cancelamento sem `VIEW_LOGS`:**
   * Como **`admin`**, remova temporariamente `VIEW_LOGS` de `HOMOLOG_RESTRITO` → salvar.
   * Como **`homolog.restrito`**, tente abrir `/tickets/detail/<id_admin>` → confirme **404**.
   * Abra `/tickets/detail/<id_restrito>` (seu próprio ticket) → clique em **`Cancelar este pedido`** → **`Sim, cancelar`**.
3. **Devolver `VIEW_LOGS` e cancelar o ticket do `admin`:**
   * Como **`admin`**, devolva `VIEW_LOGS` a `HOMOLOG_RESTRITO` → salvar.
   * Como **`homolog.restrito`**, abra `/tickets/detail/<id_admin>` → agora carrega (`200`) e exibe **`Cancelar este pedido`** → clique e confirme em **`Sim, cancelar`**.
4. **Testar aviso de regra afetada ao mudar regex de parâmetro (`admin`):**
   * Abra **ADMINISTRAÇÃO** → **Gestão de Parâmetros** → **Editar** em `caminho_arquivo` (observe o aviso no formulário indicando quantas regras ativas usam o parâmetro).
   * Preencha **Expressão regular de validação** com `^SOMENTE_INVALIDO$` e clique em **Salvar** → leia o aviso listando a regra `HOMOLOG_<AAAAMMDD>_DIARIA_<HHMM>` que será pausada.
   * **Desfazer imediatamente:** reabra `caminho_arquivo`, **apague** `^SOMENTE_INVALIDO$` (deixe em branco) e clique em **Salvar** (salva sem aviso).
5. **Testar aviso de ticket na fila ao trocar arquivo do script (`admin`):**
   * Crie 1 ticket agendado (+2 h) de `contar_linhas_arquivo` em `GFPREPROD` (anote o `#<id_fila>`).
   * Abra **ADMINISTRAÇÃO** → **Gestão de Scripts** → **Editar** em `contar_linhas_arquivo`, troque **Arquivo do script** para `/opt/automacoes/scripts/outro.sh` e clique em **Salvar** → confira o aviso indicando que o ticket `#<id_fila>` na fila será recusado.
   * **Desfazer imediatamente:** restaure **Arquivo do script** para `utilitarios/contar_linhas_arquivo.sh` → clique em **Salvar**, e cancele o ticket `#<id_fila>` pela tela de detalhe.
6. **Conferir abertura rápida das telas (CR-018c):**
   * Como `admin`, abra **OPERAÇÃO** → **Rodar um script** e **O que eu posso fazer** e confirme resposta fluida (em torno de 1–2 s pelo túnel).

### 5. Resultado Esperado (Critérios de Aceite)
* Sem `VIEW_LOGS`, o ticket alheio retorna **404** (impedindo cancelamento); o próprio ticket continua cancelável.
* Com `VIEW_LOGS` restaurado, `homolog.restrito` visualiza e cancela o ticket `#<id_admin>`.
* Alteração incompatível da regex de `caminho_arquivo` exibe o aviso identificando a regra ativa afetada; ao desfazer, salva sem aviso.
* Alteração do caminho do script com ticket `Esperando` exibe o aviso identificando o ticket na fila; ao restaurar, volta ao estado limpo.

### 6. Ações de Limpeza / Rollback
* **Obrigatórios:** (1) `VIEW_LOGS` devolvido ao `HOMOLOG_RESTRITO`, (2) regex de `caminho_arquivo` limpa, (3) `path_file` de `contar_linhas_arquivo` restaurado para `utilitarios/contar_linhas_arquivo.sh` e (4) ticket `#<id_fila>` cancelado.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 83** (`CT-27_1.png`) — Ticket de outra pessoa sem `Consultar Tickets`: `404`.
* **Figura 84** (`CT-27_2.png`) — Próprio ticket cancelado sem `Consultar Tickets`.
* **Figura 85** (`CT-27_3.png`) — Parâmetro usado por regra ativa: aviso no formulário.
* **Figura 86** (`CT-27_4.png`) — Aviso ao salvar: regra que vai ser pausada.
* **Figura 87** (`CT-27_5.png`) — Aviso ao trocar o arquivo do script: tickets na fila.

---

## Caso 30 — `CT-28` — CR-020a / Fase 3: Saídas em Disco Compartilhado — Navegação e Download em Streaming

### 1. Identificador e Título
`CT-28 — CR-020a / Fase 3: Saídas 100% em disco compartilhado — navegação e download em streaming do zip ou de um arquivo`

### 2. Objetivo
Validar a gravação e preservação dos arquivos deixados pelo script em `SSS_OUTPUT_DIR` diretamente em disco compartilhado (`[storage] output_base_dir`, zero BLOB no banco), o quadro **Saída** no detalhe do ticket (lista de arquivos + download individual + **Baixar tudo (.zip)**), a navegação hierárquica em **OPERAÇÃO** → **Saídas** (`ambiente > script > dia > ticket`), o download do `.zip` em streaming e de arquivo individual com nome acentuado UTF-8, o fallback `<slug>` quando um script é renomeado/removido, o bloqueio `403` para `consulta`, o retorno `404` para arquivo/ticket inexistente e o registro `OUTPUT_DOWNLOAD` na Auditoria.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/outputs/index`
* **Arquivo em disco no 3067:** `scripts_ambiente/diagnostico/gerar_saida.sh` (permissão `0555`).
* **Configuração compartilhada:** `[storage] output_base_dir` acessível tanto pelo agente executor quanto por `web0001`.
* **Usuários:** `admin`, `op.prod` e `consulta`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Cadastrar, homologar e executar o script de diagnóstico `diag_gerar_saida` (`admin`):**
   * Em **ADMINISTRAÇÃO** → **Gestão de Scripts** → **Novo script**:
     * **Nome:** `diag_gerar_saida`
     * **Grupo:** `DIAGNOSTICO` · **Categoria:** `HOMOLOGACAO` · **Etapa:** `SAIDAS`
     * **Descrição:** `Diagnóstico da pasta de saída (CT-28)`
     * **Interpretador:** `bash`
     * **Arquivo do script:** `diagnostico/gerar_saida.sh`
     * **Montagem:** `POSITIONAL` (Posicional)
     * Clique em **Salvar**.
   * Na lista, clique em **Homologação** em `diag_gerar_saida` → marque **`GFPREPROD`** → **Salvar**.
   * Em **ADMINISTRAÇÃO** → **Gestão de Perfis** → **Permissões** de `OPERADOR` → aba **Scripts** → marque `diag_gerar_saida` → **Revisar e salvar** → **Confirmar e salvar**.
   * Dispare `diag_gerar_saida` em `GFPREPROD` (sem parâmetros), aguarde terminar em **`Deu certo`** e confirme no quadro **Saída** do detalhe do ticket a lista dos arquivos gravados em disco com botão individual **`Baixar`** e o botão **`Baixar tudo (.zip)`** (anote `#<id>`). Clique em **Sair**.
2. **Navegar e baixar diretamente do disco como `op.prod`:**
   * Entre como **`op.prod`** e clique em **OPERAÇÃO** → **Saídas**.
   * Clique em **`GFPREPROD`** → **`diag_gerar_saida`** → **dia de hoje**.
   * Na tabela de tickets (confirme solicitante mascarado), clique em **`Baixar zip`** e salve o `.zip` gerado em streaming.
   * Clique em **`Ver arquivos`** → confira `resumo.txt` e o CSV com acento na subpasta (`relatório de testes.csv`) → clique em **`Baixar`** no arquivo CSV.
   * Teste URLs inválidas: `/outputs/download_file/<id>?name=nao_existe.txt` e `/outputs/files?ticket=999999`. Clique em **Sair**.
3. **Testar bloqueio para `consulta`:** entre como **`consulta`** e acesse `/outputs/index`. Clique em **Sair**.
4. **Conferir Auditoria e desativar script temporário (`admin`):**
   * Entre como **`admin`**, abra **ADMINISTRAÇÃO** → **Auditoria**, filtre **Ação** por **`Download de saída`** (`OUTPUT_DOWNLOAD`) e confira os downloads do `op.prod` (zip e arquivo).
   * Abra **ADMINISTRAÇÃO** → **Gestão de Scripts** → **Editar** em `diag_gerar_saida` → clique em **Desativar** → confirme (confirmando que a pasta histórica em **Saídas** permanece navegável pelo `<slug>` mesmo após desativar/renomear o script).

### 5. Resultado Esperado (Critérios de Aceite)
* Ticket de `diag_gerar_saida` termina em **`Deu certo`** com os arquivos de `SSS_OUTPUT_DIR` preservados diretamente no disco compartilhado e exibidos no quadro **Saída** do detalhe (incluindo download individual e `.zip` em streaming via `/tickets/output/<id>`).
* `op.prod` navega por `GFPREPROD → diag_gerar_saida → <hoje> → #<id>`, baixa o `.zip` válido gerado em streaming (`application/zip`, cabeçalho `PK`) e baixa o CSV com acento preservado (`UTF-8`), permanecendo acessível pelo fallback `<slug>` mesmo após desativar `diag_gerar_saida`.
* Arquivo inexistente/fora da pasta do ticket e ticket inexistente retornam **HTTP 404**; `consulta` recebe **HTTP 403**.
* Auditoria registra os eventos **`Download de saída`** (`OUTPUT_DOWNLOAD`) para `op.prod`.

### 6. Ações de Limpeza / Rollback
* **Obrigatório (Passo 4):** **desativar** o script `diag_gerar_saida` ao final do teste para não alterar a contagem dos 14 utilitários do catálogo.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 88** (`CT-28_1.png`) — `Saídas`: ambientes.
* **Figura 89** (`CT-28_2.png`) — `Saídas`: tickets do dia.
* **Figura 90** (`CT-28_3.png`) — `Saídas`: arquivos em disco compartilhado.
* **Figura 91** (`CT-28_4.png`) — Auditoria dos downloads de saída.

---

## Caso 31 — `CT-29` — Fase 2: Cadastro Administrativo de Diretórios de Upload (`tbsss_upload_dirs`)

### 1. Identificador e Título
`CT-29 — Fase 2: cadastro administrativo de Diretórios de Upload (validação física, CODE POSIX e RBAC)`

### 2. Objetivo
Validar o CRUD administrativo **`ADMINISTRAÇÃO → Diretórios de Upload`** (`/admin_upload_dirs/index`), protegido por **`MANAGE_UPLOAD_DIRS`**: validação de `CODE` POSIX (`^[A-Z][A-Z0-9_]{1,499}$`, até 500 caracteres), resolução de `PATH` relativo contra `[storage] shared_base_dir` (`var/shared`), rejeição quando não existe sem confirmação e fluxo em duas etapas para confirmar e criar a pasta física quando inexistente (`confirm_create`), verificação de permissão `R_OK`/`W_OK`, unicidade de `CODE`, controle de concorrência otimista, trilha na Auditoria e bloqueio `403` para perfis sem `MANAGE_UPLOAD_DIRS`.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/admin_upload_dirs/index`
* **Pasta física criada no 3067:** `mkdir -p -m 0750 <RAIZ>/var/shared/carga_fiscal`
* **Usuários:** `admin` (`<SENHA_NOVA_ADMIN>`), `op.prod` e `consulta` (`<SENHA_INICIAL>`).

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Validar bloqueio RBAC (`op.prod` e `consulta`):**
   * Entre como **`op.prod`** e depois como **`consulta`** e tente abrir `/admin_upload_dirs/index` → confirme **HTTP 403** em ambos. Clique em **Sair**.
2. **Testar validações ao salvar (`admin`):**
   * Entre como **`admin`**, clique em **ADMINISTRAÇÃO** → **Diretórios de Upload** → **Novo diretório**.
   * Tente salvar com **Código:** `1_invalido`, **Nome:** `Pasta Invalida` e **Caminho físico:** `/caminho/que/nao/existe/sss_fase2` → clique em **Salvar** e confira os avisos nos campos (`comece com letra maiúscula` e pasta pai sem permissão de escrita).
3. **Testar fluxo em duas etapas (`confirm_create`) e `CODE` > 30 caracteres (até 500):**
   * Ainda em **Novo diretório**, preencha **Código:** `HOMOLOG_CONFIRM_CRIACAO_AUTOMATICA_<AAAAMMDD>`, **Nome:** `Confirmacao Criacao Automatica`, **Caminho físico:** `homolog_confirm_<AAAAMMDD>` (pasta inexistente sob `var/shared`) → clique em **Salvar**.
   * Confirme que o formulário exibe o alerta amarelo explicando a criação da pasta com permissão `0750` e o botão **`Confirmar, criar diretório e salvar`** (e que a pasta ainda não foi criada no disco).
   * Clique em **`Confirmar, criar diretório e salvar`** → confirme a mensagem **`Diretório físico criado no servidor e cadastro de Upload salvo com sucesso.`**, a criação da pasta no disco (`0750` ou `0700` sob `umask 077` do servidor web) e desative esse diretório temporário em seguida (`Ativo` desmarcado).
4. **Cadastrar diretório válido com caminho relativo (`shared_base_dir`):**
   * Preencha:
     * **Código:** `CARGA_FISCAL`
     * **Nome:** `Carga Fiscal`
     * **Caminho físico:** `carga_fiscal` (relativo a `var/shared`)
     * **Permitir upload:** marcado (`Y`)
     * **Permitir download:** marcado (`Y`)
     * **Permitir exclusão:** marcado (`Y`)
   * Clique em **Salvar** e confira na lista que o caminho foi resolvido para `<RAIZ>/var/shared/carga_fiscal`.
   * Se a pasta `carga_fiscal` ainda não existir (instalação recém-criada, sem a pré-condição acima), o formulário pede a confirmação da criação física: clique em **`Confirmar, criar diretório e salvar`** e confira a mensagem **`Diretório físico criado no servidor e cadastro de Upload salvo com sucesso.`** (caminho exercitado na evidência de 17/12/2026).
5. **Testar duplicidade de `CODE`:**
   * Clique em **Novo diretório**, informe novamente **Código:** `CARGA_FISCAL` e caminho `carga_fiscal` → **Salvar** → confirme recusa no campo **Código** (`Já existe um diretório de Upload cadastrado com este código.`).
6. **Conferir quadro Registro e Auditoria:**
   * Abra **Editar** em `CARGA_FISCAL` e confirme o quadro **Registro** (`Criado em`).
   * Abra **ADMINISTRAÇÃO** → **Auditoria** e confirme o evento `CREATE` com `CARGA_FISCAL`.

### 5. Resultado Esperado (Critérios de Aceite)
* `op.prod` e `consulta` recebem **HTTP 403** em `/admin_upload_dirs/index`.
* `CODE` inválido e pasta sem permissão de escrita no pai são recusados com explicação clara; pasta inexistente em caminho gravável exige confirmação explícita (`confirm_create`) antes de criar a pasta (`0750`) e aceita `CODE` com mais de 30 caracteres (até 500).
* Cadastro válido com caminho relativo resolve para `<RAIZ>/var/shared/carga_fiscal` e grava auditoria `CREATE`.
* Código duplicado é recusado no próprio campo `code`.

### 6. Ações de Limpeza / Rollback
* Desative o diretório temporário `HOMOLOG_CONFIRM_CRIACAO_AUTOMATICA_<AAAAMMDD>` e mantenha `CARGA_FISCAL` ativo para o `CT-33`.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 92** (`CT-29_1.png`) — Diretórios de Upload: lista inicial.
* **Figura 93** (`CT-29_2.png`) — Diretórios de Upload: validação de campos e existência física.
* **Figura 94** (`CT-29_3.png`) — Diretórios de Upload: confirmação de criação física no servidor (`confirm_create`).
* **Figura 95** (`CT-29_4.png`) — Diretórios de Upload: `CARGA_FISCAL` cadastrado.
* **Figura 96** (`CT-29_5.png`) — Diretórios de Upload: edição e quadro Registro.

---

## Caso 32 — `CT-30` — Fase 2: Persistência e Retenção de `SSS_WORK_DIR` (`var/<agente>/works/ticket_<id>/`)

### 1. Identificador e Título
`CT-30 — Fase 2: persistência de SSS_WORK_DIR e sss_context.env (0600) após o ticket (retenção 365 dias)`

### 2. Objetivo
Validar que, na Fase 2, `SSS_WORK_DIR` está unificado em `var/agente0001/works/ticket_<id>/` (contendo `sss_context.env` com permissão `0600` e `exec/` como `HOME`/`cwd`), que a pasta **permanece preservada em disco após a conclusão do ticket** (substituindo a exclusão imediata), e que o expurgo automático remove apenas pastas vencidas conforme `work_dir_retention_days` (tela **Configurações**) (padrão 365 dias) sem afetar tickets ativos.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/`
* **Arquivo em disco no 3067:** `scripts_ambiente/diagnostico/pasta_trabalho.sh` (permissão `0555`).
* **Usuário logado:** `admin` (`<SENHA_NOVA_ADMIN>`).

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Em **ADMINISTRAÇÃO** → **Gestão de Scripts** → **Novo script**, cadastre:
   * **Nome:** `diag_pasta_trabalho`, **Grupo:** `DIAGNOSTICO`, **Categoria:** `HOMOLOGACAO`, **Etapa:** `EXECUCAO`, **Interpretador:** `bash`, **Arquivo do script:** `diagnostico/pasta_trabalho.sh`, **Montagem:** `POSITIONAL` → **Salvar**.
2. Em **Homologação** de `diag_pasta_trabalho`, marque **`GFPREPROD`** → **Salvar**.
3. Dispare `diag_pasta_trabalho` em `GFPREPROD` (sem parâmetros) e aguarde concluir em **`Deu certo`**.
4. Leia o **Log de execução** no detalhe do ticket, conferindo os caminhos impressos de `SSS_WORK_DIR` e `HOME`.
5. No servidor `3067`, verifique após o término do ticket:
   ```bash
   ls -la <RAIZ>/var/agente0001/works/ticket_<id>/
   stat -c '%a %U' <RAIZ>/var/agente0001/works/ticket_<id>/sss_context.env
   ```
6. **Desativar ao final:** em **ADMINISTRAÇÃO** → **Gestão de Scripts** → **Editar** em `diag_pasta_trabalho` → clique em **Desativar** → confirme.

### 5. Resultado Esperado (Critérios de Aceite)
* Ticket conclui com **`Deu certo`**.
* O log comprova que `SSS_WORK_DIR` aponta para `.../var/agente0001/works/ticket_<id>` e `HOME` para `.../var/agente0001/works/ticket_<id>/exec`, e que `diagnostico.txt` foi gravado com sucesso.
* Após o término do ticket, `ticket_<id>/`, `exec/`, `diagnostico.txt` (modo `0640` sob `child_umask = 0027`) e `sss_context.env` (`600`) permanecem intactos no disco aguardando a janela de retenção (`work_dir_retention_days = 365`).

### 6. Ações de Limpeza / Rollback
* **Obrigatório (Passo 6):** **desativar** o script `diag_pasta_trabalho` ao final do teste.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 97** (`CT-30_1.png`) — Log do ticket com `SSS_WORK_DIR` persistente (e `sss_context.env` `0600` preservado no disco).

---

## Caso 33 — `CT-31` — CR-023: Caminho Relativo à Pasta Base do Agente

### 1. Identificador e Título
`CT-31 — CR-023: caminho relativo à pasta base do agente`

### 2. Objetivo
Confirmar a exibição da pasta base (`scripts_ambiente`) no painel **Agentes**, a resolução do caminho relativo para o caminho real no detalhe de um ticket bem-sucedido e a recusa preventiva (`PRECHECK_FAILED` / `NOT_FOUND`) quando o caminho relativo aponta para arquivo inexistente.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/`
* **Massa prévia:** Ticket do `CT-05` (`gerar_hash_arquivo` em `CLONE2`).
* **Usuário logado:** `admin` (`<SENHA_NOVA_ADMIN>`).

### 4. Procedimento Passo a Passo (Ações na Tela)
1. Abra **OPERAÇÃO** → **Agentes** e confirme a coluna **Pasta base dos scripts** preenchida (`/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/scripts_ambiente`) no `agente0001`.
2. Abra o detalhe do ticket criado no **`CT-05`** e confira na seção **Comando executado** os campos **Arquivo do script** (`utilitarios/gerar_hash_arquivo.py (relativo à pasta base do agente)`) e **Caminho executado** (caminho completo real dentro de `scripts_ambiente/`).
3. **Testar caminho relativo ausente:**
   * Cadastre o script `diag_nao_existe` (**Grupo:** `DIAGNOSTICO`, **Categoria:** `HOMOLOGACAO`, **Etapa:** `PRECHECK`, **Interpretador:** `bash`, **Arquivo do script:** `diagnostico/nao_existe_mesmo_xyz.sh`, **Montagem:** `POSITIONAL`), homologue em **`GFPREPROD`** e dispare 1 ticket. *(Nota — Decisão 1A: se `diag_nao_existe` já existir inativo de rodada anterior, atualize o `path_file` para um arquivo existente antes de reativar e só então aponte novamente para o caminho inexistente.)*
   * Aguarde terminar e inspecione o detalhe e o log.
4. **Desativar ao final:** abra **ADMINISTRAÇÃO** → **Gestão de Scripts** → **Editar** em `diag_nao_existe` → clique em **Desativar** → confirme.

### 5. Resultado Esperado (Critérios de Aceite)
* Painel **Agentes** exibe a pasta base de todos os agentes.
* Ticket do `CT-05` exibe simultaneamente o caminho relativo cadastrado e o caminho absoluto resolvido em **Caminho executado**.
* Ticket de `diag_nao_existe` falha na pré-checagem com **`Deu erro`**, detalhe técnico **`FAILED / PRECHECK_FAILED`**, sem **Caminho executado** preenchido e log indicando **`NOT_FOUND`**.

### 6. Ações de Limpeza / Rollback
* **Obrigatório (Passo 4):** **desativar** o script `diag_nao_existe` ao final do teste.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 98** (`CT-31_1.png`) — Painel de agentes com a pasta base dos scripts.
* **Figura 99** (`CT-31_2.png`) — Detalhe do ticket com o caminho executado.
* **Figura 100** (`CT-31_3.png`) — Caminho relativo para arquivo ausente (`PRECHECK_FAILED`).

---

## Caso 34 — `CT-32` — CR-025 a CR-027: Precedência de Interpretador (Disparo > `#!` > Cadastro)

### 1. Identificador e Título
`CT-32 — CR-025 a CR-027: interpretador do disparo, do #! e do cadastro`

### 2. Objetivo
Validar os 4 nomes de interpretador do cadastro (`python3`, `python`, `bash`, `sh`), a ordem de precedência **Interpretador informado no disparo → `#!` (shebang) do script → Interpretador cadastrado**, o fallback automático quando um interpretador informado ou `#!` não existe no servidor, o suporte a `#!/usr/bin/env python3` e a virtualenv, a recusa de formato inválido na confirmação e o registro do interpretador informado na Auditoria.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/`
* **Usuário logado:** `admin` (`<SENHA_NOVA_ADMIN>`).
* **Scripts de diagnóstico no 3067 (`scripts_ambiente/diagnostico/`):** `interp_py36.py` (com `#!` ajustado para `/portaloptrib/TESHUVA/sparta/python3.8/bin/python3.8`), `interp_info.py` (sem `#!`), `interp_sem_shebang.sh` (sem `#!`), `interp_env.py` (`#!/usr/bin/env python3`), `interp_shebang_ausente.py` (`#!` inexistente).
* **Interpretadores reais no 3067:** `/portaloptrib/TESHUVA/sparta/python3.8/bin/python3.8` (`3.8.5`), `/usr/bin/python2.6` (`2.6.6`), nome `python3.8` e virtualenv `/home/mastersafgf/.sss_homolog_venv/bin/python`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Conferir o formulário de script:** abra **ADMINISTRAÇÃO** → **Gestão de Scripts** → **Novo script** e confira que **Interpretador** oferece exatamente `python3`, `python`, `bash` e `sh`, com texto de ajuda explicando a ordem *disparo → `#!` → cadastro*.
2. **Cadastrar e homologar em `GFPREPROD` os 5 scripts de diagnóstico** (`Grupo: DIAGNOSTICO`, `Categoria: HOMOLOGACAO`, `Etapa: INTERPRETER`, `Montagem: POSITIONAL`):
   * `diag_interp_py36` → `diagnostico/interp_py36.py` (`python3`)
   * `diag_interp_info` → `diagnostico/interp_info.py` (`python3`)
   * `diag_interp_sem_shebang` → `diagnostico/interp_sem_shebang.sh` (`sh`)
   * `diag_interp_env` → `diagnostico/interp_env.py` (`python3`)
   * `diag_interp_shebang_ausente` → `diagnostico/interp_shebang_ausente.py` (`python3`)
3. **Executar os 10 disparos de precedência em `GFPREPROD`** (expandindo **Opções avançadas (interpretador)** quando for preencher o campo opcional **Interpretador**, que inicia recolhido por padrão, e conferindo o detalhe e o log de cada ticket):
   1. `diag_interp_py36` | **Interpretador:** *(em branco)* → usa `#!` (`/portaloptrib/TESHUVA/sparta/python3.8/bin/python3.8`, `3.8.5`).
   2. `diag_interp_info` | **Interpretador:** `/usr/bin/python2.6` → usa o caminho completo digitado (`2.6.6`).
   3. `diag_interp_info` | **Interpretador:** `python3.8` → resolve pelo nome no `PATH` do agente (`3.8.5`).
   4. `diag_interp_info` | **Interpretador:** `python9.99` (inexistente) → ignora o digitado inexistente e cai para o cadastro (`python3`).
   5. `diag_interp_sem_shebang` | **Interpretador:** *(em branco)* → sem `#!` e sem digitado, usa o cadastro (`sh`).
   6. `diag_interp_env` | **Interpretador:** *(em branco)* → resolve `#!/usr/bin/env python3` usando o Python do agente (`3.8.5`).
   7. `diag_interp_info` | **Interpretador:** `/home/mastersafgf/.sss_homolog_venv/bin/python` → aceita symlink do virtualenv (`3.8.5`).
   8. `diag_interp_py36` | **Interpretador:** `/usr/bin/python2.6` → **digitado vence o `#!` existente** (`2.6.6`).
   9. `diag_interp_shebang_ausente` | **Interpretador:** *(em branco)* → `#!` inexistente ignorado, vale o cadastro (`python3`).
   10. `diag_interp_py36` | **Interpretador:** `python9.99` → digitado inexistente ignorado, vale o `#!` (`/portaloptrib/TESHUVA/sparta/python3.8/bin/python3.8`).
4. **Testar formato inválido no campo Interpretador:** tente disparar `diag_interp_info` preenchendo **Interpretador:** `python3; rm -rf /` → clique em **Criar ticket** → confirme recusa de formato inválido.
5. **Conferir Auditoria:** abra **ADMINISTRAÇÃO** → **Auditoria** e confira os eventos `TICKET_CREATE` exibindo `interpretador informado: ...` no detalhe completo (`ver mais`).
6. **Desativar os 5 scripts de diagnóstico ao final** em **ADMINISTRAÇÃO** → **Gestão de Scripts**.

### 5. Resultado Esperado (Critérios de Aceite)
* Todos os 10 tickets terminam com **`Deu certo`**; o detalhe de cada ticket exibe corretamente **Interpretador cadastrado**, **Interpretador informado** e **Interpretador usado**, batendo com as linhas `[SSS] interpretador usado:` e `Interpretador:` no log.
* Formato inválido com caracteres proibidos (`;`, espaço) é recusado antes de criar o ticket.
* Auditoria registra o interpretador informado em cada disparo.

### 6. Ações de Limpeza / Rollback
* **Obrigatório (Passo 6):** **desativar os 5 scripts temporários** (`diag_interp_py36`, `diag_interp_info`, `diag_interp_sem_shebang`, `diag_interp_env`, `diag_interp_shebang_ausente`) ao final.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 101** (`CT-32_1.png`) — Disparo com o interpretador informado (caminho completo).
* **Figura 102** (`CT-32_2.png`) — Detalhe: `#!` do Python da pasta base, nada digitado (`3.6.0` na evidência local; `3.8.5` no 3067).
* **Figura 103** (`CT-32_3.png`) — Detalhe: nome digitado que não existe (pulado, vale o cadastro).
* **Figura 104** (`CT-32_4.png`) — Detalhe: o digitado vence o `#!` existente.
* **Figura 105** (`CT-32_5.png`) — Detalhe: `#!` inexistente ignorado, vale o cadastro (`python3`).
* **Figura 106** (`CT-32_6.png`) — Detalhe: digitado inexistente, vale o `#!`.

---

## Caso 35 — `CT-33` — Fase 2: Módulo Upload (File Explorer em Disco) e Variáveis `SSS_UPLOAD_*` nos Scripts

### 1. Identificador e Título
`CT-33 — Fase 2: Módulo Upload estilo File Explorer em disco (zero BLOB), RBAC em duas camadas e consumo via SSS_UPLOAD_*`

### 2. Objetivo
Validar o ciclo completo do módulo **Upload** (`/upload/index`), 100% em disco e sem vínculo por script: controle em duas camadas (RBAC `UPLOAD_ACCESS` → `403` fora dela + flags `ALLOW_UPLOAD`/`ALLOW_DOWNLOAD`/`ALLOW_DELETE`), navegação por subpastas com **Breadcrumb** e **"Subir um nível"**, criação de pasta (**Nova Pasta**, modo explícito `0750`), upload atômico (`.sss_upload_tmp.<uuid>` → `os.replace()`, modo explícito `0640`), proteção contra sobrescrita e contra path traversal, download individual e `.zip` em streaming, exclusão com modal de confirmação, sincronização atômica de `var/<agente>/upload_dirs.env` (backup `.bkp/` apenas em alteração real) referenciada via `SSS_UPLOAD_DIRS_FILE` no `sss_context.env` (com omissão não bloqueante e aviso caso algum diretório ativo esteja ausente no disco) e auditoria completa.

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/upload/index`
* **Diretório cadastrado no `CT-29`:** `CARGA_FISCAL` (`<RAIZ>/var/shared/carga_fiscal`, ativo, com Upload/Download/Exclusão habilitados).
* **Arquivo em disco no 3067:** `scripts_ambiente/diagnostico/upload_dirs.sh` (permissão `0555`).
* **Arquivo de teste local:** crie `arquivos_homolog_<AAAAMMDD>.csv` (texto simples) na sua máquina.
* **Usuários:** `admin`, `homolog.restrito` e `consulta`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Cadastrar e liberar `diag_upload_dirs` (`admin`):**
   * Em **ADMINISTRAÇÃO** → **Gestão de Scripts** → **Novo script**: **Nome:** `diag_upload_dirs`, **Grupo:** `DIAGNOSTICO`, **Categoria:** `HOMOLOGACAO`, **Etapa:** `UPLOAD`, **Interpretador:** `sh`, **Arquivo do script:** `diagnostico/upload_dirs.sh`, **Montagem:** `POSITIONAL` → **Salvar**.
   * Homologue em **`GFPREPROD`**. Clique em **Sair**.
2. **Navegar, criar pasta e enviar arquivo no File Explorer (`homolog.restrito`):**
   * Entre como **`homolog.restrito`**, clique em **OPERAÇÃO** → **Upload** e selecione o diretório **`CARGA_FISCAL`**.
   * No bloco **Nova pasta**, digite `lote_2026` e clique em **Nova Pasta**. Clique na pasta **`lote_2026`** para abri-la e confira o **Breadcrumb** e o botão **`Subir um nível`**.
   * Em **Enviar arquivo**, selecione `arquivos_homolog_<AAAAMMDD>.csv` (deixe **Substituir se já existir desmarcado**) e clique em **Enviar arquivo**. Confirme que o arquivo aparece imediatamente na tabela com tamanho e data/hora.
   * Tente enviar novamente o **mesmo arquivo sem marcar substituição** → observe a recusa (`409`), preservando o original.
   * Envie novamente **marcando `Substituir se já existir`** → confirme na modal **`Confirmar sobrescrita`** e verifique a atualização do arquivo.
3. **Validar link simbólico seguro (`homolog.restrito`):**
   * Com um link simbólico `link_teste.txt` dentro de `lote_2026` apontando para um arquivo regular seguro em `var/shared/`, recarregue a pasta e confirme o selo **`Link simbólico`**, o download (`200`) e o aviso específico na modal de exclusão (`Apenas o atalho será excluído; os dados originais no destino serão preservados.`).
   * Confirme a exclusão e verifique no disco que apenas o link foi removido e o arquivo original permaneceu intacto.
4. **Executar script lendo `SSS_UPLOAD_DIRS` e `SSS_UPLOAD_CARGA_FISCAL_DIR` (`admin`):**
   * Dispare `diag_upload_dirs` em `GFPREPROD` e aguarde **`Deu certo`**.
   * Confira no log que o script carregou `SSS_CONTEXT_FILE` + `SSS_UPLOAD_DIRS_FILE` (`var/agente0001/upload_dirs.env`), listou `SSS_UPLOAD_DIRS` contendo `CARGA_FISCAL` e imprimiu o caminho absoluto em `SSS_UPLOAD_CARGA_FISCAL_DIR` junto com `lote_2026`.
5. **Testar download individual, `.zip` de pasta, path traversal e exclusão (`homolog.restrito`):**
   * Volte em **OPERAÇÃO** → **Upload** (`CARGA_FISCAL` → `lote_2026`).
   * Clique em **`Baixar`** no CSV (confirme conteúdo íntegro) e clique em **`Subir um nível`** → clique em **`Baixar .zip`** na pasta `lote_2026` (confirme `.zip` válido).
   * Teste URL com path traversal (`/upload/download?dir_id=<id>&subpath=../etc&name=passwd`) → confirme recusa (`400`/`404`).
   * Exclua o arquivo e a pasta `lote_2026` com confirmação modal e verifique a remoção no disco. Clique em **Sair**.
6. **Testar bloqueio para `consulta` (`403`):**
   * Entre como **`consulta`** e tente abrir `/upload/index` → confirme **HTTP 403 Forbidden**. Clique em **Sair**.
7. **Conferir Auditoria e desativação do diagnóstico (`admin`):**
   * Entre como **`admin`**, abra **ADMINISTRAÇÃO** → **Auditoria** e confira os eventos `UPLOAD_MKDIR`, `UPLOAD_FILE`, `UPLOAD_DOWNLOAD` e `UPLOAD_DELETE`.
   * Desative o script `diag_upload_dirs` em **Gestão de Scripts**.

### 5. Resultado Esperado (Critérios de Aceite)
* `Nova Pasta`, Breadcrumb e `Subir um nível` navegam corretamente dentro de `CARGA_FISCAL`; nenhum arquivo `.sss_upload_tmp.*` fica visível após o upload.
* Duplicado sem substituir é recusado; sobrescrita exige confirmação modal e substitui atomicamente.
* Links simbólicos exibem o selo **`Link simbólico`**, permitem download e sua exclusão remove apenas o atalho preservando o alvo.
* Ticket de `diag_upload_dirs` conclui em **`Deu certo`** exibindo `SSS_UPLOAD_DIRS` e `SSS_UPLOAD_CARGA_FISCAL_DIR` corretos.
* Download individual e `.zip` em streaming funcionam; path traversal bloqueado; exclusão exige modal; `consulta` recebe **403**.
* Auditoria registra `UPLOAD_MKDIR`, `UPLOAD_FILE`, `UPLOAD_DOWNLOAD` e `UPLOAD_DELETE`.

### 6. Ações de Limpeza / Rollback
* **Obrigatório (Passo 7):** **desativar** `diag_upload_dirs` ao final da bateria.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 107** (`CT-33_1.png`) — Upload: visão inicial do File Explorer (`CARGA_FISCAL`).
* **Figura 108** (`CT-33_2.png`) — Upload: navegação em subpasta com Breadcrumb e Subir um nível.
* **Figura 109** (`CT-33_3.png`) — Upload: arquivo listado na subpasta.
* **Figura 110** (`CT-33_4.png`) — Upload: proteção contra sobrescrita acidental.
* **Figura 111** (`CT-33_5.png`) — Upload: confirmação modal antes de substituir arquivo.
* **Figura 112** (`CT-33_6.png`) — Upload: exclusão de link simbólico preservando o alvo.
* **Figura 113** (`CT-33_7.png`) — Log do ticket lendo `SSS_UPLOAD_DIRS` e `SSS_UPLOAD_CARGA_FISCAL_DIR`.
* **Figura 114** (`CT-33_8.png`) — Upload: confirmação modal de exclusão.
* **Figura 115** (`CT-33_9.png`) — Auditoria dos envios do módulo Upload.

---

## Caso 36 — `CT-34` — Arquivos de Scripts (`MANAGE_SCRIPT_FILES`) — Disco Compartilhado, `.bkp/`, Vínculos e Decisões 1A/2A/3A

### 1. Identificador e Título
`CT-34 — Arquivos de Scripts (MANAGE_SCRIPT_FILES) — disco compartilhado, .bkp/, vínculos e Decisões 1A/2A/3A`

### 2. Objetivo
Validar ponta a ponta o módulo **`ADMINISTRAÇÃO → Arquivos de Scripts`** (`MANAGE_SCRIPT_FILES`) operando 100% em disco sobre `scripts_ambiente/`: criação de pastas (`0750`), upload múltiplo atômico tudo-ou-nada (**Decisão 2A**), visualizador somente texto (`512 KiB`), filtros instantâneos, sobrescrita com backup automático em `.bkp/` e restauração, download individual/`.zip`, atalho **`Cadastrar como Script`**, bloqueio de exclusão contra scripts ativos, validação física na reativação (**Decisão 1A**), recusa de sobrescrita em link simbólico + remoção segura via `os.unlink()` (**Decisão 3A**), RBAC (`403` para perfis sem permissão) e Auditoria (`SCRIPT_FILE_*`).

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/`
* **Usuários:** `admin` (`<SENHA_NOVA_ADMIN>`) e `op.prod` / `homolog.restrito` / `consulta` (para validar bloqueio `403`).
* **Permissão:** `MANAGE_SCRIPT_FILES` atribuída somente ao perfil `ADMINISTRADOR`.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Acessos e atalhos:**
   * Como `admin`, confirme o item **`ADMINISTRAÇÃO → Arquivos de Scripts`** (`/script_files/index`) e o botão de atalho **`Arquivos de Scripts`** no topo de **`Gestão de Scripts`**.
   * Abra **`Gestão de Scripts → Novo script`** e confirme o botão **`Procurar / Enviar arquivo`** ao lado de **`Arquivo do script (path_file)`**.
2. **Criar subpasta e realizar upload múltiplo atômico:**
   * Em **`Arquivos de Scripts`**, clique em **`Nova Pasta`**, informe `homolog_sf_<AAAAMMDD>` e confirme (subpasta criada em `scripts_ambiente/` com permissão `0750`). Entre na pasta e confira o **Breadcrumb** e **`Subir um nível`**.
   * Selecione dois arquivos novos (`rotina_a.py` com conteúdo `v1_homolog` e `rotina_b.sh`) e clique em **`Enviar arquivo(s)`** (gravados atomicamente com modo mínimo `0750`, sem `.sss_upload_tmp.*`).
   * Teste o filtro instantâneo por nome e clique em **`Visualizar`** em `rotina_a.py` para conferir o conteúdo em modal somente leitura.
3. **Validar Decisão 2A (tudo-ou-nada) e backup automático em `.bkp/`:**
   * Sem marcar sobrescrita, envie um lote com `rotina_a.py` (`v2_homolog`) + um arquivo novo (`nao_gravar.py`). Confirme bloqueio do lote **sem gravar** `nao_gravar.py` no disco.
   * Reenvie apenas `rotina_a.py` (`v2_homolog`), confirme a sobrescrita na modal (**backup `.bkp/`**), verifique o botão **`Versões (1)`**, teste **Baixar** (individual) e **Baixar pasta atual (.zip)**.
   * Abra **`Versões (1)`**, baixe a versão antiga (devolve `v1_homolog`) e clique em **`Restaurar`** (disco volta para `v1_homolog` e o contador passa para **`Versões (2)`**).
4. **Vínculos com Gestão de Scripts, exclusão protegida e Decisão 1A:**
   * Clique em **`Cadastrar como Script`** na linha de `rotina_a.py`: confirme **`path_file`** pré-preenchido (`homolog_sf_<AAAAMMDD>/rotina_a.py`) e interpretador sugerido **`python3`**. Informe **Grupo:** `DIAGNOSTICO`, **Categoria:** `HOMOLOGACAO`, **Etapa:** `SCRIPT_FILES` e salve como `diag_sf_<AAAAMMDD>`.
   * Volte em **`Arquivos de Scripts`**: confirme selo **`Ativo`** e botão **`Excluir`** desabilitado em `rotina_a.py`, além de bloqueio ao tentar excluir a subpasta `homolog_sf_<AAAAMMDD>`.
   * Em **`Gestão de Scripts`**, desative `diag_sf_<AAAAMMDD>`. Em **`Arquivos de Scripts`**, confirme selo **`Inativo`**, clique em **`Excluir`** (modal exibe aviso explícito de script inativo vinculado) e confirme a exclusão de `rotina_a.py`.
   * Volte em **`Gestão de Scripts → Editar`** em `diag_sf_<AAAAMMDD>` e tente **Reativar**: confirme o bloqueio (**Decisão 1A**) indicando ausência física em `scripts_ambiente/`.
5. **Validar Decisão 3A (links simbólicos), limpeza, RBAC e Auditoria:**
   * Crie um link simbólico de teste dentro da subpasta apontando para um alvo válido: confira o selo **`Link simbólico`**, tente sobrescrevê-lo (mesmo confirmando a modal de backup) e confirme recusa preservando symlink e alvo. Em seguida exclua o symlink na interface (modal avisa que apenas o atalho será removido via `os.unlink()`).
   * Exclua a subpasta `homolog_sf_<AAAAMMDD>` deixando `scripts_ambiente/` limpo.
   * Teste acesso direto a `/script_files/index` como `op.prod`, `homolog.restrito` e `consulta` (todos devem receber **`403`**).
   * Como `admin`, abra **`ADMINISTRAÇÃO → Auditoria`** (entidade **`Arquivos de Scripts`**) e confirme os registros `SCRIPT_FILE_MKDIR`, `SCRIPT_FILE_UPLOAD`, `SCRIPT_FILE_DOWNLOAD`, `SCRIPT_FILE_RESTORE` e `SCRIPT_FILE_DELETE` (com SHA-256 e referência `.bkp/`).

### 5. Resultado Esperado (Critérios de Aceite)
* Todos os **52 critérios** funcionais, atômicos (Decisão 2A), de backup/restauração (`.bkp/`), de proteção na exclusão e reativação (Decisão 1A), de symlink seguro (Decisão 3A), RBAC (`403`) e auditoria (`SCRIPT_FILE_*`) aprovados sem arquivos residuais em `scripts_ambiente/`.

### 6. Ações de Limpeza / Rollback
* Subpasta `homolog_sf_<AAAAMMDD>` já excluída no Passo 5 e script temporário `diag_sf_<AAAAMMDD>` mantido **`Inativo`**.

### 7. Referência à Evidência Oficial (15/12/2026)
* **Figura 116** (`CT-34_1.png`) — Arquivos de Scripts: visão inicial (raiz `scripts_ambiente`).
* **Figura 117** (`CT-34_2.png`) — Arquivos de Scripts: após upload múltiplo na subpasta.
* **Figura 118** (`CT-34_3.png`) — Arquivos de Scripts: modal de visualização somente texto.
* **Figura 119** (`CT-34_4.png`) — Arquivos de Scripts: confirmação modal de backup `.bkp/`.
* **Figura 120** (`CT-34_5.png`) — Arquivos de Scripts: modal de versões (`.bkp/`) com histórico.
* **Figura 121** (`CT-34_6.png`) — Gestão de Scripts: pré-preenchido via `Cadastrar como Script`.
* **Figura 122** (`CT-34_7.png`) — Arquivos de Scripts: vínculo ativo e botão `Excluir` bloqueado.
* **Figura 123** (`CT-34_8.png`) — Arquivos de Scripts: modal de exclusão com aviso de script inativo.
* **Figura 124** (`CT-34_9.png`) — Gestão de Scripts: bloqueio de reativação com arquivo ausente (Decisão 1A).
* **Figura 125** (`CT-34_10.png`) — Arquivos de Scripts: confirmação modal de backup `.bkp/` (symlink / Decisão 3A).
* **Figura 126** (`CT-34_11.png`) — Auditoria das operações em Arquivos de Scripts (SHA-256 e `.bkp/`).

---

## Caso 37 — `CT-35` — Parâmetros Compartilhados (`tbsss_param_records`, RBAC e sincronização do agente)

### 1. Identificador e Título
`CT-35 — Parâmetros Compartilhados: consulta, gestão, validação e exportação para params.csv`

### 2. Objetivo
Validar consulta com `VIEW_PARAM_RECORDS`, bloqueio de escrita sem `MANAGE_PARAM_RECORDS`, CRUD na Web, recusa de `|`, CR, LF e caracteres de controle, sincronização de `params.csv` em UTF-8/delimitador `|`/modo `0600`, backup em `.bkp/` apenas quando o conteúdo muda, limite `params_max_backups` e exposição de `SSS_PARAMS_CSV` em `sss_context.env`.

### 3. Pré-requisitos e Ambiente
* DEV autorizado, com Web e agente real ativos, esquema `tbsdev_` de 20 tabelas e diretório compartilhado acessível.
* Usuários `admin` e `consulta` ativos; o agente que atende `GFPREPROD` pode sincronizar parâmetros compartilhados.
* O caso restaura a matriz original de `CONSULTA` e exclui o registro de teste ao final.

### 4. Procedimento Passo a Passo
1. Como `admin`, registre a matriz atual do perfil `CONSULTA` e altere temporariamente suas funcionalidades para somente `VIEW_PARAM_RECORDS`.
2. Entre como `consulta`, abra **ADMINISTRAÇÃO → Parâmetros Compartilhados**, filtre por grupo e confirme que a listagem funciona, mas não exibe **Novo parâmetro**, **Editar**, **Desativar**, **Reativar** ou **Excluir**. O acesso direto a `/admin_param_records/form` e o POST de gravação com CSRF válido devem retornar `403`.
3. Como `admin`, teste a validação de texto com `|`, CR, LF e controle; confirme que os valores são recusados sem truncamento. Teste também `group_code` e `val_01` acima de 500 caracteres.
4. Crie um registro temporário `HOMOLOG_<AAAAMMDD>_PARAMS_CSV_<HHMM>` com `sort_order = 10` e valor sintético em `val_01`. Edite o valor, desative e reative o registro; confirme cada alteração na lista.
5. Aguarde a sincronização do agente. No servidor, confira `var/<agente>/params.csv`, cabeçalho `group_code|sort_order|val_01|...|val_10`, linha do registro ativo e modo `0600`.
6. Confirme que uma alteração real cria um backup `var/<agente>/.bkp/params_AAAAMMDD_HHMMSS_<pid>.csv` em `0600`; aguarde uma sincronização sem alterações e confirme que nenhum backup novo foi criado. A quantidade de backups não deve ultrapassar `params_max_backups` (padrão `100`).
7. Crie um ticket de `contar_linhas_arquivo` em `GFPREPROD` usando o próprio script como arquivo de entrada. No `var/<agente>/works/ticket_<id>/sss_context.env`, confirme que `SSS_PARAMS_CSV` aponta para o arquivo do agente.
8. Exclua o registro temporário pela Web, aguarde sua remoção do `params.csv` e restaure a matriz original de `CONSULTA`.

### 5. Resultado Esperado
* A consulta é permitida com somente `VIEW_PARAM_RECORDS`; os endpoints de escrita são negados sem `MANAGE_PARAM_RECORDS`.
* O CRUD e as validações de comprimento/caracteres funcionam sem truncamento silencioso.
* `params.csv` reflete registros ativos, tem delimitador `|` e modo `0600`; mudança real produz backup, sincronização sem mudança não produz backup adicional e a retenção respeita o limite configurado.
* O contexto do ticket contém `SSS_PARAMS_CSV`; o registro temporário é removido e a matriz de `CONSULTA` é restaurada.

### 6. Ações de Limpeza / Rollback
* Obrigatório: excluir o registro temporário, confirmar sua remoção de `params.csv` e restaurar a matriz original de `CONSULTA`.

### 7. Evidências
* **Figura 127** (`CT-35_1.png`) — Parâmetros Compartilhados: perfil somente leitura com `VIEW_PARAM_RECORDS`.
* **Figura 128** (`CT-35_2.png`) — Parâmetros Compartilhados: inclusão do registro temporário.
* **Figura 129** (`CT-35_3.png`) — Parâmetros Compartilhados: registro gerenciado pelo administrador.
* **Figura 130** (`CT-35_4.png`) — Ticket com `SSS_PARAMS_CSV` no `sss_context.env`.

---

## Caso 38 — `CT-36` — Agentes por Ambiente (Etapa 2: vínculo pela tela, relido pelo agente)

### 1. Identificador e Título
`CT-36 — Agentes por Ambiente: vínculo agente ↔ ambiente pela tela, relido pelo agente sem reiniciar`

### 2. Objetivo
Validar a tela **ADMINISTRAÇÃO → Agentes por Ambiente** (`MANAGE_AGENT_ENVS`, só no `ADMINISTRADOR`): a lista por ambiente com a situação de cada agente, a recusa de código fora da regra `agente*`, o aviso de gravação sem mudança, a inclusão e a retirada de um agente, a releitura do vínculo pelo agente a cada ciclo **sem reiniciar** (lista publicada no painel **Agentes**, mesmo "Iniciado em"), a auditoria `AGENT_ENVS_UPDATE` e o `403` para quem não tem a funcionalidade (README §2.4.3, §8.12 passo 8 e §10, tabela 19).

### 3. Pré-requisitos e Ambiente
* DEV com o vínculo do seed: `agente0001` → `GFPREPROD`; `agente0002` → `CLONE1`, `CLONE2`, `CLONE6` e `CLONE7`; os dois agentes ativos.
* Usuários `admin`, `op.prod`, `consulta` e `homolog.restrito` (do `PREPARO`) ativos.
* O caso devolve o vínculo do seed ao final, mesmo se um passo falhar.

### 4. Procedimento Passo a Passo
1. Como `admin`, abra **ADMINISTRAÇÃO → Agentes por Ambiente**. Confira os 5 ambientes com os agentes do seed e a situação `Ativo` de cada um (Figura 131).
2. Abra **Editar** do `CLONE6`: o `agente0002` aparece marcado (Figura 132).
3. Em **Incluir agentes**, informe `Agente X!` e salve: o campo é recusado com "Código de agente inválido" (Figura 133).
4. Salve sem mudar nada: aparece "Nenhuma alteração: a lista de agentes do ambiente já era esta.".
5. Informe `agente0001` em **Incluir agentes** e salve: "Agentes do ambiente salvos com sucesso."; na lista, o `CLONE6` mostra `agente0001` e `agente0002`.
6. Abra **Agentes** e aguarde até 90 s: o cartão do `agente0001` passa a publicar `CLONE6` em **Ambientes**, com o mesmo **Iniciado em** de antes (Figura 134).
7. No `CLONE6`, desmarque o `agente0001` e salve: o painel volta a mostrar só `GFPREPROD` no `agente0001`, e a lista do `CLONE6` só o `agente0002`.
8. Em **Auditoria**, filtre a ação `AGENT_ENVS_UPDATE`: as duas alterações aparecem como "Agentes do ambiente" (Figura 135).
9. Como `op.prod`, `consulta` e `homolog.restrito`, abra `/admin_agent_envs/index` pela URL: `403`; o `op.prod` não vê o item no menu.

### 5. Resultado Esperado
* A tela lista os ambientes com os agentes e a situação; código inválido é recusado no campo e gravar sem mudança só avisa.
* A inclusão e a retirada valem para o agente no próximo ciclo (10 s), sem reinício: a lista publicada no painel muda e o "Iniciado em" não.
* Cada gravação gera uma linha `AGENT_ENVS_UPDATE` na entidade do ambiente; quem não tem `MANAGE_AGENT_ENVS` recebe `403`.

### 6. Ações de Limpeza / Rollback
* Obrigatório: o `CLONE6` de volta só com o `agente0002` (o roteiro faz isso no `finally`).

### 7. Evidências
* **Figura 131** (`CT-36_1.png`) — Agentes por Ambiente: lista por ambiente.
* **Figura 132** (`CT-36_2.png`) — Agentes do ambiente CLONE6: formulário.
* **Figura 133** (`CT-36_3.png`) — Código de agente inválido recusado.
* **Figura 134** (`CT-36_4.png`) — Painel Agentes: agente0001 com CLONE6 publicado sem reiniciar.
* **Figura 135** (`CT-36_5.png`) — Auditoria: Agentes do ambiente.

---

## Caso 39 — `CT-37` — Segurança Transversal (403 por rota e perfil, 405, CSRF, Origin e cabeçalhos)

### 1. Identificador e Título
`CT-37 — Segurança transversal: 403 por rota e perfil, 405, CSRF, Origin e cabeçalhos`

### 2. Objetivo
Conferir as guardas da aplicação em **todas** as rotas, e não só nas telas visitadas pelos outros casos (README §4.2 e §4.3; AGENTS §2.3). A referência é uma tabela das 113 rotas da aplicação (inclusive as três do CR-043: `docs/manual`, `docs/readme` e `docs/agents`; a das imagens do manual do CR-044: `docs/image`; as seis de Entradas de Scripts: `inputs/*`; as nove do cadastro de grupos do CR-042: `admin_exec_groups/*`; e as cinco da operação dos grupos: `exec_groups/*`), com o método aceito e a funcionalidade exigida em cada uma, tirada dos controllers. O caso confere:
* `403` por GET e por POST (com token CSRF válido) em toda rota cuja funcionalidade o perfil não tem;
* `405` para método errado;
* recusa de POST sem token, com token errado, com Origin de outro site e sem Origin nem Referer;
* os cabeçalhos de segurança e a ausência de código e estilo inline no HTML.

Nenhum POST grava: a guarda recusa antes da ação.

### 3. Pré-requisitos e Ambiente
* Usuários `admin`, `op.prod`, `consulta` e `homolog.restrito` (do `PREPARO`) ativos, com os perfis do seed (`OPERADOR`, `CONSULTA`) e o `HOMOLOG_RESTRITO`.
* Ferramenta para enviar POST com cabeçalhos escolhidos (o roteiro usa o próprio navegador e, para o Origin, uma requisição fora dele com o cookie da sessão).

### 4. Procedimento Passo a Passo
1. Como `op.prod`, `consulta` e `homolog.restrito`, abra pela URL cada rota GET sem a funcionalidade do perfil: todas respondem `403` com "Você não tem permissão para abrir esta página." (Figura 136, `/admin_users/index` com o `op.prod`).
2. Com os mesmos usuários, envie POST com o token CSRF da página a cada rota de escrita sem a funcionalidade: todas respondem `403`.
3. Como `admin`, tire temporariamente `VIEW_LOGS` e `EXEC_SCRIPT` do `HOMOLOG_RESTRITO`. Como `homolog.restrito`, abra as rotas de consulta (`/tickets/index`, `/tickets/detail`, `/tickets/output`, `/tickets/output_file`, `/logs/chunk`, `/logs/download`): `403`. Devolva a matriz do perfil.
4. Como `admin`, abra por GET cada rota de escrita: `405`. Envie POST com token válido a `/admin_users/index`: `405`.
5. Envie POST sem token e com token errado a `/tickets/cancel`, `/admin_users/save`, `/admin_profiles/save_matrix`, `/upload/send`, `/audit/export` e `/default/logout`: todos `403`, e a sessão continua aberta (o logout sem token não saiu).
6. Envie POST a `/admin_users/save` com token válido e Origin `http://site-externo.invalid`: `403`. Repita sem Origin e sem Referer: `403`. Como controle, o mesmo POST com o Origin do próprio site a `/admin_users/index` passa da guarda e recebe `405`.
7. Confira os cabeçalhos da página inicial logada: `Content-Security-Policy` com `script-src 'self'`, `style-src 'self'` e `frame-ancestors 'none'`, sem `unsafe-inline`; `X-Content-Type-Options: nosniff`; `X-Frame-Options: DENY`; `Referrer-Policy: same-origin`; `Cache-Control: no-store`.
8. Confira o HTML enviado pelo servidor em 8 telas (início, tickets, usuários, agentes por ambiente, auditoria, upload, arquivos de scripts e agendamentos): nenhum `<script>` inline, `style=` ou atributo de evento.

### 5. Resultado Esperado
* Toda rota sem a funcionalidade do perfil responde `403`, por GET e por POST; método errado responde `405`.
* POST sem token, com token errado, com Origin externo ou sem Origin é recusado com `403`, sem gravar e sem derrubar a sessão.
* Cabeçalhos de segurança presentes e HTML sem código ou estilo inline.

### 6. Ações de Limpeza / Rollback
* Obrigatório: a matriz do `HOMOLOG_RESTRITO` de volta, com `VIEW_LOGS` e `EXEC_SCRIPT` (o roteiro faz isso no `finally` e confere).

### 7. Evidências
* **Figura 136** (`CT-37_1.png`) — Acesso direto a uma tela de administração sem permissão: `403`.

---

## Caso 40 — `CT-38` — Auditoria Minuciosa (Login, Cadastros, Parâmetros Compartilhados, Permissões e Agentes)

### 1. Identificador e Título
`CT-38 — Auditoria minuciosa: login, cadastros, Parâmetros Compartilhados, permissões, agentes e consultas sem trilha`

### 2. Objetivo
Conferir, linha a linha na tela **ADMINISTRAÇÃO** → **Auditoria** (`/audit/index`), o que cada ação grava em `tbsss_audit` (README §4.4): ação, ator, entidade, ID com link e o texto do `detail`. O caso confere:
* login certo, saída, senha errada, login inexistente, bloqueio após 5 falhas e desbloqueio pelo `admin`;
* o padrão dos cadastros: `CREATE` só com os campos preenchidos, `UPDATE` com `campo: antigo -> novo` só do que mudou, gravação sem mudança sem linha nova, `DEACTIVATE` com `active: Y -> N` e reativação como `UPDATE` com `active: N -> Y`;
* a exceção dos Parâmetros Compartilhados (`CREATE`, `DEACTIVATE`, `ACTIVATE`, `DELETE`, com o resumo do registro; decisão H-2);
* `PERM_UPDATE` ao tirar e devolver uma funcionalidade de um perfil, e `AGENT_START` de cada agente;
* telas de consulta que não gravam nada, e a trilha sem senha nem token `enc1:`.

A seta do `detail` é `->`, em ASCII (decisão D-H2a, 18/12/2026, README §2.2): o banco do DEV (`GFPR`, `WE8ISO8859P15`) gravava `¿` no lugar de `→`.

### 3. Pré-requisitos e Ambiente
* Usuários `admin` e `homolog.restrito` (do `PREPARO`) ativos; perfil `HOMOLOG_RESTRITO` com `UPLOAD_ACCESS`.
* Agentes do DEV no ar (o `AGENT_START` de cada um nos últimos 80 dias).
* Funcionalidades `MANAGE_PARAMETERS`, `MANAGE_PARAM_RECORDS`, `MANAGE_USERS`, `MANAGE_PROFILES` e `VIEW_AUDIT` no `admin`.

### 4. Procedimento Passo a Passo
1. **Login.** Como `homolog.restrito`, entre e saia; depois tente uma senha errada. Tente também um login que não existe (até 30 caracteres, por exemplo `hml0810.inexistente`). Como `admin`, filtre a auditoria por ator `homolog.restrito`, entidade Usuários e data de hoje: confira `LOGIN_OK`, `LOGOUT` e `LOGIN_FAILED` nessa ordem, com o ID do usuário, e o `detail` "Falha de login: senha incorreta (tentativa n de 5)", sem a senha digitada. O login inexistente aparece com ID `-` e "usuario inexistente". Erre a senha do `homolog.restrito` mais 5 vezes: as falhas e um `LOGIN_LOCKED` ("Conta bloqueada por 5 falhas consecutivas"). Desbloqueie pelo `admin` em **Gestão de Usuários** (`UPDATE` com "desbloqueado") e entre de novo com a senha certa. (Figura 137.)
2. **Cadastro (Gestão de Parâmetros).** Crie um parâmetro `homolog_<rodada>_aud_<hhmm>` só com código, rótulo e tipo `TEXT`: o `CREATE` não traz `description`, `default_value`, `validation_regex` nem `options_json`. Altere só o rótulo: `UPDATE` exatamente `label: <antigo> -> <novo>`. Grave de novo sem mudar nada: nenhuma linha nova. Desative (`DEACTIVATE` com `active: Y -> N`) e reative (`UPDATE` com `active: N -> Y`). Filtre por entidade Parâmetros e pelo ID: só as linhas do parâmetro, com o ID levando a `/admin_parameters/form/<id>`, e nenhum `¿` no detalhe. (Figura 138.)
3. **Parâmetros Compartilhados.** Crie o registro `HOMOLOG_<rodada>_AUD_<hhmm>` e, pela lista, desative, reative e exclua. A auditoria mostra `CREATE`, `DEACTIVATE`, `ACTIVATE` e `DELETE` nessa ordem, com o resumo do registro ("… cadastrado", "… desativado", "… reativado", "… excluido"). (Figura 139.)
4. **Permissões.** Em **Gestão de Perfis**, tire `UPLOAD_ACCESS` do `HOMOLOG_RESTRITO` e devolva: dois `PERM_UPDATE`, com `-UPLOAD_ACCESS` e `+UPLOAD_ACCESS`.
5. **Agentes.** Filtre por ação `AGENT_START` e ator `SYSTEM:<agente>` desde 80 dias atrás: ao menos uma linha de cada agente do DEV, na entidade Agentes, com "Agente iniciado em <host> (pid …, versao …)".
6. **Consultas.** Conte as linhas do `admin` no dia, abra seis telas de consulta (Gestão de Usuários, Gestão de Parâmetros, Tickets, Agenda, Agentes e Parâmetros Compartilhados) e a própria Auditoria, e conte de novo: o número não muda.
7. **Vazamento.** Exporte ou leia a trilha do dia: nenhuma senha usada no caso e nenhum token `enc1:`.

### 5. Resultado Esperado
* Cada ação grava a linha esperada, com ator, entidade, ID e `detail` corretos, e a seta em ASCII (`->`).
* Gravar sem mudança e abrir telas de consulta não gravam auditoria.
* Nenhuma senha nem token `enc1:` na trilha.

### 6. Ações de Limpeza / Rollback
* O parâmetro do caso fica desativado; o registro compartilhado é excluído; `UPLOAD_ACCESS` volta ao `HOMOLOG_RESTRITO`; o `homolog.restrito` termina desbloqueado (o roteiro faz isso no `finally`).

### 7. Evidências
* **Figura 137** (`CT-38_1.png`) — Auditoria do `homolog.restrito`: entrada, saída e senha errada.
* **Figura 138** (`CT-38_2.png`) — Auditoria do parâmetro: inclusão, alteração, desativação e reativação, com a seta `->`.
* **Figura 139** (`CT-38_3.png`) — Auditoria dos Parâmetros Compartilhados: `ACTIVATE` e `DELETE` próprios.
* Ensaio de 18/12/2026: 33/33 no caso; rodada oficial de 19/12/2026: 33/33.

---

## Caso 41 — `CT-39` — Configurações (CR-040: Parâmetros do Sistema pela Tela, sem Reiniciar)

### 1. Identificador e Título
`CT-39 — Configurações: padrão sem cadastro, gravação, recusa fora da faixa, efeito sem reiniciar, voltar ao padrão, auditoria e 403`

### 2. Objetivo
Conferir a tela **ADMINISTRAÇÃO** → **Configurações** (`/admin_settings/index`, `MANAGE_SETTINGS`; CR-040, README §2.4.3 e §12.1), que guarda em `tbsss_settings` os parâmetros de funcionamento antes lidos do `config.ini`. O caso confere:
* a lista com todos os parâmetros do catálogo (`settings_catalog.py`), no quadro Global e no quadro do agente, com **`Não configurado: segue o padrão do sistema (<valor>)`** nos que não têm cadastro;
* a recusa de um valor fora da faixa no campo, sem gravar nem auditar;
* a gravação de `upload_max_size_mb` (Global) e o efeito sem reiniciar: o web relê a cada 30 segundos, e a tela **Upload** passa a mostrar o limite novo (decisão D-C7c);
* a gravação sem mudança, que só avisa;
* a gravação de `max_parallel_jobs` do agente do `GFPREPROD`;
* **`Voltar ao padrão`** nas duas chaves, com o Upload de volta ao limite padrão;
* a auditoria `SETTINGS_UPDATE` (entidade Configurações) com `<escopo> <chave>: <antes> -> <depois>` e `padrao (<valor>)` quando não há cadastro;
* o `403` por GET e por POST (com CSRF válido) e o menu sem o item para quem não tem `MANAGE_SETTINGS`.

### 3. Pré-requisitos e Ambiente
* Banco com a tabela `tbsss_settings` (esquema v1 com 20 tabelas; CR-040, P2) e processos com os arquivos enxutos da C6.
* `upload_max_size_mb` (Global) e `max_parallel_jobs` do agente do `GFPREPROD` sem cadastro (o caso não mexe em chave já configurada pelo operador; `env_passthrough`, `connection_map` e `log_level` podem estar cadastrados).
* Diretório de Upload `CARGA_FISCAL` (do `CT-29`) e usuários `op.prod`, `consulta` e `homolog.restrito` ativos.

### 4. Procedimento Passo a Passo
1. **Lista.** Como `admin`, abra **ADMINISTRAÇÃO** → **Configurações**: o texto da tela diz que o parâmetro não configurado segue o padrão do sistema; o quadro **Global (todos os processos)** traz todas as chaves globais do catálogo e o quadro **Agente agente0001** as chaves por agente. `upload_max_size_mb` aparece com **Em vigor** `15360` e **`Não configurado: segue o padrão do sistema (15360)`**. Em **OPERAÇÃO** → **Upload**, no `CARGA_FISCAL`, o campo de envio mostra **`limite: 15360 MiB`**. (Figura 140.)
2. **Fora da faixa.** Edite `upload_max_size_mb` com `0` e salve: o campo é recusado com **`O mínimo é 1 (recebido: 0).`**, e o formulário mostra a faixa e o padrão. Nada é gravado. (Figura 141.)
3. **Gravação.** Grave `7`: **`Configuração salva com sucesso.`**, e a linha passa a **`Configurado`**, por `admin`. Volte ao **Upload** do `CARGA_FISCAL` e recarregue: em até 30 segundos (o roteiro espera até 45 s) aparece **`limite: 7 MiB`**, sem reiniciar o web. (Figura 142.)
4. **Sem mudança.** Grave `7` de novo: **`Nenhuma alteração: o valor já era este.`**
5. **Chave por agente.** Edite `max_parallel_jobs` no quadro **Agente agente0001** e grave `4`.
6. **Voltar ao padrão.** No formulário de cada chave, clique em **`Voltar ao padrão`**: **`O parâmetro voltou ao padrão do sistema.`**; as duas linhas voltam a **`Não configurado`**, o formulário deixa de oferecer o botão, e o **Upload** volta a **`limite: 15360 MiB`** em até 30 segundos.
7. **Auditoria.** Em **Auditoria**, filtre por ação `SETTINGS_UPDATE`, entidade Configurações e data de hoje: exatamente quatro linhas novas, do `admin`: `GLOBAL upload_max_size_mb: padrao (15360) -> 7`, `agente0001 max_parallel_jobs: padrao (8) -> 4`, `GLOBAL upload_max_size_mb: 7 -> padrao (15360)` e `agente0001 max_parallel_jobs: 4 -> padrao (8)`. A recusa e a gravação sem mudança não geram linha; nenhum `¿` nem `enc1:`. (Figura 143.)
8. **Sem permissão.** Como `op.prod`, `consulta` e `homolog.restrito`: o menu não tem **Configurações**, `/admin_settings/index` responde `403`, e um POST em `/admin_settings/save` com CSRF válido também responde `403`, sem gravar. (Figura 144.)

### 5. Resultado Esperado
* A tela lista todos os parâmetros do catálogo, com o padrão do sistema dos não configurados.
* O valor gravado vale sem reiniciar (Upload em até 30 s) e a volta ao padrão também.
* Recusa e gravação sem mudança não gravam nem auditam; a auditoria traz antes e depois com a seta em ASCII.
* Sem `MANAGE_SETTINGS`: sem o item no menu e `403` por GET e por POST.

### 6. Ações de Limpeza / Rollback
* As duas chaves voltam ao padrão (o roteiro faz isso no `finally`, mesmo com falha no meio do caso).

### 7. Evidências
* **Figura 140** (`CT-39_1.png`) — Configurações: parâmetros com o padrão do sistema.
* **Figura 141** (`CT-39_2.png`) — Configurações: valor fora da faixa recusado.
* **Figura 142** (`CT-39_3.png`) — Upload: limite de 7 MiB lido da configuração, sem reiniciar.
* **Figura 143** (`CT-39_4.png`) — Auditoria: Configurações (`SETTINGS_UPDATE`).
* **Figura 144** (`CT-39_5.png`) — Configurações: `403` para o `op.prod`.

---

## Caso 42 — `CT-40` — Documentos na Tela (CR-043: Manual do Usuário, README e AGENTS em HTML)

### 1. Identificador e Título
`CT-40 — Documentos na tela: manual para todos, README e AGENTS com VIEW_TECH_DOCS, HTML seguro e 403`

### 2. Objetivo
Conferir a seção **AJUDA** do menu (CR-043, README §2.4.3): o **Manual do usuário** (`/docs/manual`), que todo usuário autenticado abre, e a **Documentação técnica** (`/docs/readme` e `/docs/agents`), só com `VIEW_TECH_DOCS`. O caso confere:
* o título, a data da última alteração do arquivo, a barra de troca e o sumário, com todas as âncoras apontando para uma seção que existe;
* a conversão (tabelas e blocos de código, nenhum `**` solto fora de código);
* o HTML do documento como o servidor envia: só as marcas e os atributos da lista fechada, links só internos, sem `<script>` inline, `style=` nem evento;
* o `HEAD` aceito (`text/html`, `Cache-Control: no-store`), o `POST` recusado com `405` e o documento fora da lista com `404`;
* o `403` no README e no AGENTS e o menu sem **Documentação técnica** para quem não tem `VIEW_TECH_DOCS`, que continua lendo o manual;
* as capturas da homologação no manual (CR-044): carregam na tela, vêm só pela rota `/docs/image/<nome>` (README e AGENTS não têm imagem), com `image/png`, `nosniff` e cache privado; nome inválido dá `404`, `POST` dá `405` e, sem sessão, o pedido vai ao login.

### 3. Pré-requisitos e Ambiente
* Banco com `VIEW_TECH_DOCS` (21 funcionalidades no catálogo atual; num banco criado antes do CR-043, o aditivo `05_add_view_tech_docs`, README §11.1) e o web com o código do CR-043 e CR-044.
* Usuários `op.prod`, `consulta` e `homolog.restrito` ativos (o `homolog.restrito` vem do `PREPARO`).

### 4. Procedimento Passo a Passo
1. **Menu.** Como `admin`, confira a seção **AJUDA** com **Manual do usuário** e **Documentação técnica**.
2. **Manual.** Abra **AJUDA** → **Manual do usuário**: título **Manual do usuário**, **Última alteração do arquivo** com data e hora, a barra com os três documentos (o atual destacado) e o **Sumário**. Clique no primeiro título do sumário: a página vai à seção. (Figuras da rodada: `CT-40_1.png` e `CT-40_3.png`.)
3. **README e AGENTS.** Pela barra, abra **README (especificação)** e **AGENTS (regras de código)**: tabelas e blocos de código formatados, nenhum `**` solto no texto, sumário sem link quebrado. (Figura 146.)
4. **HTML seguro.** No código-fonte da página (Ctrl+U), dentro de `<article class="sss-card sss-doc">`: só títulos, parágrafos, listas, tabelas, código, citações, ênfase, links internos (`#…` ou `/docs/…`), `span` e, só no manual, `img` com `src` em `/docs/image/…` (CR-044); nenhum `<script>`, `style=` nem `on…=`.
5. **Métodos e rota.** `HEAD /docs/manual` responde `200` com `Cache-Control: no-store`; `POST /docs/manual` com CSRF válido responde `405`; `/docs/inexistente` responde `404`.
6. **Sem permissão.** Como `op.prod`, `consulta` e `homolog.restrito`: o menu mostra **AJUDA** → **Manual do usuário** e não mostra **Documentação técnica**; o manual abre sem a barra de troca; `/docs/readme` e `/docs/agents` respondem `403` com "Você não tem permissão para abrir esta página." (Figura 148, com o `consulta`.) A imagem do manual continua respondendo `200` para os três.
7. **Imagens do manual (CR-044).** No manual, role até a primeira figura: a captura aparece, com a legenda **Figura N** abaixo. No código-fonte, toda `<img>` tem `src` em `/docs/image/<nome>.png`, `alt` e `loading="lazy"`. Abra uma imagem direto pelo endereço: `200`, `Content-Type: image/png`, `X-Content-Type-Options: nosniff` e `Cache-Control: private, max-age=3600`. `/docs/image/inexistente.png`, `/docs/image/CT-01_1.jpg` e `/docs/image/` respondem `404`; `POST` na imagem, `405`; numa janela sem sessão, o endereço da imagem leva ao login.

### 5. Resultado Esperado
* Todo usuário autenticado lê o manual; só quem tem `VIEW_TECH_DOCS` lê o README e o AGENTS.
* O documento chega como HTML da lista fechada, sem nada executável, e o sumário leva a seções que existem.
* Só `GET` e `HEAD`; documento fora da lista dá `404`.
* O manual mostra as capturas citadas, servidas só pela rota das imagens, com a mesma regra de acesso do manual; nome inválido dá `404`.

### 6. Ações de Limpeza / Rollback
* Nenhuma: o caso só lê.

### 7. Evidências
* **Figura 145** (`CT-40_1.png`) — Manual do usuário na tela, com o sumário.
* **Figura 146** (`CT-40_2.png`) — README na tela (`VIEW_TECH_DOCS`).
* **Figura 147** (`CT-40_3.png`) — Manual: seção aberta pelo sumário.
* **Figura 148** (`CT-40_4.png`) — README: `403` para o perfil CONSULTA.

---

## Caso 43 — `CT-41` — Grupos de Execução (CR-042: Cadastro, Disparo, Avanço pelo Agente, Retomada e Cancelamento)

### 1. Identificador e Título
`CT-41 — Grupos de execução (CR-042): disparo, avanço pelo agente, falha com Continuar, retomada e cancelamento`

### 2. Objetivo
Conferir os grupos de execução de ponta a ponta (CR-042, README §5.14 e §8.1): cada passo é um ticket comum, e o agente cria o ticket do passo seguinte quando o anterior termina, ou encerra a execução. O caso confere:
* o cadastro pela tela **ADMINISTRAÇÃO** → **Grupos de Execução**, com a ordem dos passos e a regra **Se o passo falhar** (**Parar o grupo** ou **Continuar**);
* o disparo e o acompanhamento em **OPERAÇÃO** → **Execuções de Grupos**, com o avanço pelo agente;
* um passo que falha com **Continuar**: o passo seguinte roda e a execução termina com erro;
* a linha **Grupo de execução** no detalhe do ticket;
* a retomada do primeiro passo sem sucesso em diante, com os tickets novos ligados aos anteriores em **Reexecuções**;
* o cancelamento de um passo em andamento: a execução termina cancelada, mesmo com **Continuar**, e o passo seguinte não roda;
* a trilha `GROUP_RUN_CREATE`, `GROUP_RUN_CANCEL`, `GROUP_RUN_RESUME` e `GROUP_RUN_FINISH` (este gravado pelo agente, ator `SYSTEM:<agente>`);
* a lista e o detalhe para quem só consulta, sem disparar, cancelar nem retomar.

### 3. Pré-requisitos e Ambiente
* Banco com as tabelas 21 a 24 (num banco de 20 tabelas, o aditivo `04_add_exec_groups`, README §11.1) e `MANAGE_EXEC_GROUPS` no perfil `ADMINISTRADOR`.
* Web e agentes com o código da fase G6 do CR-042 (o avanço roda no agente; reinicie os agentes depois de atualizar).
* Arquivos `scripts_ambiente/diagnostico/gerar_saida.sh` e `esperar.sh` (este fica rodando até ser cancelado, no máximo 300 s).

### 4. Procedimento Passo a Passo
1. **Scripts de diagnóstico.** Como `admin`, em **Gestão de Scripts**, cadastre e libere em `GFPREPROD`: `diag_grupo_ok` (`diagnostico/gerar_saida.sh`, `sh`), `diag_grupo_falha` (`diagnostico/nao_existe_grupo.sh`, arquivo que não existe) e `diag_grupo_espera` (`diagnostico/esperar.sh`).
2. **Grupo A.** Em **Grupos de Execução**, clique em **Novo grupo**, informe `HOMOLOG_<AAAAMMDD>_GRUPO_A` e salve. Em **Incluir passo**, inclua, todos em `GFPREPROD`: `diag_grupo_ok` (**Parar o grupo**), `diag_grupo_falha` (**Continuar**) e `diag_grupo_ok` (**Parar o grupo**). (Figura 149.)
3. **Disparo.** Em **Execuções de Grupos**, dispare o grupo A com prioridade 2: o detalhe mostra **Passo 1 de 3** e o passo 1 com a situação do ticket dele (**Esperando** ou, se o agente já o pegou, **Rodando**). (Figura 150.)
4. **Avanço.** Acompanhe sem recarregar mais que o necessário: em cerca de um ciclo do agente (10 s) depois do fim de cada passo, o passo seguinte ganha ticket. Resultado: passo 1 **Deu certo**, passo 2 **Deu erro**, passo 3 **Deu certo** e a execução **Deu erro**. (Figura 151.)
5. **Ticket do passo.** Abra o ticket do passo 2: **Grupo de execução** mostra "Passo 2 de 3 do grupo HOMOLOG_<AAAAMMDD>_GRUPO_A (execução #N)" e a situação `FAILED / PRECHECK_FAILED`. (Figura 152.)
6. **Retomada.** Na execução do grupo A, clique em **Retomar** e confirme: a execução volta a **Rodando** no **Passo 2 de 3**, o passo 1 mantém o ticket, e os passos 2 e 3 rodam com tickets novos. No ticket novo de cada um, **Reexecuções** → **Ticket original** aponta o ticket anterior do passo. A execução termina de novo com erro (o arquivo do passo 2 continua ausente). (Figura 153.)
7. **Cancelamento.** Cadastre `HOMOLOG_<AAAAMMDD>_GRUPO_B` com `diag_grupo_espera` (**Continuar**) e `diag_grupo_ok` (**Parar o grupo**), em `GFPREPROD`, e dispare. Com o ticket do passo 1 **Rodando**, clique em **Cancelar execução** e confirme: aparece "Cancelamento pedido ao agente". Em seguida, a execução fica **Cancelado**, o passo 1 **Cancelado** e o passo 2 **Não rodou**. (Figura 154.)
8. **Trilha.** Em **Auditoria**, filtre por ação: `GROUP_RUN_CREATE`, `GROUP_RUN_CANCEL` e `GROUP_RUN_RESUME` com o ator `admin`; `GROUP_RUN_FINISH` com o ator `SYSTEM:<agente>` e os detalhes `... passo 3 de 3 SUCCESS -> FAILED` (grupo A) e `... passo 1 de 2 CANCELLED -> CANCELLED` (grupo B). (Figura 155.)
9. **Só consulta.** Como `consulta`: **Execuções de Grupos** lista as execuções; o detalhe abre sem **Retomar** nem **Cancelar execução**; `/exec_groups/run/<id do grupo A>` responde `403`.

### 5. Resultado Esperado
* O agente avança cada execução sozinho: cria o ticket do passo seguinte (solicitante e prioridade da execução, criado por `SYSTEM:<agente>`) ou encerra a execução.
* Falha com **Parar o grupo** encerra com erro; com **Continuar**, segue e termina com erro; cancelado sempre encerra **Cancelado**.
* A retomada refaz do primeiro passo sem sucesso em diante, com os tickets ligados aos anteriores.
* Toda ação fica na trilha; o encerramento, com o ator do agente.

### 6. Ações de Limpeza / Rollback
* Desative os grupos `HOMOLOG_<AAAAMMDD>_GRUPO_A` e `_B` (**Desativar**) e os três scripts `diag_grupo_*`. As execuções e os tickets ficam como evidência.

### 7. Evidências
* **Figura 149** (`CT-41_1.png`) — Cadastro do grupo A com três passos.
* **Figura 150** (`CT-41_2.png`) — Execução do grupo A logo após o disparo.
* **Figura 151** (`CT-41_3.png`) — Grupo A terminado: passo 2 com erro, passo 3 rodou por causa do Continuar.
* **Figura 152** (`CT-41_4.png`) — Ticket do passo 2 com a linha do grupo de execução.
* **Figura 153** (`CT-41_5.png`) — Passo 3 refeito com o ticket anterior em Reexecuções.
* **Figura 154** (`CT-41_6.png`) — Grupo B cancelado: o passo seguinte não rodou.
* **Figura 155** (`CT-41_7.png`) — Auditoria do encerramento pelo agente (`GROUP_RUN_FINISH`).

---

## Caso 44 — `CT-42` — Cadastros (H3: Credenciais de Ambiente, Conflito de Versão, Validações, Limites e Listas)

### 1. Identificador e Título
`CT-42 — Cadastros (H3): credenciais de ambiente, conflito de versão, validações, limites e listas saneadas`

### 2. Objetivo
Conferir as regras comuns dos cadastros da **ADMINISTRAÇÃO** (README §4.1, §6 e §7). O caso confere:
* a credencial do ambiente (usuário e senha do banco): a senha é cifrada no cadastro e nunca volta à tela, ao HTML nem à auditoria; gravar com a senha vazia mantém a credencial; trocar o usuário exige a senha nova; remover exige a senha vazia;
* as recusas do ambiente: nome em minúsculas, `INTERNAL`, nome repetido, DSN com usuário e senha, DSN acima de 250 caracteres, usuário sem senha e senha com menos de 4 caracteres;
* as validações e os limites de usuários, perfis, parâmetros e scripts, sem gravar nada;
* desativar e reativar um parâmetro;
* o conflito de versão com dois editores: o segundo a gravar recebe "Outra pessoa mudou este registro enquanto você editava." e fica a gravação do primeiro, em usuários, perfis, ambientes, parâmetros, scripts e grupos de execução;
* as listas com página e tamanho fora do padrão (`page=0`, `page=abc`, `page=999999`, `size=9999`, `size=-5`): abrem a página 1 com 20 por página, sem erro.

### 3. Pré-requisitos e Ambiente
* `PREPARO` feito (perfil `HOMOLOG_RESTRITO` e usuário `homolog.restrito`).
* Arquivo `scripts_ambiente/diagnostico/gerar_saida.sh`.
* A senha do ambiente de teste é inventada na hora e não é anotada em lugar nenhum; o ambiente de teste não tem agente.

### 4. Procedimento Passo a Passo
1. **Recusas do ambiente.** Como `admin`, em **Ambientes** → **Novo ambiente**, tente gravar, um por vez: nome `homolog_<aaaammdd>_env` (minúsculas); nome `INTERNAL`; nome `GFPREPROD` (já existe); DSN `usr/<senha>@db01.local:1521/svc`; DSN com mais de 250 caracteres; usuário `app_homolog` sem senha; usuário com a senha `abc`. Cada tentativa mostra a mensagem do campo e nada é gravado; a senha digitada no DSN não volta na página.
2. **Credencial.** Grave `HOMOLOG_<AAAAMMDD>_ENV` com DSN `db01.local:1521/svc`, usuário `app_homolog` e uma senha. A lista de ambientes explica que a senha fica cifrada no cadastro. Ao reabrir: o usuário aparece, o campo de senha vem vazio, e o código-fonte da página não tem a senha nem `enc1:`; aparece a opção **Remover credencial do cadastro**. (Figura 156.)
3. **Manter, trocar e remover.** Grave só a descrição, com a senha vazia: a credencial continua. Troque o usuário sem senha: "Ao trocar o usuário, informe a senha do novo usuário."; com a senha nova, grava. Marque **Remover credencial** com a senha preenchida: "Para remover a credencial, deixe a senha vazia e use a opção de remoção."; com a senha vazia, a credencial sai.
4. **Trilha.** Em **Auditoria**, filtre pela entidade **Ambientes** e o ID do ambiente: a inclusão e as alterações aparecem (a credencial como `environment_credential: updated` ou `removed`), sem a senha nem `enc1:`. (Figura 157.)
5. **Validações.** Sem gravar nada: login `Maria Silva`; login `admin` (repetido); nome do usuário com 61 caracteres; confirmação diferente da senha; perfil `homolog ct42`; perfil `OPERADOR` (repetido); descrição do perfil com 101 caracteres; código de parâmetro `Data Ref`; parâmetro sem rótulo; código de parâmetro repetido; rótulo com 61 caracteres; script com nome repetido (a recusa pode vir pelo diretório automático de Upload do mesmo nome, conferido antes); script sem grupo. (Figura 158.)
6. **Parâmetro.** Desative e reative o parâmetro `homolog_<aaaammdd>_ct42`.
7. **Dois editores.** Para cada cadastro (usuário `homolog.restrito`, perfil `HOMOLOG_RESTRITO`, o ambiente, o parâmetro, o script `diag_ct42` e o grupo `HOMOLOG_<AAAAMMDD>_GRUPO_C42`), abra o formulário em duas abas. Na aba B, mude a descrição (ou o nome, no usuário; o rótulo, no parâmetro) e grave. Na aba A, mude o mesmo campo e grave: aparece "Outra pessoa mudou este registro enquanto você editava." e, ao reabrir, fica o valor da aba B. Devolva o valor original. (Figura 159.)
8. **Listas.** Abra cada lista (usuários, perfis, ambientes, scripts, parâmetros, Parâmetros Compartilhados, diretórios de Upload, Agentes por Ambiente, grupos, agendamentos, tickets, execuções de grupos e auditoria) com `?page=0&size=9999`, `?page=abc&size=-5` e `?page=999999&size=20`: todas abrem sem erro. A auditoria com `?page=0&size=9999` mostra a página 1 com 20 linhas. (Figura 160.)

### 5. Resultado Esperado
* A senha do ambiente só entra; nunca sai pela tela, pelo HTML nem pela auditoria.
* Toda recusa mostra a mensagem do campo e não grava nada.
* O segundo editor nunca apaga a gravação do primeiro.
* Página e tamanho inválidos viram página 1 e 20 por página.
* Agentes por Ambiente e Configurações também gravam com versão; ficam fora deste caso porque a mudança afeta os agentes no ar (testes automatizados, `CT-36` e `CT-39`). O `toggle` e o `delete` negados nos Parâmetros Compartilhados estão no `CT-37`.

### 6. Ações de Limpeza / Rollback
* Desative o ambiente `HOMOLOG_<AAAAMMDD>_ENV`, o parâmetro `homolog_<aaaammdd>_ct42`, o grupo `HOMOLOG_<AAAAMMDD>_GRUPO_C42` e o script `diag_ct42`. O roteiro também desativa o ambiente de teste de uma rodada anterior interrompida.

### 7. Evidências
* **Figura 156** (`CT-42_1.png`) — Ambiente com credencial: a senha não reaparece e há a opção de remover.
* **Figura 157** (`CT-42_2.png`) — Trilha do ambiente sem senha nem token.
* **Figura 158** (`CT-42_3.png`) — Validação no cadastro de scripts: nada é gravado.
* **Figura 159** (`CT-42_4.png`) — Conflito de versão: o segundo editor recebe o aviso e nada é gravado.
* **Figura 160** (`CT-42_5.png`) — Lista com página e tamanho fora do padrão: página 1, 20 por página.

---

## Caso 45 — `CT-43` — Disparo e Tickets (H4: Validações, Acesso pela URL, Sigiloso, Cancelamento e Log)

### 1. Identificador e Título
`CT-43 — Disparo e tickets (H4): validações do disparo, acesso pela URL, sigiloso mascarado, cancelamento em cada estado e log`

### 2. Objetivo
Conferir as regras do disparo e da vida do ticket (README §5.4 a §5.6, §6 e §8.6). O caso confere:
* as recusas do disparo, cada campo com a sua mensagem e sem ticket: obrigatório vazio, texto fora da expressão regular, número, data e opção inválidos, valor sigiloso curto, agendamento no passado, além de 366 dias ou em formato inválido, e a prioridade 1 pedida por quem não é administrador;
* o acesso pela URL: script não homologado no ambiente, ambiente inativo e script inativo respondem `403`, inclusive por `POST` direto;
* o parâmetro sigiloso: aparece como `****` na confirmação, no detalhe, no log e na auditoria, e não volta ao formulário recusado;
* o ticket sem saída: sem o quadro **Saída** e `404` no download;
* a reexecução com o mesmo sigiloso, mascarado, e a trilha `TICKET_RERUN`;
* o cancelamento em cada estado: **Esperando** (na hora), **Rodando** (pedido ao agente) e encerrado (só avisa); o perfil `CONSULTA`, sem `CANCEL_TICKET`, não vê o botão e o `POST` responde `403`;
* o `/logs/chunk`: `400` para posição inválida e `404` para ticket inexistente.

### 3. Pré-requisitos e Ambiente
* `PREPARO` feito; agente do `GFPREPROD` no ar.
* Arquivos `scripts_ambiente/diagnostico/eco_parametros.sh` (mostra no log os argumentos e os `SSS_PARAM_*`, sem gravar saída), `gerar_saida.sh` e `esperar.sh`.
* O valor sigiloso é inventado na hora e não é anotado em lugar nenhum.

### 4. Procedimento Passo a Passo
1. **Massa.** Como `admin`, em **Gestão de Parâmetros**, cadastre (ou reative) `hml_ct43_texto` (TEXT, flag `--texto`, expressão `^[A-Z]{3}$`), `hml_ct43_numero` (NUMBER, `--numero`), `hml_ct43_data` (DATE, `--data`), `hml_ct43_opcao` (SELECT, `--opcao`, opções A e B) e `hml_ct43_sigilo` (TEXT sigiloso). Cadastre `diag_ct43` (`diagnostico/eco_parametros.sh`), liberado só em `GFPREPROD`, e vincule os cinco, com o texto obrigatório.
2. **Recusas.** No disparo do `diag_ct43` em `GFPREPROD`, envie o texto vazio, o número `doze`, a data `2026-02-30`, uma opção fora da lista e o sigiloso `abc`: as cinco mensagens aparecem juntas, o campo sigiloso volta vazio e nada é criado. (Figura 161.) Depois: texto `abc` com agendamento em 2020 ("não está no formato esperado" e "O horário escolhido já passou."); agendamento em 2099 ("Escolha uma data até ..."); agendamento `31/12/2026 10:00` ("Informe uma data e hora válidas para o agendamento.").
3. **Acesso pela URL.** `/tickets/new?script_id=<diag_ct43>&environment=CLONE1` responde `403`. Libere o script também em `HOMOLOG_CT43_ENV` (ambiente sem agente): o disparo abre; desative o ambiente e a mesma URL responde `403`; devolva a liberação só ao `GFPREPROD`. Cadastre e desative `diag_ct43_inativo`: a URL do disparo e um `POST` em `/tickets/create` respondem `403`.
4. **Prioridade 1.** Como `op.prod`, no disparo de `gerar_hash_arquivo`, force a prioridade 1 (a lista não a oferece): "A prioridade 1 é exclusiva de administradores." e nada é criado.
5. **Sigiloso.** Como `admin`, dispare `diag_ct43` com `ABC`, `12.5`, `2026-12-31`, `B` e um sigiloso. A confirmação mostra o sigiloso como `****`. (Figura 162.) O ticket termina **Deu certo**; o detalhe mostra `****`; o log mostra `argumentos=--texto ABC --numero 12.5 --data 2026-12-31 --opcao B` e `SSS_PARAM_HML_CT43_SIGILO=****`. (Figura 163.) O detalhe não tem o quadro **Saída**, e `/tickets/output/<id>` responde `404`.
6. **Reexecução.** Clique em **Rodar de novo** e confirme: o ticket novo roda com o mesmo sigiloso, mascarado no log. Em **Auditoria**, a ação `TICKET_RERUN` aponta o ticket novo e o original, e nem ela nem a `TICKET_CREATE` mostram o sigiloso. (Figura 164.)
7. **Cancelamento.** Agende o `diag_ct43` para amanhã. Como `consulta`, o ticket aparece **Esperando** sem **Cancelar este pedido**, e um `POST` em `/tickets/cancel` responde `403`. Como `admin`, cancele: "Ticket cancelado." e **Cancelado**; pedir de novo: "O ticket já estava encerrado.". Dispare `diag_ct43_espera` (`esperar.sh`) e, com ele **Rodando**, cancele: "Cancelamento solicitado ao agente; ele vai encerrar a execução."; pedir de novo: "O cancelamento já havia sido solicitado." (ou já encerrado); o agente o encerra **Cancelado**. No ticket que deu certo, não há o botão, e o `POST` só avisa "O ticket já estava encerrado.", sem mudar a situação.
8. **Log.** `/logs/chunk` com `offset=abc` ou `offset=-1` responde `400`; com `ticket_id` inexistente, inválido ou ausente, `404`.

### 5. Resultado Esperado
* Nenhuma recusa cria ticket; cada uma mostra a mensagem do campo.
* O sigiloso só entra: sai como `****` na tela, no log e na auditoria.
* Quem não pode disparar ou cancelar recebe `403`, pela tela ou por `POST` direto.
* O cancelamento respeita o estado: na hora, pedido ao agente ou só aviso.

### 6. Ações de Limpeza / Rollback
* Desative `diag_ct43` e `diag_ct43_espera` (`diag_ct43_inativo` já fica inativo). Os parâmetros `hml_ct43_*` e o ambiente inativo `HOMOLOG_CT43_ENV` ficam para a próxima rodada; os tickets ficam como evidência.

### 7. Evidências
* **Figura 161** (`CT-43_1.png`) — Disparo recusado: cada campo com a sua mensagem.
* **Figura 162** (`CT-43_2.png`) — Confirmação do disparo com o parâmetro sigiloso mascarado.
* **Figura 163** (`CT-43_3.png`) — Log do ticket com o parâmetro sigiloso mascarado.
* **Figura 164** (`CT-43_4.png`) — Auditoria da reexecução (`TICKET_RERUN`).

---

## Caso 46 — `CT-44` — Agendamentos (H5: Tipos de Regra, Prévia, Recusas, Pausa e Retomada e Execução Perdida)

### 1. Identificador e Título
`CT-44 — Agendamentos (H5): tipos de regra com prévia e próxima execução, recusas, pausa e retomada na trilha e misfire`

### 2. Objetivo
Conferir as regras de agendamento (README §7.2 a §7.7). O caso confere:
* uma regra de cada tipo (**Única**, **Diária**, **Semanal**, **Mensal** e **Expressão CRON**), com a prévia das próximas execuções, a descrição em palavras e a próxima execução na lista;
* o dia 31 da regra mensal, que cai no último dia dos meses mais curtos;
* as recusas de cada campo, sem gravar nada: nome, tipo, data da regra única, data com segundos ou em outro formato, fim antes do início, horário, dias da semana, dia do mês e regra sem próxima execução;
* pausar e retomar, com os avisos "já pausada" e "já ativa" e a trilha (`SCHEDULE_PAUSE` e a retomada como `UPDATE`);
* a política de execução perdida (*misfire*) visível na tela **Configurações**.

### 3. Pré-requisitos e Ambiente
* `PREPARO` feito; arquivo `scripts_ambiente/diagnostico/gerar_saida.sh`.
* Todas as regras começam em janeiro de 2027: nenhuma roda durante o caso.

### 4. Procedimento Passo a Passo
1. **Script.** Como `admin`, cadastre `diag_ct44` (`diagnostico/gerar_saida.sh`), liberado em `GFPREPROD`, e abra **Regras de Agendamento** → nova regra para ele em `GFPREPROD`.
2. **Recusas.** Tente gravar, uma por vez: sem nome ("Informe o nome da regra."); sem tipo ("Selecione o tipo de recorrência."); **Única** sem data ("Informe a data e hora da execução."); início `2027-01-01T08:00:30` ou `01/01/2027 08:00` ("Informe uma data e hora válidas."); fim antes do início ("A data de fim não pode ser anterior à de início."); horário `25:00` ("Horário inválido; use HH:MM (00:00 a 23:59)."); **Semanal** sem dias ("Campo obrigatório para recorrência ..."); **Mensal** no dia 32 ("Dia do mês deve estar entre 1 e 31."); **Diária** às 06:00 com início 01/01/2027 10:00 e fim 01/01/2027 11:00 ("A regra não tem próxima execução."). Nada é gravado. (Figura 165.)
3. **Uma regra de cada tipo.** Preencha e confira a prévia antes de gravar:
   * **Única** em 15/01/2027 09:45: "Uma vez, em 15/01/2027 09:45";
   * **Diária** às 06:00 desde 01/01/2027: de 01/01 a 05/01/2027 às 06:00;
   * **Semanal** às 07:30, seg, qua e sex, desde 04/01/2027: 04, 06, 08, 11 e 13/01/2027;
   * **Mensal** às 08:00 no dia 31, desde 01/01/2027: 31/01, 28/02, 31/03, 30/04 e 31/05/2027 (Figura 166);
   * **Expressão CRON** `*/15 8-18 * * 1-5` desde 04/01/2027: 08:00, 08:15, 08:30, 08:45 e 09:00 de 04/01/2027.
   Grave cada uma: a lista mostra a descrição e, como próxima execução, a primeira data da prévia. Na **Única**, o campo **Fim** fica vazio. (Figura 167.)
4. **Pausar e retomar.** Na regra semanal, clique em **Pausar** e confirme: "Regra ... pausada." e **Pausado**; pausar de novo: "A regra já está pausada.". Clique em **Retomar** e confirme: "Regra ... retomada.", ativa, com a próxima execução 04/01/2027 07:30; retomar de novo: "A regra já está ativa.".
5. **Trilha.** Em **Auditoria**, filtre a entidade **Regras de agendamento** e o ID da regra: a inclusão (`CREATE`), a pausa (`SCHEDULE_PAUSE`, `active: Y -> N`, `MANUAL`) e a retomada (`UPDATE`, `active: N -> Y`). (Figura 168.)
6. **Execução perdida.** Em **Configurações**, a linha **Execução perdida dos agendamentos** mostra a política em vigor (`RUN_ONCE` ou `SKIP`) e a explicação.

### 5. Resultado Esperado
* A prévia e a lista concordam com a regra, inclusive no dia 31.
* Toda recusa mostra a mensagem do campo e não grava nada.
* Pausa e retomada ficam na trilha; repetir só avisa.
* A frase da **Agenda** para uma regra atrasada só aparece com o agente parado (caso das situações disruptivas). A prioridade 1 recusada a quem não é administrador fica nos testes automatizados: nenhum perfil do seed tem `MANAGE_SCHEDULES` sem ser administrador.

### 6. Ações de Limpeza / Rollback
* Pause as regras `HOMOLOG_<AAAAMMDD>_C44_*` (ficam como evidência; o roteiro também pausa as de uma rodada anterior interrompida) e desative `diag_ct44`.

### 7. Evidências
* **Figura 165** (`CT-44_1.png`) — Regra recusada: fim antes do início.
* **Figura 166** (`CT-44_2.png`) — Prévia da regra mensal no dia 31: fevereiro e abril no último dia.
* **Figura 167** (`CT-44_3.png`) — Lista com uma regra de cada tipo e a próxima execução.
* **Figura 168** (`CT-44_4.png`) — Trilha da regra: inclusão, pausa e retomada.

---

## Caso 47 — `CT-45` — Arquivos (H6: Permissões do Diretório de Upload, Diretório Inativo, Limite de 20 Níveis e Visualização acima de 512 KiB)

### 1. Identificador e Título
`CT-45 — Arquivos (H6): diretório sem envio, download ou exclusão, diretório inativo, limite de 20 níveis e visualização acima de 512 KiB`

### 2. Objetivo
Conferir as regras de disco do módulo **Upload** e de **Arquivos de Scripts** (README §5.10 a §5.12). O caso confere:
* o diretório de Upload sem envio, download ou exclusão: os botões somem e a rota responde `403`, sem tocar no disco;
* cada permissão sozinha, que mostra só os botões dela;
* o diretório inativo, fora do seletor e com `404` pela URL e pela rota;
* o limite de 20 níveis de subpastas, no Upload e em **Arquivos de Scripts**: o nível 20 abre, mas a **Nova Pasta** nele e um caminho de 21 níveis são recusados com a mensagem do limite;
* a visualização: até 512 KiB abre; acima disso o botão **Visualizar** some e a rota responde `415`; arquivo binário é recusado com mensagem própria.

### 3. Pré-requisitos e Ambiente
* `PREPARO` feito (usuário `homolog.restrito` com `UPLOAD_ACCESS`).
* O diretório `HOMOLOG_C45` (pasta `var/shared/homolog_c45`) é cadastrado na primeira rodada e reaproveitado nas seguintes; fica inativo ao final.

### 4. Procedimento Passo a Passo
1. **Diretório.** Como `admin`, em **Diretórios de Upload**, cadastre `HOMOLOG_C45` com o caminho `homolog_c45` (confirme a criação da pasta) e marque envio, download e exclusão. Como `homolog.restrito`, em **Upload**, crie a pasta `pasta_a`; ponha um arquivo `amostra.txt` na pasta. Com tudo liberado aparecem **Nova Pasta**, o envio, **Baixar**, **Baixar .zip** e **Excluir**.
2. **Sem permissões.** Como `admin`, desmarque envio, download e exclusão (o diretório segue **Ativo**). Como `homolog.restrito`, o arquivo e a pasta continuam na lista, mas nenhum botão de ação aparece. (Figura 169.) Pela rota, com o token da sessão, Nova Pasta, envio, download, download `.zip` e exclusão respondem `403`, e nada muda no disco.
3. **Cada permissão sozinha.** Só download: **Baixar** e **Baixar .zip** aparecem, e o arquivo baixa. Só envio: **Nova Pasta** e o envio aparecem, sem **Baixar** nem **Excluir** (Figura 170). Só exclusão: só **Excluir** aparece.
4. **Diretório inativo.** Como `admin`, desmarque **Ativo**: a lista mostra **Inativo**. Como `homolog.restrito`, o diretório some do seletor do **Upload**; pela URL (`/upload/index?dir_id=<id>`) a tela responde `404` (Figura 171), e o download e a Nova Pasta pela rota também respondem `404`, sem criar nada.
5. **Limite de 20 níveis no Upload.** Reative o diretório e crie as pastas `n01/n02/…/n20`. O nível 20 abre, com o caminho no breadcrumb. Nele, **Nova Pasta** `n21` é recusada: "O limite é de 20 níveis de subpastas; não dá para abrir nem criar pasta além dele." (Figura 172.) Um caminho de 21 níveis pela URL mostra a mesma mensagem.
6. **Limite de 20 níveis em Arquivos de Scripts.** Como `admin`, crie `homolog_c45/n02/…/n20` em `scripts_ambiente/`. O nível 20 abre; a **Nova Pasta** nele e o caminho de 21 níveis mostram a mesma mensagem, sem criar nada.
7. **Visualização.** Em `scripts_ambiente/homolog_c45/`, ponha `no_limite.txt` (512 KiB), `acima.txt` (600 KiB) e `binario.dat` (com um byte zero). **Visualizar** aparece para `no_limite.txt` e abre o conteúdo com o tamanho de 524288 bytes (Figura 173); para `acima.txt` o botão não aparece, só **Baixar**, que entrega o arquivo inteiro, e a rota de visualização responde `415` com "Arquivo acima do limite de visualização (512 KiB); use Baixar.". Em `binario.dat`, o visualizador mostra "Arquivo binário não pode ser visualizado; use Baixar." (Figura 174.)

### 5. Resultado Esperado
* O que a permissão não libera não aparece na tela e é recusado com `403` pela rota.
* O diretório inativo some do seletor e responde `404`.
* Nenhuma pasta passa de 20 níveis, nem pela Nova Pasta.
* O limite de visualização vale para a tela e para a rota, com mensagens acentuadas.

### 6. Ações de Limpeza / Rollback
* Apague as pastas criadas em `var/shared/homolog_c45/` e `scripts_ambiente/homolog_c45/` e deixe `HOMOLOG_C45` inativo (o roteiro faz isso no fim, mesmo se o caso falhar no meio).

### 7. Evidências
* **Figura 169** (`CT-45_1.png`) — Upload: diretório sem envio, download nem exclusão (só navegação).
* **Figura 170** (`CT-45_2.png`) — Upload: diretório só com envio.
* **Figura 171** (`CT-45_3.png`) — Upload: diretório inativo responde 404 pela URL.
* **Figura 172** (`CT-45_4.png`) — Upload: Nova Pasta recusada no nível 20.
* **Figura 173** (`CT-45_5.png`) — Arquivos de Scripts: arquivo de 512 KiB no visualizador.
* **Figura 174** (`CT-45_6.png`) — Arquivos de Scripts: arquivo binário recusado no visualizador.

---

## Caso 48 — `CT-46` — Interface (H7: 360 px, Tema Escuro, Árvore de Rodar um Script, Ordenação e Painel de Agentes)

### 1. Identificador e Título
`CT-46 — Interface (H7): 360 px e tema escuro nas telas principais, árvore de Rodar um script, ordenação e painel de agentes`

### 2. Objetivo
Conferir a interface (README §2.4) nas telas principais. O caso confere:
* 24 telas principais em 360 px sem rolagem lateral (tabelas largas rolam dentro do próprio quadro; caminhos longos quebram a linha);
* as mesmas telas no tema escuro do sistema, com fundo escuro, texto claro e nenhum bloco branco;
* a árvore de **Rodar um script**: abre recolhida, guarda os grupos abertos só na aba, a busca abre os grupos sozinha e, ao limpar, volta ao estado manual;
* a ordenação da lista de tickets por clique no cabeçalho, com `aria-sort`, o aviso "Ordenado por ..." e **Limpar ordenação**, mantida na atualização automática;
* o painel de agentes: atualização a cada 15 segundos mantendo aberta a lista de tickets do agente e, numa falha simulada, a parada com aviso.

### 3. Pré-requisitos e Ambiente
* Pelo menos dois tickets na lista (rodadas anteriores) e os agentes `agente0001` e `agente0002` no ar.
* Navegador com o tema do sistema trocável (claro/escuro) e a largura de 360 px (modo celular das ferramentas do navegador).

### 4. Procedimento Passo a Passo
1. **360 px.** Como `admin`, abra em 360 px: Painel inicial, Rodar um script, Tickets, Agenda, Regras de Agendamento, Agentes, Auditoria, Saídas, Upload, Entradas de Scripts, Execuções de Grupos, os cadastros do menu **Administração**, Configurações, o manual e **O que eu posso fazer**. Nenhuma tela rola para o lado; as tabelas rolam dentro do quadro. (Figura 175.)
2. **Tema escuro.** Com o sistema no tema escuro, as mesmas telas ficam com fundo escuro, texto claro e nenhum quadro branco. (Figura 176.)
3. **Árvore.** Em **Rodar um script**, a árvore abre recolhida. Abra o primeiro grupo e recarregue: ele continua aberto. Busque `gerar_hash`: o grupo da rotina abre sozinho e as demais somem (Figura 177); busque um nome que não existe: "Nenhuma rotina corresponde à busca."; limpe a busca: volta só o grupo que estava aberto. Numa aba nova a árvore abre recolhida. **Recolher tudo** fecha os grupos.
4. **Ordenação.** Em **Tickets**, clique em **#**: crescente, com "Ordenado por # (crescente)." e **Limpar ordenação**; clique de novo: decrescente. Escolha a atualização a cada 3 segundos: a tabela é trocada e a ordenação continua (Figura 178). **Limpar ordenação** volta à ordem do servidor.
5. **Painel de agentes.** Em **Agentes**, abra a lista de tickets do `agente0001` e espere 15 segundos: "Atualizado às ..." e a lista continua aberta. Com a rede da página cortada (ferramentas do navegador, modo offline), na próxima atualização o painel mostra "Atualização automática interrompida. Recarregue a página." e o aviso "Não foi possível atualizar o painel de agentes. Recarregue a página.". (Figura 179.)

### 5. Resultado Esperado
* Nenhuma tela principal rola para o lado em 360 px, e o tema escuro não deixa bloco branco.
* A árvore lembra os grupos abertos só na aba.
* A ordenação é anunciada (`aria-sort`) e sobrevive à atualização automática.
* O painel de agentes avisa quando para de atualizar. Os estados do agente parado, sem sinal ou bloqueado ficam para as situações do agente (H8).

### 6. Ações de Limpeza / Rollback
* Nenhuma: o caso só lê. Volte o navegador ao tema claro e à largura normal.

### 7. Evidências
* **Figura 175** (`CT-46_1.png`) — Lista de tickets em 360 px.
* **Figura 176** (`CT-46_2.png`) — Tema escuro: tela Configurações.
* **Figura 177** (`CT-46_3.png`) — Rodar um script: busca abre os grupos da rotina.
* **Figura 178** (`CT-46_4.png`) — Tickets ordenados por # com atualização automática.
* **Figura 179** (`CT-46_5.png`) — Painel de agentes: falha simulada na atualização.

---

## Caso 49 — `CT-47` — Situações do Agente (H8a: Health, Ambiente sem Agente, Fila sem Atendente e Vínculo Relido sem Reiniciar)

### 1. Identificador e Título
`CT-47 — Situações do agente (H8a): health, ambiente sem agente, fila sem atendente e vínculo relido sem reiniciar`

### 2. Objetivo
Conferir, sem parar nenhum processo, como o SSS mostra um ambiente que nenhum agente atende (README §8.12, §12.1 e §13). O caso confere:
* o `health` (`scripts/health.py`, plugin do Nagios) com o DEV como está: `SSS OK`, código 0;
* um ambiente ativo sem agente: o aviso em **Agentes por Ambiente** e o `health` em `CRITICAL` (código 2);
* um ticket nesse ambiente, que fica **Esperando** e aparece na **Fila sem atendente** do painel de agentes e no `health`;
* o vínculo pela tela: o agente relê, roda o ticket e não reinicia; o painel e o `health` voltam ao normal.

### 3. Pré-requisitos e Ambiente
* `PREPARO` feito; agentes no ar e saudáveis; arquivo `scripts_ambiente/diagnostico/gerar_saida.sh`.
* Acesso ao servidor para rodar o `health` na raiz da instalação: `python3 scripts/health.py --name <agente>`.
* O ambiente `HOMOLOG_C47` é cadastrado na primeira rodada e reaproveitado nas seguintes; fica sem agente e inativo ao final.

### 4. Procedimento Passo a Passo
1. **health.** No servidor, rode `python3 scripts/health.py --name agente0001`: "SSS OK - 0 problemas", código 0.
2. **Ambiente sem agente.** Como `admin`, cadastre (ou reative) o ambiente `HOMOLOG_C47` sem nenhum agente. Em **Agentes por Ambiente**, a linha dele mostra "Nenhum agente: o ambiente não roda scripts", e o formulário avisa "Nenhum agente atende este ambiente: os tickets dele ficam na fila até um agente ser vinculado." (Figura 180.) O `health` responde `CRITICAL`, código 2: "ambiente HOMOLOG_C47 ativo sem nenhum agente saudavel".
3. **Fila sem atendente.** Cadastre `diag_ct47` (`diagnostico/gerar_saida.sh`), libere-o em `GFPREPROD` e `HOMOLOG_C47` e rode-o no `HOMOLOG_C47`. Depois de 15 segundos o ticket continua **Esperando**. Em **Agentes**, o quadro **Fila sem atendente** mostra "Há pedidos vencidos sem servidor disponível para o ambiente." com o `HOMOLOG_C47` (Figura 181); o `health` acrescenta "fila sem atendente: 1 tickets de HOMOLOG_C47/sh".
4. **Vínculo.** Em **Agentes por Ambiente**, inclua o agente do `GFPREPROD` no `HOMOLOG_C47`. Sem reiniciar nada, o agente relê o vínculo e o ticket termina em **Deu certo**, com o ambiente e o agente no detalhe (Figura 182). O **Iniciado em** do agente no painel não muda, o quadro **Fila sem atendente** some e o `health` volta a `SSS OK`.

### 5. Resultado Esperado
* Ambiente ativo sem agente é avisado na tela e no `health`; o ticket dele espera sem erro.
* O vínculo pela tela vale sem reiniciar o agente, e o ticket que esperava roda.
* Os estados de agente parado, sem sinal ou bloqueado ficam para as situações disruptivas (H8b, só com `SSS_HOMOLOG_DISRUPTIVE=1`).

### 6. Ações de Limpeza / Rollback
* Tire o agente do `HOMOLOG_C47`, desative o ambiente e o `diag_ct47` e confira o `health` em `SSS OK` (o roteiro faz isso no fim, mesmo se o caso falhar no meio).

### 7. Evidências
* **Figura 180** (`CT-47_1.png`) — Agentes por Ambiente: ambiente sem agente.
* **Figura 181** (`CT-47_2.png`) — Painel de agentes: fila sem atendente.
* **Figura 182** (`CT-47_3.png`) — Ticket do HOMOLOG_C47 concluído depois do vínculo.

---

## Caso 50 — `CT-49` — Entradas de Scripts (`SCRIPT_INPUT_ACCESS`: Pasta Exclusiva `script_<id>/`, Escopo `404`, `SSS_SCRIPT_INPUT_DIR` e Auditoria)

### 1. Identificador e Título
`CT-49 — Entradas de Scripts (SCRIPT_INPUT_ACCESS): explorador POSIX em script_<id>/, escopo 404, SSS_SCRIPT_INPUT_DIR e auditoria`

### 2. Objetivo
Validar ponta a ponta o módulo **Entradas de Scripts** (README §5.10.1 e §8.6; aditivo `06_add_script_input_access`), garantindo:
* controle RBAC por `SCRIPT_INPUT_ACCESS` (`403` e item oculto no menu para perfis sem a funcionalidade);
* criação idempotente em disco da pasta exclusiva `<input_base_dir>/script_<id>/` (`0750`) no cadastro/edição sem criar `SSS_ENTRADA_*` em `tbsss_upload_dirs`, além da exibição de `#<id>`, `script_<id>` e do atalho **`Entradas do script`**;
* criação de subpastas (`0750`), navegação com **Breadcrumb** e **`Subir um nível`**, limite de 20 níveis, envio atômico (`0640`, sem sobras `.sss_upload_tmp.*`), proteção contra sobrescrita acidental com confirmação modal, download individual (`nosniff`) e `.zip` em streaming;
* bloqueio de path traversal (`400`/`404`) e de symlinks (ocultados na listagem e recusados no download);
* entrega de `SSS_SCRIPT_INPUT_DIR` no `sss_context.env` (sem `SSS_INPUT_DIR`) e leitura do arquivo pelo script executado no agente;
* escopo de scripts ativos por perfil (`404` para script fora do perfil ou inativo) e trilha de auditoria (`SCRIPT_INPUT_MKDIR`, `SCRIPT_INPUT_UPLOAD`, `SCRIPT_INPUT_DOWNLOAD` e `SCRIPT_INPUT_DELETE`).

### 3. Pré-requisitos e Ambiente
* Banco com as 21 funcionalidades RBAC (incluindo `SCRIPT_INPUT_ACCESS` no `ADMINISTRADOR`; em banco criado antes do recurso, aplicar o aditivo `06_add_script_input_access`).
* Script `scripts_ambiente/diagnostico/entrada_script.sh` (`0755`) em disco e agentes `agente0001`/`agente0002` no ar.
* Usuários `admin`, `op.prod`, `consulta` e `homolog.restrito` ativos.

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Acesso negado sem `SCRIPT_INPUT_ACCESS`:** faça login como `op.prod`, `consulta` e `homolog.restrito`; confirme que o menu **OPERAÇÃO** não exibe **Entradas de Scripts** e que `/inputs/index` responde **`403`**.
2. **Cadastro do script e atalho:** faça login como `admin`, confira **OPERAÇÃO** → **Entradas de Scripts** no menu e crie em **Gestão de Scripts** o script `diag_ct49` (`diagnostico/entrada_script.sh`, `bash`, `NONE`, homologado em `GFPREPROD`). Confirme que a pasta `script_<id>` foi criada em `<input_base_dir>` com modo `0750`, que nenhum diretório `SSS_ENTRADA_*` foi criado em **Diretórios de Upload**, e que a tela de edição exibe `#<id>`, `script_<id>` e o botão **`Entradas do script`**.
3. **Explorador, subpasta e envio atômico:** clique em **`Entradas do script`** para abrir `/inputs/index?script_id=<id>` exibindo `SSS_SCRIPT_INPUT_DIR` (Figura 183). Crie a subpasta `lote_ct49_<HHMM>` (`0750`), entre nela (Breadcrumb + **`Subir um nível`**) e envie `insumo_ct49.csv` (`0640`, sem sobras `.sss_upload_tmp.*`, Figura 184).
4. **Sobrescrita, downloads, path traversal, symlink e 20 níveis:**
   * Reenvie `insumo_ct49.csv` sem marcar **`Substituir se já existir`** (recusado com explicação); marque a opção, confirme na modal e confira o novo conteúdo no download individual (`200`, `X-Content-Type-Options: nosniff`) e no download `.zip` da subpasta (`application/zip`, começa com `PK`).
   * Tente acessar subpath com `..` (`400`/`404`) e confirme que um symlink colocado em disco na pasta é ocultado na listagem e bloqueado no download (`400`/`404`).
   * Crie 20 níveis de subpastas: o nível 20 abre normalmente, mas **Nova Pasta** dentro do nível 20 é recusada sem criar o nível 21 em disco.
5. **Consumo pelo agente (`SSS_SCRIPT_INPUT_DIR`):** envie `entrada_agente.txt` na raiz de `script_<id>` e dispare `diag_ct49` em `GFPREPROD`. No log do ticket concluído (`Deu certo`), confira `SSS_SCRIPT_INPUT_DIR`, a ausência de `SSS_INPUT_DIR` e o conteúdo de `entrada_agente.txt` (Figura 185); no disco do agente, confirme `SSS_SCRIPT_INPUT_DIR` em `sss_context.env`.
6. **Escopo RBAC (`404`) e exclusão:**
   * Conceda temporariamente `SCRIPT_INPUT_ACCESS` a `HOMOLOG_RESTRITO` (sem liberar `diag_ct49` na aba Scripts): como `homolog.restrito`, `/inputs/index` abre (`200`), mas `/inputs/index?script_id=<id_diag_ct49>` responde **`404`**. Restaure a matriz de `HOMOLOG_RESTRITO`.
   * Como `admin`, exclua o arquivo e a subpasta pela tela confirmando na modal (Figura 186). Desative `diag_ct49` e confirme que `/inputs/index?script_id=<id_diag_ct49>` passa a responder **`404`**.
7. **Auditoria:** em **ADMINISTRAÇÃO** → **Auditoria**, confirme os registros de `SCRIPT_INPUT_MKDIR`, `SCRIPT_INPUT_UPLOAD`, `SCRIPT_INPUT_DOWNLOAD` e `SCRIPT_INPUT_DELETE` na entidade **Scripts** (Figura 187).

### 5. Resultado Esperado (Critérios de Aceite)
* Sem `SCRIPT_INPUT_ACCESS`: item oculto no menu e `403` pela URL.
* Cadastro cria `<input_base_dir>/script_<id>/` (`0750`) sem tocar em `tbsss_upload_dirs`.
* Envio atômico (`0640`), confirmação modal de sobrescrita e exclusão, downloads individual/`.zip`, bloqueio de traversal/symlinks e limite de 20 níveis funcionando integralmente.
* Ticket executa com `Deu certo`, comprovando `SSS_SCRIPT_INPUT_DIR` no `sss_context.env` (sem `SSS_INPUT_DIR`) e leitura do arquivo enviado.
* Script fora do perfil ou inativo responde `404`; todas as 4 ações `SCRIPT_INPUT_*` registradas na Auditoria.

### 6. Ações de Limpeza / Rollback
* Remover arquivos/subpastas de teste, restaurar a matriz de `HOMOLOG_RESTRITO` sem `SCRIPT_INPUT_ACCESS` e manter `diag_ct49` desativado ao final.

### 7. Evidências (24/12/2026)
* **Figura 183** (`CT-49_1.png`) — Entradas de Scripts: pasta inicial do script `diag_ct49`.
* **Figura 184** (`CT-49_2.png`) — Entradas de Scripts: arquivo listado na subpasta.
* **Figura 185** (`CT-49_3.png`) — Log do ticket lendo `SSS_SCRIPT_INPUT_DIR` e `entrada_agente.txt`.
* **Figura 186** (`CT-49_4.png`) — Entradas de Scripts: confirmação modal de exclusão.
* **Figura 187** (`CT-49_5.png`) — Auditoria: operações de Entradas de Scripts (`SCRIPT_INPUT_*`).

---

## Caso 51 — `ENCERRAMENTO` — Encerramento da Rodada: Pausa de Regras, Desativação do Usuário Temporário e Reset do `admin`

### 1. Identificador e Título
`ENCERRAMENTO — Encerramento: regras da homologação pausadas (ficam como evidência, sem rodar) e usuário de teste desativado`

### 2. Objetivo
Deixar o ambiente DEV do servidor 3067 limpo, seguro e pronto para operação normal após a bateria manual: pausar todas as regras `HOMOLOG_<AAAAMMDD>_*` (mantendo-as no histórico sem gerar novos tickets), desativar o usuário temporário `homolog.restrito` e devolver a senha do `admin` para `<SENHA_INICIAL>` (quando aplicável à política do ambiente DEV — decisão 15 do `DEPLOYMENT-SERVER.md`).

### 3. Pré-requisitos e Ambiente
* **URL:** `http://127.0.0.1:18000/script_scheduling_service/`
* **Usuário logado:** `admin` (`<SENHA_NOVA_ADMIN>`).

### 4. Procedimento Passo a Passo (Ações na Tela)
1. **Pausar todas as regras `HOMOLOG_<AAAAMMDD>_*`:**
   * Clique em **ADMINISTRAÇÃO** → **Regras de Agendamento**.
   * Filtre por **Nome:** `HOMOLOG_<AAAAMMDD>`.
   * Para cada regra que ainda esteja **Ativa** (ex.: `HOMOLOG_<AAAAMMDD>_DIARIA_<HHMM>`), clique em **Pausar** → confirme na modal. Confirme que restam **0 regras ativas** da homologação.
2. **Desativar o usuário temporário `homolog.restrito`:**
   * Clique em **ADMINISTRAÇÃO** → **Gestão de Usuários**.
   * Localize `homolog.restrito`, clique em **Editar** → clique em **Desativar** → confirme na modal.
   * *(O perfil `HOMOLOG_RESTRITO` permanece ativo sem usuários ativos, pronto para ser reaproveitado na próxima rodada.)*
3. **Conferir scripts de diagnóstico:**
   * Clique em **ADMINISTRAÇÃO** → **Gestão de Scripts** (filtro `Ativos`) e confirme que aparecem **apenas os 14 utilitários do seed** (nenhum `diag_*` ativo).
4. **Devolver a senha do `admin` para `<SENHA_INICIAL>` (se seguindo a decisão 15 do 3067):**
   * Clique em **Minha senha** (canto superior direito).
   * Preencha **Senha atual:** `<SENHA_NOVA_ADMIN>`, **Nova senha:** `<SENHA_INICIAL>`, **Confirmação da nova senha:** `<SENHA_INICIAL>` → clique em **Trocar senha**.
   * Clique em **Sair** e faça um login final como `admin` usando `<SENHA_INICIAL>` para confirmar o acesso. Clique em **Sair**.

### 5. Resultado Esperado (Critérios de Aceite)
* Todas as regras `HOMOLOG_<AAAAMMDD>_*` exibem situação **`Pausado`** (`0` ativas).
* Usuário `homolog.restrito` consta como **`Inativo`** na lista de usuários.
* Catálogo ativo contém exatamente os 14 utilitários do seed (nenhum `diag_*` residual ativo).
* Login final do `admin` com `<SENHA_INICIAL>` entra com sucesso no Painel Inicial.

### 6. Ações de Limpeza / Rollback
* Este caso **é** a etapa final de limpeza da rodada. Os registros `HOMOLOG_<AAAAMMDD>_*` (tickets, ambiente inativo, perfil temporário inativo, regras pausadas e trilha de auditoria) permanecem no banco como evidência auditável. Ao encerrar o dia, pode fechar o terminal do túnel SSH (`Ctrl+C`) na sua estação.

### 7. Referência à Evidência Oficial (24/12/2026)
* **Figura 188** (`ENCERRAMENTO_1.png`) — Regras da homologação pausadas ao final.

---

## Caso Extra — `CT-48` — Situações Disruptivas (H8b: Parada dos Agentes, Pausa no Keepalive, Fila sem Atendente e Regra Atrasada) — Fora da Sequência

### 1. Identificador e Título
`CT-48 — Situações disruptivas (H8b): parada controlada dos agentes, pausa no keepalive, AGENT_STOP/AGENT_START, fila sem atendente e regra atrasada`

### 2. Objetivo
Conferir o que acontece quando os agentes param de propósito e voltam (README §7.5, §8.11, §12.2 e §13). O caso confere:
* a parada controlada de um agente: pausa no keepalive (que deixa de religá-lo) e `sss-stop`; o painel mostra **Offline**, a trilha registra `AGENT_STOP` e o `health` acusa os ambientes sem agente;
* com só esse agente parado, o outro agente continua desdobrando as regras: a regra que vence vira ticket, que espera na **Fila sem atendente**;
* com todos os agentes parados, a regra que vence fica atrasada na **Agenda**, com a frase da política de execução perdida;
* na volta (pausa retirada e keepalive), `AGENT_START`, o ticket que esperava roda e a regra atrasada roda uma vez só (`RUN_ONCE`).

### 3. Pré-requisitos e Ambiente
* **Só no DEV local**, nunca no 3067 nem no PROD; o roteiro só roda o caso com `SSS_HOMOLOG_DISRUPTIVE=1` (`node capture_evidence.js PREPARO CT-48 ENCERRAMENTO`). Sem a variável, o caso é pulado com uma nota.
* Agentes no ar; política de execução perdida `RUN_ONCE` (tela **Configurações**); arquivo `scripts_ambiente/diagnostico/gerar_saida.sh`.

### 4. Procedimento Passo a Passo
1. **Script e regra.** Como `admin`, cadastre `diag_ct48` (`diagnostico/gerar_saida.sh`), liberado em `GFPREPROD` e `CLONE1`, e uma regra **Única** `HOMOLOG_<data>_C48_FILA` no `CLONE1` para daqui a 2 minutos.
2. **Parada de um agente.** No servidor: `bin/sss-keepalive.sh --pause agente0002` e `bin/sss-stop.sh agente0002`; o processo sai. Rodar `bin/sss-keepalive.sh agente0002` não o religa. Em **Agentes**, o `agente0002` aparece **Offline** (Figura do ensaio: `CT-48_1.png`); em **Auditoria**, "Agente parado"; o `health` acusa `CLONE1` (e os demais do agente) "ativo sem nenhum agente saudavel".
3. **Fila sem atendente.** Passado o horário, o `agente0001` desdobra a regra: o ticket é criado e fica **Esperando**, e o painel mostra a **Fila sem atendente** com o `CLONE1` (Figura do ensaio: `CT-48_2.png`).
4. **Todos parados.** Cadastre `HOMOLOG_<data>_C48_ATRASADA` (Única no `CLONE1`, daqui a 2 minutos) e pare também o `agente0001` (pausa e `sss-stop`); o `health` mostra `healthy_agents=0`. Um minuto depois do horário, a **Agenda** mostra a regra no quadro **Atrasado** com "deveria ter rodado às HH:MM; vai rodar assim que o servidor puder." (Figura do ensaio: `CT-48_3.png`.)
5. **Volta.** `bin/sss-keepalive.sh --resume <agente>` e `bin/sss-keepalive.sh <agente>` para cada um: os processos sobem, o painel mostra um novo **Iniciado em**, a trilha registra "Agente iniciado", o ticket que esperava dá certo, a regra atrasada roda uma vez (um ticket só, que dá certo) e fica **Concluída**, e o `health` volta a `SSS OK`.

### 5. Resultado Esperado
* A pausa no keepalive segura o agente parado; o `sss-stop` para sem sinal e fica na trilha.
* Um agente parado não para o desdobro: o ticket espera na fila até um agente do ambiente voltar.
* Só com todos parados a regra fica atrasada na Agenda (a partir do minuto seguinte ao horário: a Agenda conta o agora em minutos).
* Na volta, a execução perdida roda uma vez só (`RUN_ONCE`).

### 6. Ações de Limpeza / Rollback
* Retire a pausa e religue todos os agentes (o roteiro faz isso no fim, mesmo se o caso falhar no meio) e desative `diag_ct48`. As regras `_C48_` ficam concluídas.

### 7. Evidências
* `CT-48_1.png` — Painel de agentes: agente parado de propósito.
* `CT-48_2.png` — Painel de agentes: fila sem atendente com o agente parado.
* `CT-48_3.png` — Agenda: regra atrasada com todos os agentes parados.
* Caso fora da rodada oficial: as figuras ficam na pasta do ensaio disruptivo.

---

## Anexo — Roteiro Complementar: Validação Manual do `sss_context.env`, `SSS_PARAM_*` e Governança de Instâncias (Fases 1 e 2)

Use este roteiro em **DEV** (`http://127.0.0.1:18000/`) para validar em tela e no servidor `brtlvlty3067sl` o contexto em arquivo (`sss_context.env`), os parâmetros sigilosos em memória, a persistência de `SSS_WORK_DIR` e a governança `agente*`/`web*`:

### 1. Pré-requisitos
* Usuário **`admin`** logado no portal.
* Parâmetro **`documento_cliente_hml`** (`sensitive = 'Y'`, `TEXT`, sem `param_flag` obrigatória) criado em **Gestão de Parâmetros**.
* Parâmetro não sigiloso **`caminho_arquivo`** (ou outro `sensitive = 'N'`) disponível no catálogo.

### 2. Procedimento Passo a Passo
1. **Validar vínculo em script `NONE` (Sem argumentos) e `NAMED` sem flag:**
   * Em **ADMINISTRAÇÃO** → **Gestão de Scripts** → **Novo script**, crie `diag_context_none` com **Grupo:** `DIAGNOSTICO`, **Categoria:** `HOMOLOGACAO`, **Etapa:** `CONTEXTO`, **Interpretador:** `python3`, **Arquivo do script:** `operacional/teste_conexao_parametros/teste_conexao_parametros.py` e **Montagem:** `Sem argumentos (NENHUM)` → clique em **Salvar**.
   * Acesse **Parâmetros** do script `diag_context_none`:
     * Confirme que a busca oferece parâmetros sigilosos (`documento_cliente_hml`) e **não** exibe parâmetros comuns na sugestão; tente vincular um parâmetro comum via POST inválido se quiser testar a recusa (`Scripts "Sem argumentos" aceitam apenas parâmetros sigilosos.`).
     * Vincule **`documento_cliente_hml`** e salve normalmente.
2. **Validar ausência do valor sigiloso no comando (`argv` / modal / detalhe):**
   * Em **OPERAÇÃO** → **Rodar um script**, selecione `diag_context_none` no ambiente `GFPREPROD`.
   * Informe **`documento_cliente_hml`** = `12345678901` e clique em **Criar ticket**.
   * Na modal **`Confirmar disparo`**, confirme que **`Comando que será executado`** mostra `python3 operacional/teste_conexao_parametros/teste_conexao_parametros.py` (sem `--flag` nem valor sigiloso; no padrão `python_isolated = false` (tela **Configurações**), sem `-I`), enquanto o resumo de respostas exibe **`****`**. Confirme o disparo.
3. **Conferir o log do ticket e o isolamento do `os.environ` vs `sss_context.env`:**
   * Aguarde o ticket concluir em **`Deu certo`** e abra o **Log de execução**:
     * Em **`--- Variaveis do ambiente (os.environ) ---`**: confira que constam **`SSS_CONTEXT_FILE`** (apontando para `.../works/ticket_<id>/sss_context.env`), **`SSS_ENVIRONMENT_CONNECTION`**, **`PADRAO_VALOR_RUN_CONEXAO_BD`**, **`SSS_PARAM_DOCUMENTO_CLIENTE_HML`** (mascarado como `****` no log), variáveis base do SO (`PATH` com `/usr/local/bin`, `$ORACLE_HOME/bin`, `extra_path` e Python do agente; `HOME`, `TMPDIR`, `LANG`, `LC_ALL`, `TZ`) e `env_passthrough` (inclusive `PYTHONPATH` se configurado), **sem** `SSS_TICKET_ID`, `SSS_WORK_DIR`, `SSS_UPLOAD_DIRS` ou qualquer variável legada no `os.environ`.
     * Em **`--- Contexto SSS (SSS_CONTEXT_FILE) ---`**: confira todas as chaves não sensíveis carregadas por `load_sss_context()` (`SSS_TICKET_ID`, `SSS_REQUESTED_BY=admin`, `SSS_ENVIRONMENT=GFPREPROD`, `SSS_AGENT_ID=agente0001`, `SSS_SCRIPT_NAME=diag_context_none`, `SSS_OUTPUT_DIR`, `SSS_WORK_DIR`, `SSS_UPLOAD_DIRS_FILE` apontando para `var/agente0001/upload_dirs.env`, `SSS_UPLOAD_DIRS`, `SSS_UPLOAD_<CODE>_DIR`), **sem** `SSS_ENVIRONMENT_CONNECTION`, `PADRAO_VALOR_RUN_CONEXAO_BD` nem `SSS_PARAM_DOCUMENTO_CLIENTE_HML`.
4. **Conferir permissão `0600` e preservação de `SSS_WORK_DIR` pós-término:**
   * Após a conclusão do ticket, confira no servidor do agente:
     `stat -c '%a %U' <RAIZ>/var/agente0001/works/ticket_<id>/sss_context.env` → deve retornar `600` com o dono do agente, permanecendo preservada até `work_dir_retention_days` (365 dias).
5. **Conferir governança de nomes `agente*` e `web*` no boot:**
   * No servidor, teste `python3 scripts/run_web.py --check --config <config_com_name_invalido>` e confirme aborto imediato com mensagem explícita exigindo prefixo `web` (e `agente` para processos de agente).
6. **Limpeza:** desative o script temporário `diag_context_none` em **Gestão de Scripts**.
