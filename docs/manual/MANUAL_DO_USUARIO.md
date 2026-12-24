# Script Scheduling Service (SSS) — Manual do Usuário e Guia Prático de Operação

> **Público-alvo:** Novos integrantes da equipe e operadores do dia a dia.
> **Referência visual:** Todas as figuras citadas neste guia correspondem às **188 telas** e **51 casos** homologados em `docs/homologation/SSS_Homologation_Evidence_2026-12-24.docx` (resumo em `docs/homologation/SSS_HOMOLOGATION_EVIDENCE_2026-12-24.md`), rodada oficial de 24/12/2026 no DEV, com a homologação minuciosa (H1 a H8a) e o módulo Entradas de Scripts (`CT-49`). Cada figura citada aparece logo depois da primeira citação, na tela do SSS e neste arquivo.

---

## Sumário

* **PARTE 1 — Visão Geral e Conceitos Fundamentais**
  1. [O que é o SSS](#1-o-que-é-o-sss)
  2. [Como Acessar (Túnel SSH e Portas)](#2-como-acessar-túnel-ssh-e-portas)
  3. [Perfis de Acesso](#3-perfis-de-acesso)
* **PARTE 2 — Guia Prático Passo a Passo**
  1. [Primeiro Acesso e Sessão](#1-primeiro-acesso-e-sessão)
  2. [Painel Inicial e "O Que Eu Posso Fazer"](#2-painel-inicial-e-o-que-eu-posso-fazer)
  3. [Disparando uma Rotina (Criando Tickets)](#3-disparando-uma-rotina-criando-tickets)
  4. [Acompanhando Execuções e Lendo Logs](#4-acompanhando-execuções-e-lendo-logs)
  5. [Gestão de Arquivos (Upload em Disco, Saídas, Diretórios de Upload e Arquivos de Scripts)](#5-gestão-de-arquivos-upload-em-disco-saídas-diretórios-de-upload-e-arquivos-de-scripts)
  6. [Agendamentos Recorrentes e Agenda](#6-agendamentos-recorrentes-e-agenda)
     * [6.1 Parâmetros Compartilhados](#61-parâmetros-compartilhados-paramscsv-para-todos-os-scripts)
     * [6.2 Agentes por Ambiente](#62-agentes-por-ambiente-quais-agentes-atendem-cada-ambiente)
     * [6.3 Configurações](#63-configurações-parâmetros-do-sistema-sem-editar-arquivos)
     * [6.4 Manual e documentação na tela](#64-manual-e-documentação-na-tela-menu-ajuda)
     * [6.5 Grupos de execução](#65-grupos-de-execução-scripts-em-sequência)
* **PARTE 3 — Guia Técnico para Desenvolvedores de Scripts**
  7. [Contexto em Arquivo (`SSS_CONTEXT_FILE`) e Parâmetros Sigilosos (`SSS_PARAM_*`)](#7-contexto-em-arquivo-sss_context_file-e-parâmetros-sigilosos-sss_param_)
* [Glossário Rápido e Dicas do Dia a Dia](#glossário-rápido-e-dicas-do-dia-a-dia)

---

# PARTE 1: Visão Geral e Conceitos Fundamentais

## 1. O que é o SSS

O **Script Scheduling Service (SSS)** é o portal corporativo da equipe para **executar, agendar e acompanhar rotinas automatizadas (scripts Python e Shell)** nos servidores de forma segura, padronizada e auditável — sem precisar acessar o servidor por terminal para disparar cada processamento.

### Arquitetura simplificada

O sistema funciona em três blocos independentes que se comunicam através do **Banco de Dados Oracle**:

```text
  [ Seu Navegador ]
         │
         ▼  (HTTP local via Túnel SSH)
  ┌─────────────────────┐
  │    Interface Web    │  Recebe pedidos, valida permissões, cria tickets
  │     (web0001)       │  e exibe logs, saídas, agenda e auditoria.
  └──────────┬──────────┘  (Não executa scripts diretamente.)
             │
             ▼
  ┌─────────────────────┐
  │    Banco Oracle     │  Guarda cadastros, fila de tickets, snapshots de respostas
  │  (DEV / PROD)       │  e auditoria (zero LOB: Upload, Saídas, Logs e Scripts em disco).
  └──────────┬──────────┘
             │
             ▼
  ┌─────────────────────┐
  │  Agentes (agente*)  │  Pega o ticket na fila, roda o script isolado e mantém
  │ agente0001, 0002... │  logs e saídas diretamente no disco compartilhado. Os
  │                     │  ambientes de cada agente vêm da tela Agentes por Ambiente.
  └─────────────────────┘
```

### Por que usar o SSS no dia a dia?

* **Execução isolada e vinculada a ambiente:** nenhuma rotina roda "solta". Todo pedido nasce como um **Ticket**, que registra de forma imutável o solicitante, o script, o ambiente alvo e exatamente os parâmetros respondidos naquele momento.
* **Controle de concorrência:** os agentes respeitam um limite máximo de execuções simultâneas e organizam a fila por prioridade e tempo de espera, evitando sobrecarga nos servidores.
* **Rastreabilidade total:** cada execução tem número de ticket, data/hora de início e fim, código de retorno, comando montado (com campos sigilosos mascarados), log completo e registro na trilha de **Auditoria**.
* **Separação clara entre DEV e PROD:** o ambiente de **DEV** exibe sempre uma **faixa amarela no topo** (`AMBIENTE DEV — DADOS E EXECUÇÕES NÃO PRODUTIVOS`) e cabeçalho em tom marrom; o ambiente de **PROD** não exibe a faixa de aviso e usa o cabeçalho padrão.
* **Governança de instâncias (`agente*` e `web*`):** por segurança e rastreabilidade, o SSS valida no boot que toda instância Web comece obrigatoriamente com `web` (ex.: `web0001`, `web0002`) e todo agente executor comece com `agente` (ex.: `agente0001`, `agente_fiscal`). Qualquer desvio interrompe a inicialização imediatamente.

---

## 2. Como Acessar (Túnel SSH e Portas)

Por segurança, o servidor web do SSS no servidor corporativo (`brtlvlty3067sl`, IP `10.129.164.55`) atende apenas localmente (`127.0.0.1`). Para abrir o portal no navegador da sua estação de trabalho, o tráfego passa por um **túnel SSH em duas pernas** usando a máquina bastion (**Clone 7**, IP `10.238.10.109`):

```text
 [ Sua Estação Local ]  ── Perna 2 ──▶  [ Bastion Clone 7 ]  ── Perna 1 ──▶  [ Servidor 3067 ]
   localhost:18000 (DEV)                   10.238.10.109                       10.129.164.55
   localhost:18001 (PROD)                                                      127.0.0.1:18000 (DEV)
                                                                               127.0.0.1:18001 (PROD)
```

### Como funciona cada perna

1. **Perna 1 (Fixa no Bastion — Clone 7 `10.238.10.109`):**
   Mantida continuamente em segundo plano (`nohup`) na Clone 7 pela equipe, encaminhando as portas `18000` e `18001` da Clone 7 para o servidor `10.129.164.55`. No dia a dia, você normalmente não precisa mexer nesta perna (somente se o bastion for reiniciado).
2. **Perna 2 (Na sua Estação Local):**
   Abra um terminal na sua máquina e execute o túnel apontando para a Clone 7:
   ```bash
   ssh -N -L 18000:127.0.0.1:18000 -L 18001:127.0.0.1:18001 <seu_usuario>@10.238.10.109
   ```
   Mantenha essa janela aberta enquanto estiver usando o SSS.

### Endereços no navegador

| Ambiente | Porta Local | URL de Acesso | Identificação Visual |
|---|---|---|---|
| **DEV** (testes e validações) | `18000` | `http://127.0.0.1:18000/` | Faixa amarela **AMBIENTE DEV** no topo e rodapé `Ambiente DEV` |
| **PROD** (operação oficial) | `18001` | `http://127.0.0.1:18001/` | Sem faixa de aviso no topo e rodapé `Ambiente PROD` |

> **Dica:** Ao acessar `http://127.0.0.1:18000/` ou `http://127.0.0.1:18001/`, o SSS redireciona automaticamente para a tela de login (ou para o Painel Inicial, se você já estiver autenticado).

---

## 3. Perfis de Acesso

O que aparece no menu e o que você consegue executar no SSS depende do **Perfil** associado ao seu usuário. As alterações feitas em um perfil valem imediatamente no próximo clique.

| Perfil | Tipo | O que vê no menu | O que pode fazer |
|---|---|---|---|
| **ADMINISTRADOR** | Administrativo | **Operação** (completo, incluindo *Upload*) + **Administração** (Usuários, Perfis, Ambientes, **Agentes por Ambiente**, Scripts, **Arquivos de Scripts**, Parâmetros, **Parâmetros Compartilhados**, Regras de Agendamento, **Diretórios de Upload** e Auditoria) | Acesso irrestrito a todas as 17 funcionalidades, todos os ambientes, escolha de quais agentes atendem cada ambiente, todos os scripts, gestão dos arquivos em `scripts_ambiente/`, consulta e gestão de registros de Parâmetros Compartilhados, cadastro de diretórios de Upload e gestão completa de cadastros, agendamentos e auditoria. |
| **OPERADOR** | Operacional | **Operação:** *Rodar um script*, *Tickets*, *Saídas* (e *Upload*, quando liberado na matriz do perfil) | Dispara rotinas nos ambientes e scripts liberados ao perfil, acompanha e cancela tickets do seu escopo, baixa resultados em *Saídas* e, quando possuir `UPLOAD_ACCESS`, gerencia arquivos em disco no explorador *Upload*. Não vê telas de Administração. |
| **CONSULTA** | Somente leitura | **Operação:** apenas *Tickets* | Visualiza a fila, os detalhes e os logs dos tickets nos ambientes liberados ao perfil. **Não** dispara scripts, **não** cancela, **não** reexecuta e **não** acessa *Saídas* ou *Upload* (tentativas diretas pela URL retornam acesso negado — `403 Forbidden`). |
| **Perfis Restritos** *(customizados)* | Operacional sob medida | Apenas as telas e os botões liberados na matriz do perfil | Limitados a um subconjunto específico de **funcionalidades**, **ambientes** e **scripts** (por exemplo, acesso apenas a `CLONE6`, `CLONE7` e `GFPREPROD`, sem enxergar tickets ou arquivos de `CLONE1` ou `CLONE2`). Qualquer item fora do escopo do perfil não aparece nas listas e retorna **404 (não encontrado)** se acessado diretamente pela URL. |

> **Observação de segurança:** Mesmo quem possui permissão apenas para disparar scripts (*Rodar um script*) consegue acompanhar e cancelar os **próprios tickets**, mas não vê tickets de outros colegas sem a permissão de consulta de tickets.

---

# PARTE 2: Guia Prático Passo a Passo

## 1. Primeiro Acesso e Sessão

### Objetivo
Autenticar-se no portal com segurança, entender as mensagens de proteção da conta e trocar a senha inicial na primeira entrada.

### Caminho no Menu
* **Login:** acesso automático ao abrir `http://127.0.0.1:18000/` (DEV) ou `http://127.0.0.1:18001/` (PROD).
* **Troca de senha:** barra superior direita → botão **`Minha senha`**.
* **Encerrar sessão:** barra superior direita → botão **`Sair`**.

### Passo a Passo com Campos

1. **Entrar no sistema (Figuras 3 e 4):**
   * No campo **`Usuário`**, digite seu login (sem espaços extras).
   * No campo **`Senha`**, digite sua senha.
   * Clique no botão **`Entrar`**.

   ![Tela de login](img/CT-01_1.png)
   *Figura 3 — Tela de login*

   ![Mensagem após senha incorreta](img/CT-01_2.png)
   *Figura 4 — Mensagem após senha incorreta*
2. **Trocar a senha pessoal no primeiro acesso (Figura 5):**
   * Após entrar, clique em **`Minha senha`** no canto superior direito.
   * Preencha:
     * **`Senha atual`** — a senha que você acabou de usar para entrar.
     * **`Nova senha`** — crie uma senha forte seguindo a regra exibida abaixo do campo.
     * **`Confirmação da nova senha`** — repita exatamente a nova senha.
   * Clique em **`Trocar senha`**.

   ![Tela Minha senha com a confirmação divergente](img/CT-01_3.png)
   *Figura 5 — Tela Minha senha com a confirmação divergente*

### O que esperar na tela
* **Mensagem genérica de erro (Figura 4):** se o usuário não existir ou a senha estiver errada, o SSS exibe um alerta genérico (*"Usuário ou senha incorretos"*), sem revelar se o login existe. Após **5 tentativas erradas seguidas**, a conta é bloqueada temporariamente (15 minutos) por segurança — inclusive tentativas com `Senha atual` incorreta na tela `Minha senha`.
* **Confirmação divergente (Figura 5):** se `Nova senha` e `Confirmação da nova senha` não coincidirem, a tela destaca o campo com erro e não altera a senha.
* **Troca bem-sucedida:** a senha é atualizada, sua sessão é renovada automaticamente (outras sessões antigas abertas em outros navegadores são invalidadas) e você volta ao painel com mensagem de sucesso.
* **Expiração de sessão:** por segurança, a sessão expira após **30 minutos sem atividade** (ou no limite máximo de **12 horas**), redirecionando de volta para a tela de login.

---

## 2. Painel Inicial e "O Que Eu Posso Fazer"

### Objetivo
Ter uma visão imediata do movimento recente (últimas 24 horas), da saúde dos servidores (quando disponível no perfil) e consultar rapidamente quais telas, ambientes e scripts estão liberados para o seu usuário.

### Caminho no Menu
* **Painel Inicial:** clique em **`SSS Script Scheduling Service`** no canto superior esquerdo.
* **Resumo de permissões:** barra superior direita → botão **`O que eu posso fazer`**.

### Passo a Passo com Campos
1. **No Painel Inicial (Figuras 6 a 9):**
   * Observe o cartão **`Tickets nas últimas 24 horas`**, que totaliza os pedidos do seu escopo por situação:
     * **`Esperando`** (amarelo) — na fila ou agendado para um horário futuro.
     * **`Rodando`** (roxo) — em execução neste momento no agente.
     * **`Deu certo`** (verde) — concluído com sucesso.
     * **`Deu erro`** (vermelho) — encerrado com erro ou interrupção.
     * **`Cancelado`** (cinza) — cancelado a pedido.
   * Clique em **`Ver tickets`** para abrir a fila completa.
   * Confira o cartão **`Meus últimos tickets`** para abrir rapidamente um pedido recente com um clique.
   * Quando liberado ao perfil, confira também **`Próximos agendamentos`** e **`Saúde dos agentes`** (mostra se cada agente — por exemplo `agente0001` e `agente0002` — está `OK` e há quantos segundos enviou o último sinal de vida).

   ![Painel inicial do admin](img/CT-02_1.png)
   *Figura 6 — Painel inicial do admin*

   ![Painel inicial do op.prod](img/CT-02_2.png)
   *Figura 7 — Painel inicial do op.prod*

   ![Painel inicial do homolog.restrito](img/CT-02_3.png)
   *Figura 8 — Painel inicial do homolog.restrito*

   ![Painel inicial do consulta](img/CT-02_4.png)
   *Figura 9 — Painel inicial do consulta*
2. **Em "O que eu posso fazer" (Figura 10):**
   * Clique no botão **`O que eu posso fazer`** no topo direito.
   * Consulte as três listas exibidas para o seu perfil: **Funcionalidades**, **Ambientes** liberados e quantos **Scripts** você pode rodar (com atalho direto para os cartões de `Rodar um script`).

   ![O que eu posso fazer (homolog.restrito)](img/CT-03_1.png)
   *Figura 10 — O que eu posso fazer (homolog.restrito)*

### O que esperar na tela
* Cada perfil enxerga um painel adaptado ao seu papel: o **Administrador** (Figura 6) vê todos os cartões e menus completos; o **Operador** (Figura 7) e **Perfis Restritos** (Figura 8) veem apenas seus cartões operacionais e os ambientes do seu escopo; o perfil **Consulta** (Figura 9) vê apenas o resumo de tickets de leitura.
* Na tela **`O que eu posso fazer`** (Figura 10), um usuário com perfil restrito vê exatamente os ambientes e rotinas autorizados para ele, facilitando conferir permissões antes de abrir um chamado ao administrador.

---

## 3. Disparando uma Rotina (Criando Tickets)

### Objetivo
Escolher um script homologado, selecionar o ambiente de destino, preencher os parâmetros necessários e confirmar a criação do ticket na fila de execução.

### Caminho no Menu
* **`OPERAÇÃO`** → **`Rodar um script`**

### Passo a Passo com Campos

#### Etapa 1 — Busca e seleção do script em árvore expansível (Figuras 11 e 13)
1. A tela **`Rodar um script`** organiza as rotinas liberadas em uma **árvore expansível de até 3 níveis** (**Grupo** → **Categoria** → **Etapa**), **recolhida por padrão**. Níveis vazios são pulados automaticamente e os subníveis exibem a trilha contextual no cabeçalho (por exemplo, `SCRIPTS (em OPERACIONAL)` e `EXECUCAO_BASE (em OPERACIONAL > SCRIPTS)`).
2. Cada cabeçalho expansível informa a quantidade de rotinas visíveis no ramo e o **resumo compacto das situações simples** no seu escopo RBAC (`Esperando`, `Rodando`, `Deu certo`, `Deu erro`, `Cancelado`, sempre com ícone e texto).
3. Use o campo de busca no topo para filtrar pelo **nome**, **descrição**, **grupo**, **categoria** ou **etapa**, combinando se desejar com o filtro rápido de **`Situação`** (*Todas*, *Deu erro*, *Rodando*, *Esperando*, *Deu certo*, *Cancelado*, *Sem execução*), ou use os botões **`Expandir tudo`** e **`Recolher tudo`**. Com filtro ativo, apenas os ramos correspondentes se abrem; ao limpar a busca ou recarregar a página, o SSS preserva os ramos que você havia expandido manualmente.
4. **Ordem (CR-041):** dentro de cada ramo, os scripts seguem a **Ordem de exibição** do cadastro (**`ADMINISTRAÇÃO`** → **`Gestão de Scripts`**, campo **`Ordem de exibição`**, de 0 a 99999, padrão 100): o menor aparece primeiro, e o empate vai pelo nome. Um ramo sobe para o topo quando contém um script com número menor. Sem ajuste, todos ficam em 100 e a ordem é alfabética. A mesma ordem vale na escolha do script da nova regra de agendamento.
5. Cada cartão dentro da árvore mostra grupo, categoria, etapa, descrição, perguntas, ambientes liberados, última execução e link para o **Histórico** (Figura 12 — onde você pode ver execuções anteriores daquele script antes de rodar novamente).

   ![Histórico do contar_linhas_arquivo](img/CT-04_2.png)
   *Figura 12 — Histórico do contar_linhas_arquivo*
6. Clique no script desejado (ou diretamente no ambiente exibido no cartão).

![Rodar um script (homolog.restrito)](img/CT-04_1.png)
*Figura 11 — Rodar um script (homolog.restrito)*

![Etapa 1: escolha do script nos cartões](img/CT-05_1.png)
*Figura 13 — Etapa 1: escolha do script nos cartões*

#### Etapa 2 — Escolha do ambiente (Figura 14)
1. Se o script estiver liberado em mais de um ambiente para o seu perfil, escolha em qual ambiente ele deve rodar (por exemplo, `GFPREPROD`, `CLONE2`, `CLONE6`, `CLONE7`).
   * *Nota:* se houver apenas **um ambiente** liberado para aquele script, o SSS pula automaticamente esta etapa e vai direto para o questionário (Etapa 3).
2. Ambientes produtivos aparecem sinalizados com o selo vermelho **`Produção`**.

![Etapa 2: escolha do ambiente](img/CT-05_2.png)
*Figura 14 — Etapa 2: escolha do ambiente*

#### Etapa 3 — Questionário, reaproveitamento e confirmação modal (Figuras 15 a 18)
1. **Reaproveitar respostas anteriores (Figura 18):** se você já rodou esse mesmo script nesse ambiente antes, aparece no topo o botão **`Usar as respostas da minha última execução`**. Ao clicar nele, todos os campos são preenchidos automaticamente com os valores da última vez — **exceto campos sigilosos**, que por segurança nunca são reexibidos e precisam ser digitados novamente.

   ![Questionário preenchido com a última execução](img/CT-05_6.png)
   *Figura 18 — Questionário preenchido com a última execução*
2. **Preencher o questionário (Figura 15):** responda aos parâmetros do script seguindo o exemplo de formato exibido abaixo de cada campo (obrigatórios marcados com `*`).

   ![Etapa 3: questionário](img/CT-05_3.png)
   *Figura 15 — Etapa 3: questionário*
3. **Opções adicionais de execução:**
   * **`Prioridade`** — `1` é a mais alta (padrão `2`). Tickets que ficam esperando sobem automaticamente de prioridade com o tempo na fila.
   * **`Agendar para (opcional)`** — deixe em branco para rodar imediatamente assim que houver um agente livre, ou informe data e hora (no horário do servidor de banco) para disparo futuro único.
   * **`Opções avançadas (interpretador)`** — fica recolhido por padrão para manter a tela limpa. Na operação normal deixe em branco (usa o interpretador padrão do script/cadastro); só abra e preencha se precisar forçar um executável específico naquela execução pontual.
4. **Revisar e confirmar (Figura 16):**
   * Clique em **`Criar ticket`**.
   * Abre-se uma janela modal (**`Confirmar disparo`**) mostrando o resumo completo: script, ambiente, respostas preenchidas (com valores sigilosos ocultos) e o comando montado.
   * Se o ambiente for produtivo, a janela exibe o alerta vermelho **`Ambiente de produção`** e o botão principal de confirmação aparece em vermelho para evitar disparos acidentais.
   * **Destino após criar:** em disparos **imediatos** (`Agendar para` em branco), escolha entre **`Criar e ver detalhe`** (abre o ticket com log ao vivo) ou **`Criar e ir para a lista`** (leva à fila geral de tickets). Quando o ticket é **agendado para data/hora futura**, o modal exibe o aviso correspondente e o botão **`Criar e ir para a lista`**, levando sempre à listagem geral.

   ![Confirmação do disparo, com o resumo e o alerta de produção](img/CT-05_4.png)
   *Figura 16 — Confirmação do disparo, com o resumo e o alerta de produção*

### O que esperar na tela
* Ao escolher **`Criar e ver detalhe`** (disparo imediato), o SSS cria o ticket na fila e abre imediatamente a tela de **Detalhe do Ticket** (Figura 17), exibindo o número `#<id>`, o selo **`Esperando`** (ou **`Rodando`** logo em seguida) e o aviso *"Esta página se atualiza sozinha"*.

  ![Ticket criado (detalhe)](img/CT-05_5.png)
  *Figura 17 — Ticket criado (detalhe)*
* Ao escolher **`Criar e ir para a lista`** (ou ao criar um ticket agendado para data/hora futura), o SSS redireciona para a listagem geral **`Tickets`** com a mensagem `Ticket #<id> criado com sucesso.`.
* Caso algum parâmetro esteja fora do formato ou falte um campo obrigatório, nenhum ticket é criado e o formulário destaca no topo e ao lado de cada campo o que precisa ser corrigido, todos de uma vez (Figura 161). O valor sigiloso digitado não volta ao formulário recusado.

  ![Disparo recusado: cada campo com a sua mensagem](img/CT-43_1.png)
  *Figura 161 — Disparo recusado: cada campo com a sua mensagem*
* Parâmetro sigiloso aparece como `****` na confirmação (Figura 162), no detalhe do ticket e no log (Figura 163); o valor nunca vai para a tela nem para a Auditoria. A reexecução reaproveita o valor guardado, também mascarado.

  ![Confirmação do disparo com o parâmetro sigiloso mascarado](img/CT-43_2.png)
  *Figura 162 — Confirmação do disparo com o parâmetro sigiloso mascarado*

  ![Log do ticket com o parâmetro sigiloso mascarado](img/CT-43_3.png)
  *Figura 163 — Log do ticket com o parâmetro sigiloso mascarado*

---

## 4. Acompanhando Execuções e Lendo Logs

### Objetivo
Localizar tickets na fila, acompanhar execuções em tempo real pelo visualizador de log, baixar o arquivo `.log`, cancelar uma execução indesejada ou reexecutar um ticket concluído com as mesmas respostas.

### Caminho no Menu
* **`OPERAÇÃO`** → **`Tickets`**

### Passo a Passo com Campos

#### 4.1 Filtrando a lista de tickets (Figuras 19 a 23)
1. No cartão de **Filtros** no topo da tela **`Tickets`**, combine os critérios desejados:
   * **`Situação`** (múltipla escolha): `Esperando`, `Rodando`, `Deu certo`, `Deu erro`, `Cancelado`.
   * **`Ambiente`**: todos os ambientes do seu perfil ou um específico.
   * **`Script`**: todos ou uma rotina específica.
   * **`Solicitante (login)`**: disponível para perfis com consulta ampla (em perfis restritos ao próprio usuário, esse filtro não aparece e qualquer login alheio na URL é ignorado — Figura 23).

     ![Lista do consulta com o login alheio na URL (ignorado)](img/CT-06_5.png)
     *Figura 23 — Lista do consulta com o login alheio na URL (ignorado)*
   * **`Criado de`** e **`Criado até`**: intervalo de datas.
   * **`Origem`**: `Manual` ou `Agendamento`.
2. Clique em **`Filtrar`** (ou **`Limpar`** para voltar à lista padrão).
3. Para acompanhar a fila sem apertar F5, escolha o intervalo desejado no combo **`Atualizar automaticamente`** (`Não atualizar`, `3`, `5`, `10`, `30`, `60`, `120` ou `180` segundos) no cabeçalho da tabela **`Fila de tickets`** — o selo ao lado indica **`Ligada (X s)`** ou **`Desligada`** (Figura 21), e o botão **`Atualizar agora`** permite recarregar a tabela manualmente a qualquer momento. Tickets agendados para data/hora futura exibem **`Agendado p/ DD/MM HH:MM`** abaixo do selo `Esperando` para diferenciá-los da fila imediata.

   ![Lista de tickets com atualização automática ligada (3 s)](img/CT-06_3.png)
   *Figura 21 — Lista de tickets com atualização automática ligada (3 s)*
4. **Ordenação por coluna no navegador:** clique em qualquer cabeçalho da tabela (`#`, `Script`, `Ambiente`, `Situação`, `Prioridade`, `Solicitante`, `Criado em`, `Início` ou `Duração`) para alternar entre ordem crescente e decrescente (`▲` / `▼`, com valores vazios sempre ao final). Clique em **`Limpar ordenação`** no cabeçalho para voltar à ordem padrão do servidor (`Criado em` decrescente). A ordenação escolhida é mantida após recargas da atualização automática e, quando houver mais de uma página de resultados, um aviso acima da tabela informa que a ordenação atua apenas sobre os itens da página atual.
5. Clique no número `#<id>` de qualquer ticket para abrir o detalhe completo.

![Lista de tickets (admin)](img/CT-06_1.png)
*Figura 19 — Lista de tickets (admin)*

![Filtro pela situação Rodando](img/CT-06_2.png)
*Figura 20 — Filtro pela situação Rodando*

![Lista de tickets do homolog.restrito: só os ambientes do perfil](img/CT-06_4.png)
*Figura 22 — Lista de tickets do homolog.restrito: só os ambientes do perfil*

#### 4.2 Detalhe do ticket, fases e log em tempo real (Figuras 24 e 25)
Na tela **`Ticket #<id>`**, as informações mais importantes para a operação aparecem logo no topo, seguidas pelos dados técnicos:
1. **Explicação e linha do tempo:** mostra o selo da situação, duas frases diretas (**`O que aconteceu`** e **`O que fazer agora`**) e as etapas do pedido (criado, na fila, rodando, finalizado) com data e hora.
2. **Saída (quando o script gera arquivos em `SSS_OUTPUT_DIR`):** aparece logo abaixo das etapas exibindo a contagem e o tamanho total no disco compartilhado, a lista de arquivos individuais com botão **`Baixar`** e o botão **`Baixar tudo (.zip)`** gerado sob demanda em streaming.
3. **Log de execução (streaming):**
   * Enquanto o ticket está **`Rodando`** (Figura 24), novas linhas chegam automaticamente a cada poucos segundos sem recarregar a página.

     ![Detalhe do ticket rodando, com log](img/CT-07_1.png)
     *Figura 24 — Detalhe do ticket rodando, com log*
   * **`Seguir o final`** (marcado por padrão): mantém a rolagem presa na última linha recebida.
   * **`Pausar`** / retomar: congela a atualização momentaneamente para ler um trecho específico com calma.
   * **`Baixar log`**: faz o download imediato em streaming do arquivo `ticket_<id>.log` completo direto do disco compartilhado (`[storage] log_base_dir`), já com os dados sigilosos mascarados como `****`.
   * Os logs são lidos diretamente do disco compartilhado (sem armazenamento ou truncamento no banco de dados). Caso o diretório compartilhado de logs esteja temporariamente inacessível no servidor Web, o quadro exibe um aviso claro sem erro na página.
4. **Respostas, Resumo, Comando executado, Reexecuções e Registro:** abaixo do log ficam a tabela de respostas enviadas (com sigilosos mascarados como `****`), o detalhe técnico (código de retorno, agente, PID, duração), o comando lógico montado com botão **`Copiar`** e o histórico de auditoria.

#### 4.3 Cancelando um ticket (Figuras 26 e 27)
1. Abra o detalhe de um ticket que esteja **`Esperando`** ou **`Rodando`**.
2. No canto superior direito, clique no botão **`Cancelar este pedido`**.
3. Na janela de confirmação (Figura 26), leia o efeito:
   * Se ainda estiver **`Esperando`**: cancela imediatamente antes de começar.
   * Se já estiver **`Rodando`**: envia o pedido ao agente, que interrompe a execução em alguns segundos.

   ![Confirmação de cancelamento](img/CT-08_1.png)
   *Figura 26 — Confirmação de cancelamento*
4. Clique em **`Sim, cancelar`**.

#### 4.4 Rodando novamente com as mesmas respostas — Reexecução (Figuras 28 e 29)
1. Abra o detalhe de um ticket já finalizado (`Deu certo`, `Deu erro` ou `Cancelado`).
2. No canto superior direito, clique em **`Rodar de novo com as mesmas respostas`**.
3. Na janela de confirmação (Figura 28), clique em **`Sim, rodar de novo`**.
   * *Se o script não tiver parâmetros sigilosos nem alterações incompatíveis no cadastro:* um **novo ticket** é criado na hora (Figura 29), preservando intacto o ticket original e registrando o vínculo na seção **`Reexecuções`** (`Ticket original` ↔ `Reexecuções deste ticket`).

     ![Ticket criado por reexecução](img/CT-09_2.png)
     *Figura 29 — Ticket criado por reexecução*
   * *Se houver parâmetro sigiloso:* o SSS abre o formulário já preenchido com as respostas anteriores para você redigitar apenas os campos sigilosos e confirmar.

   ![Confirmação de reexecução](img/CT-09_1.png)
   *Figura 28 — Confirmação de reexecução*

### O que esperar na tela
* Em tickets que terminam com erro (Figura 25), o quadro superior explica em português simples o motivo (por exemplo, código de saída diferente de zero, tempo máximo excedido ou arquivo não encontrado) e orienta o próximo passo, destacando o log logo abaixo.

  ![Detalhe de ticket que deu erro](img/CT-07_2.png)
  *Figura 25 — Detalhe de ticket que deu erro*
* Após pedir o cancelamento (Figura 27), o quadro indica que o cancelamento foi solicitado e, assim que o agente encerra o processo, a situação muda para **`Cancelado`**.

  ![Ticket após o pedido de cancelamento](img/CT-08_2.png)
  *Figura 27 — Ticket após o pedido de cancelamento*
* Usuários do perfil **Consulta** veem todo o detalhe e o log normalmente, mas os botões de cancelamento e reexecução não aparecem na tela.

---

## 5. Gestão de Arquivos (Upload em Disco, Saídas, Diretórios de Upload e Arquivos de Scripts)

O SSS trabalha com **duas áreas operacionais complementares** para arquivos (`Upload` e `Saídas`), além de **duas áreas administrativas** (`Diretórios de Upload` e `Arquivos de Scripts`):

| Tela no Menu | Permissão RBAC | Para que serve | Onde fica armazenado | Quando usar |
|---|---|---|---|---|
| **`OPERAÇÃO → Upload`** | `UPLOAD_ACCESS` | Explorador de arquivos completo em disco (subpastas, breadcrumb, Nova Pasta, envio atômico até 15 GiB / 15.360 MiB, download individual/`.zip` e exclusão). | **100% em disco** no servidor, nos diretórios cadastrados em `tbsss_upload_dirs` (zero BLOB no banco; sem vínculo por script). | Troca operacional contínua de remessas, arquivos grandes (até 15 GiB / 15.360 MiB por padrão) e arquivos compartilhados consumidos pelos scripts via `SSS_UPLOAD_*`. |
| **`OPERAÇÃO → Saídas`** | `DOWNLOAD_OUTPUT` | Navegar e baixar arquivos individuais ou pacotes `.zip` em streaming produzidos na pasta `SSS_OUTPUT_DIR` dos tickets. | **100% em disco compartilhado** (`[storage] output_base_dir`, padrão `var/outputs`; zero BLOB no banco), organizado por `ambiente → script → dia → ticket` com retenção padrão de `730` dias. | Consultar e baixar evidências/relatórios gerados por um ticket específico. |
| **`ADMINISTRAÇÃO → Diretórios de Upload`** | `MANAGE_UPLOAD_DIRS` | Cadastrar, editar e governar os diretórios físicos disponíveis no explorador `Upload` e injetados nos scripts. | Metadados em `tbsss_upload_dirs` (Oracle) apontando para diretórios físicos no servidor (base padrão `var/shared`). | Disponibilizar novos diretórios operacionais e controlar individualmente `ALLOW_UPLOAD`, `ALLOW_DOWNLOAD` e `ALLOW_DELETE`. |
| **`ADMINISTRAÇÃO → Arquivos de Scripts`** | `MANAGE_SCRIPT_FILES` | Explorar, enviar, visualizar texto (até 512 KiB), baixar e restaurar backups (`.bkp/`) dos scripts em `scripts_ambiente/`. | **100% em disco** sob `[storage] script_base_dir` (padrão `scripts_ambiente/`, zero tabelas extras no banco), com upload múltiplo atômico (até 1 GB padrão), proteção contra exclusão de arquivos com script ativo e atalho *"Cadastrar como Script"*. | Publicar novos scripts, atualizar versões preservando histórico em `.bkp/` e restaurar versões anteriores pela Web. |

---

### 5.1 Tela "Upload" — Explorador de Arquivos em Disco (`OPERAÇÃO → Upload`, Figuras 107 a 115)

* **Objetivo:** navegar, organizar subpastas, enviar arquivos grandes de forma atômica, baixar arquivos individuais ou pastas compactadas em `.zip` e excluir itens diretamente no disco do servidor, com controle de acesso em duas camadas e trilha completa de auditoria.
* **Caminho no Menu:** **`OPERAÇÃO`** → **`Upload`**
* **Controle de acesso em duas camadas:**
  1. **Permissão RBAC (`UPLOAD_ACCESS`):** sem ela, o item não aparece no menu e qualquer acesso direto à URL retorna **`403 Forbidden`**.
  2. **Flags do diretório:** cada diretório ativo controla separadamente **`ALLOW_UPLOAD`** (enviar arquivos e criar subpastas), **`ALLOW_DOWNLOAD`** (baixar arquivos e pastas `.zip`) e **`ALLOW_DELETE`** (excluir arquivos e subpastas). Os botões de uma operação não liberada não aparecem, e a rota direta responde **`403`** sem gravar nada; com as três desligadas, o diretório continua navegável (Figura 169), e com só uma ligada aparecem só os botões dela (Figura 170). Diretório **inativo** sai do seletor e responde **`404`** pela URL (Figura 171).

     ![Upload: diretório sem envio, download nem exclusão (só navegação)](img/CT-45_1.png)
     *Figura 169 — Upload: diretório sem envio, download nem exclusão (só navegação)*

     ![Upload: diretório só com envio (sem Baixar nem Excluir)](img/CT-45_2.png)
     *Figura 170 — Upload: diretório só com envio (sem Baixar nem Excluir)*

     ![Upload: diretório inativo responde 404 pela URL](img/CT-45_3.png)
     *Figura 171 — Upload: diretório inativo responde 404 pela URL*
* **Passo a Passo com Campos:**
  1. **Selecionar o diretório ativo:** no topo da tela, escolha no seletor um dos diretórios ativos cadastrados em **`Diretórios de Upload`** (por exemplo, `CARGA_FISCAL`) — a pasta abre automaticamente ao trocar o combo (o botão **`Abrir diretório`** permanece como apoio). Todos os usuários com `UPLOAD_ACCESS` têm acesso aos diretórios ativos, sem filtro por script.
  2. **Navegar por subpastas e Breadcrumb:**
     * A listagem exibe subpastas e arquivos com ícones diferenciados, nome, tamanho formatado (`B`, `KiB`, `MiB`, `GiB`) e data/hora da última modificação.
     * Clique em qualquer **subpasta** para abri-la.
     * Use a barra de **Breadcrumb** clicável no topo (ex.: `Carga Fiscal / 2026 / lote_12`) para saltar direto a qualquer nível anterior, ou clique no botão **`Subir um nível`**.
  3. **Criar subpasta (`Nova Pasta`, quando `ALLOW_UPLOAD = Y`):**
     * No bloco **`Nova pasta`**, informe o nome desejado (sem `/`, `\` ou `..`) e clique em **`Nova Pasta`**. A pasta é criada dentro do nível atual. O limite é de **20 níveis** de subpastas: dentro de uma pasta que já está no nível 20, a criação é recusada com a mensagem do limite (Figura 172).

       ![Upload: Nova Pasta recusada no nível 20 (limite de 20 níveis)](img/CT-45_4.png)
       *Figura 172 — Upload: Nova Pasta recusada no nível 20 (limite de 20 níveis)*
  4. **Enviar arquivo em disco (quando `ALLOW_UPLOAD = Y`):**
   * Selecione o arquivo no campo **`Arquivo`** (streaming direto para disco respeitando `upload_max_size_mb` (tela **Configurações**), padrão **15 GiB / 15.360 MiB**).
     * Marque **`Substituir se já existir`** somente se desejar sobrescrever um arquivo com o mesmo nome.
     * Clique em **`Enviar arquivo`** — o botão muda para **`Enviando…`** (evitando clique duplo) e exibe *"Enviando arquivo para o servidor, não feche esta aba…"*. O SSS grava primeiro em um arquivo temporário oculto `.sss_upload_tmp.<uuid>` no mesmo filesystem (modo explícito `0640`) e promove atomicamente via `os.replace()` apenas ao concluir a transferência, evitando arquivos corrompidos ou parciais.
  5. **Baixar arquivos e pastas (quando `ALLOW_DOWNLOAD = Y`):**
     * Clique em **`Baixar`** na linha de um arquivo para download individual.
     * Clique em **`Baixar ZIP`** na linha de uma subpasta (ou **`Baixar pasta atual (.zip)`** no topo) para gerar o pacote `.zip` em streaming sem ocupar o banco de dados.
  6. **Excluir arquivos ou subpastas (quando `ALLOW_DELETE = Y`):**
     * Clique em **`Excluir`** ao lado do item desejado e confirme na janela modal exibida (o diretório raiz nunca pode ser excluído).
* **O que esperar na tela:**
  * Arquivos enviados aparecem imediatamente na listagem após a conclusão atômica.
  * Tentativas de enviar arquivo com nome já existente **sem** marcar substituição são bloqueadas (`409`), preservando o arquivo original.
  * **Symlinks e proteção contra *path traversal*:** todo `subpath` recusa `..`, `\` e acessos a pastas do sistema operacional ou internas da aplicação SSS (`instance/`, `src/`, `bin/`, `scripts/`, `scripts_ambiente/`, `docs/`, `var/agente*`, `var/web*`, `var/update/`). Symlinks válidos de diretórios e arquivos de negócio são exibidos com o selo **`Link simbólico`** — ao excluí-los pela interface, a confirmação informa explicitamente que apenas o atalho será removido e os dados originais no destino serão preservados. Links quebrados ficam ocultos na listagem (caso tente enviar um arquivo com o mesmo nome sem marcar **`Substituir se já existir`**, o sistema orienta a marcar a opção para removê-lo).
  * **Cadastro independente de scripts:** os diretórios de Upload são cadastrados e gerenciados manualmente em **ADMINISTRAÇÃO → Diretórios de Upload**; incluir, editar, renomear, desativar ou reativar um script não cria, bloqueia nem altera diretórios de Upload automaticamente, e o agente não cria pastas físicas ausentes durante a sincronização (apenas registra aviso no log e omite o diretório ausente de `upload_dirs.env`).
  * Todas as operações ficam registradas na **Auditoria** (`UPLOAD_FILE`, `UPLOAD_MKDIR`, `UPLOAD_DOWNLOAD`, `UPLOAD_DELETE`) com usuário, `CODE` do diretório, `subpath`, nome do arquivo e tamanho.

---

![Upload: visão inicial do File Explorer (CARGA_FISCAL)](img/CT-33_1.png)
*Figura 107 — Upload: visão inicial do File Explorer (CARGA_FISCAL)*

![Upload: navegação em subpasta com Breadcrumb e Subir um nível](img/CT-33_2.png)
*Figura 108 — Upload: navegação em subpasta com Breadcrumb e Subir um nível*

![Upload: arquivo listado na subpasta](img/CT-33_3.png)
*Figura 109 — Upload: arquivo listado na subpasta*

![Upload: proteção contra sobrescrita acidental](img/CT-33_4.png)
*Figura 110 — Upload: proteção contra sobrescrita acidental*

![Upload: confirmação modal antes de substituir arquivo](img/CT-33_5.png)
*Figura 111 — Upload: confirmação modal antes de substituir arquivo*

![Upload: exclusão de link simbólico preservando o alvo](img/CT-33_6.png)
*Figura 112 — Upload: exclusão de link simbólico preservando o alvo*

![Log do ticket lendo SSS_UPLOAD_DIRS e SSS_UPLOAD_CARGA_FISCAL_DIR](img/CT-33_7.png)
*Figura 113 — Log do ticket lendo SSS_UPLOAD_DIRS e SSS_UPLOAD_CARGA_FISCAL_DIR*

![Upload: confirmação modal de exclusão](img/CT-33_8.png)
*Figura 114 — Upload: confirmação modal de exclusão*

![Auditoria dos envios do módulo Upload](img/CT-33_9.png)
*Figura 115 — Auditoria dos envios do módulo Upload*

### 5.1.1 Tela "Entradas de Scripts" — Explorador por Script (`OPERAÇÃO → Entradas de Scripts`, Figuras 183 a 186)

* **Objetivo:** enviar, organizar, baixar ou excluir arquivos diretamente na pasta de entrada exclusiva de cada script (`<input_base_dir>/script_<id>/`, padrão `var/inputs/script_<id>/`), disponibilizada ao script em execução na variável `SSS_SCRIPT_INPUT_DIR` do arquivo `sss_context.env`.
* **Caminho no Menu:** **`OPERAÇÃO`** → **`Entradas de Scripts`** (exige permissão **`SCRIPT_INPUT_ACCESS`**, concedida inicialmente ao perfil `ADMINISTRADOR` e atribuível a outros perfis em **`ADMINISTRAÇÃO`** → **`Gestão de Perfis`**; também acessível pelo botão **`Entradas do script`** no formulário de edição de um script ativo em **`Gestão de Scripts`**).
* **Escopo de acesso:** administradores veem todos os scripts ativos; usuários de outros perfis com `SCRIPT_INPUT_ACCESS` veem apenas os scripts ativos liberados ao seu perfil. Tentar acessar um script inativo ou fora do perfil retorna **404**.
* **Operações disponíveis:**
  1. Selecione o **`Script ativo`** no topo (`#<id> — <nome>`); o sistema exibe a variável `SSS_SCRIPT_INPUT_DIR`, o nome da pasta (`script_<id>`) e o caminho no servidor, criando a pasta automaticamente (`0750`) se ela ainda não existir (Figura 183).

     ![Entradas de Scripts: pasta inicial do script diag_ct49](img/CT-49_1.png)
     *Figura 183 — Entradas de Scripts: pasta inicial do script diag_ct49*
  2. Navegue por subpastas clicando no nome, usando a barra de **Breadcrumb** ou o botão **`Subir um nível`**.
  3. Clique em **`Nova Pasta`** para criar subpastas (até **20 níveis** de profundidade).
  4. Em **`Enviar arquivo`**, escolha o arquivo (respeitando o limite `upload_max_size_mb` exibido na tela), marque **`Substituir se já existir`** somente quando quiser sobrescrever um arquivo existente (com confirmação modal) e clique em **`Enviar arquivo`** (gravação atômica via `.sss_upload_tmp.<uuid>` + `os.replace()`, modo `0640` — Figura 184).

     ![Entradas de Scripts: arquivo listado na subpasta](img/CT-49_2.png)
     *Figura 184 — Entradas de Scripts: arquivo listado na subpasta*
  5. Use **`Baixar`** (arquivo individual), **`Baixar .zip`** / **`Baixar pasta (.zip)`** (compactação em streaming) ou **`Excluir`** (com confirmação modal, Figura 186; a pasta raiz `script_<id>` nunca pode ser excluída).

     ![Entradas de Scripts: confirmação modal de exclusão](img/CT-49_4.png)
     *Figura 186 — Entradas de Scripts: confirmação modal de exclusão*
* **Consumo na execução:** antes do disparo, o agente garante a pasta exclusiva do script e exporta `SSS_SCRIPT_INPUT_DIR` no `sss_context.env`, permitindo ao script ler diretamente os insumos enviados pela tela (Figura 185).

  ![Log do ticket lendo SSS_SCRIPT_INPUT_DIR e entrada_agente.txt](img/CT-49_3.png)
  *Figura 185 — Log do ticket lendo SSS_SCRIPT_INPUT_DIR e entrada_agente.txt*
* **Segurança e Auditoria:** symlinks são bloqueados na navegação, leitura, envio e compactação; todas as ações ficam registradas na **Auditoria** (`SCRIPT_INPUT_UPLOAD`, `SCRIPT_INPUT_MKDIR`, `SCRIPT_INPUT_DOWNLOAD` e `SCRIPT_INPUT_DELETE`, na entidade `Scripts`).

### 5.2 Tela "Saídas" — Baixando relatórios e pacotes ZIP (Figuras 88 a 90)

* **Objetivo:** localizar e baixar os arquivos gravados pelos scripts em `SSS_OUTPUT_DIR`, navegando diretamente no disco compartilhado (`[storage] output_base_dir`) por ambiente, script, data e ticket (retenção padrão de **730 dias / 2 anos**).
* **Caminho no Menu:** **`OPERAÇÃO`** → **`Saídas`**
* **Passo a Passo com Campos:**
  1. Selecione o **`Ambiente`** na lista (Figura 88 — apenas ambientes autorizados ao perfil; mostra quantas saídas existem e a data da última). Caso o diretório base de saídas esteja temporariamente indisponível no servidor Web, a tela exibe um aviso claro sem erro 500.

     ![Saídas: ambientes](img/CT-28_1.png)
     *Figura 88 — Saídas: ambientes*
  2. Selecione o **`Script`** (pastas históricas de scripts renomeados ou removidos exibem o próprio `<slug>` da pasta como fallback, mantendo a navegação sem erro).
  3. Selecione o **`Dia`** da execução.
  4. Na lista de **`Tickets`** do dia (Figura 89), para cada ticket com arquivos gravados você tem duas ações:
     * **`Baixar zip`** — gera e transfere o `.zip` completo da saída do ticket **em streaming** direto do disco (sem arquivo temporário no banco ou RAM excessiva).
     * **`Ver arquivos`** (ou clique no `#<id>`) — abre a listagem dos arquivos regulares e subpastas existentes em disco dentro da pasta do ticket (Figura 90), permitindo baixar um arquivo individual específico direto do disco via botão **`Baixar`**.

     ![Saídas: tickets do dia](img/CT-28_2.png)
     *Figura 89 — Saídas: tickets do dia*

       ![Saídas: arquivos em disco](img/CT-28_3.png)
       *Figura 90 — Saídas: arquivos em disco*
* **O que esperar na tela:**
  * A barra de navegação (trilha no topo: `Saídas / AMBIENTE / script / DD/MM/AAAA`) permite voltar rapidamente a qualquer nível.
  * Todos os downloads de saída (`.zip` ou arquivo individual) ficam registrados na **Auditoria** (`OUTPUT_DOWNLOAD`: quem baixou, qual ticket e quando).

---

### 5.3 Cadastro Administrativo — "Diretórios de Upload" (`ADMINISTRAÇÃO → Diretórios de Upload`, Figuras 92 a 96)

* **Objetivo:** cadastrar e gerenciar os diretórios físicos disponibilizados para a tela `OPERAÇÃO → Upload` e injetados automaticamente no contexto de execução dos scripts (`SSS_UPLOAD_*`).
* **Caminho no Menu:** **`ADMINISTRAÇÃO`** → **`Diretórios de Upload`** (exige permissão **`MANAGE_UPLOAD_DIRS`**, concedida por padrão ao perfil `ADMINISTRADOR`).
* **Passo a Passo com Campos:**
  1. Clique em **`Novo diretório`** (ou **`Editar`** em um registro existente).
  2. Preencha:
     * **`Código (CODE)`**: identificador único em maiúsculas no padrão POSIX `^[A-Z][A-Z0-9_]{1,499}$` (até 500 caracteres, ex.: `CARGA_FISCAL` ou `TABELAS_NGIN`). Este código define o nome da variável entregue aos scripts (`SSS_UPLOAD_<CODE>_DIR`).
     * **`Nome de exibição`**: rótulo amigável mostrado no seletor do Explorer (até 80 caracteres).
     * **`Caminho físico (PATH)`**: caminho absoluto no servidor (ex.: `/portaloptrib/dados/carga_fiscal`) ou caminho relativo (ex.: `carga_fiscal`), que será resolvido automaticamente contra `[storage] shared_base_dir` configurado em `instance/common.ini` (padrão `var/shared`).
     * **`Permitir upload (ALLOW_UPLOAD)`**: habilita envio de arquivos e criação de subpastas (`Nova Pasta`).
     * **`Permitir download (ALLOW_DOWNLOAD)`**: habilita download individual e compactado `.zip`.
     * **`Permitir exclusão (ALLOW_DELETE)`**: habilita exclusão de arquivos e subpastas (desmarcado por padrão).
     * **`Ativo`**: apenas diretórios ativos aparecem no Explorer e são validados/injetados pelos agentes.
  3. Clique em **`Incluir diretório`** (ou **`Salvar alterações`**).
* **O que esperar na tela:**
  * **Validação física e confirmação de criação ao salvar:** o SSS verifica imediatamente se o diretório já existe fisicamente no servidor (`os.path.isdir`, aceitando symlinks de negócio válidos) e bloqueia caminhos restritos do SO ou internos do SSS (`/etc`, `instance/`, `src/`, etc.).
  * **Se o diretório ainda não existir no servidor** (e o usuário de SO tiver permissão de escrita na pasta pai): o sistema **não cria a pasta nem salva ainda** — exibe um quadro de aviso amarelo detalhando exatamente o caminho que será criado (`0750`), as operações habilitadas e a variável `SSS_UPLOAD_<CODE>_DIR` que será injetada nos scripts, com o botão **`Confirmar, criar diretório e salvar`**. Somente após essa confirmação a pasta física é criada e o cadastro é gravado.
  * Para liberar o acesso operacional a outros perfis (como `OPERADOR`), abra **`ADMINISTRAÇÃO`** → **`Gestão de Perfis`** → **`Permissões`** e marque **`Upload de Arquivos (UPLOAD_ACCESS)`**.

---

![Diretórios de Upload: lista inicial](img/CT-29_1.png)
*Figura 92 — Diretórios de Upload: lista inicial*

![Diretórios de Upload: validação de campos e existência física](img/CT-29_2.png)
*Figura 93 — Diretórios de Upload: validação de campos e existência física*

![Diretórios de Upload: confirmação de criação física no servidor](img/CT-29_3.png)
*Figura 94 — Diretórios de Upload: confirmação de criação física no servidor*

![Diretórios de Upload: CARGA_FISCAL cadastrado](img/CT-29_4.png)
*Figura 95 — Diretórios de Upload: CARGA_FISCAL cadastrado*

![Diretórios de Upload: edição e quadro Registro](img/CT-29_5.png)
*Figura 96 — Diretórios de Upload: edição e quadro Registro*

### 5.4 Gestão de Arquivos de Scripts (`ADMINISTRAÇÃO → Arquivos de Scripts`, Figuras 116 a 126)

* **Objetivo:** gerenciar, enviar, visualizar em somente leitura, baixar e restaurar versões anteriores (`.bkp/`) dos scripts em `scripts_ambiente/` diretamente pela interface web, com proteção contra exclusão de arquivos em uso e integração direta com o cadastro de scripts.
* **Caminho no Menu:** **`ADMINISTRAÇÃO`** → **`Arquivos de Scripts`** (também acessível pelo botão **`Arquivos de Scripts`** no topo de **`Gestão de Scripts`** e pelo botão **`Procurar / Enviar arquivo`** ao lado do campo **`Arquivo do script (path_file)`**; exige permissão **`MANAGE_SCRIPT_FILES`**, atribuída por padrão ao perfil `ADMINISTRADOR` — usuários sem ela recebem **`403 Forbidden`**).
* **Armazenamento e Regras em Disco:** opera **100% em disco** sob `[storage] script_base_dir` (padrão `scripts_ambiente/`, zero tabelas extras no Oracle), aceitando subpastas, links simbólicos válidos e qualquer extensão de arquivo (respeitando o teto `script_upload_max_size_mb` (tela **Configurações**), padrão **1024 MiB / 1 GB**; arquivos temporários `.sss_upload_tmp.*` e a pasta `.bkp` ficam ocultos da listagem principal).
* **Passo a Passo com Campos:**
  1. **Navegar e criar subpastas (`Nova Pasta`):** clique nas subpastas ou use o **Breadcrumb** e **`Subir um nível`**; clique em **`Nova Pasta`** para criar um novo diretório com permissão `0750` (até **20 níveis** de subpastas, como no `Upload`).
  2. **Enviar um ou mais arquivos (upload múltiplo atômico — Decisão 2A):**
     * Selecione um ou vários arquivos e clique em **`Enviar arquivo(s)`**.
     * **Tudo-ou-nada no lote:** se qualquer arquivo do lote já existir no destino sem confirmação de sobrescrita, todo o envio é recusado **sem gravar nenhum outro arquivo do mesmo lote**.
     * Arquivos novos são gravados atomicamente (`.sss_upload_tmp.<uuid>` com `O_EXCL | O_NOFOLLOW` + `os.replace()`) garantindo permissão mínima `0750` (preservando permissões superiores já existentes em caso de sobrescrita).
  3. **Filtrar e visualizar conteúdo:** use o campo de busca instantânea por nome ou marque **"Mostrar apenas não cadastrados"**; clique em **`Visualizar`** para abrir o conteúdo em modal somente leitura (arquivos de texto até **512 KiB**, Figura 173; acima disso o botão não aparece, e arquivo binário mostra "Arquivo binário não pode ser visualizado; use Baixar.", Figura 174: nos dois casos, use **`Baixar`**).

     ![Arquivos de Scripts: arquivo de 512 KiB no visualizador](img/CT-45_5.png)
     *Figura 173 — Arquivos de Scripts: arquivo de 512 KiB no visualizador*

     ![Arquivos de Scripts: arquivo binário recusado no visualizador](img/CT-45_6.png)
     *Figura 174 — Arquivos de Scripts: arquivo binário recusado no visualizador*
  4. **Sobrescrita com backup automático (`.bkp/`) e restauração:**
     * Ao confirmar a sobrescrita na modal, a versão anterior é movida automaticamente para `<diretório>/.bkp/<arquivo>.AAAAMMDD_HHMMSS`.
     * Arquivos com histórico exibem o botão **`Versões (N)`**, permitindo listar os backups em `.bkp/`, baixar uma versão antiga ou clicar em **`Restaurar`** (a versão vigente também é preservada em `.bkp/` antes da restauração).
  5. **Cadastrar diretamente como Script:** itens sem cadastro exibem o selo **`Não cadastrado`** e o botão **`Cadastrar como Script`**, que abre **`Gestão de Scripts → Novo script`** já preenchendo o `path_file` relativo e sugerindo o interpretador (`python3` para `.py`, `bash` para `.sh`), restando informar **`Nome`**, **`Grupo`**, **`Categoria`** e **`Etapa`** (os três últimos são obrigatórios, com até **50 caracteres** cada, e definem a posição da rotina na árvore de `Rodar um script`). Ao salvar, o SSS gera o **Código do script (`id`)** — visível na lista de **Gestão de Scripts** e no cabeçalho/topo da edição — e cria automaticamente o diretório de entrada exclusivo `<input_base_dir>/script_<id>/` (`0750`, padrão `var/inputs/script_<id>/`), de forma independente dos **Diretórios de Upload** (`tbsss_upload_dirs`).
  6. **Baixar arquivos e pastas:** clique em **`Baixar`** na linha de um arquivo ou em **`Baixar pasta atual (.zip)`** (ou `.zip` da subpasta) para download em streaming.
  7. **Proteções de exclusão, links simbólicos e reativação:**
     * Arquivos ou pastas referenciados por algum script **`Ativo`** exibem o selo **`Ativo`** e têm a exclusão **bloqueada** (a interface indica os nomes dos scripts ativos vinculados). Se referenciados apenas por script **`Inativo`**, a modal de exclusão exibe aviso explícito antes de confirmar.
     * **Decisão 1A:** tentar reativar um script em **`Gestão de Scripts`** cujo arquivo não existe mais em `scripts_ambiente/` é **bloqueado** até que o arquivo seja restaurado ou o `path_file` seja atualizado.
     * **Decisão 3A:** links simbólicos exibem o selo **`Link simbólico`**, têm a sobrescrita por upload recusada mesmo com confirmação e, ao serem excluídos, removem apenas o atalho via `os.unlink()`, preservando o destino real.
* **O que esperar na tela:**
  * Todas as operações ficam registradas na **Auditoria** sob a entidade **`Arquivos de Scripts`** (`SCRIPT_FILE_MKDIR`, `SCRIPT_FILE_UPLOAD`, `SCRIPT_FILE_DOWNLOAD`, `SCRIPT_FILE_RESTORE`, `SCRIPT_FILE_DELETE`), contendo caminho relativo, tamanho, hash SHA-256 e referência ao backup `.bkp/` gerado.

---

![Arquivos de Scripts: visão inicial (raiz scripts_ambiente)](img/CT-34_1.png)
*Figura 116 — Arquivos de Scripts: visão inicial (raiz scripts_ambiente)*

![Arquivos de Scripts: após upload múltiplo na subpasta](img/CT-34_2.png)
*Figura 117 — Arquivos de Scripts: após upload múltiplo na subpasta*

![Arquivos de Scripts: modal de visualização somente texto](img/CT-34_3.png)
*Figura 118 — Arquivos de Scripts: modal de visualização somente texto*

![Arquivos de Scripts: confirmação modal de backup .bkp/](img/CT-34_4.png)
*Figura 119 — Arquivos de Scripts: confirmação modal de backup .bkp/*

![Arquivos de Scripts: modal de versões (.bkp/) com histórico](img/CT-34_5.png)
*Figura 120 — Arquivos de Scripts: modal de versões (.bkp/) com histórico*

![Gestão de Scripts: pré-preenchido via Cadastrar como Script](img/CT-34_6.png)
*Figura 121 — Gestão de Scripts: pré-preenchido via Cadastrar como Script*

![Arquivos de Scripts: vínculo ativo e botão Excluir bloqueado](img/CT-34_7.png)
*Figura 122 — Arquivos de Scripts: vínculo ativo e botão Excluir bloqueado*

![Arquivos de Scripts: modal de exclusão com aviso de script inativo](img/CT-34_8.png)
*Figura 123 — Arquivos de Scripts: modal de exclusão com aviso de script inativo*

![Gestão de Scripts: bloqueio de reativação com arquivo ausente (Decisão 1A)](img/CT-34_9.png)
*Figura 124 — Gestão de Scripts: bloqueio de reativação com arquivo ausente (Decisão 1A)*

![Arquivos de Scripts: confirmação modal de backup .bkp/](img/CT-34_10.png)
*Figura 125 — Arquivos de Scripts: confirmação modal de backup .bkp/*

![Auditoria das operações em Arquivos de Scripts (SHA-256 e .bkp/)](img/CT-34_11.png)
*Figura 126 — Auditoria das operações em Arquivos de Scripts (SHA-256 e .bkp/)*

## 6. Agendamentos Recorrentes e Agenda

### Objetivo
Criar regras automáticas para que um script rode sozinho em datas e horários definidos (uma vez, diariamente, em dias da semana, em um dia do mês ou por expressão CRON) e visualizar o calendário consolidado das próximas execuções.

### Caminho no Menu
* **Criar, editar, pausar ou reativar regras:** **`ADMINISTRAÇÃO`** → **`Regras de Agendamento`**
* **Visualizar próximas execuções (calendário de 7 dias):** **`OPERAÇÃO`** → **`Agenda`**

### Passo a Passo com Campos

#### 6.1 Criando ou editando uma regra automática (Figuras 56 a 60)
1. Em **`Regras de Agendamento`** (Figura 59), clique em **`Nova regra`** (ou **`Editar`** em uma regra existente).

   ![Lista de regras de agendamento](img/CT-17_4.png)
   *Figura 59 — Lista de regras de agendamento*
2. **Etapa 1 — Escolha o script (Figura 56):** busque e clique no script que a regra vai rodar.

   ![Nova regra: escolha do script](img/CT-17_1.png)
   *Figura 56 — Nova regra: escolha do script*
3. **Etapa 2 — Escolha o ambiente (Figura 57):** selecione o ambiente de execução (se houver só um liberado, a tela avança direto).

   ![Nova regra: escolha do ambiente](img/CT-17_2.png)
   *Figura 57 — Nova regra: escolha do ambiente*
4. **Etapa 3 — Defina a recorrência e os parâmetros (Figura 58):**
   * **`Nome da regra`**: identificador descritivo da rotina (até 60 caracteres).
   * **`Tipo de recorrência`**: escolha entre:
     * **Execução única** (`ONCE`) — informe **`Data e hora da execução`**.
     * **Diária** (`DAILY`) — informe **`Horário`** (`HH:MM`, horário do banco) e, opcionalmente, **`Início`** e **`Fim`**.
     * **Semanal** (`WEEKLY`) — marque os **`Dias da semana`** desejados e informe **`Horário`**.
     * **Mensal** (`MONTHLY`) — informe **`Dia do mês`** (1 a 31; se o mês não tiver o dia, executa no último dia do mês) e **`Horário`**.
     * **Expressão CRON** (`CRON`) — informe os 5 campos (`minuto hora dia_mês mês dia_semana`, ex.: `*/15 8-18 * * 1-5` para rodar a cada 15 min das 8h às 18h, de segunda a sexta; clique em **`Sintaxe suportada`** para ajuda rápida).
   * **`Prioridade`**: prioridade dos tickets gerados pela regra (`1` é a mais alta).
   * **Prévia automática (`Próximas execuções`):** conforme você preenche a recorrência, o quadro calcula e lista automaticamente as próximas datas/horários previstos em texto legível, permitindo conferir antes de salvar (Figura 58).
   * **Cartão `Parâmetros`:** preencha as respostas fixas do questionário que serão usadas em cada execução automática.

   ![Edição de regra com prévia](img/CT-17_3.png)
   *Figura 58 — Edição de regra com prévia*
5. Clique em **`Incluir regra`** (ou **`Salvar alterações`** na edição).
6. **Pausar ou retomar uma regra (Figura 60):** na lista de regras, clique em **`Pausar`** (abre janela de confirmação antes de pausar) ou **`Ativar`** quando quiser reativá-la.

   ![Confirmação de pausa](img/CT-17_5.png)
   *Figura 60 — Confirmação de pausa*

> **Importante:** Uma regra de agendamento executa sempre com as **permissões do responsável atual**. Se outro usuário editar e salvar a regra, a tela exibe um aviso claro de que ela passará a usar as permissões de quem salvou.

#### 6.2 Consultando a Agenda dos próximos 7 dias (Figuras 61 e 62)
1. No menu **`OPERAÇÃO`**, clique em **`Agenda`**.
2. Filtre por **`Ambiente`** ou **`Script`**, se necessário.
3. A tela exibe todas as execuções previstas para os **próximos 7 dias**, organizadas cronologicamente com data/hora, regra, script e ambiente (Figura 61).

   ![Agenda dos próximos 7 dias](img/CT-18_1.png)
   *Figura 61 — Agenda dos próximos 7 dias*
4. Quando o horário programado chega, o agente gera automaticamente um ticket na fila — identificável na tela **`Tickets`** pelo selo **`agend.`** (Figura 62) e pela origem `Agendamento #<id>` no detalhe.

   ![Ticket criado pela regra de agendamento (selo agend.)](img/CT-18_2.png)
   *Figura 62 — Ticket criado pela regra de agendamento (selo agend.)*

### O que esperar na tela
* Na criação/edição (Figura 58), qualquer erro de horário, data de fim anterior ao início ou sintaxe CRON inválida aparece imediatamente no quadro **`Próximas execuções`** e ao salvar; a regra recusada não é gravada (Figura 165).

  ![Regra recusada: fim antes do início](img/CT-44_1.png)
  *Figura 165 — Regra recusada: fim antes do início*
* Na regra **Mensal** num dia que o mês não tem (por exemplo, dia 31), a prévia já mostra a execução no último dia de fevereiro e de abril (Figura 166).

  ![Prévia da regra mensal no dia 31: fevereiro e abril no último dia](img/CT-44_2.png)
  *Figura 166 — Prévia da regra mensal no dia 31: fevereiro e abril no último dia*
* A lista de regras mostra o tipo em texto legível e a **próxima execução** de cada regra (Figura 167). Pausa e retomada ficam na trilha da regra (Figura 168); ao retomar, a próxima execução é recalculada.

  ![Lista com uma regra de cada tipo e a próxima execução](img/CT-44_3.png)
  *Figura 167 — Lista com uma regra de cada tipo e a próxima execução*

  ![Trilha da regra: inclusão, pausa e retomada](img/CT-44_4.png)
  *Figura 168 — Trilha da regra: inclusão, pausa e retomada*
* Regras pausadas (Figura 60) deixam de gerar novos tickets, mas permanecem visíveis no histórico e podem ser reativadas a qualquer momento sem perder o questionário preenchido.
* Na **`Agenda`** (Figura 61), regras pausadas não aparecem como execuções futuras, dando uma visão fiel do que realmente vai rodar nos próximos 7 dias.

### 6.1 Parâmetros Compartilhados (`params.csv` para todos os scripts)

**Objetivo:** cadastrar registros entregues aos scripts de todo ticket no arquivo apontado por `SSS_PARAMS_CSV`. Não confundir com a tela **`Parâmetros`**, que define as perguntas respondidas em cada disparo.
**Caminho no menu:** `ADMINISTRAÇÃO` → `Parâmetros Compartilhados` (consulta com `VIEW_PARAM_RECORDS`; incluir, editar, ativar, desativar e excluir com `MANAGE_PARAM_RECORDS`).

1. A lista mostra os registros por grupo e ordem, com filtro por **`Grupo`**, **`Situação`** e **`Busca nos valores`**. Um perfil só com `VIEW_PARAM_RECORDS` vê a lista sem as ações de escrita (Figura 127).

   ![Parâmetros Compartilhados: perfil somente leitura com VIEW_PARAM_RECORDS](img/CT-35_1.png)
   *Figura 127 — Parâmetros Compartilhados: perfil somente leitura com VIEW_PARAM_RECORDS*
2. Clique em **`Novo parâmetro`** e informe **`Código do grupo`**, **`Ordem de classificação`**, **`Situação`**, **`Descrição`** (opcional) e os valores posicionais `val_01` a `val_10`, até 500 caracteres cada (Figura 128). O cadastro recusa `|`, quebras de linha e caracteres de controle, sem truncar.

   ![Parâmetros Compartilhados: inclusão do registro temporário](img/CT-35_2.png)
   *Figura 128 — Parâmetros Compartilhados: inclusão do registro temporário*
3. Edite, desative, reative ou exclua pela lista (Figura 129). Desativados saem do `params.csv` na próxima sincronização e voltam ao reativar. Toda ação é auditada; a reativação registra `ACTIVATE` e a exclusão `DELETE`.

   ![Parâmetros Compartilhados: registro gerenciado pelo administrador](img/CT-35_3.png)
   *Figura 129 — Parâmetros Compartilhados: registro gerenciado pelo administrador*
4. O agente lê os registros ativos na subida e a cada `params_sync_interval_seconds` (tela **Configurações**, padrão 30 s) e grava `var/<agente>/params.csv` (UTF-8, `0600`, delimitado por `|`). O caminho chega ao script em `SSS_PARAMS_CSV`, no `sss_context.env` do ticket (Figura 130). A leitura no script está na seção 7.

   ![Ticket com SSS_PARAMS_CSV no sss_context.env](img/CT-35_4.png)
   *Figura 130 — Ticket com SSS_PARAMS_CSV no sss_context.env*

### 6.2 Agentes por Ambiente (quais agentes atendem cada ambiente)

**Objetivo:** definir, por ambiente, quais agentes o atendem. O vínculo fica no banco (`tbsss_agent_envs`) e o agente o relê a cada ciclo, sem reiniciar.
**Caminho no menu:** `ADMINISTRAÇÃO` → `Agentes por Ambiente` (requer `MANAGE_AGENT_ENVS`, só do `ADMINISTRADOR`; sem ela o item não aparece e a URL responde `403`).

1. A lista mostra cada ambiente com os agentes vinculados e a situação de cada agente (ativo, parado ou nunca subiu), e indica agentes que subiram sem ambiente (Figura 131).

   ![Agentes por Ambiente: lista por ambiente](img/CT-36_1.png)
   *Figura 131 — Agentes por Ambiente: lista por ambiente*
2. Clique no ambiente: o formulário traz os agentes vinculados marcados e o campo **`Incluir agentes`**, com sugestões dos agentes conhecidos (Figura 132). Códigos fora do padrão `agente*` são recusados no campo (Figura 133).

   ![Agentes do ambiente CLONE6: formulário](img/CT-36_2.png)
   *Figura 132 — Agentes do ambiente CLONE6: formulário*

   ![Código de agente inválido recusado](img/CT-36_3.png)
   *Figura 133 — Código de agente inválido recusado*
3. Salve. Sem mudança, a tela só avisa **`Nenhuma alteração: a lista de agentes do ambiente já era esta.`** Com mudança, em até um ciclo do agente (cerca de 10 s) o painel **`Agentes`** mostra o ambiente na lista do agente, sem reinício (Figura 134), e a Auditoria registra **Agentes do ambiente** (`AGENT_ENVS_UPDATE`) com a lista antes e depois (Figura 135).

   ![Painel Agentes: agente0001 com CLONE6 publicado sem reiniciar](img/CT-36_4.png)
   *Figura 134 — Painel Agentes: agente0001 com CLONE6 publicado sem reiniciar*

   ![Auditoria: Agentes do ambiente](img/CT-36_5.png)
   *Figura 135 — Auditoria: Agentes do ambiente*
4. Retirar um ambiente de um agente impede novos tickets daquele ambiente nesse agente; o que já está rodando termina normalmente. A antiga chave `[agent] environments` do `config.ini` é recusada na subida: os ambientes vêm só desta tela.
5. **Ambiente sem agente:** um ambiente ativo sem nenhum agente aparece com **`Nenhum agente: o ambiente não roda scripts`** (Figura 180). Os tickets dele ficam **`Esperando`**, e o painel **`Agentes`** mostra o quadro **`Fila sem atendente`** (Figura 181). Ao vincular um agente, o ticket roda sem reiniciar o agente (Figura 182).

   ![Agentes por Ambiente: ambiente sem agente](img/CT-47_1.png)
   *Figura 180 — Agentes por Ambiente: ambiente sem agente*

   ![Painel de agentes: fila sem atendente](img/CT-47_2.png)
   *Figura 181 — Painel de agentes: fila sem atendente*

   ![Ticket do HOMOLOG_C47 concluído depois do vínculo](img/CT-47_3.png)
   *Figura 182 — Ticket do HOMOLOG_C47 concluído depois do vínculo*

### 6.3 Configurações (parâmetros do sistema sem editar arquivos)

**Objetivo:** ajustar os parâmetros de funcionamento do SSS (limites de envio, retenções, sessão e login, nível de log, execuções simultâneas de cada agente, variáveis repassadas aos scripts e outros) sem editar o `config.ini` nem reiniciar os processos. Os valores ficam no banco (`tbsss_settings`); as pastas e a conexão com o banco continuam nos arquivos do servidor.
**Caminho no menu:** `ADMINISTRAÇÃO` → `Configurações` (requer `MANAGE_SETTINGS`, só do `ADMINISTRADOR`; sem ela o item não aparece e a URL responde `403`).

1. A tela mostra **todos** os parâmetros configuráveis, num quadro **Global (todos os processos)** e num quadro por agente e por nó web. Cada linha traz o nome, a descrição, o **Padrão do sistema**, o valor **Em vigor**, a **Situação**, a **Faixa aceita** e **Vale a partir de**. Um parâmetro sem cadastro aparece como **`Não configurado: segue o padrão do sistema (<valor>)`** (Figura 140). Para um agente que ainda não subiu, informe o código em **Outro agente ou nó web**.

   ![Configurações: parâmetros com o padrão do sistema](img/CT-39_1.png)
   *Figura 140 — Configurações: parâmetros com o padrão do sistema*
2. Clique em **`Editar`**: o formulário mostra o padrão e a faixa ao lado do campo. Um valor fora da faixa é recusado no campo, com o motivo (por exemplo, **`O mínimo é 1 (recebido: 0).`**), e nada é gravado (Figura 141). Salvar o mesmo valor só avisa **`Nenhuma alteração: o valor já era este.`**

   ![Configurações: valor fora da faixa recusado](img/CT-39_2.png)
   *Figura 141 — Configurações: valor fora da faixa recusado*
3. Ao salvar, a linha passa a **`Configurado`**, com quem alterou e quando. O novo valor vale sem reiniciar: o servidor web relê a cada 30 segundos e o agente a cada ciclo. Por exemplo, o limite de envio mostrado na tela **Upload** muda em até 30 segundos (Figura 142).

   ![Upload: limite de 7 MiB lido da configuração, sem reiniciar](img/CT-39_3.png)
   *Figura 142 — Upload: limite de 7 MiB lido da configuração, sem reiniciar*
4. **`Voltar ao padrão`** apaga o valor cadastrado, e o parâmetro volta a seguir o padrão do sistema. O botão só aparece quando o parâmetro está configurado.
5. Toda gravação e toda volta ao padrão aparecem na **Auditoria** como **Configurações** (`SETTINGS_UPDATE`), com o valor antes e depois, por exemplo `GLOBAL upload_max_size_mb: padrao (15360) -> 7` (Figura 143). Valores recusados e gravações sem mudança não geram linha. Quem não tem `MANAGE_SETTINGS` recebe **`403`** pela URL (Figura 144).

   ![Auditoria: Configurações (SETTINGS_UPDATE)](img/CT-39_4.png)
   *Figura 143 — Auditoria: Configurações (SETTINGS_UPDATE)*

   ![Configurações: 403 para o op.prod](img/CT-39_5.png)
   *Figura 144 — Configurações: 403 para o op.prod*
6. O quadro **Arquivos (só leitura)** mostra as pastas (`[storage]`), a conexão com o banco (sem a senha) e a pasta base publicada por cada agente: esses valores mudam só nos arquivos do servidor.

### 6.4 Manual e documentação na tela (menu Ajuda)

**Objetivo:** ler este manual, e, para quem administra o sistema, a documentação técnica (`README.md` e `AGENTS.md`), direto na tela, sempre na versão que está no servidor.
**Caminho no menu:** `AJUDA` → `Manual do usuário` (todo usuário autenticado) e `AJUDA` → `Documentação técnica` (requer `VIEW_TECH_DOCS`, só do `ADMINISTRADOR`; sem ela o item não aparece e a URL responde `403`).

1. A página mostra o título do documento e a **Última alteração do arquivo**. À esquerda fica o **Sumário**, com os títulos principais (Figura 145); clique num título para ir à seção (Figura 147). Em telas estreitas, o sumário fica acima do texto.

   ![Manual do usuário na tela, com o sumário](img/CT-40_1.png)
   *Figura 145 — Manual do usuário na tela, com o sumário*

   ![Manual: seção aberta pelo sumário](img/CT-40_3.png)
   *Figura 147 — Manual: seção aberta pelo sumário*
2. Tabelas largas e blocos de código rolam dentro do próprio quadro, sem empurrar a página.
3. Quem pode abrir mais de um documento vê a barra de botões no topo (**Manual do usuário**, **README (especificação)** e **AGENTS (regras de código)**), com o atual destacado (Figura 146). Sem `VIEW_TECH_DOCS`, o `README` e o `AGENTS` respondem **`403`** pela URL (Figura 148).

   ![README na tela (VIEW_TECH_DOCS)](img/CT-40_2.png)
   *Figura 146 — README na tela (VIEW_TECH_DOCS)*

   ![README: 403 para o perfil CONSULTA](img/CT-40_4.png)
   *Figura 148 — README: 403 para o perfil CONSULTA*
4. O texto é sempre o do arquivo no servidor: quando o documento é atualizado, a próxima abertura já mostra a versão nova, sem reiniciar nada.
5. Links para sites externos aparecem como texto, com o endereço entre parênteses, e não abrem: o SSS não sai da rede interna. As capturas locais deste manual aparecem diretamente na tela pela rota `docs/image/<nome>` (CR-044); nos documentos técnicos ou em referências externas, imagens aparecem pelo texto alternativo.
6. A leitura não gera linha na **Auditoria**, como as demais consultas.

### 6.5 Grupos de execução (scripts em sequência)

**Objetivo:** rodar vários scripts um depois do outro, cada um no seu ambiente, com um disparo só, e acompanhar a sequência numa tela. Cada passo do grupo é um **ticket comum**: tem log, saída, cancelamento e reexecução como qualquer outro.
**Caminho no menu:** `ADMINISTRAÇÃO` → `Grupos de Execução` (cadastro; requer `MANAGE_EXEC_GROUPS`, só do `ADMINISTRADOR`) e `OPERAÇÃO` → `Execuções de Grupos` (disparo e acompanhamento; requer `EXEC_SCRIPT` para disparar ou `VIEW_LOGS` para consultar).

1. **Cadastro.** Em **Grupos de Execução**, clique em **Novo grupo**, informe o nome e salve. Depois, em **Incluir passo**, escolha o script, o ambiente e as respostas fixas (como no disparo de um ticket) e a regra **Se o passo falhar**: **Parar o grupo** (os passos seguintes não rodam) ou **Continuar** (o passo seguinte roda, e o grupo termina com erro no fim). Os botões **Subir**, **Descer** e **Remover** mudam a ordem. **Desativar** impede novos disparos; nada é apagado (Figura 149).

   ![Cadastro do grupo A com três passos](img/CT-41_1.png)
   *Figura 149 — Cadastro do grupo A com três passos*
2. **Disparo.** Em **Execuções de Grupos**, clique em **Disparar** no grupo e escolha a prioridade (vale para os tickets de todos os passos). Para disparar, você precisa poder rodar **todos** os passos (script liberado no ambiente e no seu perfil). Um grupo tem no máximo uma execução em andamento.
3. **Acompanhamento.** O detalhe da execução mostra cada passo com a situação (**Não rodou**; enquanto o ticket do passo existe e não terminou, a situação dele, **Esperando** ou **Rodando**; depois **Deu certo**, **Deu erro** ou **Cancelado**) e o link do ticket e do log. Quando o ticket de um passo termina, o agente cria o do passo seguinte em até um ciclo (cerca de 10 s) ou encerra a execução (Figura 150). No detalhe do ticket, a linha **Grupo de execução** mostra o passo e leva à execução (Figura 152).

   ![Execução do grupo A logo após o disparo](img/CT-41_2.png)
   *Figura 150 — Execução do grupo A logo após o disparo*

   ![Ticket do passo 2 com a linha do grupo de execução](img/CT-41_4.png)
   *Figura 152 — Ticket do passo 2 com a linha do grupo de execução*
4. **Resultado.** A execução **Deu certo** só quando todos os passos deram certo; **Deu erro** quando um passo com **Parar o grupo** falha, ou quando todos rodaram e algum com **Continuar** falhou (Figura 151); **Cancelado** quando o ticket do passo atual é cancelado, qualquer que seja a regra.

   ![Grupo A terminado: passo 2 com erro, passo 3 rodou por causa do Continuar](img/CT-41_3.png)
   *Figura 151 — Grupo A terminado: passo 2 com erro, passo 3 rodou por causa do Continuar*
5. **Cancelar execução** cancela o ticket do passo atual (com a mesma regra do cancelamento de tickets); a execução fica **Cancelado** no ciclo seguinte do agente, e os passos seguintes não rodam (Figura 154).

   ![Grupo B cancelado: o passo seguinte não rodou](img/CT-41_6.png)
   *Figura 154 — Grupo B cancelado: o passo seguinte não rodou*
6. **Retomar** (execução com erro ou cancelada, grupo ativo) roda de novo do primeiro passo que não deu certo em diante, com as mesmas respostas do disparo. O ticket novo de cada passo aponta o anterior em **Reexecuções** (Figura 153).

   ![Passo 3 refeito com o ticket anterior em Reexecuções](img/CT-41_5.png)
   *Figura 153 — Passo 3 refeito com o ticket anterior em Reexecuções*
7. A execução usa os passos e as respostas do momento do disparo: mudar o cadastro depois não altera uma execução em andamento.
8. Disparo, cancelamento, retomada e encerramento ficam na **Auditoria** (`GROUP_RUN_*`; o encerramento com o ator do agente, `SYSTEM:<agente>`, Figura 155).

   ![Auditoria do encerramento pelo agente (GROUP_RUN_FINISH)](img/CT-41_7.png)
   *Figura 155 — Auditoria do encerramento pelo agente (GROUP_RUN_FINISH)*

---

# PARTE 3: Guia Técnico para Desenvolvedores de Scripts

## 7. Contexto em Arquivo (`SSS_CONTEXT_FILE`) e Parâmetros Sigilosos (`SSS_PARAM_*`)

O SSS adota o **modelo em dois canais** no processo filho executado pelo agente:

1. **Arquivo de contexto (`sss_context.env`, apontado pela variável `SSS_CONTEXT_FILE`):** gravado com permissão restrita `0600` em `SSS_WORK_DIR` (`var/<agent_id>/works/ticket_<id>/sss_context.env`) e **preservado após o término do ticket** junto com a pasta de trabalho até o prazo de retenção configurado em `work_dir_retention_days` (tela **Configurações**) (padrão **365 dias**, com expurgo automático periódico no agente). Contém **apenas metadados e diretórios não sensíveis** no formato POSIX `CHAVE='valor'`:
   * Identificação e execução: `SSS_TICKET_ID`, `SSS_REQUESTED_BY`, `SSS_ENVIRONMENT`, `SSS_AGENT_ID`, `SSS_SCRIPT_ID`, `SSS_SCRIPT_NAME`, `SSS_SCRIPT_FILE`, `SSS_LOG_DIR` (`[storage] log_base_dir`, retenção padrão de **730 dias** na Fase 4), `SSS_LOG_FILE`, etc.
   * Trabalho e saída: `SSS_WORK_DIR` (`var/<agent_id>/works/ticket_<id>`, retenção padrão de **365 dias**), `SSS_SCRIPT_INPUT_DIR` (`<input_base_dir>/script_<id>`, pasta de entrada exclusiva do script gerenciada pela tela **Entradas de Scripts** e garantida pelo agente antes do spawn) e `SSS_OUTPUT_DIR` (`<output_base_dir>/<ambiente>/<script>/AAAA/MM/DD/HH/MI/ticket_<id>`, mantida diretamente em disco compartilhado após o término do ticket com retenção padrão de **730 dias**, sem empacotamento em BLOB).
   * Diretórios de Upload ativos (`tbsss_upload_dirs`, arquivo `var/<agent_id>/upload_dirs.env` `0600`): `SSS_UPLOAD_DIRS_FILE` no `sss_context.env` aponta para o arquivo dedicado do agente contendo `SSS_UPLOAD_DIRS` (lista CSV ordenada por `CODE`, ex.: `CARGA_FISCAL,TABELAS_NGIN`) e `SSS_UPLOAD_<CODE>_DIR` para cada diretório ativo acessível no disco. O agente sincroniza `upload_dirs.env` exclusivamente na inicialização e a cada `upload_dirs_sync_interval_seconds` (tela **Configurações**, padrão `30` s) por comparação SHA-256 + `os.replace`, gravando backup do conteúdo anterior em `var/<agent_id>/.bkp/upload_dirs_AAAAMMDD_HHMMSS_<pid>.env` (`0600`) somente quando há alteração real (retenção `upload_dirs_max_backups`, tela **Configurações**, padrão `100`; falha em `.bkp/` aborta a troca sem perda). Diretórios ausentes no disco são omitidos com aviso sem bloquear a execução.
   * Parâmetros Compartilhados: `SSS_PARAMS_CSV` aponta para `var/<agent_id>/params.csv` (`0600`), atualizado no início e periodicamente pelo agente. A tela Administração → Parâmetros Compartilhados exige `VIEW_PARAM_RECORDS` para consulta ou `MANAGE_PARAM_RECORDS` para alterações. O formato, os backups e exemplos de leitura estão no README §5.13; não use esse arquivo para segredos.
   * **Nunca leia essas variáveis diretamente de `os.environ`**: elas são entregues exclusivamente via `SSS_CONTEXT_FILE`.
2. **Ambiente em memória (`os.environ` do filho / `$VAR` no Shell):** além das variáveis básicas de sistema (`PATH` incluindo `/usr/bin:/bin`, `/usr/local/bin`, `$ORACLE_HOME/bin` para `sqlplus`/`sqlldr`, `extra_path` da tela **Configurações** e o Python do agente; `HOME`, `TMPDIR`, `LANG`, `LC_ALL`, `TZ`) e do `env_passthrough` (`ORACLE_HOME`, `TNS_ADMIN`, `NLS_LANG`, `LD_LIBRARY_PATH`, `PYTHONPATH`), recebe apenas:
   * `SSS_CONTEXT_FILE` — caminho absoluto do `sss_context.env` (`0600`);
   * `SSS_ENVIRONMENT_CONNECTION` e `PADRAO_VALOR_RUN_CONEXAO_BD` — string `usuario/senha@dsn` do ambiente (somente em memória);
   * `SSS_PARAM_<CODIGO_MAIUSCULO>` — valor de cada parâmetro marcado como **`Valor sigiloso` (`sensitive = 'Y'`)** (ex.: parâmetro `token_api` → `SSS_PARAM_TOKEN_API`).
   * *(No padrão `python_isolated = false` (tela **Configurações**), scripts Python rodam sem `-I`/`-E -s` — permitindo `import` de módulos locais na pasta do script — e arquivos criados pelos scripts seguem `child_umask = 0027` → `0640`/`0750`.)*

> [!IMPORTANT]
> Parâmetros marcados como **`Valor sigiloso`** **nunca** são passados na linha de comando (`argv`), **não** aparecem em `ps -ef` e **não** vão para o arquivo `sss_context.env`. Em scripts configurados como **`Sem argumentos (NONE)`** ou **`Por flag (NAMED)`** sem flag, parâmetros sigilosos podem ser vinculados normalmente para chegar apenas via ambiente em memória.

### Como ler `SSS_CONTEXT_FILE` e `SSS_UPLOAD_DIRS_FILE` em Shell Script (`sh` / `bash`)

Carregue o arquivo do ticket e, se presente, o arquivo de diretórios de Upload do agente (reaplicando `$SSS_CONTEXT_FILE` ao final para preservar a precedência do ticket):

```sh
#!/bin/sh
set -e

if [ -n "${SSS_CONTEXT_FILE:-}" ] && [ -f "$SSS_CONTEXT_FILE" ]; then
    set -a
    . "$SSS_CONTEXT_FILE"
    if [ -n "${SSS_UPLOAD_DIRS_FILE:-}" ] && [ -f "$SSS_UPLOAD_DIRS_FILE" ]; then
        . "$SSS_UPLOAD_DIRS_FILE"
        . "$SSS_CONTEXT_FILE"
    fi
    set +a
fi

echo "Ticket: ${SSS_TICKET_ID:-} | Solicitante: ${SSS_REQUESTED_BY:-}"
echo "WorkDir (retido 365 dias): ${SSS_WORK_DIR:-}"
echo "Entrada exclusiva do script: ${SSS_SCRIPT_INPUT_DIR:-}"
echo "Arquivo Upload Dirs: ${SSS_UPLOAD_DIRS_FILE:-}"
echo "Diretorios de Upload ativos: ${SSS_UPLOAD_DIRS:-}"
echo "Caminho CARGA_FISCAL: ${SSS_UPLOAD_CARGA_FISCAL_DIR:-}"
```

### Como ler `SSS_CONTEXT_FILE` e `SSS_UPLOAD_DIRS_FILE` em Python 3.6+ (autossuficiente, compatível também com `python3 -I`)

Por padrão (`python_isolated = false`, tela **Configurações**), o agente executa scripts `python3` **sem** `-I` (permitindo `import` de módulos locais na pasta do script e bibliotecas do ambiente configurado). Ainda assim, caso um agente seja configurado com `python_isolated = true` (`python3 -I`), o `PYTHONPATH` e a pasta local do script ficam fora de `sys.path` — por isso, é boa prática incorporar as funções autossuficientes `_parse_env_file()` e `load_sss_context()` abaixo diretamente no seu script Python (zero dependências externas, 100% compatível com Python 3.6.0+, já resolvendo `SSS_UPLOAD_DIRS_FILE` mantendo precedência do ticket):

```python
import os
import shlex


def _parse_env_file(path):
    if not path or not os.path.isfile(path):
        return {}
    data = {}
    with open(path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            tokens = shlex.split(val)
            data[key.strip()] = tokens[0] if tokens else ""
    return data


def load_sss_context():
    ticket_ctx = _parse_env_file(os.environ.get("SSS_CONTEXT_FILE"))
    if not ticket_ctx:
        return {}
    upload_file = ticket_ctx.get("SSS_UPLOAD_DIRS_FILE")
    if upload_file and os.path.isfile(upload_file):
        merged = _parse_env_file(upload_file)
        merged.update(ticket_ctx)
        return merged
    return ticket_ctx


ctx = load_sss_context()
ticket_id = ctx.get("SSS_TICKET_ID")
work_dir = ctx.get("SSS_WORK_DIR")
script_input_dir = ctx.get("SSS_SCRIPT_INPUT_DIR")
upload_dirs_file = ctx.get("SSS_UPLOAD_DIRS_FILE")
upload_dirs = [c for c in ctx.get("SSS_UPLOAD_DIRS", "").split(",") if c]
carga_fiscal_dir = ctx.get("SSS_UPLOAD_CARGA_FISCAL_DIR")
```

*(Observação: o mesmo helper também é distribuído em `scripts_ambiente/utilitarios/sss_context.py` como referência para scripts em ambientes onde `utilitarios/` esteja acessível no `sys.path`.)*

### Como cadastrar e consumir parâmetros sigilosos (`SENSITIVE = 'Y'`) e credenciais Oracle

1. **Cadastro no portal:** em **Gestão de Parâmetros**, marque **`Valor sigiloso`** (a flag `--...` é opcional, mesmo que o script use montagem `NAMED` ou `NONE`). Vincule o parâmetro ao script desejado; campos não sigilosos continuam chegando pelos argumentos (`argv`), enquanto os sigilosos vão apenas para `SSS_PARAM_<CODIGO_MAIUSCULO>`.
2. **Consumo em Python 3.6+:**
   ```python
   import os

   token_api = os.environ.get("SSS_PARAM_TOKEN_API")
   conexao_bd = os.environ.get("SSS_ENVIRONMENT_CONNECTION")
   ```
3. **Consumo seguro com `sqlplus` em Shell Script (sem expor credenciais no `ps -ef`):** nunca passe `user/senha@dsn` nos argumentos de linha de comando do `sqlplus`. Use `/nolog` e envie o `CONNECT` via `stdin` (heredoc):
   ```sh
   #!/bin/sh
   set -e

   if [ -n "${SSS_CONTEXT_FILE:-}" ] && [ -f "$SSS_CONTEXT_FILE" ]; then
       set -a
       . "$SSS_CONTEXT_FILE"
       set +a
   fi

   sqlplus -s /nolog <<EOF
   WHENEVER SQLERROR EXIT SQL.SQLCODE
   CONNECT ${SSS_ENVIRONMENT_CONNECTION}
   PROMPT Conectado ao ambiente ${SSS_ENVIRONMENT} no ticket ${SSS_TICKET_ID}
   EXIT 0
   EOF
   ```

---

## Glossário Rápido e Dicas do Dia a Dia

* **Ticket:** o pedido individual para rodar um script em um ambiente específico, com número único (`#<id>`), histórico de status e log próprio.
* **Agente (`agente*`):** serviço residente que monitora a fila no Oracle, executa os scripts do seu ambiente e grava logs e saídas diretamente no disco compartilhado (`var/logs/` e `var/outputs/`).
* **Arquivos de Scripts (`MANAGE_SCRIPT_FILES`):** módulo administrativo em disco para enviar, visualizar, baixar, restaurar backups (`.bkp/`) e vincular arquivos em `scripts_ambiente/` diretamente pela Web.
* **Faixa amarela no topo:** significa que você está no **DEV** (`porta 18000`). Antes de executar algo oficial, confirme se está na URL de **PROD** (`porta 18001`, sem faixa amarela).
* **Tema escuro e celular:** o SSS adapta-se automaticamente ao tema escuro do seu navegador/sistema operacional e funciona em telas estreitas sem rolagem horizontal.
* **Quando pedir ajuda ao suporte/administrador:** informe sempre o **número do ticket (`#<id>`)** e o **ambiente** (`DEV` ou `PROD`) — com esses dois dados, toda a execução, o comando montado e o log ficam localizáveis em segundos.
