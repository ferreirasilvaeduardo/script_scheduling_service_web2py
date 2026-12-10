# Script Scheduling Service (SSS) — Manual do Usuário e Guia Prático de Operação

> **Público-alvo:** Novos integrantes da equipe e operadores do dia a dia.
> **Referência visual:** Todas as figuras citadas neste guia correspondem às **112 telas** e **36 casos** homologados em `docs/homologation/SSS_Homologation_Evidence_2026-12-07.docx` (resumo em `docs/homologation/SSS_HOMOLOGATION_EVIDENCE_2026-12-07.md`).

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
  5. [Gestão de Arquivos (Entrada, Saídas e Pasta de Arquivos)](#5-gestão-de-arquivos-entrada-saídas-e-pasta-de-arquivos)
  6. [Agendamentos Recorrentes e Agenda](#6-agendamentos-recorrentes-e-agenda)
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
  │    Banco Oracle     │  Guarda cadastros, fila de tickets, respostas,
  │  (DEV / PROD)       │  logs de execução, saídas zipadas e auditoria.
  └──────────┬──────────┘
             │
             ▼
  ┌─────────────────────┐
  │  Agentes (5 nós)    │  Um agente dedicado por ambiente (GFPREPROD,
  │ agente0001..0005    │  CLONE2, CLONE1, CLONE6, CLONE7). Pega o ticket
  └─────────────────────┘  na fila, roda o script isolado e devolve o log.
```

### Por que usar o SSS no dia a dia?

* **Execução isolada e vinculada a ambiente:** nenhuma rotina roda "solta". Todo pedido nasce como um **Ticket**, que registra de forma imutável o solicitante, o script, o ambiente alvo e exatamente os parâmetros respondidos naquele momento.
* **Controle de concorrência:** os agentes respeitam um limite máximo de execuções simultâneas e organizam a fila por prioridade e tempo de espera, evitando sobrecarga nos servidores.
* **Rastreabilidade total:** cada execução tem número de ticket, data/hora de início e fim, código de retorno, comando montado (com campos sigilosos mascarados), log completo e registro na trilha de **Auditoria**.
* **Separação clara entre DEV e PROD:** o ambiente de **DEV** exibe sempre uma **faixa amarela no topo** (`AMBIENTE DEV — DADOS E EXECUÇÕES NÃO PRODUTIVOS`) e cabeçalho em tom marrom; o ambiente de **PROD** não exibe a faixa de aviso e usa o cabeçalho padrão.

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
| **ADMINISTRADOR** | Administrativo | **Operação** (completo) + **Administração** (Usuários, Perfis, Ambientes, Scripts, Parâmetros, Regras de Agendamento e Auditoria) | Acesso irrestrito a todas as telas, todos os ambientes, todos os scripts e gestão completa de cadastros, agendamentos e auditoria. |
| **OPERADOR** | Operacional | **Operação:** *Rodar um script*, *Tickets*, *Saídas*, *Entrada* e *Pasta de Arquivos* | Dispara rotinas nos ambientes e scripts liberados ao perfil, acompanha e cancela tickets do seu escopo, envia arquivos (*Entrada* / *Pasta de Arquivos*) e baixa resultados (*Saídas* / *Pasta de Arquivos*). Não vê telas de Administração. |
| **CONSULTA** | Somente leitura | **Operação:** apenas *Tickets* | Visualiza a fila, os detalhes e os logs dos tickets nos ambientes liberados ao perfil. **Não** dispara scripts, **não** cancela, **não** reexecuta e **não** envia ou baixa arquivos (tentativas diretas pela URL retornam acesso negado). |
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
2. **Trocar a senha pessoal no primeiro acesso (Figura 5):**
   * Após entrar, clique em **`Minha senha`** no canto superior direito.
   * Preencha:
     * **`Senha atual`** — a senha que você acabou de usar para entrar.
     * **`Nova senha`** — crie uma senha forte seguindo a regra exibida abaixo do campo.
     * **`Confirmação da nova senha`** — repita exatamente a nova senha.
   * Clique em **`Trocar senha`**.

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
   * Quando liberado ao perfil, confira também **`Próximos agendamentos`** e **`Saúde dos agentes`** (mostra se os agentes `agente0001` a `agente0005` estão `OK` e há quantos segundos enviaram o último sinal de vida).
2. **Em "O que eu posso fazer" (Figura 10):**
   * Clique no botão **`O que eu posso fazer`** no topo direito.
   * Consulte as três listas exibidas para o seu perfil: **Funcionalidades**, **Ambientes** liberados e quantos **Scripts** você pode rodar (com atalho direto para os cartões de `Rodar um script`).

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

#### Etapa 1 — Busca e seleção do script (Figuras 11 e 13)
1. Use o campo de busca no topo para filtrar os cartões pelo **nome**, **descrição**, **grupo** ou **categoria** do script.
2. Cada cartão mostra a descrição da rotina, os ambientes liberados e um link para o **Histórico** (Figura 12 — onde você pode ver execuções anteriores daquele script antes de rodar novamente).
3. Clique no script desejado (ou diretamente no ambiente exibido no cartão).

#### Etapa 2 — Escolha do ambiente (Figura 14)
1. Se o script estiver liberado em mais de um ambiente para o seu perfil, escolha em qual ambiente ele deve rodar (por exemplo, `GFPREPROD`, `CLONE2`, `CLONE6`, `CLONE7`).
   * *Nota:* se houver apenas **um ambiente** liberado para aquele script, o SSS pula automaticamente esta etapa e vai direto para o questionário (Etapa 3).
2. Ambientes produtivos aparecem sinalizados com o selo vermelho **`Produção`**.

#### Etapa 3 — Questionário, reaproveitamento e confirmação modal (Figuras 15 a 18)
1. **Reaproveitar respostas anteriores (Figura 18):** se você já rodou esse mesmo script nesse ambiente antes, aparece no topo o botão **`Usar as respostas da minha última execução`**. Ao clicar nele, todos os campos são preenchidos automaticamente com os valores da última vez — **exceto campos sigilosos**, que por segurança nunca são reexibidos e precisam ser digitados novamente.
2. **Preencher o questionário (Figura 15):** responda aos parâmetros do script seguindo o exemplo de formato exibido abaixo de cada campo (obrigatórios marcados com `*`).
3. **Opções adicionais de execução:**
   * **`Prioridade`** — `1` é a mais alta (padrão `2`). Tickets que ficam esperando sobem automaticamente de prioridade com o tempo na fila.
   * **`Agendar para (opcional)`** — deixe em branco para rodar imediatamente assim que houver um agente livre, ou informe data e hora (no horário do servidor de banco) para disparo futuro único.
   * **`Interpretador (opcional)`** — deixe em branco na operação normal (usa o interpretador padrão do script/cadastro). Só preencha se precisar forçar um executável específico naquela execução pontual.
4. **Revisar e confirmar (Figura 16):**
   * Clique em **`Criar ticket`**.
   * Abre-se uma janela modal (**`Confirmar disparo`**) mostrando o resumo completo: script, ambiente, respostas preenchidas (com valores sigilosos ocultos) e o comando montado.
   * Se o ambiente for produtivo, a janela exibe o alerta vermelho **`Ambiente de produção`** e o botão de confirmação aparece em vermelho para evitar disparos acidentais.
   * Confira tudo e clique no botão de confirmação do modal.

### O que esperar na tela
* O SSS cria o ticket na fila e abre imediatamente a tela de **Detalhe do Ticket** (Figura 17), exibindo o número `#<id>`, o selo **`Esperando`** (ou **`Rodando`** logo em seguida) e o aviso *"Esta página se atualiza sozinha"*.
* Caso algum parâmetro esteja fora do formato ou falte um campo obrigatório, nenhum ticket é criado e o formulário destaca no topo e ao lado de cada campo o que precisa ser corrigido.

---

## 4. Acompanhando Execuções e Lendo Logs

### Objetivo
Localizar tickets na fila, acompanhar execuções em tempo real pelo visualizador de log, baixar o arquivo `.log`, cancelar uma execução indesejada ou reexecutar um ticket concluído com as mesmas respostas.

### Caminho no Menu
* **`OPERAÇÃO`** → **`Tickets`**

### Passo a Passo com Campos

#### 4.1 Filtrando a lista de tickets (Figuras 19 a 22)
1. No cartão de **Filtros** no topo da tela **`Tickets`**, combine os critérios desejados:
   * **`Situação`** (múltipla escolha): `Esperando`, `Rodando`, `Deu certo`, `Deu erro`, `Cancelado`.
   * **`Ambiente`**: todos os ambientes do seu perfil ou um específico.
   * **`Script`**: todos ou uma rotina específica.
   * **`Solicitante (login)`**: disponível para perfis com consulta ampla (em perfis restritos ao próprio usuário, esse filtro não aparece e qualquer login alheio na URL é ignorado — Figura 22).
   * **`Criado de`** e **`Criado até`**: intervalo de datas.
   * **`Origem`**: `Manual` ou `Agendamento`.
2. Clique em **`Filtrar`** (ou **`Limpar`** para voltar à lista padrão).
3. Para acompanhar a fila sem apertar F5, ative a chave **`Atualizar automaticamente`** no cabeçalho da tabela **`Fila de tickets`**.
4. Clique no número `#<id>` de qualquer ticket para abrir o detalhe completo.

#### 4.2 Detalhe do ticket, fases e log em tempo real (Figuras 23 e 24)
Na tela **`Ticket #<id>`**, as informações aparecem organizadas em blocos claros:
1. **Explicação e linha do tempo:** mostra o selo da situação, duas frases diretas (**`O que aconteceu`** e **`O que fazer agora`**) e as etapas do pedido (criado, na fila, rodando, finalizado) com data e hora.
2. **Resumo e Registro:** mostra o detalhe técnico, código de retorno (`0` quando deu certo), prioridade, origem (`Manual` ou `Agendamento #<id>`), agente executor, PID, duração e último sinal do servidor (enquanto está rodando).
3. **Comando executado e Respostas:** exibe o comando lógico montado com botão **`Copiar`** (apenas argumentos não sigilosos; parâmetros sigilosos são entregues em memória via `SSS_PARAM_<CÓDIGO>`, sem aparecer na linha de comando) e a tabela com todas as respostas enviadas no disparo (valores sigilosos mascarados como `****`).
4. **Log de execução (streaming):**
   * Enquanto o ticket está **`Rodando`** (Figura 23), novas linhas chegam automaticamente a cada poucos segundos sem recarregar a página.
   * **`Seguir o final`** (marcado por padrão): mantém a rolagem presa na última linha recebida.
   * **`Pausar`** / retomar: congela a atualização momentaneamente para ler um trecho específico com calma.
   * **`Baixar log`**: faz o download imediato do arquivo `ticket_<id>.log` completo.
   * Se o script produzir muito texto além do limite gravado no banco, o quadro exibe um aviso amarelo informando que o log foi truncado na tela e que o arquivo integral permanece salvo no servidor do agente.
5. **Saída (quando o script gera arquivos):** ao final da página, se o script gravou arquivos na pasta de saída, aparece o botão **`Baixar`** (`ticket_<id>_saida.zip`).

#### 4.3 Cancelando um ticket (Figuras 25 e 26)
1. Abra o detalhe de um ticket que esteja **`Esperando`** ou **`Rodando`**.
2. No canto superior direito, clique no botão **`Cancelar este pedido`**.
3. Na janela de confirmação (Figura 25), leia o efeito:
   * Se ainda estiver **`Esperando`**: cancela imediatamente antes de começar.
   * Se já estiver **`Rodando`**: envia o pedido ao agente, que interrompe a execução em alguns segundos.
4. Clique em **`Sim, cancelar`**.

#### 4.4 Rodando novamente com as mesmas respostas — Reexecução (Figuras 27 e 28)
1. Abra o detalhe de um ticket já finalizado (`Deu certo`, `Deu erro` ou `Cancelado`).
2. No canto superior direito, clique em **`Rodar de novo com as mesmas respostas`**.
3. Na janela de confirmação (Figura 27), clique em **`Sim, rodar de novo`**.
   * *Se o script não tiver parâmetros sigilosos nem alterações incompatíveis no cadastro:* um **novo ticket** é criado na hora (Figura 28), preservando intacto o ticket original e registrando o vínculo na seção **`Reexecuções`** (`Ticket original` ↔ `Reexecuções deste ticket`).
   * *Se houver parâmetro sigiloso:* o SSS abre o formulário já preenchido com as respostas anteriores para você redigitar apenas os campos sigilosos e confirmar.

### O que esperar na tela
* Em tickets que terminam com erro (Figura 24), o quadro superior explica em português simples o motivo (por exemplo, código de saída diferente de zero, tempo máximo excedido ou arquivo não encontrado) e orienta o próximo passo, destacando o log logo abaixo.
* Após pedir o cancelamento (Figura 26), o quadro indica que o cancelamento foi solicitado e, assim que o agente encerra o processo, a situação muda para **`Cancelado`**.
* Usuários do perfil **Consulta** veem todo o detalhe e o log normalmente, mas os botões de cancelamento e reexecução não aparecem na tela.

---

## 5. Gestão de Arquivos (Entrada, Saídas e Pasta de Arquivos)

O SSS oferece **três telas complementares** para trabalhar com arquivos, cada uma com um propósito claro:

| Tela no Menu | Para que serve | Onde fica armazenado | Quando usar |
|---|---|---|---|
| **`Entrada`** | Enviar arquivos de entrada para um script (replicados para os agentes do ambiente). | Trânsito pelo banco → entregue na pasta `inputs` dos agentes ativos. | Remessas médias (até 50 MiB por padrão) que precisam ser distribuídas automaticamente para todos os agentes do ambiente. |
| **`Saídas`** | Baixar pacotes `.zip` ou arquivos individuais produzidos por tickets já executados. | Guardado no banco (vinculado a cada ticket, organizado por ambiente → script → dia → ticket). | Consultar e baixar relatórios/arquivos gerados por execuções anteriores de forma histórica e auditável. |
| **`Pasta de Arquivos`** | Trocar arquivos diretamente no disco do agente (`inputs` e `outputs`), sem passar pelo banco. | Diretamente no disco do servidor do agente (permanente; o SSS nunca apaga automaticamente). | Arquivos maiores (até 1 GiB por padrão) ou troca contínua de arquivos em disco com os scripts. |

---

### 5.1 Tela "Entrada" — Enviando remessas e atualizando o retrato (Figuras 89 a 92)

* **Objetivo:** enviar arquivos que serão lidos por um script em um ambiente específico e verificar o que já existe na pasta do servidor.
* **Caminho no Menu:** **`OPERAÇÃO`** → **`Entrada`**
* **Passo a Passo com Campos:**
  1. Navegue clicando em **`Ambiente`** → **`Script`** (Figura 89).
  2. No cartão da pasta, clique em **`Atualizar retrato`** para pedir aos agentes do ambiente uma listagem atualizada dos arquivos e subpastas existentes em disco (Figura 90). Você pode clicar em qualquer subpasta para navegar por ela.
  3. No cartão **`Enviar arquivo`**:
     * **`Arquivo`**: escolha o arquivo no seu computador (o nome original é mantido; respeite o limite de tamanho exibido abaixo do campo).
     * **`Subpasta`**: opcional — informe subpastas separadas por `/` dentro da pasta do script (em branco envia na raiz do script; subpastas novas são criadas automaticamente).
     * **`Substituir se já existir`**: marque apenas se quiser sobrescrever um arquivo com o mesmo nome.
  4. Clique em **`Enviar`**. Se `Substituir se já existir` estiver marcado, uma janela modal (**`Substituir o arquivo?`**, Figura 91) pede confirmação explícita porque a versão anterior não pode ser recuperada pela tela.
* **O que esperar na tela:**
  * A tabela **`Últimos envios`** mostra a situação da entrega para cada agente (aguardando entrega, entregue com sucesso ou recusado se já existia sem marcar substituição — Figura 92).
  * Subpastas com caracteres inválidos ou tentativa de sair da pasta (`..`) são recusadas com alerta claro na tela (Figura 92).
  * Depois da entrega, clique em **`Atualizar retrato`** para ver o novo arquivo listado na pasta do servidor.

---

### 5.2 Tela "Saídas" — Baixando relatórios e pacotes ZIP (Figuras 85 a 87)

* **Objetivo:** localizar e baixar os arquivos gerados por execuções anteriores de forma organizada por data e ticket.
* **Caminho no Menu:** **`OPERAÇÃO`** → **`Saídas`**
* **Passo a Passo com Campos:**
  1. Selecione o **`Ambiente`** na lista (Figura 85 — mostra quantas saídas existem e a data da última).
  2. Selecione o **`Script`**.
  3. Selecione o **`Dia`** da execução.
  4. Na lista de **`Tickets`** do dia (Figura 86), para cada ticket com saída gravada você tem duas ações:
     * **`Baixar zip`** — faz download imediato de todos os arquivos gerados por aquele ticket em um único `.zip`.
     * **`Ver arquivos`** (ou clique no `#<id>`) — abre a listagem interna dos arquivos dentro do zip (Figura 87), permitindo baixar um arquivo individual específico sem precisar baixar o pacote inteiro.
* **O que esperar na tela:**
  * A barra de navegação (trilha no topo: `Saídas / AMBIENTE / script / DD/MM/AAAA`) permite voltar rapidamente a qualquer nível.
  * Todos os downloads de saída ficam registrados na **Auditoria** (quem baixou, qual ticket e quando).

---

### 5.3 Tela "Pasta de Arquivos" — Armazenamento persistente em disco (Figuras 104 a 108 e 110)

* **Objetivo:** enviar arquivos de entrada (`inputs`) diretamente para o disco do servidor do agente — sem trafegar pelo banco de dados — e baixar os arquivos gravados pelo script em `outputs`.
* **Caminho no Menu:** **`OPERAÇÃO`** → **`Pasta de Arquivos`**
* **Passo a Passo com Campos:**
  1. Selecione o **`Ambiente`** (Figura 104) e depois o **`Script`**. (Se mais de um agente atender o mesmo ambiente, escolha o servidor desejado.)
  2. A tela abre na área **`inputs (enviar para o script)`** (Figura 105) e exibe no cabeçalho o botão para alternar para **`Abrir outputs (o que o script gravou)`** (e vice-versa).
  3. **Para enviar um arquivo em `inputs`:**
     * Em **`Arquivo`**, selecione o arquivo (até 1 GiB por padrão).
     * Em **`Subpasta`**, informe uma subpasta relativa dentro de `inputs` (ou deixe em branco para a raiz).
     * Marque **`Substituir se já existir`** somente se desejar sobrescrever (abre modal de confirmação — Figura 108).
     * Clique em **`Enviar`**.
  4. **Para baixar resultados em `outputs` (Figura 110):**
     * Clique em **`Abrir outputs (o que o script gravou)`**.
     * Navegue pelas subpastas (por exemplo, `ticket_30/`) e clique em **`Baixar`** ao lado de um arquivo individual, **`Baixar em zip`** ao lado de uma subpasta, ou **`Baixar a pasta em zip`** no topo.
* **O que esperar na tela:**
  * O arquivo enviado aparece imediatamente na listagem de `inputs` (Figura 106), sem precisar aguardar ciclo de entrega pelo banco.
  * Se você enviar um arquivo com nome que já existe **sem marcar substituição**, o SSS recusa o envio preservando o arquivo original (Figura 107).
  * A tela informa qual variável o script recebe automaticamente para ler e gravar nesses diretórios, e lembra que **esses arquivos são persistentes** (o SSS não os apaga sozinho; a limpeza periódica é responsabilidade operacional).

---

## 6. Agendamentos Recorrentes e Agenda

### Objetivo
Criar regras automáticas para que um script rode sozinho em datas e horários definidos (uma vez, diariamente, em dias da semana, em um dia do mês ou por expressão CRON) e visualizar o calendário consolidado das próximas execuções.

### Caminho no Menu
* **Criar, editar, pausar ou reativar regras:** **`ADMINISTRAÇÃO`** → **`Regras de Agendamento`**
* **Visualizar próximas execuções (calendário de 7 dias):** **`OPERAÇÃO`** → **`Agenda`**

### Passo a Passo com Campos

#### 6.1 Criando ou editando uma regra automática (Figuras 53 a 57)
1. Em **`Regras de Agendamento`** (Figura 56), clique em **`Nova regra`** (ou **`Editar`** em uma regra existente).
2. **Etapa 1 — Escolha o script (Figura 53):** busque e clique no script que a regra vai rodar.
3. **Etapa 2 — Escolha o ambiente (Figura 54):** selecione o ambiente de execução (se houver só um liberado, a tela avança direto).
4. **Etapa 3 — Defina a recorrência e os parâmetros (Figura 55):**
   * **`Nome da regra`**: identificador descritivo da rotina (até 60 caracteres).
   * **`Tipo de recorrência`**: escolha entre:
     * **Execução única** (`ONCE`) — informe **`Data e hora da execução`**.
     * **Diária** (`DAILY`) — informe **`Horário`** (`HH:MM`, horário do banco) e, opcionalmente, **`Início`** e **`Fim`**.
     * **Semanal** (`WEEKLY`) — marque os **`Dias da semana`** desejados e informe **`Horário`**.
     * **Mensal** (`MONTHLY`) — informe **`Dia do mês`** (1 a 31; se o mês não tiver o dia, executa no último dia do mês) e **`Horário`**.
     * **Expressão CRON** (`CRON`) — informe os 5 campos (`minuto hora dia_mês mês dia_semana`, ex.: `*/15 8-18 * * 1-5` para rodar a cada 15 min das 8h às 18h, de segunda a sexta; clique em **`Sintaxe suportada`** para ajuda rápida).
   * **`Prioridade`**: prioridade dos tickets gerados pela regra (`1` é a mais alta).
   * **Prévia automática (`Próximas execuções`):** conforme você preenche a recorrência, o quadro calcula e lista automaticamente as próximas datas/horários previstos em texto legível, permitindo conferir antes de salvar (Figura 55).
   * **Cartão `Parâmetros`:** preencha as respostas fixas do questionário que serão usadas em cada execução automática.
5. Clique em **`Incluir regra`** (ou **`Salvar alterações`** na edição).
6. **Pausar ou retomar uma regra (Figura 57):** na lista de regras, clique em **`Pausar`** (abre janela de confirmação antes de pausar) ou **`Ativar`** quando quiser reativá-la.

> **Importante:** Uma regra de agendamento executa sempre com as **permissões do responsável atual**. Se outro usuário editar e salvar a regra, a tela exibe um aviso claro de que ela passará a usar as permissões de quem salvou.

#### 6.2 Consultando a Agenda dos próximos 7 dias (Figuras 58 e 59)
1. No menu **`OPERAÇÃO`**, clique em **`Agenda`**.
2. Filtre por **`Ambiente`** ou **`Script`**, se necessário.
3. A tela exibe todas as execuções previstas para os **próximos 7 dias**, organizadas cronologicamente com data/hora, regra, script e ambiente (Figura 58).
4. Quando o horário programado chega, o agente gera automaticamente um ticket na fila — identificável na tela **`Tickets`** pelo selo **`agend.`** (Figura 59) e pela origem `Agendamento #<id>` no detalhe.

### O que esperar na tela
* Na criação/edição (Figura 55), qualquer erro de horário, data de fim anterior ao início ou sintaxe CRON inválida aparece imediatamente no quadro **`Próximas execuções`** e ao salvar.
* Regras pausadas (Figura 57) deixam de gerar novos tickets, mas permanecem visíveis no histórico e podem ser reativadas a qualquer momento sem perder o questionário preenchido.
* Na **`Agenda`** (Figura 58), regras pausadas não aparecem como execuções futuras, dando uma visão fiel do que realmente vai rodar nos próximos 7 dias.

---

# PARTE 3: Guia Técnico para Desenvolvedores de Scripts

## 7. Contexto em Arquivo (`SSS_CONTEXT_FILE`) e Parâmetros Sigilosos (`SSS_PARAM_*`)

O SSS adota o **modelo em dois canais** no processo filho executado pelo agente:

1. **Arquivo de contexto (`sss_context.env`, apontado pela variável `SSS_CONTEXT_FILE`):** gravado com permissão restrita `0600` na pasta de trabalho do ticket e removido automaticamente ao término da execução. Contém **apenas metadados e diretórios não sensíveis** no formato POSIX `CHAVE='valor'` (`SSS_TICKET_ID`, `SSS_REQUESTED_BY`, `SSS_ENVIRONMENT`, `SSS_AGENT_ID`, `SSS_SCRIPT_ID`, `SSS_SCRIPT_NAME`, `SSS_SCRIPT_FILE`, `SSS_INPUT_DIR`, `SSS_OUTPUT_DIR`, `SSS_WORK_DIR`, `SSS_FILES_INPUTS_DIR`, `SSS_FILES_OUTPUTS_DIR`, `SSS_LOG_DIR`, `SSS_LOG_FILE`, etc.). **Nunca leia essas variáveis diretamente de `os.environ`**: elas não são mais injetadas no ambiente do processo filho.
2. **Ambiente em memória (`os.environ` do filho / `$VAR` no Shell):** além das variáveis básicas de sistema (`PATH`, `HOME`, `TMPDIR`, `LANG`, `LC_ALL`, `TZ`) e do `env_passthrough` (`ORACLE_HOME`, `TNS_ADMIN`, `NLS_LANG`, `LD_LIBRARY_PATH`), recebe apenas:
   * `SSS_CONTEXT_FILE` — caminho absoluto do `sss_context.env`;
   * `SSS_ENVIRONMENT_CONNECTION` e `PADRAO_VALOR_RUN_CONEXAO_BD` — string `usuario/senha@dsn` do ambiente (somente em memória);
   * `SSS_PARAM_<CODIGO_MAIUSCULO>` — valor de cada parâmetro marcado como **`Valor sigiloso` (`sensitive = 'Y'`)** (ex.: parâmetro `token_api` → `SSS_PARAM_TOKEN_API`).

> [!IMPORTANT]
> Parâmetros marcados como **`Valor sigiloso`** **nunca** são passados na linha de comando (`argv`), **não** aparecem em `ps -ef` e **não** vão para o arquivo `sss_context.env`. Em scripts configurados como **`Sem argumentos (NONE)`** ou **`Por flag (NAMED)`** sem flag, parâmetros sigilosos podem ser vinculados normalmente para chegar apenas via ambiente em memória.

### Como ler `SSS_CONTEXT_FILE` em Shell Script (`sh` / `bash`)

Carregue o arquivo no início do script usando `set -a` e `. "$SSS_CONTEXT_FILE"`:

```sh
#!/bin/sh
set -e

if [ -n "${SSS_CONTEXT_FILE:-}" ] && [ -f "$SSS_CONTEXT_FILE" ]; then
    set -a
    . "$SSS_CONTEXT_FILE"
    set +a
fi

echo "Ticket: ${SSS_TICKET_ID:-} | Solicitante: ${SSS_REQUESTED_BY:-}"
echo "Pasta de arquivos outputs: ${SSS_FILES_OUTPUTS_DIR:-}"
```

### Como ler `SSS_CONTEXT_FILE` em Python 3.6+ (compatível com `python3 -I`)

O agente executa scripts `python3` do cadastro com `-I` (modo isolado), no qual o `PYTHONPATH` e o diretório local do script ficam fora de `sys.path`. Por isso, incorpore a função autossuficiente `load_sss_context()` abaixo diretamente no seu script Python (zero dependências externas, 100% compatível com Python 3.6.0+):

```python
import os
import shlex


def load_sss_context():
    context_file = os.environ.get("SSS_CONTEXT_FILE")
    if not context_file or not os.path.isfile(context_file):
        return {}
    ctx = {}
    with open(context_file, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            tokens = shlex.split(val)
            ctx[key.strip()] = tokens[0] if tokens else ""
    return ctx


ctx = load_sss_context()
ticket_id = ctx.get("SSS_TICKET_ID")
work_dir = ctx.get("SSS_WORK_DIR")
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
* **Agente:** serviço residente no servidor de destino que monitora a fila no Oracle, executa os scripts do seu ambiente e envia o log e as saídas de volta.
* **Faixa amarela no topo:** significa que você está no **DEV** (`porta 18000`). Antes de executar algo oficial, confirme se está na URL de **PROD** (`porta 18001`, sem faixa amarela).
* **Tema escuro e celular:** o SSS adapta-se automaticamente ao tema escuro do seu navegador/sistema operacional e funciona em telas estreitas sem rolagem horizontal.
* **Quando pedir ajuda ao suporte/administrador:** informe sempre o **número do ticket (`#<id>`)** e o **ambiente** (`DEV` ou `PROD`) — com esses dois dados, toda a execução, o comando montado e o log ficam localizáveis em segundos.
