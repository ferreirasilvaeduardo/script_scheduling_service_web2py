# Script Scheduling Service (SSS) — README.md

Serviço web corporativo para gestão, agendamento e execução distribuída de rotinas em Python e Shell em servidores Unix/Linux restritos, integrado ao Oracle Database >= 11gR2 e com arquitetura multi-ambiente e multi-nó.

> **Change requests aplicados:** os CRs estão em `docs/architecture/`; o texto abaixo já os incorpora.
>
> **Autoridade documental:** este README é a autoridade máxima de **negócio, dados e algoritmos**. O `AGENTS.md` é a autoridade sobre **como codificar**. Em conflito sobre regra de negócio ou modelo de dados, prevalece este documento. Em caso de lacuna, o desenvolvedor ou agente deve **parar e perguntar**, sem presumir.

---

## 1. Princípio Fundamental de Negócio

No SSS, **nenhuma tarefa roda de forma avulsa ou desvinculada de ambiente**.

Os scripts do catálogo não pertencem a um único ambiente. Cada script declara em quais ambientes está homologado (`tbsss_script_env`). A associação concreta acontece na criação do **Ticket**, que registra de forma imutável:

* o solicitante autenticado e o IP de origem;
* o script e o ambiente alvo, validados contra perfil, ambiente, script e homologação;
* o **snapshot imutável** das respostas e do `argv` compilado no momento da criação;
* o agente executor, o PID, o instante de início do processo e os timestamps de auditoria;
* o histórico de status, o motivo, o código de retorno e o arquivo de log gravado em disco compartilhado (§8.10).

---

## 2. Pilha Tecnológica e Restrições de Runtime

### 2.1 Linguagem e framework

* **Python 3.6.0 ou superior**, só com a biblioteca padrão e o driver Oracle; **sem framework web** desde o CR-021 (`docs/architecture/CR-021-no-web2py-no-alpine.md`).
  * A sintaxe e a biblioteca padrão usadas são as da 3.6.0.
  * As versões validadas vão da 3.6.0 à 3.13, e a 3.6.8 é a referência de produção (AGENTS §2.1).
  * Os testes rodam em 3.6.0, 3.6.8, 3.6.15 e 3.13.2 (`make test-matrix`).
  * O núcleo web é próprio (`src/sss/web/framework/`: roteador, requisição e multipart em fluxo, resposta, sessão em cookie assinado, estáticos, motor de templates e servidor `wsgiref` com limite de threads), ligado à aplicação por `src/sss/web/app/` e iniciado por `scripts/run_web.py`. As views mantêm a sintaxe de template do web2py (`{{=x}}`, `if`/`for`/`pass`, `extend`/`include`) e as URLs continuam `/script_scheduling_service/<controller>/<função>/<args>`.
* É proibido usar recursos de Python 3.7+. A lista normativa completa está no `AGENTS.md` §2.1.

### 2.2 Banco de dados

* **Somente Oracle Database (CR-002).** O **11gR2** é o piso de compatibilidade, com suporte às versões superiores (12c, 18c, 19c, 21c, 23ai). Todo SQL e DDL deve rodar no 11gR2, mesmo que o servidor seja mais novo.
* **SQL Oracle 11gR2 escrito diretamente** nos repositórios, sem camada de dialeto (§2.7).
* **Charset:** AL32UTF8. Toda coluna textual usa `VARCHAR2(N CHAR)`. O `GFPR` do DEV roda em `WE8ISO8859P15` (Latin-9), que não guarda caracteres fora do Latin-9, como `→`: por isso o texto que o próprio código grava na auditoria usa só ASCII nos separadores (`->`, §4.4; decisão D-H2a, 18/12/2026). Texto livre digitado fora do Latin-9 continua sujeito ao conjunto do banco.
* **Teto de 30 caracteres** para todo identificador, inclusive após a expansão do prefixo (§9).

### 2.3 Conectividade (dependências homologadas pré-instaladas)

| Componente | Versão permitida | Observação |
|---|---|---|
| Driver (Python 3.6) | `python-oracledb 1.x` (`< 2.0`); contingência `cx_Oracle 8.3` | A série 2.x exige Python 3.7+ |
| Driver (Python 3.7 a 3.13) | `python-oracledb 2.x`; contingência `cx_Oracle 8.3` (até 3.10) | — |
| Cliente C (modos Thick e cx_Oracle) | **Oracle Instant Client 19.x** recomendado (Linux ou Unix, conforme o nó) | Conecta do 11.2.0.4 ao 23ai. O IC 21c/23ai não conecta ao 11gR2. Um cliente em todos os nós, inclusive no DEV: o projeto conecta pelo Thick ou pelo cx_Oracle. **Outra versão só avisa** (decisão 10 A, 2026-10-30): WARNING que começa por `cliente Oracle <versao>; o recomendado e o Instant Client 19` (abaixo do 18, o texto acrescenta que não há `call_timeout`) na carga do driver e AVISO no `check_env`; se ela não servir para o banco, o erro aparece na conexão (ex.: o cliente 12.2 do servidor 3067 conecta ao banco 19c). **Abaixo do 18.1** o driver recusa o prazo por chamada (`call_timeout`, `DPI-1050`): a sessão segue sem ele, com o WARNING que começa por `cliente Oracle sem call_timeout (DPI-1050): as chamadas ao banco ficam sem prazo` uma vez por processo (decisão 11 B), e uma chamada que trave fica sem prazo até o TCP desistir (o `SQLNET.EXPIRE_TIME` do servidor e o fencing reduzem o risco) |
| `cryptography` | **não usada** | O projeto não depende da biblioteca `cryptography`. Só o modo Thin do `python-oracledb` precisa dela, e ele fica fora de uso (`driver_mode = thick`) |

**Seleção do driver (CR-002, `[oracle] driver_mode`):**

* **Recomendado: `thick`** (os modelos de `instance/exemplos/` e o DEV já vêm assim). O projeto não usa a biblioteca `cryptography`, e o modo Thin depende dela; com `thick`, o Thin nunca é tentado. Com `auto` num nó sem `cryptography`, a sondagem do Thin falha com `DPY-3016` (WARN) e a cadeia segue para o Thick: funciona, mas registra o aviso a cada subida.

* `auto` (padrão): ordem **Thin → Thick → cx_Oracle**.
  * O modo Thin dispensa o Instant Client, mas só conecta a banco **12.1 ou superior** (no 11gR2 falha com `DPY-3010`).
  * Como o modo do `oracledb` é fixado por processo, a escolha é feita **antes da primeira conexão** por um subprocesso de sondagem (`scripts/probe_driver.py`), um candidato por vez: importa o driver, conecta e executa `SELECT SYSDATE FROM DUAL`. O processo principal inicializa apenas o candidato vencedor. A sondagem conecta com a **conta do papel** que vai conectar (`[oracle] user` do processo; o `health.py` usa a do processo do `--name`, CR-032 D8): o usuário vai no argv do subprocesso (`--user`) e a senha só pela entrada padrão (F9.1d; antes, a sondagem usava sempre o `[oracle]`, e o `health.py` nunca conectava).
  * Erro de **autenticação** (ORA-01017, ORA-28000, ORA-28001, ORA-28002, ORA-28003, ORA-28007 e ORA-28014, ou a mensagem *logon denied*/*account is locked*; `probe_driver._AUTH_ERRORS`) interrompe a cadeia e aborta, para não consumir tentativas de login do usuário no banco. Os demais erros geram WARN e passam ao próximo candidato.
  * Se nenhum candidato conectar, a subida aborta com CRITICAL listando o código de erro de cada tentativa.
  * A senha chega ao subprocesso pela entrada padrão, nunca por argumento ou variável de ambiente.
  * A combinação escolhida é registrada em INFO, exibida pelo `check_env.py` e mantida pelo processo; reconexões a reutilizam e só um reinício refaz a sondagem.
* `thin`, `thick` ou `cx_oracle`: força um único candidato, sem sondagem; falha é fatal.
  * **Servidores corporativos sem `python-oracledb` ou `cryptography` (Python 3.8):** fixe `[oracle] driver_mode = cx_oracle` em `instance/common.ini` (em vez de `auto` ou `thick`), evitando o erro fatal de sondagem `LIBRARY: IMPORT_ERROR` (`thick (LIBRARY: IMPORT_ERROR)`) e os avisos repetidos de `thin`/`thick` a cada subida.
* **Carregamento do Instant Client no Linux/Unix** (Thick e cx_Oracle): o IC deve estar no caminho de bibliotecas **antes** de o processo Python iniciar, via `ldconfig` (preferencial) ou `LD_LIBRARY_PATH` exportado pelos launchers `bin/sss-web.sh` e `bin/sss-scheduler.sh`. Nessas plataformas, `init_oracle_client(lib_dir=...)` não tem efeito e deve ser chamado sem `lib_dir`.
* **Desenvolvimento em macOS:** não suportado (o `oracle_client_lib_dir` saiu no CR-032). Use um container ou uma VM Linux x86_64.
* `src/sss/persistence/db_conn.py` é a **única** porta de acesso ao banco. Ele contém a seleção do driver, o adaptador das diferenças de API entre `oracledb` (Thin/Thick) e `cx_Oracle` (exceções mapeadas por driver e modo para os erros do contrato, tipos de bind, conversão do estilo `:name` para o `paramstyle` do driver, pool e `init_oracle_client`).
* **Toda conexão deve:**
  * usar `autocommit = False`;
  * definir `call_timeout` (`call_timeout_ms` no config);
  * preencher `module`, `action` e `client_identifier` para rastreabilidade pelo DBA (`module='SSS_<PAPEL>'`, ou seja `SSS_WEB`, `SSS_AGENT` ou `SSS_DONO`; `action='INICIO'`, fixo; `client_identifier` = `agent_id` no agente, senão o `[oracle] user`; `db_conn.configure_session`).
* **Reconexão e failover (CR-007, R-12):**
  * Erros de rede e de indisponibilidade descartam a conexão e levam à reconexão. Thick/cx_Oracle: ORA-03113, ORA-03114, ORA-03135, ORA-12541, ORA-12170, ORA-12514, ORA-12528, ORA-12537, ORA-01033, ORA-01034, ORA-01089, ORA-00028, ORA-01012, ORA-02396, ORA-25408 e DPI-1080. Thin: os equivalentes `DPY-*`, como DPY-4011, DPY-6000 e DPY-6005. A lista é mapeada por driver e modo no `db_conn`; um erro de rede fora dela é tratado como erro de operação (ERROR) e investigado.
  * O daemon tenta **uma** reconexão por ciclo, com *backoff* exponencial de 1 s a 60 s contado em prazos do relógio monotônico, **nunca** com `sleep` dentro da operação (orçamento do laço, §8.1). Cada tentativa registra WARN.
  * **Tempo esgotado da chamada** (*call timeout*: DPY-4024 no Thin, DPI-1067 ou ORA-03156 no Thick e no cx_Oracle) é mapeado à parte: `ROLLBACK`, WARN e nova tentativa no ciclo seguinte. É o caso típico de linha travada por uma sessão morta (§8.8).
  * **Conexão com prazo:** a abertura da conexão também respeita `call_timeout_ms` (`tcp_connect_timeout` no Thin; `CONNECT_TIMEOUT` no descritor ou `SQLNET.OUTBOUND_CONNECT_TIMEOUT` no `sqlnet.ora` do cliente, no Thick e no cx_Oracle).
  * **Orçamento da abertura (CR-008, R-17):** com DSN descritor, o pior caso da abertura é `CONNECT_TIMEOUT × (RETRY_COUNT + 1) × endereços` (um endereço por `ADDRESS` da lista, somando as listas). Esse valor precisa ser `<= call_timeout_s`. O `db_conn` calcula a conta a partir do descritor (`CONNECT_TIMEOUT` ausente = `call_timeout_s`; `RETRY_COUNT` ausente = 0) e o agente, o nó web e o `check_env.py` registram WARN `CONEXAO_ACIMA_DO_PRAZO` com o valor quando ela passar; o exemplo do `DEPLOYMENT.md` §5.4 segue a fórmula.
  * **Pool do nó web:** valida a conexão antes do uso depois de 60 s ociosa (`ping_interval`), para descartar sessões perdidas num failover.
  * **Desfecho desconhecido do `COMMIT`** (a conexão cai durante o `COMMIT`): a operação nunca é repetida às cegas. No agente, a varredura própria reconcilia o estado (§8.7); no web, o usuário vê a mensagem de falha e confere o resultado na tela.
  * Exemplos de DSN para RAC e Data Guard (serviço, `FAILOVER`, `RETRY_COUNT`) e o `SQLNET.EXPIRE_TIME` do servidor ficam no `docs/DEPLOYMENT.md`.

### 2.4 Frontend

* HTML5, **Bootstrap 5.3.8** e JavaScript próprio, sem framework (o Alpine.js saiu no CR-021, `docs/architecture/CR-021-no-web2py-no-alpine.md`), servidos exclusivamente de `src/sss/web/static/` com fontes locais.
* **Identidade visual**, aplicada pelos tokens de `src/sss/web/static/css/sss.css`:
  * **Cores:** Roxo Vivo `#5f0684` (ações primárias, links, cabeçalho), Azul Esverdeado `#4daf9a` (destaques, item ativo, faixa do cabeçalho) e Amarelo `#faba00` (avisos e faixa de ambiente). As variações claras e escuras do manual são usadas no modo escuro e nos estados de passar o mouse e de clique.
  * **Contraste:** todo par texto/fundo atende WCAG AA (≥ 4,5:1, verificado por `tests/architecture/test_color_contrast.py`). Por isso o Azul Esverdeado nunca é cor de texto sobre fundo claro (contraste de 2,6:1).
  * **Tipografia:** Montserrat (OFL 1.1), em arquivos `woff2` locais em `src/sss/web/static/fonts/montserrat/`, com a licença junto. A Cocomat Light do manual é comercial e não está disponível; os títulos usam Montserrat.
  * **Formas:** cantos levemente arredondados (`--sss-radius: 8px`) e ícones com traço arredondado.
  * **Logo:** a logo oficial não é desenhada nem aproximada (o manual proíbe distorção). Ela só entra quando houver os arquivos oficiais.
* Não há CDN, Google Fonts nem `@import` remoto.
* **Componentes (CR-021, D7):** um componente é um elemento com `data-component="<nome>"`, montado uma vez no `DOMContentLoaded` pela fábrica registrada com `SSS.component(nome, fábrica)` em `src/sss/web/static/js/app/` (base em `src/sss/web/static/js/app/dom.js`). Os eventos chegam por delegação (`data-action`), os elementos por `data-ref` (e, dentro de um item copiado de um `<template>`, por `data-part`) e o texto só por `textContent`. Não há expressão no HTML, estado reativo nem `innerHTML`. Os modais são do Bootstrap, abertos e fechados por classe pelo `SSS.modal`, sem o JavaScript do Bootstrap. Campo que aparece conforme uma escolha declara em `data-types` os valores em que aparece (regra de agendamento).

#### 2.4.1 Contrato de responsividade

* **Larguras suportadas:** de 360 px (celular) a 1440 px ou mais (desktop), usando os breakpoints do Bootstrap 5.3.8.
* **Sem rolagem horizontal da página:** em 360, 414, 768, 1024 e 1440 px, nenhuma página pode ficar mais larga que a tela (`scrollWidth <= clientWidth` no documento). Tabelas largas rolam dentro do próprio quadro (`.table-responsive`), e caminhos e chaves longos em fonte monoespaçada (`code`, `.sss-mono`) quebram a linha fora das tabelas (`overflow-wrap: anywhere`; H7, `CT-46`).
* **Conteúdo largo rola dentro do próprio container:**
  * tabelas ficam dentro de `.table-responsive`, que é posicionado para conter filhos absolutos, como o `.visually-hidden` dos badges;
  * logs e comandos ficam em `<pre>` com `white-space: pre-wrap` e rolagem própria.
* **Texto sem ponto de quebra** (caminhos, identificadores, argv) usa `overflow-wrap: anywhere`. Colunas flexíveis de grid usam `minmax(0, 1fr)`, nunca `1fr` puro.
* **Barras de ações e de filtros** usam `flex-wrap`: nenhum botão ou campo fica fora da área visível.
* **Verificação:** toda tela nova ou alterada é conferida nas cinco larguras acima antes da entrega, no DevTools ou com Playwright local. O Playwright fica fora do repositório (AGENTS §2.2).

#### 2.4.2 Linguagem clara (CR-004)

**Público de referência:** qualquer pessoa precisa entender a tela sem treinamento. A régua é **uma criança de 10 anos** que sabe ler: ela deve conseguir responder sozinha "o que eu posso fazer aqui?", "o que está acontecendo?" e "o que eu faço agora?".

Regras para todo texto de interface (rótulos, títulos, mensagens, modais e ajuda):

1. **Frases curtas e diretas**, em português, na voz do sistema falando com o usuário ("Você pode…", "Vamos rodar…"). Nada de jargão sem explicação.
2. **Termo técnico sempre explicado no lugar:** na primeira vez que aparece numa tela (ticket, ambiente, script, agendamento, perfil), vem acompanhado de uma explicação curta no texto de ajuda do campo ou do título. Exemplos:
   * "Ticket: o pedido para rodar um script";
   * "Ambiente: onde o script vai rodar (por exemplo, produção ou homologação)";
   * "Agendamento: uma regra que pede para rodar um script sozinho, de tempos em tempos".
3. **Situação do ticket com nomes simples** (tabela do §5.2.1). O código técnico (`FAILED`, `TIMEOUT`) aparece só como informação secundária no detalhe, para o suporte.
4. **Toda mensagem de erro tem duas partes:** *o que aconteceu* e *o que fazer agora*, nesta ordem e na mesma caixa. As mensagens-padrão estão na tabela abaixo; mensagens de campo dizem o formato esperado **com um exemplo** ("Use o formato AAAA-MM-DD, por exemplo 2026-10-16").
5. **Nunca** mostrar detalhe técnico (ORA-, stack trace, SQL); essa regra continua valendo (AGENTS §3.1). O caminho do script (`path_file`) não é detalhe técnico oculto: aparece para todos que veem o script ou o ticket (CR-005, D8).
6. **Cor nunca é o único sinal:** status e avisos têm sempre ícone **e** texto, além da cor (contraste AA, §2.4).

**Mensagens-padrão** (texto exato; `{…}` é preenchido pelo servidor):

| Situação | O que aconteceu | O que fazer agora |
|---|---|---|
| Sem permissão (403) | "Você não tem permissão para abrir esta página." | "Veja em **O que eu posso fazer** o que já está liberado para você, ou peça acesso ao administrador." |
| Não encontrado (404) | "Não encontramos o que você procurou." | "Confira o número ou volte para a lista." |
| Falha interna (500) e falha de infraestrutura | "Algo deu errado do nosso lado." | "Tente de novo em alguns minutos. Se continuar, avise o suporte e informe o horário." |
| Conflito de edição | "Outra pessoa mudou este registro enquanto você editava." | "Recarregue a página para ver a versão nova e faça a sua alteração de novo." |
| Sessão expirada | "Você ficou um tempo sem usar o sistema e saiu por segurança." | "Entre de novo." |
| Login ou senha incorretos | "Usuário ou senha incorretos." | "Confira o que digitou e tente de novo." |
| Conta bloqueada | "Houve muitas tentativas com a senha errada." | "Espere {minutos} minutos ou peça ao administrador para desbloquear." |
| Formulário com erro | "Alguns campos precisam de correção." | "Os campos estão marcados em vermelho, com a explicação embaixo de cada um." |
| Último administrador | "Não pode ficar sem nenhum administrador ativo." | "Antes, dê acesso de administrador a outra pessoa." |
| Só administrador, usuários (CR-008, E1) | "Só um administrador pode alterar um usuário administrador ou dar o perfil de administrador." | "Peça a um administrador." |
| Só administrador, perfis (CR-008, E1) | "Só um administrador pode alterar um perfil de administrador, mudar o seu próprio perfil ou marcar um perfil como administrador." | "Peça a um administrador." |
| Sessão no tempo máximo (CR-008, E2) | "A sua sessão chegou ao tempo máximo e foi encerrada por segurança." | "Entre de novo." |

#### 2.4.3 Mapa de telas

> **CR-043 concluído (documentos em HTML, 18/12/2026):** a especificação, agora histórico, está em `docs/architecture/CR-043-docs-html.md`. Ele acrescentou a seção AJUDA no menu, com o manual do usuário (`docs/manual/MANUAL_DO_USUARIO.md`) para todo usuário autenticado e o `README.md` e o `AGENTS.md` para quem tem a funcionalidade nova `VIEW_TECH_DOCS` (20ª, só no `ADMINISTRADOR` no seed), convertidos sob demanda por um conversor próprio só com stdlib, com lista fechada de arquivos, escape estrito e cache em memória. Os bancos já criados recebem a funcionalidade por um script aditivo (`05_add_view_tech_docs`, decisão D-M1). As telas abaixo, a funcionalidade (§4.3.D) e o aditivo (§11.1) valem; o caso de homologação é o `CT-40` (`docs/HOMOLOGATION_RUNBOOK.md`), e o manual do usuário explica a leitura na seção 6.4.

> **CR-044 concluído (imagens no manual, 19/12/2026):** especificação, agora histórico, em `docs/architecture/CR-044-manual-images.md` (decisões D-I1 a D-I5). As capturas da homologação citadas pelo manual do usuário vão para `docs/manual/img/` e passam a aparecer também na tela, por uma rota nova `docs/image/<nome>` (mesma regra de acesso do manual). Até cada fase entrar, vale o CR-043: a imagem do Markdown vira o texto alternativo, e este README descreve o código atual. **Desde a fase I3**, o manual traz, depois da primeira citação de cada figura, a captura (`docs/manual/img/`, atualmente 107 imagens da rodada oficial de 24/12/2026) e a legenda `Figura N`, mantidas pela ferramenta `dev/others/homologation/tools/manual/sync_manual_images.py` (`docs/HOMOLOGATION_RUNBOOK.md` §13). **Desde a fase I4**, o `CT-40` confere as imagens na tela e a rota; ensaio do `CT-40` no DEV do 3067 em 19/12/2026 (pacote `2612191828`, `PREPARO CT-40 ENCERRAMENTO`: 11/11, 52/52 e 4/4; `evidence_20261219_3067_dev_cr044`).

Todas as telas, quem pode abrir cada uma e para que servem. Telas marcadas com **(CR-004)** são novas ou mudam no CR-004.

| Tela | Rota | Quem pode abrir | Para que serve |
|---|---|---|---|
| Entrar | `default/login` | Todos | Entrar no sistema |
| Painel inicial | `default/index` | Logado | Resumo do que importa para o seu perfil (§13) |
| Minha senha | `default/my_password` | Logado | Trocar a própria senha (§4.2) |
| **O que eu posso fazer** (CR-004) | `default/permissions` | Logado | Ver o que o seu perfil libera e por que algo não aparece (§4.3.E) |
| **Rodar um script** (CR-004) | `tickets/catalog` | `EXEC_SCRIPT` | Escolher o script que você quer rodar e onde, com as perguntas que ele faz e como foi a última vez (§5.8). É a entrada do disparo e o único item de menu para rodar |
| **Histórico do script** (CR-004) | `tickets/history/<script_id>` | `EXEC_SCRIPT` | Ver como o script se saiu nos últimos 30 dias (§5.8) |
| Disparar script | `tickets/new` | `EXEC_SCRIPT` | Escolher o ambiente, responder às perguntas e pedir para rodar agora ou num horário (§5.4, **CR-004**: resumo em frase e exemplos). Abre a partir de Rodar um script; sem script, redireciona para lá (CR-017b) |
| Tickets | `tickets/index` | `EXEC_SCRIPT` ou `VIEW_LOGS` | Acompanhar os pedidos e o que está rodando (§4.3.C). No menu Operação, o item "Tickets" aparece com qualquer uma das duas (CR-017) |
| Detalhe do ticket | `tickets/detail/<id>` | Quem pode ver o ticket | Saber o que aconteceu, ver o log, cancelar ou repetir (§5.7, **CR-004**: frase-resumo e etapas). Ticket de um passo de grupo mostra "Grupo de execução: Passo X de Y do grupo Z (execução #N)", com link para a execução (CR-042 G5, §5.14) |
| **Execuções de Grupos** (CR-042 G5) | `exec_groups/index`, `run/<id>`, `view/<id>`, `cancel`, `resume` | `EXEC_SCRIPT` ou `VIEW_LOGS` (lista e detalhe); `EXEC_SCRIPT` (disparar e retomar) | Disparar um grupo de execução e acompanhar as execuções (§5.14). Item "Execuções de Grupos" do menu Operação, com qualquer uma das duas funcionalidades, como Tickets. A lista mostra os grupos que o usuário pode disparar (ativos, com passos e `can_execute` em todos) e as execuções no escopo dele, com situação, "passo X de Y", solicitante e datas, em páginas e com filtro por situação. `run` mostra os passos e a prioridade (GET) e dispara (POST); `view` mostra cada passo com a situação, o ticket e o log, e os botões Cancelar e Retomar quando cabem. Execução fora do escopo: 404 |
| **Saída do ticket** (CR-012 / Fase 3) | `tickets/output/<id>`, `tickets/output_file/<id>?name=<nome>` | Quem pode ler o log do ticket | Baixar em streaming o zip ou um arquivo da pasta de saída em disco compartilhado (§8.13) |
| **Saídas** (CR-020a / Fase 3) | `outputs/index`, `files`, `download_zip`, `download_file` | `DOWNLOAD_OUTPUT` | Navegar pelas saídas dos tickets em disco compartilhado e baixar o zip em streaming ou um arquivo (§5.9) |
| **Upload** (Fase 2) | `upload/index`, `mkdir`, `send`, `download`, `download_zip`, `delete` | `UPLOAD_ACCESS` | Explorador de arquivos em disco nos diretórios ativos cadastrados em `tbsss_upload_dirs`, sem BLOB e sem vínculo por script (§5.10) |
| **Entradas de Scripts** | `inputs/index`, `mkdir`, `send`, `download`, `download_zip`, `delete` | `SCRIPT_INPUT_ACCESS` | Explorador de arquivos em disco na pasta exclusiva `<input_base_dir>/script_<id>/` dos scripts ativos liberados ao perfil, com envio atômico, pastas, download individual/`.zip` e exclusão (§5.10.1) |
| Agendamentos | `schedules/index`, `form` | `MANAGE_SCHEDULES` | Criar e cuidar das regras que rodam sozinhas (§7.6) |
| **Agenda** (CR-004) | `schedules/agenda` | `MANAGE_SCHEDULES` | Ver o que vai rodar hoje e nos próximos 7 dias (§7.7). Item próprio no menu Operação (CR-017c) |
| Ambientes | `admin_environments/*` | `MANAGE_ENVIRONMENTS` | Cadastrar onde os scripts rodam |
| **Grupos de Execução** (CR-042 G4) | `admin_exec_groups/index`, `form/<id>`, `save`, `step_form/<id>`, `save_step`, `step_up`, `step_down`, `step_remove`, `toggle_active` | `MANAGE_EXEC_GROUPS` | Cadastrar grupos de scripts que rodam em sequência, cada passo no seu ambiente (`tbsss_exec_groups` e `tbsss_exec_group_steps`, §10). A lista mostra nome, descrição, número de passos, situação e a última execução. O formulário do grupo edita só o cabeçalho (nome e descrição) e mostra a tabela de passos, com Editar, Subir, Descer e Remover (este com confirmação); a inclusão volta ao formulário para os passos. Cada passo tem o seu formulário em etapas (decisão D-G11): script ativo, ambiente ativo e homologado (pulada com um ambiente só), o que fazer se o passo falhar (parar ou continuar) e as respostas fixas, com o mesmo questionário dos agendamentos; "Trocar script" e "Trocar ambiente" refazem a escolha (`choose=script` ou `choose=environment`). Resposta sigilosa nunca volta à tela: aparece como `******`, e deixada em branco mantém o valor salvo do mesmo script. Quem cadastra não precisa poder rodar os scripts (D-G4). Toda gravação, a mudança de ordem, a remoção e a desativação (`toggle_active`, decisão D-G12) usam a versão do grupo inteiro; com execução em andamento, tudo é permitido, com o aviso "Este grupo tem uma execução em andamento (#N). A mudança vale para a próxima execução." (D-G8). Grupo nunca é apagado. Audita `CREATE`, `UPDATE`, `DEACTIVATE` e `ACTIVATE` (§4.4), e a Auditoria leva ao formulário do grupo |
| **Agentes por Ambiente** (Etapa 2) | `admin_agent_envs/index`, `form/<id>`, `save` | `MANAGE_AGENT_ENVS` | Definir, por ambiente, quais agentes o atendem (`tbsss_agent_envs`, §10). A lista mostra a situação de cada agente lida de `tbsss_agents` (ativo, parado ou nunca subiu) e os agentes que subiram sem ambiente. O formulário marca os vinculados e aceita códigos `agente*` livres, com sugestões dos agentes conhecidos por `<datalist>`. Tem versão otimista própria (a lista lida), não altera os `updated_*` do ambiente e audita `AGENT_ENVS_UPDATE` no ambiente com `agents: antes -> depois`; salvar sem mudança não audita |
| **Diretórios de Upload** (Fase 2) | `admin_upload_dirs/*` | `MANAGE_UPLOAD_DIRS` | Cadastrar e governar os diretórios físicos de Upload (`tbsss_upload_dirs`), validando `CODE`, existência física e permissões de SO (§5.11) |
| Perfis e permissões | `admin_profiles/*` | `MANAGE_PROFILES` | Definir o que cada perfil pode fazer (§4.3.B.1) |
| **Quem pode o quê** (CR-004) | `admin_profiles/who_can` | `MANAGE_PROFILES` | Descobrir quem pode rodar um script ou usar um ambiente (§4.3.B.2) |
| Usuários | `admin_users/*` | `MANAGE_USERS` | Cadastrar pessoas, senhas e bloqueios |
| Parâmetros | `admin_parameters/*` | `MANAGE_PARAMETERS` | Cadastrar as perguntas que os scripts fazem (§6.2) |
| Scripts | `admin_scripts/*` | `MANAGE_SCRIPTS` | Cadastrar scripts, onde podem rodar e que perguntas fazem (§8.5). O quadro "Quem pode rodar" (CR-017d) saiu da edição no fd43cae (06/11/2026), substituído pelas associações diretas no cadastro; a conta por script fica em "Quem pode o quê" (§4.3.B.2) |
| **Arquivos de Scripts** | `script_files/*` | `MANAGE_SCRIPT_FILES` | Gerenciar arquivos, pastas, links simbólicos e backups (`.bkp/`) em `scripts_ambiente/` direto pela Web, com visualização até 512 KiB, vínculo ao catálogo e proteção de exclusão contra scripts ativos (§5.12) |
| **Configurações** (CR-040) | `admin_settings/index`, `form/<escopo>/<chave>`, `save`, `reset` | `MANAGE_SETTINGS` | Ajustar os parâmetros do sistema guardados no banco (`tbsss_settings`, §10). A lista mostra **todos** os parâmetros do catálogo, agrupados em Global, cada agente conhecido e cada nó web (o atual e os que já têm valor), com nome simples, descrição, chave técnica, padrão do sistema, valor em vigor, situação ("Não configurado: segue o padrão do sistema (…)" ou "Configurado", com quem alterou e quando), faixa aceita e "Vale a partir de". Um campo abre os parâmetros de outro código `agente*` ou `web*`, antes da primeira subida inclusive. O formulário mostra o padrão ao lado do campo (escolha fechada no `enum` e no `bool`); "Voltar ao padrão" apaga o valor e diz o que passa a valer. Valida pela função única do catálogo, tem versão otimista própria (o valor lido ou a ausência dele) e audita `SETTINGS_UPDATE` (§4.4); gravar o mesmo valor não audita. O quadro "Arquivos", só de leitura, mostra os caminhos do `[storage]`, o `[oracle]` sem senha, o `[web] allowed_origins` do nó atual e o `script_base_dir` publicado por cada agente. Desde a fase C5 do CR-040, os processos leem estes valores sem reiniciar: o agente a cada ciclo e o web com cache de 30 segundos (§8.12) |
| Auditoria | `audit/index` | `VIEW_AUDIT` | Ver quem fez o quê e quando (§4.4) |
| Agentes | `audit/agents` | `VIEW_AUDIT` | Ver se os servidores que rodam os scripts estão bem (§13). Item próprio no menu Operação; a Auditoria não tem mais abas (CR-017c) |
| **Manual do usuário** (CR-043) | `docs/manual` | Logado | Ler o manual do usuário (`docs/manual/MANUAL_DO_USUARIO.md`) em HTML, com sumário, a data da última alteração do arquivo e as capturas da homologação citadas (CR-044). Item "Manual do usuário" da seção AJUDA do menu, que todo usuário autenticado vê. Só `GET`/`HEAD` (outro método, 405); não grava nem audita |
| **Imagem do manual** (CR-044, I2) | `docs/image/<nome>` | Logado | Uma captura da homologação citada pelo manual do usuário (`docs/manual/img/`), mostrada dentro da página do manual. Só `GET`/`HEAD` (outro método, 405); mesma regra de acesso do manual. Só PNG com nome `^[A-Za-z0-9_-]{1,60}\.png$`, arquivo regular, sem link simbólico, dentro da pasta (inclusive a pasta dentro da raiz) e até 2 MiB; o resto dá 404 com WARN, sem o caminho na tela. Resposta em fluxo do disco, `image/png`, `Content-Length`, `nosniff` e `Cache-Control: private, max-age=3600`. Não grava nem audita |
| **Documentação técnica** (CR-043) | `docs/readme`, `docs/agents` | `VIEW_TECH_DOCS` | Ler o `README.md` e o `AGENTS.md` em HTML. O item "Documentação técnica" da seção AJUDA abre o README; a barra da página leva aos outros documentos que o usuário pode abrir. Sem a funcionalidade, 403 com WARN; arquivo recusado (ausente, fora da raiz, não regular, oculto ou acima de 10 MiB), 404 com WARN. A página mostra o arquivo da versão instalada, relido no pedido seguinte a uma troca (cache por data, tamanho e inode) |

As telas novas do CR-004 são **somente de consulta**: não gravam nada, não auditam e usam `GET`. Elas seguem os mesmos guardas, o mesmo escopo de ambiente e o §2.4.1.

### 2.5 Backend de dados (estratégia UI-first)

* Toda persistência passa por **contratos de repositório** em `src/sss/persistence/contracts/repo_*.py`: classes abstratas por agregado, sem SQL.
* O contrato tem duas implementações, escolhidas pela `src/sss/persistence/repo_factory.py`. **A aplicação usa sempre o Oracle** do `[oracle]` do config: o owner vem do config; o prefixo físico é fixo por ambiente (`tbsdev_` ou `tbsprd_`, §9.1). A chave `[app] data_backend` foi removida no F7.3, e um config que ainda a tenha só gera aviso para apagar a linha (CR-036, D6; o processo usa o Oracle). O FAKE só existe quando um **teste** o injeta pelo gancho `repo_factory.configure(...)`, e só onde a pasta `dev/` existe (o repositório; o pacote não a leva, CR-032 D11):

| Backend | Uso | Implementação |
|---|---|---|
| `FAKE` | Só testes automáticos sem banco, por injeção (`repo_factory.configure`) | `src/sss/persistence/fake/`: memória do processo, seed determinístico e `threading.Lock` por agregado. O `repo_factory` só o importa quando o FAKE é ligado, porque o pacote de implantação não o leva (§12.2; F9.1d) |
| `ORACLE` | A aplicação, em DEV, HML e PROD | `src/sss/persistence/oracle/` (§2.7): único local com SQL; conexões pelo pool do processo (`db_conn.pool`, fechado no `atexit`) |

* Os controllers e services **não sabem** qual backend está ativo.
* **Paridade obrigatória:** o FAKE emula a semântica do Oracle que o código consome. Isso inclui `UPDATE` condicional com `rowcount` (transição perdida gera `RepoConflict`), unicidade (`RepoViolation`), `ON DELETE CASCADE`, triggers de imutabilidade, paginação e ordenação idênticas. Também inclui:
  * **chaves estrangeiras e NOT NULL:** inclusões de ticket e agendamento com script, ambiente (nome), solicitante (login) ou usuário inexistente geram `RepoViolation` com o nome da FK do §10;
  * **limites de coluna** que o código grava, por exemplo `actor` (40) e `detail` (1.000) da auditoria;
  * **unicidade da ocorrência** de agendamento nos tickets (`ix_tbsss_tck_occur`, CR-007, R-27) e o **`total` limitado** das listagens (10.001, §10, R-29);
  * a **linha de controle** (`tbsss_control`, tabela 16) com a versão do esquema do código (`sql_ident.SCHEMA_VERSION`, CR-007, D4);
  * **colunas de registro (CR-006):** `created_*` na inclusão e `updated_*` só nas alterações de negócio (§10), com `store.now()` no lugar do `SYSDATE`. Gravação sem ator é recusada com `RepoViolation`, como no Oracle;
  * **comparação de texto** idêntica à do Oracle: UKs diferenciam maiúsculas de minúsculas;
  * **configurações (`tbsss_settings`, CR-040):** valor vazio é recusado como o `NOT NULL` do Oracle (onde `''` é `NULL`), e a inclusão concorrente da mesma chave, que no Oracle esbarra na UK `uk_tbsss_stg_scope_key`, é um `RepoConflict`, como a versão otimista;
  * **cascatas** (`ON DELETE CASCADE` e `SET NULL` do §10): o contrato não expõe exclusão de registros mestres (só a limpeza manual do §11.3, por SQL, apaga linhas). Por isso, não há cascata a emular no FAKE; a parte Oracle do `test_repo_contract.py` (`tests/integration/oracle/test_repo_contract_oracle.py`) as cobre (F7.3), com `DELETE` direto no teste.
* **Seed do FAKE coerente com as regras de negócio:** ele também serve de demonstração na homologação e precisa respeitar as regras:
  * funcionalidades com os nomes do §4.3.D;
  * nenhum parâmetro de senha ou credencial (§6.5); o exemplo sensível é um dado pessoal, como um documento;
  * prioridade 1 só em tickets de solicitante admin;
  * snapshot compatível com o script e os vínculos de cada ticket;
  * `created_at` nunca no futuro;
  * colunas de registro coerentes com o §10 (CR-006): `created_by = 'SYSTEM:seed'` nos cadastros e vínculos; `SYSTEM:<codigo>` nos agentes; nos tickets, o login do solicitante (manual) ou `SYSTEM:<agente>` (desdobro); `updated_*` preenchidos só onde o estado do seed implica uma alteração (ticket fora de `PENDING`, regra pausada, registro inativo), sempre entre o `created_at` e o momento atual;
  * `next_run_at` calculada pelo `recurrence.py`, alinhada ao minuto e à regra;
  * `params_json` com as respostas resolvidas completas (§7.6).
* **Relógio do FAKE:** `store.now()` (hora local sem microssegundos) simula o `SYSDATE` e é o único uso permitido de `datetime.now()` (AGENTS §6).
* **Simulação de execução no FAKE (somente DEV):** não há daemon. Um ticket `RUNNING` do seed avança e termina quando o log é lido pelo visualizador (`_simular_log`); a finalização simulada grava `updated_*` com `SYSTEM:<agente>` do ticket (§10). Isso é só demonstração e não tem equivalente no Oracle.
* **Leituras leves de tickets (F7.3 / Fase 5), nos dois backends:**
  * `RepoTickets.list` nunca devolve `submitted_params`.
  * `RepoTickets.get` devolve o `submitted_params` (`VARCHAR2(4000 CHAR)`, o snapshot que o detalhe mostra). Os logs de execução são lidos diretamente do disco compartilhado via `log_area.py` e `TicketService.read_log`/`log_chunks` (AGENTS §4.13, §8.10).
* **Exceção documentada (F7.3, AGENDAMENTOS):** `RepoSchedules.list` traz o `params_json` (`VARCHAR2(4000 CHAR)` com as respostas da regra), porque o service avalia cada regra com ele (tela de regras e Agenda). Ler por `get` faria uma consulta por regra ativa. Nenhuma listagem traz `submitted_params` de ticket.
* **Grupos de execução (CR-042, fase G2):** dois agregados novos, `exec_groups` (`contracts/repo_exec_groups.py`: `list`, `get`, `insert`, `update`) e `group_runs` (`contracts/repo_group_runs.py`: `create`, `get`, `list`, `running_for_group`, `last_by_group`, `by_ticket`, `request_cancel`, `resume`), com as regras das colunas validadas no contrato e usadas pelos dois backends.
  * **Cadastro:** os passos são numerados de 1 em diante, na ordem da lista recebida, e gravados por diferença na ordem: o passo igual fica como está (com o `created_*` original), o diferente é alterado, o novo é incluído e o que sobra é excluído. A versão otimista compara o `expected` campo a campo e a lista de passos inteira, com a linha do grupo travada (`FOR UPDATE WAIT 5`). Ativar e desativar são um `update` de `active`; não há exclusão.
  * **Disparo, cancelamento e retomada:** cada um numa transação só, que trava o grupo ou a execução e grava o ticket do passo pelo repositório de tickets **na mesma conexão** (auxiliares internos `_insert_ticket` e `_cancel_ticket` do `RepoTicketsOracle`, sem `COMMIT` próprio), com as auditorias do ticket (`TICKET_CREATE`, `TICKET_RERUN`, `TICKET_CANCEL`) e do grupo (`GROUP_RUN_*`, §4.4). A segunda execução `RUNNING` do grupo esbarra no índice único `ix_tbsss_grn_run` (D-G3) e vira `RepoViolation` com esse nome, sem gravar nada. No FAKE, que não tem `ROLLBACK`, tudo é conferido antes da primeira gravação.
  * **Leituras:** nenhuma devolve o `submitted_params` dos passos (snapshot com valores sigilosos, AGENTS §4.13). A lista de execuções aplica a visibilidade do CR-042 §9 como um **OU**: as que o usuário disparou, ou aquelas em que **todos** os passos estão no escopo de ambientes dele (`environment_scope` `None` vê todas). É diferente da lista de tickets, em que o escopo e o solicitante se somam.
  * O avanço pelo agente (D-G2, fase G6) fica no repositório interno `oracle/scheduler_group_runs.py`, fora do contrato da UI e sem FAKE, como o do desdobro (§8.1); a decisão da tabela de estados (`advance_decision`) e o detalhe da auditoria (`finish_detail`) ficam no contrato.
  * **Serviço do cadastro (fase G3, D-G11):** `services/admin_exec_groups_service.py`, só com `MANAGE_EXEC_GROUPS` (D-G4: quem cadastra não precisa de `can_execute` nos passos). Os passos são editados **um por vez**: `save` grava o cabeçalho (nome e descrição; a inclusão cria o grupo sem passos), `save_step` inclui no fim ou altera um passo, `move_step` e `remove_step` trocam de ordem e removem renumerando, e `toggle_active` desativa e reativa. O formulário do passo (`step_form`) vai em etapas, como nos agendamentos: script ativo, ambiente ativo e homologado (direto ao questionário quando só há um) e respostas fixas, com o questionário do disparo (`TicketService.questionnaire_fields`, sem a autorização de disparo). As respostas são compiladas no cadastro (`params_compiler.compile_snapshot`) para recusar o que falharia no disparo; sigilosa deixada vazia mantém o valor salvo do mesmo script e nunca volta ao HTML. Toda gravação usa a versão do grupo inteiro (sha256 do cabeçalho e dos passos, sigilosas pelo marcador), e o grupo com execução `RUNNING` mostra o aviso da D-G8.
* **Concorrência das transições no FAKE:** as transições web de ticket rodam sob o lock do agregado, então o FAKE nunca chega a perder uma corrida. O tratamento de `rowcount = 0` (`RepoConflict`) nessas transições só é exercitado pela parte Oracle do `test_repo_contract.py` (`tests/integration/oracle/test_repo_contract_oracle.py`, F7.3).
* **Exceções de contrato** (`src/sss/persistence/repo_errors.py`): `RepoError`, `RepoNotFound`, `RepoConflict`, `RepoViolation` e `RepoUnavailable`.
  * `RepoViolation.constraint` traz o **nome lógico**, sempre com `tbsss_` (`sql_ident.LOGICAL_PREFIX`), qualquer que seja o prefixo físico: o Oracle devolve no `ORA-` o nome físico (`uk_tbsdev_env_name`), e `translate_oracle_error` o leva a `uk_tbsss_env_name` (`sql_ident.logical_object_name`); `constraint_name`/`trigger_name` dos repositórios já montam o nome lógico. Regras de aplicação (`sss_*`) passam iguais. É o nome que os serviços de cadastro traduzem para o campo, no FAKE e no Oracle (batimento de 30/10/2026: antes, com `ssdev_` ou `s3dev_`, o nome repetido caía na mensagem genérica).
* A bateria de `tests/unit/persistence/test_repo_contract.py` roda contra o FAKE. A parte Oracle (`tests/integration/oracle/test_repo_contract_oracle.py`, CR-022b1) herda as mesmas classes e só executa com `SSS_TEST_ORACLE=1` (abaixo).
* **Testes Oracle reais: uma chave só, `SSS_TEST_ORACLE=1`** (`tests/support/_oracle_test_support.py`).
  * **Origem dos parâmetros:** owner, DSN e conta vêm da configuração do `agente0001` do DEV (`instance/agente0001/config.ini`, com o `[oracle]` do `instance/common.ini`, CR-032 D18), a mesma da aplicação, e o prefixo é o fixo do ambiente (`tbsdev_` no DEV, §9.1); a senha vem do `instance/secrets.cfg` único (CR-032, D14), que no DEV tem também `[web] cookie_key`, para a bateria conectar como web. Nada é repetido em variáveis de ambiente.
  * **Banco compartilhado com o 3067 (decisão 18):** o `tbsdev_` do `openrisow` no `GFPR`, usado pela bateria Oracle local (`make test-oracle`) e pela homologação local, é o DEV do servidor 3067. Por isso, as duas só rodam com o DEV do 3067 parado, ou enquanto ele estiver no código antigo (`s3dev_`). Recriar o `tbsdev_` só com o 3067 avisado.
  * **Recusas antes de qualquer conexão:** sem a chave, os testes de banco ficam pulados (`NÃO TESTADO`). Fora do repositório (sem a pasta `dev/`, CR-032), ou com `[oracle] dsn`/`owner` inválidos, a execução é recusada. As variáveis da versão anterior (`SSS_TEST_DSN`, `SSS_TEST_OWNER`, `SSS_TEST_CONFIG`, `SSS_TEST_SCHEMA_DISPOSABLE`, `SSS_TEST_SCHEMA_COMPARTILHADO`) também são recusadas pelos testes, para não serem ignoradas em silêncio (o `init_db` sem `--real-schema` ainda usa três delas para reconhecer o esquema descartável, §11.1).
  * **A partir do F7, aplicação e validações usam as tabelas reais** do owner do config, com o prefixo fixo do ambiente (§9.1). O FAKE fica só como dublê dos testes automáticos sem banco (os casos que dá para mockar). Desde o fim do F7.3, a aplicação não tem mais `data_backend`: é sempre Oracle.
  * **Modo deduzido do owner:**
    * **Descartável** (owner `SSS_TEST_*`): owner dedicado e conta de teste diferente do owner.
    * **Compartilhado** (qualquer outro owner): para um owner existente, onde não há permissão para criar outro (ex.: `openrisow` no `GFPR`).
      * A conta pode ser o próprio owner, mas o esquema SSS tem de estar implantado na versão do código (`tbsss_control.schema_version = sql_ident.SCHEMA_VERSION`).
      * Os testes gravam só registros próprios (nomes `TST_`/`tst_`, IDs das sequences) e nunca alteram os que já existem.
      * A limpeza remove só os IDs criados pelo teste, sem `DROP` nem `TRUNCATE`; limpeza incompleta falha o teste e lista os IDs que sobraram.
      * Os únicos efeitos permanentes são o avanço das sequences e as linhas de auditoria de testes que passam `audit=` (a auditoria só recebe inclusões; só a limpeza manual do §11.3 remove linhas).
      * **Exceção (F7.3):** algumas operações sempre auditam (`create` e `request_cancel` de tickets, as gravações e a pausa de agendamentos, o `end_sessions` de usuários). Por isso, só no modo compartilhado, a limpeza apaga a auditoria **dos próprios registros do teste**: `entity` da tabela (`tbsss_tickets`, `tbsss_schedules` ou `tbsss_users`) e `entity_id` entre os IDs criados pelo teste. Nenhuma outra linha de auditoria é tocada.
  * **Bateria integrada contra o Oracle (`tests/integration/oracle/test_repo_contract_oracle.py`, com as classes de `test_repo_contract.py`):** roda com a mesma chave `SSS_TEST_ORACLE=1`; o gate `SSS_TEST_ORACLE_INTEGRATED` saiu depois do 5º agregado. Cada teste cria a própria massa pelos repositórios (classe `_Fixtures`: ambientes, perfil, usuários, parâmetros, script, agendamento e tickets com sufixo único) e não usa nomes nem IDs do seed.
    * A auditoria é conferida pela `entity` e pelo `entity_id` do próprio registro, e o nome das constraints conferido é o lógico (`tbsss_`, `sql_ident.LOGICAL_PREFIX`), qualquer que seja o prefixo físico do ambiente.
    * O `tearDown` remove só os IDs criados, em ordem de dependência (e, no modo compartilhado, a auditoria deles).
    * A proteção do **último administrador** só é exercida no FAKE e com owner descartável (`SSS_TEST_*`): num owner compartilhado há administradores reais, e a classe fica pulada com o motivo.
* **DEV igual ao PROD (CR-032, D11):**
  * Não há `[app] sss_env`: a linha antiga só gera aviso (`sss_config.IGNORED_KEYS`), e nenhum código decide comportamento pelo ambiente, salvo o prefixo físico das tabelas (§9.1). **Exceção explícita ao D11:** o ambiente vem de `sss_config.install_env()`: `SSS_ENV`, senão `SSS_INSTALL_TYPE`, senão a pasta `<TIPO>` acima da raiz, e o prefixo de `sss_config.table_prefix()`, que usa `sql_ident.default_prefix(env)`; só `PROD` dá `tbsprd_`, qualquer outro valor dá `tbsdev_`. `SSS_ENV` e `SSS_INSTALL_TYPE` são só para testes: nas instalações, o tipo vem da pasta `<TIPO>` (não defina as duas no crontab nem nos launchers). A chave `[oracle] table_prefix` é ignorada com aviso (`sss_config.IGNORED_KEYS`).
  * O FAKE (só de teste) e a tela `/dev` só existem onde a pasta `dev/` existe (no repositório, só com `dev/others/`) (`sss_config.has_dev_dir`); o pacote não a leva, e a factory recusa o FAKE sem ela.
  * O comportamento é único: cookie `Secure` só quando a requisição chega por HTTPS (§4.2); origem das `allowed_origins` e do próprio `Host` (§4.2); conta Oracle igual ao owner aceita (§4.1); seção de outro papel no `secrets.cfg` ignorada (§4.1); ambiente atendido com DSN sem credencial efetiva no banco nem fallback legado recusa a subida do agente (§4.1); o `init_db.py` só toca um esquema real com `--real-schema` (§11.1). A faixa de ambiente, o rodapé, o `[DEV]` no título da aba e a cor do cabeçalho seguem a mesma regra do prefixo (`sss_config.env_label`, que usa `sss_config.install_env()`): a tela nunca mostra um ambiente diferente do das tabelas; em `PROD` a faixa não aparece, e o cabeçalho tem outra cor só em `DEV`. O web e o agente registram na subida a linha `ambiente da instalação: <TIPO> (<raiz>)`.
  * **DEV e PROD se separam pelo prefixo fixo do ambiente** (`tbsdev_` ou `tbsprd_`) e pelo owner do config: os dois podem dividir o mesmo owner.
* O daemon (`run_scheduler.py`) usa sempre o Oracle: não passa pelo `repo_factory`, e o FAKE não tem os repositórios internos dele (`scheduler_*`, AGENTS §5).

### 2.6 Plataformas suportadas (CR-005: somente POSIX)

| Nível | Plataformas | Garantia |
|---|---|---|
| **1** | Linux x86_64, para o nó web e para o agente | Testes automatizados e roteiro E2E (F9.2) |
| **2** | Demais Unix (AIX, Solaris, HP-UX, macOS, BSD) | Mesma camada POSIX; homologação pela infraestrutura sob demanda |

* **Windows não é suportado** (CR-005, que revoga a parte Windows do CR-001): nem nó web nem agente.
* Toda primitiva de sistema operacional fica em `src/sss/platform/os_platform/` (§8.0), só com a implementação POSIX. A camada continua para isolar essas primitivas e permitir os testes.
* O banco e a UI não dependem do sabor de Unix do nó.
* Qualquer agente do ambiente pega o ticket, seja qual for o interpretador (CR-026): o interpretador é conferido no servidor, na execução (§8.5). Os servidores de um ambiente precisam ter os interpretadores que os scripts usam.

### 2.7 SQL Oracle 11gR2 (CR-002)

* O SQL é escrito diretamente na sintaxe aceita pelo **Oracle 11gR2**, em `src/sss/persistence/oracle/`. O CR-002 revogou a camada de dialeto e o SQL ANSI do CR-001.
* **Permitido:** `ROWNUM`, `SYSDATE`, `seq.NEXTVAL FROM DUAL`, `FOR UPDATE WAIT n` (n ≤ 5), `MERGE`, `CASE`, `NVL` e `DECODE`. O esquema é 100% relacional leve (`VARCHAR2(4000 CHAR)` para `params_json` e `submitted_params`, sem colunas LOB desde a Fase 5). A comparação nula-segura continua `(c = :v OR (c IS NULL AND :v IS NULL))`.
* **Proibido (12c+):** ver AGENTS §4.3. A varredura `test_sql_oracle11g.py` rejeita essa sintaxe em `src/sss/persistence/oracle/` e em `src/sss/cli/init_db.py`.
* A aplicação **sempre informa o `id`** na inclusão (`seq.NEXTVAL` lido antes do `INSERT`). A trigger condicional do §10 continua existindo como defesa.
* Os blocos SQL deste README estão na forma que vai para o código.

### 2.8 Idioma dos nomes (CR-016)

Todo **nome técnico** é em inglês. A regra vale para:

* objetos do banco: tabela, coluna, constraint, índice, sequence e trigger;
* valores de domínio gravados: status, motivos, códigos de funcionalidade, ações de auditoria e flags `Y`/`N`;
* arquivos e pastas de código e de operação: módulos, scripts, views, assets e pastas de runtime como `input/` e `output/`;
* funções, classes, variáveis, parâmetros e chaves de dicionário;
* seções e chaves do `config.ini` e do `secrets.cfg`, variáveis de ambiente (`SSS_*`), opções de linha de comando e rotas (URLs).

Continuam em **português**:

* o **conteúdo**: texto de tela, mensagens ao usuário, logs legíveis e documentação;
* os **comentários** e docstrings, inclusive os `COMMENT ON` das tabelas e colunas;
* os **dados**: o que o usuário cadastra (nomes de ambiente, scripts, parâmetros e respostas) e os scripts de demonstração do seed.

**Encerramento (2026-10-22):** o CR-016 foi aplicado em fases (016a banco, 016b configuração e operação, 016c código, 016d web: rotas, sessão, campos, flash, JSON, CSS, JS, ids, `data-*` e nomes Python da camada web) e a tradução do legado está **encerrada**. Código novo continua nascendo com nomes em inglês. Os nomes em português que restaram ficam **aceitos como estão** e não serão mais trocados:

* códigos internos de retorno: cancelamento (`CANCELADO`, `SINALIZADO`, `JA_SINALIZADO`, `TERMINAL`), fila (`DEVOLVIDO`, `PERDIDO`) e login (`falha`, `bloqueou`, `bloqueado`);
* os valores `manual`/`agendamento` do filtro de origem da lista de tickets (calculados, não gravados);
* os nomes das regras de negócio `sss_*` citados em `RepoViolation`, os códigos `[action=...]` dos logs legíveis (decisão D15) e os nomes dos testes `test_*` (D16);
* as chaves de metadados do `sql_ident` (`tabela`, `sequence`, `colunas`, `tipo`, `sufixo`, `abrev`) e aliases internos de SQL como `inicio` e `n`;
* funções privadas, parâmetros e variáveis locais dos repositórios e serviços fora da camada web (por exemplo `_auditar`, `_validar_script`, `_conferir_esperado`, e o parâmetro `date` dos serviços de cadastro, que contém os dados do formulário).

Um nome legado só muda junto com uma alteração funcional do mesmo trecho. Nesse caso, a troca é direta, sem aceitar o nome antigo. Chave configurável renomeada continua recusada com o nome novo (`RENAMED_KEYS`, `RENAMED_SECTIONS`), e rota renomeada não tem redirecionamento (CR-016d, D22): um endereço antigo dá 404.

---

## 3. Topologia e Estrutura do Repositório

### 3.1 Processos

| Processo | Execução | Responsabilidade |
|---|---|---|
| **Web** (1..N nós) | servidor web próprio (`bin/sss-web.sh` → `scripts/run_web.py`, WSGI da biblioteca padrão) atrás do proxy reverso HTTPS | UI, autenticação, RBAC, criação e cancelamento de tickets, cadastros |
| **Scheduler/Agente** (1 por servidor executor) | `bin/sss-scheduler.sh <nome>` (ou `--config <config.ini>`), que faz `exec python scripts/run_scheduler.py` da raiz do repositório (Python puro, processo separado do web: thread única, §12.2) | Desdobro de agendamentos, claim, execução, heartbeat, cancelamento, coleta de log |

Regras de topologia:

* É proibido instanciar o scheduler em threads dos workers web.
* O daemon é **single-threaded**: um laço de eventos com `time.sleep`/`select`. No POSIX, essa decisão torna seguro o uso de `preexec_fn` (§8.4).
  * A regra vale para o **processo inteiro**, não só para o código do SSS. O daemon sobe por `scripts/run_scheduler.py`, em Python puro, sem o servidor web. A inicialização do daemon confere que só existe a thread principal (`threading.active_count() == 1`) antes do primeiro spawn, e aborta com CRITICAL se houver outra.
* O nó web **nunca** sinaliza nem encerra processos do sistema operacional.
* **Usuário do sistema operacional (CR-032, D7):** o nó web e o agente rodam com uma conta sem login interativo nem privilégio administrativo; o agente nunca roda como root. Os scripts rodam com a **conta do agente** (não há usuário de execução, `sudo` nem helper): o ambiente é restrito a um usuário de sistema operacional. A separação vem do ambiente limpo do filho (§8.6) e das permissões `0600`/`0700` das pastas do SSS.
* O servidor web (`scripts/run_web.py`, CR-021e) e o daemon são processos separados; `src/sss/web/app/` e os controllers não podem executar DDL, abrir conexão no import nem fazer I/O pesado.

### 3.2 Estrutura de diretórios

**Estrutura padrão (CR-022, encerrado):** pacote `src/sss/` com uma pasta por camada (a ordem das dependências está no AGENTS §1 e em `docs/architecture/CR-022-standard-structure.md` §2b), `scripts/` só com os involucros das ferramentas, `tools/` para build e `tests/` separados pelo recurso que usam. Os marcadores `[F7.x]`, `[F8.x]`, `[F9.x]` e `[CR-...]` dizem em que fase cada item nasceu (`docs/prompts/00_INDEX.md`).

```text
bin/
  sss-web.sh                  # ambiente do Instant Client/TZ e subida do servidor web: só run_web.py (§12.2)
  sss-scheduler.sh            # ambiente e subida do daemon: só run_scheduler.py <nome> | --config (§12.2)
  sss-stop.sh                 # [F9.1] parada controlada do daemon pelo arquivo .stop: <nome> | --config (§8.11, §12.2)
  sss-keepalive.sh            # [CR-030] mantém web e agentes no ar pelo cron da conta, sem root nem systemd (§12.2)
  sss-update.sh               # [CR-028b] atualização no lugar; preserva instance/<nome>/, var/ e scripts_ambiente/ (§12.2)
  sss-ctl.sh                  # [2026-10-30] status, stop, start, restart e o bloco do crontab de uma raiz, pelo keepalive (§12.2)
  sss-install.sh              # instalação assistida da raiz, instâncias e modelos (§12.2)
  sss-crypto.sh               # [Etapa 1] cifra/decifra de token enc1: em prompt oculto (§4.1)
  start_local.sh, stop_local.sh  # somente DEV, pelo sss-web.sh; fora do pacote
./                            # raiz do repositório = a própria aplicação (CR-022a; antes ficava em web2py/applications/script_scheduling_service/)
  src/sss/                    # [CR-022b] pacote da aplicação, importado pelo nome qualificado (from sss.core import masking)
    BUILD                     # [2026-10-30] só no pacote: id do pacote (commit curto ou AAMMDDHHMM), na versão 1.0.0-dev+<id> (§12.2)
    config/                   # [CR-022b3] configuração, catálogo/runtime do banco, contexto do processo e caminhos de log
      sss_config.py           # parser e validação tipada do config.ini, common.ini e secrets.cfg
      settings_catalog.py     # [CR-040] catálogo das 26 chaves configuráveis no banco (tbsss_settings) e validação
      settings_runtime.py     # [CR-040] leitura e aplicação em memória das configurações de tbsss_settings
      sss_logging.py          # configuração de logging (§13)
      app_context.py          # [CR-021c] configuração do processo (no lugar do gluon.current)
      log_paths.py            # pasta do script e caminhos dos logs de execução e da aplicação (§8.4, §13, CR-005)
    core/                     # [CR-022b3] regras puras: CRON, recorrência, parâmetros, mascaramento, RBAC, senha, identificadores
      cron_parser.py          # parser CRON de 5 campos (§7.3)
      recurrence.py           # cálculo da próxima execução e misfire (§7)
      params_compiler.py      # validação de respostas e compilação do argv (§6)
      masking.py              # mascaramento de segredos e PII
      rbac.py                 # decisões de autorização (§4.3)
      markdown_html.py        # [CR-043/CR-044] Markdown -> HTML seguro (só stdlib, escape estrito, links/imagens da lista fechada)
      security.py             # hash de senha, CSRF, comparação em tempo constante
      sql_ident.py            # registro de identificadores, validação de owner/prefixo, nomes qualificados
    platform/                 # [CR-022b4] base: primitivas de SO (só POSIX) e validação de caminho; só biblioteca padrão
      os_platform/            # [F8.0] primitivas de SO, só POSIX (Linux/Unix) (§8.0, CR-005)
        posix.py              # spawn, sinais, identidade do processo, lock, locale e interpretadores
      path_guard.py           # validação de interpretador e script (§8.5)
      upload_area.py          # [Fase 2] operações POSIX em disco do módulo Upload (traversal, upload atômico, symlinks seguros)
      input_area.py           # criação idempotente (0750) e explorador POSIX em disco de <input_base_dir>/script_<id>/ (§5.10.1)
      output_area.py          # [Fase 3] leitura, navegação e streaming ZIP/arquivo em disco compartilhado das saídas (§5.9, §8.13)
      log_area.py             # [Fase 4] resolução, leitura fatiada e streaming de logs de execução em disco compartilhado (§8.10)
      script_area.py          # operações POSIX em disco do módulo Arquivos de Scripts (scripts_ambiente/, backups .bkp/, §5.12)
    persistence/              # [CR-022b4] conexão Oracle, DDL, contratos e as implementações Oracle e FAKE
      db_conn.py              # [F7.0/F7.2] seleção do driver (Thin → Thick → cx_Oracle), adaptador, binds, mapa de erros, pool, conexão dedicada do daemon
      ddl_builder.py          # [F7.1] DDL, seed, aditivos (04/05/06) e validação Oracle 11gR2 a partir do registro de sql_ident
      repo_errors.py          # exceções de contrato (§2.5)
      repo_factory.py         # seleção do backend FAKE/ORACLE (banco real via oracle/)
      contracts/              # contratos abstratos por agregado, sem SQL: repo_users.py, repo_tickets.py, repo_settings.py, repo_exec_groups.py...
      oracle/                 # implementação SQL Oracle 11gR2 (único local com SQL, §2.7) [F7.3]
      fake/                   # implementação em memória + seed (somente DEV)
    ui/                       # [CR-022b5] apresentação sem web, usada pelos serviços e pelas views
      ui_menu.py              # menu por permissão
      ui_helpers.py           # catálogo de mensagens; formatação de status, datas e paginação para as views
    services/                 # [CR-022b5] regras de negócio chamadas pelos controllers e pelas ferramentas de operação
      auth_service.py         # autenticação, bloqueio, revalidação de sessão
      ticket_service.py       # criação, cancelamento e reexecução de ticket (§5); rotinas disponíveis e histórico (CR-004)
      admin_*_service.py      # cadastros (ADMIN_CRUD_PATTERN.md, incl. agent_envs, param_records, settings, upload_dirs, exec_groups); admin_crud.py: validação comum
      schedules_service.py, agents_service.py, permissions_service.py  # regras, painel de agentes, O que eu posso fazer
      exec_groups_service.py  # [CR-042] disparo, acompanhamento, cancelamento e retomada de execuções de grupos (§5.14)
      output_browse_service.py  # tela Saídas (CR-020a / Fase 3)
      docs_service.py         # [CR-043/CR-044] manual (com imagens), README e AGENTS em HTML: lista fechada, realpath, limite e cache
      upload_explorer_service.py, admin_upload_dirs_service.py  # [Fase 2] módulo Upload (Explorer em disco e CRUD)
      script_inputs_service.py  # explorador de Entradas de Scripts (<input_base_dir>/script_<id>/, SCRIPT_INPUT_ACCESS, §5.10.1)
      script_files_service.py  # módulo Arquivos de Scripts (scripts_ambiente/, MANAGE_SCRIPT_FILES, §5.12)
      settings_reload_service.py  # [CR-040] releitura periódica de tbsss_settings no web com cache de 30 s
      audit_service.py        # catálogo de ações, consulta e exportação da trilha (§4.4). A escrita de tbsss_audit
                              # é feita pelo próprio repositório, na operação que recebe audit= (não existe audit.py)
    scheduler/                # [CR-022b6] agente (daemon); não importa ui, services nem a camada web
      scheduler_loop.py       # [F8.3] laço principal do daemon
      executor.py             # [F8.1] spawn, timeout, kill, finalização e expurgo de works/outputs/logs por retenção
      env_builder.py          # [F8.1] montagem do ambiente limpo e sss_context.env (§8.6)
      upload_dirs_sync.py     # [Fase 2] sincronização periódica de var/<agente>/upload_dirs.env com backup .bkp/ (§8.15)
      params_csv_sync.py      # sincronização periódica de var/<agente>/params.csv com backup .bkp/ (§5.13)
      schedule_expansion.py   # [F8.4b] desdobro das regras de agendamento em tickets (§7)
      group_advance.py        # [CR-042] avanço dos passos de execuções de grupos no ciclo do orquestrador (§5.14)
    web/                      # [CR-022b7] camada web; as URLs não dependem destas pastas
      framework/              # [CR-021d1/d2] núcleo web próprio (WSGI, request, multipart, response, sessão assinada, rotas, templates); só biblioteca padrão
      app/                    # [CR-021e] montagem: requisição por thread e URL, sessão/CSRF/cabeçalhos/guardas, página de erro, registro dos controllers
      controllers/            # 22 controllers: default.py (login), tickets.py, logs.py, schedules.py, exec_groups.py (CR-042), admin_*.py (10 cadastros), audit.py, outputs.py, upload.py (Fase 2), inputs.py (Entradas de Scripts), script_files.py, docs.py (CR-043/044), dev.py (somente DEV)
      templates/              # layout.html, components/*.html, <controller>/*.html e *.load (antes views/)
      static/                 # bootstrap/, js/app/ (dom.js primeiro), css/, img/, fonts/; servidos em /script_scheduling_service/static/
    cli/                      # [CR-022b8] código das ferramentas de operação; topo das camadas (pode usar todas)
      init_db.py              # [F7.1] bootstrap idempotente de DDL e seed, versão do esquema e migrações (§11)
      migrations/             # vazia: o corte limpo de 24 tabelas não tem migração (AGENTS §4.16)
      health.py               # [F9.1] verificação de saúde no padrão Nagios (§13, CR-007); consultas em src/sss/persistence/oracle/health.py
      probe_driver.py         # [F7.0] sondagem isolada de um candidato de driver (Thin, Thick, cx_Oracle) (§2.3, CR-002)
      run_scheduler.py        # [F8.3] daemon do agente
      run_web.py              # [CR-021e] servidor web (núcleo próprio, sem web2py)
      check_env.py, generate_sql.py, generate_environment_seed.py  # diagnóstico do ambiente, SQL de implantação/aditivos e seed enc1: (§11.1, §12.2)
  scripts/                    # [CR-022b8] comandos de operação (systemd, cron, Nagios, DBA): um involucro por ferramenta de
                              # src/sss/cli/ (põe src/ no sys.path e chama main()); único código da aplicação que mexe no sys.path
    init_db.py, health.py, probe_driver.py, run_scheduler.py, run_web.py, check_env.py, generate_sql.py, generate_environment_seed.py
  tools/                      # [CR-022b2] ferramentas de build e desenvolvimento, fora do pacote
    package.py                # gera o pacote de implantação (§12.2)
  tests/                      # [CR-022b1] testes unittest por recurso usado (AGENTS.md §7; nunca implantados)
    unit/<camada>/            # sem banco real nem rede: config, core, platform, persistence, ui, services, scheduler, web, cli, tools
    integration/oracle/       # Oracle real, só com SSS_TEST_ORACLE=1 (<arquivo>_oracle.py: a parte Oracle de um teste unitário)
    integration/process/      # processos do sistema: spawn, sinais, launchers
    functional/               # aplicação inteira por requisição ou com o servidor real
    architecture/             # regras lidas no código e nos documentos (Python 3.6, AST, pacote, contraste)
    support/                  # _testenv (sys.path com a raiz, src/ e tools/; APP_DIR e WEB_DIR), _oracle_test_support,
                              # secrets.cfg.example, agente0001/ e web0001/ com o config.ini.example dos testes
  instance/                   # [CR-028] configuração por processo; preservada pela atualização
    exemplos/                                 # modelos (vêm no pacote): common.ini.example, secrets.cfg.example e web0001/, agente0001/, agente0002/ com o config.ini.example
    secrets.cfg                               # [CR-032] UM por servidor (0600), lido por todos os processos; fora do git
    <nome>/config.ini                         # um por processo (web0001, agente0001...); fora do git
    <nome>/web.env                            # só DEV: variáveis do start_local.sh (fora do git)
  .flake8                     # [CR-022b9] lint: 99 colunas e a dívida anterior por arquivo (só diminui; AGENTS §1)
  pyproject.toml              # [CR-022b9] só configuração de ferramentas (mypy estrito com a dívida por módulo, isort, autopep8, pylint); sem [project], sem pip install
  Makefile                    # toda a automação (make help): testes, lint, tipos, pacote, operação, SQL e homologação; só DEV
  README.md                   # especificação de arquitetura e regras de negócio (este documento)
  AGENTS.md                   # regras obrigatórias de desenvolvimento e checklist de entrega
  CLAUDE.md, GEMINI.md        # diretrizes dos assistentes de código (Claude Code e Antigravity); remetem ao AGENTS e ao README
  PROJECT_CONTEXT.md          # contexto e diretrizes do projeto, para retomar o trabalho
  .gitignore                  # o que fica fora do versionamento: config e segredos reais, logs, caches
  dev/others/                 # apoio ao desenvolvimento, nunca implantado (reunido aqui em 2026-10-26):
    homologation/             # ferramentas de homologação: figuras do manual de UI Freeze e evidências reais do DEV e do PROD
                              # (capture_evidence.js + build_evidence_docx.py; Puppeteer e .docx)
    web_harness/              # [CR-021] roteiros Playwright das telas contra o backend FAKE e o run_fake_web.py
    notas/                    # anotações antigas de desenvolvimento (sem valor normativo)
docs/
  DEPLOYMENT.md               # instalação e operação em servidor
  DEPLOYMENT-SERVER.md        # roteiro de implantação por servidor (modelo; valores no sss_vars.sh)
  DEV_ENVIRONMENT.md          # ambiente de desenvolvimento
  HOMOLOGATION_RUNBOOK.md     # roteiro da homologação e das evidências
  UTILITY_SCRIPTS.md          # catálogo dos scripts utilitários do seed (scripts_ambiente/utilitarios/)
  ADMIN_CRUD_PATTERN.md       # padrão das telas de cadastro
  architecture/               # CRs, auditorias, relatórios e DEPLOYMENT-history.md (histórico do DEPLOYMENT)
  explain/                    # planos EXPLAIN das consultas por agregado (F7.3)
  sql/                        # SQL de implantação: 01_deploy, 02_rollback e 99_validate, de tbsdev e de tbsprd (o 03_grants é opcional e não fica versionado)
  prompts/                    # histórico: prompts com que as fases F0 a F9 foram construídas (caminhos de antes do CR-022a)
  homologation/               # manual de homologação (UI Freeze, histórico) e evidências reais do DEV e do PROD (desde 2026-10-22)
var/                          # [CR-028] dados, fora do git e preservados pela atualização:
  <web>/tmp/                  #   temporário dos envios do web (CR-037)
  <agente>/works/             #   pastas de trabalho de cada agente (CR-032; Fase 2: sem inputs/ nem script_works/)
  logs/                       #   [Fase 4] base padrão [storage] log_base_dir (logs de execução e internal/app/<instância>/)
  outputs/                    #   [Fase 3] base padrão [storage] output_base_dir (disco compartilhado entre web e agentes)
  shared/                     #   base padrão [storage] shared_base_dir para Diretórios de Upload (Fase 2)
  update/<data>/              #   pacotes de retorno do sss-update.sh
scripts_ambiente/             # [CR-028] scripts dos ambientes (script_base_dir padrão); versionada: exemplos e utilitários do seed.
                              # Fora do pacote (tools/package.py); o make package gera à parte o utilitarios.tar.gz
                              # com scripts_ambiente/utilitarios; preservada pelo sss-update.sh
```

A raiz é `/portaloptrib/TESHUVA/SSS/<TIPO>/script_scheduling_service`, com `<TIPO>` = `DEV` ou `PROD` (não há HOM, CR-030) e a mesma estrutura nos dois (CR-028, D1). As pastas de cada processo saem do `[app] name` (§12.1); a instalação está no `docs/DEPLOYMENT.md` §1.

---

## 4. Segurança, Segredos, Sessão e RBAC

### 4.1 Gestão de segredos

* **Nenhuma senha em claro** reside no `config.ini`, no repositório ou no banco. A exceção são as senhas dos bancos de ambiente, guardadas em `tbsss_environments.environment_password_enc` no formato cifrado e autenticado `enc1:`; a chave mestra nunca fica no banco nem no código.
* Os segredos ficam num **único** `instance/secrets.cfg` por servidor (CR-032, D14), lido por todos os processos: o web usa `[oracle]`, `[web]` e `[crypto]`; o agente usa `[oracle]`, `[crypto]` e, como fallback legado, `[environment:*]`. A seção `[crypto] master_key` é compartilhada por todos os webs/agentes que atendem o mesmo esquema, tem no mínimo 32 bytes UTF-8 e precisa ser protegida como senha; perder ou trocar a chave sem recifrar as credenciais torna os tokens ilegíveis. Um `secrets.cfg` antigo em `instance/<nome>/` ainda é lido, com aviso para mover. Recomenda-se modo `0600`; na inicialização web e daemon exigem apenas que o arquivo seja regular e legível pelo processo (`os.R_OK`), sem validar proprietário ou exigir esse modo, e **recusam a subida** caso ele:
  * não seja um arquivo regular;
  * não tenha permissão de leitura (`os.R_OK`) pelo usuário do processo.

```ini
; instance/secrets.cfg, um por servidor (CR-032, D14)
[oracle]
password = ...                 ; senha do [oracle] user (do instance/common.ini ou do config.ini do processo)

[web]
cookie_key = ...               ; chave que assina o cookie da sessão (HMAC-SHA256; o conteúdo é legível, não alterável), igual em todos os nós web

[crypto]
master_key = CHANGE_ME         ; substitua por chave aleatoria com pelo menos 32 bytes UTF-8 (ausente ou vazia: chave padrão do código)

[environment:PRODUCAO]         ; fallback legado opcional; nao e necessario quando a credencial esta no banco
user = app_prod
password = ...

[environment:HOMOLOGACAO]
user = app_hml
password = ...
```

* **O que cada papel lê** (`sss_config.load_secrets(path, cfg=None, data_backend=None, role="web")`):

  | Papel | Lê e exige | Ignora (sem validar) |
  |---|---|---|
  | `web` | `[web] cookie_key`; `[oracle] password` (salvo no FAKE dos testes); `[crypto] master_key` (ou a chave padrão) | `[environment:*]` |
  | `agent` | `[oracle] password`; `[crypto] master_key` (ou a chave padrão); `[environment:X]` como fallback legado | `[web]` |

  A seção do outro papel não é validada, mas os valores dela entram no `masking` (revisão do CR-032): o script roda com a conta do agente e pode ler o arquivo, e o `cookie_key` ou a senha de outro ambiente nunca podem sair num log. `[crypto]` é lida pelos dois papéis e sua chave é registrada no `masking`. `[purge]` e `[monitor]` (CR-032, D8) só geram aviso, e o valor nunca é lido. Após conectar ao Oracle, o agente valida cada ambiente atendido com DSN: o par completo do banco tem precedência; se os dois campos do banco forem nulos, usa o par legado; par parcial ou token sem chave válida falha fechado. A ausência da seção legada não impede a subida quando o banco possui o par completo. Não há migração automática do `secrets.cfg` para o banco.
* **Uma senha de `[oracle]` por servidor:** o `secrets.cfg` único tem um `[oracle] password`, usado por todos os processos do servidor. Web e agentes do mesmo servidor usam a mesma conta Oracle, ou contas com a mesma senha.
* **Contas Oracle por papel (D1b):** dono do esquema (só DDL, usado pelo `init_db.py` com senha digitada, §11.1), **web** e **agente** (o monitor saiu no CR-032, D8: o `health.py` usa a conta do processo do `--name`). Os GRANTs de cada papel estão no §11.1. Nenhuma conta de aplicação (web, agente) altera ou apaga `tbsss_audit`; só a limpeza manual apaga (§11.3). Com uma conta só (CR-030), ela é a dona do esquema, faz os dois papéis e não precisa de GRANT; a conta igual ao owner é aceita (CR-032, D11). A seção `[purge]` antiga é ignorada com aviso.
* **Conta do agente (CR-032, D7):** o script roda com a mesma conta do agente e pode ler o `secrets.cfg` se o arquivo estiver legível para ela; o runtime exige arquivo regular e legível, mas não confere proprietário nem modo. O modo `0600` é recomendado para restringir o acesso no sistema operacional. Metadados e diretórios não sensíveis chegam via arquivo `sss_context.env` (`SSS_CONTEXT_FILE`, §8.6); a credencial do ambiente (`SSS_ENVIRONMENT_CONNECTION` e `PADRAO_VALOR_RUN_CONEXAO_BD`) e parâmetros `sensitive = 'Y'` (`SSS_PARAM_<CODE_UPPER>`) chegam exclusivamente em memória no `os.environ` do filho (`child_env`, §8.6), nunca em `argv` nem no `sss_context.env`. Risco aceito: um script que leia arquivos do disco consegue ler o `secrets.cfg`, porque a conta é a mesma.

* `tbsss_environments.connection` armazena **somente o DSN** (Easy Connect `host[:porta]/servico` ou alias TNS), nunca credenciais; `environment_user` armazena o usuário e `environment_password_enc` somente tokens `enc1:`. A CK `ck_tbsss_env_connection` rejeita qualquer valor contendo `@`; `ck_tbsss_env_cred` exige usuário e token cifrado juntos ou ambos nulos.
* A senha do ambiente tem de ter ao menos 4 caracteres e no máximo 2.930 bytes UTF-8, que deixam espaço para o envelope `enc1:` em `VARCHAR2(4000 CHAR)`. Web cifra com `[crypto] master_key`; somente o agente decifra em memória ao montar o ambiente do filho. Nunca exibir o campo cifrado nem registrar senha em claro na UI, logs, auditoria ou `sss_context.env`. Na edição, a senha vazia mantém o token atual somente quando o usuário não muda; trocar o usuário exige a senha do novo usuário (17/12/2026).
* **Chave mestra padrão (decisão de 17/12/2026):** sem a seção `[crypto]`, sem `master_key` ou com ela vazia, web e agente usam `DEFAULT_CRYPTO_MASTER_KEY` de `sss_config.py` (32 bytes), registram-na no `masking` e avisam na subida com WARN (*"[crypto] master_key ausente: usando a chave padrão do código..."*), sem mostrar a chave. Chave informada com menos de 32 bytes UTF-8 continua recusada. A chave padrão está no git: qualquer token `enc1:` gravado com ela é decifrável por quem tem o código. Por isso, em servidor compartilhado (3067, PROD) configure chave própria: o `sss-install.sh` grava `master_key` vazia, com um comentário que aponta para `DEFAULT_CRYPTO_MASTER_KEY` em `src/sss/config/sss_config.py` (o valor da chave fica só no código e não é copiado para documentos nem para o `secrets.cfg`), e basta preenchê-la. Trocar a chave invalida os tokens gravados, e as senhas dos ambientes têm de ser digitadas de novo.
* A cifra protege o valor em repouso no Oracle contra leitura direta da coluna; não protege contra comprometimento da conta de SO do SSS ou de um processo web/agente que leia a chave mestra. Todos os nós que compartilham o esquema precisam usar a mesma chave.
* Cada processo registra no módulo `masking.py` os segredos e conexões que conhece. O web não recebe a senha de ambiente decifrada pelo agente; seu mascarador é independente. Segredos conhecidos são substituídos por `****` nos logs da aplicação e na leitura/download Web do log de execução (Fase 4).
  * Valores textuais não vazios, inclusive os com menos de 4 caracteres, são registrados. Valores curtos podem mascarar trechos comuns dos logs. Os limites de senha e parâmetros sensíveis permanecem os das respectivas validações.

### 4.2 Autenticação e sessão web

* **Hash de senha:**
  * `hashlib.pbkdf2_hmac('sha256', ...)` com 200.000 iterações e salt de 16 bytes (`secrets.token_bytes`).
  * Formato: `pbkdf2_sha256$200000$<salt_hex>$<hash_hex>`.
  * A comparação usa `hmac.compare_digest`.
  * Se as iterações armazenadas forem menores que o valor vigente, o hash é refeito no próximo login bem-sucedido.
* **Política de senha:** mínimo de 12 caracteres. A senha nunca é registrada em log nem devolvida pela UI.
* **Proteções do login:**
  * Mensagem de erro genérica.
    * A conta bloqueada recebe uma mensagem própria de bloqueio. Para não revelar quais logins existem, um login inexistente que atinge o limite de tentativas recebe a mesma mensagem (bloqueio simulado).
    * O bloqueio simulado de login inexistente fica na memória do processo web. Com vários nós, ou após um reinício, ele pode divergir do bloqueio real, que fica no banco (risco aceito no §14).
  * Para login inexistente, calcula-se um hash fictício, equalizando o tempo de resposta.
  * Após `login_max_attempts` falhas consecutivas, a conta fica bloqueada (`locked_until = SYSDATE + login_lockout_s/86400`).
    * **Relógio do banco:** o service informa ao repositório apenas `login_lockout_s`. O repositório calcula `locked_until` com `SYSDATE` e grava `last_login_at = SYSDATE`. O relógio do nó web nunca é usado.
    * Um bloqueio já expirado zera `failed_attempts` antes de avaliar a nova tentativa, tanto no login quanto em "Minha senha". É rotina técnica (`reset_attempts` no contrato): não audita nem grava `updated_*` (§10, CR-006). O desbloqueio feito pelo administrador (`unlock`) é alteração de negócio e grava `updated_*`.
  * Um sucesso zera `failed_attempts` e grava `last_login_at`.
  * Usuário inativo com a senha correta recebe a mensagem genérica e gera `LOGIN_FAILED`, sem incrementar `failed_attempts`. Com a senha errada, a falha conta normalmente.
  * Login OK, falha e bloqueio são auditados **na mesma operação do repositório** que atualiza o usuário: os métodos `register_login_success` e `register_login_failure` do contrato recebem `audit=` (mesma transação, §4.4).
  * O rehash da senha (iterações abaixo do vigente) é gravado na mesma operação do sucesso do login.
  * Senhas com mais de 1.024 caracteres são recusadas sem calcular o hash (proteção contra negação de serviço).
* **Sessão:**
  * Armazenada no cookie `sss_session` **assinado** (CR-021e, D1; `src/sss/web/framework/session.py`): `v1.<payload>.<assinatura>`, JSON em base64url e HMAC-SHA256 com uma chave derivada do `cookie_key`. Dispensa banco e funciona com N nós web sem sessão aderente. O conteúdo pode ser lido por quem tem o cookie, mas não alterado; a revogação continua pelo `session_epoch`. Atributos `HttpOnly`, `SameSite=Lax`, `Path=/script_scheduling_service/` e `Secure` (só sob HTTPS, CR-032). Cookie inválido vira sessão vazia, com o motivo em WARN. A troca do cookie do web2py pelo `sss_session` encerrou uma vez as sessões abertas.
  * O payload é mínimo: `user_id`, `login`, `profile_id`, `perm_version`, `session_epoch`, `login_at`, `csrf_token` e `last_access`. O `flash` também passa pelo cookie, só até a página seguinte (`session.connect` o move para o `response.flash` e regrava o cookie).
  * A sessão é renovada no login (`session.renew()`).
  * O timeout por inatividade é `session_idle_timeout_s`. A expiração por inatividade é registrada só no log (INFO), sem auditoria.
  * **Vida máxima (CR-008, E2/R-23):** além da inatividade, a sessão expira `[web] session_max_hours` horas (padrão 12) depois do login (`login_at`, relógio do nó web), mesmo com uso contínuo. A expiração é tratada como a de inatividade (log INFO, sem auditoria) e leva ao login com `next` e a mensagem-padrão "Sessão no tempo máximo" (§2.4.2).
  * **Revogação (CR-008, E2/R-23):** `tbsss_users.session_epoch` é gravado na sessão no login e comparado na revalidação. Incrementam o valor, na mesma transação da operação: sair (`LOGOUT`), trocar a própria senha, ter a senha redefinida, ser desativado e ter o perfil trocado. Uma sessão com `session_epoch` diferente do banco é encerrada pela revalidação e volta ao login, com log INFO `sessão revogada`; não há nova auditoria, porque a operação que revogou já foi auditada na origem (`LOGOUT`, `UPDATE` ou `DEACTIVATE`). Consequência declarada: sair em um navegador encerra **todas** as sessões daquele usuário, inclusive um cookie copiado.
  * Cookies com `HttpOnly`; `Secure` só quando a requisição chega por HTTPS, porque sobre HTTP o navegador descartaria o cookie (CR-032, D11: o mesmo em DEV e PROD; os usuários acessam por HTTP).
  * **`SameSite=Lax`:** o `http.cookies.Morsel` do 3.6 não aceita o atributo, então o núcleo web escreve o `Set-Cookie` sozinho (`src/sss/web/framework/response.py`, CR-021d1), sempre com `HttpOnly` e `SameSite`. A proteção cross-site continua com duas camadas além dele:
    * o token CSRF;
    * a checagem obrigatória de `Origin`, ou de `Referer` quando `Origin` estiver ausente, contra `[web] allowed_origins` em todo `POST`.

    Requisição sem nenhum dos dois cabeçalhos é rejeitada com 403.

    A origem do próprio `Host` da requisição também é aceita (CR-032, D11: em DEV e PROD), para permitir o acesso por nome, por IP ou por túnel SSH sem editar `allowed_origins`.
* **Revalidação a cada requisição:** uma única query por PK junta `tbsss_users` e `tbsss_profiles` e verifica `usuario.active`, `perfil.active`, `perfil.perm_version` e `usuario.session_epoch` (CR-008, E2), além da vida máxima da sessão.
  * Se a versão divergir da sessão, as permissões são recarregadas. O mesmo acontece quando o `profile_id` do usuário difere do gravado na sessão.
  * Se o usuário ou o perfil estiver inativo, a sessão é encerrada e auditada como `LOGOUT`, com o detalhe `sessão encerrada pela revalidação: <usuário inativo | perfil inativo>`.
  * A revalidação **não** considera `locked_until`: o bloqueio só impede novos logins. Uma sessão aberta continua válida até expirar (inatividade ou vida máxima), até a revogação por `session_epoch` (logout, troca ou redefinição de senha, desativação ou troca de perfil) ou até o perfil ser desativado.
* **CSRF:** token sincronizador por sessão.
  * Formulários enviam o campo oculto `_csrf`.
  * Chamadas `fetch` do JavaScript (`SSS.fetch`) enviam o cabeçalho `X-CSRF-Token`.
  * Todo `POST` valida o token com `hmac.compare_digest`.
  * `GET` nunca altera estado.
* **Cabeçalhos HTTP obrigatórios:**
  * `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'`
  * `X-Content-Type-Options: nosniff`
  * `X-Frame-Options: DENY`
  * `Referrer-Policy: same-origin`. Com `no-referrer`, o navegador envia `Origin: null` em POST de formulário (especificação Fetch), o que inviabiliza a checagem de `Origin` descrita acima. `same-origin` continua omitindo o `Referer` em navegação para fora do site.
  * `Cache-Control: no-store` em páginas autenticadas; a única exceção é a imagem do manual (`docs/image/<nome>`, CR-044), com `private, max-age=3600` (só o navegador do próprio usuário guarda)
* **Gestão de senhas pela UI** (F4.3):
  * **Inclusão de usuário:** a senha inicial passa pela política e exige confirmação. Grava `password_hash` (nunca a senha) e `password_changed_at`.
  * **Redefinir senha** (administrador, `MANAGE_USERS`): aplica a política com confirmação, zera `failed_attempts` e `locked_until` e incrementa `session_epoch` (as sessões abertas do alvo caem, CR-008 E2). A auditoria é `UPDATE` com detalhe `senha redefinida`, sem o valor. Não existe "trocar no próximo login". A senha de um **administrador** só é redefinida por outro administrador (CR-008, E1).
  * **Desbloquear:** zera tentativas e bloqueio, com auditoria `UPDATE`. A ação é auditada mesmo quando a conta não estava bloqueada.
  * **Nova senha igual à atual:** é aceita em todas as telas. Não há histórico de senhas.
  * **Minha senha** (`default/my_password`, qualquer usuário logado):
    * exige a senha atual. Uma senha atual errada **conta como falha de login**, com o mesmo limite e bloqueio do item "Proteções do login" e auditoria `LOGIN_FAILED`;
    * se a conta for bloqueada, a sessão é encerrada;
    * no sucesso, `session_epoch` é incrementado (as outras sessões do usuário caem, CR-008 E2), a sessão atual é renovada (`session.renew()`, com novo token CSRF e o novo `session_epoch`) e a troca é auditada (`UPDATE`, "senha alterada pelo próprio usuário").
  * **Autoproteção:** pela administração, o usuário logado não pode:
    * desativar a si mesmo;
    * trocar o próprio perfil administrativo por um não administrativo;
    * sem ser administrador, trocar o próprio perfil por qualquer outro (mudaria as próprias permissões; CR-008 E1, revisão de 2026-10-20). A recusa usa a mensagem "Só um administrador pode … mudar o seu próprio perfil";
    * redefinir a própria senha (para isso existe "Minha senha", que exige a senha atual).
  * **Senhas não aparecem em lugar nenhum:** campos `type="password"`, nunca reapresentados. A listagem e o formulário recebem os registros sem `password_hash`. Os controllers retiram as senhas de `request.vars` logo após a leitura (`security.strip_passwords`), para nenhum registro de erro ou depuração encontrá-las.
* **IP de origem:** usa `request.env.remote_addr`. O `X-Forwarded-For` só é aceito se o `remote_addr` constar em `trusted_proxies`. Nesse caso, a lista é lida da direita para a esquerda, e o IP de origem é o primeiro endereço que não é um proxy confiável.
* **Retorno após o login (`next`):** só caminhos locais da aplicação são aceitos; URL externa é ignorada. O `next` só é gerado quando a requisição sem sessão é um GET ou HEAD. Um POST sem sessão redireciona ao login sem `next`.
* **XSS:**
  * Saída sempre escapada (`{{=valor}}`).
  * É proibido `XML()` com dado de usuário ou de banco. `Markup` (`sss.web.framework.markup`) sai sem escape e serve só para HTML montado pelo código, nunca com dado de usuário (AGENTS §3.4).
  * No navegador, texto só por `textContent`; são proibidos `innerHTML`, `outerHTML`, `insertAdjacentHTML` e `document.write`.

### 4.3 RBAC

#### A. Regras fundamentais

* **1 usuário → 1 perfil** (`profile_id NOT NULL`).
* **Dimensões de acesso:**
  1. **Ambiente** (`tbsss_profile_env`): ambientes que o perfil enxerga e seleciona.
  2. **Funcionalidade** (`tbsss_profile_feature`): telas e ações.
  3. **Script** (`tbsss_profile_script`): rotinas que o perfil pode executar.
  4. **Homologação** (`tbsss_script_env`): em quais ambientes cada script **pode** rodar. Esta é uma propriedade do catálogo, não do perfil.
     * Na UI (F4.5), só ambientes ativos podem ser **adicionados**. Homologações existentes a ambientes inativos aparecem marcadas com o selo "inativo" e **podem ser removidas** (desmarcadas), mas nunca readicionadas enquanto o ambiente estiver inativo.
     * Script inativo pode ter a homologação editada: a regra vale para o caso de ele ser reativado.
     * A alteração é auditada (`UPDATE`, `homologação: +A, -B`).
     * O modal mostra os agendamentos ativos afetados nos ambientes removidos.
* **Decisão composta para executar** (`rbac.can_execute`, com o contexto, o script, o ambiente e as homologações), verdadeira somente se todas as condições forem atendidas:
  * usuário ativo **e** perfil ativo;
  * script ativo **e** ambiente ativo **e** par (script, ambiente) presente em `tbsss_script_env`;
  * perfil admin, **ou** (funcionalidade `EXEC_SCRIPT` **e** ambiente em `profile_env` **e** script em `profile_script`).
* **Perfis administrativos** (`is_admin = 'Y'`) dispensam as dimensões 1, 2 e 3. Eles **não** dispensam as flags `active` nem a homologação (dimensão 4).
* Toda ação do servidor reautoriza com os IDs recebidos. Campos ocultos e IDs do cliente nunca são confiáveis.
* **`RepoCatalog.executable_scripts` no Oracle (F7.3, CATALOGO):** uma única consulta.
  * O não administrador precisa de `EXEC_SCRIPT` no contexto. A matriz é lida do banco pelo `profile_id` do contexto, com `EXISTS` sobre `tbsss_profile_script` e `tbsss_profile_env`, e não pelos conjuntos `ambientes`/`scripts` do contexto.
  * O administrador dispensa as dimensões 1 a 3, mas não a homologação em ambiente ativo.
  * O resultado é o mesmo do FAKE quando o contexto está atualizado (`perm_version`). Ele continua sendo só a lista de candidatos: a decisão por ambiente segue em `rbac.can_execute`.
* **`perm_version`:** qualquer alteração em perfil, na matriz do perfil, em `is_admin` ou em `active` incrementa `tbsss_profiles.perm_version` **na mesma transação**.
  * Desativar um usuário ou trocar o perfil dele também incrementa o `perm_version` dos perfis de origem e de destino. Por isso, uma edição de matriz aberta ao mesmo tempo nesses perfis recebe a mensagem de conflito e precisa ser recarregada.
* **Administrador só por administrador (CR-008, E1/R-05):** quem tem `MANAGE_USERS` ou `MANAGE_PROFILES` sem ser administrador **não** pode:
  * incluir um usuário num perfil administrativo nem mover alguém (inclusive a si) para um perfil administrativo;
  * redefinir a senha, desbloquear, desativar ou trocar o perfil de um usuário que esteja num perfil administrativo;
  * marcar ou desmarcar `is_admin` em qualquer perfil, incluir perfil com `is_admin = 'Y'` ou alterar um perfil administrativo (dados, matriz, ativação);
  * alterar a matriz (funcionalidades, ambientes, scripts) ou a ativação do **próprio** perfil.

  A checagem é do service, sobre os dados lidos do repositório (nunca do formulário), antes de gravar. A recusa usa a mensagem-padrão "Só administrador" do §2.4.2 (usuários ou perfis), sem gravar nem auditar (como as autoproteções); é registrada no log (WARN, `action = UPDATE`, com o login e a regra). O formulário mostra a mensagem no topo e mantém os dados digitados. A lista de perfis do formulário de usuários, para quem não é administrador, não oferece perfis administrativos.

#### B. Proteção do último administrador

Qualquer operação que possa reduzir o conjunto de administradores ativos executa, na mesma transação e antes da alteração:

```sql
SELECT u.id
  FROM {owner}.{prefixo}users u
  JOIN {owner}.{prefixo}profiles p ON p.id = u.profile_id
 WHERE u.active = 'Y' AND p.active = 'Y' AND p.is_admin = 'Y'
   FOR UPDATE OF u.active, p.is_admin WAIT 5
```

As operações cobertas são: desativar usuário, trocar o perfil de usuário, desativar perfil e remover `is_admin`. Se o conjunto resultante ficar vazio, a operação é rejeitada com `ROLLBACK`. O lock serializa operações concorrentes.

* **No contrato de repositório**, a proteção faz parte da própria operação de alteração (`profiles_update`; no F4.3, a de usuários): lock, cálculo do conjunto resultante e `UPDATE` ou rejeição, numa só chamada. O service nunca faz check-then-act com duas chamadas soltas.
* A rejeição é `RepoViolation(constraint='sss_ultimo_admin')`, uma regra de aplicação e não uma constraint do banco. A UI exibe a mensagem-padrão do §2.4.2: "Não pode ficar sem nenhum administrador ativo. Antes, dê acesso de administrador a outra pessoa."
* Um perfil `is_admin = 'Y'` sem usuários ativos não conta como administrador ativo.
* Para usuários (`repo_users.update`), a proteção vale ao desativar o usuário ou ao movê-lo para um perfil não administrativo (ou inativo). No Oracle, é o mesmo `SELECT ... FOR UPDATE WAIT 5`, na mesma transação do `UPDATE`.
* **Autoproteção no cadastro de perfis:** o usuário logado não pode remover `is_admin` nem desativar **o próprio perfil**. A tentativa é recusada com "Você não pode remover o acesso administrativo do seu próprio perfil." ou "Você não pode desativar o seu próprio perfil.", sem gravar nem auditar. Isso vale mesmo que existam outros administradores, e complementa a autoproteção da tela de usuários (§4.2).
  * Não há proteção contra um perfil **não** administrativo retirar da própria matriz `MANAGE_PROFILES` ou `MANAGE_USERS`. Quem fizer isso perde o acesso à tela no próximo clique, e um administrador pode restaurar a permissão.
* **Filtro de situação na lista de usuários:** Ativos, Inativos e **Bloqueados**, que são os usuários com `locked_until` ainda vigente (filtro `locked_at` do contrato).

#### B.1 Matriz de permissões na UI (`admin_profiles`)

* **Um único POST** com as três listas (funcionalidades, ambientes e scripts), revalidado inteiro no servidor.
* **Concorrência:** a tela envia o `perm_version` lido. `matrix_save` só grava se ele não tiver mudado; senão, `RepoConflict`.
* **Validação dos IDs:**
  * um ID inexistente ou não numérico rejeita a operação inteira;
  * só itens **ativos** podem ser adicionados;
  * associações já existentes a itens **inativos** aparecem marcadas, com o selo "inativo", e **podem ser removidas** (desmarcadas). Elas nunca podem ser readicionadas enquanto o item estiver inativo. O servidor recusa a adição e aceita a remoção;
  * **limite operacional:** a matriz trabalha com até 1.000 ambientes e 1.000 scripts cadastrados. Acima disso, IDs válidos ficariam de fora da validação, então o limite deve ser revisto antes de ser atingido.
* **Auditoria `PERM_UPDATE`:** o `detail` é o diff `+EXEC_SCRIPT, -VIEW_LOGS, +amb:PRODUCAO, -scr:carga_diaria` (por dimensão, rótulo e sinal). Salvar sem mudança não incrementa `perm_version` nem audita. O resumo do modal de confirmação usa o mesmo formato.
* **Perfil administrativo:** a matriz continua editável e registrada, com um aviso de que o perfil dispensa as dimensões 1 a 3 (mas não a homologação). Ela passa a valer se `is_admin` for removido.
* **Incluir perfil (CR-018b):** depois da inclusão, a tela abre a matriz do perfil novo, com a mensagem "Perfil incluído. Agora marque o que ele pode fazer."; um perfil sem permissões não serve para nada.
* **Desativar perfil:** o modal mostra a quantidade **e os logins** dos usuários ativos afetados (no máximo 20, seguidos de "e outros N"), que têm a sessão encerrada no próximo request pela revalidação (§4.2).

#### B.2 Consulta "Quem pode o quê" (`admin_profiles/who_can`, CR-004)

Responde às duas perguntas mais comuns do administrador, sem abrir perfil por perfil. A tela é só de consulta e exige `MANAGE_PROFILES`.

* **Por script:** escolhe-se um script e a tela lista os **perfis ativos** que podem executá-lo. Para cada perfil, mostra:
  * os **ambientes onde ele pode rodar** esse script: a interseção `profile_env ∩ homologação`, só com ambientes ativos. Para perfil admin, todos os ambientes ativos homologados;
  * quantos **usuários ativos** o perfil tem;
  * o motivo de cada perfil estar na lista: "administrador" ou "tem Rodar Scripts, o ambiente e o script" (o nome da funcionalidade vem do cadastro, CR-018b).
* **Por ambiente:** escolhe-se um ambiente e a tela lista os perfis ativos que o acessam e, para cada um, os scripts homologados ali que eles podem rodar.
* Perfis **inativos** aparecem num bloco separado, "Não valem agora (perfil inativo)". Script ou ambiente **inativo** gera um aviso no topo: "Este script está inativo: ninguém consegue rodá-lo agora."
* A regra usada é a mesma de `rbac.can_execute` (§4.3.A), aplicada perfil a perfil. O cálculo é feito no service com as leituras que já existem no contrato (`profiles_list`, `matrix_get`, catálogo e homologações), sem método novo.
* Cada perfil tem um link para a matriz dele (§4.3.B.1).
* A tela de perfis ganha o botão "Quem pode o quê".
* **Quadro "Quem pode rodar" (CR-017d) retirado:** saiu do formulário de edição do script no fd43cae (06/11/2026), substituído pelas associações diretas (perfis e ambientes) no próprio cadastro. A conta "por script" fica só nesta tela.

#### C. Escopo das funcionalidades operacionais

| Funcionalidade | Escopo |
|---|---|
| `EXEC_SCRIPT` | Criar tickets e reexecutar tickets próprios, sujeito a `can_execute`. **Perfil admin** reexecuta qualquer ticket que consegue ver. O novo ticket registra o admin como solicitante, então não há uso de privilégio alheio |
| `VIEW_LOGS` | Tickets de ambientes autorizados ao perfil (admin: todos). Respostas de parâmetros `sensitive = 'Y'` aparecem mascaradas. **Sem** `VIEW_LOGS`, quem tem `EXEC_SCRIPT` vê, lista e lê o log apenas dos **próprios** tickets |
| `CANCEL_TICKET` | Cancelar ticket de terceiro em ambiente autorizado, **junto com** `VIEW_LOGS` (CR-018a): só cancela quem enxerga o ticket na lista e no detalhe. Sem `VIEW_LOGS`, `CANCEL_TICKET` não vale para tickets de terceiros. A decisão é de `rbac.can_cancel`. **Sem** esta funcionalidade, o solicitante com `EXEC_SCRIPT` pode cancelar apenas os próprios tickets, mesmo que tenha perdido o acesso ao ambiente |
| `DOWNLOAD_OUTPUT` (CR-020a) | Navegar pelas saídas `AVAILABLE` dos tickets de ambientes autorizados ao perfil (admin: todos), inclusive de outras pessoas, e baixar o zip ou um arquivo dele (§5.9). O download pelo detalhe do ticket continua com a regra do log |
| `UPLOAD_ACCESS` (Fase 2) | Acessar o explorador operacional de Upload (`OPERAÇÃO → Upload`), sem filtro por script, sujeito às flags `ALLOW_UPLOAD`, `ALLOW_DOWNLOAD` e `ALLOW_DELETE` de cada diretório ativo cadastrado em `tbsss_upload_dirs` (§5.10). Fora dela, **403 Forbidden** |
| `SCRIPT_INPUT_ACCESS` | Acessar o explorador operacional de Entradas de Scripts (`OPERAÇÃO → Entradas de Scripts`, §5.10.1), restrito aos scripts ativos liberados ao perfil (admin: todos os scripts ativos; script inativo ou fora do perfil: **404**). Fora da funcionalidade, **403 Forbidden** |
| `MANAGE_UPLOAD_DIRS` (Fase 2) | Cadastrar, editar e desativar diretórios físicos de Upload em `ADMINISTRAÇÃO → Diretórios de Upload` (§5.11) |
| `MANAGE_SCRIPT_FILES` | Gerenciar arquivos, pastas, links simbólicos e backups (`.bkp/`) em `scripts_ambiente/` (`ADMINISTRAÇÃO → Arquivos de Scripts`, §5.12) |
| `MANAGE_SCHEDULES` | Criar e editar regras. O `user_id` da regra é o criador, e cada desdobro roda sob os privilégios vigentes desse usuário |
| `VIEW_TECH_DOCS` (CR-043) | Ler o `README.md` e o `AGENTS.md` em HTML (`AJUDA → Documentação técnica`, §2.4.3). O manual do usuário não exige funcionalidade: todo usuário autenticado o lê |

#### D. Catálogo canônico de funcionalidades (seed — 21 funcionalidades)

| Módulo | Código | Nome de exibição | Finalidade |
| :--- | :--- | :--- | :--- |
| `OPERATION` | `EXEC_SCRIPT` | Rodar Scripts | Preencher questionários e abrir tickets |
| `OPERATION` | `VIEW_LOGS` | Consultar Tickets | Acompanhar os tickets e ler o log em tempo quase real |
| `OPERATION` | `CANCEL_TICKET` | Cancelar Tickets | Cancelar tickets de terceiros nos ambientes consultados (com Consultar Tickets) |
| `OPERATION` | `DOWNLOAD_OUTPUT` | Baixar Saídas | Navegar pelas saídas dos tickets nos ambientes do perfil e baixar o zip ou um arquivo |
| `OPERATION` | `UPLOAD_ACCESS` | Upload de Arquivos | Navegar, enviar, baixar e gerenciar arquivos nos diretórios de Upload liberados |
| `OPERATION` | `SCRIPT_INPUT_ACCESS` | Entradas de Scripts | Acessar o explorador de arquivos de entrada dos scripts liberados ao perfil |
| `ADMIN` | `MANAGE_USERS` | Gestão de Usuários | Gerenciar operadores e credenciais |
| `ADMIN` | `MANAGE_PROFILES` | Gestão de Perfis | Gerenciar perfis e matrizes de permissão |
| `ADMIN` | `MANAGE_ENVIRONMENTS` | Gestão de Ambientes | Gerenciar ambientes e DSNs |
| `ADMIN` | `MANAGE_AGENT_ENVS` | Gerenciar Agentes por Ambiente | Definir quais agentes atendem cada ambiente (tbsss_agent_envs) |
| `ADMIN` | `MANAGE_SCRIPTS` | Gestão de Scripts | Cadastrar rotinas e homologação por ambiente |
| `ADMIN` | `MANAGE_SCRIPT_FILES` | Arquivos de Scripts | Gerenciar arquivos, pastas e versões de backup em scripts_ambiente/ |
| `ADMIN` | `MANAGE_PARAMETERS` | Gestão de Parâmetros | Gerenciar perguntas e flags reutilizáveis |
| `ADMIN` | `VIEW_PARAM_RECORDS` | Consultar Parâmetros Compartilhados | Consultar parâmetros compartilhados entregues aos scripts de cada ticket em params.csv |
| `ADMIN` | `MANAGE_PARAM_RECORDS` | Gerenciar Parâmetros Compartilhados | Criar, editar, ativar, desativar e excluir parâmetros compartilhados entregues em params.csv |
| `ADMIN` | `MANAGE_SCHEDULES` | Regras de Agendamento | Criar e gerenciar recorrências |
| `ADMIN` | `MANAGE_UPLOAD_DIRS` | Diretórios de Upload | Cadastrar e gerenciar diretórios físicos do módulo Upload |
| `ADMIN` | `MANAGE_SETTINGS` | Gerenciar Configurações | Ajustar os parâmetros do sistema guardados no banco (tbsss_settings); sem cadastro vale o padrão |
| `ADMIN` | `MANAGE_EXEC_GROUPS` | Grupos de Execução | Cadastrar grupos de scripts que rodam em sequência, com a regra de falha de cada passo |
| `ADMIN` | `VIEW_TECH_DOCS` | Documentação Técnica | Ler a documentação técnica (README e AGENTS) na tela |
| `ADMIN` | `VIEW_AUDIT` | Auditoria | Consultar a trilha de auditoria e os agentes |

* O seed (FAKE e `init_db.py`) grava os nomes e as finalidades **exatamente** como nesta tabela, com acentuação e na ordem do `ddl_builder.FEATURE_CATALOG`. A matriz de perfis exibe esses textos.
* Origem: `SCRIPT_INPUT_ACCESS` (21ª, só `ADMINISTRADOR` no seed; bancos já criados a recebem pelo `06_add_script_input_access`, §11.1); `VIEW_TECH_DOCS` (CR-043, D-M1; só `ADMINISTRADOR` no seed; bancos já criados a recebem pelo `05_add_view_tech_docs`, §11.1); `DOWNLOAD_OUTPUT` (CR-020a); `UPLOAD_ACCESS` e `MANAGE_UPLOAD_DIRS` (Fase 2, substituindo as permissões legadas de Entrada e Pasta de Arquivos); `MANAGE_SCRIPT_FILES` (módulo Arquivos de Scripts). No seed, `UPLOAD_ACCESS`, `SCRIPT_INPUT_ACCESS`, `MANAGE_UPLOAD_DIRS` e `MANAGE_SCRIPT_FILES` ficam inicialmente com `ADMINISTRADOR` (atribuíveis a outros perfis pela tela de Gestão de Perfis). `MANAGE_AGENT_ENVS` (Etapa 2, decisão D3 de 17/12/2026) separa da Gestão de Ambientes a definição de quais agentes atendem cada ambiente; no seed, só o `ADMINISTRADOR` a recebe. `MANAGE_EXEC_GROUPS` (CR-042, decisão D-G4 de 18/12/2026) cobre só o cadastro dos grupos de execução; no seed, só o `ADMINISTRADOR` a recebe. A tela é Administração > Grupos de Execução (§2.4.3, fase G4 do CR-042).
* **Não existe tela de cadastro de funcionalidades.** O catálogo é fixo: cada código está ligado a rotas e guardas no código (`ui_menu.py`, `_require_func`), então um código novo sem rota não teria efeito. Novas funcionalidades entram por change request, com seed e código no mesmo pacote.
* A associação perfil × funcionalidade (`tbsss_profile_feature`) é editada **somente** na aba Funcionalidades da matriz de permissões (§4.3.B.1), no mesmo POST de ambientes e scripts.

#### D.1 Perfis e Usuários Padrão Homologados (Seed Inicial)

O processo de inicialização do banco (`init_db.py` e script SQL de implantação) cadastra de forma idempotente a matriz operacional inicial e os usuários para demonstração e homologação das telas (UI Freeze):

1. **Perfis de Acesso (`tbsss_profiles`):** a descrição é a do `ddl_builder.DEFAULT_PROFILES` (o seed do FAKE usa outros textos para `ADMINISTRADOR` e `OPERADOR`). Todos os perfis recebem todos os scripts do seed em `tbsss_profile_script`.
  * **`ADMINISTRADOR`** ("Acesso irrestrito a todas as funcionalidades e ambientes", `is_admin = 'Y'`): as 21 funcionalidades e os 5 ambientes do seed. Substituiu `ADMINISTRATOR`.
   * **`OPERADOR`** ("Operador Geral de Ambientes", `is_admin = 'N'`): `EXEC_SCRIPT`, `VIEW_LOGS`, `CANCEL_TICKET` e `DOWNLOAD_OUTPUT` em `CLONE2`, `CLONE1`, `CLONE6`, `CLONE7` e `GFPREPROD` (`UPLOAD_ACCESS` e `SCRIPT_INPUT_ACCESS` podem ser concedidas na matriz do perfil). Substituiu `OPERATOR_PROD`.
   * **`CONSULTA`** ("Perfil de Apenas Leitura e Consulta", `is_admin = 'N'`): só `VIEW_LOGS`, nos mesmos ambientes; sem disparo nem cadastro. Substituiu `READ_ONLY`.
   * O perfil `OPERATOR_HML` saiu do seed.

2. **Usuários Padrão Homologados (`tbsss_users`):**
   * **`admin`** (`Super Administrador`): perfil `ADMINISTRADOR`.
   * **`op.prod`** (`Operador Producao`): perfil `OPERADOR`.
   * **`consulta`** (`Auditor e Consulta`): perfil `CONSULTA`.
   * O usuário `op.hml` saiu do seed.
   * **Credencial inicial de homologação:** senha `Sss@Homolog2026!` (hash PBKDF2-SHA256, 200k iterações: `pbkdf2_sha256$200000$8007db1bd770663178d0f1b1a129140c$9d9604af27e21326e982e5e7c64bfdd868c0995a97181b5a9695149755852d63`). **Exceção:** com `--admin-login`, o administrador indicado recebe a senha de `SSS_BOOTSTRAP_ADMIN_PASSWORD` ou digitada (`getpass`, com confirmação e a política do §4.2); um login fora do seed vira um usuário a mais no `ADMINISTRADOR` (`ddl_builder.seed_users`).
   * **Idempotência:** o `MERGE` do seed atualiza nome e perfil, reativa (`active = 'Y'`) e grava `updated_*` com `SYSTEM:init_db` quando algo muda. A senha existente nunca é trocada.
   * **Banco em uso:** os perfis renomeados (`11966d7`) só vêm num esquema novo (`01_deploy`). Num esquema em uso, não rode o `init_db` nem SQL avulso: renomeie os perfis pela tela e mova os usuários (tudo auditado). Perfis e usuários antigos (`ADMINISTRATOR`, `OPERATOR_PROD`, `READ_ONLY`, `OPERATOR_HML`, `op.hml`) continuam no banco até essa troca.

#### E. Tela "O que eu posso fazer" (`default/permissions`, CR-004)

Qualquer usuário logado pode abrir. Ela responde, em linguagem simples (§2.4.2), "o que eu posso fazer aqui?". O acesso fica no cabeçalho, ao lado de "Minha senha", e a mensagem de 403 aponta para ela.

* **Meu perfil:** nome do perfil e, se for administrador, a frase "Seu perfil é de administrador: você pode usar todas as telas e rodar qualquer script ativo, nos ambientes ativos onde ele foi liberado."
* **Telas que posso usar:** as funcionalidades do perfil, com o nome e a finalidade do §4.3.D e um link para cada tela.
* **Onde posso rodar scripts:** os ambientes ativos do perfil, com a descrição de cada um.
* **Scripts que posso rodar (CR-018b):** quantos scripts o usuário pode rodar, com o botão "Abrir Rodar um script". Os ambientes de cada script, as perguntas e a última execução ficam só nos cartões (§5.8).
* **Por que um script não aparece:** só para os scripts **associados ao perfil** (`profile_script`) que não podem rodar em nenhum ambiente. O motivo vem de `can_execute` em frase simples:
  * "o script está desativado";
  * "o script não foi liberado em nenhum dos seus ambientes";
  * "o ambiente está desativado";
  * "seu perfil não tem Rodar Scripts" (o nome vem do cadastro da funcionalidade, CR-018b).

  Scripts fora do perfil **nunca** são listados, para não revelar o catálogo.
* Sem `EXEC_SCRIPT`: a seção de scripts mostra "Você ainda não pode rodar scripts. Peça ao administrador, se precisar."
* No fim da página: "Precisa de mais acesso? Fale com o administrador do sistema." Não há pedido de acesso pelo sistema.
* Usa o contexto da sessão revalidado (§4.2) e as leituras do catálogo que já existem. Não grava nada e não audita.

### 4.4 Auditoria

Toda ação sensível grava uma linha em `tbsss_audit` **na mesma transação** da ação:

* login (OK, falha, bloqueio) e logout (o logout também revoga as sessões do usuário, §4.2, CR-008 E2);
* criação, cancelamento e reexecução de ticket;
* download da saída de um ticket, pela tela de Saídas ou pelo detalhe do ticket (`OUTPUT_DOWNLOAD`, CR-020a). É uma leitura: a linha é gravada pelo service antes do envio, como a exportação da auditoria;
* operações do módulo Upload em disco (`UPLOAD_FILE`, `UPLOAD_MKDIR`, `UPLOAD_DOWNLOAD`, `UPLOAD_DELETE`, Fase 2, §5.10), entidade `tbsss_upload_dirs`, com `entity_id` do diretório;
* inserção, alteração e desativação em qualquer cadastro (inclusive `tbsss_upload_dirs`);
* alteração dos agentes de um ambiente (`AGENT_ENVS_UPDATE`, Etapa 2, tela Agentes por Ambiente);
* alteração de uma configuração e a volta ao padrão (`SETTINGS_UPDATE`, CR-040, tela Configurações); gravar o mesmo valor ou voltar ao padrão uma chave sem cadastro não audita;
* disparo, cancelamento e retomada de uma execução de grupo (`GROUP_RUN_CREATE`, `GROUP_RUN_CANCEL`, `GROUP_RUN_RESUME`, CR-042), gravados pelo repositório na transação da ação, além da auditoria do ticket do passo; o fim da execução (`GROUP_RUN_FINISH`, ator `SYSTEM:<agente>`) é gravado pelo agente no avanço (§8.1);
* alteração de matriz de permissão;
* pausa automática de agendamento;
* início e fim de agente.

O campo `detail` nunca contém segredos nem valores de parâmetros sensíveis.

* **Mesma transação:** a linha de auditoria é gravada pelo **próprio repositório**, na operação que recebe `audit=`. Isso vale também para o login (§4.2). O service nunca grava a auditoria numa chamada separada, salvo nas **leituras auditadas** (`AUDIT_EXPORT`, `OUTPUT_DOWNLOAD`, `UPLOAD_DOWNLOAD` e `SCRIPT_INPUT_DOWNLOAD`) e nas operações em disco dos módulos Upload e Entradas de Scripts (`UPLOAD_FILE`, `UPLOAD_MKDIR`, `UPLOAD_DELETE`, `SCRIPT_INPUT_UPLOAD`, `SCRIPT_INPUT_MKDIR` e `SCRIPT_INPUT_DELETE`), que não têm gravação de negócio na tabela de metadados: a linha é gravada por `RepoUploadDirs.register_operation_audit` / `RepoAudit.register`.
* **Entidade de cada ação:**

| Ação | `entity` | `entity_id` |
|---|---|---|
| `LOGIN_*`, `LOGOUT` | `tbsss_users` | id do usuário (nulo para login inexistente) |
| `TICKET_*` | `tbsss_tickets` | id do ticket |
| `CREATE`, `UPDATE`, `DEACTIVATE` (cadastros) | tabela do cadastro | id do registro |
| `PERM_UPDATE` | `tbsss_profiles` | id do perfil |
| `AGENT_ENVS_UPDATE` (Etapa 2) | `tbsss_environments` | id do ambiente; o `detail` é `agents: <antes> -> <depois>`, com `(nenhum)` para a lista vazia |
| `SETTINGS_UPDATE` (CR-040) | `tbsss_settings` | nulo; o `detail` é `<escopo> <chave>: <antes> -> <depois>`, com `padrao (<valor>)` quando não há linha (ex.: `agente0001 max_parallel_jobs: padrao (8) -> 4` e, na volta, `agente0001 max_parallel_jobs: 4 -> padrao (8)`; lista vazia: `padrao (vazio)`), tudo em ASCII (decisão D-H2a) |
| `GROUP_RUN_CREATE`, `GROUP_RUN_CANCEL`, `GROUP_RUN_RESUME`, `GROUP_RUN_FINISH` (CR-042) | `tbsss_group_runs` | id da execução; o `detail` começa por `grupo <nome> execucao #<id>:` e diz o disparo (passos e prioridade), o passo cancelado com o ticket e o resultado, ou o passo retomado com o estado anterior e os tickets (`ticket #<antigo> -> #<novo>`), sem respostas de parâmetros e em ASCII (D-H2a). Na Auditoria, o id leva ao detalhe da execução (`exec_groups/view`, com a regra de Tickets) |
| `CREATE`, `UPDATE`, `DEACTIVATE`, `ACTIVATE` dos grupos (CR-042) | `tbsss_exec_groups` | id do grupo; o `detail` diz os campos do cabeçalho (`name: A -> B`) ou o passo: `passo 3: incluido (script: <nome> (#<id>); environment: ...; on_failure: ...; params: ...)`, `passo 2: environment: A -> B`, `passo 3 movido para 2 (script <nome>, ambiente <amb>)` e `passo 1 removido (...); passos seguintes renumerados`. Resposta sigilosa sai como `******`, ou `****** (alterado)` quando muda, em ASCII (D-H2a) |
| `SCHEDULE_PAUSE` | `tbsss_schedules` | id da regra |
| `AGENT_START`, `AGENT_STOP` | `tbsss_agents` | id do agente |
| `PURGE` | só nas linhas antigas: o purge foi retirado no CR-030 (a limpeza manual do §11.3 não audita) | nulo |
| `SCHEMA_MIGRATE` (CR-007, D4) | `tbsss_control` | `1` (a linha de controle) |
| `AUDIT_EXPORT` | `tbsss_audit` | nulo |
| `OUTPUT_DOWNLOAD` (CR-020a) | `tbsss_tickets` | id do ticket; o `detail` diz se foi o zip completo ou qual arquivo, com o tamanho |
| `UPLOAD_FILE`, `UPLOAD_MKDIR`, `UPLOAD_DOWNLOAD`, `UPLOAD_DELETE` (Fase 2) | `tbsss_upload_dirs` | id do diretório; o `detail` traz `dir=<CODE>`, `subpath`, arquivo/pasta, tamanho e, no envio, se foi novo ou sobrescrita e o prefixo do sha256 |
| `SCRIPT_INPUT_UPLOAD`, `SCRIPT_INPUT_MKDIR`, `SCRIPT_INPUT_DOWNLOAD`, `SCRIPT_INPUT_DELETE` | `tbsss_scripts` | id do script; o `detail` traz `dir=script_<id>`, `script=<nome>`, `subpath`, arquivo/pasta, tamanho e, no envio, se foi novo ou sobrescrita e o prefixo do sha256 |

  O filtro "Entidade" da consulta oferece exatamente as tabelas acima.
* **Atores do sistema:** `SYSTEM:<agent_id>` (agente), `SYSTEM:init_db` (`init_db.py`), `SYSTEM:purge` (o purge, retirado no CR-030; só nas linhas antigas) e `SYSTEM:seed` (seed FAKE). Por isso `init_db`, `seed` e `purge` não podem ser `agent_id` (§8.12).
* **Trilha protegida (CR-007, D1b):** as contas web e agente só têm `SELECT`/`INSERT` em `tbsss_audit` (o agente, só `INSERT`); só a limpeza manual apaga (§11.3, CR-030). Nenhuma conta de aplicação a altera.
* **Limites da coluna:** `actor` tem até 40 caracteres e é obrigatório (nunca é preenchido com um valor padrão). `detail` é cortado em 1.000 caracteres, com `...` no final. O FAKE recusa a gravação fora desses limites, como o Oracle.
* **Colunas de registro (CR-006):** cada tabela guarda só quem criou o registro e quem fez a **última** alteração de negócio (§10), com o mesmo ator da linha de auditoria e na mesma transação. O histórico completo fica aqui, até a limpeza manual da auditoria (§11.3); as colunas de registro não são apagadas.

**Cadastros** (padrão em `docs/ADMIN_CRUD_PATTERN.md`):

| Situação | Ação | `detail` |
|---|---|---|
| Inclusão | `CREATE` | `campo: valor` **somente dos campos preenchidos**: campos vazios são omitidos. Todos os campos do formulário entram, inclusive `description` (parâmetros e scripts), `stage` e `sort_order` (scripts). Referências aparecem pelo nome, e o campo pelo nome técnico, em inglês: `profile: OPERADOR` |
| Alteração | `UPDATE` | `campo: antigo -> novo` (seta em ASCII, §2.2), só dos campos que mudaram (salvar sem mudança não audita) |
| Desativação | `DEACTIVATE` | `active: Y -> N`, mais o impacto (ex.: `agendamentos ativos afetados: 2`) |
| Reativação | `UPDATE` | `active: N -> Y` (não existe ação de reativação própria, salvo nos Parâmetros Compartilhados, exceção abaixo, e nos grupos de execução, que gravam `ACTIVATE`, CR-042) |

**Exceção: Parâmetros Compartilhados** (`tbsss_param_records`, §5.13; decisão H-2 de 17/12/2026). É o único cadastro com exclusão física, e as ações próprias deixam a trilha da tela mais clara: a reativação grava `ACTIVATE` e a exclusão grava `DELETE`; inclusão, alteração e desativação seguem `CREATE`, `UPDATE` e `DEACTIVATE`. O `detail` é um resumo do registro, e não a lista `campo: antigo -> novo`: `Registro de parametro compartilhado cadastrado (group=…, order=…, active=…)` na inclusão, `… atualizado (group=…, order=…, active=…)` na gravação do formulário (que também usa `ACTIVATE` ou `DEACTIVATE` quando a situação muda), `… desativado` ou `… reativado (id=…, group=…)` e `… excluido (id=…, group=…, order=…)`. A entidade é `tbsss_param_records`, com o id do registro.

Todo `detail` passa pelo `masking.py`, inclusive os de vínculos de parâmetros, homologação e matriz, e é limitado a 1.000 caracteres. Valores de parâmetros sensíveis aparecem sempre como `****`.

**Consulta e exportação** (tela `audit/index`, `VIEW_AUDIT`, decisões do F6.1):

* Filtros: período (`de`/`até`, por dia, inclusivos), ator (trecho), ação (catálogo da tabela 16), entidade, `entity_id` e IP (trecho). Ordenação `created_at DESC, id DESC` e página de no máximo 100 linhas.
* Período padrão: últimos 7 dias. Período máximo: 90 dias. Acima disso, até 366 dias, só com filtro seletivo: ator, ou entidade + ID.
* O `detail` é sempre exibido escapado (truncado com "ver mais"), e passa de novo pelo `masking.py` na leitura.
* **Nomes simples (CR-018b):** nos filtros e na tabela, a ação e a entidade aparecem com o nome simples (`audit_service.ACTION_LABELS` e `ENTITY_LABELS`: "Cancelamento de ticket", "Tickets"), e a ação também com o código ao lado. A URL dos filtros, o CSV e o banco continuam com os códigos.
* O ID vira link só quando a entidade tem tela (tickets, agendamentos, usuários, perfis, ambientes, scripts e parâmetros) **e** o usuário tem a funcionalidade dessa tela. Nos outros casos, o ID aparece como texto.
* **Exportação CSV** (`audit/export`):
  * por `POST` com CSRF, porque grava auditoria e `GET` nunca altera estado;
  * mesmos filtros e mesmo RBAC da tela;
  * streaming de no máximo 50.000 linhas (as mais recentes);
  * UTF-8 com BOM, separador `;`, cabeçalho em português e datas `AAAA-MM-DD HH:MM:SS`;
  * neutralização de *CSV injection*: texto iniciado por `=`, `+`, `-`, `@`, TAB ou CR recebe o prefixo `'`;
  * auditada com a ação `AUDIT_EXPORT` (entidade `tbsss_audit`, `detail` = filtros + quantidade de linhas), gravada antes do streaming. O arquivo para no ID anterior ao dessa linha.
  * **Quantidade registrada:** o `id` da linha de auditoria é obtido primeiro (`seq.NEXTVAL`, §2.7), e `id_max = id − 1`. A quantidade é contada sobre os filtros com `id <= id_max` e limitada a 50.000, por um `COUNT` no banco (`RepoAudit.count`, CR-018c), sem ler as linhas. Só então a linha é gravada, com essa quantidade, e o streaming lê o mesmo conjunto. Assim, a contagem e o arquivo correspondem ao mesmo recorte.
* Contrato: `RepoAudit.count(filters, limit)` conta o recorte (o mesmo filtro e o mesmo teto do `iterate`) e `RepoAudit.iterate(filters, limit)` alimenta o streaming (no Oracle, um cursor com `arraysize`, sem paginação por offset). O filtro `id_max` delimita o conjunto exportado.

---

## 5. Ciclo de Vida do Ticket

### 5.1 Estados e transições

| Estado | Significado |
|---|---|
| `PENDING` | Na fila. Pode ser reservado (claim) quando `scheduled_at <= SYSDATE`; antes disso, está agendado para o futuro |
| `RUNNING` | Reservado e em execução no agente dono |
| `SUCCESS` | Encerrado com código 0 |
| `FAILED` | Erro, timeout, falha de pré-validação, nó offline, órfão etc. |
| `CANCELLED` | Interrompido por solicitação explícita |

| Transição | Executor | Condição SQL obrigatória |
|---|---|---|
| `PENDING → RUNNING` | Agente (claim) | `WHERE status = 'PENDING' AND cancel_requested = 'N'` |
| `PENDING → CANCELLED` | Web | `WHERE status = 'PENDING'` |
| `RUNNING → SUCCESS / FAILED / CANCELLED` | Agente dono | `WHERE status = 'RUNNING' AND agent_id = :agent_id` |
| `RUNNING → FAILED (NODE_OFFLINE)` | Qualquer outro agente | `heartbeat_at` defasado (§8.8) |
| `RUNNING → PENDING` (devolução, CR-007, R-03) | Agente dono | `WHERE status = 'RUNNING' AND agent_id = :agent_id AND process_id IS NULL AND cancel_requested = 'N'`, e só quando o script nunca foi iniciado: sem `.sss_proc` **e** sem `.sss_spawn` (§8.7; CR-008, R-01 e R-02), e por erro de rede ou prazo do banco (CR-008, R-07). Limpa `agent_id`, `started_at` e `heartbeat_at` |
| `RUNNING → CANCELLED` (devolução com cancelamento pedido, CR-008, R-02) | Agente dono | Mesmas condições da devolução, mas com `cancel_requested = 'Y'`: em vez de voltar à fila, o ticket é finalizado `CANCELLED`/`CANCEL_USER`/`-1`, com `finished_at = SYSDATE` e `updated_by = 'SYSTEM:<agent_id>'` |

Os estados `SUCCESS`, `FAILED` e `CANCELLED` são **terminais e imutáveis**. Toda transição é um `UPDATE` condicional. Se `rowcount = 0`, a transição perdeu a corrida e o código deve tratar o caso, nunca ignorá-lo.

* **Sem retentativa automática (CR-007, R-18):** um ticket encerrado com falha (inclusive `NODE_OFFLINE`, `FENCED`, `ORPHAN_PROCESS` e `SHUTDOWN`) nunca é executado de novo sozinho. Ele roda outra vez só por reexecução (§5.5) ou, se veio de um agendamento, na próxima ocorrência da regra. A única volta à fila é a devolução acima, quando o script não chegou a ser iniciado.

### 5.2 Catálogo de `status_reason` e `return_code`

| Status | `status_reason` | `return_code` |
|---|---|---|
| `SUCCESS` | `EXIT_OK` | `0` |
| `FAILED` | `EXIT_ERROR` | código do processo (`> 0`) |
| `FAILED` | `KILLED_SIGNAL` | `128 + signum` (morte por sinal não solicitado) |
| `FAILED` | `TIMEOUT` | `-3` |
| `FAILED` | `NODE_OFFLINE` | `-2` |
| `FAILED` | `ORPHAN_PROCESS` | `-2` |
| `FAILED` | `FENCED` | `-2` |
| `FAILED` | `PRECHECK_FAILED` | `-4` |
| `FAILED` | `SPAWN_ERROR` | `-4` |
| `FAILED` | `SHUTDOWN` | `-6` |
| `CANCELLED` | `CANCEL_USER` | `-1` |

* `OWNERSHIP_LOST` é um **evento de log** do agente. Ele nunca é gravado no ticket, que já foi finalizado por outro nó.
* `Popen.returncode` negativo (morte por sinal) é convertido para `128 + abs(returncode)`.
* **Motivo técnico no log (CR-007, R-18 / Fase 4):** antes de gravar `PRECHECK_FAILED` ou `SPAWN_ERROR`, o agente anexa diretamente ao arquivo de log em disco (`executor.append_ticket_sss_line`) a linha `[SSS] pre-validacao recusada: <código> (agente <agent_id>)` ou `[SSS] falha ao iniciar: <classe do erro> (agente <agent_id>)`, sem o caminho do arquivo. Códigos da pré-validação: os do `path_guard` (§8.5), `INVALID_JSON`, `INVALID_STRUCTURE`, `INVALID_ARGS`, `UNSUPPORTED_VERSION`, `INTERPRETER_NOT_ALLOWED`, `SCRIPT_INACTIVE`, `NOT_HOMOLOGATED`, `ENVIRONMENT_INACTIVE`, `NO_PERMISSION` e `REGISTRATION_CHANGED`. Um erro inesperado antes do spawn também vira `PRECHECK_FAILED`: erro de banco que não é de rede nem de prazo grava `[SSS] DB_ERROR: <ORA-nnnnn>`; qualquer outro grava `[SSS] pre-validacao recusada: <classe do erro> (agente <agent_id>)`. O mesmo vale para as finalizações pelo startup check, com `[SSS] <motivo>: <detalhe>`.

#### 5.2.1 Explicação ao usuário (CR-004)

Na interface, a situação do ticket usa **nomes simples** (§2.4.2), sempre com ícone e cor. O código técnico fica como informação secundária no detalhe.

| Status | Nome na tela |
|---|---|
| `PENDING` | Esperando |
| `RUNNING` | Rodando |
| `SUCCESS` | Deu certo |
| `FAILED` | Deu erro |
| `CANCELLED` | Cancelado |

Os filtros da lista de tickets usam os mesmos nomes. A auditoria, o CSV e o banco continuam com os códigos.

**Lista de tickets (CR-018b):** a coluna e o filtro se chamam "Situação". A coluna mostra o nome simples da situação e, nos erros, o nome simples do motivo (`ui_helpers.REASON_NAMES`, por exemplo "Passou do tempo máximo"); o código técnico (`status_reason`) não aparece na lista, só na descrição exibida ao passar o mouse e no detalhe.

**Filtro por solicitante (CR-018a):** só aparece e só vale para quem vê o login das pessoas (`VIEW_AUDIT` ou administrador, a mesma regra de `ui_helpers.visible_actor`, CR-008 E5). Para os demais, o solicitante aparece como "você" ou "outra pessoa", e um `requested_by` com login alheio é ignorado pelo serviço (`ticket_service.allowed_filters`), não só pela tela; o próprio login continua aceito.

**Frase do que aconteceu e o que fazer** (exibida no topo do detalhe, §5.7; `{…}` é preenchido pelo servidor):

| Situação | O que aconteceu | O que fazer agora |
|---|---|---|
| `PENDING`, `scheduled_at` no futuro | "Está agendado para começar em {data} às {hora}." | "Não precisa fazer nada. Se não quiser mais, cancele." |
| `PENDING`, já pode rodar | "Está na fila, esperando um servidor livre." | "Não precisa fazer nada. Esta página se atualiza sozinha." |
| `RUNNING` | "Está rodando agora. Começou há {tempo}." | "Acompanhe o log abaixo." |
| `RUNNING` com cancelamento pedido | "O cancelamento foi pedido. O servidor está parando o script." | "Espere alguns segundos." |
| `EXIT_OK` | "Terminou e deu certo." | — |
| `EXIT_ERROR` | "O script rodou, mas terminou avisando que algo deu errado (código {n})." | "Veja o fim do log para entender o erro. Se não souber resolver, envie o número deste ticket ao responsável pelo script." |
| `KILLED_SIGNAL` | "O script foi interrompido de repente pelo servidor." | "Tente de novo. Se acontecer outra vez, avise o suporte com o número deste ticket." |
| `TIMEOUT` | "O script demorou mais do que o tempo máximo ({tempo}) e foi parado." | "Confira se as respostas estão certas e tente de novo. Se o script costuma demorar mais, peça ao administrador para aumentar o tempo máximo." |
| `NODE_OFFLINE` | "O servidor que rodava o script parou de responder." | "Tente de novo: outro servidor pode assumir." |
| `ORPHAN_PROCESS` | "O servidor foi reiniciado e perdeu o controle do script." | "Tente de novo." |
| `FENCED` | "O servidor perdeu contato com o banco de dados e parou o script por segurança." | "Tente de novo em alguns minutos." |
| `PRECHECK_FAILED` | "O script não pôde começar: o servidor não encontrou o arquivo (ou, com caminho relativo, não tem a pasta base), ou ele não está liberado." | "Avise o administrador com o número deste ticket." (o código do motivo fica no fim do log) |
| `SPAWN_ERROR` | "O servidor não conseguiu iniciar o script." | "Avise o administrador com o número deste ticket." |
| `SHUTDOWN` | "O servidor foi desligado enquanto o script rodava." | "Tente de novo." |
| `CANCEL_USER` | "A execução foi cancelada a pedido." | — |
| Motivo desconhecido | "Terminou com um motivo que o sistema não conhece ({código})." | "Avise o suporte com o número deste ticket." |

O catálogo fica num único lugar do código (`ui_helpers.py`), consumido pelas views e testado por `test_ui_helpers.py`. Os textos técnicos atuais de `reason_description` continuam existindo para o suporte e aparecem no detalhe como "Detalhe técnico".

### 5.3 Prioridade

* Escala de **1 (mais alta) a 4 (mais baixa)**, padrão 2.
* Prioridade 1 é reservada a perfis admin. No desdobro, se o responsável pela regra deixou de ser admin, o ticket sai com prioridade 2 (§7.5, passo 2).
* A fila ordena pela **prioridade efetiva**, depois pelo início da espera (`GREATEST(scheduled_at, created_at)`) e depois `id` (§8.2, CR-013).
* **Envelhecimento (CR-007, R-07):** a prioridade efetiva é `GREATEST(1, priority − FLOOR(minutos na fila / queue_aging_min))`, com os minutos contados desde `GREATEST(scheduled_at, created_at)` (CR-008, R-20): um ticket criado já vencido (desdobro atrasado, R-27 do CR-007, ou disparo com horário passado na fila) não herda a idade da ocorrência e não passa à frente de quem já esperava. Com o `queue_aging_min`, fixo em 60 desde o CR-032 (§12.1, a linha no config só gera aviso), um ticket de prioridade 4 chega a 1 depois de 3 horas na fila. A prioridade gravada no ticket não muda.

### 5.4 Criação manual de ticket (transação única)

1. Validar o CSRF e `rbac.can_execute` (contexto, script, ambiente e homologações).
2. Carregar o vínculo `tbsss_script_param` + `tbsss_parameters` (ativos) do script.
3. Validar as respostas e compilar o snapshot (§6). Em caso de erro, retornar o erro por campo, sem gravar nada.
4. Gravar o `scheduled_at` informado (opcional, padrão `SYSDATE`). O interpretador digitado (opcional, CR-025, §8.5) vai no snapshot, em `tbsss_tickets.interpreter_path` (CR-026) e na auditoria.
   * Ele deve ser `>= SYSDATE` **exato**, sem tolerância de minuto: um horário no minuto corrente, mas anterior ao `SYSDATE`, é recusado.
   * O limite superior é `SYSDATE + 366` dias (CR-007, D2). Acima disso, o campo é recusado: "Escolha uma data até {data}."
   * O valor digitado no campo de data e hora do navegador é interpretado como horário de parede do servidor Oracle (§7.1). A tela informa isso ao lado do campo.
5. Obter o `id` com `SELECT sq_{prefixo}tickets.NEXTVAL FROM DUAL` (`db_conn.next_id`) e gravar o ticket com esse `id`, com `submitted_params` contendo o JSON do snapshot e `created_by` (`:actor`) = login do solicitante (§10, CR-006):

   ```sql
   INSERT INTO {owner}.{prefixo}tickets (id, script_id, environment, requested_by, source_ip, agent_id, process_id,
          process_start, script_path, interpreter_path, status, priority, cancel_requested, status_reason,
          parent_ticket_id, schedule_id, submitted_params, return_code, scheduled_at,
          started_at, heartbeat_at, finished_at, created_at, created_by, updated_at, updated_by)
   VALUES (:id, :script_id, :environment, :requested_by, :source_ip, :agent_id, :process_id,
          :process_start, :script_path, :interpreter_path, :status, :priority, :cancel_requested, :status_reason,
          :parent_ticket_id, :schedule_id, :submitted_params, :return_code,
          NVL(:scheduled_at, SYSDATE), :started_at, :heartbeat_at, :finished_at, SYSDATE, :actor, NULL, NULL)
   ```

   O `scheduled_at` em branco vira `SYSDATE` no próprio `INSERT`, e `created_at` é sempre `SYSDATE`.
6. Auditoria `TICKET_CREATE` (na reexecução, `TICKET_RERUN`, §5.5) e `COMMIT`. Em qualquer exceção, `ROLLBACK`.

* **Caminho do script na criação (CR-005, D4; CR-011, S1; CR-023):** o nó web valida `path_file` conforme a §8.5 ("Onde cada coisa é conferida"): o formato sempre e, no caminho absoluto, as pastas do sistema e a da aplicação. O arquivo não é conferido no nó web; a validação definitiva fica no claim (§8.4), no servidor do agente.
* **Respostas no snapshot (`submitted_params`):** desde a Fase 5, o conjunto de respostas e metadados cabe em `VARCHAR2(4000 CHAR)` (validado por `params_compiler.validate_json_size` em caracteres e bytes UTF-8). Respostas sem valor (`None`) ficam registradas como `null` no snapshot e `CHECKBOX` como booleano (`true`/`false`).
* **O contexto é conferido de novo na execução (CR-007, D2):** se, até o claim, o solicitante perder a permissão, o usuário ou o perfil forem desativados, ou o ambiente for desativado, o agente recusa com `PRECHECK_FAILED` e o subcódigo `NO_PERMISSION` ou `ENVIRONMENT_INACTIVE` (§8.4). O ticket agendado para o futuro não "guarda" a permissão da época da criação.

**Clareza no disparo (CR-004):**

* **Explicação das etapas:** cada etapa diz em uma frase o que fazer.
  * "1. Escolha o script, que é a rotina que você quer rodar."
  * "2. Escolha o ambiente, que é onde ela vai rodar."
  * "3. Responda às perguntas."
* **Entrada única (CR-017b):** o script é escolhido nos cartões de Rodar um script (§5.8). `tickets/new` sem `script_id` (e sem `rerun`) redireciona para `tickets/catalog`; "Trocar script" volta aos cartões.
* **Um ambiente só (CR-017b):** se o script pode rodar em um único ambiente para o usuário, `tickets/new?script_id=…` abre direto na etapa 3, com esse ambiente, e não mostra "Trocar ambiente".
* **Sem pré-visualização separada (CR-017b):** o comando aparece só no modal de confirmação ("Comando que será executado"), montado pelo mesmo `tickets/preview` do resumo em frase.
* **Ajuda da prioridade:** "1 é a mais alta." e "Na fila, quem espera mais sobe de prioridade: a cada {queue_aging_min} minutos, um nível." (§5.3).
* **Exemplo em cada pergunta**, gerado pelo tipo do parâmetro, sem coluna nova. Vem junto da `description` do parâmetro, se houver:

  | Tipo | Texto de ajuda |
  |---|---|
  | `DATE` | "Use o formato AAAA-MM-DD, por exemplo {hoje}." |
  | `NUMBER` | "Use só números, com ponto para decimais, por exemplo 10 ou 2.5." |
  | `SELECT` | "Escolha uma das opções da lista." |
  | `CHECKBOX` | "Marque para sim; deixe desmarcado para não." |
  | `TEXT` com regex | "Siga o formato pedido pelo cadastro." (a `description` vem antes, pela montagem abaixo) |
  | `TEXT` sem regex | A `description` do parâmetro, se houver |

  Obrigatório aparece como "(obrigatório)" no rótulo, e não só com asterisco.

  **Montagem do texto de ajuda** de cada campo, nesta ordem e em frases separadas: a `description` do parâmetro, o exemplo do tipo e, por último, uma destas frases (só uma):
  * campo sensível com valor já salvo (edição de agendamento): "Valor sigiloso já salvo (não exibido): deixe em branco para manter o valor atual.";
  * campo sensível com padrão configurado: "Valor sigiloso: deixe em branco para usar o padrão configurado." (vale a precedência da §6.1);
  * campo com padrão não sensível: "Padrão: {valor}.".

  Se a `description` não terminar em ponto, interrogação ou exclamação e vier alguma frase depois dela, o servidor acrescenta o ponto, para que as frases não fiquem grudadas.
* **Resumo em frase antes de confirmar:** o modal de confirmação abre com uma frase montada pelo servidor:

  > "Vamos rodar **{script}** no ambiente **{ambiente}** {agora | em {data} às {hora}}, com prioridade {n}. Respostas: {rótulo} = {valor}; …"

  * valores sensíveis aparecem como `****`;
  * respostas vazias aparecem como "(sem resposta)";
  * o comando lógico (argv, §6.4) continua no modal, abaixo da frase, com o título "Comando que será executado";
  * a linha "Interpretador:" mostra o digitado ou, em branco, o cadastrado (CR-025).
* **Interpretador (opcional, CR-025, CR-027):** campo de texto na etapa 3, em branco por padrão. A ajuda explica a ordem: o informado aqui (caminho completo ou só o nome) vale só para esta execução e vence o `#!` do script; em branco (ou se não existir no servidor), vale o `#!`, e sem ele o cadastrado (regras e riscos no §8.5).
* **"Usar as respostas da minha última execução":** o botão aparece na etapa 3 quando existe um ticket **do próprio usuário** para o mesmo script e o mesmo ambiente. Ele usa `list` com os filtros `requested_by`, `script_id` e `environment`, `size=1`, e depois `get` para ler `submitted_params["answers"]`, sem método novo no contrato.
  * Preenche só as respostas **não sensíveis**; os campos sensíveis ficam vazios, com a nota "Por segurança, digite de novo." no início do texto de ajuda.
  * Uma resposta que não vale mais no catálogo atual (opção removida, formato novo) fica vazia, com o aviso "esta resposta mudou desde a última vez".
  * Nada é gravado até a confirmação, que segue o fluxo normal (§5.4).
* **Aviso de horário:** ao lado do campo de agendamento aparece "Horário do servidor do banco de dados" (§5.4, passo 4).
* **Destino após criar o ticket:** no modal de confirmação de disparo **imediato** (`scheduled_at` em branco), o usuário escolhe entre **`Criar e ver detalhe`** (`after_create=detail`, padrão — leva a `tickets/detail/<id>`) e **`Criar e ir para a lista`** (`after_create=list` — leva a `tickets/index`). Quando o ticket é **agendado para data/hora futura** (`scheduled_at` preenchido), o modal oculta a opção de detalhe, avisa que o usuário será levado à lista e o servidor redireciona sempre para `tickets/index`.
* **Atualização automática na lista (`tickets/index`):** o cabeçalho da fila traz um combo (`#auto-refresh`) com as opções `Não atualizar` (padrão), `3`, `5`, `10`, `30`, `60`, `120` e `180` segundos, selo de estado (`Desligada` ou `Ligada (X s)`), botão **`Atualizar agora`** e o horário da última atualização; pausa automaticamente quando a aba fica em segundo plano (`document.hidden`).
* **Ordenação interativa por coluna (`tickets/index`, navegador):** clicar em qualquer cabeçalho (`#`, `Script`, `Ambiente`, `Situação`, `Prioridade`, `Solicitante`, `Criado em`, `Início`, `Duração`) ordena as linhas visíveis (`asc`/`desc`), respeitando valores numéricos, datas/horários e duração em segundos (`duration_s`), mantendo células vazias sempre ao final e sinalizando direção via `aria-sort` e indicador visual (`▲`/`▼`/`↕`, sem depender só de cor). O botão **`Limpar ordenação`** restaura a ordem padrão do servidor (`created_at DESC, id DESC`), a ordenação ativa é reaplicada automaticamente após recargas do `#auto-refresh` (`tickets.js`) e, havendo mais de uma página (`data-multi-page`), a tela exibe aviso claro informando que a ordenação vale apenas para os itens da página atual.
* **Ambiente de produção (CR-017):** um ambiente com `is_production = 'Y'` (§10, tabela 1) aparece com o selo "Produção" na escolha do ambiente (etapa 2), no ambiente escolhido (etapa 3) e no formulário de agendamento. No modal de confirmação do disparo, mostra o alerta "Ambiente de produção" e o botão principal de confirmação em vermelho. A marcação é só do cadastro: o nome do ambiente não tem significado.

### 5.5 Reexecução

* Cria um novo ticket com `parent_ticket_id = <original>` e `created_by` = login de quem reexecutou, que também é o `requested_by` (§10, CR-006).
* As respostas resolvidas do snapshot original (`submitted_params["answers"]`) são **recompiladas contra o catálogo vigente**, gerando um novo snapshot.
* A reexecução exige `can_execute` vigente.
* O snapshot original permanece intocado.
* A reexecução é auditada como `TICKET_RERUN` (não `TICKET_CREATE`), com o `detail` `Reexecucao do ticket <original> para script <id> em <ambiente>`.
* **Regras complementares:**
  * só ticket **terminal** pode ser reexecutado;
  * o novo ticket usa o **mesmo script e o mesmo ambiente** do original. Se o pedido divergir, a operação é recusada (`REEXECUCAO_DIVERGENTE`);
  * a prioridade é herdada do original, e `scheduled_at` é `SYSDATE`. Se a prioridade herdada não for mais permitida (prioridade 1 e o usuário deixou de ser admin), a reexecução direta é recusada e o formulário de disparo abre preenchido para ajuste;
  * valores sensíveis são reaproveitados do snapshot original (`submitted_params["answers"]`), sem passar pela tela;
  * se a recompilação falhar (por exemplo, o catálogo mudou), o formulário de disparo abre preenchido com as respostas não sensíveis. Um campo sensível deixado em branco recebe o **padrão vigente** (§6.1), não o valor original;
  * códigos de resposta que não existem mais no catálogo vigente são descartados;
  * o interpretador digitado no disparo original, se houver, é repetido (CR-025).

### 5.6 Cancelamento distribuído

**No nó web (uma transação):**

```sql
UPDATE {owner}.{prefixo}tickets
   SET cancel_requested = 'Y',
       updated_at = SYSDATE, updated_by = :actor
 WHERE id = :id AND status IN ('PENDING', 'RUNNING') AND cancel_requested = 'N';

UPDATE {owner}.{prefixo}tickets
   SET status = 'CANCELLED', status_reason = 'CANCEL_USER',
       return_code = -1, finished_at = SYSDATE,
       updated_at = SYSDATE, updated_by = :actor
 WHERE id = :id AND status = 'PENDING';
```

* `:actor` é o login de quem pediu o cancelamento (§10, CR-006).

* Se o primeiro `UPDATE` afetar 0 linhas, o ticket já é terminal **ou** o cancelamento já tinha sido pedido. Para saber qual, a mesma transação lê a linha pela PK (`SELECT status, cancel_requested FROM {owner}.{prefixo}tickets WHERE id = :id FOR UPDATE WAIT 5`): terminal dá `sem efeito: ticket encerrado`; `RUNNING` com `cancel_requested = 'Y'` dá `já sinalizado`. O sistema informa o usuário nos dois casos.
* Se o segundo afetar 0 linhas, o ticket está `RUNNING` e o agente dono trata o cancelamento.
* **`PENDING` com `cancel_requested = 'Y'` (CR-008, R-02):** é um resíduo (ex.: ticket devolvido por versão anterior do agente). A leitura pela PK o identifica, e o segundo `UPDATE` o cancela na mesma transação, com o resultado `cancelado`. O agente nunca o reserva (o claim exige `'N'`).
* A operação é auditada e confirmada com `COMMIT`.
* **Toda solicitação é auditada** (`TICKET_CANCEL`), inclusive as que não mudam nada. O `detail` informa o resultado:

  | Resultado | Situação | Mensagem ao usuário |
  |---|---|---|
  | `cancelado` | Era `PENDING` e virou `CANCELLED` | Ticket cancelado |
  | `sinalizado` | Era `RUNNING`; o agente vai encerrar | Cancelamento solicitado ao agente |
  | `já sinalizado` | `RUNNING` com `cancel_requested = 'Y'` já gravado | O cancelamento já havia sido solicitado |
  | `sem efeito: ticket encerrado` | Já era terminal | O ticket já estava encerrado |

  O botão some quando o cancelamento já foi solicitado, mas o servidor trata o POST repetido do mesmo modo.

**No agente dono:** a cada `cancel_poll_interval_s`, executa a varredura combinada da §8.7. Ao encontrar `cancel_requested = 'Y'` em ticket próprio:

1. Iniciar o encerramento do grupo pela máquina de estados do §8.7 (CR-007, R-02 e R-04): `signal_group(execution, SIGTERM)` pela camada de plataforma (§8.0), **sem esperar** no laço.
2. Nos ciclos seguintes, conferir com `collect` (`Popen.poll()`); passado `kill_grace_s` sem o processo terminar, `signal_group(execution, SIGKILL)`. Nunca `Popen.wait()` bloqueante (AGENTS §3.2).
3. Com o processo coletado, encerrar o restante do grupo (R-02 do CR-007) e gravar `.sss_result` antes do `UPDATE` (§8.7).
4. Fazer o flush final do log (§8.10).
5. `UPDATE ... SET status = 'CANCELLED', status_reason = 'CANCEL_USER', return_code = -1, finished_at = SYSDATE, updated_at = SYSDATE, updated_by = :actor WHERE id = :id AND agent_id = :agent_id AND status = 'RUNNING'`, com `:actor = 'SYSTEM:<agent_id>'`, seguido de `COMMIT`.

Se o processo terminou sozinho **antes** de o agente sinalizá-lo, prevalece o resultado real (`SUCCESS` ou `FAILED`).

`ProcessLookupError` (`ESRCH`) no `killpg` é tratado como "grupo já encerrado". O detalhe da escalada, do `.sss_result` e da finalização pendente está no §8.7, que prevalece (CR-008, R-26).

---

### 5.7 Detalhe do ticket: resumo e etapas (CR-004)

O topo do detalhe (`tickets/detail/<id>`) responde "o que está acontecendo?" antes de qualquer dado técnico:

1. **Frase-resumo:** um quadro com o nome simples da situação (§5.2.1), a frase "o que aconteceu" e a frase "o que fazer agora", com ícone e cor da situação.
2. **Barra de etapas**, uma lista ordenada acessível, com `aria-current` na etapa atual:

   | Etapa | Horário exibido | Concluída quando |
   |---|---|---|
   | Pedido criado | `created_at` | sempre |
   | Na fila | `scheduled_at` ("agendado para…" se estiver no futuro) | o ticket saiu de `PENDING` |
   | Rodando | `started_at` | o ticket saiu de `RUNNING` |
   | Terminou | `finished_at`, com o nome simples do resultado | status terminal |

   * Um ticket cancelado ainda na fila mostra a etapa "Rodando" como "não chegou a rodar" e a etapa final como "Cancelado".
   * A etapa atual de um ticket `RUNNING` mostra "há {tempo}".
3. Depois disso vêm: resumo, comando executado (com o **arquivo do script** como foi cadastrado, marcado "relativo à pasta base do agente" quando for relativo, e o **caminho executado**, o real gravado pelo agente em `script_path`, CR-023; "Ainda não executado" antes do início), respostas, reexecuções e log. A situação aparece só no quadro do item 1 e no cabeçalho do log, que se atualiza sozinho; não há selo ao lado do número do ticket, linha "Situação" no resumo nem linha do tempo (CR-017b). Enquanto o ticket roda, o resumo mostra "Último sinal do servidor" (`heartbeat_at`). A linha "Detalhe técnico" do resumo traz o status, o `status_reason`, o `return_code` e a descrição técnica (`reason_description`). O bloco do snapshot mostra o **arquivo do script** (`path_file`), com o caminho completo para todos (CR-005, D8), e as linhas **Interpretador cadastrado** (o nome), **Interpretador informado** (`interpreter_path`; "Não informado" quando em branco) e **Interpretador usado** (`interpreter_used`, "Ainda não executado" antes do início) (CR-025, CR-026). Logo depois do resumo vem o quadro **Registro** (§10, CR-006): quem criou o pedido e quando, e a última alteração, que normalmente é a última mudança de situação feita pelo agente.
4. **Quadro Saída (CR-012 / Fase 3):** depois do log, lido diretamente do disco compartilhado (`[storage] output_base_dir`, §8.13). Quando a pasta `ticket_<id>/` existe no disco com arquivos regulares, exibe a contagem de arquivos, o tamanho total, a lista de arquivos (até 100 no detalhe) com botão individual **Baixar** e o botão **Baixar tudo (.zip)** em streaming; ambos auditam `OUTPUT_DOWNLOAD`.
5. **Botões com o efeito escrito:** "Cancelar este pedido" (com a consequência no modal) e "Rodar de novo com as mesmas respostas" (reexecução, §5.5).
6. A página continua se atualizando sozinha enquanto o ticket não termina, e a frase e a barra acompanham. Quando o polling do log (§8.10) recebe uma situação diferente da que a página mostrou ao abrir, o visualizador para, mostra "A situação mudou; atualizando a página…" e recarrega a página após 1,5 s. Num ticket que já estava encerrado ao abrir, o visualizador lê o log até o fim e mostra "Log completo." (CR-018b).

### 5.8 Rodar um script e histórico do script (CR-004)

**Rodar um script** (`tickets/catalog`, exige `EXEC_SCRIPT`): responde "o que eu posso rodar?" e é a entrada do disparo (§5.4).

* Um cartão por script em que o usuário tem `can_execute` em **pelo menos um** ambiente (admin: todo script ativo homologado em ambiente ativo). Cada cartão traz:
  * nome, descrição, grupo (`script_group`), categoria (`category`) e etapa (`stage`);
  * as **perguntas** que o script faz (rótulos, com "(obrigatório)" quando for o caso);
  * o botão "Rodar script" (`tickets/new?script_id=…`), que abre o disparo na etapa 2 (escolha do ambiente) ou, com um único ambiente para o usuário, direto na etapa 3 (§5.4);
  * a **última execução** que o usuário pode ver: o nome simples da situação, "há {tempo}" e o link para o ticket. Sem nenhuma: "Ainda não rodou";
  * o link "Ver histórico".
* **Leitura do catálogo (CR-018c):** os cartões, o disparo, "O que eu posso fazer" e a nova regra montam os ambientes de cada script a partir de um retrato único do catálogo por tela (`ticket_service._catalog_view`: a lista de ambientes e a de scripts, que traz a homologação em lote), sem ler a homologação e os ambientes script a script. A decisão continua em `rbac.can_execute`, ambiente a ambiente. Um script além do teto da listagem (1.000, o mesmo limite da matriz, §4.3.B.1) tem a homologação lida só para ele. Os vínculos de parâmetros (as perguntas de cada cartão) continuam lidos por script.
* **Árvore expansível e filtros no navegador (`catalogTree`, `src/sss/web/static/js/app/catalog.js`):** o catálogo já vem completo e montado pelo servidor (`ticket_service.routine_catalog_tree` / `build_catalog_tree`) em árvore de até 3 níveis (**Grupo** → **Categoria** → **Etapa**), pulando automaticamente eventuais níveis vazios e exibindo trilha de contexto nos subníveis (`<Categoria> (em <Grupo>)` e `<Etapa> (em <Grupo> > <Categoria>)`).
  * **Ordem (CR-041):** os cartões de um ramo seguem a ordem de exibição do cadastro (`sort_order`, §8.5), depois o nome sem diferenciar maiúsculas, o nome e o id (`ticket_service.script_sort_key`, a única chave dessa ordem); os ramos de um mesmo nível seguem o menor `sort_order` dos scripts que contêm, inclusive nos subníveis, e depois o rótulo. Sem cadastro, todos ficam em 100 e a ordem é a alfabética. A mesma chave ordena os scripts de cada grupo e categoria na lista do disparo, da nova regra de agendamento (§7.6) e de "O que eu posso fazer" (`available_scripts`), com os grupos e as categorias em ordem alfabética.
  * Cada cabeçalho expansível exibe o nome do ramo, a quantidade de rotinas visíveis e o resumo compacto das situações simples no escopo RBAC do usuário (`Esperando`, `Rodando`, `Deu certo`, `Deu erro`, `Cancelado`, com ícone e texto).
  * A árvore inicia **recolhida por padrão**, oferecendo botões **`Expandir tudo`** e **`Recolher tudo`**, filtro rápido por situação da última execução (`Todas`, `Deu erro`, `Rodando`, `Esperando`, `Deu certo`, `Cancelado`, `Sem execução`) e busca instantânea por nome, descrição, grupo, categoria e etapa (`stage`).
  * Com busca ou filtro rápido ativo, apenas os ramos com correspondência são expandidos automaticamente; ao limpar os filtros ou recarregar a página, o estado expandido/recolhido escolhido pelo usuário é preservado via `sessionStorage`.
* O **escopo da última execução** é o mesmo da lista de tickets (§4.3.C): com `VIEW_LOGS`, os tickets dos ambientes autorizados (admin: todos); sem `VIEW_LOGS`, só os próprios.
* **Contrato (leitura nova):** `RepoTickets.last_runs(script_ids, environment_scope=None, requester=None)` devolve `{script_id: {id, status, status_reason, created_at, finished_at}}` com o ticket mais recente (`created_at DESC, id DESC`) de cada script no escopo. No Oracle, a consulta vai por índice (`ix_tbsss_tck_scr` com escopo de ambiente, ou `ix_tbsss_tck_usr`/`ix_tbsss_tck_hist` com solicitante; `docs/explain/TICKETS.md`) e usa um `ROW_NUMBER()` por script, que é sintaxe 11gR2.
* O menu Operação tem um único item para rodar, "Rodar um script" (`EXEC_SCRIPT`), que abre esta tela (CR-017b). A funcionalidade correspondente se chama "Rodar Scripts" (CR-018b), e o disparo abre pelos cartões.
* **Agendar (CR-017c):** para quem tem `MANAGE_SCHEDULES`, cada cartão traz o botão "Agendar", que abre a nova regra já com o script (§7.6). O cartão só existe com `can_execute`, a mesma regra que o agendamento exige.

**Histórico do script** (`tickets/history/<script_id>`, exige `EXEC_SCRIPT`): responde "esse script costuma dar certo?".

* Abre só para um script que aparece em Rodar um script (§5.8) para o usuário. Fora disso, 404.
* Período fixo: **últimos 30 dias** pelo relógio do banco (`created_at >= SYSDATE - 30`), no mesmo escopo da última execução.
* Mostra:
  * total de pedidos e quantos **deram certo**, **deram erro**, **foram cancelados** e ainda estão **esperando ou rodando**;
  * **taxa de acerto**: deram certo ÷ terminados, em porcentagem inteira, com a frase "De cada 10 vezes, {n} deram certo";
  * **duração típica** (mediana) e **mais demorada**, só dos que terminaram com `started_at`, em linguagem simples ("cerca de 4 minutos");
  * **gráfico de barras por dia**, empilhado por situação, como SVG gerado no servidor (`ui_helpers.stacked_bars`). As cores vêm por classe CSS e não há `style=` inline:
    * quatro séries, sempre na mesma ordem e com a mesma cor: Deu certo, Deu erro, Cancelado e Esperando ou rodando;
    * as cores são tokens de `src/sss/web/static/css/sss.css`, com valores próprios para o modo escuro:

      | Token | Série | Claro | Escuro |
      |---|---|---|---|
      | `--sss-graf-succeeded` | Deu certo | `#4daf9a` | `#4daf9a` |
      | `--sss-graf-error` | Deu erro | `#ef4444` | `#ef4444` |
      | `--sss-graf-cancelled` | Cancelado | `#9ca3af` | `#8b939f` |
      | `--sss-graf-in_progress` | Esperando ou rodando | `#831fb2` | `#b56ee0` |

    * a cor nunca é a única pista: a **legenda** com o nome das séries fica sempre acima do gráfico; cada segmento tem um `<title>` com dia, série e quantidade, que aparece ao passar o mouse; e a mesma informação está na tabela "Ver os números em tabela" (`<details>`), logo abaixo, que também serve aos leitores de tela;
    * um vão de 2 px separa os segmentos; o eixo vertical tem linhas de grade discretas;
  * os principais motivos de erro, com a contagem por `status_reason` e o nome simples;
  * o link "Ver estes pedidos", que abre a lista de tickets filtrada por script e período.
* **Contrato (leitura nova):** `RepoTickets.script_history(script_id, since, environment_scope=None, requester=None, limit=5000)` devolve só `{id, status, status_reason, created_at, started_at, finished_at}`, sem LOB, ordenado por `created_at`. A agregação é feita no service. Acima do limite, a tela avisa "Mostrando os 5000 pedidos mais recentes." (`ticket_service.HISTORY_LIMIT`).
* Não grava nada e não audita.

### 5.9 Saídas (CR-020a / Fase 3 — 100% em disco compartilhado)

**Saídas** (`outputs/index`, exige `DOWNLOAD_OUTPUT`, item "Saídas" do menu Operação): navegação pelas saídas dos tickets diretamente em disco compartilhado (`[storage] output_base_dir`, §8.13, `src/sss/platform/output_area.py`), zero BLOB no banco de dados.

* **Níveis:** Ambientes → Scripts → Dias → Tickets → Arquivos, com o caminho percorrido no topo e a quantidade de saídas em cada nível. Os dias vêm da hierarquia `AAAA/MM/DD` em disco (correspondente ao `started_at` do ticket).
* **Somente tickets com saída no disco:** apenas pastas `ticket_<id>/` com arquivos gravados em `SSS_OUTPUT_DIR` aparecem na navegação; pastas antigas cujo script tenha sido renomeado ou removido do catálogo mantêm o `<slug>` da pasta como texto exibível (fallback), garantindo navegação histórica sem erro.
* **Diretório base indisponível:** se `[storage] output_base_dir` configurado na instância web não estiver acessível no disco (ex.: montagem ainda não aplicada), a tela exibe aviso claro em `outputs/index` sem erro 500.
* **Escopo:** os ambientes do perfil (admin: todos), com tickets de outras pessoas; o solicitante é enriquecido em lote via `RepoTickets.get_by_ids` e aparece mascarado como no resto do sistema (`ui_helpers.visible_actor`). Ambiente, ticket ou arquivo fora do escopo, sem pasta no disco ou com parâmetro fora do formato: **404**, nunca 403.
* **Tickets:** número, início, solicitante, quantidade de arquivos e tamanho, paginados de 20 em 20, com "Ver arquivos" e "Baixar zip".
* **Arquivos** (`outputs/files?ticket=<id>`): leitura direta dos arquivos regulares e subpastas dentro de `ticket_<id>/` no disco compartilhado, com pasta, nome, tamanho e data de modificação, de 100 em 100, e o botão "Baixar" em cada um.
* **Downloads** (`GET`, streaming direto do disco, sem carregar arquivos grandes em RAM):
  * `outputs/download_file/<id>?name=<nome>`: streaming em blocos (64 KiB) direto do arquivo validado em disco (`application/octet-stream`), com `Content-Length`, `Content-Disposition` sanitizado (ASCII + `filename*` UTF-8), `Cache-Control: no-store` e `X-Content-Type-Options: nosniff`; caminho relativo validado contra traversal e symlinks perigosos (`output_area.validate_rel_name` + `realpath`/`commonpath`), limite de 500 caracteres;
  * `outputs/download_zip/<id>`: geração de `.zip` (`ZIP_DEFLATED`, zip64 habilitado) **em streaming** direto para a resposta WSGI (`output_area.stream_zip`, chunks em memória sem arquivo temporário e sem `Content-Length`, por ser gerado sob demanda), com `application/zip`, `Content-Disposition`, `Cache-Control: no-store` e `X-Content-Type-Options: nosniff`.
* **Auditoria:** todo download (zip ou arquivo individual) grava `OUTPUT_DOWNLOAD` (§4.4, `entity = 'tbsss_tickets'`, `entity_id = ticket_id`) antes do envio; navegar não audita.
* **Sem tabela de saída no banco (Fase 3):** a navegação lê a árvore de pastas via `output_area.py` e usa apenas `RepoTickets.get_by_id`/`get_by_ids` (sobre `tbsss_tickets`) e `RepoScripts.list_all` para metadados legíveis.

### 5.10 Upload — Explorador de Arquivos em Disco (Fase 2)

**Upload** (`upload/index`, item "Upload" do menu Operação, exige `UPLOAD_ACCESS`): explorador de arquivos 100% em disco (zero BLOB no banco e sem vínculo por script) sobre os diretórios ativos cadastrados em `tbsss_upload_dirs`. Substituiu completamente as antigas telas de Entrada e Pasta de Arquivos.

* **Controle de acesso em duas camadas:**
  1. **RBAC:** o menu e todos os endpoints (`index`, `mkdir`, `send`, `download`, `download_zip`, `delete`) exigem `UPLOAD_ACCESS` (**403 Forbidden** sem ela);
  2. **Flags do diretório:** cada diretório ativo (`active = 'Y'`) controla independentemente `allow_upload`, `allow_download` e `allow_delete`.
* **Interface estilo File Explorer:**
  * seletor de diretório ativo (sem filtro por script: todos os usuários com `UPLOAD_ACCESS` veem todos os diretórios ativos);
  * listagem de subpastas e arquivos com nome, tamanho formatado, data/hora de modificação e ícones diferenciados;
  * navegação por subpastas (`?dir=<id>&subpath=...`), barra de **Breadcrumb** clicável no topo e botão **"Subir um nível"**;
  * **Nova Pasta** (`upload/mkdir`, POST com CSRF): habilitado quando `allow_upload = 'Y'`, validando nome seguro sem `/`, `\` ou `..`;
  * **Upload atômico em disco** (`upload/send`, POST multipart com CSRF): habilitado quando `allow_upload = 'Y'`, em streaming até `upload_max_size_mb` (tela Configurações, CR-040; padrão **15.360 MB / 15 GiB**; o valor gravado vale no próximo envio, sem reiniciar o web, inclusive no limite mostrado na tela, decisão D-C7c; exige sessão logada para o limite grande, senão 10 MiB / 413). Grava em `.sss_upload_tmp.<uuid>` no mesmo filesystem (`O_EXCL | O_NOFOLLOW`) e promove via `os.replace()` apenas ao final; sobrescrita exige confirmação explícita (`replace=1`);
  * **Download** (`upload/download` e `upload/download_zip`, GET): habilitado quando `allow_download = 'Y'`, permitindo download individual de arquivos regulares (recusando FIFOs/arquivos especiais antes de bloquear e seguindo symlinks seguros após validação do caminho real) e download compactado `.zip` em streaming de subpastas (controlando ciclos pela pilha de ancestrais até 20 níveis para evitar loops sem ocultar pastas irmãs);
  * **Exclusão** (`upload/delete`, POST com CSRF): habilitado quando `allow_delete = 'Y'`, com modal de confirmação visual (nunca permite excluir o diretório raiz; na listagem, symlinks recebem o selo `Link simbólico` e, ao excluí-los via `os.unlink()`, o modal informa explicitamente que apenas o atalho será removido e o alvo real será preservado).
* **Segurança (`src/sss/platform/upload_area.py`):** todo `subpath` bloqueia `..`, `\`, caracteres de controle e profundidade > 20 (a **Nova Pasta** é recusada dentro de uma pasta que já está no nível 20, para não criar pasta que não se abre; a tela explica o limite); symlinks existentes em disco (para diretórios ou arquivos, inclusive externos à raiz) são seguidos desde que o destino real (`os.path.realpath`) não caia em `/` nem em diretórios sensíveis do SO (`SYSTEM_DIRS`) ou internos do SSS (`APP_DIR`, `instance/`, `src/`, `bin/`, `scripts/`, `.git/`, `scripts_ambiente/`, `docs/`, `tests/`, `tools/`, `var/` exceto subpastas compartilhadas como `var/shared`); links quebrados ficam ocultos na listagem (recebendo aviso específico no envio se colidirem no disco) e arquivos `.sss_upload_tmp.*` são ignorados.
* **Auditoria:** `UPLOAD_FILE` (novo ou sobrescrita + sha256), `UPLOAD_MKDIR`, `UPLOAD_DOWNLOAD` e `UPLOAD_DELETE` na tabela `tbsss_audit` (`entity = 'tbsss_upload_dirs'`, `entity_id = dir_id`, §4.4).

#### 5.10.1 Entradas de Scripts — Explorador Exclusivo por Script (`inputs/index`)

**Entradas de Scripts** (`inputs/index`, item "Entradas de Scripts" do menu Operação, exige `SCRIPT_INPUT_ACCESS`): explorador de arquivos 100% em disco sobre `<input_base_dir>/script_<id>/` (`[storage] input_base_dir`, padrão `var/inputs`), espelhado no módulo Upload e independente de `tbsss_upload_dirs`.

* **Controle de acesso em duas camadas:**
  1. **RBAC:** o menu e todos os endpoints (`index`, `mkdir`, `send`, `download`, `download_zip`, `delete`) exigem `SCRIPT_INPUT_ACCESS` (**403 Forbidden** fora dela; no seed, concedida apenas ao `ADMINISTRADOR`);
  2. **Escopo do perfil:** administradores enxergam todos os scripts ativos; perfis não administradores enxergam apenas scripts ativos liberados ao perfil (`tbsss_profile_script`). Script inativo ou fora do perfil responde **404** (AGENTS §3.4).
* **Interface e operações:** seletor de script ativo (`#<id> — <nome>`), indicação da variável `SSS_SCRIPT_INPUT_DIR` e do caminho `<input_base_dir>/script_<id>`, breadcrumb clicável, `Subir um nível`, **Nova Pasta** (`inputs/mkdir`, `0750`, máximo de 20 níveis), **Enviar arquivo** (`inputs/send`, POST multipart com `security.body_limit` usando `upload_max_size_mb`, gravação atômica em `.sss_upload_tmp.<uuid>` `0640` + `os.replace()` e confirmação modal de sobrescrita), **Baixar** arquivo individual (`inputs/download`) ou pasta compactada `.zip` em streaming (`inputs/download_zip`) e **Excluir** arquivo ou subpasta com modal (`inputs/delete`; o diretório raiz `script_<id>` nunca pode ser excluído). Na edição de um script ativo em `admin_scripts`, quem tem `SCRIPT_INPUT_ACCESS` vê o botão de atalho **"Entradas do script"**.
* **Segurança (`src/sss/platform/input_area.py`):** todas as operações validam `os.path.realpath` + `os.path.commonpath` garantindo confinamento estrito dentro de `script_<id>/`, bloqueiam path traversal (`..`, `\`), profundidade > 20 e symlinks na navegação, leitura, gravação e compactação (na exclusão, eventual symlink é removido apenas com `os.unlink()` sem seguir o destino). A pasta `<input_base_dir>/script_<id>/` é garantida de forma idempotente (`0750`) ao abrir a tela; falha de disco degrada para aviso na tela sem erro 500.
* **Auditoria:** `SCRIPT_INPUT_UPLOAD`, `SCRIPT_INPUT_MKDIR`, `SCRIPT_INPUT_DOWNLOAD` e `SCRIPT_INPUT_DELETE` em `tbsss_audit` (`entity = 'tbsss_scripts'`, `entity_id = script_id`, §4.4).

### 5.11 Cadastro Administrativo de Diretórios de Upload (Fase 2)

**Diretórios de Upload** (`admin_upload_dirs/index`, item "Diretórios de Upload" do menu Administração, exige `MANAGE_UPLOAD_DIRS`): CRUD administrativo de `tbsss_upload_dirs`, seguindo o padrão `docs/ADMIN_CRUD_PATTERN.md`.

* **Campos:** `code` (identificador POSIX `^[A-Z][A-Z0-9_]{1,499}$`, até 500 caracteres, ex.: `CARGA_FISCAL` ou `TABELAS_NGIN`, único), `name` (até 80 caracteres), `path` (até 500 caracteres), `allow_upload` (`Y`/`N`), `allow_download` (`Y`/`N`), `allow_delete` (`Y`/`N`) e `active` (`Y`/`N`).
* **Resolução de `path`:** aceita caminho absoluto ou relativo; quando relativo, é resolvido contra `[storage] shared_base_dir` (padrão `var/shared`, criando a base se necessário).
* **Validação obrigatória ao salvar:**
  1. verifica existência física no disco (`os.path.isdir`, aceitando symlink para diretório válido) e recusa caminhos restritos do SO ou internos do SSS (`FORBIDDEN`);
  2. quando o diretório ainda não existe (e o destino é seguro com permissão de escrita na pasta pai), o sistema não grava nem cria a pasta imediatamente — exibe aviso explicando exatamente o que será criado e solicita confirmação explícita (`confirm_create = 'Y'` + `confirm_path`) antes de criar a pasta (`0750`) e salvar o cadastro;
  3. verifica permissões do usuário de SO (`os.access`: `R_OK | X_OK` sempre, e `W_OK` quando `allow_upload = 'Y'` ou `allow_delete = 'Y'`);
  4. valida o formato e unicidade de `code` e a concorrência otimista (`version`).
* **Cadastro independente de scripts:** os diretórios de Upload são gerenciados exclusivamente pelo cadastro administrativo (`tbsss_upload_dirs`); incluir, alterar, renomear, desativar ou reativar um script em **Gestão de Scripts** (`admin_scripts_service.py`) não cria, bloqueia nem altera diretórios de Upload.
* **Auditoria:** `CREATE`, `UPDATE` e `DEACTIVATE` em `tbsss_audit` (`entity = 'tbsss_upload_dirs'`).

### 5.12 Arquivos de Scripts (`MANAGE_SCRIPT_FILES`)

**Arquivos de Scripts** (`script_files/index`, item "Arquivos de Scripts" do menu Administração, exige `MANAGE_SCRIPT_FILES`, concedida no seed apenas ao `ADMINISTRADOR`): explorador POSIX 100% em disco sobre `[storage] script_base_dir` (`scripts_ambiente/` por padrão), sem criar tabelas novas no Oracle (esquema atual com **24 tabelas** e zero LOBs).

* **Operações e regras (`src/sss/platform/script_area.py`, `src/sss/services/script_files_service.py`):**
  * **Navegação e vínculos:** lista subpastas, arquivos (inclusive ocultos como `.env` e qualquer extensão; oculta `.sss_upload_tmp.*` e `.bkp/`), links simbólicos seguros e pontos de montagem válidos (fora de `SYSTEM_DIRS`, `var/` e diretórios internos da aplicação, profundidade até 20; a **Nova Pasta** é recusada dentro de uma pasta que já está no nível 20, com a mensagem do limite), cruzando com `tbsss_scripts` para exibir selo `Ativo`, `Inativo` ou botão **"Cadastrar como Script"** (pré-preenche `admin_scripts/form?path_file=...&interpreter=...` sugerindo `python3` para `.py` e `bash` para `.sh`).
  * **Upload múltiplo atômico tudo-ou-nada (`script_files/send`, Decisões 2A e 3A):** teto configurável em `script_upload_max_size_mb` (tela Configurações, CR-040; padrão `1024` MiB / 1 GiB com sessão logada; vale no próximo envio, sem reiniciar o web, D-C7c; sem login ou demais rotas, 10 MiB / 413). Preserva bytes exatos; sem `replace=1`, pré-valida todo o lote e aborta sem gravar nada se houver conflito; nunca sobrescreve symlink existente (exige excluir o atalho primeiro); grava `.sss_upload_tmp.<uuid>` (`O_EXCL | O_NOFOLLOW`) + `os.replace()`. Arquivo novo recebe modo `0750`; sobrescrita eleva para `0750` se menor ou preserva modo superior sem `o+w`.
  * **Backup e restauração (`.bkp/`):** sobrescritas confirmadas (`replace=1`) movem a versão anterior para `<dir_atual>/.bkp/<arquivo>.AAAAMMDD_HHMMSS` (sem backup recursivo em `.bkp/`); a interface lista versões históricas e permite baixar ou restaurar (movendo a versão vigente para `.bkp/`).
  * **Visualização e download:** leitura somente texto até **512 KiB** em modal (`<pre>` via `textContent`, 100% CSP; acima disso o botão **Visualizar** some e a rota responde 415 com "Arquivo acima do limite de visualização (512 KiB); use Baixar."; arquivo binário recebe "Arquivo binário não pode ser visualizado; use Baixar."), download individual e `.zip` em streaming (excluindo `.bkp/` e `.sss_upload_tmp.*`).
  * **Proteção na exclusão e reativação (Decisão 1A):** bloqueia exclusão de arquivo ou pasta referenciada por script ativo (`active = 'Y'`), exibe aviso quando referenciada apenas por inativos e remove symlinks apenas via `os.unlink()`. Na reativação de script (`N → Y`), `admin_scripts_service.py` exige existência e legibilidade física apenas quando `path_file` é relativo a `script_base_dir` ou absoluto dentro dela.
  * **Auditoria:** `SCRIPT_FILE_UPLOAD`, `SCRIPT_FILE_MKDIR`, `SCRIPT_FILE_DOWNLOAD`, `SCRIPT_FILE_DELETE` e `SCRIPT_FILE_RESTORE` em `tbsss_audit` (`entity = 'scripts_ambiente'`, `entity_id = NULL`), registrando caminho relativo, bytes, prefixo SHA-256 e referência ao `.bkp/`.

### 5.13 Parâmetros Compartilhados

Parâmetros compartilhados são registros cadastrados uma vez e entregues aos scripts de todo ticket no arquivo `params.csv` (renomeados de "Parâmetros Compartilhados" em 17/12/2026; os nomes técnicos não mudaram). Não se confundem com a tela Parâmetros (`MANAGE_PARAMETERS`), que define as perguntas respondidas em cada disparo.

O menu Administração → Parâmetros Compartilhados consulta `tbsss_param_records` com `VIEW_PARAM_RECORDS` ou `MANAGE_PARAM_RECORDS`. Criar, editar, ativar, desativar e excluir exigem `MANAGE_PARAM_RECORDS` e são auditados. `MANAGE_PARAMETERS` continua independente. O cadastro recusa `|`, quebras de linha e caracteres de controle nos textos, sem truncar.

O agente consulta os registros ativos na inicialização e a cada `params_sync_interval_seconds` (tela Configurações, CR-040; padrão `30` s), sem consulta por ticket. Grava `var/<agente>/params.csv` em UTF-8 e modo `0600`, com cabeçalho `group_code|sort_order|val_01|val_02|val_03|val_04|val_05|val_06|val_07|val_08|val_09|val_10`, ordenado por grupo, ordem e id. As aspas seguem o formato CSV. O caminho é exportado no `SSS_PARAMS_CSV` de `sss_context.env`.

O SHA-256 evita regravações sem alteração. Antes de substituir o arquivo atomicamente, o agente preserva o anterior em `.bkp/params_AAAAMMDD_HHMMSS_<pid>.csv`, modo `0600`; falha no backup aborta a troca e gera ERROR. A retenção `params_max_backups` considera apenas backups de parâmetros, por timestamp e `mtime`, sem afetar os de Upload.

Leitura em Python após carregar o contexto:

```python
import csv
import os

with open(os.environ["SSS_PARAMS_CSV"], encoding="utf-8", newline="") as handle:
  for row in csv.DictReader(handle, delimiter="|"):
    print(row["group_code"], row["val_01"])
```

Para inspecionar colunas simples: `awk -F'|' 'NR > 1 {print $1, $2}' "$SSS_PARAMS_CSV"`. O `awk` não interpreta o escape de aspas CSV; use um leitor CSV para valores arbitrários.

### 5.14 Grupos de execução (CR-042)

Um grupo roda scripts em sequência, cada passo no seu ambiente (cadastro em Administração > Grupos de Execução, §2.4.3). Cada passo é um **ticket comum**: o claim, a execução, o log, a saída, o cancelamento e a reexecução são os deste capítulo. Desde a fase G5, a tela Operação > Execuções de Grupos (`exec_groups`, `services/exec_groups_service.py`) dispara, acompanha, cancela e retoma; desde a fase G6, o ciclo do orquestrador do agente avança a execução de um passo para o seguinte e a encerra (§8.1).

* **Quem vê:** a tela abre com `EXEC_SCRIPT` ou `VIEW_LOGS`. Uma execução é visível a quem a disparou (com `EXEC_SCRIPT`) ou a quem vê, pelo escopo de ambientes (`VIEW_LOGS`, §4.3.C), os ambientes de **todos** os passos; o administrador vê todas. Fora disso, `404`. O solicitante aparece como nos tickets (`visible_actor`).
* **Disparo (`run`, POST):** exige `EXEC_SCRIPT` e confere, nesta ordem: grupo existente, ativo e com passos; `rbac.can_execute` em **cada** passo (um passo negado recusa tudo, com a mensagem "Não é possível rodar o passo N (script S, ambiente A): <motivo>."); a prioridade, pelas regras do §5.3 (1 só para administrador); e o snapshot de cada passo, compilado das respostas fixas do cadastro como no desdobro (§6; o caminho do script passa pelas mesmas conferências do §5.4). Uma resposta inválida recusa tudo e nomeia o passo e o campo. O repositório grava numa transação a execução `RUNNING`, os passos, o ticket do passo 1 (`TICKET_CREATE`, solicitante e prioridade da execução) e `GROUP_RUN_CREATE`. Outra execução em andamento do mesmo grupo (D-G3) vira "Este grupo já está em andamento (execução #N). Acompanhe ou cancele a execução antes de disparar de novo.", sem gravar nada.
* **Situação de cada passo:** "Esperando" ou "Rodando" (estado do ticket) enquanto o passo está na fila; "Deu certo", "Deu erro" ou "Cancelado" depois; "Não rodou" quando ainda não chegou a vez ou a execução parou antes, e "Não rodou (antes: ticket #N)" depois de uma retomada (D-G10). O snapshot nunca é mostrado.
* **Cancelar (`cancel`, POST):** cancela o ticket do passo atual pelo fluxo do §5.6, com a regra de cancelamento do ticket (`rbac.can_cancel`: `CANCEL_TICKET` com o ambiente no escopo, ou o próprio ticket com `EXEC_SCRIPT`); o repositório audita `GROUP_RUN_CANCEL` na mesma transação. A execução vira `CANCELLED` no avanço seguinte, quando o ticket fica terminal (§8.1).
* **Retomar (`resume`, POST):** só para execução `FAILED` ou `CANCELLED` de grupo ativo; exige `EXEC_SCRIPT`, `can_execute` nos passos que vão rodar (do primeiro que não deu certo em diante, D-G6) e, se a execução tem prioridade 1, ser administrador. Usa o snapshot da execução, nunca o cadastro atual (D-G8); o ticket novo do passo aponta o anterior (`parent_ticket_id`, §5.5, `TICKET_RERUN`) e o repositório audita `GROUP_RUN_RESUME`.
* **Detalhe do ticket:** o ticket atual de um passo mostra o grupo e a execução (`repo_group_runs.by_ticket`); o ticket substituído numa retomada deixa de mostrar.

## 6. Parâmetros, Validação e Compilação do Snapshot

### 6.1 Precedência de valores

Para cada parâmetro vinculado ao script, nesta ordem:

1. Resposta enviada explicitamente pelo usuário (ou, no agendamento, o valor em `params_json`).
2. `tbsss_script_param.default_value_override`.
3. `tbsss_parameters.default_value`.
4. Sem valor: se `required = 'Y'`, gera erro de validação. Se for opcional, aplica a regra da estratégia (§6.3).

Os valores padrão (2 e 3) **também** passam pela validação da §6.2.

### 6.2 Validação por `component_type`

Para todos os tipos, **nesta ordem**:

1. o valor recebe `strip()`, que remove espaços, tabulações e quebras de linha das pontas;
2. o resultado é texto UTF-8 com até 500 caracteres;
3. o resultado não pode conter NUL nem caracteres de controle `\x00-\x1f` e `\x7f`. Um controle que estava só nas pontas já foi removido no passo 1 e não causa rejeição;
4. em parâmetro **sensível** que não é `CHECKBOX`, o valor não vazio tem pelo menos 4 caracteres (CR-007, R-25). Mensagem: "O valor sigiloso precisa ter pelo menos 4 caracteres." Vale para respostas, `default_value` e `default_value_override`.

| Tipo | Regra |
|---|---|
| `TEXT` | Se houver `validation_regex`, aplica `re.fullmatch` |
| `NUMBER` | `^-?\d{1,18}(\.\d{1,6})?$` |
| `DATE` | `datetime.strptime(value, '%Y-%m-%d')`, emitido como `YYYY-MM-DD` |
| `SELECT` | O valor deve ser uma chave de `options_json` (objeto JSON `{"valor": "Rótulo"}`, parseado em Python) |
| `CHECKBOX` | Aceita `true`, `false`, `1` e `0` (sem distinção de maiúsculas), normalizados para booleano |

**`CHECKBOX` na prática:**
* `false` é um valor válido, inclusive em parâmetro obrigatório. Obrigatório significa "precisa ter resposta", não "precisa estar marcado".
* No questionário da UI, a caixa sempre envia uma resposta explícita (`true` ou `false`). Por isso, os padrões (§6.1, itens 2 e 3) só se aplicam ao `CHECKBOX` em agendamentos (`params_json`) e em chamadas sem a resposta.

**Governança de `validation_regex`:**

* O padrão é compilado no cadastro, que o rejeita se não compilar.
* **Subconjunto seguro (CR-007, D5).** O Python 3.6 não tem timeout de regex, e a regex roda também no desdobro do agente (§7.5), que faz uma coisa por vez. Por isso, `params_compiler.validate_registry_regex` recusa, com a regra violada na mensagem:
  * grupo seguido de quantificador, exceto `?` ou `{0,1}` (por exemplo, `(ab)+`, `(a|b)*`, `(\d{2}){3}`);
  * quantificador logo depois de outro quantificador (`a{2}{3}`, `a**`); o modificador preguiçoso `?` (`a+?`) é permitido;
  * referência a grupo (`\1`, `(?P=name)`), lookahead e lookbehind (`(?=`, `(?!`, `(?<=`, `(?<!`) e grupo condicional (`(?(`);
  * mais de 2 quantificadores ilimitados (`*`, `+`, `{n,}`) no padrão inteiro;
  * mais de 6 quantificadores que criam escolha (`?`, `*`, `+`, `{m,n}` com `m ≠ n`, `{n,}`); `{n}` não cria escolha (por exemplo, `a?a?a?a?a?a?a?aaaaaaa` é recusado);
  * padrão com mais de 150 caracteres (tamanho da coluna);
  * **quantificadores limitados largos (CR-008, R-06):** `{m,n}` com `n − m > 10` conta como **ilimitado** (entra no limite de 2 acima); e, se houver algum quantificador ilimitado, o limite de quantificadores que criam escolha cai de 6 para **4**. Sem isso, `\w{0,100}` ×5 + `x` passava e levava 8,6 s com 200 caracteres, e `\w*\w*` + 6 × `\w{0,10}` + `x` levava 23 s com 100.

  Exemplos aceitos: `^[A-Z]{2}\d{6}$`, `^\d{3}\.\d{3}\.\d{3}-\d{2}$`, `^(PF|PJ)$`, `^\d+(\.\d{1,2})?$`, `^[\w.]+@[\w.]+$`, `^\w{0,10}$`. Recusados: `(a|a)*b`, `^(\w|\d)+$`, `(a+)+`, `\w{0,100}\w{0,100}\w{0,100}x` (3 ilimitados), `\w*\w{0,10}\w{0,10}\w{0,10}\w{0,10}\w?x` (6 escolhas com ilimitado). Com essas regras, o `fullmatch` no tamanho máximo do valor (500 caracteres) fica abaixo de 0,2 s no pior caso medido no Python 3.6.8; a promessa anterior, "no máximo quadrático", não valia para quantificadores limitados largos (auditoria final, F-06). Uma regex gravada antes do CR-007 que não atenda continua valendo até a próxima gravação do parâmetro, que exige a correção; o `init_db`/migração não a altera.
* Somente admin cadastra padrões.

**Cadastro na gestão de parâmetros** (UI `admin_parameters`, F4.4):

* **`code` imutável depois de criado:** ele é a chave de `answers` no snapshot (§6.5) e de `tbsss_schedules.params_json` (§6.1). Renomeá-lo faria agendamentos perderem respostas sem aviso.
* **`options_json`** (somente `SELECT`) é validado no servidor:
  * objeto JSON não vazio, sem chave repetida;
  * chaves e rótulos não vazios, sem caracteres de controle, com até 100 caracteres cada;
  * até 500 caracteres serializado;
  * a ordem do usuário é preservada.

  O editor de pares valor/rótulo do cliente é apenas conveniência. Em outros tipos, `options_json` é proibido.
* **`validation_regex`** só existe em `TEXT`.
  * Perfil não admin com `MANAGE_PARAMETERS`:
    * vê a regex somente leitura, e o servidor preserva a gravada;
    * não troca o tipo de parâmetro que tem regex;
    * não usa "Testar valor" com regex.
  * A regex nunca é executada no navegador.
* **`default_value`** é validado por `validate_value` contra a configuração em edição e gravado normalizado (`CHECKBOX` → `true`/`false`, `DATE` → `AAAA-MM-DD`), com até 100 caracteres.
* **`default_value` de parâmetro sensível é só de escrita:**
  * campo `password` nunca reapresentado; deixar em branco mantém o valor gravado, e "remover" apaga;
  * na auditoria aparece como `****`;
  * na lista, a coluna "Valor padrão" mostra `****` quando existe um valor sensível, o valor quando não é sensível e `-` quando está vazio;
  * o "Testar valor" responde `****`;
  * **o valor sensível nunca entra no HTML, nem de forma derivada:** o hash de versão usado na concorrência (§10) troca o valor sensível por um marcador fixo (ver a consequência no §10);
  * **`sensitive` nunca volta de `Y` para `N`** (CR-007, R-20): respostas já gravadas em snapshots de tickets (`submitted_params`) e agendamentos (`params_json`), além dos padrões, passariam a aparecer em claro. A mensagem orienta: "Um parâmetro sigiloso não pode deixar de ser sigiloso. Se o dado não for mais sigiloso, crie outro parâmetro." Trocar de `N` para `Y` é sempre permitido.
* **Textos livres** (`label` e `description`) seguem a regra global de texto dos cadastros (§10): sem caracteres de controle e sem truncamento silencioso.
* **Regras de dependência**, verificadas antes (a mensagem lista os scripts) e garantidas na **mesma operação** do repositório (`RepoViolation` com constraint de aplicação):
  * trocar `component_type` com qualquer vínculo: `sss_prm_tipo_vinculado`;
  * alterar ou remover `param_flag` com vínculo a script `NAMED`, ativo ou não (exceto se o parâmetro for `sensitive = 'Y'`, pois parâmetros sensíveis vão em `SSS_PARAM_<CODE_UPPER>` no ambiente e não usam flag): `sss_prm_flag_nomeado`;
  * desativar com vínculo a script **ativo**: `sss_prm_vinculo_ativo`.
* **"Usado por N scripts"** conta todos os vínculos e vem de `parameters_list` (`script_count`, uma subconsulta `COUNT` no Oracle).
* **Risco aceito:** alterar `options_json` ou a regex de um parâmetro vinculado pode invalidar um `default_value_override` já gravado. Isso é detectado na compilação do ticket (§6.1); a revalidação dos vínculos ao salvar fica com o cadastro de scripts (F4.5).

### 6.3 Estratégias de montagem (`param_type`)

* **`NAMED`**: todo parâmetro **não sensível** (`sensitive = 'N'`) vinculado exige `param_flag`, validado no vínculo. Parâmetros com `sensitive = 'Y'` não exigem `param_flag`, ficam fora do `argv` e são entregues exclusivamente no ambiente do filho via `SSS_PARAM_<CODE_UPPER>` (§8.6). Por parâmetro não sensível, em ordem de `sort_order`:
  * `CHECKBOX` verdadeiro emite apenas `flag`. Falso é omitido.
  * Opcional sem valor é omitido.
  * Flag longa (`--x`) emite dois tokens, `--x` e `valor`. Se o valor começar com `-`, emite um token único `--x=valor`.
  * Flag curta (`-x`) emite dois tokens, `-x` e `valor`. Valor iniciado em `-` é **rejeitado** na validação, porque não há forma segura universal.
* **`POSITIONAL`**: argumentos posicionais apenas dos parâmetros **não sensíveis** (`sensitive = 'N'`) ordenados por `sort_order`, ignorando `param_flag`. Parâmetros com `sensitive = 'Y'` ficam fora do `argv` (não ocupam posição em `$1, $2...`) e chegam ao script via `SSS_PARAM_<CODE_UPPER>` no ambiente (§8.6).
  * Opcional sem valor emite `""`, preservando a posição. Isso vale para todos os tipos, inclusive `CHECKBOX` opcional sem resposta (emite `""`, não `"0"`).
  * `CHECKBOX` com resposta emite `"1"` ou `"0"`.
  * Valor iniciado em `-` é **rejeitado**, exceto `NUMBER` negativo.
* **`NONE`**: nenhum argumento em linha de comando (`argv`). Aceita vínculo **somente** de parâmetros com `sensitive = 'Y'` (entregues exclusivamente no ambiente do filho via `SSS_PARAM_<CODE_UPPER>`, §8.6); tentar vincular parâmetro não sensível é rejeitado no cadastro (`sss_scr_nenhum_vinculado`).

### 6.4 Montagem do `argv`

O catálogo guarda o **nome do interpretador** (`python`, `python3`, `sh` ou `bash`; CR-026). O nó web compila apenas os **argumentos** (`args`). O **agente** monta o `argv` real no claim, nesta ordem (CR-027); quem não existe no servidor é pulado, com uma linha `[SSS]` no log do ticket:

```text
1. digitado      -> [<exe digitado>, ("-E", "-s" se for Python), <script_real>, ...args]
2. #!            -> [<exe do #!>, [<arg do #!>], ("-E", "-s" se for Python), <script_real>, ...args]
3. cadastro      -> python3: [<python3 do PATH>, "-I", <script_real>, ...args]   (opções pelo executável usado,
                    python:  [<python do PATH>, "-E", "-s", <script_real>, ...args]   inclusive na troca, CR-027)
                    sh/bash: [<sh ou bash do PATH>, <script_real>, ...args]
```

* **1. Digitado no disparo (CR-025, CR-027):** vence o `#!` e o cadastro. Caminho absoluto, executado como foi digitado, sem resolver links (o Python de um virtualenv, como `/opt/venv/bin/python3`, continua achando o venv), ou só o nome (ex.: `python3.13`), procurado no `PATH` do processo do agente. Se não existir no servidor, vai para o 2, com a linha `[SSS] interpretador informado nao encontrado neste servidor: ...`.
* **2. `#!`:** sem digitado (ou com digitado inexistente), se a primeira linha do script tem `#!` com caminho absoluto e esse executável existe no servidor, ele vale, com no máximo um argumento depois dele, como faz o Linux. `#!/usr/bin/env python3` funciona: o `-E -s` vai depois do argumento (`env python3 -E -s script`), porque o `env` não aceita `-E`. Se o executável do `#!` não existe, vai para o 3, com a linha `[SSS] #! ignorado: ...`.
* **3. Cadastro:** o nome, procurado no `PATH` do processo do agente. `python` e `python3` servem um ao outro (CR-027): cadastro `python` sem `python` no servidor usa o `python3`, e vice-versa, com a linha `[SSS] python nao encontrado neste servidor; usando python3`. `sh` e `bash` não têm troca.
* Nenhum dos três existe: `PRECHECK_FAILED` com `INTERPRETER_NOT_FOUND`. Não há mais `[agent] interpreters` (CR-026).
* **Python:** reconhecido pelo nome do executável (`python`, `python3`, `python3.13`...; no `#!` com `env`, pelo argumento). No padrão **`python_isolated = false`** (tela Configurações, CR-040), scripts Python rodam sem `-I` nem `-E -s` (enxergando módulos da pasta do script e pacotes do ambiente); quando `python_isolated = true`, o `python3` achado pelo cadastro roda com `-I` (inclusive na troca `python` ↔ `python3`, CR-027) e os demais (`python`, `#!`, digitado) rodam com `-E -s`.
* O executável usado vai para `tbsss_tickets.interpreter_used` e para a linha `[SSS] interpretador usado: ...` do log do ticket (depois das linhas das tentativas puladas, se houver). Com `#!/usr/bin/env python3`, o registrado é `/usr/bin/env` (o argumento do `#!` está no comando), e o `env` procura o `python3` no `PATH` do filho (§8.6). Regras e riscos no §8.5.
* `<script_real>` é o `realpath` de `path_file`: o caminho absoluto cadastrado (CR-005, D2) ou o relativo junto da pasta base (`[storage] script_base_dir`) do agente (CR-023), conferido pelo `path_guard` do agente (§8.5).
* A UI mostra o `argv` **lógico**, por exemplo `python3 /opt/automacoes/scripts/carga.py --data 2026-10-13` (ou com `-I`/`-E -s` quando o agente usa `python_isolated = true`), com o caminho cadastrado para todos (CR-005, D8). Com caminho relativo, aparece o relativo (`python3 faturamento/carga.py ...`); com interpretador digitado, aparece o digitado (`python3.13 ...`, CR-025). Parâmetros `sensitive = 'Y'` não entram nos argumentos (`args`) nem no `argv` exibido, chegando ao script exclusivamente em memória via `SSS_PARAM_<CODE_UPPER>` (§8.6). O `#!` e a troca `python` ↔ `python3` só o agente decide, no servidor: o comando mostrado antes da execução não os considera. O caminho real executado fica em "Caminho executado" e o interpretador em "Interpretador usado", no detalhe do ticket.
* O `argv` é executado com a conta do agente, sem `sudo` (§8.0, §8.4; CR-032, D7).

### 6.5 Snapshot imutável (`tbsss_tickets.submitted_params`)

JSON serializado com `json.dumps(obj, ensure_ascii=False, sort_keys=True)`:

```json
{
  "version": 7,
  "script_id": 12,
  "script_name": "carga_faturas",
  "interpreter": "python3",
  "path_file": "/opt/automacoes/scripts/faturamento/carga_faturas.py",
  "param_type": "NAMED",
  "args": ["--data", "2026-10-13"],
  "answers": {"data_ref": "2026-10-13"},
  "sensitive": [],
  "compiled_at": "2026-10-13 10:47:00",
  "interpreter_override": null
}
```

* **`interpreter` (versão 7, CR-026):** o nome do cadastro (`python`, `python3`, `sh` ou `bash`).
* **`interpreter_override` (desde a versão 6, CR-025):** o interpretador digitado no disparo, ou `null`. O mesmo valor vai para `tbsss_tickets.interpreter_path` (CR-026, D4).
* **Tipos em `answers`:** os valores são os resolvidos e normalizados (§6.2). Opcional sem valor fica `null`, `CHECKBOX` é booleano JSON (`true`/`false`) e os demais tipos são string. Os valores sensíveis ficam no snapshot (o banco é o único lugar onde ficam visíveis, §6.5 "Parâmetros sensíveis").
* **`sensitive`:** lista os códigos de **todos** os parâmetros sensíveis vinculados, mesmo os que ficaram sem valor.
* **Versão 2 (CR-001):** o snapshot não guarda mais caminho absoluto nem executável do nó que o compilou. O agente revalida `interpreter` contra a allowlist, resolve `path_file` pelo `path_guard` local e monta o `argv` (§6.4, §8.4).
* **Versão 3 (CR-003, várias pastas base):** acrescentava `base_dir`, o nome lógico da pasta onde o script ficava.
* **Versão 4 (CR-005, caminho livre):** sai `base_dir`; `path_file` é o caminho **absoluto** cadastrado. O agente o confere pelo `path_guard` local (§8.5) e monta o `argv` (§6.4, §8.4). O executável do interpretador continua fora do snapshot.
* **Versão 5 (CR-016c2, D20):** as chaves passam a inglês (`script_name`, `answers`, `sensitive`, `compiled_at`). O agente recusa as versões 1 a 4 (`UNSUPPORTED_VERSION`); como o CR-016a recria o banco, não há ticket v4 num ambiente atualizado. Desde o CR-023, `path_file` pode ser relativo à pasta base do agente, sem mudar a versão (D9): o agente anterior recusa o relativo com `RELATIVE_PATH`.
* **Versão 6 (CR-025):** acrescenta `interpreter_override`, o interpretador digitado no disparo (caminho ou nome), ou nulo (como cadastrado). Um agente anterior recusa a 6 (`UNSUPPORTED_VERSION`) em vez de ignorar a escolha do operador.
* **Versão 7 (CR-026):** `interpreter` passa a guardar o nome do cadastro (`python3`, em vez da chave lógica `PYTHON3`). O agente aceita as versões 5, 6 e 7; nas 5 e 6, a chave anterior vale pelo nome equivalente (`PYTHON3` → `python3`, `PYTHON` → `python`, `BASH` → `bash`, `SH` → `sh`, `PYTHON_SCRIPT` → `python3`, `SHELL_SCRIPT` → `sh`; `path_guard.LEGACY`). Um agente anterior recusa a 7 (`UNSUPPORTED_VERSION`).
* Snapshots das versões 1 a 3 foram gerados apenas em DEV/FAKE e não são aceitos pelo agente. O claim os rejeita com `PRECHECK_FAILED`.

* O snapshot é **compilado na criação do ticket** (manual ou desdobro). O agente **nunca** recompila nem lê `tbsss_script_param` e `tbsss_parameters` para executar.
* **Defesa em profundidade no claim:** o agente revalida o snapshot (§8.4, passo 1).
* **Snapshot × cadastro (CR-007, R-24):** se `path_file` ou `interpreter` do snapshot diferirem do cadastro atual do script, o agente recusa (`REGISTRATION_CHANGED`): o ticket foi criado antes de uma mudança de cadastro e deve ser reexecutado, para ser compilado de novo.
* **Aviso a quem muda o cadastro (CR-018a):** a regra acima não muda; o que muda é avisar quem causou. A gravação nunca é bloqueada pelo aviso, e uma falha ao montá-lo não desfaz o que foi salvo.
  * **Script:** ao salvar uma troca de `path_file` ou de `interpreter`, a mensagem diz quantos tickets `PENDING` do script foram criados antes (até 10 números) e que vão ser recusados na hora de rodar.
  * **Parâmetro:** o formulário mostra, antes de salvar, quantas regras de agendamento ativas usam o parâmetro (pelos scripts ativos vinculados). Depois de salvar, a mensagem lista as regras ativas que o próximo desdobro vai pausar, com o motivo (`schedules_service.rules_at_risk`: a mesma checagem do aviso "Será pausada" da lista de regras, §7.6).
  * **Vínculos de parâmetros do script:** depois de salvar, a mesma mensagem das regras que vão ser pausadas.
* **Conteúdo do arquivo (CR-011):** o SSS não guarda nem confere hash do arquivo; o ambiente controla o conteúdo e a versão do script (§8.5).
* **Vínculo de parâmetros pela UI** (`admin_scripts/parameters`, F4.5):
  * a lista inteira vai num único POST, e a ordem é renumerada pelo servidor (1..n, pela posição);
  * a lista é revalidada inteira: ID inexistente ou duplicado, `default_value_override` por `validate_value` (com até 100 caracteres), `NONE` apenas com parâmetros `sensitive = 'Y'` e `NAMED` com `param_flag` em todo parâmetro não sensível (`sensitive = 'N'`);
  * as regras de `NONE`/`NAMED` também são garantidas pelo repositório na mesma operação (`sss_scr_nenhum_vinculado` e `sss_scr_nomeado_sem_flag`), inclusive ao trocar `param_type`;
  * só parâmetros ativos podem ser adicionados; vínculos existentes a parâmetros inativos aparecem com o selo "inativo" e podem ser removidos, mas nunca readicionados enquanto o parâmetro estiver inativo (D9);
  * o `default_value_override` de parâmetro sensível é só de escrita (em branco mantém o gravado) e aparece como `****` na auditoria e na prévia. Há uma opção explícita "remover valor" por vínculo, que apaga o valor gravado sem remover o vínculo;
  * o valor sensível **mantido** também é revalidado por `validate_value` contra a configuração atual do parâmetro. Se tiver ficado inválido, a gravação é recusada com a orientação de informar um novo valor ou removê-lo;
  * o hash de versão dos vínculos troca o valor sensível por um marcador fixo (§6.2), para que o segredo não saia no HTML nem de forma derivada;
  * a **prévia do argv** usa a configuração em edição, com os valores padrão (§6.1), e não grava nada;
  * concorrência pelo estado lido (hash dos vínculos), com a mensagem de conflito;
  * **limites operacionais:** até 200 vínculos por script, e a tela trabalha com até 1.000 parâmetros cadastrados (o mesmo vale para os 1.000 ambientes da homologação). Os limites devem ser revistos antes de serem atingidos;
  * script inativo pode ter os vínculos editados, para o caso de ser reativado.
* `submitted_params` guarda em JSON imutável as respostas resolvidas, usadas em relatórios, auditoria, exibição do detalhe e reexecução. O executor lê `args` e `sensitive` desse mesmo snapshot.
* **Parâmetros sensíveis** (`sensitive = 'Y'`):
  * Os valores são listados em `"sensitive"` (por `code`).
  * **Não entram em `argv` (linha de comando / `ps`), nem no `sss_context.env`:** quando respondidos (não vazios/`None`), são injetados **exclusivamente em memória** no `os.environ` do processo filho como `SSS_PARAM_<CODE_UPPER>` (§8.6; `CHECKBOX` como `"1"`/`"0"`).
  * Ficam mascarados nos logs da aplicação e na exibição/download Web em tempo real (§8.10).
  * Se um valor sensível aparecer também no `argv` (por exemplo, repetido em parâmetro não sensível), o token segue mascarado como `****` no `argv` exibido. Na dúvida, o sistema prefere mascarar a mais.
  * **Continuam visíveis no banco (`submitted_params`) e legíveis via `/proc/<pid>/environ` pela mesma conta de SO do agente (§4.1, CR-032).** Por isso, continua **proibido** cadastrar parâmetro destinado a credencial de acesso de ambiente, que deve vir de `tbsss_environments` cifrada ou do fallback legado em `secrets.cfg` (§4.1 e §8.6).

---

## 7. Agendamentos Recorrentes (`tbsss_schedules`)

### 7.1 Base de tempo

* Todo cálculo usa o **horário de parede do servidor Oracle**. O daemon obtém o instante atual com `SELECT SYSDATE FROM DUAL` e **nunca** usa `datetime.now()` para agendamento.
* Datas são `datetime` *naive*, sem microssegundos.
* **Horário de verão:**
  * Semântica de parede: um horário inexistente (avanço do relógio) é tratado pela regra de *misfire* (§7.4). Com `RUN_ONCE`, executa uma vez, com WARN se o avanço passar de `misfire_tolerance_s`. Com `SKIP` e avanço acima da tolerância, a ocorrência é **perdida** (CR-007, D3).
  * No horário duplicado (recuo do relógio), não há reexecução, porque `next_run_at` já aponta para a próxima ocorrência.
  * O fuso do servidor de banco é a referência oficial.
* **Pré-requisito operacional (CR-007, D3):** o servidor de banco (todas as instâncias, inclusive no RAC e no Data Guard) usa um fuso **sem horário de verão** (UTC recomendado) e NTP em modo *slew*, sem saltos. Mesmo assim, o agente detecta saltos do `SYSDATE` e suspende a detecção de nó offline (§8.8), e a subida registra WARN se o `SYSDATE` divergir do relógio local em mais de 60 s (§8.12).

### 7.2 Tipos de recorrência

| Tipo | Campos obrigatórios | Regra |
|---|---|---|
| `ONCE` | `start_date` (data e hora) | Executa uma vez e então `active = 'N'`, `pause_reason = 'COMPLETED'` |
| `DAILY` | `run_time` | Todo dia no horário indicado |
| `WEEKLY` | `run_time`, `week_days` | `week_days` em ISO 1–7 (1 = segunda), por exemplo `1,3,5` |
| `MONTHLY` | `run_time`, `month_day` | Se o mês não tiver o dia, executa no **último dia do mês** |
| `CRON` | `cron_expression` | §7.3 |

* `start_date` é o piso, e `end_date` (opcional) é o teto.
  * Em `ONCE`, `end_date` **não se aplica**: o servidor ignora o valor enviado e grava `NULL`, e a tela esconde e limpa o campo.
* Se a próxima ocorrência passar de `end_date`, a regra recebe `active = 'N'` e `pause_reason = 'COMPLETED'`.
* `next_run_at` é calculada no salvamento da regra pelo mesmo módulo `recurrence.py`.

**Semântica de piso, teto e precisão (decisões do F5.1):**

* **Precisão de minuto:** toda ocorrência tem segundos e microssegundos zerados. `start_date` também é considerado truncado ao minuto.
* **Piso inclusivo:** a primeira ocorrência é a primeira **maior ou igual** a `start_date` (e maior que o instante de referência). Exemplo:
  * `DAILY` às 03:00 com `start_date = 15/10 10:00` começa em 16/10 às 03:00;
  * com `start_date = 15/10 03:00`, começa no próprio 15/10 às 03:00.
* **Teto inclusivo:** uma ocorrência exatamente em `end_date` ainda vale. `end_date` é data **e hora**.
* **`ONCE`:** ocorre em `start_date` e só é devolvida se for estritamente maior que a referência.
* **`MONTHLY`:** o dia inexistente cai no último dia do mês sem deriva. Exemplo para o dia 31: 31/01 → 28/02 → 31/03 → 30/04.

### 7.3 Parser CRON (implementação própria, sem bibliotecas)

* Cinco campos: `minuto hora dia_mes mes dia_semana`.
* Sintaxe suportada: `*`, número, lista `a,b`, intervalo `a-b` e passo `*/n` ou `a-b/n`. **Não** há suporte a nomes (`MON`, `JAN`), `L`, `W`, `#` nem `?`.
* `dia_semana` aceita 0–7, onde 0 e 7 são domingo.
* Se `month_day` **e** `dia_semana` forem ambos restritos, vale a semântica **OU** (padrão Vixie cron).
  * Um campo cujo texto começa com `*` (inclusive `*/n`) **não** é restrito. Nesse caso, os dois campos precisam casar (E), como no Vixie. Exemplo: `0 0 */2 * 1` = dias ímpares que caiam numa segunda.
* O cálculo da próxima ocorrência é feito campo a campo, não minuto a minuto, com horizonte de `cron_horizon_days`, fixo em 1461 dias desde o CR-032 (§12.1), para cobrir regras de 29/02, que ocorrem a cada 4 anos (CR-008, R-32; o antigo 366 aceitava `0 0 29 2 *` no cadastro e pausava a regra no primeiro desdobro). O mesmo valor vale no web e nos agentes. Uma expressão sem ocorrência no horizonte é rejeitada no cadastro e pausa a regra (`INVALID_CRON`) no desdobro.
  * O horizonte é contado a partir do instante de referência da busca: `start_date` no cadastro e na prévia, e o "agora" do banco no desdobro.
  * **Exceção:** se `end_date` cair dentro do horizonte, a falta de ocorrência significa que a regra terminou (`COMPLETED`), não que a expressão é inválida. No cadastro, a mensagem é a de "sem próxima execução", e não a de expressão sem ocorrência (CR-007, R-32).
* O passo exige `*` ou intervalo (`*/5`, `0-30/5`). A forma `a/n` é rejeitada, e a expressão tem no máximo 60 caracteres.
* `CronExpr.describe()` gera a descrição em português exibida na UI. Exemplos:
  * `30 2 * * 1-5` → "às 02:30, de segunda a sexta";
  * `*/15 * * * *` → "a cada 15 minutos";
  * `0 0 1 * 1` → "às 00:00, no dia 1 de cada mês ou às segundas";
  * passo no dia do mês: `0 0 */2 * *` → "às 00:00, a cada 2 dias a partir do dia 1"; `0 0 */2 * 1` → "às 00:00, a cada 2 dias a partir do dia 1, quando cair numa segunda". A descrição não repete "de cada mês" e não usa "nos dias do mês a cada".

### 7.4 Política de *misfire*

O atraso é medido pela ocorrência vencida **mais recente** (CR-008, R-21): `atraso = agora − última vencida`. Se `atraso > misfire_tolerance_s` (por exemplo, após um downtime longo):

| `misfire_policy` | Comportamento |
|---|---|
| `RUN_ONCE` (padrão) | Gera **um** ticket, coalescendo as ocorrências perdidas |
| `SKIP` | Não gera ticket |

Com `atraso ≤ misfire_tolerance_s`, as duas políticas geram **um** ticket para a vencida mais recente, e as anteriores contam como perdidas (ex.: CRON `*/5`, `next_run_at` 10:00, agora 10:06, tolerância 300 s: gera o ticket das 10:05 e registra 1 perdida; antes do CR-008, `SKIP` media pela de 10:00 e descartava as duas).

A política e a tolerância são a configuração `misfire_policy` (escopo `GLOBAL`, a mesma em todos os processos; tela Configurações, §10 tabela 20, CR-040 C5), lida do banco sem reiniciar: o agente usa o valor em vigor no ciclo seguinte e o web na próxima releitura (cache de 30 s); sem cadastro, vale `RUN_ONCE`. Um `[agent] misfire_policy` no arquivo recusa a subida desde a fase C6 (decisão D-C3).

Nos dois casos, `next_run_at` recebe a **primeira ocorrência futura** maior que `SYSDATE`. O número de ocorrências perdidas vai para o log:

* em **WARN** quando a vencida **mais antiga** (`next_run_at`) passa de `misfire_tolerance_s` (houve misfire de verdade, mesmo que a mais recente esteja na tolerância);
* em **INFO** quando há ocorrências coalescidas **dentro** da tolerância (por exemplo, CRON a cada minuto com o daemon 4 minutos atrasado gera 1 ticket e 4 perdidas em INFO).

**Contrato de `recurrence.evaluate_trigger(rule, now, misfire_policy, misfire_tolerance_s)`** (decisões do F5.1). A função devolve `Decision(create_ticket, next_date, missed, complete, occurrence, cron_error)`; `cron_error` tem padrão `False` (CR-008, R-19):

* **Vencidas** são as ocorrências em `[next_run_at, agora]`, contando a própria `next_run_at`.
* **Atraso dentro da tolerância** (`agora − última vencida ≤ misfire_tolerance_s`, CR-008 R-21): gera **um** ticket para a vencida mais recente, mesmo que várias tenham vencido e mesmo com `SKIP`. Exemplo: CRON a cada minuto com o daemon 4 minutos atrasado.
* **`missed`:**
  * `vencidas − 1` quando há ticket (o ticket cobre a ocorrência mais recente);
  * todas as vencidas com `SKIP` fora da tolerância;
  * limitada a 10.000.
  * Exemplo: `DAILY` com 3 dias de downtime e `RUN_ONCE` gera 1 ticket e 3 perdidas.
* **`next_date`:** sempre a primeira ocorrência maior que `agora`, respeitando piso e teto. É `None` quando a regra terminou.
* **`complete`:**
  * `ONCE` depois da decisão. No passado, `RUN_ONCE` dispara uma vez e conclui; `SKIP` fora da tolerância conclui sem ticket.
  * Ou quando não há próxima ocorrência até `end_date`. Nesse caso, o ticket da ocorrência atual ainda é gerado.
* **`occurrence` (CR-007, R-27):** quando `create_ticket`, a ocorrência coberta pelo ticket (a vencida mais recente, nunca no futuro); senão `None`. O desdobro a grava como `scheduled_at` do ticket (§7.5).
* **Conclusão sem ticket:** sempre que `create_ticket = False` e `complete = True`. Exemplos: `ONCE` com `SKIP` fora da tolerância, ou `end_date` vencida durante uma parada com `SKIP` (CR-007, R-32).
* **Sem próxima ocorrência no horizonte (CR-008, R-19):** a expressão é válida, mas a próxima ocorrência depois de `agora` não existe em `cron_horizon_days` (e `end_date` não explica). A função **não** lança exceção: devolve a decisão normal (`create_ticket`, `missed` e `occurrence` calculados pelas vencidas, como em qualquer regra) com `next_date = None`, `complete = False` e `cron_error = True`. O daemon aplica os passos 4 e 5 do §7.5 normalmente e grava a pausa `INVALID_CRON` (§7.5, passo 6, variante `cron_error`).
* **Expressão CRON sintaticamente inválida** (gravada por fora da validação): lança `CronError`, sem decisão. O daemon pausa com `INVALID_CRON` **sem** ticket (passo 7), porque não há como calcular as vencidas.
* Os módulos `cron_parser.py` e `recurrence.py` são puros: não importam nada da camada web, nunca chamam `datetime.now()` e recebem o "agora" por parâmetro.

### 7.5 Algoritmo de desdobro (ciclo 1 do daemon)

Implementado em `src/sss/scheduler/schedule_expansion.py` (F8.4b), chamado pelo ciclo do orquestrador do agente e suspenso na parada; o SQL fica em `src/sss/persistence/oracle/scheduler_schedules.py`. O log de cada regra (`agendamento <id>: ...`, ação `DESDOBRO`) permite reconstruir a decisão sem o banco: ticket gerado (com a ocorrência e a prioridade), avanço, conclusão, pausa (com o motivo e o detalhe), `SKIP_OVERLAP`, `MISFIRE` e `DESDOBRO_ERRO_BANCO`; o ciclo fecha com o resumo (regras, tickets, pausas e as que estavam com outro agente).

**Leitura paginada (CR-007, R-08).** A cada ciclo do orquestrador, o agente lê páginas de regras vencidas (usa `ix_tbsss_sch_next (active, next_run_at, id)`), começando do início e continuando depois da última regra lida:

```sql
SELECT id, next_run_at FROM (
  SELECT id, next_run_at FROM {owner}.{prefixo}schedules
   WHERE active = 'Y' AND next_run_at <= SYSDATE
     AND (next_run_at > :last_next OR (next_run_at = :last_next AND id > :last_id))
   ORDER BY next_run_at, id
) WHERE ROWNUM <= :batch_size
```

* Na primeira página, `:last_next` é `DATE '0001-01-01'` e `:last_id` é `0`.
* O agente lê a página seguinte enquanto a anterior vier cheia e o tempo gasto no desdobro neste ciclo for menor que `heartbeat_interval_s / 2` (orçamento do laço, §8.1). O que sobrar fica para o ciclo seguinte, a partir do início.
* Antes de tudo, cada regra da página é travada **sem esperar**:

  ```sql
  SELECT id FROM {owner}.{prefixo}schedules
   WHERE id = :id AND active = 'Y' AND next_run_at <= SYSDATE
     FOR UPDATE SKIP LOCKED
  ```

  Sem linha, outro agente está processando a regra (ou ela já mudou): o agente passa à seguinte, sem esperar nem registrar erro. Assim, os agentes repartem as regras vencidas em vez de disputar as mesmas. `SKIP LOCKED` é aceito no 11gR2.

Para cada regra travada, na **mesma transação** (que já detém o lock da linha):

1. Ler a regra completa, guardando `old_date = next_run_at` **exatamente como retornada pelo banco**.
2. **Revalidar privilégios** do `user_id` com `rbac.can_execute` (contexto, script, ambiente e homologações; o contexto vem de `queue.execution_context`). Se falhar, pausar (passo 7) com o motivo dado por `rbac.pause_reason_for(rbac_reason)` (CR-008, R-33), função pura usada também pela web (aviso "Será pausada", §7.6), para que o daemon nunca grave um valor fora de `ck_tbsss_sch_pause`:

   | `rbac.Reason` | `pause_reason` |
   |---|---|
   | `USER_INACTIVE` | `USER_INACTIVE` |
   | `SCRIPT_INACTIVE` | `SCRIPT_INACTIVE` |
   | `ENVIRONMENT_INACTIVE` | `ENVIRONMENT_INACTIVE` |
   | `PROFILE_INACTIVE`, `NOT_HOMOLOGATED`, `NO_FEATURE`, `NO_ENVIRONMENT`, `NO_SCRIPT`, `INVALID_DATA` e qualquer outro | `NO_PERMISSION` |

   Se a regra tem prioridade 1 e o responsável deixou de ser admin, o ticket sai com prioridade 2 e o log registra WARN `PRIORIDADE_REBAIXADA`; a regra não muda.
3. Calcular a decisão com `recurrence.evaluate_trigger` (§7.4): `create_ticket`, `next_date`, `missed`, `complete` e `occurrence`. Se não houver próxima ocorrência, a conclusão vem depois do ticket deste ciclo. Decisão com `cron_error = True` (CR-008, R-19): seguir os passos 4 e 5 como em qualquer regra (sobreposição, `SKIP` e snapshot) e, no passo 6, usar a variante `cron_error`. `CronError` (expressão inválida): pausar com `INVALID_CRON`, sem ticket (passo 7).
4. **Prevenir sobreposição:** se `last_ticket_id` estiver em `PENDING` ou `RUNNING`, não gerar ticket: aplicar o **avanço sem ticket** (abaixo), registrar INFO `SKIP_OVERLAP` e encerrar a regra.
   * `last_ticket_id` nulo, inexistente (purgado, §11.3) ou terminal significa **livre**.
   * Se o ticket que bloqueia foi criado há mais que o tempo máximo do script (`timeout_s` ou `script_timeout_s`) mais `node_offline_timeout_s`, o registro é **WARN** `SKIP_OVERLAP_PRESO`, com o id do ticket: ele provavelmente está preso e precisa de atenção (CR-007, R-26). A lista e a agenda também avisam (§7.6, §7.7).
5. **Compilar o snapshot** a partir de `params_json`. Se for inválido, pausar com `INVALID_PARAM`. O `detail` do `SCHEDULE_PAUSE` traz o código do parâmetro e a mensagem do erro, nunca o valor (R-26). O mesmo vale para `INVALID_CRON`, com a mensagem do parser.
6. Se `create_ticket`, obter `:ticket_id` com `SELECT sq_{prefixo}tickets.NEXTVAL FROM DUAL` e aplicar a reserva otimista:

   ```sql
   UPDATE {owner}.{prefixo}schedules
      SET next_run_at = :new_date,
          last_run_at  = SYSDATE,
          last_ticket_id = :ticket_id
    WHERE id = :id
      AND active = 'Y'
      AND next_run_at = :old_date
   ```

   * Se `rowcount = 1`, fazer o `INSERT` do ticket, com `requested_by` = login do `user_id` da regra, **`scheduled_at = :scheduled_at`** (a ocorrência coberta, nunca no futuro, CR-007 R-27) e a prioridade do passo 2:

     ```sql
     INSERT INTO {owner}.{prefixo}tickets (id, script_id, environment, requested_by, source_ip, status,
            priority, cancel_requested, schedule_id, submitted_params,
            scheduled_at, created_at, created_by)
     VALUES (:id, :script_id, :environment, :requested_by, NULL, 'PENDING', :priority, 'N',
            :schedule_id, :params, :scheduled_at, SYSDATE, :actor)
     ```

   * O índice único `ix_tbsss_tck_occur` impede um segundo ticket para a mesma ocorrência da mesma regra. A violação (ORA-00001) leva a `ROLLBACK` e WARN `DUPLICATE_OCCURRENCE`: outro caminho já gerou o ticket. Em seguida, numa **nova transação**, o agente aplica o **avanço sem ticket** (abaixo) com a mesma `:old_date` (CR-008, R-31); `rowcount = 0` é ignorado. Assim, a regra não é reprocessada a cada ciclo até a próxima ocorrência.
     * **Comportamento atual:** a `:new_date` desse avanço não é a da decisão do passo 3. O agente recalcula a decisão com um novo `SELECT SYSDATE FROM DUAL`; se o minuto virou entre as duas leituras, o `next_date` pode ser outro. Se a nova decisão não tiver `next_date`, nada é gravado. Uma falha nesse avanço só gera WARN, e a regra volta no ciclo seguinte.
   * Se `rowcount = 0`, outro nó processou a regra: fazer `ROLLBACK` e seguir para a próxima.
   * A trigger condicional (§10) preserva o `:ticket_id`. Valores de sequence descartados geram apenas lacunas inofensivas.
   * A reserva é rotina técnica e **não** grava `updated_*` na regra (§10, CR-006). O ticket nasce com `created_by = 'SYSTEM:<agent_id>'`.

   Se `create_ticket` for falso e a regra não concluir (por exemplo, *misfire* `SKIP` fora da tolerância), aplicar o avanço sem ticket.

   **Variante `cron_error` (CR-008, R-19):** a reserva (com ticket) ou o avanço (sem ticket) não move `next_run_at`, porque não há `new_date`; a regra é pausada no mesmo `UPDATE` otimista, que mantém `next_run_at` com o valor lido:

   ```sql
   UPDATE {owner}.{prefixo}schedules
      SET active = 'N', pause_reason = 'INVALID_CRON',
          last_run_at  = CASE WHEN :ticket_id IS NULL THEN last_run_at ELSE SYSDATE END,
          last_ticket_id = NVL(:ticket_id, last_ticket_id),
          updated_at = SYSDATE, updated_by = :actor
    WHERE id = :id AND active = 'Y' AND next_run_at = :old_date
   ```

   Com ticket, o `INSERT` do ticket segue como acima. Com `rowcount = 0`, `ROLLBACK` e próxima regra. A pausa é auditada como `SCHEDULE_PAUSE`, com o `detail` fixo `pause_reason: INVALID_CRON; sem proxima ocorrencia no horizonte` (a expressão é válida, então não há mensagem do parser), e registrada em WARN.

   **Avanço sem ticket (CR-007, R-05)**, usado no passo 4 e no *misfire* `SKIP` sem conclusão. Não mexe em `last_run_at`, `last_ticket_id` nem `updated_*` (rotina técnica, §10):

   ```sql
   UPDATE {owner}.{prefixo}schedules
      SET next_run_at = :new_date
    WHERE id = :id AND active = 'Y' AND next_run_at = :old_date
   ```

   Se `rowcount = 0`, `ROLLBACK` e próxima regra.
7. **Pausa** (sempre otimista e só sobre regra **ativa**, CR-007 R-19):

   ```sql
   UPDATE {owner}.{prefixo}schedules
      SET active = 'N', pause_reason = :reason,
          updated_at = SYSDATE, updated_by = :actor
    WHERE id = :id AND active = 'Y' AND next_run_at = :old_date
   ```

   `:actor` é `SYSTEM:<agent_id>` no desdobro e o login de quem pausou na pausa manual (§7.6). Com `rowcount = 0`, a regra já foi pausada ou concluída por outro caminho: `ROLLBACK`, sem auditoria.

   A pausa é registrada em `tbsss_audit` (`SCHEDULE_PAUSE`) e no log em WARN.
8. `COMMIT` único. **Erro de banco (CR-008, R-22):** qualquer `DatabaseError` do contrato (rede, prazo, ORA-01653/01688 de espaço, ORA-30036, ORA-00060, ORA-04068 e outros) leva a `ROLLBACK`, WARN `DESDOBRO_ERRO_BANCO` com o código e nova tentativa no ciclo seguinte, sem pausar. O agente conta, em memória, as falhas seguidas de cada regra (zeradas no primeiro sucesso ou ao reiniciar); na **3ª** falha seguida, a regra é pausada com `INTERNAL_ERROR` como abaixo, com o `detail` `<n> falhas seguidas de banco (<código>)`.
   * **Erro de rede (comportamento atual):** a falha é contada, mas o erro é relançado: o desdobro encerra o ciclo e o agente reconecta. A regra **nunca** é pausada por erro de rede, nem na 3ª falha; só um erro de banco que não é de rede, a partir da 3ª falha seguida, chega à pausa.

   **Exceção que não é de banco** (ex.: erro de programação, dado incoerente): `ROLLBACK`, log ERROR com o stack e, numa **transação separada**, pausa da regra com `INTERNAL_ERROR` (ator `SYSTEM:<agent_id>`), auditada como `SCHEDULE_PAUSE` com a classe do erro no `detail` (CR-007, R-08). Diferente do passo 7, essa pausa não confere `next_run_at`, porque a regra pode nem ter sido lida:

   ```sql
   UPDATE {owner}.{prefixo}schedules
      SET active = 'N', pause_reason = 'INTERNAL_ERROR',
          updated_at = SYSDATE, updated_by = :actor
    WHERE id = :id AND active = 'Y'
   ```

   Se essa pausa também falhar, a regra é ignorada até o fim do ciclo. Uma regra com defeito nunca fica travando as demais no topo da leitura.

**Conclusão da regra (`complete = True`, `next_date = None`):**

`next_run_at` é `NOT NULL`, então a conclusão **não** grava `NULL`. Ela substitui os passos 6 e 7 por um **único** `UPDATE` otimista, que mantém `next_run_at` com o valor lido:

```sql
UPDATE {owner}.{prefixo}schedules
   SET active = 'N', pause_reason = 'COMPLETED',
       last_run_at  = SYSDATE,
       last_ticket_id = :ticket_id,
       updated_at = SYSDATE, updated_by = :actor
 WHERE id = :id
   AND active = 'Y'
   AND next_run_at = :old_date
```

* **Com ticket** (a ocorrência atual ainda gera ticket): `:ticket_id` vem do `NEXTVAL` do passo 6. Se `rowcount = 1`, segue o `INSERT` do ticket, como no passo 6. Se `rowcount = 0`, `ROLLBACK` e próxima regra.
* **Sem ticket** (`SKIP` fora da tolerância em `ONCE`, ou sobreposição): `last_run_at` e `last_ticket_id` **não** são alterados. O `SET` fica só com `active`, `pause_reason` e `updated_*`.
* Nos dois casos, `:actor = 'SYSTEM:<agent_id>'` (§10, CR-006).
* A conclusão é auditada como `SCHEDULE_PAUSE`, com o detalhe `pause_reason: COMPLETED`, e registrada em INFO (não em WARN, porque não é uma falha).
* O passo 7 (pausa) não se aplica à conclusão.

**Sobreposição numa regra que conclui:** se, no passo 4, o `last_ticket_id` ainda estiver `PENDING`/`RUNNING` e a decisão for `complete = True`, a regra é concluída **sem ticket** (UPDATE acima, variante sem ticket). A ocorrência atual entra em `missed`, e o log registra INFO `SKIP_OVERLAP` com o total de perdidas.

**Bind de datas:**

* `:old_date` e `:new_date` são declarados pelo `db_conn` com o tipo de data do driver (no Oracle, `setinputsizes` com `cx_Oracle.DATETIME` ou `oracledb.DB_TYPE_DATE`).
* Um `datetime` com microssegundos **nunca** é comparado a uma coluna `DATE`. A regra travaria silenciosamente.
* `:old_date` é usada **exatamente como retornada pelo banco** (passo 1), nunca recalculada nem convertida por fuso. `:new_date` sai do `recurrence.py` já sem segundos nem microssegundos (§7.2).
* **Teste obrigatório (F7.3/F8.4):** um desdobro com `old_date`/`new_date` contendo microssegundos não pode resultar em `rowcount = 0`. O tipo `DATE` declarado no bind descarta a fração.

**Contrato do repositório para o desdobro (F8.4):** `src/sss/persistence/oracle/scheduler_schedules.py` (processo batch, sem FAKE, §2.5) expõe operações distintas:
* a leitura paginada das regras vencidas e o lock de cada uma com `SKIP LOCKED` (SQL acima);
* a leitura completa da regra;
* a reserva otimista com a inclusão do ticket (passo 6), numa única operação;
* a conclusão, com e sem ticket;
* o avanço sem ticket;
* a pausa (passo 7), inclusive a pausa por `INTERNAL_ERROR` numa transação separada.

Todas recebem a conexão da transação do ciclo e nunca fazem `COMMIT` sozinhas; o `COMMIT` único é do passo 8. Para montar a decisão, o repositório também lê o login do responsável, o script com os vínculos de parâmetros (para o snapshot v7) e a situação do `last_ticket_id`. A violação de `ix_tbsss_tck_occur` no `INSERT` do ticket chega a quem chama como `DuplicateOccurrence` (passo 6). As operações do §8.8 e do §8.9 (`mark_node_offline`, `finalize_fenced`) ficam em `src/sss/persistence/oracle/scheduler_queue.py` (F8.4a).

### 7.6 Cadastro de regras na UI (decisões do F5.2)

Implementação: `src/sss/web/controllers/schedules.py`, `src/sss/services/schedules_service.py` e `src/sss/web/templates/schedules/`. O questionário de parâmetros é o mesmo do disparo (`src/sss/web/templates/components/questionnaire.html`).

* **Validação estrita (sem truncamento):** todo campo recebido é validado no tamanho e no formato exatos. Um valor mais longo ou fora do formato é **recusado** com mensagem no campo, nunca cortado. Exemplos: dia do mês `100` ou `311`, hora `03:000`, data com segundos ou frações (`…T10:00:00.999`).
* **Escolha de script e ambiente:** na inclusão, a escolha é feita em etapas e usa os mesmos filtros do disparo (§4.3.A): só aparecem scripts e ambientes em que o editor tem `can_execute`. Por isso, quem não é admin precisa também de `EXEC_SCRIPT`.
  * **Mesma forma do disparo (CR-017c):** os scripts aparecem numa lista clicável, agrupada por grupo e categoria, na ordem de exibição dos scripts (CR-041), com a busca dos cartões de Rodar um script (§5.8); os ambientes, numa lista clicável com o selo "Produção" (§5.4). Com um único ambiente para o editor, a tela vai direto à recorrência e ao questionário, sem "Trocar ambiente".
* **Edição (D2):** script e ambiente ficam **fixos**. Para usar outro script ou ambiente, cria-se uma nova regra.
* **`user_id`:** a inclusão e a edição gravam o editor, que precisa ter `can_execute` vigente (§10). Sem essa permissão, a operação é negada e a regra fica intacta. A tela de edição sempre avisa: "Ao salvar, esta regra passará a executar com as suas permissões." O criador original fica em `created_by`, que nunca muda (§10, CR-006).
* **Datas:**
  * O servidor valida as datas e as converte para `datetime` sem microssegundos.
  * `start_date` é obrigatória em `ONCE`. Nos demais tipos, vazio significa "agora" (relógio do banco, truncado ao minuto) (D3).
  * Um `start_date` no passado é aceito, desde que exista próxima execução.
  * Uma regra sem próxima execução (por exemplo, `ONCE` no passado ou `end_date` vencida) é rejeitada.
* **Campos por tipo:** só os campos do tipo escolhido são gravados; os demais ficam nulos, como exige `ck_tbsss_sch_fields`. Na `WEEKLY`, as caixas seg–dom viram `week_days` em ISO ordenado (ex.: `1,3,5`).
* **Nome da regra (D7):** obrigatório, até 60 caracteres e **sem unicidade**.
* **`params_json`:**
  * Guarda as respostas **resolvidas** (já com a precedência do §6.1 aplicada) e validadas, como objeto `{codigo: valor}` com `sort_keys`.
  * Valores nulos são omitidos, e `CHECKBOX` é gravado como `"true"`/`"false"`.
  * No salvamento, o snapshot completo é compilado só para validar; o daemon recompila a cada desdobro.
* **Parâmetros sensíveis na edição:** o valor salvo nunca é reexibido, nem de forma derivada: a versão do formulário troca as respostas sensíveis do `params_json` pelo marcador do §10. Um campo vazio mantém o valor anterior, e a tela indica isso. Na auditoria, o valor aparece como `******`, com `(alterado)` quando muda.
* **Prioridade:** igual ao disparo (§5.3), com padrão 2. Na edição, quem não é admin não consegue manter a prioridade 1.
* **Concorrência:** a edição usa o padrão de versão e `esperado` dos cadastros (§10). O `esperado` inclui `next_run_at`, então um desdobro feito entre a leitura e a gravação gera conflito.
* **Efeito da edição na agenda:**
  * salvar recalcula `next_run_at` a partir de agora. Uma ocorrência já vencida e ainda não desdobrada (daemon atrasado) é descartada, sem ticket;
  * editar uma regra pausada ou `COMPLETED` **não** a reativa: ela continua pausada até a retomada explícita.
* **Auditoria:**
  * A inclusão grava `CREATE`.
  * A edição grava `UPDATE` e **sempre** começa por `user_id: <anterior> (login) -> <novo> (login)`, mesmo quando o editor não muda. Sem nenhuma mudança e com o mesmo editor, nada é gravado.
* **Pausa manual:** grava `active = 'N'` e `pause_reason = 'MANUAL'`, de forma otimista sobre `next_run_at` e só sobre regra ativa (§7.5 passo 7), e audita `SCHEDULE_PAUSE` com o login e o IP de quem pausou. Se a regra foi pausada ou concluída entre a leitura e o clique, a operação vira conflito, sem gravar nem auditar (CR-007, R-19).
* **Retomada:**
  * Revalida `can_execute` de **quem retoma**, recalcula `next_run_at` a partir de agora, limpa `pause_reason` e grava `active = 'Y'`. Audita `UPDATE`.
  * **Reavaliação da causa (CR-007, R-26):** antes de retomar, o servidor confere o que o desdobro conferiria: responsável ativo e com `can_execute` para o script e o ambiente, script e ambiente ativos, snapshot compilável a partir de `params_json` e, em `CRON`, ocorrência no horizonte. Se algo falhar, a retomada é recusada com a causa em linguagem simples e a orientação "Edite a regra para corrigir (ao salvar, ela passa a rodar com as suas permissões) e depois retome."
  * O responsável (`user_id`) não muda: os privilégios dele continuam sendo revalidados a cada desdobro (§7.5 passo 2).
  * Uma regra `COMPLETED` só é retomada se ainda houver próxima execução (D5). Pausar uma regra já pausada, ou retomar uma ativa, gera aviso sem gravar nem auditar.
* **Colunas de registro (CR-006):** a inclusão grava `created_*`; edição, pausa manual e retomada gravam `updated_*` com o login de quem agiu. O formulário de edição mostra o quadro Registro (§10).
* **Lista:**
  * Mostra as regras dos ambientes autorizados ao perfil (admin: todas). Uma regra fora do escopo é tratada como inexistente (404).
  * O filtro "Ambiente" é uma lista dos ambientes do escopo (admin: todos os cadastrados), como o da lista de tickets (CR-018b).
  * A situação aparece como "Ativo" ou "Pausado" mais o motivo (D4): Pausado manualmente, Concluída, Responsável inativo, Responsável sem permissão, Script inativo, Ambiente inativo, Parâmetros inválidos, Expressão CRON inválida ou Erro interno (`INTERNAL_ERROR`, CR-007).
  * **Aviso nas regras ativas (CR-007, R-26):** a lista avisa a regra cuja execução anterior ainda está na fila ou rodando ("A próxima vez pode ser pulada: a execução #{id} ainda está {situação}") e a regra que o desdobro vai pausar ("Será pausada: {motivo}"), com as mesmas checagens da retomada.
* **Última pausa no formulário (CR-007, R-26):** uma regra pausada mostra "Pausada em {data} por {ator}: {motivo}", a partir de `pause_reason` e do quadro Registro (`updated_at`/`updated_by`, §10), com a orientação de corrigir e retomar.
* **Prévia:** um POST com CSRF devolve as próximas 5 execuções e a descrição em português, chamado com *debounce* de 500 ms. A ajuda da sintaxe CRON fica num bloco recolhível do próprio formulário (D6).

---

### 7.7 Agenda: o que vai rodar (`schedules/agenda`, CR-004)

Responde "o que vai rodar hoje e nos próximos dias?". Exige `MANAGE_SCHEDULES` e mostra só as regras dos ambientes autorizados ao perfil (admin: todas), como a lista do §7.6.

* **Período:** de agora até o fim do 7º dia seguinte, pelo relógio do banco (§7.1).
* **Regras incluídas:** só as ativas. A tela avisa: "Regras pausadas não aparecem aqui."
* **Ocorrências:** são calculadas pelo `recurrence.py`, a partir de `next_run_at` (inclusive), respeitando `end_date`. Há dois limites:
  * no máximo **20 por regra** no período; acima disso aparece "e mais {n} vezes neste período" (por exemplo, CRON a cada minuto). A contagem das excedentes para em 5.000 por regra (`_AGENDA_COUNT_MAX`); acima disso, a frase fica em "e mais 5000 vezes neste período", sem indicar que há mais;
  * no máximo **500 no total**, com aviso quando passar.
* **Apresentação:** agrupada por dia ("Hoje", "Amanhã", "sexta-feira, 18/10"), em ordem de horário. Cada linha mostra:
  * a hora;
  * o nome da regra;
  * o script;
  * o ambiente;
  * a frase da recorrência (`describe()` ou o tipo em português);
  * o link para a regra.
* `next_run_at` no passado (daemon atrasado) aparece em "Atrasado", no topo, com a frase "deveria ter rodado às {hora}; vai rodar assim que o servidor puder". Com `misfire_policy = SKIP` e atraso acima de `misfire_tolerance_s`, a frase é "passou do horário e será pulada (política de atraso: pular)" (CR-007, R-26).
* **Previsão fiel ao daemon (CR-007, R-26):** cada regra recebe as checagens do desdobro (§7.5, passos 2, 4 e 5). A regra que será pausada aparece com "Será pausada: {motivo}", e a regra cuja execução anterior ainda está na fila ou rodando, com "Pode ser pulada: a execução #{id} ainda está {situação}". Regras `CRON` sem ocorrência no horizonte aparecem num bloco "Regras com problema", e não somem.
* **Limitações conhecidas da previsão (comportamento atual):**
  * a frase "será pulada" do bloco "Atrasado" mede o atraso desde `next_run_at` (a vencida **mais antiga**), e não pela vencida mais recente, como o daemon (§7.4, CR-008 R-21). Uma regra `SKIP` com várias vencidas pode aparecer como "será pulada" e, no daemon, gerar o ticket da mais recente, se ela estiver na tolerância;
  * cada regra mostra um aviso só: o "Será pausada" é conferido apenas quando não há aviso de sobreposição ("Pode ser pulada"). Uma regra com execução anterior na fila ou rodando não mostra que também será pausada. A lista de regras (§7.6) segue a mesma ordem.
* A tela traz a nota "É uma previsão: a execução real depende de um servidor livre."
* Usa as leituras existentes de `RepoSchedules` (listagem com filtro de ativos). Não grava nada e não audita.
* A lista de agendamentos ganha o botão "Ver agenda", e o menu Operação tem o item "Agenda" (CR-017c).

## 8. Motor de Execução (ciclo 2 do daemon)

### 8.0 Camada de plataforma (`src/sss/platform/os_platform/`, CR-001 e CR-005)

O daemon chama apenas a interface abaixo, implementada em `posix.py` (Linux e demais Unix; CR-005: somente POSIX). O restante do motor não conhece o sistema operacional.

| Operação | Implementação POSIX |
|---|---|
| `start_process` (§8.4) | `Popen(argv, start_new_session=True, close_fds=True, stdin=DEVNULL, cwd=work_dir/ticket_<id>/exec, preexec_fn=_child_limits)`, com o log como stdout/stderr, `umask` de `child_umask` (tela Configurações, CR-040; padrão `0027` → `0640`/`0750`) e `setrlimit` só do *core dump* (0; o limite de arquivos abertos é o da conta desde o CR-036, D2), com a conta do agente (CR-032, D7: o mesmo em DEV e PROD; sem `sudo` nem helper) |
| `signal_group(execution, signal_value)` (não bloqueante) | `os.killpg`, com a identidade do líder conferida contra PID reciclado. **Nunca espera:** a escalada SIGTERM → `kill_grace_s` → SIGKILL → coleta é uma máquina de estados do laço (§8.1, §8.9) |
| `executor.check(execution)` (fora da plataforma) | `Popen.poll()` para o filho direto, sem esperar. Grupo que **não** é filho do daemon (startup check) é acompanhado por `process_exists` + identidade, sem `wait()` |
| `process_identity(pid)` (contra PID reciclado) | Linux: `starttime` de `/proc/<pid>/stat` (campo 22, após o último `)`). Outros Unix: `None` (identidade desconhecida), porque `/proc/<pid>/psinfo` e `sysctl KERN_PROC` exigiriam ler estruturas binárias de cada sistema, sem `ctypes` (AGENTS §3.2) |
| `process_exists(pid)` | `os.kill(pid, 0)`; `EPERM` (processo de outro usuário) conta como existente |
| `lock_instance(path)` | `fcntl.flock(LOCK_EX \| LOCK_NB)` |
| `is_privileged_user()` | `os.geteuid() == 0` |
| `validate_restricted_file(path)` (segredos, §4.1) | Arquivo regular com permissão mínima de leitura (`os.R_OK`; permissões adicionais não impedem) |
| `validate_script_path` (§8.5, CR-011) | Arquivo real (o caminho pode ter link simbólico): existe, é regular e tem permissão mínima de leitura (`os.R_OK`; escrita de grupo/outros não impede) |
| `create_work_dir` (§8.4) | cria a pasta pedida com `0700` (estado local); o executor a chama para `work_dir/ticket_<id>/` e para `ticket_<id>/exec/` |
| `create_output_dir` (CR-012) | Cria a pasta de saída do ticket nível a nível com `0700`, recusando link e item que não seja diretório do agente |
| `ensure_dir` (CR-032, D12) | Cria na subida a pasta que falta, com o modo dado |
| Parada | SIGTERM/SIGINT acionam a flag |

Na Fase 3, os arquivos deixados pelo script em `SSS_OUTPUT_DIR` permanecem diretamente no disco compartilhado (sem empacotamento nem processo separado de zip no agente); a navegação e o streaming de saída ficam em `src/sss/platform/output_area.py`, dentro da camada `platform`.

* **O que o agente acompanha:** o `Popen` do script, filho direto do agente e líder do grupo; morte por sinal vira `returncode` negativo, convertido como no §5.2. O PID registrado (`process_id`, nome do log) é o do script, e `process_start` é a identidade dele.

O arquivo `work_dir/sss-<agent_id>.stop` também aciona a flag.

### 8.1 Laço principal

```text
inicialização (§8.12) -> loop (uma coisa por vez, sem espera dentro das operações):
  toda iteração                 : checagem do fence (§8.9) + máquinas de encerramento (SIGTERM → prazo → SIGKILL) + coleta dos processos que terminaram
  a cada cancel_poll_interval_s : varredura própria (§8.7) + cancelamentos + timeouts + finalizações pendentes
  a cada heartbeat_interval_s   : heartbeat (§8.7)
  a cada orchestrator_interval_s: releitura dos ambientes ativos + conferência da configuração crítica (§8.12) + NODE_OFFLINE (§8.8) + desdobro (§7.5) + avanço dos grupos de execução (abaixo) + claim (§8.2-8.4) + expurgo periódico de work_dir, outputs e logs (§8.14)
  a cada upload_dirs_sync_interval_seconds: sincronização atômica de var/<agente>/upload_dirs.env com backup/retenção em .bkp/ (§8.15)
  sinal SIGTERM/SIGINT ou arquivo .stop : graceful shutdown (§8.11)
  entre iterações               : select/sleep até o próximo prazo, no máximo 1 s
```

**Avanço dos grupos de execução (CR-042, fase G6, D-G2; §5.14):** `src/sss/scheduler/group_advance.py`, chamado pelo ciclo do orquestrador depois do desdobro e antes do claim e suspenso na parada e em modo cercado, como o desdobro. Qualquer agente avança qualquer execução: o avanço não depende dos ambientes que o agente atende. O SQL fica em `src/sss/persistence/oracle/scheduler_group_runs.py` (processo batch, sem FAKE, §2.5), sem `COMMIT` nem `ROLLBACK` próprios.

* **Varredura:** execuções `RUNNING`, filtradas pela expressão do índice único `ix_tbsss_grn_run` (`sql_ident.FBI_GRN_RUN_GROUP_CASE IS NOT NULL`, D-G3), cujo passo atual está `QUEUED` com ticket `SUCCESS`, `FAILED` ou `CANCELLED`, por `id`, em páginas de `schedule_batch_size`, até a página vir incompleta ou o orçamento acabar.
* **Uma transação por execução:**
  1. `SELECT ... FOR UPDATE SKIP LOCKED` na execução; se outro agente está com ela, segue para a próxima;
  2. relê os passos com o estado dos tickets; se a execução não está mais `RUNNING`, ou o passo atual não está `QUEUED`, ou o ticket dele não terminou, não faz nada (idempotência);
  3. copia o estado do ticket para o passo (`updated_by = 'SYSTEM:<agente>'`);
  4. decide pela tabela de estados (`advance_decision`, D-G7): ticket `CANCELLED` encerra `CANCELLED`, qualquer que seja a regra de falha; `FAILED` com `STOP` encerra `FAILED`; com passo seguinte, avança; no último passo, `SUCCESS` só se todos os passos deram certo, senão `FAILED`;
  5. para avançar, cria o ticket do passo seguinte (`PENDING`, snapshot do passo, solicitante e prioridade da execução, interpretador digitado do snapshot em `interpreter_path`, `source_ip` nulo, `parent_ticket_id` igual ao ticket que o passo já tinha de antes de uma retomada, ou nulo, D-G10), com `created_by = 'SYSTEM:<agente>'` e sem auditoria própria, como os tickets do desdobro (CR-006); põe o passo em `QUEUED` e avança `current_step`. Para encerrar, grava o estado final com `finished_at` e a auditoria `GROUP_RUN_FINISH` (ator `SYSTEM:<agente>`, detalhe `grupo <nome> execucao #<id>: passo <n> de <total> <estado do ticket> -> <estado final>`);
  6. `COMMIT` único. Cada `UPDATE` exige o estado lido (passo `QUEUED` ou `WAITING`, execução `RUNNING` no mesmo passo); se outra operação mudou a linha, a transação é desfeita.
* **Falha:** erro numa execução desfaz só a transação dela, com ERROR no log (sem pilha nos erros de banco), e ela volta no ciclo seguinte; conexão perdida interrompe o ciclo, e o laço reconecta. Não há pausa nem contador de falhas, porque a execução não tem estado de erro: o defeito que persistir aparece no log a cada ciclo.
* **Log:** ação `GRUPO`, uma linha por execução (`execucao de grupo <id>: passo 1 de 3 SUCCESS; passo 2 com o ticket <n>` ou `... execucao encerrada <estado>`) e, quando houve avanço, encerramento ou erro, o resumo do ciclo.
* **Atraso:** entre o fim de um passo e a criação do ticket seguinte passam até `orchestrator_interval_s`, mais o tempo até o claim. Com o banco fora, nada avança.

**Orçamento de tempo (CR-007, R-04):**

* Nenhuma operação bloqueia além de `call_timeout_ms` (chamadas ao banco e abertura de conexão, §2.3) ou de um passo de E/S local.
* Não há `sleep` nem `wait()` dentro das operações: reconexão (uma tentativa por ciclo), encerramento de processos (máquina de estados) e espera entre ciclos são prazos do relógio monotônico.
  * **Exceção aceita (decisão 19 C, 30/10/2026):** o `os_platform.stop_ticket` do ticket "talvez iniciado" espera até `kill_grace_s` (5 s, fixo) que os processos saiam. Ele roda na subida, antes do laço, e também na varredura do laço (§8.7) quando acha um ticket `RUNNING` deste agente fora do mapa local com `.sss_spawn` e sem `.sss_proc`. É um caminho raro (o `COMMIT` do claim com desfecho desconhecido ou o mapa local perdido); nele, o laço pode ficar até 5 s sem heartbeat nem fence, dentro do `heartbeat_interval_s` e longe do `fence_timeout_s`.
* O fence é verificado no início de toda iteração e depois de cada chamada ao banco.
* O claim, o desdobro e o avanço dos grupos param ao gastar `heartbeat_interval_s / 2` no ciclo; o restante fica para o ciclo seguinte.
* **Log pump com orçamento (CR-008, R-11):** cada rodada do pump (§8.10) também para ao gastar `heartbeat_interval_s / 2`, com rodízio entre os tickets (a rodada seguinte começa pelo ticket seguinte ao último atendido). O que sobra fica para a rodada seguinte; o arquivo local continua integral. O heartbeat é feito **antes** do pump na mesma iteração.
* A regex dos parâmetros, que roda no desdobro, é do subconjunto seguro (§6.2, D5).
* Assim, o maior intervalo sem verificar o fence é `call_timeout_ms / 1000 + 1` s, o que sustenta as invariantes I3 e I4 do §8.9.
  * **Ressalvas:** com cliente Oracle abaixo do 18.1, a sessão segue sem `call_timeout` (decisão 11 B, §2.3), e uma chamada travada não tem prazo do lado do cliente: aí I3 e I4 dependem do `SQLNET.EXPIRE_TIME`/rede. E o `stop_ticket` do talvez iniciado espera até `kill_grace_s` (exceção do §8.1, decisão 19 C).

### 8.2 Seleção de candidatos

O agente só tenta o claim se `execucoes_locais < max_parallel_jobs`, **e** se o espaço livre no sistema de arquivos de `log_dir` for de pelo menos `[agent] log_dir_min_free_mb` (CR-008, R-25; medido por `os.statvfs` a cada ciclo de claim). Abaixo disso, não faz claim e registra WARN `DISCO_LOG` uma vez por minuto; os tickets em execução continuam. Com `output_dir` (CR-012), a mesma conferência vale para o sistema de arquivos dele (WARN `DISCO_SAIDA`). Os placeholders `:env0..:envN` são **gerados pelo código** a partir dos ambientes atendidos **ativos agora**; os valores sempre são binds.

Três leituras curtas, sem varrer a fila (CR-013), com o índice `ix_tbsss_tck_queue (status, environment, priority, GREATEST(scheduled_at, created_at), id, script_id)`:

1. **Scripts e teto:** `SELECT id, max_parallel_env FROM {owner}.{prefixo}scripts` (CR-026: sem filtro de interpretador; todo agente atende qualquer um).
2. **Em execução por par:** `SELECT script_id, environment, COUNT(*) FROM {owner}.{prefixo}tickets WHERE status = 'RUNNING' AND environment IN (:env0, :env1) GROUP BY script_id, environment` (faixa curta de `ix_tbsss_tck_queue`, que tem `status` na frente). O agente separa, por ambiente, os scripts **elegíveis**: os abaixo do teto.
3. **Janela:** para cada ambiente e cada prioridade original (1 a 4), os `:batch_size` primeiros da fila pela ordem do índice, só dos scripts elegíveis; os blocos são juntados e ordenados pela ordem da fila:

```sql
SELECT id, script_id, environment FROM (
  SELECT j.id, j.script_id, j.environment FROM (
    SELECT id, script_id, environment, prio, inicio FROM (
                   SELECT id, script_id, :env0 environment, 1 prio, GREATEST(scheduled_at, created_at) inicio
                     FROM {owner}.{prefixo}tickets
                    WHERE status = 'PENDING' AND environment = :env0 AND priority = 1
                      AND GREATEST(scheduled_at, created_at) <= SYSDATE
                      AND (script_id IN (:s0_0, :s0_1))
                    ORDER BY GREATEST(scheduled_at, created_at), id) WHERE ROWNUM <= :batch_size
    UNION ALL ...   -- um bloco por environment x priority (1 a 4)
  ) j JOIN {owner}.{prefixo}tickets c ON c.id = j.id
   WHERE c.status = 'PENDING' AND c.cancel_requested = 'N'
   ORDER BY GREATEST(1, j.prio - CASE WHEN :env_min > 0
                                      THEN FLOOR((SYSDATE - j.inicio) * 1440 / :env_min) ELSE 0 END),
            j.inicio, j.id
) WHERE ROWNUM <= :batch_size
```

* **Por que é exato:** dentro de uma prioridade original, a prioridade efetiva só cai com a espera, então os `:batch_size` primeiros de cada prioridade por `(inicio, id)` contêm o lote exato da ordem completa. `inicio <= SYSDATE` equivale a `scheduled_at <= SYSDATE`, porque `created_at` nunca passa de agora.
* **Por que é barato:** cada bloco é um `INDEX RANGE SCAN` sem sort e sem acesso à tabela, que para no `:batch_size` (4 leituras por bloco no GFPR); só os até `4 × ambientes × :batch_size` escolhidos voltam à tabela, pela PK, para conferir `cancel_requested`. Com 1 milhão de `PENDING` num ambiente, o ciclo caiu de 22.616 para 264 leituras lógicas e de 1,25 s para 0,18 s, com 1, 2 ou 5 agentes (CR-013). As colunas simples na frente do índice são o que permite ao Oracle parar no lote: um índice só com `CASE` (só dos `PENDING`) nunca eliminava o sort.
* **Teto na própria seleção (CR-007, R-07):** os scripts no teto saem da janela pelo filtro `script_id IN (...)`, aplicado no próprio índice. Sem isso, um script saturado ocupava o lote inteiro e os demais nunca eram vistos. O claim (§8.3) continua com a checagem definitiva, sob lock. Os placeholders `:s<environment>_<n>` são gerados por contagem, em listas de até 900 (o Oracle recusa mais de 1.000 itens num `IN`).
* **Ordem:** pela prioridade efetiva (§5.3, `:env_min` = `queue_aging_min`, idade contada desde `GREATEST(scheduled_at, created_at)`, CR-008 R-20), depois esse mesmo início da espera e `id`. O `EXPLAIN` está em `docs/explain/SCHEDULER.md`.
* **Ambientes atendidos (CR-007, D2; Etapa 2, D5):** o agente relê a cada ciclo do orquestrador o próprio vínculo em `tbsss_agent_envs` (junção com `tbsss_environments`, só com binds) e usa só os ambientes vinculados que estão ativos e com credencial válida. Desativar um ambiente, ou retirá-lo do agente na tela Agentes por Ambiente, para os claims novos sem reiniciar os agentes; o que já roda termina normalmente. Incluir ou reativar volta a atendê-lo. Ambiente incluído com a credencial inválida fica fora do claim, com ERROR uma vez por mudança, sem derrubar o agente. Se a releitura falhar, o agente mantém a última lista (WARN na primeira falha). Quando a lista efetiva muda, ela é regravada em `tbsss_agents.environments` (`publish_environments`, rotina técnica sem `updated_*`), que os painéis e o `sss-health` usam; os dois expurgos em disco (§8.14) usam a mesma lista.

Desde o CR-026 a leitura 1 não filtra o interpretador: o agente pega qualquer script dos ambientes que atende, e o interpretador é conferido na execução (§8.5); num servidor sem nenhum interpretador possível (digitado, `#!` e cadastro, com a troca `python` ↔ `python3`; CR-027), o ticket termina em `PRECHECK_FAILED` (`INTERPRETER_NOT_FOUND`) em vez de esperar outro agente.

Não há filtro por pasta (CR-005) nem por pasta base (CR-023): o claim não olha o caminho, e um agente que não tenha o arquivo, não tenha a pasta base de um caminho relativo (`NO_BASE_DIR`) ou em que o arquivo não passe na §8.5 finaliza o ticket com `PRECHECK_FAILED`.

### 8.3 Claim em três passos (por candidato, uma transação)

1. **Serialização por script:**
   ```sql
   SELECT id, max_parallel_env
     FROM {owner}.{prefixo}scripts
    WHERE id = :script_id
      FOR UPDATE WAIT 5
   ```
   ORA-30006 ou ORA-00054 leva a `ROLLBACK` e ao próximo candidato, com uma linha `WARNING [action=CLAIM] claim do ticket <id> pulado: linha do script <id> travada por outra sessao (<código>, FOR UPDATE WAIT 5)`, sem stack trace (§13; F9.1d).
2. **Checagem de teto** (usa `ix_tbsss_tck_scr`):
   ```sql
   SELECT COUNT(*) FROM {owner}.{prefixo}tickets
    WHERE script_id = :script_id AND environment = :environment AND status = 'RUNNING'
   ```
   Se `total >= max_parallel_env`, `ROLLBACK` e próximo candidato.
3. **Reserva atômica, ainda sem PID:**
   ```sql
   UPDATE {owner}.{prefixo}tickets
      SET status = 'RUNNING', agent_id = :agent_id,
          started_at = SYSDATE, heartbeat_at = SYSDATE,
          updated_at = SYSDATE, updated_by = :actor
    WHERE id = :ticket_id AND status = 'PENDING' AND cancel_requested = 'N'
   RETURNING started_at INTO :started_at
   ```
   `:actor = 'SYSTEM:<agent_id>'` (§10, CR-006).
   Se `rowcount = 1`, `COMMIT`; o claim devolve o `started_at` (relógio do banco), que dá a pasta do log de execução (§8.4, passo 3). Se for 0, `ROLLBACK` e próximo candidato.

   Logo depois do `COMMIT`, o ticket entra no mapa local do agente, antes de qualquer outra operação (CR-007, R-03). Se o `COMMIT` falhar com desfecho desconhecido, o agente não executa o ticket; a varredura própria reconcilia o estado (§8.7).

**Ordem de locks do sistema** (evita deadlock):
* claim: `tbsss_scripts` → `tbsss_tickets`;
* desdobro: `tbsss_schedules` → `tbsss_tickets`.

É proibido inverter essas ordens.

### 8.4 Pré-validação, spawn e registro do PID

1. **Pré-validação do snapshot e do contexto.** Qualquer falha leva a `FAILED` com `PRECHECK_FAILED` e `-4`, com a linha `[SSS]` do §5.2 no log (o código entre parênteses):
   * o JSON é válido (`INVALID_JSON`), é um objeto com todas as chaves do snapshot (`INVALID_STRUCTURE`) e tem `version` 5, 6 ou 7 (`UNSUPPORTED_VERSION`);
   * `interpreter` é um nome da allowlist (`python`, `python3`, `sh`, `bash`) ou uma chave anterior ao CR-026, aceita nas três versões (`INTERPRETER_NOT_ALLOWED`); `interpreter_override`, se houver, é texto (`INVALID_STRUCTURE`);
   * `args` é uma lista de textos, sem caractere de controle (`INVALID_ARGS`, CR-007 R-32);
   * `path_file` e `interpreter` do snapshot são iguais aos do cadastro atual do script, a chave anterior ao CR-026 pelo nome equivalente (`REGISTRATION_CHANGED`, CR-007 R-24);
   * `path_file` (absoluto, ou relativo junto da pasta base deste agente, CR-023) passa na §8.5 neste agente, que fornece o `script_real` (códigos do `path_guard`);
   * o `argv` é montado pelo agente (§6.4) na ordem do CR-027: o digitado no disparo, o `#!` e o nome do cadastro no `PATH` do agente (`python` e `python3` servem um ao outro), pulando quem não existe (`INTERPRETER_NOT_FOUND` se nenhum existir e for executável); o executável usado é gravado em `interpreter_used` junto com o PID (passo 5);
   * o script segue `active = 'Y'` (`SCRIPT_INACTIVE`) e homologado para o ambiente (`NOT_HOMOLOGATED`);
   * o ambiente do ticket segue ativo (`ENVIRONMENT_INACTIVE`) e o **solicitante** ainda tem `rbac.can_execute` para o script e o ambiente, com o mesmo contexto de RBAC do desdobro (`NO_PERMISSION`, CR-007 D2);
   * os diretórios ativos (`active = 'Y'`) de `tbsss_upload_dirs` são conferidos fisicamente no disco do agente (`os.path.isdir`), conforme a última sincronização (§8.15). Se algum estiver ausente, o agente registra `WARNING` no log e uma nota `[SSS]` no log do ticket, omitindo apenas o diretório ausente de `SSS_UPLOAD_DIRS` / `SSS_UPLOAD_<CODE>_DIR` sem impedir a execução do ticket.

   Uma exceção inesperada nesta fase também finaliza o ticket com `PRECHECK_FAILED` (R-03). **Erro de banco antes do spawn (CR-008, R-07):** só erro de rede ou de prazo (`db_conn.is_network_error` ou `is_timeout`, §2.3) é "banco indisponível": o ticket é **devolvido à fila** (§5.1), ou finalizado `CANCELLED` se `cancel_requested = 'Y'` (R-02). Qualquer outro erro de banco (ex.: ORA-01031 por GRANT faltando, ORA-00942, ORA-30006 de lock persistente) finaliza `PRECHECK_FAILED` com a linha `[SSS] DB_ERROR: ORA-nnnnn` no log, sem a mensagem do Oracle. Se a própria devolução ou finalização falhar, o ticket fica como "devolução pendente" no mapa local (§8.7, R-08).
2. **Diretórios de trabalho (Fase 2 — unificados):**
   * `work_dir/ticket_<id>/` (`var/<agente>/works/ticket_<id>/`, `0700`, exposto como `SSS_WORK_DIR` no `sss_context.env`), guarda o arquivo de contexto não sensível `sss_context.env` (`0600`, §8.6), a subpasta `exec/` (`cwd`, `HOME` e `exec/tmp/` como `TMPDIR`) e o estado local (`.sss_spawn`, `.sss_proc` e `.sss_result`, §8.7). Na Fase 2, `work_dir/ticket_<id>/`, `exec/` e `sss_context.env` são **preservados após a conclusão do ticket** e removidos apenas pela rotina periódica de retenção (`work_dir_retention_days`, tela Configurações, CR-040; padrão 365 dias, §8.14);
   * **pasta de saída (CR-012 / Fase 3):** quando `output_dir` está ativo (padrão `[storage] output_base_dir = var/outputs` ou sobrescrita por instância), `output_dir/<ambiente>/<pasta do script>/AAAA/MM/DD/HH/MI/ticket_<id>/`, com as mesmas partes do passo 3. Criada pelo agente com `0700` (§8.13) e mantida diretamente em disco compartilhado ao término do ticket (sem empacotamento nem gravação de BLOB no banco).
3. **Arquivo de log de execução (CR-005, D5; CR-009):**
   * pasta: `log_dir/<ambiente>/<pasta do script>/AAAA/MM/DD/HH/MI/`, com a data e a hora de `started_at` (relógio do banco, devolvido pelo claim), a **pasta do ambiente** (CR-009, obrigatória: o nome do ambiente do ticket em minúsculo, sem acento, sem espaço e sem caractere especial, `log_paths.environment_dir`; ambiente vazio impede o spawn) e a **pasta do script** = forma segura do nome do script (`log_paths.script_dir`: sem acento, minúsculo, cada sequência fora de `[a-z0-9._-]` vira `_`, sem `.` ou `_` nas pontas; vazio vira `script_<id>`). Ex.: `log_dir/producao/carga_diaria/2026/10/16/14/05/`;
   * criada nível a nível com `0750` (cada pasta nova da cadeia `<ambiente>/<pasta do script>/AAAA/MM/DD/HH/MI` recebe `chmod 0750`, porque o `makedirs` só aplica o modo à pasta final e sempre sob a `umask` 077 do launcher; o mesmo vale para o log da aplicação, §13);
   * o arquivo é aberto **antes** do spawn como `ticket_<id>.log.parcial`, com `os.open(path, O_WRONLY | O_CREAT | O_EXCL | O_APPEND, 0o600)`;
   * logo depois do `Popen`, é renomeado (`os.rename`, atômico no mesmo diretório; o descritor continua válido) para **`ticket_<id>_<PID>.log`**, com o PID do processo do script. Ex.: `log_dir/producao/carga_diaria/2026/10/16/14/05/ticket_41_12345.log`;
   * se o spawn falhar (`SPAWN_ERROR`), o agente grava a causa no arquivo e o renomeia para `ticket_<id>_0.log`;
   * o arquivo pertence ao usuário do agente; o script recebe só o descritor, como stdout e stderr.
4. **Spawn** (`os_platform.start_process`, §8.0).

   **Releitura do cancelamento (CR-007, R-28):** logo depois da pré-validação (passo 1), antes de criar as pastas, o log e o ambiente do filho, o agente lê `cancel_requested` pela PK, sem lock. Se for `Y`, finaliza `CANCELLED`/`CANCEL_USER`/`-1` sem iniciar o script. Um cancelamento pedido depois dessa leitura é tratado pela varredura (§8.7), com o script já iniciado.

   **Marcador de spawn (CR-008, R-01):** depois das pastas, do log, do arquivo `sss_context.env` (`0600` em `work_dir/ticket_<id>/sss_context.env`, formato POSIX `chave='valor'` com `shlex.quote`, que não entra nos marcadores de estado) e do ambiente do filho, **imediatamente antes** do `Popen`, o agente grava `work_dir/ticket_<id>/.sss_spawn` (JSON com `ticket_id` e o instante monotônico e de parede; arquivo temporário + `rename`, `0600`). A partir daí, o ticket é "talvez iniciado" até o `.sss_proc` existir: nunca volta à fila. Se a gravação de `sss_context.env` ou de `.sss_spawn` falhar, o ticket é finalizado `SPAWN_ERROR` sem spawn.

   O spawn, igual em DEV e PROD, com a conta do agente (CR-032, D7):

   ```python
   p = subprocess.Popen(
       argv,
       stdin=subprocess.DEVNULL,
       stdout=log_fd,
       stderr=subprocess.STDOUT,
       shell=False,
       close_fds=True,
       start_new_session=True,
       cwd=ticket_work_dir,        # work_dir/ticket_<id>/exec
       env=clean_env,
       preexec_fn=_child_limits,   # somente os.umask(child_umask, padrão 0o027) e resource.setrlimit; permitido porque o daemon é single-threaded
   )
   os.close(log_fd)                # o filho mantém a própria cópia do descritor
   ```
   **Qualquer** exceção no spawn (não só `OSError`; por exemplo, `UnicodeEncodeError` num processo sem UTF-8) leva a `FAILED` com `SPAWN_ERROR` e `-4`, com a linha `[SSS]` no log (CR-007, R-17).

   **Exceção depois do `Popen` (CR-008, R-01):** se o `Popen` retornou e qualquer passo seguinte falhar antes do `register_pid` (`rename` do log, leitura da identidade, gravação do `.sss_proc`), o agente encerra o grupo de `p.pid` (`signal_group` SIGTERM e, na máquina de estados, SIGKILL; o processo continua no mapa local até ser coletado) e só então finaliza `SPAWN_ERROR`. Nesse caso, o prazo entre o SIGTERM e o SIGKILL é de 10 s (`executor.DEFAULT_GRACE_S`), e não o `kill_grace_s`. O script nunca fica vivo sem registro local.
5. **Instante de início:** renomear o log (passo 3), ler `os_platform.process_identity(pid)` (`starttime` no Linux; §8.0), gravar **`work_dir/ticket_<id>/.sss_proc`** (JSON com `ticket_id`, `pid`, `pgid` e `process_start`; arquivo temporário + `rename`, `0600`) **antes** do banco (CR-007, R-01) e então:
   ```sql
   UPDATE {owner}.{prefixo}tickets
      SET process_id = :pid, process_start = :process_start, script_path = :script_path,
          interpreter_used = :interpreter_used
    WHERE id = :ticket_id AND agent_id = :agent_id AND status = 'RUNNING'
   ```
   `script_path` é o caminho real executado (CR-023, D6) e `interpreter_used`, o interpretador executado (o digitado, o do `#!` ou o do cadastro, CR-027); os dois aparecem no detalhe do ticket. O digitado no disparo já está em `interpreter_path`, gravado pelo nó web na criação. Antes de iniciar o script, o agente escreve no log as linhas `[SSS]` das tentativas puladas (`interpretador informado nao encontrado...`, `#! ignorado...`, `python nao encontrado...; usando python3`), se houver, e `[SSS] interpretador usado: ...`.
   Se `rowcount = 0`, a posse foi perdida (por exemplo, `NODE_OFFLINE` durante o spawn): encerramento do grupo pela máquina de estados do executor (`request_stop`/`advance_stop`, sem esperar) e ERROR `OWNERSHIP_LOST`. Se o `UPDATE` falhar por erro de banco, o ticket fica "PID pendente" no mapa local e o `UPDATE` é refeito a cada ciclo rápido até `rowcount` 1 ou 0 (CR-008, R-08); enquanto isso, o processo é acompanhado normalmente (heartbeat, cancelamento, timeout, fencing). O registro do PID é rotina técnica e não grava `updated_*` (§10, CR-006).

### 8.5 Validação de interpretador e caminho (`path_guard.py`, CR-005, CR-011)

**Princípio (CR-011):** o ambiente controla o conteúdo e a versão dos scripts; o SSS agenda e executa. O agente confere só o essencial do arquivo, no servidor onde o script roda. Não há hash do conteúdo nem conferência do dono dos arquivos.

**Interpretador (CR-025, CR-026; somente POSIX)**

* **No cadastro**, só o nome: `python`, `python3`, `sh` ou `bash` (CK `ck_tbsss_scr_int`). Não há `[agent] interpreters`: o agente procura o nome no próprio `PATH` e pega tickets de qualquer interpretador (a fila escolhe só pelo ambiente).
* **No disparo**, todo script tem o campo opcional **Interpretador**, em branco por padrão. O operador pode digitar o caminho absoluto (`/opt/py311/bin/python3`) ou só o nome (`python3.13`). No nó web só o formato é conferido: caminho absoluto sem caractere de controle (até 500 caracteres; pode ter espaço), ou nome sem espaço com letras, números, `.`, `_`, `+` e `-` (até 100 caracteres) (`INTERPRETER_INVALID`, mostrado no campo). O digitado vai para o snapshot, para `tbsss_tickets.interpreter_path` e para a auditoria do disparo. A reexecução repete o valor; o agendamento roda sem digitado.
* **No agente, a ordem (CR-027):** o digitado no disparo, se existir no servidor; senão o `#!` da primeira linha do script, se o executável existir; senão o nome do cadastro (`python` e `python3` servem um ao outro). Montagem do `argv` no §6.4. Quem não existe é pulado, com uma linha `[SSS]` no log do ticket (`interpretador informado nao encontrado`, `#! ignorado`, `python nao encontrado; usando python3`). A conferência é mínima e não restringe: o escolhido precisa existir e ser executável; nenhum dos três: `PRECHECK_FAILED` com `INTERPRETER_NOT_FOUND`, e o log do ticket traz as linhas das tentativas antes da linha de recusa. Não há conferência de pasta do SSS para o interpretador (risco abaixo).
  * A conferência é feita com a conta do agente, a mesma que roda o script (CR-032, D7).
  * O nome sem `/` é procurado no `PATH` herdado pelo processo do agente: o do `crontab` que roda o `bin/sss-keepalive.sh` (curto, `/usr/bin:/bin`, salvo um `PATH=...` no topo do `crontab`; DEPLOYMENT §10.5) ou o do shell que rodou o `bin/sss-scheduler.sh`, que não o altera. O `env` de um `#!/usr/bin/env python3` procura no `PATH` fixo do filho (§8.6).
  * O caminho é executado como foi escrito ou encontrado, sem resolver links (virtualenv funciona).
* **Registro:** o digitado fica no snapshot, em `tbsss_tickets.interpreter_path` e na auditoria do disparo e da reexecução ("interpretador informado: …"); o agente grava o executável usado em `tbsss_tickets.interpreter_used`, junto com o PID (sem auditoria), e na linha `[SSS] interpretador usado: …` do log; o detalhe do ticket mostra o cadastrado, o informado e o usado.
* **Riscos (aceitos pelo responsável pelo produto em 2026-10-26):**
  * **executável escolhido pelo operador:** quem pode disparar (`EXEC_SCRIPT`) escolhe qual programa roda o script, inclusive um que não seja interpretador, e o digitado vence o `#!` (CR-027);
  * **versão errada:** o script pode rodar numa versão diferente daquela para a qual foi feito e falhar no meio, ou terminar com resultado errado;
  * **`#!` sob controle de quem edita o script:** sem digitado, trocar a primeira linha do arquivo troca o interpretador sem passar pelo cadastro;
  * **troca silenciosa de versão no cadastro (CR-027):** cadastro `python` num servidor só com `python3` (ou o contrário) roda com o outro, registrado no log; um script feito para o Python 2 pode falhar no 3;
  * **interpretador numa pasta gravável pelos scripts (CR-026f, aceito em 2026-10-26):** o agente não recusa um `#!` ou um digitado que aponte para `output_dir` ou outra pasta do SSS (antes do CR-026, o interpretador configurado era recusado ali, `INTERPRETER_UNSAFE`); um script poderia trocar esse executável para a execução seguinte;
  * **servidor sem o interpretador (CR-026):** o agente não filtra mais pelo interpretador; um ticket de `bash` num servidor sem `bash` termina em `PRECHECK_FAILED` em vez de esperar outro agente;
  * **mitigações que ficam:** o digitado gravado no snapshot, no ticket e na auditoria do disparo, e o usado no ticket e no log; a conferência mínima (existe e é executável); o Python isolado (`-I` ou `-E -s`); a execução com a conta do agente, nunca como root (§8.0); o perfil decide quem tem `EXEC_SCRIPT`.

**Caminho livre (CR-005, D2; CR-023): o script pode ficar em qualquer lugar do servidor, fora das pastas do sistema, do SSS e da aplicação**

* O cadastro grava em `path_file` o caminho do arquivo, de uma de duas formas:
  * **absoluto** (ex.: `/opt/automacoes/scripts/faturamento/carga_faturas.py`): o mesmo caminho vale para todos os agentes que atendem o script;
  * **relativo à pasta base do agente** (CR-023, ex.: `faturamento/carga_faturas.py`): cada agente junta o relativo à sua pasta base (`[storage] script_base_dir`, §12) e confere o caminho juntado como um absoluto. A pasta base pode ser diferente em cada servidor. O caminho real pode ficar fora da pasta base (link simbólico); as pastas proibidas continuam valendo.
* **Pasta base (CR-023):** `[storage] script_base_dir` (CR-040, D-C6a; antes `[agent] script_base_dir`, hoje recusada com código 11), no `common.ini` ou sobrescrita no `config.ini` do agente. Ausente ou vazia, vale `scripts_ambiente/` da raiz (CR-028): todo agente tem pasta base, e o `NO_BASE_DIR` do `path_guard` fica só como defesa. A subida registra a pasta base no log (INFO) e, se ela não existir, a cria com `0755` (CR-032, D12; linha `pasta criada: script_base_dir`); só avisa (WARNING) se não conseguir criá-la, e aí os tickets com caminho relativo terminam em `NOT_FOUND`. Cada agente publica a sua pasta base no registro (`tbsss_agents.script_base_dir`, painel de agentes). **Regra de configuração:** todo agente de um ambiente que tem script com caminho relativo precisa da pasta base, porque o ticket vai para qualquer agente que atende o ambiente; não há desvio na fila.
* **Caminho real executado (CR-023):** o agente grava em `tbsss_tickets.script_path`, junto com o PID (§8.4, passo 5), o caminho real que executou; o detalhe do ticket o mostra ao lado do cadastrado.
* **Link simbólico (CR-011):** o `path_file` pode ser link, ou ter link em qualquer pasta do caminho. O agente resolve o caminho real (`os.path.realpath`) e **executa o arquivo real**; o script recebe os dois (`SSS_SCRIPT_FILE` e `SSS_SCRIPT_LINK`, §8.6). A pasta onde o link está não é conferida: quem puder gravar nela pode trocar o destino, risco aceito no §14.
* **Formato** (`validate_registration`; parte dele também nas CKs, abaixo):
  * absoluto (começa com `/`) ou relativo (não começa com `/`), e normalizado (`os.path.normpath(p) == p`): sem `//`, sem `./`, sem `/./` e sem barra no fim; o relativo também não pode ser só `.`;
  * sem `..` em nenhum ponto, sem `\` e sem caractere de controle;
  * até 500 caracteres.
* **Pastas proibidas**, no caminho cadastrado e no real: dentro de `/bin`, `/sbin`, `/usr`, `/lib`, `/lib32`, `/lib64`, `/libx32`, `/etc`, `/boot`, `/proc`, `/sys`, `/dev` ou `/root` é `SYSTEM_DIR`; dentro de `log_dir`, `work_dir` ou `output_dir` é `SSS_DIR` (os scripts gravam nelas, e um script guardado ali poderia ser trocado por outro script); dentro da pasta da aplicação (a raiz, cujo código a atualização troca, DEPLOYMENT §18) é `APP_DIR` (CR-023), salvo a subpasta `scripts_ambiente/` (CR-028, preservada pela atualização) e a subpasta `dev/` onde ela existe (o repositório; o pacote não a leva, CR-032 D11). No cadastro, o caminho relativo não é conferido aqui: a conferência é no agente, depois de juntar a pasta base.
* **O arquivo real** (`os_platform.validate_script_path`):
  * existe (`NOT_FOUND`; um ciclo de links também dá `NOT_FOUND`);
  * as pastas do caminho deixam o agente passar (`EACCES` é `NO_ACCESS`, diferente de `NOT_FOUND`);
  * é arquivo regular (`NOT_A_FILE`);
  * tem permissão mínima de leitura pelo agente (`os.access(real, os.R_OK)`; senão `NO_ACCESS`). Permissões adicionais (escrita de grupo/outros) e as pastas do caminho não impedem a execução.
* **Códigos de recusa:** `PATH_NOT_NORMALIZED`, `HAS_DOTS`, `INVALID_SEPARATOR`, `INVALID_CHARACTER`, `SYSTEM_DIR`, `SSS_DIR`, `APP_DIR`, `NO_BASE_DIR`, `NOT_FOUND`, `NO_ACCESS`, `NOT_A_FILE`, `INTERPRETER_NOT_ALLOWED` e, no interpretador (CR-025, CR-026), `INTERPRETER_INVALID` (formato do digitado) e `INTERPRETER_NOT_FOUND` (nem o `#!`, nem o digitado, nem o do cadastro existem no servidor). `GROUP_OTHER_WRITABLE` (legado), `INTERPRETER_UNSAFE` e `NO_SHEBANG` só vêm de agente anterior. `RELATIVE_PATH` só vem de agente anterior ao CR-023, que não aceita caminho relativo (DEPLOYMENT §18). A mensagem de erro nunca inclui o caminho.
* **Onde cada coisa é conferida (CR-011, S1):**
  * **no nó web** (cadastro, prévia e disparo): só o formato, o interpretador da allowlist e, no caminho absoluto, as pastas do sistema e a da aplicação (o relativo só tem o formato conferido, porque a pasta base é de cada agente). O web pode nem ter o arquivo, e não emite aviso de arquivo ausente;
  * **no agente**, a cada execução (§8.4, passo 1): tudo acima, inclusive o arquivo real. Falha: `PRECHECK_FAILED` com o código na linha `[SSS]` do log.
* **CKs de banco** (defesa adicional):
  * `ck_tbsss_scr_int` restringe `interpreter` à allowlist lógica;
  * `ck_tbsss_scr_path` exige `path_file` sem `..`, `//` nem `\` (desde o CR-023, absoluto ou relativo).
* **Cadastro na UI** (`admin_scripts`, F4.5):
  * o formato e as pastas do sistema são conferidos ao salvar e ao reativar, com os códigos traduzidos para português; o estado do arquivo no nó web não impede salvar, editar, desativar nem reativar;
  * `path_file` é um campo de texto com o caminho absoluto ou relativo à pasta base de cada agente (CR-023); a ajuda dá os dois exemplos (`/opt/automacoes/scripts/carga.py` e `faturamento/carga.py`), diz que o relativo é resolvido por cada agente no seu servidor e informa que o arquivo é conferido pelo agente, no servidor onde o script roda, e que pode ser link simbólico; o caminho dentro da pasta da aplicação é recusado (`APP_DIR`), salvo `scripts_ambiente/`, aceita em qualquer instalação, e `dev/`, onde a pasta existe;
  * `interpreter` é um select fixo dos quatro nomes (`python3`, `python`, `bash`, `sh`; CR-026), com a ajuda dizendo que na execução vale primeiro o informado no disparo, depois o `#!` e por último o cadastrado (`python` e `python3` servem um ao outro; CR-027); o servidor exige o valor exato, mesmo que o HTML tenha sido adulterado;
  * **caminho visível a todos (D8):** o caminho cadastrado (completo ou relativo, CR-023) aparece no cadastro, na prévia do argv, no disparo e no detalhe do ticket, junto do caminho executado, para todos que veem o script ou o ticket (a R-f foi revogada);
  * **nome reservado (D7):** o nome cuja pasta de log (§8.4, passo 3) seria `app` é recusado: "Este nome é reservado pelo sistema. Escolha outro.";
  * o `name` do script é texto livre de 1 a 60 caracteres (sem caracteres de controle), único e editável, porque o snapshot guarda o nome da época e tickets e agendamentos referenciam o `script_id`. Renomear um script muda a pasta dos **próximos** logs de execução; os antigos ficam onde estão;
  * `script_group` (Grupo), `category` (Categoria) e `stage` (Etapa) são obrigatórios na inclusão e na edição (`1..50` caracteres após `strip()`, sem caracteres de controle nem truncamento silencioso), alimentando os 3 níveis da árvore em `tickets/catalog`;
  * **ordem de exibição (`sort_order`, CR-041):** campo numérico "Ordem de exibição", de 0 a 99999; em branco vale o padrão 100 ("Informe um número de 0 a 99999, ou deixe em branco para o padrão (100)." fora da faixa). A ajuda sugere passos de 10 (10, 20, 30) para encaixar outro script depois. Vale em Rodar um script e no disparo (§5.8). A lista do cadastro continua por nome e só mostra a coluna "Ordem" (decisão D-S3). Entra na `version` do formulário e na auditoria como os demais campos;
  * **código do script (`id`) e diretório exclusivo de entrada (`<input_base_dir>/script_<id>/`):** a lista exibe a coluna `Código` (`id` numérico em fonte monoespaçada) antes de `Nome`; o formulário exibe o selo `#<id>` no título e o bloco somente leitura com `id`, `script_<id>` e `<input_base_dir>/script_<id>` na edição (na inclusão, informa que serão gerados automaticamente ao salvar; para scripts ativos, exibe o atalho **"Entradas do script"** para quem tem `SCRIPT_INPUT_ACCESS`). Ao incluir ou editar um script, após o `COMMIT` bem-sucedido no banco, o serviço garante de forma idempotente `<input_base_dir>/script_<id>/` (`0750`) via `sss.platform.input_area` (`realpath`/`commonpath`, recusando symlinks no alvo e pastas restritas do SO/SSS), **sem** gravar em `tbsss_upload_dirs`. Falha na criação em disco registra log com stack trace e devolve aviso amigável na tela, preservando o cadastro salvo;
  * a unicidade do `name` **diferencia maiúsculas de minúsculas**, como a UK `uk_tbsss_scr_name` no Oracle: `Carga` e `carga` são nomes distintos (e dividem a pasta de log `carga`, o que é aceito, porque o arquivo leva o número do ticket). O FAKE segue a mesma regra;
  * depois de salvar com sucesso, a tela **volta ao formulário do script**, e não à lista, para mostrar os atalhos de homologação e de vínculo de parâmetros. É uma exceção documentada ao `ADMIN_CRUD_PATTERN.md`.

### 8.6 Ambiente do processo filho e contexto em arquivo (`env_builder.py`)

**Modelo em dois canais (Corte Limpo `sss_context.env` + CR-015a):** as variáveis `SSS_*` usam nomes em inglês; nomes antigos em português (`SSS_AMBIENTE`, `SSS_SAIDA_DIR`…) nunca são definidos. Para manter o `os.environ` do filho mínimo, o agente separa **metadados e diretórios não sensíveis** (gravados no arquivo `sss_context.env`, referenciado por `SSS_CONTEXT_FILE`) de **segredos e variáveis essenciais de SO** (mantidos apenas em memória no `os.environ` do filho).

#### 1. Variáveis no `os.environ` do processo filho (`child_env`)

| Variável | Valor |
|---|---|
| `PATH` | `/usr/bin:/bin`, `/usr/local/bin` (se existir), `$ORACLE_HOME/bin` (se existir), `extra_path` (tela Configurações, CR-040) e, no fim, a pasta do Python que roda o agente (`env_builder.child_path`; o pré-check em `scheduler_loop` usa a mesma composição somada ao `PATH` do daemon) |
| `HOME` | diretório de trabalho descartável do script (`work_dir/ticket_<id>/exec/`, §8.4, passo 2) |
| `TMPDIR` | `tmp/` dentro de `HOME` |
| `LANG`, `LC_ALL` | `child_locale` (`C.UTF-8`, fixo); num servidor sem ele, o substituto escolhido na subida (§8.12, passo 2) |
| `TZ` | herdado do daemon (definido pelo launcher) |
| `PYTHONDONTWRITEBYTECODE` | `1` (evita gravar `.pyc` no disco; com `python_isolated = true` na tela Configurações, `-I` e `-E` ignoram variáveis `PYTHON*`) |
| `PYTHONIOENCODING` | `utf-8` (mesma observação) |
| `env_passthrough` | copiadas do ambiente do daemon (por exemplo, `ORACLE_HOME`, `TNS_ADMIN`, `NLS_LANG`, `LD_LIBRARY_PATH`, `PYTHONPATH`) |
| `SSS_CONTEXT_FILE` | caminho absoluto do arquivo `work_dir/ticket_<id>/sss_context.env` (`0600`) |
| `SSS_ENVIRONMENT_CONNECTION` e `PADRAO_VALOR_RUN_CONEXAO_BD` | o mesmo valor `user/password@dsn`, com credencial completa de `tbsss_environments` (banco vence) ou, se o par do banco estiver nulo, de `secrets.cfg [environment:<NOME>]`; a senha de banco é decifrada pelo agente e mantida **exclusivamente em memória** no `child_env` (nunca em `sss_context.env`). Omitidas se não houver DSN ou credencial efetiva. Mascaradas em todo log |
| `SSS_PARAM_<CODE_UPPER>` | valor de cada parâmetro do ticket marcado com `sensitive = 'Y'` (ex.: código `token_api` → `SSS_PARAM_TOKEN_API`), injetado **exclusivamente em memória** no `child_env` (nunca em `argv` nem em `sss_context.env`). Parâmetro opcional sem resposta (`None`/vazio) é omitido; `CHECKBOX` é `'1'` ou `'0'`. Mascarado em todo log |

#### 2. Metadados e diretórios no arquivo `sss_context.env` (`0600`)

Gravado atomicamente pelo executor em `work_dir/ticket_<id>/sss_context.env` (`0600`) antes do `.sss_spawn` e preservado junto com `work_dir/ticket_<id>/` até o expurgo por retenção (`work_dir_retention_days`, tela Configurações, CR-040; padrão 365 dias, §8.14). Cada linha presente usa o formato POSIX `CHAVE='valor'` gerado via `shlex.quote(str(valor))` (rejeitando `\n`, `\r` e `\x00` no formatador; chaves sem valor são omitidas):

| Variável no `sss_context.env` | Valor |
|---|---|
| `SSS_TICKET_ID`, `SSS_PARENT_TICKET_ID` | id da execução e, na reexecução, o do ticket original (CR-010) |
| `SSS_EXECUTION_TYPE` | `MANUAL` ou `AGENDADA` (ticket com `schedule_id`; CR-010) |
| `SSS_RECURRENCE`, `SSS_SCHEDULE_ID`, `SSS_SCHEDULE_NAME` | só na execução agendada: `ONCE`, `DAILY`, `WEEKLY`, `MONTHLY` ou `CRON`, o id e o nome da regra (CR-010) |
| `SSS_REQUESTED_BY` | login solicitante do ticket (`ticket["requested_by"]`) |
| `SSS_STARTED_AT`, `SSS_SCHEDULED_AT` | `started_at` (relógio do banco, devolvido pelo claim) e `scheduled_at`, no formato `AAAA-MM-DD HH:MI:SS` (CR-010) |
| `SSS_PRIORITY`, `SSS_TIMEOUT_SECONDS` | prioridade do ticket e prazo efetivo (`timeout_s` do script ou `script_timeout_s`) (CR-010) |
| `SSS_ENVIRONMENT`, `SSS_ENVIRONMENT_DESCRIPTION` | nome e descrição do ambiente do ticket |
| `SSS_ENVIRONMENT_DSN`, `SSS_ENVIRONMENT_USER` | DSN de `tbsss_environments.connection` (sem credencial) e o usuário do par completo em `tbsss_environments`, ou do fallback legado `secrets.cfg [environment:<NOME>]` (CR-010) |
| `SSS_SCRIPT_ID`, `SSS_SCRIPT_NAME`, `SSS_INTERPRETER` | do snapshot (o nome da época da criação do ticket, §6.5) (CR-010). `SSS_INTERPRETER` é o nome do cadastro (`python3`, `bash`...; desde o CR-026, em minúsculas) |
| `SSS_SCRIPT_FILE`, `SSS_SCRIPT_DIR` | `script_real` (o arquivo real, que é o executado) e `os.path.dirname(script_real)` |
| `SSS_SCRIPT_LINK` | o `path_file` cadastrado, já junto da pasta base quando é relativo (CR-023), só quando ele difere do real (há link simbólico no caminho; CR-011) |
| `SSS_OUTPUT_DIR` | pasta de saída do ticket em disco compartilhado (§8.13, Fase 3), mantida após o fim do ticket até a retenção `output_retention_days` (tela Configurações, padrão 730 dias); sempre presente no agente, sob `[storage] output_base_dir` (D-C6a, CR-040) |
| `SSS_SCRIPT_INPUT_DIR` | pasta de entrada exclusiva do script (`<input_base_dir>/script_<id>`, `[storage] input_base_dir`, padrão `var/inputs`), garantida de forma idempotente (`0750`) pelo agente antes do spawn via `input_area.ensure_script_input_dir` e gerenciada pela tela **Entradas de Scripts** (§5.10.1). Se houver falha de disco ou destino inválido, o agente registra `WARNING` e uma linha `[SSS]` no log do ticket, omitindo apenas `SSS_SCRIPT_INPUT_DIR` sem derrubar a execução. O nome legado `SSS_INPUT_DIR` permanece removido |
| `SSS_WORK_DIR` | pasta persistente de trabalho do ticket (`var/<agente>/works/ticket_<id>`, Fase 2), mantida após o fim do ticket até `work_dir_retention_days` (padrão 365 dias). Contém `sss_context.env` (`0600`) e `exec/` (`HOME`/`cwd`) |
| `SSS_UPLOAD_DIRS_FILE` | caminho absoluto do arquivo dedicado de diretórios de Upload do agente (`var/<agente>/upload_dirs.env`, `0600`), sincronizado no laço do agente (§8.15) contendo `SSS_UPLOAD_DIRS` e `SSS_UPLOAD_<CODE>_DIR` |
| `SSS_LOG_DIR`, `SSS_LOG_FILE` | pasta do log da execução (§8.4, passo 3) e o nome do arquivo no início (`ticket_<id>.log.parcial`, renomeado para `ticket_<id>_<PID>.log` logo depois do spawn). Informativas: a saída do script já é o log (CR-010) |
| `SSS_AGENT_ID`, `SSS_AGENT_HOST`, `SSS_PLATFORM`, `SSS_VERSION` | agente que executa, hostname, `LINUX` ou `UNIX` e versão do SSS (CR-010) |

* **Leitura pelos scripts (Opção A — formato declarativo estrito `CHAVE='valor'`):**
  * Em **Shell POSIX (`sh`/`bash`)**:
    `if [ -n "${SSS_CONTEXT_FILE:-}" ] && [ -f "$SSS_CONTEXT_FILE" ]; then set -a; . "$SSS_CONTEXT_FILE"; if [ -n "${SSS_UPLOAD_DIRS_FILE:-}" ] && [ -f "$SSS_UPLOAD_DIRS_FILE" ]; then . "$SSS_UPLOAD_DIRS_FILE"; . "$SSS_CONTEXT_FILE"; fi; set +a; fi`
  * Em **Python 3.6+**: `load_sss_context()` de `scripts_ambiente/utilitarios/sss_context.py` (ou o snippet autossuficiente com `os` + `shlex`, recomendado para `python_isolated = true` / `-I`) carrega automaticamente `SSS_UPLOAD_DIRS_FILE` quando presente e reaplica `SSS_CONTEXT_FILE` por cima, preservando a precedência das variáveis do ticket.
* **Bloqueadas** mesmo se listadas em `env_passthrough` (a validação do catálogo recusa o valor na tela Configurações, e um valor gravado por fora recusa a subida ou, na releitura, mantém o último válido; CR-040):
  * `LD_PRELOAD`, `LD_AUDIT` e qualquer `LD_*` exceto `LD_LIBRARY_PATH`; `BASH_FUNC_*`; `GCONV_PATH`, `LOCPATH`, `NLSPATH`, `HOSTALIASES`, `GLIBC_TUNABLES`, `MALLOC_*`;
  * `PYTHONHOME`, `PYTHONSTARTUP`, `PYTHONINSPECT`, `PERL5LIB`, `PERL5OPT` (`PYTHONPATH` é permitido via `env_passthrough`);
  * `BASH_ENV`, `ENV`, `SHELLOPTS`, `BASHOPTS`, `IFS`, `PS4`, `PROMPT_COMMAND`, `CDPATH`, `GLOBIGNORE`.
* **Separação dos dados:** o prefixo `SSS_` é reservado ao SSS. Variável sem valor é omitida (tanto no `sss_context.env` quanto em `SSS_PARAM_*` no `child_env`). Parâmetros **não sensíveis** (`sensitive = 'N'`) chegam exclusivamente via `argv` (§6.4); parâmetros **sensíveis** (`sensitive = 'Y'`) e credenciais chegam exclusivamente via `os.environ` (`child_env`), nunca em `argv` nem em `sss_context.env`.
* **Redirecionamento local opcional:** a chave `connection_map` do agente (tela Configurações, CR-040; antes, a seção `[connection_map]` do `config.ini`) troca somente o `host:porta` inicial do DSN de ambiente ao montar as duas variáveis de conexão em memória. A correspondência é textual e exata, respeitando maiúsculas e minúsculas, e acontece uma única vez. Sem correspondência, sem porta explícita ou com alias TNS, o DSN não muda. `SSS_ENVIRONMENT_DSN` no arquivo de contexto continua com o DSN cadastrado; a conexão efetiva e a senha são registradas no mascarador, nunca no arquivo de contexto ou nos logs.
* **Chaves fixas** também são recusadas no `env_passthrough`, porque o agente as define (CR-007, R-32): `PATH`, `HOME`, `TMPDIR`, `LANG`, `LC_*`, `TZ`, `SSS_*`, `PADRAO_VALOR_RUN_CONEXAO_BD` e `PYTHON*` (exceto `PYTHONPATH`).
* **`PATH` e `umask` do filho:** o `PATH` inclui `/usr/bin:/bin`, `/usr/local/bin` (se existir), `$ORACLE_HOME/bin` (se existir — liberando `sqlplus`/`sqlldr`), `extra_path` (tela Configurações, CR-040) e a pasta do Python do agente. O `umask` do filho segue `child_umask` (tela Configurações, CR-040; padrão `0027` → arquivos `0640`, pastas `0750`), mantendo `sss_context.env` em `0600`.
* **Isolamento (CR-032, D7):** o script roda com a conta do agente e recebe só o `child_env` e o `sss_context.env` (`0600`) montados aqui. O `/proc/<pid>/environ` de um script fica legível pela mesma conta (o agente e os outros scripts, de qualquer ambiente) e pelo root, aceito no §14.

### 8.7 Varredura própria, heartbeat, timeout e finalização

Varredura combinada (a cada `cancel_poll_interval_s`, usa `ix_tbsss_tck_run`):

```sql
SELECT id, cancel_requested
  FROM {owner}.{prefixo}tickets
 WHERE (CASE WHEN status = 'RUNNING' THEN agent_id END) = :agent_id
```

* Um ticket que está no mapa local mas **ausente** do resultado foi finalizado por outro nó. O agente encerra o grupo (§8.9, sem bloquear), registra ERROR `OWNERSHIP_LOST` e não grava status.
* **Ticket no resultado e fora do mapa local (CR-007, R-03; CR-008, R-01 e R-02):**
  * com `.sss_proc` presente, segue o tratamento do startup check (§8.12, passo 9);
  * com `.sss_spawn` e sem `.sss_proc` ("talvez iniciado"): **nunca** volta à fila; o agente chama `os_platform.stop_ticket` (§8.0: procura o diretório de trabalho do ticket em `/proc/<pid>/cwd`; espera até `kill_grace_s`, exceção do §8.1) e finaliza `ORPHAN_PROCESS` (ERROR `TALVEZ_INICIADO`); sem meio de identificar os processos (`UNSUPPORTED`), registra WARN e finaliza do mesmo jeito;
  * em todo caso com a pasta local `work_dir/ticket_<id>/`, com ou sem marcadores, o ticket é finalizado pelo `.sss_result`, se existir, ou com `ORPHAN_PROCESS`;
  * **sem** a pasta local e com `process_id` nulo, o script nunca foi iniciado: o ticket é **devolvido à fila** (§5.1, WARN `DEVOLVIDO`), ou finalizado `CANCELLED`/`CANCEL_USER` se `cancel_requested = 'Y'` (R-02);
  * sem a pasta local e com PID, é finalizado `ORPHAN_PROCESS` (ERROR).

  Isso cobre o `COMMIT` do claim com desfecho desconhecido e qualquer perda do mapa local.
* **Pendências locais com retentativa (CR-008, R-08):** além da finalização pendente, o mapa local tem dois estados de pendência, refeitos a cada `cancel_poll_interval_s` até o banco responder:
  * **devolução pendente:** a devolução (ou o cancelamento do R-02) falhou por erro de banco; o ticket continua no heartbeat, sem processo, e entra no fencing normalmente; `rowcount = 0` na nova tentativa encerra a pendência com WARN;
  * **PID pendente:** o `register_pid` (§8.4, passo 5) falhou por erro de banco; o processo é acompanhado normalmente e o `UPDATE` é refeito até `rowcount` 1 (concluído) ou 0 (`OWNERSHIP_LOST`, grupo encerrado).

  Nenhuma pendência dura para sempre: se o banco não voltar, o fencing (§8.9) encerra os processos, e o detector de outro nó marca os tickets `NODE_OFFLINE`.
* **Heartbeat** (a cada `heartbeat_interval_s`):
  * `executemany` de `UPDATE ... SET heartbeat_at = SYSDATE WHERE id = :id AND agent_id = :agent_id AND status = 'RUNNING'`, com `arraydmlrowcounts=True`, incluindo os tickets em finalização pendente;
  * linha com contagem 0 é tratada como `OWNERSHIP_LOST`;
  * **instante de referência (CR-008, R-09):** o agente captura `time.monotonic()` **antes** do primeiro `UPDATE` da transação; no `COMMIT` bem-sucedido, `last_hb_ok` recebe esse instante (e não o do fim da transação). Assim, uma transação lenta, com várias chamadas, não estende o prazo do fence além do que outro nó vê em `heartbeat_at`;
  * na mesma transação, atualiza `tbsss_agents.heartbeat_at` com `WHERE code = :agent_id AND hostname = :hostname AND daemon_pid = :pid AND status = 'ACTIVE'` e lê `SYSDATE` (trava de salto de relógio, §8.8). `rowcount = 0` é `REGISTRO_PERDIDO`: outro processo assumiu o registro deste `agent_id` (§8.12). O agente registra CRITICAL, faz o encerramento `TERMINATE` e sai com código diferente de zero (CR-007, R-11);
  * **roda sempre**, mesmo sem tickets: o `executemany` vazio é pulado, o `UPDATE` do agente não (R-28);
  * o heartbeat é rotina técnica: não grava `updated_*` no ticket nem no agente (§10, CR-006).
* **Timeout:** `timeout = tbsss_scripts.timeout_s` ou, se nulo, `script_timeout_s`. Ao expirar, o agente inicia o encerramento escalonado do grupo (máquina de estados, §8.9) e, quando ele termina, finaliza com `FAILED`, `TIMEOUT` e `-3`.
* **Finalização** (processo terminado, detectado por `Popen.poll()`, ou encerramento concluído por timeout, cancelamento ou `SHUTDOWN`):
  1. **encerrar o grupo** do ticket (CR-007, R-02): mesmo que o processo principal tenha saído sozinho, o agente sinaliza o grupo (SIGTERM, prazo, SIGKILL). Havendo processos remanescentes, WARN `NETOS_ENCERRADOS`. `ESRCH` (grupo vazio) é o caso normal;
  2. fechar o descritor local do arquivo de log (o arquivo integral permanece em `<log_base_dir>/<ambiente>/<script>/AAAA/MM/DD/HH/MI/ticket_<id>_<PID>.log`);
  3. gravar `.sss_result` (`status`, `status_reason`, `return_code`) no `work_dir/ticket_<id>/` (R-01);
  4. `UPDATE ... SET status, status_reason, return_code, finished_at = SYSDATE, updated_at = SYSDATE, updated_by = :actor WHERE id = :id AND agent_id = :agent_id AND status = 'RUNNING'`, com `:actor = 'SYSTEM:<agent_id>'`. Toda finalização de ticket pelo agente (timeout, `SHUTDOWN`, `ORPHAN_PROCESS`, `SPAWN_ERROR`, `PRECHECK_FAILED`) grava `updated_*` do mesmo jeito (§10, CR-006);
  5. `COMMIT`. Com erro de banco no passo 4 ou 5, o ticket fica em **finalização pendente** (R-03): continua no heartbeat, e o `UPDATE` é tentado de novo a cada `cancel_poll_interval_s` até `rowcount = 1` (concluído) ou `0` (`OWNERSHIP_LOST`; o resultado local fica só no log). `finished_at` é o `SYSDATE` do `UPDATE` bem-sucedido, e pode ficar depois do fim real do script quando a finalização ficou pendente (o fim real fica no log do agente: o primeiro WARNING `finalizacao pendente` do ticket; sem pendência, a linha `ticket finalizado`);
  6. **pasta de saída (`SSS_OUTPUT_DIR`, Fase 3):** os arquivos deixados pelo script permanecem diretamente em disco compartilhado (§8.13); se a pasta `ticket_<id>/` ficou vazia (nenhum arquivo nem subpasta gravada), o agente remove apenas o diretório vazio via `executor.cleanup_empty_output_dir` e eventuais pastas pai de data vazias;
  7. **preservação de `work_dir/ticket_<id>/` (Fase 2):** `work_dir/ticket_<id>/`, `exec/` e `sss_context.env` permanecem preservados em disco após a conclusão até o expurgo periódico por retenção (`work_dir_retention_days`, tela Configurações, CR-040, §8.14); eventuais resíduos em `OWNERSHIP_LOST` ou queda são reconciliados pelo startup check.

### 8.8 Detecção de nó offline (qualquer agente, a cada `orchestrator_interval_s`)

Em duas etapas (CR-007, R-12), para não esperar por linhas travadas (por exemplo, por uma sessão morta de outro agente):

```sql
SELECT id FROM {owner}.{prefixo}tickets
 WHERE (CASE WHEN status = 'RUNNING' THEN agent_id END) IS NOT NULL
   AND (CASE WHEN status = 'RUNNING' THEN agent_id END) <> :agent_id
   AND heartbeat_at < SYSDATE - :node_offline_timeout_s * INTERVAL '1' SECOND
   FOR UPDATE SKIP LOCKED
```

```sql
UPDATE {owner}.{prefixo}tickets
   SET status = 'FAILED', status_reason = 'NODE_OFFLINE',
       return_code = -2, finished_at = SYSDATE,
       updated_at = SYSDATE, updated_by = :actor
 WHERE id = :id AND status = 'RUNNING'
```

* O `UPDATE` roda com `executemany` sobre os ids travados, na mesma transação. `:actor` é `SYSTEM:<agent_id>` do agente que detectou (§10, CR-006). Os ids marcados vão para o log em INFO.
* Linhas travadas por outra sessão ficam para o ciclo seguinte (`SKIP LOCKED`), sem bloquear o laço.
* O detector **nunca** marca os próprios tickets (`<> :agent_id`); os dele são tratados pela varredura própria e pelo fencing.
* **Só detecta quem está saudável:** o §8.8 só roda se o último heartbeat confirmado do próprio detector tiver menos de `fence_timeout_s / 2` e se não houver suspensão por salto de relógio.
* **Trava conferida na própria transação (CR-008, R-10):** antes do `SELECT ... FOR UPDATE SKIP LOCKED`, a mesma transação lê `SYSDATE` e compara o avanço dele com o do relógio monotônico desde o último `SYSDATE` lido (heartbeat ou detecção anterior). Se a diferença passar de 30 s, a detecção é pulada, a suspensão por `node_offline_timeout_s` começa ali mesmo (WARN `SALTO_RELOGIO`) e nenhum ticket é marcado. Assim, um salto entre dois heartbeats não chega ao detector.
* **Trava contra salto de relógio (CR-007, D3):** a cada heartbeat, o agente compara o avanço do `SYSDATE` (lido na transação do heartbeat) com o do relógio monotônico desde o heartbeat anterior. Se a diferença passar de 30 s, registra WARN `SALTO_RELOGIO` (com o tamanho do salto) e suspende o §8.8 por `node_offline_timeout_s`, tempo para todos os agentes renovarem o heartbeat sob o relógio novo. Sem a trava, um avanço do relógio do banco marcaria como offline todos os tickets do cluster.

O relógio de referência é sempre o `SYSDATE` do banco, nunca o relógio do nó.

**Implementação (F8.4c):** `Agent._node_offline` no ciclo do orquestrador, com `scheduler_queue.mark_node_offline`; a referência do salto de relógio é o par (`SYSDATE`, monotônico) do último `SYSDATE` lido, no heartbeat ou na própria transação da detecção (`CLOCK_JUMP_S = 30`).

### 8.9 Self-fencing (prevenção de split-brain)

* O agente registra o instante do último heartbeat **confirmado** (commit OK), medido no **início** da transação de heartbeat (§8.7, CR-008 R-09).
* `last_hb_ok` começa no passo 7 da inicialização (§8.12), antes do registro, e só avança com heartbeat confirmado (R-28).
* A condição é verificada a **cada iteração do laço** e depois de cada chamada ao banco (§8.1), não só no ciclo de heartbeat (CR-007, R-04).
* Se `now_monotonic - last_hb_ok > fence_timeout_s`, o agente:
  1. envia SIGTERM a **todos** os grupos que possui de uma vez e, depois de `kill_grace_s`, SIGKILL aos que restarem (máquina de estados, nunca grupo a grupo);
  2. suspende novos claims;
  3. registra CRITICAL `FENCED`.
* Quando o banco volta, para cada ticket que possuía:
  * **com `.sss_result`** (o script terminou e o resultado foi decidido antes ou durante a queda; CR-008, R-12), finaliza pelo resultado gravado (`status`, `status_reason`, `return_code`), como no startup check;
  * sem `.sss_result`, tenta `UPDATE ... SET status = 'FAILED', status_reason = 'FENCED', return_code = -2, ..., updated_at = SYSDATE, updated_by = :actor WHERE id = :id AND agent_id = :agent_id AND status = 'RUNNING'`, com `:actor = 'SYSTEM:<agent_id>'`.

  Nos dois casos, se o ticket já estiver `NODE_OFFLINE`, o `rowcount = 0` é esperado.
* **Invariantes** (`sss_config`), com `call_timeout_s = ceil(call_timeout_ms / 1000)`. **Desde o CR-032 (D3), `heartbeat_interval_s` (10), `fence_timeout_s` (90), `node_offline_timeout_s` (180) e `kill_grace_s` (5) são fixos no código:** I1 e I2 valem sempre, e I3 e I4 só limitam o `call_timeout_ms`, que a subida recusa acima de 40.000:
  * **I1:** `heartbeat_interval_s * 3 <= fence_timeout_s`;
  * **I2:** `fence_timeout_s * 2 <= node_offline_timeout_s`;
  * **I3 (CR-007):** `heartbeat_interval_s + 2 * call_timeout_s <= fence_timeout_s`, para que um heartbeat atrasado por uma chamada travada não provoque fencing falso;
  * **I4 (CR-007):** `fence_timeout_s + call_timeout_s + kill_grace_s + 2 <= node_offline_timeout_s`, para que o agente termine de matar os filhos **antes** de outro nó declará-lo offline, mesmo com uma chamada travada no momento do fence. A I4 vale para transações de heartbeat com várias chamadas porque `last_hb_ok` é medido no início da transação (CR-008, R-09): o `heartbeat_at` gravado é sempre posterior a esse instante.

  Com os valores de exemplo (heartbeat 10, fence 90, offline 180, `call_timeout_ms` 30.000, `kill_grace_s` 5): I3 = 70 ≤ 90 e I4 = 127 ≤ 180.
* **Mesmos tempos em todos os nós:** quem declara um agente offline é **outro** agente, com o `node_offline_timeout_s` dele (§8.8). Por isso, `fence_timeout_s` e `node_offline_timeout_s` devem ser **idênticos em todos os agentes**; senão a invariante deixa de valer entre nós. A conferência automática é o `critical_config` (§8.12, CR-007 R-23); além dela:
  * cada agente registra os dois valores em INFO na inicialização;
  * o pacote de implantação (F9.1) usa um único `config.ini` de referência para esses tempos;
  * o roteiro E2E (F9.2) confere que todos os agentes usam os mesmos valores.
* A medição usa `time.monotonic()`, imune a ajuste de relógio.
* **Implementação (F8.4c):** `Agent._check_fence` roda a cada iteração, depois de cada ciclo e entre as chamadas do claim e do desdobro. O encerramento pedido pelo fence finaliza `FAILED`/`FENCED`/`-2`; quem já tinha terminado ou estava sendo encerrado por outro motivo (timeout, cancelamento) fica com o resultado próprio, gravado no `.sss_result` (CR-008, R-12). Em modo cercado, os ciclos rápido e do orquestrador não usam o banco (claim, desdobro, varredura e `NODE_OFFLINE` suspensos); o heartbeat continua tentando e, ao ser confirmado, encerra o modo cercado (WARN `FENCED encerrado`), e as finalizações pendentes seguem pelo laço normal.

### 8.10 Logs de execução em disco compartilhado (`log_area.py`, Fase 4)

* **Gravação direta em disco no agente:**
  * Desde a Fase 4, o banco Oracle **não armazena nem trafega** logs de execução (as antigas colunas de log e controle foram removidas de `tbsss_tickets`). O agente direciona `stdout`/`stderr` do processo filho e mensagens de controle `[SSS]` diretamente para `<log_dir>/<ambiente>/<pasta_script>/AAAA/MM/DD/HH/MI/ticket_<id>_<PID>.log` (`0600`).
  * O arquivo permanece em disco compartilhado (`[storage] log_base_dir`, padrão `var/logs`, sobrescrevível por instância ou via `[logging] log_dir`) e passa por expurgo automático periódico conforme `log_retention_days` (tela Configurações, CR-040; padrão `730` dias, §8.14).
* **Limite de alerta local:**
  * `max_local_log_size_bytes` (padrão 50 MiB, CR-036 D1): ao passar dele, o agente anexa uma vez ao arquivo do ticket `[SSS] log local acima de <n> MB (alerta; o script continua)` (em KB com limite abaixo de 1 MB) e registra um `WARNING` no log do agente; **o script continua** até terminar. O disco fica protegido pelo `log_dir_min_free_mb`, que segura os tickets novos na fila (§8.2).
* **Leitura Web, mascaramento em tempo real e download (`ticket_service.py` + `log_area.py`):**
  * A camada Web localiza o arquivo correspondente em `<log_dir>/<ambiente>/<script>/AAAA/MM/DD/HH/MI/ticket_<id>_<PID>.log` usando primitivas POSIX seguras (`realpath` + `commonpath` + `O_NOFOLLOW`, contra *path traversal*).
  * Se `log_base_dir` estiver indisponível no servidor Web (montagem pendente), `read_log` devolve `{unavailable: true}` e a interface exibe aviso sem erro 500.
  * **Mascaramento em tempo real:** na leitura incremental (`logs/chunk`) e no download (`logs/download`), `masking.ticket_masker` usa os segredos conhecidos pelo web e as respostas `sensitive = 'Y'` do snapshot; também identifica conexões reconhecíveis no texto. O web não recebe a senha decifrada pelo agente, portanto não pode reconhecer uma senha desconhecida impressa isoladamente. A leitura preserva limites UTF-8 e retém a cauda incompleta de um ticket em execução.
  * **Máscara conservadora:** ao reconhecer uma possível conexão em uma linha, o mascarador oculta o restante da linha após o usuário, inclusive o endereço e texto posterior, para não expor o sufixo de senha contendo `@` ou espaços. O download de um ticket em execução pode omitir a cauda ainda incompleta.
  * **UI `VIEW_LOGS`:** polling a cada `log_poll_interval_s` enviando o offset em **bytes** a partir de `0`, lendo blocos de até 65.536 bytes (`has_more` indica se há mais bytes disponíveis além do bloco lido). O texto é exibido só por `textContent`.
  * A tela mantém no máximo cerca de 5 milhões de caracteres. Ao passar desse limite, descarta o início e mantém os últimos 4 milhões, com um aviso. O log completo e mascarado fica disponível no **download** em streaming (`StreamMasker`).
  * Em erro transitório, o polling continua com intervalo três vezes maior. Sessão expirada interrompe o polling e pede um novo login.
* **Lista de tickets:** ordenada por `created_at DESC`. A tela se atualiza sozinha conforme o seletor escolhido pelo usuário (ou a cada 10 s por padrão). A ordem da fila de execução (§5.3) é aplicada só pelo daemon.

### 8.11 Graceful shutdown do daemon

* SIGTERM/SIGINT e o arquivo `work_dir/sss-<agent_id>.stop` apenas acionam uma flag; o laço trata o restante.
* O daemon para de fazer desdobro e claim. O pedido de parada é conferido no **início de cada volta, antes de qualquer ciclo** (com a parada já pedida, o orquestrador daquela volta não faz claim nem desdobro), e de novo depois dos ciclos, para um sinal que chegou durante eles.

**Desde o CR-032 (D9), o modo é sempre `TERMINATE`, com `shutdown_grace_s` de 30 s, fixos no código** (`sss_config.FIXED`). O `DRAIN` continua implementado no laço, mas nenhum config o liga.

| `shutdown_mode` | Comportamento |
|---|---|
| `DRAIN` | Aguarda os filhos por até `shutdown_grace_s`, mantendo heartbeat, varredura, log pump e fence (CR-007, R-04), e então aplica `TERMINATE` aos restantes |
| `TERMINATE` (padrão) | Encerramento escalonado de todos os grupos de uma vez (§8.9). Finaliza com `FAILED`, `SHUTDOWN` e `-6` |

**Prazo do encerramento na parada:** a parada espera até `kill_grace_s + 5` s (10 s) pelo encerramento e pela finalização dos tickets. O ticket que não terminar nesse prazo fica `RUNNING` no banco e é resolvido pelo startup check da subida seguinte (§8.12, passo 9).

**Implementação (F8.4d):** no `DRAIN`, a parada só suspende claim e desdobro; o laço normal segue (heartbeat, varredura, log pump, fence e também a pasta de saída, CR-012) até não restar execução, encerramento nem saída em gravação, ou até `shutdown_grace_s`. No fim da drenagem, e no `TERMINATE` desde o início, o que restar é encerrado e finalizado `SHUTDOWN`, e a saída em andamento é abandonada (a pasta fica no disco; `WRITING` vira `FAILED` na subida seguinte). O `detail` do `AGENT_STOP` traz o modo (`Agente parado (DRAIN)`).

Em seguida, o daemon faz o flush dos logs, grava `tbsss_agents.status = 'STOPPED'` (com `updated_*` de `SYSTEM:<agent_id>`, §10, e o mesmo filtro de `hostname`/`daemon_pid` do heartbeat), audita `AGENT_STOP`, remove o arquivo `.stop` (se houver), fecha a conexão e o lock file, e sai com código 0.

### 8.12 Inicialização do daemon (fail-fast)

O daemon aborta com código diferente de zero e log CRITICAL ao falhar em qualquer passo:

* **Códigos de saída por passo (F8.3b):** 10 usuário (root), 11 configuração (inclusive codificação, `child_locale` e valor inválido em `tbsss_settings`, CR-040 C5), 12 segredos, 13 diretórios, 14 instância já em execução, 15 banco (driver, conexão, versão do esquema, falta da tabela `tbsss_settings` ou falha ao lê-la), 16 registro do agente (`agent_id` duplicado ou `critical_config` divergente), 17 ambientes (leitura do vínculo em `tbsss_agent_envs` ou credencial incompleta ou inválida no cadastro do ambiente), 18 startup check, 19 mais de uma thread antes do primeiro spawn. Já no laço, 20 é o `REGISTRO_PERDIDO` (§8.7: o registro do agente sumiu ou mudou de dono). Em qualquer falha, a trava de instância e a conexão são liberadas antes da saída.

1. **Usuário:** `os_platform.is_privileged_user()` precisa ser falso. É proibido rodar como root.
2. **Configuração:** carregar e validar o `config.ini` (tipos e faixas), o `owner` (regex do `AGENTS.md`) e o `agent_id`, que é o `[app] name`: na Fase 2, todo agente **deve começar obrigatoriamente com `agente`** (`^agente[a-z0-9_-]{0,24}$`, ex.: `agente0001`, `agente_fiscal`), e toda instância web com `web` (`^web[a-z0-9_-]{0,27}$`, ex.: `web0001`), sem ser `init_db`, `seed` nem `purge` (reservados para os atores do sistema, §4.4). Violação aborta o boot imediatamente (código 11).
   * **Papel pelo nome e chaves no banco (CR-040 C6, D-C4a e D-C3):** o prefixo do `[app] name` decide o papel (`agente*` agente, `web*` web). Recusam a subida (código 11) as chaves que foram para o banco (tabela "Chaves no banco" do §12.1) e a seção `[connection_map]`, no `config.ini` ou no `common.ini`, com a mensagem que aponta a tela Configurações; `[agent] output_dir` e `[agent] script_base_dir`, apontando o `[storage]`; qualquer outra chave da seção `[agent]` que não seja das ignoradas com aviso; e `[web]` no arquivo do agente. Os campos dessas chaves recebem o padrão do catálogo, até a leitura do banco (passo 6).
   * **Prefixo físico fixo por ambiente:** `tbsdev_` (DEV) ou `tbsprd_` (PROD), escolhido por `sss_config.table_prefix()` (`sss_config.install_env()`: `SSS_ENV`, senão `SSS_INSTALL_TYPE`, senão a pasta `<TIPO>`). Só `PROD` dá `tbsprd_`. Uma linha `[oracle] table_prefix` só gera aviso (§9.1).
   * **Invariantes (§8.9):** I1 e I2 valem pelos valores fixos no código; I3 e I4 limitam o `call_timeout_ms` a 40.000.
   * **Chaves ignoradas:** as retiradas, as de valor fixo no código, as derivadas do `[app] name` e as de recursos que saíram (purge, usuário de execução, interpretadores, limites da saída) só geram aviso (CR-032; lista no §12.1).
   **Aviso de configuração (CR-008):** um DSN descritor que passe da fórmula do §2.3 gera WARN `CONEXAO_ACIMA_DO_PRAZO` (R-17).
   **Codificação (CR-007, R-17):** `sys.getfilesystemencoding()` precisa ser UTF-8 (o launcher exporta `LANG`/`LC_ALL`, §12.2); `child_locale` precisa constar em `locale -a` (o `/usr/bin/locale` ou, sem ele, o `locale` do `PATH` do agente); o agente registra em INFO para onde apontam `python` e `python3` no `PATH` dele (`interpretadores no PATH do agente: python -> ... (2.6.6); python3 -> ... (3.8.5)`) e, se `python` for o Python 2, um WARNING para cadastrar scripts Python 3 como `python3` (só aviso); sem ele (ex.: CentOS 6, sem `C.UTF-8`), o agente usa o primeiro locale UTF-8 da lista, na ordem `C`, `en_US`, `pt_BR` e os demais em ordem alfabética, e registra um WARNING `child_locale C.UTF-8 nao consta em locale -a: os scripts usam <locale>` (2026-10-30, decisão 9 B). Sem nenhum UTF-8: CRITICAL.
3. **Segredos:** validar o `secrets.cfg` (§4.1).
4. **Diretórios:**
   * **pastas no plural (CR-032, D21):** antes de tudo, a pasta `work` derivada do nome vira `works` por `rename`, só quando a anterior existe e a nova não (na Fase 3, `output_base_dir` padrão fica em `var/outputs`, comum ao servidor);
   * `log_dir` e `work_dir` existem (a que falta é criada, CR-032, D12: `log_dir` com `0750`, `work_dir` com `0700`), são graváveis pelo agente e não ficam dentro das pastas do sistema (§8.5);
   * sem conferência de interpretador na subida (CR-026): ele é conferido a cada ticket (§8.5); uma linha `[agent] interpreters` antiga só gera aviso;
   * com `output_dir` (CR-012): a pasta existe (ou é criada com `0755`, CR-032 D12), é gravável pelo agente e fica fora das pastas do sistema; as pastas de cada ambiente saem sob demanda;
   * `script_base_dir` (CR-023): criada com `0755` se faltar (CR-032, D12; INFO `pasta criada`); INFO com a pasta base, INFO "sem pasta base" quando vazia, ou WARNING se ela não puder ser criada (a subida segue; os tickets com caminho relativo terminam em `NOT_FOUND`). O formato já foi conferido na carga da configuração.
5. **Instância única por host:** `os_platform.lock_instance` em `work_dir/sss-<agent_id>.lock`. Um arquivo `.stop` antigo é removido com WARN, para o daemon não parar logo depois de subir (CR-007, R-32).
6. **Banco:** selecionar o driver (§2.3; a sondagem roda aqui), conectar e confirmar o relógio do banco (`SELECT SYSDATE FROM DUAL`). WARN se o `SYSDATE` divergir do relógio local em mais de 60 s (§7.1). **Versão do esquema (CR-007, D4):** `SELECT schema_version FROM {owner}.{prefixo}control WHERE id = 1` precisa ser igual a `sql_ident.SCHEMA_VERSION`; diferente ou ausente, CRITICAL com as duas versões. Antes do registro do agente, ler o vínculo do agente em `tbsss_agent_envs` (Etapa 2, D5) e validar para cada ambiente vinculado a credencial efetiva (par do banco ou fallback legado); esta validação não decifra a senha.
   * **Configurações do banco (CR-040 C5, decisões D-C5 e D-C5b):** numa consulta só, ler em `tbsss_settings` (§10, tabela 20) as linhas do escopo `GLOBAL` e do próprio nome; cada chave do catálogo (`settings_catalog`) vale pela linha do seu escopo e, sem linha, pelo padrão do sistema, sem aviso. Valor inválido: CRITICAL com escopo, chave e motivo, e código 11. Linha com chave fora do catálogo do escopo: WARN uma vez, e a linha é ignorada. Tabela ausente (banco v1 instalado antes da C1): CRITICAL pedindo a recriação autorizada (§11.1) e código 15; outra falha de leitura também é 15. Uma chave migrada escrita no `config.ini` ou no `common.ini` já recusou a subida no passo 2 (código 11, CR-040 C6). Até esta leitura, o nível e o tamanho do log da aplicação são os padrões do catálogo; depois dela, passam a valer os do banco, no mesmo arquivo de log. Um INFO resume as chaves cadastradas (escopo e chave, sem valor).
7. **Registro em `tbsss_agents`**, numa transação (CR-007, R-11):
   * travar a linha do mesmo `code` com `SELECT ... FOR UPDATE WAIT 5`. Sem linha, a inclusão pode disputar com outro processo: a violação de `uk_tbsss_agt_code` leva a `ROLLBACK` e a uma nova tentativa, que encontra a linha;
   * recusar a subida (`agent_id` duplicado) se a linha estiver `ACTIVE` com `heartbeat_at` recente (menor que `node_offline_timeout_s`) e: `hostname` diferente, **ou** o mesmo `hostname` com um `daemon_pid` diferente do próprio que ainda existe (`os_platform.process_exists`). Mesmo host com o PID antigo morto é a religação depois de uma queda, e segue;
   * caso contrário, executar `MERGE` com `status = 'ACTIVE'`, `hostname`, `daemon_pid`, `version`, `environments` (a lista do vínculo, Etapa 2), `platform`, `script_base_dir` (CR-023), `started_at`, `heartbeat_at = SYSDATE` e **`critical_config`** (abaixo). A inclusão grava `created_at = SYSDATE` e `created_by = 'SYSTEM:<agent_id>'`; a atualização grava `updated_*` com o mesmo ator (§10, CR-006).
   * Auditar `AGENT_START`.
   * **Configuração crítica igual em todos os nós (CR-007, R-23):** `critical_config` é o texto canônico `call=<call_timeout_s>` (CR-040 C5: a `misfire_policy` saiu do texto, porque vem do banco no escopo `GLOBAL` e é a mesma em todos; CR-032, D16: os outros tempos são fixos no código; antes do CR-032, o texto tinha também `hb`, `fence`, `offline`, `kill`, `tol`, `horizonte` e `envelhecimento`). A troca de formato exige parar todos os agentes antes de subir o código novo: um agente antigo ainda ativo publica `call=...;misfire=...` e diverge. Se outro agente `ACTIVE` com heartbeat recente tiver um valor diferente, a subida é recusada com CRITICAL (as duas configurações no log). A cada ciclo do orquestrador a conferência se repete: divergência é ERROR `CONFIG_DIVERGENTE`, e a tela de agentes mostra (§13).
   * `last_hb_ok` é inicializado aqui (§8.9).
8. **Ambientes atendidos e credenciais:** os ambientes vêm só do banco (Etapa 2, D6): o vínculo do agente em `tbsss_agent_envs`, mantido na tela Agentes por Ambiente; a FK garante que existem em `tbsss_environments`. Uma linha `[agent] environments` no `config.ini` recusa a subida no passo 2 (código 11). Agente sem vínculo sobe ocioso com WARN, mantém heartbeat e desdobro, publica a lista vazia e entra em operação pela releitura do ciclo (D7). Para cada ambiente com DSN, o agente exige o par completo no banco ou no fallback legado de `secrets.cfg`. O par completo do banco vence; par parcial, token `enc1:` sem chave mestra (só ocorre com segredos montados sem `load_secrets`, que sempre entrega a configurada ou a padrão) ou ausência de ambas as fontes recusa a subida antes do registro do agente. A senha não é decifrada nesta etapa. Falha ao ler o vínculo é fatal (código 17); um ambiente inativo gera WARN e é ignorado. Em seguida, o agente realiza a sincronização inicial de `var/<agente>/upload_dirs.env` (§8.15).
   * **Releitura das configurações (CR-040 C5, D-C5):** no início de cada ciclo do orquestrador, o agente relê `tbsss_settings` numa consulta só, como o vínculo de ambientes, e cada chave passa a valer no próximo uso (coluna "Vale a partir de" da tela; ex.: `max_parallel_jobs` no próximo claim, `log_level` na hora), sem reiniciar. Cada mudança gera um INFO `configuracao em vigor: <chave>: <antes> -> <depois>`. Valor inválido gravado por fora da tela mantém o último valor válido, com um WARN por escopo, chave e valor. Banco indisponível mantém os últimos valores lidos (um WARN; um INFO quando a leitura volta).
9. **Startup check pelo estado local (CR-007, R-01).** O disco do agente é a fonte de verdade sobre o que ele iniciou, seja qual for o status no banco (o ticket pode já ter sido marcado `NODE_OFFLINE` por outro nó enquanto o filho seguia vivo):
   * para **cada** `work_dir/ticket_<id>/` com `.sss_proc`: se o grupo existe e a identidade do líder confere (ou o líder morreu e o grupo ainda tem membros), o grupo é encerrado sem bloquear (§8.9). Identidade desconhecida (`None`, §8.0) com PID vivo **não** recebe sinal: WARN `ORFAO_SEM_IDENTIDADE`, para intervenção manual;
   * para **cada** `work_dir/ticket_<id>/` com `.sss_spawn` e **sem** `.sss_proc` ("talvez iniciado", CR-008 R-01): `os_platform.stop_ticket` (§8.0), que espera o próprio `kill_grace_s`; o ticket nunca volta à fila;
   * em seguida, se o ticket ainda estiver `RUNNING` deste agente, ele é finalizado pelo `.sss_result` (quando existe: o resultado real que faltou gravar) ou com `ORPHAN_PROCESS`;
   * tickets `RUNNING` deste agente **sem** pasta local: `process_id` nulo é devolvido à fila (§5.1), ou finalizado `CANCELLED`/`CANCEL_USER` se `cancel_requested = 'Y'` (CR-008, R-02); com PID, `ORPHAN_PROCESS`;
   * por fim, na Fase 2, `work_dir/ticket_<id>/` (com `exec/` e `sss_context.env`) **não é apagada** ao concluir o ticket nem no startup check: os marcadores transitórios encerrados ficam inativos e a pasta permanece preservada em disco para diagnóstico até ser removida pela rotina periódica de retenção (`work_dir_retention_days`, tela Configurações, CR-040; padrão 365 dias, §8.14). A pasta de um `ORFAO_SEM_IDENTIDADE` ou de um grupo cujo encerramento ainda corre nunca é expurgada.

### 8.13 Pasta de saída do script em disco compartilhado (CR-012 / Fase 3 — Zero BLOB)

Canal opcional para o script devolver arquivos ao usuário diretamente em **disco compartilhado** entre os agentes e o nó Web (`[storage] output_base_dir`, padrão `var/outputs`), sem armazenamento de `.zip` ou `BLOB` no banco de dados Oracle (Fase 3).

* **Diretório base e sobrescrita por instância:**
  * o nó Web usa `[storage] output_base_dir` (definido em `instance/common.ini` ou sobrescrito no `config.ini` da própria instância `web*` quando o ponto de montagem diferir entre servidores);
  * no agente, a pasta de saída é sempre o `[storage] output_base_dir` (definido no `config.ini` do agente ou em `instance/common.ini`, padrão `var/outputs`). Desde a fase C6 do CR-040 (D-C6a), `[agent] output_dir` não existe mais (recusa a subida apontando o `[storage]`), e o antigo `output_dir =` vazio, que desligava o `SSS_OUTPUT_DIR`, deixou de existir.
* **Pasta do ticket:** `<output_base_dir>/<ambiente>/<pasta do script>/AAAA/MM/DD/HH/MI/ticket_<id>/`, com as partes do caminho do log (§8.4, passo 3, usando `started_at` do ticket). Usa o número do ticket, e não o PID.
* **Dono e permissões:** a conta do agente (CR-032, D7). O agente cria o caminho nível a nível com `os.mkdir(..., 0o700)` (`os_platform.create_output_dir`), recusando link ou item que não seja diretório dele. Uma falha aqui é `SPAWN_ERROR`, antes de executar o script.
* **Pós-execução sem empacotamento:** ao finalizar o ticket (`SUCCESS`, `FAILED` ou `CANCELLED`), os arquivos gerados em `SSS_OUTPUT_DIR` **permanecem diretamente no disco compartilhado** (sem compactação automática e sem envio ao banco). Se o script não gravou nada e `ticket_<id>/` ficou vazia, o agente remove apenas a pasta vazia (`executor.cleanup_empty_output_dir`) e eventuais diretórios de tempo vazios.
* **O resultado do ticket nunca muda** por causa da saída.
* **Sem mascaramento:** o conteúdo dos arquivos gravados em `SSS_OUTPUT_DIR` não passa pelo mascarador (risco aceito no §14).
* **Downloads e streaming direto do disco:**
  * `tickets/output/<id>` (`GET`, exige acesso ao log do ticket) e `outputs/download_zip/<id>` (`GET`, exige `DOWNLOAD_OUTPUT`): empacotam a pasta `ticket_<id>/` do disco em um `.zip` gerado **em streaming** (`output_area.stream_zip`, chunks sem arquivo temporário em disco e sem `Content-Length`), com `application/zip`, `Content-Disposition: attachment; filename="ticket_<id>_saida.zip"`, `X-Content-Type-Options: nosniff` e `Cache-Control: no-store`;
  * `tickets/output_file/<id>?name=<nome>` (`GET`) e `outputs/download_file/<id>?name=<nome>` (`GET`): servem um arquivo individual direto do disco em streaming de blocos (`output_area.stream_file`, `application/octet-stream`) com `Content-Length`, `Content-Disposition` seguro, `X-Content-Type-Options: nosniff` e `Cache-Control: no-store`;
  * ambos os downloads auditam `OUTPUT_DOWNLOAD` (`entity = 'tbsss_tickets'`, `entity_id = ticket_id`) antes de iniciar a resposta.
* **Quadro Saída no detalhe do ticket (§5.7; `ui_helpers.output_panel`):** consulta o disco via `web_output_base_dir`. Se houver arquivos regulares em `ticket_<id>/`, exibe a contagem, o tamanho total (`ui_helpers.readable_size`), a lista dos arquivos (até 100 no detalhe) com botão **Baixar** por arquivo e o botão **Baixar tudo (.zip)**. Se a pasta não existir ou estiver vazia, o quadro não é exibido.

### 8.14 Persistência e retenção de `SSS_WORK_DIR`, `SSS_OUTPUT_DIR` e Logs (Fases 2, 3 e 4)

Na Fase 2, a pasta de trabalho do ticket foi unificada em `var/<agente>/works/ticket_<id>/` (exposta ao script como `SSS_WORK_DIR` no `sss_context.env`), substituindo a antiga `script_works/`. Na Fase 3, as saídas permaneceram em disco compartilhado (`SSS_OUTPUT_DIR`) sob `[storage] output_base_dir`. Na Fase 4, os logs de execução passaram a operar 100% em disco compartilhado sob `[storage] log_base_dir` (ou `[logging] log_dir`).

* **Conteúdo preservado:** após o encerramento do ticket, `work_dir/ticket_<id>/` mantém `sss_context.env` (`0600`) e `exec/` (`HOME`/`cwd`), `<output_base_dir>/.../ticket_<id>/` mantém os arquivos gravados pelo script em `SSS_OUTPUT_DIR`, e `<log_base_dir>/.../ticket_<id>_<PID>.log` mantém o log integral de execução.
* **Expurgo periódico de `works` (`executor.purge_expired_work_dirs`):** varre `var/<agente>/works/ticket_*` e remove recursivamente pastas concluídas cujo `mtime` seja anterior a `now - work_dir_retention_days` (tela Configurações, CR-040; padrão `365` dias).
* **Expurgo periódico de `outputs` (`executor.purge_expired_output_dirs`, Fase 3):** varre `<output_base_dir>/<ambiente>/<script>/AAAA/MM/DD/HH/MI/ticket_*` nos ambientes atendidos pelo agente e remove recursivamente pastas concluídas cujo `mtime` seja anterior a `now - output_retention_days` (tela Configurações, CR-040; padrão `730` dias, 2 anos), limpando diretórios pai de minuto/hora/dia/mês/ano que ficarem vazios.
* **Expurgo periódico de logs de execução (`executor.purge_expired_log_dirs`, Fase 4):** varre `<log_dir>/<ambiente>/<script>/AAAA/MM/DD/HH/MI/ticket_<id>_*.log` (e `.log.parcial`) exclusivamente nos ambientes atendidos pelo agente (nunca tocando em `internal/`) e remove arquivos concluídos cujo `mtime` seja anterior a `now - log_retention_days` (tela Configurações, CR-040; padrão `730` dias, 2 anos), limpando diretórios pai de minuto/hora/dia/mês/ano que ficarem vazios.
* **Proteção contra concorrência:** nenhum dos três expurgos remove dados cujo `ticket_id` esteja em execução ativa no agente (`executions`, `stopping`, `preserved`) ou com marcador `.sss_spawn` ativo sem `.sss_result`, nem segue links simbólicos.

### 8.15 Diretórios de Upload no Agente (`upload_dirs.env`, `.bkp/` e `SSS_UPLOAD_DIRS_FILE`)

Os diretórios cadastrados em `tbsss_upload_dirs` (§5.10, §5.11) são centralizados em um arquivo dedicado por instância de agente (`var/<agente>/upload_dirs.env`, permissão `0600`), referenciado por `SSS_UPLOAD_DIRS_FILE` no `sss_context.env` de cada ticket.

* **Sincronização exclusiva no laço do agente (`src/sss/scheduler/upload_dirs_sync.py`):** ocorre na inicialização do agente e periodicamente a cada `upload_dirs_sync_interval_seconds` (tela Configurações, CR-040; padrão `30` s; inteiro `>= 1`), **sem consultar o banco a cada disparo de ticket**.
* **Verificação física não bloqueante:** a sincronização consulta `active_upload_dirs` (`active = 'Y'`), resolve caminhos relativos contra `[storage] shared_base_dir` e verifica `os.path.isdir(path)`. Diretórios ausentes ou inacessíveis no disco do agente são omitidos com `WARNING` no log do agente (e nota `[SSS]` em memória para o log do ticket), sem bloquear a execução de outros scripts.
* **Sem criação de pastas pelo agente:** a sincronização não cria diretórios físicos em disco (inclusive para códigos `SSS_ENTRADA_*`); qualquer diretório ativo ausente no disco do agente gera apenas `WARNING` e fica omitido de `upload_dirs.env` até existir fisicamente (criado via confirmação `confirm_create` no cadastro Web ou manualmente no servidor).
* **Formato POSIX e comparação por hash:** grava `CHAVE='valor'` (`shlex.quote`) ordenado por `CODE`:
  * `SSS_UPLOAD_DIRS='CARGA_FISCAL,TABELAS_NGIN'`
  * `SSS_UPLOAD_<CODE>_DIR='/caminho/completo/...'`
  * O SHA-256 do novo snapshot é comparado ao conteúdo vigente de `upload_dirs.env`; **se não houver alteração real, nenhuma escrita nem backup é realizada**.
* **Escrita atômica, backup em `.bkp/` e aborto seguro:**
  * Havendo alteração real sobre um `upload_dirs.env` anterior, o agente garante `var/<agente>/.bkp/` (`0700`) e grava o conteúdo **anterior** atomicamente em `upload_dirs_AAAAMMDD_HHMMSS_<pid>.env` (`0600`) antes de substituir o ativo.
  * Qualquer falha ao criar `.bkp/` ou gravar o backup registra `ERROR` explícito e **aborta** a atualização de `upload_dirs.env`, preservando o arquivo ativo intacto.
  * Confirmado o backup (ou na criação inicial), `upload_dirs.env` é substituído via arquivo temporário no mesmo diretório (`O_EXCL | O_NOFOLLOW`, `0600`, `fsync`) + `os.replace`, garantindo leitura consistente sob execuções paralelas (`max_parallel_jobs = 8`).
* **Retenção parametrizada de backups:** após cada troca, `.bkp/` mantém no máximo `upload_dirs_max_backups` arquivos (tela Configurações, CR-040; padrão **`100`**; inteiro `>= 1`), ordenados pelo timestamp embutido no nome (`AAAAMMDD_HHMMSS`) com desempate por `mtime` (removendo apenas os excedentes mais antigos).
* **Zero BLOB e sem vínculo por script:** o agente não transfere nem compacta arquivos desses diretórios; leitura, escrita e organização ficam sob controle dos operadores via `OPERAÇÃO → Upload` e dos próprios scripts.

## 9. Convenção de Identificadores (Oracle 11g ≤ 30 caracteres)

### 9.1 Template e distinção entre prefixo lógico e físico

> [!IMPORTANT]
> **Distinção entre `tbsss_` (prefixo lógico) e prefixos físicos (`tbsdev_` e `tbsprd_`):**
> 
> * **`tbsss_` é o prefixo lógico e canônico da aplicação:** é adotado como padrão documental neste README, no modelo de dados conceitual e no tratamento de integridade (`RepoViolation.constraint` traduz, por `sql_ident.logical_object_name`, qualquer nome físico `{pk|uk|ck|fk|ix|tr}_<prefixo><abrev>_*` para `{pk|uk|ck|fk|ix|tr}_tbsss_<abrev>_*`; o `<prefixo>` já traz o `_` final).
> * **No banco de dados real, o prefixo é fixo e determinado pelo ambiente:** não é parametrizado pelo `config.ini`/`common.ini`. A linha `[oracle] table_prefix` é ignorada com aviso (`sss_config.IGNORED_KEYS`). Todo objeto físico é qualificado via `sql_ident`:
>   * `tbsdev_`: desenvolvimento (`DEV`) e qualquer outro ambiente;
>   * `tbsprd_`: produção (`PROD`).
> * **Regra de escolha (referência única):** o ambiente vem de `sss_config.install_env()`, o primeiro valor definido entre `SSS_ENV`, `SSS_INSTALL_TYPE` e o nome da pasta `<TIPO>` da instalação. O prefixo vem de `sss_config.table_prefix()`, que converte o ambiente por `sql_ident.default_prefix(env)`. Só `PROD` (sem distinção de maiúsculas) dá `tbsprd_`; qualquer outro valor (`DEV`, `HOM`, `HML`…) dá `tbsdev_`. `SSS_ENV` e `SSS_INSTALL_TYPE` são só para testes: nas instalações, o tipo vem da pasta `<TIPO>`.
> * **Única exceção ao D11 "DEV igual ao PROD" (CR-032):** o prefixo físico é o único ponto em que o código decide algo pelo ambiente.

```text
tabela      = {prefixo}{fisico}                 tbsss_tickets
sequence    = sq_{prefixo}{fisico}              sq_tbsss_tickets
trigger PK  = tr_{prefixo}{abrev}_bi            tr_tbsss_tck_bi
trigger UPD = tr_{prefixo}{abrev}_bu            tr_tbsss_env_bu
PK          = pk_{prefixo}{fisico}              pk_tbsss_tickets
UK/FK/CK/IX = {uk|fk|ck|ix}_{prefixo}{abrev}_{sufixo}   ix_tbsss_tck_queue
```

* **Nomes em inglês (CR-016a):** tabela (`{fisico}`), coluna, abreviação, sufixo e valor gravado (`'Y'`/`'N'`, `DAILY`, `NAMED`, `VIEW_LOGS`…) são em inglês. A chave lógica da entidade no código também é em inglês (`environments`, `schedules`…, CR-016c); `sql_ident.physical(entity)` dá o nome físico, e `sql_ident.table`/`sql_ident.sequence` dão o nome qualificado. Texto de tela e comentários de tabela e coluna continuam em português.
* `{prefixo}` é fixo pelo ambiente (regra acima), inclui o `_` final e obedece à regex `^[a-z][a-z0-9_]{0,7}$` (começa com letra minúscula, para gerar nome Oracle válido e casar com o registro, que só aceita identificadores em minúsculas; até 8 caracteres; CR-007, R-31).
* O DDL é gerado por `init_db.py` a partir de um **registro único de identificadores** em `src/sss/core/sql_ident.py`, consumido também por `test_db_schema.py`.
* O `owner` vem de `[oracle] owner` no `config.ini` (ex.: `openrisow`) e obedece à regex `^[A-Za-z][A-Za-z0-9_]{0,29}$`. Todo objeto no banco é qualificado como `{owner}.{prefixo}{fisico}`.
* Os exemplos com `tbsss_` neste documento representam a expansão utilizando o prefixo lógico (`LOGICAL_PREFIX`).
* **Pior caso com prefixo de 8 caracteres:** `sq_` + 8 + `profile_feature` = **26** (conforme).

### 9.2 Tabela de abreviações

*(os nomes de sequence, trigger e PK na tabela abaixo utilizam a expansão com o prefixo lógico canônico `tbsss_`; em DEV físico é `tbsdev_` e em PROD é `tbsprd_`, gerados automaticamente pelo `sql_ident`)*

| Entidade | Tabela | Abrev. | Sequence | Trigger | PK |
|---|---|---|---|---|---|
| Ambientes | `tbsss_environments` | `env` | `sq_tbsss_environments` | `tr_tbsss_env_bi` | `pk_tbsss_environments` |
| Perfis | `tbsss_profiles` | `prf` | `sq_tbsss_profiles` | `tr_tbsss_prf_bi` | `pk_tbsss_profiles` |
| Funcionalidades | `tbsss_features` | `fea` | `sq_tbsss_features` | `tr_tbsss_fea_bi` | `pk_tbsss_features` |
| Perfil x Funcionalidade | `tbsss_profile_feature` | `pfea` | `sq_tbsss_profile_feature` | `tr_tbsss_pfea_bi` | `pk_tbsss_profile_feature` |
| Perfil x Ambiente | `tbsss_profile_env` | `penv` | `sq_tbsss_profile_env` | `tr_tbsss_penv_bi` | `pk_tbsss_profile_env` |
| Scripts | `tbsss_scripts` | `scr` | `sq_tbsss_scripts` | `tr_tbsss_scr_bi` | `pk_tbsss_scripts` |
| Perfil x Script | `tbsss_profile_script` | `pscr` | `sq_tbsss_profile_script` | `tr_tbsss_pscr_bi` | `pk_tbsss_profile_script` |
| Script x Ambiente | `tbsss_script_env` | `senv` | `sq_tbsss_script_env` | `tr_tbsss_senv_bi` | `pk_tbsss_script_env` |
| Usuários | `tbsss_users` | `usr` | `sq_tbsss_users` | `tr_tbsss_usr_bi` | `pk_tbsss_users` |
| Parâmetros | `tbsss_parameters` | `prm` | `sq_tbsss_parameters` | `tr_tbsss_prm_bi` | `pk_tbsss_parameters` |
| Script x Parâmetro | `tbsss_script_param` | `sprm` | `sq_tbsss_script_param` | `tr_tbsss_sprm_bi` | `pk_tbsss_script_param` |
| Agendamentos | `tbsss_schedules` | `sch` | `sq_tbsss_schedules` | `tr_tbsss_sch_bi` | `pk_tbsss_schedules` |
| Tickets | `tbsss_tickets` | `tck` | `sq_tbsss_tickets` | `tr_tbsss_tck_bi` | `pk_tbsss_tickets` |
| Agentes | `tbsss_agents` | `agt` | `sq_tbsss_agents` | `tr_tbsss_agt_bi` | `pk_tbsss_agents` |
| Auditoria | `tbsss_audit` | `aud` | `sq_tbsss_audit` | `tr_tbsss_aud_bi` | `pk_tbsss_audit` |
| Controle (CR-007) | `tbsss_control` | `ctl` | `sq_tbsss_control` | `tr_tbsss_ctl_bi` | `pk_tbsss_control` |
| Diretórios de Upload (Fase 2) | `tbsss_upload_dirs` | `upl` | `sq_tbsss_upload_dirs` | `tr_tbsss_upl_bi` | `pk_tbsss_upload_dirs` |
| Parâmetros Compartilhados | `tbsss_param_records` | `prc` | `sq_tbsss_param_records` | `tr_tbsss_prc_bi` | `pk_tbsss_param_records` |
| Agentes por Ambiente (Etapa 2) | `tbsss_agent_envs` | `aenv` | `sq_tbsss_agent_envs` | `tr_tbsss_aenv_bi` | `pk_tbsss_agent_envs` |
| Configurações (CR-040) | `tbsss_settings` | `stg` | `sq_tbsss_settings` | `tr_tbsss_stg_bi` | `pk_tbsss_settings` |
| Grupos de Execução (CR-042) | `tbsss_exec_groups` | `egr` | `sq_tbsss_exec_groups` | `tr_tbsss_egr_bi` | `pk_tbsss_exec_groups` |
| Passos do Grupo (CR-042) | `tbsss_exec_group_steps` | `egs` | `sq_tbsss_exec_group_steps` | `tr_tbsss_egs_bi` | `pk_tbsss_exec_group_steps` |
| Execuções de Grupo (CR-042) | `tbsss_group_runs` | `grn` | `sq_tbsss_group_runs` | `tr_tbsss_grn_bi` | `pk_tbsss_group_runs` |
| Passos da Execução (CR-042) | `tbsss_group_run_steps` | `grs` | `sq_tbsss_group_run_steps` | `tr_tbsss_grs_bi` | `pk_tbsss_group_run_steps` |

---

## 10. Modelo de Dados Completo (24 tabelas)

> **CR-040 concluído (configuração no banco, 18/12/2026):** a especificação, agora histórico, está em `docs/architecture/CR-040-settings-in-database.md`. A tabela `tbsss_settings` e a tela Administração > Configurações guardam os ajustes que antes ficavam no `config.ini`; sem cadastro, vale o padrão do sistema. A tabela 20, `tbsss_settings`, está no registro e no SQL gerado (fase C1, exceção na versão 1 do esquema, decisão D-C2), e, desde a fase C5, o agente e o web leem dela as chaves do catálogo (sem linha, o padrão do sistema; §8.12); o valor dessas chaves no `config.ini` não vale mais (§12.1). Os bancos instalados antes da C1 têm 19 tabelas e só recebem a tabela 20 por recriação limpa autorizada (§11.1).

> **CR-042 concluído (grupos de execução, 18/12/2026):** a especificação, agora histórico, está em `docs/architecture/CR-042-exec-groups.md`. Ele acrescentou grupos de scripts que rodam em sequência, cada passo como um ticket comum do seu ambiente, avançados pelo ciclo do orquestrador do agente, com disparo, acompanhamento, cancelamento e retomada pela tela web. As tabelas 21 a 24 (`tbsss_exec_groups`, `tbsss_exec_group_steps`, `tbsss_group_runs` e `tbsss_group_run_steps`) entram na fase G1, por nova exceção na versão 1 do esquema (decisão D-G1), com um script aditivo para os bancos já recriados. **Desde a fase G1**, as tabelas 21 a 24 estão no registro e no SQL gerado (abaixo e §11.1), e a funcionalidade `MANAGE_EXEC_GROUPS` está no seed (§4.3.D); os repositórios (G2), o serviço do cadastro (G3), a tela do cadastro (G4, §2.4.3), as telas da operação (G5, §5.14) e o avanço no ciclo do orquestrador (G6, §8.1) valem; o caso de homologação é o `CT-41` (G7, `docs/HOMOLOGATION_RUNBOOK.md`), e o manual do usuário explica os grupos na seção 6.5.

**Padrões globais:**

* O `owner` vem de `[oracle] owner` no `config.ini` (ex.: `owner = openrisow`; §12.1). O prefixo é fixo pelo ambiente (`tbsdev_` ou `tbsprd_`, regra no §9.1). Todo SQL qualifica `{owner}.{prefixo}objeto` (ex.: `{owner}.{prefixo}users`). Os exemplos deste documento usam o prefixo lógico `tbsss_`.
* Toda coluna `id` é `NUMBER(10) NOT NULL` (inteiro de 10 dígitos), PK. **A aplicação sempre informa o `id`** (`seq.NEXTVAL` lido antes do `INSERT`, §2.7). Existe também a trigger condicional abaixo, como defesa para inserções manuais:

```sql
CREATE OR REPLACE TRIGGER {owner}.{trigger_name}
BEFORE INSERT ON {owner}.{table_name}
FOR EACH ROW
BEGIN
    IF :NEW.id IS NULL THEN
        SELECT {owner}.{sequence_name}.NEXTVAL INTO :NEW.id FROM DUAL;
    END IF;
END;
/
```

* As sequences usam `START WITH 1 INCREMENT BY 1 CACHE 20 NOCYCLE`. Lacunas são aceitas.
* **Toda FK filha tem índice cuja coluna líder é a própria FK.** A UK composta cobre apenas a coluna líder.
* `active` e demais flags são `CHAR(1)` com CK `IN ('Y','N')`.
* **FKs para chave natural** (`tbsss_environments.name`, `tbsss_users.login`) tornam essas colunas **imutáveis**. A imutabilidade é garantida pelas triggers `tr_tbsss_env_bu` e `tr_tbsss_usr_bu`, que disparam `RAISE_APPLICATION_ERROR(-20001, ...)` se o valor mudar.
* O ticket referencia `login` (fato de auditoria imutável), enquanto o agendamento referencia `user_id` (regra viva).
* **Colunas de registro (CR-006):** todas as tabelas, **exceto `tbsss_audit` e `tbsss_control`**, terminam com quatro colunas que dizem quem criou o registro e quando, e quem fez a última alteração de negócio:

  | Coluna | Tipo | Gravação |
  |---|---|---|
  | `created_at` | `DATE DEFAULT SYSDATE NOT NULL` | `SYSDATE` no `INSERT`; nunca muda |
  | `created_by` | `VARCHAR2(40 CHAR) NOT NULL`, sem `DEFAULT` | ator do `INSERT`; nunca muda |
  | `updated_at` | `DATE` | `SYSDATE` em cada alteração de negócio; nulo até a primeira |
  | `updated_by` | `VARCHAR2(40 CHAR)` | ator da alteração de negócio; nulo até a primeira |

  * CK `ck_tbsss_<abrev>_upd`: `(updated_at IS NULL AND updated_by IS NULL) OR (updated_at IS NOT NULL AND updated_by IS NOT NULL)`. Sem FK, porque um ator `SYSTEM:` não é usuário e o registro sobrevive à desativação do usuário. Sem índice, porque nenhuma consulta filtra por essas colunas.
  * `tbsss_audit` fica de fora: ela só recebe inclusões e já tem `actor` e `created_at`. `tbsss_control` (CR-007) também: a própria linha guarda quem aplicou a versão e quando.
  * **Ator:** o mesmo domínio de `tbsss_audit.actor`: o login da sessão; `SYSTEM:<agent_id>` no daemon; `SYSTEM:init_db` no `init_db.py`; `SYSTEM:seed` no seed FAKE. `init_db` e `seed` não podem ser usados como `agent_id` (§8.12).
  * **Quem grava:** sempre a aplicação, no mesmo SQL da operação. Nenhum `UPDATE` toca `created_*`. O repositório recebe o ator por `auditoria['actor']` ou, nas operações sem auditoria, pelo parâmetro `actor=`. Sem ator, a operação é recusada com `RepoViolation`, sem gravar nada (também no FAKE). Como `created_by` não tem `DEFAULT`, uma inserção manual precisa se identificar.
  * **Alteração de negócio** (grava `updated_*`): edição de cadastro; desativar e reativar; matriz de permissões (grava no perfil); homologação e vínculo de parâmetros (gravam no script); desbloquear, redefinir senha e trocar a própria senha; editar, pausar e retomar agendamento; pausa e conclusão automáticas do desdobro (§7.5); toda transição de status do ticket e o pedido de cancelamento (§5.6, §8.3, §8.7 a §8.9, §8.12); registro e parada do agente (§8.11, §8.12).
  * **Rotina técnica** (não grava `updated_*`): heartbeat do ticket e do agente; a regravação de `tbsss_agents.environments` quando o vínculo relido muda (Etapa 2); registro do PID (§8.4); contadores e bloqueio automático do login e o rehash da senha (§4.2); avanço de `next_run_at`, `last_run_at` e `last_ticket_id` no desdobro.
  * **Vínculos:** `profile_feature`, `profile_env`, `profile_script` e `script_env` são gravados por **diferença** (só insere os novos e só apaga os removidos), e quem fica mantém o `created_*`. `script_param` é apagado e reinserido, porque a UK `(script_id, sort_order)` não permite trocar a ordem com `UPDATE`, mas cada parâmetro que continua leva o `created_*` anterior, e o `updated_*` dele só muda se `sort_order`, `required` ou `default_value_override` mudar.
  * **Tickets e agendamentos:** `tickets.created_by` é o login do solicitante na criação manual e na reexecução, e `SYSTEM:<agent_id>` no desdobro. `schedules.created_by` guarda o criador original; `user_id` continua sendo quem salvou por último (§7.6).
  * As quatro colunas **não** entram na `version` do formulário, no `esperado` do repositório nem no `detail` da auditoria. A trilha completa continua na auditoria (§4.4). As colunas guardam só a criação e a **última** alteração, mas não são purgadas.
  * **Na tela:** quadro **Registro** no formulário de edição de ambientes, perfis, usuários, parâmetros, scripts e agendamentos, e no detalhe do ticket (§5.7). Ele mostra "Criado em {data} por {ator}" e "Última alteração em {data} por {ator}" ou "Nunca alterado". `SYSTEM:<agent_id>` aparece como "Sistema (agente {agent_id})", `SYSTEM:init_db` como "Sistema (instalação)", `SYSTEM:purge` como "Sistema (limpeza)" e `SYSTEM:seed` como "Sistema (dados de demonstração)". As listas não mostram essas colunas.
  * **Quem vê o login (CR-007, D6):** o login do ator só aparece para quem tem `VIEW_AUDIT` ou é administrador. Para os demais, o ator aparece como "você" (quando é o próprio usuário), "Sistema (…)" (atores do sistema) ou "outra pessoa". As datas aparecem para todos. O mascaramento é feito no servidor (`ui_helpers.record_info(rec, ctx)`); o login de terceiros nunca vai para o HTML de quem não pode vê-lo.
  * **Solicitante e responsável (CR-008, E5/R-35):** a mesma regra vale para o **solicitante** do ticket ("solicitado por" no detalhe e a coluna da lista de tickets, inclusive o fragmento `.load`) e para o **responsável** da regra de agendamento (lista, formulário, aviso de outro responsável e agenda). O service entrega o texto já mascarado por `ui_helpers.visible_actor(login, ctx)`: o login para quem tem `VIEW_AUDIT` ou é administrador; "você" para o próprio usuário; "Sistema (…)" para atores do sistema; "outra pessoa" para os demais. Os filtros por solicitante continuam aceitando o login digitado (quem digita já o conhece) e não revelam o login nos resultados. Ficam fora da regra as telas que só existem para gerir pessoas (`MANAGE_USERS`, e a lista de usuários afetados no formulário de perfis, `MANAGE_PROFILES`), em que o login é o próprio dado cadastrado.
* **Política de exclusão:**
  * **Entidades mestras não são excluídas, apenas desativadas** (`active = 'N'`): ambientes, perfis, funcionalidades, usuários, scripts, parâmetros e agendamentos.
  * **Associações podem ser removidas fisicamente:** `profile_feature`, `profile_env`, `profile_script`, `script_env` e `script_param`.
  * Tickets só são removidos pela limpeza manual (§11.3).
* **Desativação com dependência:**
  * Desativar um **parâmetro** vinculado a script ativo é bloqueado, e a UI lista os scripts afetados. Nesse caso a tela não oferece o botão Desativar: mostra só o aviso com os scripts dos quais o parâmetro precisa sair antes (CR-018b).
  * Desativar **script** ou **ambiente** pausa os agendamentos dependentes no próximo desdobro (§7.5).
  * Na UI, desativar e reativar ficam no **formulário de edição**, não na lista. A ação abre um modal de confirmação que mostra o impacto (ex.: quantidade de agendamentos ativos afetados).
  * O impacto da desativação de um **ambiente** mostra os agendamentos ativos afetados **e** a quantidade de scripts homologados nele, que deixam de poder ser disparados ali. O mesmo texto vai para o `detail` de `DEACTIVATE`.
* **Texto nos cadastros (regra global):**
  * O servidor valida tamanho e formato **exatos**. Valor maior que o limite, ou fora do formato, é **recusado** com mensagem no campo e nunca truncado em silêncio (vale para todas as telas, inclusive agendamentos, §7.6).
  * Campos de **identificador** (nome de ambiente, nome de perfil, login, código de parâmetro e de funcionalidade) não recebem `strip()`. Espaço no início ou no fim é um caractere inválido e gera recusa, para seguir a CK à risca.
  * Campos de **texto livre** (nome de script, `label`, `description`, `script_group`, `category`, `stage`) recebem `strip()` e recusam caracteres de controle (`\x00-\x1f`, `\x7f`); em `tbsss_scripts`, `script_group`, `category` e `stage` são obrigatórios e limitados a 50 caracteres (recusados sem truncamento se vazios ou maiores que 50).
* **Concorrência otimista nos cadastros (sem coluna de versão):**
  * O formulário de edição carrega uma `version`: o sha256 dos campos editáveis, `active` incluído, calculado pelo servidor na leitura.
    * Campo **sensível** (`default_value` de parâmetro sensível, `default_value_override` de vínculo sensível, respostas sensíveis no `params_json` de agendamento) entra no hash como um **marcador fixo** (`<sensitive:preenchido>` ou `<sensitive:vazio>`), nunca pelo valor. A versão vai para o HTML e não pode permitir adivinhar o segredo por força bruta.
    * **Consequência aceita:** uma troca feita por outra pessoa **só** no valor sensível, entre abrir o formulário e salvar, não gera conflito.
      * Se o usuário deixou o campo sensível em branco, fica valendo o valor mais recente.
      * Se digitou um valor novo, vale o dele.
      * Trocas de preenchido para vazio, ou de vazio para preenchido, mudam o marcador e geram conflito normalmente.
      * O `esperado` do repositório continua comparando os valores reais entre a releitura e a gravação.
    * Nas telas de conjunto (homologação, vínculos), a versão cobre só o conjunto lido. Uma mudança de estado de um item entre a leitura e o POST (por exemplo, ambiente desativado) aparece como a recusa específica ("item inativo"), não como conflito.
  * Ao salvar, o service relê o registro e compara a versão. Em seguida, repassa os valores lidos ao repositório, que executa `UPDATE ... WHERE id = :id AND <coluna = valor lido>` com comparação nula-segura ANSI `(c = :v OR (c IS NULL AND :v IS NULL))` e checa o `rowcount`.
  * Se a versão divergir ou o `rowcount` for 0, o resultado é `RepoConflict`, sem alteração nem auditoria. A mensagem é a de conflito de edição do §2.4.2: "Outra pessoa mudou este registro enquanto você editava. Recarregue a página para ver a versão nova e faça a sua alteração de novo."
  * A linha de auditoria é gravada na mesma operação (transação) do `INSERT` ou `UPDATE`.
* **Listagens com `total` limitado (CR-007, R-29):** o `COUNT` das listagens paginadas para em 10.001 (`ROWNUM <= 10001` no Oracle, o mesmo limite no FAKE). Acima de 10.000, a tela mostra "mais de 10.000 registros" e a paginação não oferece "Última". O repositório devolve `total_capped = True` nesse caso.
* **Zero colunas LOB (Fase 5):** após a migração de Upload (Fase 2), Saídas (Fase 3) e Logs (Fase 4) para disco compartilhado e a conversão de `tbsss_tickets.submitted_params` e `tbsss_schedules.params_json` para `VARCHAR2(4000 CHAR)`, o esquema Oracle não possui colunas LOB. O tamanho do JSON serializado é validado por `params_compiler.validate_json_size` para nunca ultrapassar `4.000` caracteres nem `4.000` bytes UTF-8.
* **Edição de agendamento:** ao salvar uma alteração, `user_id` passa a ser o **editor**, que precisa ter `can_execute` vigente para o script e o ambiente da regra. A regra sempre roda sob os privilégios de quem a definiu por último, o que impede um usuário de reaproveitar privilégios de outro editando a regra dele. A alteração é auditada com o `user_id` anterior e o novo. Script e ambiente da regra não mudam na edição (§7.6).

### 1. `tbsss_environments`
* PK `pk_tbsss_environments` · UK `uk_tbsss_env_name (name)`
* **CK:**
  * `ck_tbsss_env_active`
  * `ck_tbsss_env_name (REGEXP_LIKE(name, '^[A-Z0-9_]{1,30}$'))`; o nome `INTERNAL` é reservado à pasta dos logs sem ambiente (CR-009) e é recusado pelo cadastro (`admin_environments_service`), sem constraint no banco
  * `ck_tbsss_env_connection (connection IS NULL OR INSTR(connection, '@') = 0)`
  * `ck_tbsss_env_cred` (usuário e senha cifrada são preenchidos ou nulos em conjunto)
  * `ck_tbsss_env_prod (is_production IN ('Y', 'N'))` (CR-017)
  * `ck_tbsss_env_upd` (colunas de registro, CR-006)
* Trigger extra: `tr_tbsss_env_bu` (nome imutável)
* **Colunas:**
  * `id`
  * `name VARCHAR2(30 CHAR) NOT NULL`
  * `description VARCHAR2(100 CHAR)`
  * `connection VARCHAR2(250 CHAR)` (somente DSN, opcional)
  * `environment_user VARCHAR2(128 CHAR)` (usuário do banco do ambiente, opcional)
  * `environment_password_enc VARCHAR2(4000 CHAR)` (token `enc1:` cifrado; nunca senha em claro)
  * `active CHAR(1) DEFAULT 'Y' NOT NULL`
  * `is_production CHAR(1) DEFAULT 'N' NOT NULL` (CR-017: ambiente de produção, §5.4)
  * `created_at DATE DEFAULT SYSDATE NOT NULL`
  * `created_by VARCHAR2(40 CHAR) NOT NULL` (CR-006)
  * `updated_at DATE` (CR-006)
  * `updated_by VARCHAR2(40 CHAR)` (CR-006)
* **Validação na UI** (`admin_environments_service.py`):
  * `name` segue a CK à risca. Letras minúsculas, espaços (inclusive nas pontas) ou outros caracteres são **rejeitados** com mensagem, não convertidos. O `name` é imutável depois de criado: o campo fica somente leitura e o servidor ignora o valor enviado.
  * `connection` é opcional, como a coluna. Quando preenchida, aceita apenas:
    * Easy Connect: `^[A-Za-z0-9._-]+(:[0-9]{1,5})?/[A-Za-z0-9._-]+$`, com a porta opcional, como o Oracle aceita (sem ela, 1521; CR-018: os DSNs do seed não têm porta);
    * alias TNS: `^[A-Za-z0-9._-]{1,128}$`.
  * Um `@` é recusado com "Informe apenas o DSN, sem usuário e senha."
  * `description` é opcional, com até 100 caracteres e sem caracteres de controle.
  * `is_production` é uma caixa de marcar "Ambiente de produção": marcada grava `'Y'`; desmarcada, `'N'` (CR-017). Entra na versão do formulário e na auditoria (`CREATE` com `is_production: S|N`; `UPDATE` com `is_production: N -> S`), e a lista de ambientes mostra a coluna "Produção".

### 2. `tbsss_profiles`
* PK `pk_tbsss_profiles` · UK `uk_tbsss_prf_name (name)`
* CK: `ck_tbsss_prf_adm`, `ck_tbsss_prf_active`, `ck_tbsss_prf_version (perm_version >= 1)`, `ck_tbsss_prf_upd`
* **Colunas:**
  * `id`
  * `name VARCHAR2(30 CHAR) NOT NULL` (na UI: `^[A-Z0-9_]{1,30}$`, mutável, único)
  * `description VARCHAR2(100 CHAR)`
  * `is_admin CHAR(1) DEFAULT 'N' NOT NULL`
  * `perm_version NUMBER(10) DEFAULT 1 NOT NULL`
  * `active CHAR(1) DEFAULT 'Y' NOT NULL`
  * `created_at DATE DEFAULT SYSDATE NOT NULL` (CR-006)
  * `created_by VARCHAR2(40 CHAR) NOT NULL` (CR-006)
  * `updated_at DATE` (CR-006)
  * `updated_by VARCHAR2(40 CHAR)` (CR-006)

### 3. `tbsss_features`
* PK `pk_tbsss_features` · UK `uk_tbsss_fea_code (code)`
* CK: `ck_tbsss_fea_active`, `ck_tbsss_fea_upd`
* **Colunas:**
  * `id`
  * `code VARCHAR2(30 CHAR) NOT NULL`
  * `name VARCHAR2(60 CHAR) NOT NULL`
  * `module VARCHAR2(30 CHAR) NOT NULL`
  * `description VARCHAR2(150 CHAR)`
  * `active CHAR(1) DEFAULT 'Y' NOT NULL`
  * `created_at DATE DEFAULT SYSDATE NOT NULL` (CR-006)
  * `created_by VARCHAR2(40 CHAR) NOT NULL` (CR-006)
  * `updated_at DATE` (CR-006)
  * `updated_by VARCHAR2(40 CHAR)` (CR-006)

### 4. `tbsss_profile_feature`
* PK `pk_tbsss_profile_feature` · UK `uk_tbsss_pfea_prf_fea (profile_id, feature_id)`
* FK `fk_tbsss_pfea_prf → tbsss_profiles(id) ON DELETE CASCADE` (coberta pela UK)
* FK `fk_tbsss_pfea_fea → tbsss_features(id) ON DELETE CASCADE` · IX `ix_tbsss_pfea_fea (feature_id)`
* CK: `ck_tbsss_pfea_upd` (colunas de registro, CR-006)
* **Colunas:** `id`, `profile_id NUMBER(10) NOT NULL`, `feature_id NUMBER(10) NOT NULL`, `created_at DATE DEFAULT SYSDATE NOT NULL`, `created_by VARCHAR2(40 CHAR) NOT NULL`, `updated_at DATE`, `updated_by VARCHAR2(40 CHAR)` (colunas de registro, CR-006)

### 5. `tbsss_profile_env`
* PK `pk_tbsss_profile_env` · UK `uk_tbsss_penv_prf_env (profile_id, environment_id)`
* FK `fk_tbsss_penv_prf → tbsss_profiles(id) ON DELETE CASCADE` (coberta pela UK)
* FK `fk_tbsss_penv_env → tbsss_environments(id) ON DELETE CASCADE` · IX `ix_tbsss_penv_env (environment_id)`
* CK: `ck_tbsss_penv_upd` (colunas de registro, CR-006)
* **Colunas:** `id`, `profile_id NUMBER(10) NOT NULL`, `environment_id NUMBER(10) NOT NULL`, `created_at DATE DEFAULT SYSDATE NOT NULL`, `created_by VARCHAR2(40 CHAR) NOT NULL`, `updated_at DATE`, `updated_by VARCHAR2(40 CHAR)` (colunas de registro, CR-006)

### 6. `tbsss_scripts`
* PK `pk_tbsss_scripts` · UK `uk_tbsss_scr_name (name)`
* **CK:**
  * `ck_tbsss_scr_ptype (param_type IN ('NAMED','POSITIONAL','NONE'))`
  * `ck_tbsss_scr_active`
  * `ck_tbsss_scr_paral (max_parallel_env BETWEEN 1 AND 999)`
  * `ck_tbsss_scr_int (interpreter IN ('python','python3','sh','bash'))` (CR-026: só o nome, procurado no `PATH` do agente quando nem o informado no disparo nem o `#!` existem no servidor, CR-027)
  * `ck_tbsss_scr_path (INSTR(path_file, '..') = 0 AND INSTR(path_file, '//') = 0 AND INSTR(path_file, '\') = 0)` (formato do §8.5, CR-005; desde o CR-023 sem exigir a `/` inicial, porque o caminho pode ser relativo a `[agent] script_base_dir`)
  * `ck_tbsss_scr_tmout (timeout_s IS NULL OR timeout_s > 0)`
  * `ck_tbsss_scr_grp (LENGTH(TRIM(script_group)) > 0)`
  * `ck_tbsss_scr_cat (LENGTH(TRIM(category)) > 0)`
  * `ck_tbsss_scr_stg (LENGTH(TRIM(stage)) > 0)`
  * `ck_tbsss_scr_sort (sort_order BETWEEN 0 AND 99999)` (CR-041)
  * `ck_tbsss_scr_upd` (colunas de registro, CR-006)
* **Colunas:**
  * `id`
  * `name VARCHAR2(60 CHAR) NOT NULL`
  * `description VARCHAR2(200 CHAR)`
  * `script_group VARCHAR2(50 CHAR) NOT NULL`
  * `category VARCHAR2(50 CHAR) NOT NULL`
  * `stage VARCHAR2(50 CHAR) NOT NULL`
  * `interpreter VARCHAR2(100 CHAR) NOT NULL` (CR-026: `python`, `python3`, `sh` ou `bash`; a ordem na execução é o informado no disparo, o `#!` e este, CR-027, §8.5)
  * `path_file VARCHAR2(500 CHAR) NOT NULL` (caminho do script, absoluto ou relativo à pasta base de cada agente, §8.5, CR-005, CR-023)
  * `param_type VARCHAR2(15 CHAR) DEFAULT 'NAMED' NOT NULL`
  * `max_parallel_env NUMBER(3) DEFAULT 1 NOT NULL`
  * `timeout_s NUMBER(7)`
  * `active CHAR(1) DEFAULT 'Y' NOT NULL`
  * `sort_order NUMBER(5) DEFAULT 100 NOT NULL` (CR-041: ordem de exibição em Rodar um script e no disparo, §5.8; o menor aparece primeiro, e o empate vai pelo nome. Entrou na versão 1 pela exceção D-S1, §11.1; o seed não grava a coluna, então o `MERGE` nunca desfaz a ordem escolhida no cadastro)
  * `created_at DATE DEFAULT SYSDATE NOT NULL` (CR-006)
  * `created_by VARCHAR2(40 CHAR) NOT NULL` (CR-006)
  * `updated_at DATE` (CR-006)
  * `updated_by VARCHAR2(40 CHAR)` (CR-006)

### 7. `tbsss_profile_script`
* PK `pk_tbsss_profile_script` · UK `uk_tbsss_pscr_prf_scr (profile_id, script_id)`
* FK `fk_tbsss_pscr_prf → tbsss_profiles(id) ON DELETE CASCADE` (coberta pela UK)
* FK `fk_tbsss_pscr_scr → tbsss_scripts(id) ON DELETE CASCADE` · IX `ix_tbsss_pscr_scr (script_id)`
* CK: `ck_tbsss_pscr_upd` (colunas de registro, CR-006)
* **Colunas:** `id`, `profile_id NUMBER(10) NOT NULL`, `script_id NUMBER(10) NOT NULL`, `created_at DATE DEFAULT SYSDATE NOT NULL`, `created_by VARCHAR2(40 CHAR) NOT NULL`, `updated_at DATE`, `updated_by VARCHAR2(40 CHAR)` (colunas de registro, CR-006)

### 8. `tbsss_script_env` (homologação de script por ambiente)
* PK `pk_tbsss_script_env` · UK `uk_tbsss_senv_scr_env (script_id, environment_id)`
* FK `fk_tbsss_senv_scr → tbsss_scripts(id) ON DELETE CASCADE` (coberta pela UK)
* FK `fk_tbsss_senv_env → tbsss_environments(id) ON DELETE CASCADE` · IX `ix_tbsss_senv_env (environment_id)`
* CK: `ck_tbsss_senv_upd` (colunas de registro, CR-006)
* **Colunas:** `id`, `script_id NUMBER(10) NOT NULL`, `environment_id NUMBER(10) NOT NULL`, `created_at DATE DEFAULT SYSDATE NOT NULL`, `created_by VARCHAR2(40 CHAR) NOT NULL`, `updated_at DATE`, `updated_by VARCHAR2(40 CHAR)` (colunas de registro, CR-006)

### 9. `tbsss_users`
* PK `pk_tbsss_users` · UK `uk_tbsss_usr_login (login)`
* FK `fk_tbsss_usr_prf → tbsss_profiles(id)` · IX `ix_tbsss_usr_prf (profile_id)`
* **CK:**
  * `ck_tbsss_usr_active`
  * `ck_tbsss_usr_login (REGEXP_LIKE(login, '^[a-z0-9._-]{3,30}$'))`
  * `ck_tbsss_usr_att (failed_attempts >= 0)`
  * `ck_tbsss_usr_epoch (session_epoch >= 0)` (CR-008)
  * `ck_tbsss_usr_upd` (colunas de registro, CR-006)
* Trigger extra: `tr_tbsss_usr_bu` (login imutável)
* **Colunas:**
  * `id`
  * `login VARCHAR2(30 CHAR) NOT NULL`
  * `name VARCHAR2(60 CHAR) NOT NULL`
  * `password_hash VARCHAR2(256 CHAR) NOT NULL` (nunca sai da camada de serviço)
  * `profile_id NUMBER(10) NOT NULL`
  * `failed_attempts NUMBER(2) DEFAULT 0 NOT NULL`
  * `locked_until DATE`
  * `last_login_at DATE`
  * `password_changed_at DATE`
  * `session_epoch NUMBER(10) DEFAULT 0 NOT NULL` (CR-008, E2/R-23: época das sessões; incrementada no logout, na troca e na redefinição de senha, na desativação e na troca de perfil, §4.2. O incremento isolado do logout e da troca de senha pelo próprio usuário é rotina técnica e não grava `updated_*`; nas alterações de negócio, vai junto com o `updated_*` delas)
  * `active CHAR(1) DEFAULT 'Y' NOT NULL`
  * `created_at DATE DEFAULT SYSDATE NOT NULL`
  * `created_by VARCHAR2(40 CHAR) NOT NULL` (CR-006)
  * `updated_at DATE` (CR-006)
  * `updated_by VARCHAR2(40 CHAR)` (CR-006)

### 10. `tbsss_parameters`
* PK `pk_tbsss_parameters` · UK `uk_tbsss_prm_code (code)`
* **CK:**
  * `ck_tbsss_prm_ctype (component_type IN ('TEXT','NUMBER','DATE','SELECT','CHECKBOX'))`
  * `ck_tbsss_prm_active`
  * `ck_tbsss_prm_sens (sensitive IN ('Y','N'))`
  * `ck_tbsss_prm_code (REGEXP_LIKE(code, '^[a-z0-9_]{1,100}$'))`
  * `ck_tbsss_prm_flag (param_flag IS NULL OR (REGEXP_LIKE(param_flag, '^-{1,2}[A-Za-z0-9][A-Za-z0-9_-]*$') AND LENGTH(param_flag) <= 100))`
  * `ck_tbsss_prm_upd` (colunas de registro, CR-006)
* **Colunas:**
  * `id`
  * `code VARCHAR2(100 CHAR) NOT NULL`
  * `param_flag VARCHAR2(100 CHAR)` (obrigatória para vínculo não sensível com script `NAMED`; ignorada quando `sensitive = 'Y'`)
  * `label VARCHAR2(60 CHAR) NOT NULL`
  * `description VARCHAR2(150 CHAR)`
  * `component_type VARCHAR2(20 CHAR) NOT NULL`
  * `options_json VARCHAR2(500 CHAR)`
  * `default_value VARCHAR2(100 CHAR)`
  * `validation_regex VARCHAR2(150 CHAR)`
  * `sensitive CHAR(1) DEFAULT 'N' NOT NULL`
  * `active CHAR(1) DEFAULT 'Y' NOT NULL`
  * `created_at DATE DEFAULT SYSDATE NOT NULL` (CR-006)
  * `created_by VARCHAR2(40 CHAR) NOT NULL` (CR-006)
  * `updated_at DATE` (CR-006)
  * `updated_by VARCHAR2(40 CHAR)` (CR-006)

### 11. `tbsss_script_param`
* PK `pk_tbsss_script_param` · UK `uk_tbsss_sprm_scr_prm (script_id, parameter_id)` · UK `uk_tbsss_sprm_scr_ord (script_id, sort_order)`
* FK `fk_tbsss_sprm_scr → tbsss_scripts(id) ON DELETE CASCADE` (coberta pela UK)
* FK `fk_tbsss_sprm_prm → tbsss_parameters(id)` · IX `ix_tbsss_sprm_prm (parameter_id)`
* CK: `ck_tbsss_sprm_req`, `ck_tbsss_sprm_sort_order (sort_order >= 1)`, `ck_tbsss_sprm_upd`
* **Colunas:**
  * `id`
  * `script_id NUMBER(10) NOT NULL`
  * `parameter_id NUMBER(10) NOT NULL`
  * `sort_order NUMBER(3) NOT NULL`
  * `required CHAR(1) DEFAULT 'Y' NOT NULL`
  * `default_value_override VARCHAR2(100 CHAR)`
  * `created_at DATE DEFAULT SYSDATE NOT NULL` (CR-006)
  * `created_by VARCHAR2(40 CHAR) NOT NULL` (CR-006)
  * `updated_at DATE` (CR-006)
  * `updated_by VARCHAR2(40 CHAR)` (CR-006)

### 12. `tbsss_schedules`
* PK `pk_tbsss_schedules`
* **FKs e índices:**
  * FK `fk_tbsss_sch_scr → tbsss_scripts(id)` · IX `ix_tbsss_sch_scr (script_id)`
  * FK `fk_tbsss_sch_usr → tbsss_users(id)` · IX `ix_tbsss_sch_usr (user_id)`
  * FK `fk_tbsss_sch_env → tbsss_environments(name)` · IX `ix_tbsss_sch_env (environment)`
  * Polling: IX `ix_tbsss_sch_next (active, next_run_at, id)` (o `id` atende a paginação por chave do §7.5, CR-007)
* **CK:**
  * `ck_tbsss_sch_rtype (recurrence_type IN ('ONCE','DAILY','WEEKLY','MONTHLY','CRON'))`
  * `ck_tbsss_sch_prio (priority BETWEEN 1 AND 4)`
  * `ck_tbsss_sch_active`
  * `ck_tbsss_sch_day (month_day IS NULL OR month_day BETWEEN 1 AND 31)`
  * `ck_tbsss_sch_time (run_time IS NULL OR REGEXP_LIKE(run_time, '^([01][0-9]|2[0-3]):[0-5][0-9]$'))`
  * `ck_tbsss_sch_wday (week_days IS NULL OR REGEXP_LIKE(week_days, '^[1-7](,[1-7]){0,6}$'))`
  * `ck_tbsss_sch_end (end_date IS NULL OR end_date >= start_date)`
  * `ck_tbsss_sch_pause (pause_reason IS NULL OR pause_reason IN ('USER_INACTIVE','NO_PERMISSION','SCRIPT_INACTIVE','ENVIRONMENT_INACTIVE','INVALID_PARAM','INVALID_CRON','COMPLETED','MANUAL','INTERNAL_ERROR'))` (`INTERNAL_ERROR`: CR-007, R-08)
  * `ck_tbsss_sch_upd` (colunas de registro, CR-006)
  * `ck_tbsss_sch_fields`:
    ```sql
    (recurrence_type = 'ONCE')
    OR (recurrence_type = 'DAILY'  AND run_time IS NOT NULL)
    OR (recurrence_type = 'WEEKLY' AND run_time IS NOT NULL AND week_days IS NOT NULL)
    OR (recurrence_type = 'MONTHLY'  AND run_time IS NOT NULL AND month_day IS NOT NULL)
    OR (recurrence_type = 'CRON'    AND cron_expression IS NOT NULL)
    ```
* **Colunas:**
  * `id`
  * `name VARCHAR2(60 CHAR) NOT NULL`
  * `script_id NUMBER(10) NOT NULL`
  * `environment VARCHAR2(30 CHAR) NOT NULL`
  * `user_id NUMBER(10) NOT NULL`
  * `priority NUMBER(1) DEFAULT 2 NOT NULL`
  * `recurrence_type VARCHAR2(15 CHAR) NOT NULL`
  * `cron_expression VARCHAR2(60 CHAR)`
  * `run_time VARCHAR2(5 CHAR)`
  * `week_days VARCHAR2(20 CHAR)`
  * `month_day NUMBER(2)`
  * `params_json VARCHAR2(4000 CHAR)` (objeto `{"code": "valor"}` com as respostas resolvidas; máximo 4.000 chars / 4.000 bytes UTF-8; §7.6)
  * `start_date DATE NOT NULL`
  * `end_date DATE`
  * `next_run_at DATE NOT NULL`
  * `last_run_at DATE`
  * `last_ticket_id NUMBER(10)` (sem FK, para evitar ciclo)
  * `pause_reason VARCHAR2(30 CHAR)`
  * `active CHAR(1) DEFAULT 'Y' NOT NULL`
  * `created_at DATE DEFAULT SYSDATE NOT NULL`
  * `created_by VARCHAR2(40 CHAR) NOT NULL` (CR-006)
  * `updated_at DATE` (CR-006)
  * `updated_by VARCHAR2(40 CHAR)` (CR-006)
* **Política de exclusão:** agendamentos não são excluídos, apenas desativados.

### 13. `tbsss_tickets`
* PK `pk_tbsss_tickets`
* **FKs e índices:**
  * FK `fk_tbsss_tck_scr → tbsss_scripts(id)` · IX `ix_tbsss_tck_scr (script_id, environment, status)` (cobre a FK e a checagem de teto)
  * FK `fk_tbsss_tck_env → tbsss_environments(name)` · IX `ix_tbsss_tck_env (environment)`
  * FK `fk_tbsss_tck_usr → tbsss_users(login)` · IX `ix_tbsss_tck_usr (requested_by)`
  * FK `fk_tbsss_tck_parent → tbsss_tickets(id) ON DELETE SET NULL` · IX `ix_tbsss_tck_par (parent_ticket_id)`
  * FK `fk_tbsss_tck_sch → tbsss_schedules(id) ON DELETE SET NULL` · IX `ix_tbsss_tck_sch (schedule_id)`
* **Índices baseados em função:**
  * `ix_tbsss_tck_queue (status, environment, priority, GREATEST(scheduled_at, created_at), id, script_id)` (CR-013): a fila por ambiente e prioridade na ordem do início da espera, com o `script_id` para o filtro do teto no próprio índice; também serve às contagens de `RUNNING` por par e ao quadro de fila sem atendente. Substitui o índice só dos `PENDING` por `CASE`, com o qual o Oracle não parava no lote.
  * `ix_tbsss_tck_run ((CASE WHEN status = 'RUNNING' THEN agent_id END))` contém apenas os `RUNNING`
* Retenção e ordem da lista de tickets: IX `ix_tbsss_tck_crt (created_at, id)`. O `id` no índice entrega o desempate de `created_at DESC, id DESC` sem ordenar a tabela inteira; o EXPLAIN com 1 milhão de tickets mostrava `TABLE ACCESS FULL` só com `created_at` (F7.3)
* Histórico (§5.8): IX `ix_tbsss_tck_hist (script_id, created_at)` (CR-007, R-29); as últimas execuções usam também o `ix_tbsss_tck_scr` ou o `ix_tbsss_tck_usr`, conforme o filtro (`docs/explain/TICKETS.md`)
* **Ocorrência do agendamento (CR-007, R-27):** índice **único** baseado em função `ix_tbsss_tck_occur ((CASE WHEN schedule_id IS NOT NULL THEN schedule_id END), (CASE WHEN schedule_id IS NOT NULL THEN scheduled_at END))`. Contém só os tickets de agendamento e impede dois tickets para a mesma ocorrência da mesma regra. A reexecução (§5.5) não herda `schedule_id`, então não entra no índice.
* **CK:**
  * `ck_tbsss_tck_stat (status IN ('PENDING','RUNNING','SUCCESS','FAILED','CANCELLED'))`
  * `ck_tbsss_tck_prio (priority BETWEEN 1 AND 4)`
  * `ck_tbsss_tck_cancreq (cancel_requested IN ('Y','N'))`
  * `ck_tbsss_tck_reason (status_reason IS NULL OR status_reason IN ('EXIT_OK','EXIT_ERROR','KILLED_SIGNAL','TIMEOUT','NODE_OFFLINE','ORPHAN_PROCESS','FENCED','PRECHECK_FAILED','SPAWN_ERROR','SHUTDOWN','CANCEL_USER'))`
  * `ck_tbsss_tck_upd` (colunas de registro, CR-006)
* **Colunas:**
  * `id`
  * `script_id NUMBER(10) NOT NULL`
  * `environment VARCHAR2(30 CHAR) NOT NULL`
  * `requested_by VARCHAR2(30 CHAR) NOT NULL`
  * `source_ip VARCHAR2(45 CHAR)`
  * `agent_id VARCHAR2(30 CHAR)`
  * `process_id NUMBER(10)` (CR-007: comporta PIDs de até 10 dígitos, como no HP-UX)
  * `process_start NUMBER(20)`
  * `script_path VARCHAR2(1000 CHAR)` (CR-023: caminho real executado, gravado pelo agente junto com o PID; acima de 1000 caracteres, só o final, com `...` na frente)
  * `interpreter_path VARCHAR2(1000 CHAR)` (CR-026: o interpretador digitado no disparo, caminho ou nome, gravado pelo nó web na criação; vazio quando não informado)
  * `interpreter_used VARCHAR2(1000 CHAR)` (CR-026: o interpretador executado, o digitado, o do `#!` ou o do cadastro (CR-027), gravado pelo agente junto com o PID, com a mesma regra de tamanho do `script_path`)
  * `status VARCHAR2(15 CHAR) DEFAULT 'PENDING' NOT NULL`
  * `priority NUMBER(1) DEFAULT 2 NOT NULL`
  * `cancel_requested CHAR(1) DEFAULT 'N' NOT NULL`
  * `status_reason VARCHAR2(30 CHAR)`
  * `parent_ticket_id NUMBER(10)`
  * `schedule_id NUMBER(10)`
  * `submitted_params VARCHAR2(4000 CHAR) NOT NULL` (máximo 4.000 chars / 4.000 bytes UTF-8)
  * `return_code NUMBER(6)`
  * `scheduled_at DATE DEFAULT SYSDATE NOT NULL`
  * `started_at DATE`
  * `heartbeat_at DATE`
  * `finished_at DATE`
  * `created_at DATE DEFAULT SYSDATE NOT NULL`
  * `created_by VARCHAR2(40 CHAR) NOT NULL` (CR-006)
  * `updated_at DATE` (CR-006)
  * `updated_by VARCHAR2(40 CHAR)` (CR-006)

### 14. `tbsss_agents`
* PK `pk_tbsss_agents` · UK `uk_tbsss_agt_code (code)`
* CK: `ck_tbsss_agt_stat (status IN ('ACTIVE','STOPPED'))`, `ck_tbsss_agt_upd` (colunas de registro, CR-006)
* **Colunas:**
  * `id`
  * `code VARCHAR2(30 CHAR) NOT NULL` (= `agent_id`)
  * `hostname VARCHAR2(255 CHAR) NOT NULL` (CR-007: comporta um FQDN)
  * `daemon_pid NUMBER(10)` (CR-008, R-13: como `tbsss_tickets.process_id`; PIDs de 9 e 10 dígitos em HP-UX e AIX)
  * `version VARCHAR2(20 CHAR)`
  * `environments VARCHAR2(1000 CHAR)` (CR-007; Etapa 2: retrato da lista efetiva do vínculo, publicado pelo agente; a lista que não caiba é cortada no último nome inteiro, com WARN no log do agente)
  * `platform VARCHAR2(10 CHAR)`, com CK `ck_tbsss_agt_plat (platform IS NULL OR platform IN ('LINUX','UNIX'))`
  * `script_base_dir VARCHAR2(500 CHAR)` (CR-023: pasta base publicada pelo agente no registro, `[storage] script_base_dir` desde o CR-040; nulo sem pasta base)
  * `status VARCHAR2(10 CHAR) DEFAULT 'ACTIVE' NOT NULL`
  * `started_at DATE`
  * `heartbeat_at DATE`
  * `critical_config VARCHAR2(400 CHAR)` (CR-007, R-23: configuração crítica do agente em texto canônico, §8.12)
  * `created_at DATE DEFAULT SYSDATE NOT NULL`
  * `created_by VARCHAR2(40 CHAR) NOT NULL` (CR-006)
  * `updated_at DATE` (CR-006)
  * `updated_by VARCHAR2(40 CHAR)` (CR-006)

### 15. `tbsss_audit`
* PK `pk_tbsss_audit`
* **Índices:**
  * `ix_tbsss_aud_crt (created_at)`
  * `ix_tbsss_aud_ent (entity, entity_id)`
  * `ix_tbsss_aud_actor (actor)`
* **Colunas:**
  * `id`
  * `actor VARCHAR2(40 CHAR) NOT NULL` (login, ou `SYSTEM:<agent_id>`)
  * `source_ip VARCHAR2(45 CHAR)`
  * `action VARCHAR2(30 CHAR) NOT NULL`
  * `entity VARCHAR2(30 CHAR) NOT NULL`
  * `entity_id NUMBER(10)`
  * `detail VARCHAR2(1000 CHAR)`
  * `created_at DATE DEFAULT SYSDATE NOT NULL`
* **Ações:** `LOGIN_OK`, `LOGIN_FAILED`, `LOGIN_LOCKED`, `LOGOUT`, `TICKET_CREATE`, `TICKET_CANCEL`, `TICKET_RERUN`, `CREATE`, `UPDATE`, `DEACTIVATE`, `ACTIVATE` e `DELETE` (só nos Parâmetros Compartilhados, §4.4), `PERM_UPDATE`, `SCHEDULE_PAUSE`, `AGENT_START`, `AGENT_STOP`, `PURGE` (só linhas antigas, CR-030), `AUDIT_EXPORT` (exportação CSV da trilha, F6.1), `SCHEMA_MIGRATE` (migração de versão do esquema, CR-007), `OUTPUT_DOWNLOAD` (download de saída, CR-020a), `UPLOAD_FILE`, `UPLOAD_MKDIR`, `UPLOAD_DOWNLOAD` e `UPLOAD_DELETE` (módulo Upload em disco, Fase 2), `AGENT_ENVS_UPDATE` (agentes do ambiente, Etapa 2), `SETTINGS_UPDATE` (configurações, CR-040), `GROUP_RUN_CREATE`, `GROUP_RUN_CANCEL`, `GROUP_RUN_RESUME` e `GROUP_RUN_FINISH` (execuções de grupo, CR-042). O catálogo é mantido em código (`audit_service.ACTIONS`) e não usa CK, para permitir extensão.
* A tabela não tem FKs intencionalmente: a trilha sobrevive a exclusões.
* **Privilégios (CR-007, D1b):** web com `SELECT` e `INSERT`; agente só com `INSERT`. Nenhuma conta de aplicação tem `UPDATE` nem `DELETE` (a limpeza manual do §11.3 é feita pelo DBA ou pela conta dona do esquema).

### 16. `tbsss_control` (CR-007, D4)
* PK `pk_tbsss_control`
* **CK:**
  * `ck_tbsss_ctl_id (id = 1)`: a tabela tem uma única linha
  * `ck_tbsss_ctl_version (schema_version >= 1)`
* **Colunas:**
  * `id`
  * `schema_version NUMBER(6) NOT NULL` (versão do esquema aplicada; o código espera `sql_ident.SCHEMA_VERSION`)
  * `version_applied_at DATE NOT NULL`
  * `version_applied_by VARCHAR2(40 CHAR) NOT NULL` (`SYSTEM:init_db`)
* Sem colunas de registro (CR-006): a própria linha guarda quem aplicou a versão e quando.
* **Uso:** o `init_db.py` cria a linha e a atualiza a cada migração (§11.1); web e agente leem `schema_version` na subida e recusam versão diferente (§8.12); sem a concessão do purge desde o CR-030.
* **Privilégios:** web e agente com `SELECT`.

### 17. `tbsss_upload_dirs` (Fase 2)
* PK `pk_tbsss_upload_dirs` · UK `uk_tbsss_upl_code (code)`
* IX `ix_tbsss_upl_active (active, code)` (leitura rápida de diretórios ativos pelo Explorer e pelo agente)
* CK: `ck_tbsss_upl_code (REGEXP_LIKE(code, '^[A-Z][A-Z0-9_]+$') AND LENGTH(code) <= 500)`, `ck_tbsss_upl_upl (allow_upload IN ('Y','N'))`, `ck_tbsss_upl_dnl (allow_download IN ('Y','N'))`, `ck_tbsss_upl_del (allow_delete IN ('Y','N'))`, `ck_tbsss_upl_act (active IN ('Y','N'))` e `ck_tbsss_upl_upd` (colunas de registro, CR-006)
* **Colunas:**
  * `id`
  * `code VARCHAR2(500 CHAR) NOT NULL` (identificador POSIX usado em `SSS_UPLOAD_<CODE>_DIR`)
  * `name VARCHAR2(80 CHAR) NOT NULL` (nome de exibição no Explorer)
  * `path VARCHAR2(500 CHAR) NOT NULL` (caminho físico no servidor, sem BLOB e sem vínculo por script)
  * `allow_upload CHAR(1) DEFAULT 'Y' NOT NULL`
  * `allow_download CHAR(1) DEFAULT 'Y' NOT NULL`
  * `allow_delete CHAR(1) DEFAULT 'N' NOT NULL`
  * `active CHAR(1) DEFAULT 'Y' NOT NULL`
  * `created_at DATE DEFAULT SYSDATE NOT NULL`
  * `created_by VARCHAR2(40 CHAR) NOT NULL`
  * `updated_at DATE`
  * `updated_by VARCHAR2(40 CHAR)`
* **Gravação:** cadastro administrativo pela web (`MANAGE_UPLOAD_DIRS`, §5.11), auditado na mesma transação (`CREATE`/`UPDATE`/`DEACTIVATE`). As operações em disco no Explorer (`UPLOAD_FILE`, `UPLOAD_MKDIR`, `UPLOAD_DOWNLOAD`, `UPLOAD_DELETE`) gravam apenas a trilha em `tbsss_audit`, sem conteúdo no banco.
* **Privilégios:** web com `SELECT`, `INSERT` e `UPDATE` (e a sequence `sq_tbsss_upload_dirs`); agente com `SELECT`.

### 18. `tbsss_param_records`
* PK `pk_tbsss_param_records`; índice `ix_tbsss_prc_active (active, sort_order, id)`, sem índice B-tree sobre `group_code`.
* CK `ck_tbsss_prc_grp`, `ck_tbsss_prc_active` e `ck_tbsss_prc_upd`.
* **Colunas:**
  * `id`
  * `group_code VARCHAR2(500 CHAR) NOT NULL`
  * `active CHAR(1) DEFAULT 'Y' NOT NULL`
  * `sort_order NUMBER(10) DEFAULT 0 NOT NULL`
  * `description VARCHAR2(200 CHAR)`
  * `val_01 VARCHAR2(500 CHAR)`
  * `val_02 VARCHAR2(500 CHAR)`
  * `val_03 VARCHAR2(500 CHAR)`
  * `val_04 VARCHAR2(500 CHAR)`
  * `val_05 VARCHAR2(500 CHAR)`
  * `val_06 VARCHAR2(500 CHAR)`
  * `val_07 VARCHAR2(500 CHAR)`
  * `val_08 VARCHAR2(500 CHAR)`
  * `val_09 VARCHAR2(500 CHAR)`
  * `val_10 VARCHAR2(500 CHAR)`
  * `created_at DATE DEFAULT SYSDATE NOT NULL`
  * `created_by VARCHAR2(40 CHAR) NOT NULL`
  * `updated_at DATE`
  * `updated_by VARCHAR2(40 CHAR)`
* **Privilégios:** web com `SELECT`, `INSERT`, `UPDATE`, `DELETE` e `SELECT` na sequence; agente com `SELECT`.

### 19. `tbsss_agent_envs` (Etapa 2)
* Quais agentes atendem cada ambiente (decisões D1 a D7 de 17/12/2026). Vários agentes podem atender o mesmo ambiente e um agente pode atender vários; listas disjuntas entre agentes são recomendadas, não obrigatórias.
* O agente entra pelo código (`agent_code`), sem FK para `tbsss_agents`: o vínculo pode ser criado antes da primeira subida do agente.
* PK `pk_tbsss_agent_envs` · UK `uk_tbsss_aenv_code_env (agent_code, environment_id)`
* FK `fk_tbsss_aenv_env → tbsss_environments(id) ON DELETE CASCADE` · IX `ix_tbsss_aenv_env (environment_id)`
* CK `ck_tbsss_aenv_code (REGEXP_LIKE(agent_code, '^agente[a-z0-9_-]{0,24}$'))`, a mesma regra de nome do agente na subida, e `ck_tbsss_aenv_upd` (colunas de registro, CR-006)
* **Colunas:** `id`, `agent_code VARCHAR2(30 CHAR) NOT NULL`, `environment_id NUMBER(10) NOT NULL`, `created_at DATE DEFAULT SYSDATE NOT NULL`, `created_by VARCHAR2(40 CHAR) NOT NULL`, `updated_at DATE`, `updated_by VARCHAR2(40 CHAR)` (colunas de registro, CR-006)
* A gravação substitui a lista de agentes de um ambiente por diferença (insere e exclui, nunca altera), sob o lock do ambiente, com versão otimista própria (a lista lida) e auditoria na entidade `tbsss_environments`. O ambiente não recebe `updated_*` nessa gravação, para não mudar a versão do formulário de Ambientes.
* **Seed (`ddl_builder.DEFAULT_AGENT_ENVS`, só inclui o que falta):** `agente0001` → `GFPREPROD`; `agente0002` → `CLONE1`, `CLONE2`, `CLONE6` e `CLONE7`.
* **Privilégios:** web com `SELECT`, `INSERT`, `DELETE` e `SELECT` na sequence; agente com `SELECT`.

### 20. `tbsss_settings` (CR-040)
* Valor configurado de cada chave do catálogo de configuração (`sss_config.SCHEMA`), por escopo (decisões D-C1 e D-C2 de 18/12/2026; especificação em `docs/architecture/CR-040-settings-in-database.md`). **Sem linha, vale o padrão do sistema** definido no catálogo: a tabela pode estar vazia.
* O escopo é `GLOBAL`, o código de um agente (`agente*`) ou o nome de uma instância web (`web*`); cada chave tem um escopo fixo no catálogo, sem herança do `GLOBAL`. O escopo entra pelo nome, sem FK para `tbsss_agents`: a linha pode existir antes da primeira subida do processo.
* PK `pk_tbsss_settings` · UK `uk_tbsss_stg_scope_key (scope, setting_key)`
* CK `ck_tbsss_stg_scope (scope = 'GLOBAL' OR REGEXP_LIKE(scope, '^(agente[a-z0-9_-]{0,24}|web[a-z0-9_-]{0,27})$'))`, as mesmas regras de nome do agente e da instância web na subida (`sql_ident.SETTINGS_SCOPE_EXPR`), e `ck_tbsss_stg_upd` (colunas de registro, CR-006)
* Sem FK e sem índice além da PK e da UK.
* **Colunas:** `id`, `scope VARCHAR2(30 CHAR) NOT NULL`, `setting_key VARCHAR2(64 CHAR) NOT NULL`, `setting_value VARCHAR2(1000 CHAR) NOT NULL`, `created_at DATE DEFAULT SYSDATE NOT NULL`, `created_by VARCHAR2(40 CHAR) NOT NULL`, `updated_at DATE`, `updated_by VARCHAR2(40 CHAR)` (colunas de registro, CR-006)
* O valor é gravado em texto, já validado pelo catálogo. Valor vazio não é gravado: voltar ao padrão apaga a linha.
* **Seed:** nenhuma linha.
* **Privilégios:** web com `SELECT`, `INSERT`, `UPDATE`, `DELETE` e `SELECT` na sequence; agente com `SELECT`.
* **Repositório (`contracts/repo_settings.py`, CR-040 C2):** `list(scopes)` (ordem binária de escopo e chave; filtro vazio devolve nada), `save(scope, key, value, expected)` e `delete(scope, key, expected)` ("Voltar ao padrão"). A versão otimista é o valor lido (`None` = sem linha): diferente do atual, `RepoConflict` sem gravar. O mesmo valor não grava nem audita. A linha é travada com `FOR UPDATE WAIT 5`; a inclusão concorrente da mesma chave (UK) também vira `RepoConflict`. Gravação sem ator, escopo fora da CK, chave vazia ou com mais de 64 caracteres e valor vazio ou com mais de 1.000 são recusados com `RepoViolation`. O repositório não conhece o catálogo: a chave e o valor são validados pelo serviço. A auditoria vai na mesma transação, na entidade `tbsss_settings` com `entity_id` nulo.
* **Catálogo e serviço (CR-040 C3):** as chaves, os escopos, os padrões, as faixas e os textos da tela estão em `src/sss/config/settings_catalog.py` (tabela no CR-040 §3, conferida por `test_settings_catalog.py`; vai para o §12.1 na C6). `settings_catalog.validate` é a função única de validação e devolve o texto canônico gravado (inteiro sem zeros à esquerda, `true`/`false`, listas com `, `), de modo que o mesmo valor digitado de outro jeito não regrava. O serviço `admin_settings_service` lista todas as chaves de cada escopo (Global, cada agente conhecido em `tbsss_agents` ou `tbsss_agent_envs` ou com linha, cada nó web com linha e o nó atual), grava com `MANAGE_SETTINGS` e audita `SETTINGS_UPDATE` (§4.4). Lista em branco volta ao padrão; nas demais chaves, em branco é erro.
* **Uso:** só a tela Configurações (§2.4.3, CR-040 C4) grava. Desde a fase C5, o agente e o web leem a tabela (escopo `GLOBAL` e o próprio nome) na subida e a releem sem reiniciar: o agente a cada ciclo, o web com cache de 30 segundos por processo (§8.12 e §12.1). Consultar não audita. O texto canônico tem no máximo 1.000 caracteres, o tamanho da coluna.

### 21. `tbsss_exec_groups` (CR-042)
* Cadastro dos grupos de execução: scripts que rodam em sequência, cada passo como um ticket comum do seu ambiente (decisões D-G1 a D-G8 de 18/12/2026; especificação em `docs/architecture/CR-042-exec-groups.md`). Grupo inativo não é disparado nem retomado; grupo com execução nunca é apagado, só desativado.
* PK `pk_tbsss_exec_groups` · UK `uk_tbsss_egr_name (name)`
* CK `ck_tbsss_egr_active (active IN ('Y', 'N'))` e `ck_tbsss_egr_upd` (colunas de registro, CR-006)
* **Colunas:** `id`, `name VARCHAR2(60 CHAR) NOT NULL`, `description VARCHAR2(400 CHAR)`, `active CHAR(1) DEFAULT 'Y' NOT NULL`, `created_at DATE DEFAULT SYSDATE NOT NULL`, `created_by VARCHAR2(40 CHAR) NOT NULL`, `updated_at DATE`, `updated_by VARCHAR2(40 CHAR)` (colunas de registro, CR-006)
* **Seed:** nenhuma linha.
* **Privilégios:** web com `SELECT`, `INSERT`, `UPDATE`, `DELETE` e `SELECT` na sequence; agente com `SELECT`.
* **Uso:** repositórios `exec_groups` e `group_runs` desde a fase G2 e serviço do cadastro (`admin_exec_groups_service`) desde a G3 (§2.5); a tela do cadastro desde a G4 (Administração > Grupos de Execução, §2.4.3); as telas da operação desde a G5 (Operação > Execuções de Grupos, §5.14).

### 22. `tbsss_exec_group_steps` (CR-042)
* Passos ordenados de cada grupo, numerados de 1 em diante sem buracos: script, ambiente, regra de falha (`STOP` encerra a execução, `CONTINUE` segue para o próximo passo) e respostas fixas, no formato do `params_json` dos agendamentos (§7.6), com o mesmo tratamento dos sigilosos. O mesmo script pode aparecer em mais de um passo.
* PK `pk_tbsss_exec_group_steps` · UK `uk_tbsss_egs_grp_ord (group_id, step_order)`
* FK `fk_tbsss_egs_grp → tbsss_exec_groups(id) ON DELETE CASCADE` (coberta pela UK) · `fk_tbsss_egs_scr → tbsss_scripts(id)` · `fk_tbsss_egs_env → tbsss_environments(name)`
* IX `ix_tbsss_egs_scr (script_id)` · `ix_tbsss_egs_env (environment)`
* CK `ck_tbsss_egs_ord (step_order >= 1)`, `ck_tbsss_egs_fail (on_failure IN ('STOP', 'CONTINUE'))` e `ck_tbsss_egs_upd` (colunas de registro, CR-006)
* **Colunas:** `id`, `group_id NUMBER(10) NOT NULL`, `step_order NUMBER(3) NOT NULL`, `script_id NUMBER(10) NOT NULL`, `environment VARCHAR2(30 CHAR) NOT NULL`, `on_failure VARCHAR2(10 CHAR) DEFAULT 'STOP' NOT NULL`, `params_json VARCHAR2(4000 CHAR)`, `created_at DATE DEFAULT SYSDATE NOT NULL`, `created_by VARCHAR2(40 CHAR) NOT NULL`, `updated_at DATE`, `updated_by VARCHAR2(40 CHAR)` (colunas de registro, CR-006)
* **Seed:** nenhuma linha.
* **Privilégios:** web com `SELECT`, `INSERT`, `UPDATE`, `DELETE` e `SELECT` na sequence; agente com `SELECT`.

### 23. `tbsss_group_runs` (CR-042)
* Execuções de grupo. Uma execução em andamento por grupo (D-G3), garantida pelo índice único funcional `ix_tbsss_grn_run`; a execução é avançada pelo ciclo do orquestrador do agente (D-G2). Estados (D-G7): `RUNNING`; `SUCCESS` só com todos os passos em `SUCCESS`; `FAILED` quando um passo `STOP` falha ou quando todos rodaram e algum `CONTINUE` falhou; `CANCELLED` quando o ticket do passo atual é cancelado. A retomada (D-G6) volta a mesma linha para `RUNNING`.
* PK `pk_tbsss_group_runs`
* FK `fk_tbsss_grn_grp → tbsss_exec_groups(id)` (sem cascata) · `fk_tbsss_grn_usr → tbsss_users(login)`
* IX `ix_tbsss_grn_grp (group_id)` · `ix_tbsss_grn_usr (requested_by)` · `ix_tbsss_grn_crt (created_at, id)` (lista sem ordenar a tabela inteira) · `ix_tbsss_grn_run` **único funcional** `((CASE WHEN status = 'RUNNING' THEN group_id END))` (`sql_ident.FBI_GRN_RUN_EXPR`; a varredura do avanço filtra pela mesma expressão, `FBI_GRN_RUN_GROUP_CASE`)
* CK `ck_tbsss_grn_stat (status IN ('RUNNING','SUCCESS','FAILED','CANCELLED'))`, `ck_tbsss_grn_prio (priority BETWEEN 1 AND 4)`, `ck_tbsss_grn_step (current_step >= 1 AND current_step <= step_count)` e `ck_tbsss_grn_upd` (colunas de registro, CR-006)
* **Colunas:** `id`, `group_id NUMBER(10) NOT NULL`, `status VARCHAR2(15 CHAR) DEFAULT 'RUNNING' NOT NULL`, `priority NUMBER(1) DEFAULT 2 NOT NULL`, `requested_by VARCHAR2(30 CHAR) NOT NULL`, `source_ip VARCHAR2(45 CHAR)`, `current_step NUMBER(3) NOT NULL`, `step_count NUMBER(3) NOT NULL`, `started_at DATE DEFAULT SYSDATE NOT NULL`, `finished_at DATE`, `created_at DATE DEFAULT SYSDATE NOT NULL`, `created_by VARCHAR2(40 CHAR) NOT NULL`, `updated_at DATE`, `updated_by VARCHAR2(40 CHAR)` (colunas de registro, CR-006)
* **Seed:** nenhuma linha.
* **Privilégios:** web com `SELECT`, `INSERT`, `UPDATE` e `SELECT` na sequence (execução nunca é apagada); agente com `SELECT` e `UPDATE` (avanço).

### 24. `tbsss_group_run_steps` (CR-042)
* Passos de cada execução, copiados do cadastro no disparo: script, ambiente, regra de falha e o snapshot compilado (`submitted_params`, no formato de `tbsss_tickets.submitted_params`, com os valores sigilosos; nunca mostrado na tela). A execução nunca relê o cadastro (D-G8). `ticket_id` aponta o ticket atual do passo; na retomada, o ticket novo, ligado ao anterior por `parent_ticket_id`. Os passos seguintes ao retomado voltam a `WAITING` e guardam o ticket anterior até o avanço criar o novo, que também nasce com `parent_ticket_id` igual a ele (D-G10, 18/12/2026). Estados (D-G7): `WAITING` ("Não rodou"), `QUEUED` (ticket criado e não terminado), `SUCCESS`, `FAILED` e `CANCELLED` (copiados do ticket).
* PK `pk_tbsss_group_run_steps` · UK `uk_tbsss_grs_run_ord (run_id, step_order)`
* FK `fk_tbsss_grs_run → tbsss_group_runs(id) ON DELETE CASCADE` (coberta pela UK) · `fk_tbsss_grs_scr → tbsss_scripts(id)` · `fk_tbsss_grs_env → tbsss_environments(name)` · `fk_tbsss_grs_tck → tbsss_tickets(id) ON DELETE SET NULL`
* IX `ix_tbsss_grs_scr (script_id)` · `ix_tbsss_grs_env (environment)` · `ix_tbsss_grs_tck (ticket_id)` (o detalhe do ticket acha o grupo)
* CK `ck_tbsss_grs_ord (step_order >= 1)`, `ck_tbsss_grs_fail (on_failure IN ('STOP', 'CONTINUE'))`, `ck_tbsss_grs_stat (status IN ('WAITING','QUEUED','SUCCESS','FAILED','CANCELLED'))` e `ck_tbsss_grs_upd` (colunas de registro, CR-006)
* **Colunas:** `id`, `run_id NUMBER(10) NOT NULL`, `step_order NUMBER(3) NOT NULL`, `script_id NUMBER(10) NOT NULL`, `environment VARCHAR2(30 CHAR) NOT NULL`, `on_failure VARCHAR2(10 CHAR) NOT NULL`, `submitted_params VARCHAR2(4000 CHAR) NOT NULL`, `ticket_id NUMBER(10)`, `status VARCHAR2(15 CHAR) DEFAULT 'WAITING' NOT NULL`, `created_at DATE DEFAULT SYSDATE NOT NULL`, `created_by VARCHAR2(40 CHAR) NOT NULL`, `updated_at DATE`, `updated_by VARCHAR2(40 CHAR)` (colunas de registro, CR-006)
* **Seed:** nenhuma linha.
* **Privilégios:** web com `SELECT`, `INSERT`, `UPDATE` e `SELECT` na sequence; agente com `SELECT` e `UPDATE` (avanço).

---

## 11. Bootstrap, Seed e Limpeza

### 11.1 `scripts/init_db.py` (idempotente)

* A DDL Oracle 11gR2 é gerada por `init_db.py` a partir do registro de `sql_ident` (§2.7).
* **Fases**, nesta ordem:
  1. sequences;
  2. tabelas sem FK;
  3. PK, UK e CK;
  4. FKs;
  5. índices;
  6. triggers;
  7. seed;
  8. `DBMS_STATS.GATHER_TABLE_STATS` por tabela.
* Cada objeto é verificado em `ALL_OBJECTS`/`ALL_CONSTRAINTS`/`ALL_INDEXES` (filtro por `owner` via bind) antes da criação. Objetos existentes são registrados como `SKIP`.
* **Conexão do `init_db`:** com a conta **dona do esquema** (`--owner-user`, padrão o `owner`), senha lida por `getpass` ou de `SSS_INIT_DB_PASSWORD`, nunca de arquivo nem de argumento. É a única conta com privilégio de DDL (CR-007, D1b).
* **Versão do esquema e migração (CR-007, D4):**
  * base vazia: cria tudo e grava `tbsss_control` com `schema_version = sql_ident.SCHEMA_VERSION`;
  * base com versão menor: **ainda não há mecanismo de migração**; a pasta `src/sss/cli/migrations/` está vazia. O `init_db` só refaz as fases com `SKIP` e não atualiza `tbsss_control`;
  * base com versão maior que a do código: aborta (aplicação mais antiga que o banco);
  * **Corte limpo autorizado (16/12/2026):** a inclusão de `tbsss_param_records` é uma exceção explícita: o esquema consolidado tem 18 tabelas e permanece na versão 1, sem migração. Os seis scripts oficiais representam a recriação limpa; não execute rollback ou recriação de banco compartilhado sem autorização operacional. Mudanças posteriores exigem incremento e migração conforme AGENTS §4.16; o mecanismo de aplicação ainda precisa ser implementado;
  * **Exceção de Agentes por Ambiente (17/12/2026, Etapa 2, D2):** a tabela `tbsss_agent_envs` (§10, tabela 19) entra na instalação limpa consolidada, que passa a ter 19 tabelas, mantendo `SCHEMA_VERSION = 1`, sem migração. Um v1 sem a tabela é incompatível e só é atualizado por recriação limpa autorizada, sem apagar banco compartilhado por este procedimento.
  * **Exceção de Configurações (18/12/2026, CR-040, D-C2):** a tabela `tbsss_settings` (§10, tabela 20) entra na instalação limpa consolidada, que passa a ter 20 tabelas, mantendo `SCHEMA_VERSION = 1`, sem migração. Um v1 sem a tabela é incompatível e só é atualizado por recriação limpa autorizada, sem apagar banco compartilhado por este procedimento.
  * **Exceção dos grupos de execução (18/12/2026, CR-042, D-G1):** as tabelas `tbsss_exec_groups`, `tbsss_exec_group_steps`, `tbsss_group_runs` e `tbsss_group_run_steps` (§10, tabelas 21 a 24) e a funcionalidade `MANAGE_EXEC_GROUPS` entram na instalação limpa consolidada, que passa a ter 24 tabelas, mantendo `SCHEMA_VERSION = 1`, sem migração. Diferente das exceções anteriores, um v1 de 20 tabelas não precisa ser recriado: o script aditivo `docs/sql/04_add_exec_groups_<owner>_<prefixo>.sql` (`ddl_builder.build_exec_groups_add_script`, gerado pelo `generate_sql`) cria só os objetos das tabelas 21 a 24, os comentários e os GRANTs delas, e faz o `MERGE` da funcionalidade e do vínculo com o `ADMINISTRADOR`. Ele não apaga nem altera nada; cada `CREATE`/`ALTER` fica num bloco que ignora só os erros de "já existe" (ORA-00955, ORA-02260, ORA-02261, ORA-02264, ORA-02275 e ORA-01408), então pode rodar de novo; o `99_validate` confere o resultado. Aplicar num banco compartilhado só com autorização operacional. Sem as tabelas, o agente e o web sobem normalmente, porque só conferem a versão do esquema; as telas e o avanço dos grupos (fases G4 a G6) precisam delas.
  * **Funcionalidade dos documentos técnicos (18/12/2026, CR-043, D-M1):** `VIEW_TECH_DOCS` entra no catálogo (20ª funcionalidade), sem tabela nem coluna nova. Os bancos já criados a recebem pelo script aditivo `docs/sql/05_add_view_tech_docs_<owner>_<prefixo>.sql` (`ddl_builder.build_view_tech_docs_add_script`, gerado pelo `generate_sql`): só os dois `MERGE` do seed, o da funcionalidade e o do vínculo com o `ADMINISTRADOR`, reexecutáveis. Nada é apagado, alterado ou concedido. Antes dele, o `99_validate` acusa a falta nas contagens de funcionalidades e de vínculos, e a documentação técnica só abre para o perfil administrador (`is_admin`), que já vê tudo. Aplicar num banco compartilhado só com autorização operacional.
  * **Funcionalidade Entradas de Scripts:** `SCRIPT_INPUT_ACCESS` entra no catálogo (21ª funcionalidade), sem tabela nem coluna nova. Os bancos v1 já criados a recebem pelo script aditivo `docs/sql/06_add_script_input_access_<owner>_<prefixo>.sql` (`ddl_builder.build_script_input_access_add_script`, gerado pelo `generate_sql`): apenas os dois `MERGE` idempotentes da funcionalidade e do vínculo com o `ADMINISTRADOR`. Aplicar num banco compartilhado só com autorização operacional.
  * **Exceção da ordem de exibição dos scripts (18/12/2026, CR-041, D-S1):** a coluna `sort_order` e a CK `ck_tbsss_scr_sort` de `tbsss_scripts` (§10, tabela 6) entram na instalação limpa consolidada, mantendo `SCHEMA_VERSION = 1`, sem migração. Um v1 sem a coluna é incompatível (o `init_db` acusa a divergência e não corrige) e só é atualizado por recriação limpa autorizada (decisão D-S2: no DEV, o ciclo `02_rollback` → `01_deploy` → `99_validate`), sem apagar banco compartilhado por este procedimento.
  * **Exceção de credenciais de ambiente (17/12/2026):** as colunas opcionais `environment_user` e `environment_password_enc` e a CK `ck_tbsss_env_cred` entram na instalação limpa consolidada, mantendo `SCHEMA_VERSION = 1`, sem `m0002` nem executor novo. Isso só é compatível com esquema v1 que contenha essas colunas e a CK. A validação real do esquema detecta a estrutura antiga; não altera tabelas existentes. Atualização de um v1 anterior exige recriação limpa autorizada, sem apagar banco compartilhado por este procedimento.
  * **Nomes em inglês (CR-016a):** entraram direto na versão 1, pela regra acima. O esquema anterior (nomes em português) não convive com o novo: com `<prefixo>controle` no owner (o prefixo do ambiente; `sql_ident.LEGACY_CONTROL_TABLE`), o `init_db` aborta (código 3) e pede o `02_rollback_sss.sql` **da versão anterior** antes. Um esquema antigo com outro prefixo (ex.: `tbsss_controle`) não é detectado. Web e agente do código novo não acham `tbsss_control` num banco antigo e recusam subir (código 15);
  * depois das fases, **conferência do esquema real contra o registro**: colunas (`ALL_TAB_COLUMNS`: presença, `NULLABLE`, `DATA_DEFAULT` e coluna sobrando; tipo e tamanho não são comparados), CKs (`SEARCH_CONDITION`), índices (`ALL_INDEXES`: só existência e unicidade; colunas e expressões não são comparadas) e objetos inválidos (`ALL_OBJECTS.STATUS = 'INVALID'` e `ALL_ERRORS`, inclusive triggers compiladas com erro, que o modo Thin só reporta como aviso). Divergência aborta com a lista; o `init_db` nunca corrige sozinho um objeto existente.
  * **Normalização antes de comparar (CR-008, R-14):** o Oracle devolve os textos reescritos, então a comparação literal acusaria divergência sempre. Os dois lados (o do dicionário e o do registro `sql_ident`) passam pela mesma função `sql_ident.normalize_expression`: remove aspas duplas, converte para maiúsculas fora de literais entre aspas simples, colapsa espaços, tabulações e quebras de linha num espaço, remove espaços junto de `(`, `)`, `,`, `=`, `<>`, `<=`, `>=`, `<` e `>`, tira espaços nas pontas (o `DATA_DEFAULT` costuma vir com espaço ou quebra final) e tira os parênteses mais externos quando envolvem a expressão inteira. CKs de sistema `SYS_C%` cuja condição é só `"<COLUNA>" IS NOT NULL` são ignoradas (repetem o `NULLABLE`). O F7.1 testa a normalização com textos reais do 11gR2.
* **Pastas de trabalho depois de uma recriação (decisão D-S4, 18/12/2026):** os números dos tickets recomeçam em 1, e a pasta de trabalho de um ticket antigo (`var/<agente>/works/ticket_<id>/`, guardada até `work_dir_retention_days`, padrão 365 dias, §8.14) tem o nome da pasta do ticket novo de mesmo número. O agente recusa abrir um ticket numa pasta com estado local de outra execução (`FAILED/SPAWN_ERROR`, "pasta com estado local") e não a apaga sozinho. Por isso, com o SSS parado e antes de subir os agentes, mova as pastas `var/<agente>/works/ticket_*` para uma cópia de segurança (DEPLOYMENT-SERVER §15.2). As pastas de saída e os logs dos tickets não colidem: o caminho deles tem ambiente, script e minuto.
* **Recriação do esquema:** não há opção `--recreate` nesta versão. O CR-007 R-32 define pré-condições, mas não especifica quais objetos ou dados seriam removidos; a opção só poderá ser implementada após essa semântica ser definida nesta seção.
* **Estatísticas (CR-007, R-29):** não são coletadas em tabela vazia (gerariam planos com 0 linhas). O `init_db` (padrão `--stats`) só coleta as tabelas com linhas. O SQL gerado coleta sempre as 13 tabelas que o seed preenche (`tbsss_settings` e as tabelas dos grupos de execução começam vazias e ficam de fora). O `DEPLOYMENT.md` exige o job automático de estatísticas do banco ativo, ou um job próprio, para o esquema.
* **Códigos de saída:** 0 sucesso (inclusive tudo `SKIP`); 1 falha de fase, de conexão ou esquema não descartável sem `--real-schema`; 2 configuração inválida, argumento desconhecido, `--grants-to` inválido, `--admin-login` inválido, senha cancelada no `getpass`, senhas que não coincidem ou fora da política; 3 divergência de esquema ou versão, ou esquema anterior ao CR-016a.
* **Opções:**
  * `--name <processo>` ou `--config <arquivo>` (obrigatório, CR-029): owner e DSN do `[oracle]`; o prefixo é o do ambiente (§9.1);
  * `--real-schema`: obrigatório para aplicar num esquema real (DEV, HML ou PROD). Sem ele, o `init_db` só aceita o esquema descartável dos testes: `SSS_TEST_DSN` e `SSS_TEST_OWNER` (com valor iniciado por `SSS_TEST_`) iguais aos do config e `SSS_TEST_SCHEMA_DISPOSABLE=1`; fora disso, sai com 1 antes de qualquer DDL;
  * `--owner-user <conta>`: a conta dona do esquema para conectar (padrão: o `owner`);
  * `--stats` (padrão) coleta estatísticas no fim, só em tabela com linhas; `--no-stats` não coleta;
  * `--admin-login`, `--admin-name`: administrador inicial (abaixo, decisão 18 B);
  * `--grants-to web=<conta>,agent=<conta>`: o `init_db` só **imprime** os GRANTs por papel (abaixo), não os executa; o `generate_sql` os grava no `01_deploy` e no `03_grants`;
  * `--dry-run` imprime o DDL (com os `COMMENT ON`) sem conectar;
  * `--generate-sql <pasta>`: chama o `generate_sql` com o owner, o prefixo, a pasta e, se informados, `--grants-to`, `--admin-login` e `--admin-name` (não há `--admin-password-hash` aqui);
  * `scripts/generate_sql.py`: `--name`/`--config` (opcionais), `--owner` (padrão `OPENRISOW`), `--prefix`, `--out-dir` (padrão `docs/sql`), `--stdout {deploy,rollback,validate,grants,add_exec_groups,add_view_tech_docs,add_script_input_access}` (imprime um script e não grava), `--grants-to`, `--admin-login`, `--admin-name` e `--admin-password-hash`. Sai com código 2 em argumento ou config inválido;
  * `make sql-env-seed` gera `03_seed_environment_credentials_<owner>_<prefix>.sql` para `SQL_PREFIXES` (padrão `tbsdev_ tbsprd_`), lendo `ENVIRONMENT_SECRETS` (padrão `instance/secrets.cfg`). Exige `[crypto] master_key` e os cinco pares legados completos; cifra as senhas em memória e grava apenas username e tokens `enc1:`. Falta de chave/par falha antes de criar arquivos; o comando não conecta nem executa SQL;
  * **Prefixo no `generate_sql`:** `--prefix` aceita só `tbsdev_` ou `tbsprd_`; outro valor sai com código 2, sem gravar. A precedência é `--prefix`, depois o prefixo do config, depois `sss_config.table_prefix()`, pela mesma regra do §9.1. O `make sql` usa `PREFIX := tbsdev_`;
  * os dois comandos geram scripts SQL puros e autocontidos (`01_deploy_sss_<owner>_<prefixo>.sql` com DDL/DML de seed/estatísticas, `02_rollback_sss_<owner>_<prefixo>.sql` para desinstalação total, `04_add_exec_groups_<owner>_<prefixo>.sql`, o aditivo do CR-042 para os bancos de 20 tabelas, `05_add_view_tech_docs_<owner>_<prefixo>.sql`, o aditivo do CR-043, `06_add_script_input_access_<owner>_<prefixo>.sql`, o aditivo de Entradas de Scripts, e `99_validate_deploy_<owner>_<prefixo>.sql`, só de leitura) para execução direta por DBAs via SQL*Plus em homologação/produção sem execução Python no servidor de banco;
  * **Nome dos arquivos (CR-024):** `<base>_<owner>_<prefixo>.sql`, com o owner em minúsculas e o prefixo sem o `_` final (ex.: owner `OPENRISOW` e prefixo `tbsprd_` geram `01_deploy_sss_openrisow_tbsprd.sql`, `02_rollback_sss_openrisow_tbsprd.sql`, `99_validate_deploy_openrisow_tbsprd.sql` e, com `--grants-to`, `03_grants_sss_openrisow_tbsprd.sql`). Esquemas diferentes ficam lado a lado na mesma pasta; gerar de novo para o mesmo owner e prefixo sobrescreve. O deploy cita o nome do rollback correspondente. Os arquivos versionados em `docs/sql/` são os do PROD (`openrisow`, `tbsprd_`) e os do DEV (`openrisow`, `tbsdev_`) desta máquina, lado a lado.
  * **Só ASCII (decisão 16 A, 30/10/2026):** os scripts gerados não têm byte acima de 127. Os literais com acento saem em `UNISTR('Gest\00E3o ...')`, e comentários e `PROMPT`, sem acento. Assim o SQL*Plus grava o mesmo texto com qualquer `NLS_LANG` do cliente e qualquer conjunto de caracteres do banco (no 3067, o arquivo em UTF-8 lido com `NLS_LANG=...WE8MSWIN1252` gravou `GestÃ£o` no lugar de `Gestão`). O `init_db` pelo driver não passa por isso: o texto vai como Unicode;
  * **Seed de credenciais:** o gerador lê a chave e os valores somente do `secrets.cfg` local, nunca recebe chave/senha por argumento e nunca grava os valores em claro. Os SQL gerados contêm ciphertext, mas exigem a mesma `[crypto] master_key` nos nós DEV e PROD para decifrar os tokens; aplique cada arquivo apenas ao prefixo indicado e depois do deploy dos ambientes padrão. Regerar cria novos tokens aleatórios para as mesmas senhas;
  * não há opção de `DROP` nem `--recreate`, inclusive em DEV. Objetos existentes nunca são removidos automaticamente por `init_db.py`.
* **Seed Completo** via `MERGE` (idempotente):
  * **Funcionalidades e Controle:** catálogo canônico de 21 funcionalidades (§4.3.D) e a linha de `tbsss_control` (versão do esquema e auditoria de versão).
  * **Ambientes Padrão (`tbsss_environments`):** os 5 ambientes homologados (`CLONE2`, `CLONE1`, `CLONE6`, `CLONE7`, `GFPREPROD`), todos com `is_production = 'Y'` (CR-017). A marcação só é gravada na inclusão: o `MERGE` não desfaz uma alteração feita no cadastro.
  * **Agentes por Ambiente (`tbsss_agent_envs`):** `agente0001` → `GFPREPROD`; `agente0002` → `CLONE1`, `CLONE2`, `CLONE6` e `CLONE7` (`ddl_builder.DEFAULT_AGENT_ENVS`).
  * **Gestão de Parâmetros (`tbsss_parameters`):** 19 parâmetros reutilizáveis (`TEXT`, `NUMBER`, `SELECT`).
  * **Catálogo de Scripts Utilitários (`tbsss_scripts`):** 14 rotinas de manipulação de arquivos em Python 3, `sh` e `bash` (`zipar_arquivos`, `descompactar_zip`, `quebrar_arquivo`, `juntar_arquivos`, `converter_encoding`, `substituir_texto`, `remover_duplicadas`, `gerar_hash_arquivo`, `compactar_targz`, `descompactar_targz`, `contar_linhas_arquivo`, `filtrar_linhas`, `ordenar_arquivo`, `limpar_linhas_vazias`). Especificação completa em `docs/UTILITY_SCRIPTS.md`.
  * **Homologação por Ambiente (`tbsss_script_env`):** todas as 14 rotinas homologadas para os 5 ambientes (70 registros).
  * **Parâmetros de Rotinas (`tbsss_script_param`):** 38 vínculos com ordens e valores padrão específicos.
  * **Perfis de Acesso (`tbsss_profiles`):** os 3 perfis padrão (`ADMINISTRADOR`, `OPERADOR`, `CONSULTA`), suas matrizes funcionais (`tbsss_profile_feature`), escopos de ambiente (`tbsss_profile_env`) e a liberação das 14 rotinas para todos os perfis (`tbsss_profile_script`, total de 42 registros).
  * **Usuários de Demonstração e Homologação (`tbsss_users`):** os 3 operadores padrão do UI Freeze (`admin`, `op.prod`, `consulta`) com senha padrão `Sss@Homolog2026!` (hash PBKDF2 com 200.000 iterações). O `MERGE` preserva senhas já trocadas.
  * **Governança de Dados:** `COMMENT ON TABLE` e `COMMENT ON COLUMN` para todas as tabelas e colunas. Saem só no SQL gerado (`01_deploy`) e no `--dry-run`; o `init_db` pelo driver não os aplica. As triggers têm só um cabeçalho de comentário `--` no script.
  * **Atores de Auditoria:** a inclusão grava `created_by = 'SYSTEM:init_db'`; quando o `MERGE` muda uma linha existente, grava `updated_*` com o mesmo ator; uma linha igual ao seed não é tocada (§10, CR-006).
* **Administrador inicial (decisão 18 B, 30/10/2026):** o seed cria sempre os 3 usuários padrão, com a senha inicial do DEPLOYMENT §5.3 (o `admin` no perfil `ADMINISTRADOR`). Com `--admin-login`, o login informado é o administrador inicial (`ddl_builder.seed_users`, a mesma lista no `init_db` e no SQL gerado):
  * `--admin-login admin`: o `admin` recebe a senha informada e, com `--admin-name`, o nome;
  * outro login: o seed cria **mais um** usuário nesse login, no perfil `ADMINISTRADOR`, com o nome de `--admin-name` (padrão "Administrador") e a senha informada; o `admin` fica com a senha inicial, como os demais;
  * a senha vem de `getpass` (duas vezes) ou de `SSS_BOOTSTRAP_ADMIN_PASSWORD` no `init_db`, com a política do §4.2, e de `--admin-password-hash` (hash PBKDF2) no `generate_sql`, sem o qual o usuário novo recebe a senha inicial;
  * o login segue a regra da tela (3 a 30 caracteres `a-z`, `0-9`, `.`, `_`, `-`) e não pode ser `op.prod` nem `consulta`; fora disso, os dois comandos saem com código 2 antes de pedir senha;
  * o `MERGE` nunca troca a senha de um usuário que já existe; nome, perfil e ativo voltam ao do seed.
* **O `MERGE` não remove nada:** perfis e usuários antigos de um banco em uso (ex.: de perfis anteriores a `ADMINISTRADOR`, `OPERADOR` e `CONSULTA`) ficam. A remoção é manual (§11.3).
* **Script SQL de Produção Autônomo:** gerado em `docs/sql/01_deploy_sss_openrisow_tbsprd.sql` para implantação direta via SQL*Plus por DBAs, contendo DDL, comentários de governança, DML de seed completo, coleta de estatísticas pelo otimizador e, quando gerado com as contas dos papéis, os GRANTs da tabela abaixo (os `01_deploy` versionados em `docs/sql/` são de instalações com a conta única, dona do esquema, e não têm GRANT, só o comentário `conta nao informada`), parando no primeiro erro (`WHENEVER SQLERROR EXIT FAILURE ROLLBACK`). Script de desinstalação total em `docs/sql/02_rollback_sss_openrisow_tbsprd.sql`.
  * **Nenhum GRANT a PUBLIC:** `tbsss_users` guarda `password_hash`, e o banco pode ser compartilhado com outros sistemas.
  * **Contas dos papéis:** sem `--grants-to`, o `scripts/generate_sql.py --name`/`--config` usa o `config.ini` e põe os GRANTs só no `01_deploy` (o `init_db --generate-sql` não repassa o config; sem `--grants-to`, sai sem GRANT): web e agente vêm de `[oracle] user` (CR-030: sem o papel purge; CR-032, D8: sem o monitor). Cada conta é validada como identificador Oracle, e `PUBLIC` é recusado.
  * Um papel sem conta, ou cuja conta é a dona do esquema, não recebe GRANT: o owner já tem todos os privilégios, e GRANT para si mesmo falha (ORA-01749). Cada caso fica registrado como comentário no script.
  * Uma instalação antiga que já tenha GRANTs a PUBLIC os perde no rollback (o `DROP TABLE` remove as concessões). Sem rollback, o DBA precisa revogá-los à mão.
* **Validação da implantação (`docs/sql/99_validate_deploy_openrisow_tbsprd.sql`):** gerada com os outros dois scripts, a partir do mesmo registro, com o mesmo owner e prefixo dos outros dois (`--owner`/`--prefix`, senão o config, senão os padrões). Só faz leituras.
  * **Dicionário:** confere, pelos nomes do registro, as tabelas, sequences, triggers habilitadas, constraints habilitadas e índices válidos; e exige zero objetos inválidos e zero GRANTs a PUBLIC.
  * **Dados:** confere a versão do esquema contra `sql_ident.SCHEMA_VERSION` e o mínimo de linhas que o seed grava em cada tabela.
  * Cada verificação sai como "esperado × encontrado" com OK ou FALHA, e cada seção termina com um resumo.
  * As listagens de usuários, scripts, acesso por perfil e GRANTs **nunca** mostram `password_hash`: só se a senha está definida (AGENTS §3.3).

  | Papel | Privilégios no esquema |
  |---|---|
  | web | `SELECT, INSERT, UPDATE` nos cadastros, agendamentos e `tbsss_upload_dirs`; `DELETE` nas associações (`profile_feature`, `profile_env`, `profile_script`, `script_env`, `script_param`) e `SELECT, INSERT, UPDATE, DELETE` em `tbsss_param_records`; `SELECT, INSERT, DELETE` em `tbsss_agent_envs`; `SELECT, INSERT, UPDATE, DELETE` em `tbsss_settings`, `tbsss_exec_groups` e `tbsss_exec_group_steps`; `SELECT, INSERT, UPDATE` em `tbsss_group_runs` e `tbsss_group_run_steps` (CR-042); `SELECT, INSERT, UPDATE` em `tbsss_tickets`; `SELECT, INSERT` em `tbsss_audit`; `SELECT` em `tbsss_agents` e `tbsss_control`; `SELECT` nas sequences que usa, inclusive `sq_tbsss_param_records`, `sq_tbsss_settings` e as quatro dos grupos de execução |
  | agente | `SELECT` nos cadastros, associações, `tbsss_upload_dirs`, `tbsss_param_records`, `tbsss_agent_envs`, `tbsss_settings`, `tbsss_exec_groups` e `tbsss_exec_group_steps`; `SELECT, UPDATE` em `tbsss_schedules`, `tbsss_group_runs` e `tbsss_group_run_steps` (avanço dos grupos, CR-042); `SELECT, INSERT, UPDATE` em `tbsss_tickets` e `tbsss_agents`; `INSERT` em `tbsss_audit`; `SELECT` em `tbsss_control`; `SELECT` nas sequences de tickets, agentes e auditoria |

  O papel agente lê `tbsss_users` inteira, inclusive `password_hash` (o Oracle 11g não tem `GRANT SELECT` por coluna). O risco é aceito no §14 (hash PBKDF2 com 200.000 iterações); restringir por view fica como melhoria (CR-008, R-30).

### 11.2 Esquema e testes

`tests/unit/core/test_db_schema.py` consome o mesmo registro de identificadores do `init_db.py` e falha se qualquer nome expandido com `tbsdev_` ou `tbsprd_` (os dois prefixos de `sql_ident.default_prefix`) ou com o prefixo de pior caso de 8 caracteres (`abcdefg_`) exceder 30 caracteres. Os demais requisitos estão no `AGENTS.md` §7.

### 11.3 Limpeza manual (retenção; CR-030)

O SSS **não apaga nada sozinho no banco**: não há purge automático de tickets nem de auditoria (CR-030). No disco, o agente executa o expurgo periódico automático das pastas `var/<agente>/works/ticket_*` (`[storage] work_dir_retention_days`, padrão 365 dias, Fase 2), das pastas de saída `<output_base_dir>/.../ticket_*` (`[storage] output_retention_days`, padrão 730 dias, Fase 3, §8.14) e dos arquivos de log de execução `<log_base_dir>/<ambiente>/.../ticket_<id>_*.log` (`[storage] log_retention_days`, padrão 730 dias, Fase 4, §8.14). Tickets, auditoria e logs internos da aplicação (`internal/app/`) ficam até limpeza manual ou cron da conta que roda o SSS (sugestão: tickets 180 dias, auditoria 730 dias, logs internos 30 dias).

**Banco (o DBA, ou a conta do SSS quando ela é a dona do esquema).** Os exemplos são do PROD (`openrisow.tbsprd_*`). No DEV, troque `tbsprd_` por `tbsdev_`; troque `openrisow` se o owner for outro. Rode fora do horário de pico; cada bloco apaga em lotes de 1.000, com `COMMIT` por lote:

```sql
-- 1. Tickets terminais com mais de 180 dias. Os logs de execução em disco seguem
--    [storage] log_retention_days (730 dias); o parent_ticket_id dos que ficam vira NULL
--    pela FK (fk_tbsprd_tck_parent, SET NULL).
BEGIN
  LOOP
    DELETE FROM openrisow.tbsprd_tickets
     WHERE created_at < SYSDATE - 180
       AND status IN ('SUCCESS', 'FAILED', 'CANCELLED')
       AND ROWNUM <= 1000;
    EXIT WHEN SQL%ROWCOUNT = 0;
    COMMIT;
  END LOOP;
  COMMIT;
END;
/
-- 2. Auditoria com mais de 730 dias (antes, se quiser guardar, exporte pela tela de Auditoria).
BEGIN
  LOOP
    DELETE FROM openrisow.tbsprd_audit WHERE created_at < SYSDATE - 730 AND ROWNUM <= 1000;
    EXIT WHEN SQL%ROWCOUNT = 0;
    COMMIT;
  END LOOP;
  COMMIT;
END;
/
```

* Só tickets terminais saem: `PENDING` e `RUNNING` nunca. Um agendamento cujo `last_ticket_id` aponte para um ticket apagado continua funcionando: o desdobro trata o ticket como livre (§7.5).
* Para conferir antes, troque `DELETE FROM` por `SELECT COUNT(*) FROM` com o mesmo `WHERE` (sem o `ROWNUM`).
* A auditoria registra quem fez as alterações do sistema; apagá-la é decisão da empresa (CR-007, R-22).
* Perfis e usuários que saíram do seed (§11.1) continuam no banco em uso: o `MERGE` não os remove. Desative-os pela tela ou apague-os à mão, com o mesmo cuidado.

**Arquivos (a conta que roda o SSS, na `<RAIZ>`).** Os logs dos tickets e os logs da aplicação ficam em pastas de minuto `.../AAAA/MM/DD/HH/MI/` abaixo de `[storage] log_base_dir` (padrão `var/logs`, ou `[logging] log_dir` se definido): os de execução em `<ambiente>/<script>/AAAA/MM/DD/HH/MI` (com expurgo automático pelo agente conforme `log_retention_days`, padrão 730 dias) e os da aplicação em `internal/app/<instância>/AAAA/MM/DD/HH/MI`. As pastas de saída em `<output_base_dir>` também têm limpeza automática pelo agente conforme `[storage] output_retention_days` (padrão 730 dias). Para limpeza antecipada ou de logs internos da aplicação:

```bash
cd /portaloptrib/TESHUVA/SSS/<TIPO>/script_scheduling_service
D=30    # dias a guardar para logs internos
# 1. conferir: so lista as pastas de minuto com mais de D dias em internal/app/<instancia>/
find var/logs/internal/app -mindepth 6 -maxdepth 6 -type d -mtime +$D -print
# 2. apagar essas pastas
find var/logs/internal/app -mindepth 6 -maxdepth 6 -type d -mtime +$D -exec rm -rf {} +
# 3. apagar as pastas de ano, mes, dia e hora que ficaram vazias
find var/logs/internal/app -mindepth 2 -type d -empty -delete
```

* Uma pasta de minuto só é criada quando o processo começa a gravar nela, e um ticket nunca roda mais que o tempo máximo (`timeout_s` do script ou `script_timeout_s`, 168 h no padrão). Use `D` maior que esse tempo (com o padrão, mais de 7 dias) para nunca atingir um ticket em andamento.
* **Saída padrão dos processos:** `var/<nome>/logs/<nome>.out` e `var/<nome>/logs/keepalive.log` (`sss-keepalive.sh`) crescem sem limite; no DEV, o `start_local.sh` grava um `var/web0001/logs/server-<data>.log` por subida, e `server.out` é o link para o mais novo (os anteriores ficam). Esvazie com `: > var/<nome>/logs/<nome>.out` quando quiser (o processo continua gravando no mesmo arquivo).
* **Diretórios de Upload (`tbsss_upload_dirs`, Fase 2):** gerenciados pelos operadores via tela `OPERAÇÃO → Upload` (quando `allow_delete = 'Y'`) ou limpeza direta no sistema de arquivos. Eventuais arquivos temporários de um envio interrompido (`.sss_upload_tmp.*`, ocultos na tela) podem ser inspecionados com `find <path> -name '.sss_upload_tmp.*' -mmin +60 -print`.
* **Pacotes de retorno** do `sss-update.sh` (`var/update/<data>/`): apague à mão os que não quiser guardar.
* **Pelo cron**, as mesmas linhas num script da sua conta, por exemplo diário às 02:15: `15 2 * * * cd <RAIZ> && find var/logs/internal/app -mindepth 6 -maxdepth 6 -type d -mtime +30 -exec rm -rf {} + ; find var/logs/internal/app -mindepth 2 -type d -empty -delete`.

---

## 12. Configuração

### 12.1 `instance/<nome>/config.ini` (sem segredos; unidades no nome da chave)

> **CR-040 concluído (configuração no banco, 18/12/2026):** a especificação, agora histórico, está em `docs/architecture/CR-040-settings-in-database.md`. **Desde a fase C6**, os arquivos ficam só com o necessário para subir: no `common.ini`, o `[oracle]` e os caminhos do `[storage]`; no agente, `[app] name`; no web, `[app] name` e `[web] allowed_origins`. O papel do processo vem do prefixo do nome. Os demais ajustes ficam no banco (`tbsss_settings`, tela Administração > Configurações), com a tabela "Chaves no banco" abaixo; sem cadastro, vale o padrão do sistema. No resto deste README, uma chave do banco ainda pode aparecer pelo nome antigo de arquivo (por exemplo, `[agent] python_isolated`, `[agent] extra_path` ou `[logging] level`): o valor vem da chave de mesmo nome na tela (`log_level` no lugar de `[logging] level`). Uma chave dessas escrita no `config.ini` ou no `common.ini` recusa a subida (código 11 no agente, 2 no web), com a mensagem que aponta a tela (decisão D-C3).

**Sem config padrão (CR-029):** todo comando (`run_web`, `run_scheduler`, `health`, `init_db`, `check_env`, os launchers e o `sss-stop.sh`) recebe o processo (`--name <nome>`, ou o nome nos launchers) ou `--config <arquivo>`; sem nenhum dos dois, sai com código 2 e lista os processos de `instance/`. O `generate_sql` aceita os dois, mas também roda sem eles. O owner vem de `--owner`, do config ou do padrão `OPENRISOW`. O prefixo vem de `--prefix`, do config ou do padrão do ambiente (`sss_config.table_prefix()`, pela regra do `[oracle] table_prefix` abaixo), nessa ordem. O `--prefix` só aceita `tbsdev_` ou `tbsprd_`; outro valor sai com código 2, sem gravar nada. Com `--config`/`--name` de um arquivo inválido, também sai com código 2 sem gerar nada (batimento A4). O formato único (um arquivo com `[web]` e `[agent]`) é recusado desde o CR-032 (D4).

**Config por processo (CR-028) e mínimo (CR-026):** um `config.ini` por processo, em `instance/<nome>/`, só com as chaves obrigatórias e as que dependem do servidor. As demais têm padrão (tabela abaixo) e só entram no arquivo quando o valor for outro. O papel vem do prefixo do nome (CR-040 C6, D-C4a), no `sss_config`, no `sss-ctl.sh`, no `sss-keepalive.sh` e no `sss-stop.sh`: `agente*` é o agente e `web*` é o web; outro nome recusa a subida (código 11). O `name` de todo agente **deve iniciar com `agente`** (`agente0001`, `agente_fiscal`) e o de toda instância web **deve iniciar com `web`** (`web0001`, `web0002`). A seção `[agent]` saiu do arquivo: com uma chave que não seja das ignoradas com aviso, recusa a subida; `[web]` no arquivo de um agente também. Com `[app] name`, as pastas de trabalho saem do nome (D5): no agente, `work_dir` = `var/<nome>/works` e `agent_id` = o nome. A pasta de saída (`SSS_OUTPUT_DIR`) e a pasta base dos scripts do agente são sempre as do `[storage]` (`output_base_dir`, padrão `var/outputs`; `script_base_dir`, padrão `scripts_ambiente`), sem o antigo "vazio desliga" (D-C6a); `log_dir` quando omitido herda `[storage] log_base_dir` (padrão `var/logs`, Fase 4), compartilhado entre agentes e web. Em `instance/<pasta>/config.ini`, o `name` precisa ser o nome da pasta: um `instance/agente0002/` copiado sem trocar o `name` é recusado na subida e pelo `sss-stop.sh`. Modelos em `instance/exemplos/`.

**`[agent]` no web e no agente (CR-040 C6):** o `[agent]` parcial do web (só com `misfire_policy`, revisão do CR-028, A1) não existe mais: a `misfire_policy` é uma chave `GLOBAL` do banco, a mesma para agentes e web.

**Banco e armazenamento comuns do servidor (CR-032 D18 + Fase 2):** `[oracle]` e `[storage]` (opcional) ficam num `instance/common.ini` por servidor, na pasta de cima da do `config.ini` (ao lado do `secrets.cfg`), lido pelo web e por todos os agentes do servidor. O arquivo é opcional e só aceita `[oracle]` e `[storage]` (outra seção recusa a subida). Do `[storage]`, ficam só os caminhos (`shared_base_dir`, `output_base_dir`, `log_base_dir` e `script_base_dir`; D-C4b): retenções e tetos de upload no `common.ini` recusam a subida, com a mensagem que cita o `common.ini`. Uma chave escrita no `[oracle]` ou `[storage]` do `config.ini` de um processo vale no lugar da comum; sem o `common.ini`, o `[oracle]` inteiro vai no `config.ini` do processo. O web e o agente registram na subida de onde veio o `[oracle]` (`ambiente da instalação: <TIPO> (<raiz>); [oracle] de <arquivo>`). O pacote leva só o modelo `instance/exemplos/common.ini.example`.

`instance/common.ini`:

```ini
[oracle]
user = sss_app                    ; conta da aplicação (§4.1); com um usuário de banco só, a dona do esquema
dsn = servidor-banco:1521/servico
owner = openrisow

[storage]
shared_base_dir = var/shared      ; base padrão para caminhos relativos em Diretórios de Upload
output_base_dir = var/outputs     ; [Fase 3] diretório base compartilhado de saídas (sobrescrevível por instância)
log_base_dir = var/logs           ; [Fase 4] diretório base compartilhado de logs (sobrescrevível por instância)
script_base_dir = scripts_ambiente ; diretório base compartilhado de scripts
```

`instance/web0001/config.ini`:

```ini
[app]
name = web0001

[web]
allowed_origins = http://sss.empresa.local:8000   ; a URL que o usuário digita (http ou https)
```

**Topologia inicial e vínculo pelo banco (Etapa 2, D6):** a instalação inicial sobe `web0001` e **2 agentes**, `agente0001` e `agente0002`. Os ambientes de cada agente não ficam no `config.ini`: vêm só de `tbsss_agent_envs`, mantida na tela Administração > Agentes por Ambiente (§2.4.3). O seed do `01_deploy` grava o vínculo inicial (`ddl_builder.DEFAULT_AGENT_ENVS`): `agente0001` → `GFPREPROD` (ambientes sem `CLONE`) e `agente0002` → `CLONE1`, `CLONE2`, `CLONE6` e `CLONE7`. O `SSS_AGENTES` do `sss_vars.sh` traz só os códigos dos agentes (padrão `agente0001 agente0002`); o formato antigo `nome:AMBIENTE` é recusado pelo `bin/sss-install.sh` (código 2). O seed, o padrão do instalador e os modelos de `instance/exemplos/` são conferidos por `test_deployment_doc.py`. Ambiente novo é vinculado pela tela, sem reiniciar o agente (releitura a cada ciclo, §8.12 passo 8).

`instance/agente0001/config.ini`:

```ini
[app]
name = agente0001                 ; também o agent_id, único em toda a instalação; o prefixo dá o papel
```

`instance/agente0002/config.ini`:

```ini
[app]
name = agente0002
```

**Mapa de conexões do agente:** a antiga seção `[connection_map]` do `config.ini` é a chave `connection_map` do agente no banco (tela Configurações; formato `origem=destino` separadas por vírgula, cada lado `host:porta`, com host ASCII e porta de 1 a 65535). Origem repetida ou regra malformada é recusada pela validação do catálogo. O mapeamento vale só para o agente do escopo, nos DSNs `host:porta/servico` (o serviço fica intacto), e entra no próximo ticket, sem reiniciar. Não altera o cadastro, a conexão do SSS com o próprio banco nem outros agentes; não há correspondência por DNS, normalização de maiúsculas, substituição em cadeia nem IPv6. A seção no arquivo recusa a subida.

Toda chave é validada por tipo e faixa na inicialização (`sss_config.py`). Chave desconhecida, obrigatória ausente ou fora da faixa interrompe a subida com a chave e o motivo no log. Uma seção sem chave obrigatória (`[logging]`) pode faltar inteira; a seção `[secrets]` antiga só gera aviso (CR-032, D14).

**Chaves de arquivo** (limites inclusivos). "Sim" na coluna Obrigatória quer dizer que a subida é recusada sem ela; as regras são as mesmas em DEV e PROD (CR-032, D11). Sem a chave, vale o Padrão:

| Seção | Chave | Obrigatória | Padrão | Faixa / formato |
|---|---|---|---|---|
| `[app]` | `name` (CR-028, CR-032, Fase 2, CR-040) | sim | — | nome do processo, igual ao da pasta `instance/<nome>/`; o prefixo dá o papel: `agente` no agente (`^agente[a-z0-9_-]{0,24}$`) e `web` no web (`^web[a-z0-9_-]{0,27}$`); diferente de `init_db`, `seed` e `purge`. Dele saem o `agent_id` (o próprio nome), `work_dir` (`var/<nome>/works`), `internal/app/<nome>/` e, quando não escrito, `log_dir` (herda `[storage] log_base_dir`) |
| `[oracle]` | `user` | sim | — | não vazio; pode ser o `owner` (CR-032, D11: ambiente com um usuário de banco só) |
| `[oracle]` | `dsn` | sim | — | não vazio |
| `[oracle]` | `owner` | sim | — | `^[A-Za-z][A-Za-z0-9_]{0,29}$` |
| `[oracle]` | `driver_mode` (F7.0) | não | `auto` | `auto` (Thin → Thick → cx_Oracle), `thin`, `thick`, `cx_oracle` (§2.3) |
| `[oracle]` | `call_timeout_ms` | não | `30000` | 1 a 40.000. O esquema aceita até 3.600.000, mas o teto efetivo é 40.000: com os tempos de saúde fixos, as invariantes I3 e I4 do §8.9 limitam a 40 s (CR-032) |
| `[oracle]` | `table_prefix` | fixa por ambiente (ignorada com aviso) | `tbsdev_` (DEV) ou `tbsprd_` (PROD) | não é configurável; uma linha no `config.ini` só gera aviso. O prefixo vem de `sss_config.table_prefix()` (`sss_config.install_env()`: `SSS_ENV`, senão `SSS_INSTALL_TYPE`, senão a pasta `<TIPO>`); só `PROD` dá `tbsprd_` (HOM e os demais dão `tbsdev_`; §9.1) |
| `[logging]` | `log_dir` (Fase 4) | não | herda `[storage] log_base_dir` | caminho absoluto (normalizado na leitura); se omitida, herda `[storage] log_base_dir` (padrão `var/logs`) |
| `[web]` | `allowed_origins` | sim | — | lista CSV de URLs, validada contra `Origin`/`Referer` |
| `[storage]` | `shared_base_dir` (Fase 2) | não | `var/shared` | diretório base padrão para caminhos relativos em Diretórios de Upload (resolvido contra a raiz quando relativo; §5.11) |
| `[storage]` | `output_base_dir` (Fase 3) | não | `var/outputs` | diretório base compartilhado de saídas (resolvido contra a raiz quando relativo), sobrescrevível no `config.ini` de qualquer instância `web*` ou `agente*` (§8.13); no agente, é sempre a pasta de saída (`SSS_OUTPUT_DIR`), sem sobreposição com `log_dir` e `work_dir` (D-C6a) |
| `[storage]` | `log_base_dir` (Fase 4) | não | `var/logs` | diretório base compartilhado de logs (resolvido contra a raiz quando relativo), sobrescrevível no `config.ini` de qualquer instância `web*` ou `agente*` (§8.10, §13) |
| `[storage]` | `script_base_dir` | não | `scripts_ambiente` | diretório base compartilhado dos scripts (resolvido contra a raiz quando relativo), usado pela Web (`script_files`, §5.12) e pelo agente para os caminhos relativos (CR-023; D-C6a: sem o antigo "vazio aceita só absoluto"); fora das pastas do sistema, das pastas do SSS e da pasta da aplicação (salvo `scripts_ambiente/` e `dev/`) |
| `[storage]` | `input_base_dir` | não | `var/inputs` | diretório base para pastas exclusivas de entrada por script (`<input_base_dir>/script_<id>/`, `0750`, criadas de forma idempotente após o `COMMIT` em `admin_scripts_service.py` via `sss.platform.input_area`; resolvida contra a raiz quando relativa; fora das pastas do sistema, das pastas do SSS e da pasta da aplicação; independente de `tbsss_upload_dirs`; §8.5) |

**Chaves no banco (CR-040, `tbsss_settings`, tela Administração > Configurações):** catálogo em `src/sss/config/settings_catalog.py`, validado por `settings_catalog.validate` na tela, na subida e na releitura (§8.12 passos 6 e 8). Sem cadastro vale o Padrão. A última coluna é onde a chave ficava no arquivo: lá, ela agora recusa a subida.

| Chave | Escopo | Padrão | Faixa / formato | Antes, no arquivo |
|---|---|---|---|---|
| `misfire_policy` | GLOBAL | `RUN_ONCE` | RUN_ONCE ou SKIP | `[agent] misfire_policy` |
| `script_timeout_s` | GLOBAL | `604800` | 1 a 9.999.999 segundos | `[agent] script_timeout_s` |
| `log_dir_min_free_mb` | GLOBAL | `1024` | 0 a 1.048.576 MB (0 desliga) | `[agent] log_dir_min_free_mb` |
| `upload_dirs_max_backups` | GLOBAL | `100` | número inteiro, 1 ou mais | `[agent] upload_dirs_max_backups` |
| `upload_dirs_sync_interval_seconds` | GLOBAL | `30` | número inteiro, 1 ou mais | `[agent] upload_dirs_sync_interval_seconds` |
| `params_max_backups` | GLOBAL | `100` | número inteiro, 1 ou mais | `[agent] params_max_backups` |
| `params_sync_interval_seconds` | GLOBAL | `30` | número inteiro, 1 ou mais | `[agent] params_sync_interval_seconds` |
| `work_dir_retention_days` | GLOBAL | `365` | 1 a 3.650 dias | `[storage] work_dir_retention_days` |
| `output_retention_days` | GLOBAL | `730` | 1 a 3.650 dias | `[storage] output_retention_days` |
| `log_retention_days` | GLOBAL | `730` | 1 a 3.650 dias | `[storage] log_retention_days` |
| `upload_max_size_mb` | GLOBAL | `15360` | 1 a 1.048.576 MB | `[storage] upload_max_size_mb` |
| `script_upload_max_size_mb` | GLOBAL | `1024` | 1 a 1.048.576 MB | `[storage] script_upload_max_size_mb` |
| `log_level` | GLOBAL | `INFO` | DEBUG, INFO, WARN ou ERROR | `[logging] level` |
| `app_log_max_bytes` | GLOBAL | `10485760` | 1.024 a 1.073.741.824 bytes | `[logging] app_log_max_bytes` |
| `max_local_log_size_bytes` | GLOBAL | `52428800` | 1.024 a 10.737.418.240 bytes (só alerta) | `[logging] max_local_log_size_bytes` |
| `session_idle_timeout_s` | GLOBAL | `1800` | 1 a 86.400 segundos | `[web] session_idle_timeout_s` |
| `session_max_hours` | GLOBAL | `12` | 1 a 168 horas | `[web] session_max_hours` |
| `login_max_attempts` | GLOBAL | `5` | 1 a 99 tentativas | `[web] login_max_attempts` |
| `login_lockout_s` | GLOBAL | `900` | 1 a 86.400 segundos | `[web] login_lockout_s` |
| `max_parallel_jobs` | cada agente | `8` | 1 a 999 | `[agent] max_parallel_jobs` |
| `env_passthrough` | cada agente | vazio | nomes separados por vírgula | `[agent] env_passthrough` |
| `python_isolated` | cada agente | `false` | true ou false | `[agent] python_isolated` |
| `child_umask` | cada agente | `0027` | 3 ou 4 dígitos octais, como 0027 ou 022 | `[agent] child_umask` |
| `extra_path` | cada agente | vazio | caminhos absolutos separados por : | `[agent] extra_path` |
| `connection_map` | cada agente | vazio | regras origem=destino separadas por vírgula, cada lado host:porta (porta 1 a 65535) | `[connection_map]` |
| `trusted_proxies` | cada nó web | vazio | endereços separados por vírgula | `[web] trusted_proxies` |

**Derivadas, não são mais chaves (CR-032, D4 e D14; uma linha antiga só gera aviso):** `[agent] agent_id` e `work_dir`, e `[secrets] secrets_file`: o arquivo de segredos é um só por servidor, `instance/secrets.cfg` (na pasta de cima da do `config.ini`); um `secrets.cfg` antigo dentro de `instance/<nome>/` ainda é lido, com aviso para mover. Não existe mais o formato único: um arquivo com `[web]` e `[agent]` (ou sem nenhum dos dois) é recusado. (Na Fase 4, `[logging] log_dir` voltou a ser chave opcional de sobrescrita sobre `[storage] log_base_dir`.)

**Fixas no código desde o CR-032 (uma linha antiga só gera aviso):** `[oracle] pool_min = 1` e `pool_max = 4`; `[agent] schedule_batch_size = 50`, `orchestrator_interval_s = 10`, `cancel_poll_interval_s = 2`, `heartbeat_interval_s = 10`, `fence_timeout_s = 90`, `node_offline_timeout_s = 180`, `kill_grace_s = 5`, `shutdown_mode = TERMINATE`, `shutdown_grace_s = 30`, `misfire_tolerance_s = 300`, `cron_horizon_days = 1461`, `queue_aging_min = 60`, `child_locale = C.UTF-8`; `[web] log_poll_interval_s = 3`, `max_threads = 16` e `socket_timeout_s = 30`. **Retiradas no CR-032, sem efeito:** `[agent] claim_batch_size` e `max_parallel_hard_limit`, e `[oracle] oracle_client_lib_dir` (o Instant Client vem do `ldconfig`/`LD_LIBRARY_PATH`).

**Retiradas no CR-032 (ignoradas com aviso; D7, D8, D11):** `[app] sss_env` (DEV e PROD têm o mesmo comportamento; o ambiente mostrado vem da pasta `<TIPO>`; a única exceção é o prefixo das tabelas, `[oracle] table_prefix` na tabela acima, que segue o ambiente), `[agent] exec_users`, `usuarios_execucao`, `exec_work_dir` e `helper_path` (sem usuário de execução, `sudo` nem helper: os scripts rodam com a conta do agente) e, no `secrets.cfg`, a seção `[monitor]` (o `health.py` usa a conta do processo).

**Retiradas no CR-030 (ignoradas com aviso):** a seção `[retention]` inteira (`purge_user`, `ticket_retention_days`, `audit_retention_days`, `purge_batch_size`, `input_retention_days`) e, em `[logging]`, `app_log_retention_days`, `local_log_retention_days`, `output_retention_days` e `script_work_retention_days`. A limpeza é manual (§11.3).

**Pastas: o processo cria na subida as que faltarem (CR-032, D12 + Fase 3).** O `log_dir` é criado com `0750` pela configuração do log; o agente cria `work_dir` (`0700`), a pasta de saída (`[storage] output_base_dir`) e a pasta base dos scripts (`[storage] script_base_dir`, `0755`), com uma linha `pasta criada` no log para cada uma; o web cria `var/<nome>/tmp` (`0700`) se faltar, com `os.makedirs`: é o temporário de envios multipart acima de 1 MiB (módulo Upload); não tem linha `pasta criada` nem a recusa com código 13. Uma pasta existente que não possa ser usada (arquivo no lugar, sem escrita, pasta do sistema) recusa a subida (código 13), salvo o `script_base_dir`: a falha ao criá-lo só gera WARNING (os tickets com caminho relativo terminam em `PRECHECK_FAILED`, `NOT_FOUND`). Os níveis abaixo delas (ambiente, script, data, ticket) são criados a cada ticket. O `prepare_dirs.py` (CR-026e) saiu no CR-032.

**Pastas no plural (CR-032, 032e, D21):** a pasta derivada do nome do agente `var/<nome>/work` (antes singular) é renomeada na subida para `var/<nome>/works` (`rename`, na mesma partição, sem cópia), só quando a anterior existe e a nova não, gerando a linha `pasta renomeada: work_dir <anterior> -> <nova>`.

**Falha de configuração (web e daemon):**
* A subida é abortada com um registro **CRITICAL** contendo a seção, a chave e o motivo, sem nunca o valor de um segredo.
* O CRITICAL vai para o log da aplicação do minuto atual (§13, `<log_name>` `sss_web` ou `sss_scheduler`, sob `internal/app/<name>/AAAA/MM/DD/HH/MI/`) sempre que o `log_dir` configurado (ou o padrão `[storage] log_base_dir` = `var/logs`) existe e aceita escrita. Falhas repetidas no mesmo minuto e no mesmo processo vão para o mesmo arquivo (sem sufixo `_<n>`). Sem `log_dir` utilizável, vai para o stderr do processo, no mesmo formato do §13.
* No nó web, a requisição recebe a página de erro genérica (500), sem o detalhe.

**Chave que saiu nunca impede a subida** (CR-036, D6 + Fases 2, 3 e 4): toda chave retirada é **ignorada** com um aviso "apague a linha", inclusive as mais antigas (`[app] data_backend`, `[agent] script_owner_uids` e `[agent] ambientes_exigem_hash`), as de retenção (com `[logging] saida_retention_days`) e as seções `[retention]` e `[retencao]` (CR-030), `[agent] interpreters` e `interpretadores` (CR-026), as do CR-032, `[agent] files_dir`, `input_dir`, `entrada_dir`, `script_work_dir`, `[web] input_upload_max_bytes` e `files_upload_max_bytes` (aposentadas na Fase 2), `[oracle] table_prefix`, `output_max_bytes`/`output_max_files` com os nomes antigos `saida_max_bytes`/`saida_max_arquivos` (Fase 3) e `[logging] max_log_size_bytes` (ignorada com aviso da Fase 4, pois os logs ficam em disco compartilhado). A seção `[secrets]` inteira também só gera aviso. Continuam recusadas na subida a chave que foi para o banco (CR-040 C6, `sss_config.migrated_keys()`, tabela "Chaves no banco"), com a tela onde configurar, a chave **renomeada** (§2.8, `sss_config.RENAMED_KEYS`), com o nome novo, para o valor não se perder, a seção renomeada (`[ambiente:<X>]`, hoje `[environment:<X>]`) e qualquer chave desconhecida da seção. Assim, a atualização não derruba um processo com a linha antiga (`sss_config.IGNORED_KEYS` e `IGNORED_SECTIONS`). O aviso (`WARNING ... [action=INICIO] config.ini: chave [agent] interpreters ignorada ...`) vai para o log da aplicação do web e do agente (CR-026f: guardado pelo `load()` e gravado quando o log é configurado); no `health.py`, para o stderr. O histórico das chaves por CR fica nos documentos de `docs/architecture/`.

### 12.2 Launchers

`bin/sss-web.sh` e `bin/sss-scheduler.sh` (Linux/Unix) devem:

* exportar `LD_LIBRARY_PATH` do Instant Client 19 (quando não houver `ldconfig`) e `TZ`. Os valores vêm das variáveis `SSS_IC_DIR` (diretório do Instant Client) e `SSS_TZ` (fuso), definidas pela operação. O `LD_LIBRARY_PATH` só é exportado com `SSS_IC_DIR` definido **e** sem `libclntsh` no `ldconfig -p` (o launcher procura o `ldconfig` no `PATH`, em `/sbin` e em `/usr/sbin`);
* exportar `LANG` e `LC_ALL` com `SSS_LOCALE` (padrão `C.UTF-8`), porque o processo precisa de codificação UTF-8 no sistema de arquivos e no spawn (CR-007, R-17); o processo aborta se ela não for UTF-8 (§8.12). **Nota técnica (CentOS 6):** sistemas legados não possuem `C.UTF-8` no `locale -a`, sendo obrigatório o uso explícito de `en_US.utf8` (`SSS_LOCALE="en_US.utf8"`, `LC_ALL="en_US.utf8"` e `LANG="en_US.utf8"`);
* **isolamento de variáveis de runtime (`instance/env.sh`):** em servidores corporativos com cliente Oracle 12c e Python 3.8 próprios, concentre os exports em `instance/env.sh` (permissão `chmod 600`; modelo em `instance/exemplos/env.sh.example`) em vez de editar scripts em `bin/`, pois `bin/sss-update.sh` substitui `bin/` inteiro e preserva `instance/` (DEPLOYMENT §10.5 e §18.1); `bin/sss-ctl.sh`, `bin/sss-keepalive.sh`, `bin/sss-web.sh` e `bin/sss-scheduler.sh` carregam `instance/env.sh` automaticamente quando presente;
* aplicar `umask 077`;
* recusar a execução como root;
* fazer `exec` do processo Python, para que os sinais cheguem diretamente a ele;
* iniciar **somente** o processo Python do SSS. O `sss-web.sh` faz sempre `exec <python> scripts/run_web.py [opções]` (CR-021e2) e aceita `[<python3[.x]>] [<nome>] [opções]`: o nome do processo vira `--name <nome>` (CR-028) e as opções (`--name`, `--config`, `--host`, `--port`, `--check`) são repassadas ao `run_web.py`, cujo `argparse` recusa as demais. Sem nome nem `--config`, o `run_web.py` sai com código 2 e lista os processos de `instance/` (CR-029); o padrão de endereço é `127.0.0.1:8000`. Outro executável, `web2py.py`, `anyserver.py` ou qualquer outro `.py` é recusado com código 2. Ressalva: um nome sem caminho que segue a regra do nome (`python`, `node`) vira `--name`, e a recusa (código 2) vem do `run_web.py`, por não achar `instance/<nome>/config.ini`. Repassar um comando arbitrário (`exec "$@"` sem essas checagens) é proibido.

* executar a partir da raiz do repositório, qualquer que seja o diretório corrente de quem o chama.
* **atualizar no lugar (CR-028, D10):** `bin/sss-update.sh <pacote> [<SHA256SUMS>]`, com tudo parado, troca só o código (`bin/`, `docs/`, `scripts/`, `src/`, `AGENTS.md`, `README.md`, o `SHA256SUMS` de dentro do pacote e `instance/exemplos/`), preserva `instance/<nome>/`, `var/` e `scripts_ambiente/` e deixa um pacote de retorno em `var/update/<data>/`, aplicado pelo mesmo comando. A extração e o código anterior ficam numa pasta temporária da própria raiz (`.update-<data>/`, mesma partição, para a troca ser por renomeação), apagada no sucesso. Recusa root (1), pacote que não confere ou sem permissão em `var/update/` (2) e um `python` rodando um comando do SSS a partir da pasta (3, conferido pelo caminho físico); falha no meio da troca: código 4, com o código anterior em `.update-<data>/anterior/` (DEPLOYMENT §18).
* **manter no ar sem root (CR-030, P2):** `bin/sss-keepalive.sh web0001:<porta> agente0001 ...`, pelo cron da conta que roda o SSS (`@reboot` e a cada 5 minutos), sobe o processo que não estiver rodando (um Python, `python*` ou o executável do `PYTHON`, com `scripts/run_*.py --name <nome>` na raiz), em segundo plano, e grava uma linha em `var/<nome>/logs/keepalive.log`; a saída do processo vai para `var/<nome>/logs/<nome>.out`. O web precisa da porta: `<nome>:<porta>` atende só em `127.0.0.1`, e `<nome>:<endereço IPv4>:<porta>` (ex.: `web0001:0.0.0.0:18000`, CR-032 D19) atende nesse endereço, para os usuários chegarem direto por HTTP; endereço que não é IPv4 é recusado (código 3). `--pause <nome>` (antes de parar de propósito) e `--resume <nome>`. Recusa root (1), uso inválido (2) e sai com 3 se algum processo não subiu (DEPLOYMENT §10.6).
* **operar uma raiz em um comando (2026-10-30):** `bin/sss-ctl.sh status | stop | start | restart | cron show|install|remove`. Os processos saem do `instance/` da raiz (web: `[web]` sem o `[agent]` de um agente; agente: o resto) e a porta do web, da primeira URL do `[web] allowed_origins` (`http://127.0.0.1:18000` → `web0001:18000`, só local; `SSS_WEB_HOST=<IPv4>` troca o endereço). `stop` pausa todos no keepalive, para os agentes pelo `sss-stop.sh` e o web por `SIGTERM` (pelo `cwd` desta raiz) e espera até 45 s (`SSS_STOP_WAIT_S`); `start` retira a pausa e roda o keepalive; `status` mostra cada processo (no ar com o pid, parado, pausado) e a primeira linha do `health.txt` (`var/<primeiro agente>/logs/health.txt`, com o `health.err` ao lado). `cron` gera o bloco do `crontab` deste tipo (variáveis do ambiente de quem roda, em geral do `sss_vars.sh`: `PYTHON` e a pasta dele no `PATH`, `SSS_TZ`, `ORACLE_HOME`, `SSS_IC_DIR` com `LD_LIBRARY_PATH` igual a ela (sempre, mesmo com o cliente no `ldconfig`), `SSS_LOCALE`; keepalive no `@reboot` e a cada 5 minutos; `health.py` com os avisos em `health.err`), entre `# --- SSS <TIPO> ---` e `# --- fim SSS <TIPO> ---`, `show` só mostra; `install` só age se o bloco do tipo não estiver no `crontab`: aí grava a cópia em `var/crontab_sss/crontab_sss.txt` (`0600`) e a acrescenta (com o bloco já lá, nem a cópia muda, e ela continua sendo a do bloco instalado); `remove` tira só ele. Sem `-u` no `set` (bash 4.1 do CentOS 6). Códigos: 0 ok, 1 root, 2 uso ou configuração (inclusive web sem porta na primeira URL do `allowed_origins`), 3 processo que não subiu ou não parou, ou falha ao gravar o `crontab`.
* **subir pelo nome do processo (CR-028, D7):** `bin/sss-web.sh [<python3[.x]>] web0001 [opções]`, `bin/sss-scheduler.sh agente0001` e `bin/sss-stop.sh agente0001` usam `instance/<nome>/config.ini` (a forma `--config <arquivo>` continua aceita). O nome segue `^[a-z][a-z0-9_-]{0,29}$`; outro texto é recusado com código 2. Os comandos `scripts/run_web.py`, `run_scheduler.py`, `health.py`, `init_db.py`, `generate_sql.py` e `check_env.py` aceitam `--name <nome>`.

O `sss-scheduler.sh` aceita só a linha do daemon: o nome do processo, `--config <arquivo>` ou nada, e faz `exec <python> scripts/run_scheduler.py [--name <nome> | --config <arquivo>]`. Qualquer outro argumento é recusado com código 2. O Python vem da variável `PYTHON` (padrão `python3`) nos dois launchers.

`bin/sss-stop.sh <nome> | --config <config.ini>` (com o nome, `instance/<nome>/config.ini`; sem nada, código 2 com a lista dos processos, CR-029) cria o arquivo `work_dir/sss-<agent_id>.stop` com `0600`, para a parada controlada sem sinal (§8.11), e imprime o caminho. Recusa root. Lê só o `[app] name` (CR-032, D4: o `agent_id` é o nome e o `work_dir` é `var/<nome>/works`; linhas antigas `[agent] agent_id`/`work_dir` são ignoradas, como no agente) com a biblioteca padrão (sem importar a aplicação), com a mesma regra de nome do §12.1 e o `work_dir` existente. O arquivo precisa ter a seção `[agent]`: um config de web sai com código 2. Em qualquer dessas falhas, sai com código 2. O daemon remove o arquivo ao parar.

**Servidor web:** `python scripts/run_web.py [--name <nome> | --config <config.ini>] [--host 127.0.0.1] [--port 8000] [--check]` (CR-021e). Atende em `127.0.0.1` por padrão (os usuários chegam pelo proxy ou por túnel) ou no endereço do `--host` (pelo keepalive, `<nome>:<endereço>:<porta>`, CR-032 D19), com até `[web] max_threads` requisições ao mesmo tempo e `[web] socket_timeout_s` por conexão. `SIGTERM` ou `SIGINT` param de aceitar conexões e esperam as requisições em andamento até `socket_timeout_s`. O endereço `/` responde 303 para `/script_scheduling_service/`, que é a tela inicial (sem sessão, o login), como no web2py. `--check` só confere configuração, segredos e montagem da aplicação, sem abrir a porta, e imprime `CONFIG_OK ambiente=<TIPO>` (CR-032: o nome da pasta acima da raiz); o `--check` não lê o banco. Fora do `--check`, antes de abrir a porta o web lê `tbsss_settings` (escopo `GLOBAL` e o próprio nome, CR-040 C5): valor inválido recusa a subida com CRITICAL e código 11; banco fora do ar não impede a subida (decisão D-C5a): o web sobe com os padrões do sistema, avisa e lê os valores na primeira requisição depois que o banco voltar. Depois, relê no início das requisições, no máximo a cada 30 segundos por processo, e troca a configuração em vigor sem reiniciar (valor inválido mantém o último válido, com WARN). Saída: 0 na parada normal ou no `--check` bem-sucedido, 2 configuração ou segredos inválidos, 3 endereço indisponível, 11 valor inválido em `tbsss_settings`.

**Daemon do agente:** `python scripts/run_scheduler.py [--name <nome> | --config <config.ini>]` (F8.3, CR-028). Com `--name`, lê `instance/<nome>/config.ini`; com `--config`, o arquivo informado; sem nenhum dos dois, sai com código 2 e lista os processos de `instance/` (CR-029: não há config padrão). Assim cabe **mais de um agente no mesmo servidor**, cada um com o seu `instance/<nome>/` e, pelo nome, `agent_id`, `work_dir`, `log_dir` e pastas próprios (a trava de instância é `work_dir/sss-<agent_id>.lock`). Os tempos do `critical_config` precisam ser iguais em todos os agentes (§8.12). Saída: 0 na parada normal, 10 a 19 na falha de um passo da subida, 20 em `REGISTRO_PERDIDO`. O teste com dois agentes reais contra o Oracle (`tests/integration/oracle/test_agents_concurrency.py`, F8.3d) usa essa forma.

**Pacote de implantação (F9.1; sem web2py desde o CR-021f3):** `python tools/package.py [--source <raiz do repositório>] [--out-dir <pasta>] [--build <id>]`, só com a biblioteca padrão. Fica em `tools/` (CR-022b2), fora do pacote que gera. O `package.py` não leva `scripts_ambiente/`.
* **`make package` e `make package-local`:** geram em `./.bkp/pacote_<data>/` (ou `pacote_local_<data>/`) o `sss-<versao>.tar.gz` e, além dele, o `utilitarios.tar.gz` (só `scripts_ambiente/utilitarios/`, sem caches — contendo os 14 scripts únicos pré-cadastrados pelo seed dos SQLs de DEV e PROD mais `sss_context.py`, bastando para uma instalação limpa sem scripts avulsos) e o `sss_vars.sh` (cópia `0600` do primeiro que existir: o de `SSS_VARS=<arquivo>`, o `./sss_vars.sh` da raiz (versionado, sem senhas) ou o de `~/sss_pacote`; sem nenhum, o pacote sai sem ele). Os dois entram no `SHA256SUMS` da pasta. O `make package` grava também o `COMMIT` (o commit empacotado) e o `make package-local`, o `ORIGEM` (de onde veio o pacote); esses dois ficam fora do `SHA256SUMS`.
* Gera `<saida>/sss-<version>.tar.gz` (padrão `<origem>/dist/`; versão `sss_config.SSS_VERSION_BASE`; com `--build <id>`, o commit curto de 7 hex ou `AAMMDDHHMM`, grava `src/sss/BUILD` dentro do pacote, e a aplicação mostra a versão como `<base>+<id>`, até 20 caracteres, no log de subida, na tela Agentes, no rodapé e no `SSS_VERSION` dos scripts; sem o arquivo, como no DEV do repositório, só a base; o `make package` usa o commit e o `make package-local` a data e a hora), com tudo sob `sss-<versao>/` e um `SHA256SUMS` de cada arquivo dentro do pacote, e `<saida>/SHA256SUMS` com o hash do `tar.gz` (`sha256sum -c SHA256SUMS`). O tar é reprodutível: ordem, dono (0), data e modos fixos (`0755` no `bin/`, `0644` nos demais arquivos).
* **Entram (lista de permissão da raiz, CR-022a):** `bin/sss-web.sh`, `bin/sss-scheduler.sh`, `bin/sss-stop.sh`, `bin/sss-update.sh`, `bin/sss-keepalive.sh`, `bin/sss-ctl.sh` (sem `bin/sss-helper` desde o CR-032), `AGENTS.md`, `README.md` e as pastas `docs/`, `instance/` (só `instance/exemplos/` e os `*.example`; um `instance/secrets.cfg` presente entra na conferência e recusa o pacote), `scripts/` (só os involucros, CR-022b8) e `src/` (CR-022b3; desde o CR-022b7 com a camada web, os templates e os estáticos em `src/sss/web/`), todas no topo do pacote, como no repositório. O resto da raiz (`.git`, `Makefile`, `CLAUDE.md`, `dev/`, `input/`, `output/`, `logs/`, `work/`...) é da máquina de desenvolvimento e não entra. De `docs/`, a pasta `docs/homologation/` também fica fora (as evidências, um `.docx` de cerca de 15 MB por rodada, e o manual de homologação do UI Freeze): está no git (CR-033, D3). O servidor web é o `scripts/run_web.py` da própria aplicação; nada do web2py entra (nem pasta de runtime vazia), e `applications/` na origem recusa o pacote.
* **Não entram:** `src/sss/web/controllers/dev.py`, `src/sss/web/templates/dev/`, `dev/`, `src/sss/persistence/fake/`, `instance/config.ini`, `instance/web.env`, `log/`, `logs/`, `work/`, `exec/`, `dist/`, `scripts/logs/`, os testes (`tests/`, fora da lista de permissão desde o CR-022b1; um `scripts/test_*.py` perdido também fica fora), as ferramentas de build (`tools/`, CR-022b2), as pastas de runtime que o web2py criava dentro da aplicação numa cópia antiga (`sessions`, `errors`, `cache`, `databases`, `uploads`, `private`, `cron`, `applications`, `deposit`, `site-packages`), os launchers de DEV e os demais arquivos da raiz.
* **Recusa** (código 1, sem gravar nada) se o pacote tiver um `secrets.cfg` real, `*.pyc`, `__pycache__`, `src/sss/web/controllers/dev.py`, o FAKE (`src/sss/persistence/fake/`), `applications/` na origem, resto do web2py (`gluon/`, `web2py.py`, `anyserver.py` ou `routes.py` na raiz, ou pasta de runtime dele), link simbólico, ou `password`/`cookie_key` com valor em `.ini`, `.cfg`, `.ini.example` ou `.cfg.example` (pelo nome do arquivo). A única exceção é o valor exato `CHANGE_ME` num `secrets.cfg.example` (o modelo fica em `instance/exemplos/`). A mensagem cita arquivo e linha, nunca o valor.
* O `package.py` não grava bytecode (`sys.dont_write_bytecode`), para poder rodar de dentro da própria cópia que empacota (CR-021f3). Uma árvore de desenvolvimento sempre tem `__pycache__` e o `secrets.cfg` local, então o pacote é gerado de uma cópia limpa: `git archive HEAD | tar -x -C <pasta>` e `python <pasta>/tools/package.py --source <pasta>`.

**Sem web2py (CR-021f):** o repositório e o pacote não têm `gluon/`, `web2py.py`, `anyserver.py` nem `routes.py`, e o servidor não cria pastas de runtime (sessão em cookie assinado, erros no log da aplicação). Em HML e PROD:
* só a aplicação `script_scheduling_service` existe, e `/` responde 303 para ela (§12.2);
* `src/sss/web/controllers/dev.py` não é implantado. Um DEV instalado pelo pacote sobe sem ele, e `/dev/...` responde 404.

---

## 13. Observabilidade

* **Pasta de ambiente no topo (CR-009):** todo log fica sob uma pasta de ambiente em `log_dir`: a do ambiente do ticket nos logs de execução dos scripts (obrigatória, §8.4 passo 3) ou `internal` nos logs sem ambiente, os da aplicação. O nome de ambiente `INTERNAL` é reservado (§10, tabela 1).
* **Logs da aplicação (CR-005, D6):**
  * Caminho: **`log_dir/internal/app/<instância>/AAAA/MM/DD/HH/MI/<log_name>_<PID>.log`** (quando o processo não tem `name` configurado, omite `<instância>/`). O `<log_name>` é o do processo: `sss_web` (nó web), `sss_scheduler` (daemon) e `sss_init_db` (CLI, só no modo real: `--dry-run` e `--generate-sql` respondem só na tela; batimento A6). O `<PID>` é o do próprio processo. Ex.: `log_dir/internal/app/web0001/2026/10/16/08/54/sss_web_4321.log`.
  * O arquivo nasce na pasta do minuto em que o processo sobe, pelo relógio local do processo (com o `TZ` do launcher). Cada processo tem o próprio arquivo isolado por `<instância>`, evitando colisão quando web e agentes compartilham `log_base_dir`.
  * **Troca por tamanho:** ao atingir `app_log_max_bytes`, o processo fecha o arquivo e abre um novo na pasta do minuto **atual**. Se já existir um arquivo com o mesmo nome (mesmo minuto e mesmo PID), o novo ganha o sufixo `_<n>`: `sss_web_4321_2.log`.
  * **Sem retenção automática (CR-030):** o processo não apaga nada. As pastas antigas saem na limpeza manual (§11.3).
  * **Falhas do próprio log** (`chmod` ou fechamento do arquivo anterior) não interrompem o processo: viram uma linha `WARNING` no próprio arquivo, com `[action=LOG]`, antes do registro seguinte.
  * O `log_dir` é criado com `0750` se não existir. Pastas criadas com `0750` (todas as que o processo cria: `internal/`, `app/`, ano, mês, dia, hora e minuto) e arquivos com `0640`, com `chmod` explícito, porque o launcher aplica `umask 077`.
  * O servidor web próprio (CR-021e) não grava log de acesso fora do `log_dir`: requisições e erros vão para o log da aplicação `sss_web`, neste padrão; o antigo `httpserver.log` do web2py não existe mais.
  * **Logs de execução dos scripts** ficam em `log_dir/<ambiente>/<pasta do script>/AAAA/MM/DD/HH/MI/ticket_<id>_<PID>.log` (§8.4, passo 3). Nenhum script pode ter a pasta de log `app` (§8.5), regra mantida do CR-005, e nenhum ambiente pode gerar a pasta `internal` (CR-009).
  * Formato: `%(asctime)s %(levelname)s [pid=%(process)d] [agent=<id>] [ticket=<id|->] [action=<CLAIM|SPAWN|HB|...>] %(message)s`, com data ISO local e offset.
* **Níveis:**

  | Nível | Uso |
  |---|---|
  | DEBUG | SQL lógico (nome da operação, sem valores sensíveis) e `argv` mascarado |
  | INFO | Transições de ticket e ciclos |
  | WARN (sai como `WARNING` na linha; `WARN` vale como `[logging] level`) | Pausas, skips, reconexões e *misfire* |
  | ERROR | Falhas de operação, `OWNERSHIP_LOST` |
  | CRITICAL | Fencing e falhas de inicialização |

* Todo `except` registra o código de erro do banco (ORA- no Oracle) e o stack trace em ERROR antes de qualquer `ROLLBACK`. **Exceção (CR-007, R-32):** situações esperadas e tratadas (timeout de lock, deadlock, *call timeout*, perda de corrida com `rowcount = 0` e `SKIP LOCKED`) registram WARN com o código do erro e sem stack trace, para não poluir o log (AGENTS §4.10).
* É proibido registrar senhas, `PADRAO_VALOR_RUN_CONEXAO_BD`, `SSS_ENVIRONMENT_CONNECTION`, `cookie_key`, o conteúdo de `secrets.cfg` e valores de parâmetros sensíveis.
* **Visão operacional:** a tela de agentes (`audit/agents`, `VIEW_AUDIT`) lista `tbsss_agents` com o heartbeat e os tickets `RUNNING` de cada agente e a **pasta base dos scripts** de cada um (CR-023, D7; "Sem pasta base" quando o agente só aceita caminho completo). Interpretadores não aparecem na tela (CR-026: o agente não tem lista própria). É **somente leitura**.
  * **Saúde derivada** da idade do heartbeat, medida pelo relógio do banco (`SYSDATE`), com os limiares do daemon:

    | Saúde | Condição | Exibição |
    |---|---|---|
    | `OK` | idade < `2 × heartbeat_interval_s` | verde, ícone de confirmação |
    | `DELAYED` | idade ≤ `fence_timeout_s` (limite inclusivo) | âmbar, ampulheta |
    | `AT_RISK` | idade ≤ `node_offline_timeout_s` (limite inclusivo) | vermelho, alerta |
    | `OFFLINE` | além disso, sem heartbeat ou com status `STOPPED` | cinza, círculo cortado |

  * Cartões por agente com a idade do heartbeat ("há N s" até 2 min; depois "há N min", "há N h" e "há N dias"; "sem heartbeat" quando não há), lista expansível dos tickets `RUNNING` (com link para o detalhe), legenda dos estados e atualização automática a cada 15 s (fragmento `.load`, que preserva as listas abertas).
  * Cada cartão mostra também a plataforma do agente. Desde o CR-026 não há lista de interpretadores por agente: todo agente atende qualquer interpretador.
* **Quadros de atenção na tela de agentes (CR-007, R-18):**
  * **Fila sem atendente:** tickets `PENDING` vencidos cujo ambiente não é atendido por nenhum agente com saúde `OK` ou `DELAYED` (`tbsss_agents.environments`; CR-026: o interpretador não conta mais). Mostra o ambiente, o interpretador do cadastro, a quantidade e o mais antigo (o menor início da espera, `GREATEST(scheduled_at, created_at)`; CR-013). A consulta lê só `ix_tbsss_tck_queue` e agrupa por script antes do join com o catálogo. O interpretador mostrado é o do cadastro (`tbsss_scripts.interpreter`, por join), só para agrupar a exibição (CR-026: a seleção de candidatos não o usa, §8.2); `submitted_params` nunca é lido. A consulta usa as expressões de `ix_tbsss_tck_queue` (`PENDING` vencidos) e agrupa por `t.environment, s.interpreter`; o ambiente é comparado em Python com os agentes saudáveis.
  * **Rodando sem PID:** tickets `RUNNING` com `process_id` nulo há mais de 2 minutos (o agente reservou e não iniciou). A consulta usa a expressão de `ix_tbsss_tck_run` e devolve só `id`, `script_id`, `environment`, `agent_id` e `started_at`, sem LOB (CR-008, R-15).
  * **Configuração divergente:** agentes ativos com `critical_config` diferente entre si ou dos valores do nó web (§8.12).
  * Os quadros só aparecem quando há algo a mostrar e ficam no topo da tela.
  * `critical_config` do nó web: `sss_config.critical_config(cfg)`, com `call` em segundos (`call_timeout_s`, arredondado para cima), igual ao texto do agente (§8.12).
* **Monitoração externa (CR-007, R-18):** `scripts/health.py` (F9.1) roda, com a conta e os segredos do processo do `--name` (web ou agente; CR-032, D8: sem papel monitor; só leituras, nas tabelas que essas contas já leem, §11.1), as consultas de saúde e devolve o código no padrão Nagios (0 OK, 1 WARNING, 2 CRITICAL, 3 UNKNOWN), com uma linha por problema. Verifica: agente `ACTIVE` sem heartbeat além de `node_offline_timeout_s`; ambiente ativo sem nenhum agente saudável; os três quadros acima; fila `PENDING` vencida acima de um limite; versão do esquema (§11.1). Os limites são argumentos com padrão, e o `DEPLOYMENT.md` traz o exemplo de agendamento no monitoramento corporativo.
  * **Uso (F9.1):** `python scripts/health.py --name <nome> | --config <config.ini> [--no-pid-min 2] [--queue-warn 500] [--queue-crit 5000] [--wait-warn-min 30] [--wait-crit-min 120]`. Todas as verificações usam um único `db_now()`. As consultas ficam em `src/sss/persistence/oracle/health.py` (fora da camada web), que também fornece à tela de agentes o SQL da fila sem atendente e do rodando sem PID: a tela e o monitoramento não divergem. Nenhum LOB é lido, e o plano não varre `tbsss_tickets` (`ix_tbsss_tck_queue`, `ix_tbsss_tck_run`); a auditoria não é lida.

    | Verificação | Nível |
    |---|---|
    | Versão do esquema diferente da do código (§11.1) | CRITICAL |
    | Agente `ACTIVE` sem heartbeat além de `node_offline_timeout_s` (ou sem heartbeat) | CRITICAL |
    | Agente `ACTIVE` em risco (heartbeat além de `fence_timeout_s`) | WARNING |
    | Ambiente ativo sem nenhum agente `OK` ou `DELAYED` que o atenda | CRITICAL |
    | Fila sem atendente, por ambiente e interpretador do cadastro (o quadro da tela de agentes) | CRITICAL |
    | `PENDING` vencidos ≥ `--queue-warn`/`--queue-crit`, ou espera máxima ≥ `--wait-warn-min`/`--wait-crit-min` | WARNING / CRITICAL |
    | Ticket `RUNNING` sem PID há mais de `--no-pid-min` minutos | WARNING |
    | Agente ativo com `critical_config` diferente do `config.ini` local (§8.12) | WARNING |

  * **Saída:** a primeira linha é `SSS <OK|WARNING|CRITICAL|UNKNOWN> - <n> problema(s) | healthy_agents=<n> overdue_queue=<n>;<warn>;<crit> max_wait_min=<n>;<warn>;<crit>`, seguida de uma linha `<NÍVEL>: <problema>` por problema, os críticos primeiro. O código é o pior nível encontrado. Arquivo de configuração ou segredos inválidos, falha de conexão e erro de banco dão UNKNOWN (3), com uma linha só. Sem `--name` nem `--config`, o `argparse` sai com código 2 e a mensagem de uso no stderr, sem a linha do plugin. O `health.py` não grava log em arquivo, nem com a configuração inválida (CR-033, D7): a saída do plugin fica registrada pelo monitoramento (no cron, o `health.txt`, DEPLOYMENT §4.0).
* **Painel inicial** (`default/index`), com cartões por permissão e sem repetir o menu nem um atalho de disparo (CR-017b):
  * contagem por status dos tickets criados nas últimas 24 h e meus últimos 5 tickets (quem consulta tickets, no escopo da lista);
  * próximos 5 agendamentos ativos (`MANAGE_SCHEDULES`);
  * saúde dos agentes (`VIEW_AUDIT`).

---

## 14. Riscos Residuais Aceitos

| Risco | Mitigação vigente |
|---|---|
| Tela exposta na rede por HTTP (CR-032, D19, aceito pelo responsável em 2026-10-28): com `<nome>:0.0.0.0:<porta>` no keepalive, os usuários entram direto pela porta do servidor, sem HTTPS; a senha e o cookie de sessão trafegam sem criptografia na rede interna | Rede interna da empresa; senha com política e bloqueio por tentativas (§4.2); `allowed_origins`, CSRF e checagem de origem continuam; o padrão do keepalive segue `127.0.0.1` |
| Uma conta só de sistema operacional (CR-032, D7, aceito pelo responsável em 2026-10-27): o script roda com a conta do agente e consegue ler o `secrets.cfg`, incluindo `[crypto] master_key`, os logs e o `/proc/<pid>/environ` do agente e dos outros scripts, de qualquer ambiente; o processo do agente decifra credenciais de ambiente em memória | Servidor restrito, sem login interativo nessa conta; scripts homologados no catálogo, com conteúdo e versão controlados pelo ambiente; o ambiente do filho é montado do zero (§8.6) e as pastas do SSS são `0700`/`0750`. A cifra `enc1:` protege contra leitura isolada da tabela, não contra comprometimento da conta do SSS. O usuário de execução por ambiente (CR-007, D1) saiu porque o ambiente não tem root para criar usuários nem regras de `sudo` |
| Argumentos visíveis em `ps`/lista de processos | Parâmetros `sensitive = 'Y'` não entram em `argv`; vão exclusivamente em memória via `SSS_PARAM_<CODE_UPPER>` em `child_env` (§8.6). Proibição de cadastrar credencial de ambiente em parâmetro; restante da proteção via conta do agente (risco `/proc/<pid>/environ` já aceito acima) |
| Script que faça `setsid`/double-fork escapa do `killpg` | Homologação do script no catálogo; política de revisão de código; o processo fugido fica com a conta do agente (CR-032), e os netos que ficam no grupo são encerrados sempre (§8.7, R-02) |
| Conteúdo e versão do script sob controle do ambiente (CR-011): sem hash nem conferência de dono, um arquivo alterado no disco, ou um link simbólico trocado por quem grava na pasta dele, executa o novo conteúdo sem aviso | O arquivo real não pode ser gravável por grupo nem por outros, nem ficar nas pastas do sistema ou do SSS (§8.5); o script roda com a conta do agente, nunca como root (CR-032); a gestão de versões e de permissões dos scripts é do ambiente |
| Interpretador escolhido no disparo e `#!` (CR-025, CR-026 e CR-027, aceitos em 2026-10-26 e 2026-10-27): quem tem `EXEC_SCRIPT` escolhe o executável que roda o script (o digitado vence o `#!`, CR-027), inclusive um que não seja interpretador; o script pode rodar numa versão errada; quem edita a primeira linha troca o interpretador sem passar pelo cadastro; um servidor sem nenhum interpretador possível pega o ticket e falha; no cadastro, `python` e `python3` servem um ao outro, e um script feito para o Python 2 pode rodar no 3 (ou o contrário) (§8.5) | O digitado no snapshot, em `interpreter_path` e na auditoria do disparo, o usado em `interpreter_used` e no log; conferência mínima (existe e é executável); Python isolado (`-I` ou `-E -s`); execução com a conta do agente, nunca como root (CR-032, D7); o perfil decide quem tem `EXEC_SCRIPT` |
| Interpretador numa pasta gravável pelos scripts (CR-026f, aceito pelo responsável pelo produto em 2026-10-26): o agente não recusa um `#!` ou um interpretador digitado em `output_dir` ou outra pasta do SSS; um script poderia trocar esse executável para a execução seguinte (§8.5) | Os scripts continuam recusados nessas pastas (`SSS_DIR`); o interpretador usado fica em `interpreter_used` e no log do ticket; quem cadastra e quem dispara são perfis controlados; as pastas por ticket são `0700` |
| Granularidade fina "perfil × script × ambiente" | Não suportada; a intersecção `profile_env ∩ script_env` atende ao escopo atual |
| Semântica de horário de verão | Horário de parede do servidor Oracle (§7.1), com o pré-requisito de banco sem horário de verão (D3). Se ele não for cumprido: com `SKIP`, a ocorrência que cai no avanço do relógio é perdida; o recuo atrasa a regra pelo tamanho do recuo; a detecção de nó offline é suspensa pela trava de salto de relógio (§8.8) |
| Lacunas em sequences | Aceitas por design |
| Segredos curtos conhecidos podem ocultar trechos comuns nos logs (§4.1) | O mascaramento prioriza a proteção do segredo; a política de senha e o mínimo de parâmetros sensíveis continuam aplicáveis (§4.2 e §6.2) |
| Senha de ambiente cifrada no banco é desconhecida pelo processo web: se impressa isoladamente por um script, não pode ser identificada por comparação | Somente o agente decifra a senha; scripts não devem imprimir credenciais. O web mascara os segredos que conhece e conexões reconhecíveis (§8.10) |
| Bloqueio simulado de login inexistente fica na memória de cada processo web (§4.2) | Mensagem genérica e hash fictício; o bloqueio real das contas existentes fica no banco e vale para todos os nós |
| Sessão aberta continua válida depois de um bloqueio por falhas de terceiros (§4.2) | O bloqueio impede novos logins; o administrador pode desativar o usuário ou redefinir a senha, o que revoga as sessões na hora (`session_epoch`, CR-008 E2), e toda sessão expira em `session_max_hours` |
| Papel agente lê `tbsss_users.password_hash` (§11.1; o 11g não tem `GRANT SELECT` por coluna) | Hash PBKDF2-SHA256 com 200.000 iterações e salt; o servidor do agente é restrito; restringir por view fica como melhoria (CR-008, R-30) |
| Processo "talvez iniciado" (`.sss_spawn` sem `.sss_proc`) em Unix sem `/proc/<pid>/cwd` nem `pwdx` não é encerrado automaticamente (§8.7) | WARN e `ORPHAN_PROCESS`; a janela é de microssegundos (entre o `Popen` e a gravação do `.sss_proc`) |
| Sair em um navegador encerra todas as sessões do mesmo usuário (§4.2) | Consequência declarada da revogação por `session_epoch` (CR-008, E2) |
| Tempos de fencing diferentes entre agentes anulam a garantia do §8.9 | Conferência automática de `critical_config` entre os agentes (recusa na subida, ERROR no ciclo e quadro na tela de agentes, §8.12, R-23), além das invariantes I1 a I4 |
| Conteúdo da pasta de saída sem mascaramento (CR-012 / Fase 3, §8.13): um segredo gravado pelo script em `SSS_OUTPUT_DIR` fica disponível em disco e pode ser baixado | Escrito pelo próprio script; download só para quem lê o log do ticket ou tem `DOWNLOAD_OUTPUT`; homologação e revisão do script |
| Saídas em disco compartilhado (Fase 3): montagem ausente no servidor web torna a navegação e o download temporariamente indisponíveis | Aviso claro na tela `OPERAÇÃO → Saídas` sem erro 500; retenção automática de `output_retention_days` (tela Configurações, CR-040; padrão 730 dias) e limpeza periódica pelo agente (§8.14) |
| A pasta de trabalho (`works`) permanece no disco do agente até o expurgo por retenção (`work_dir_retention_days`, padrão 365 dias) | Expurgo automático periódico (`executor.purge_expired_work_dirs`, §8.14); sem trava de claim |
| Arquivo de log em disco com `0600` (Fase 4) | Escrito diretamente pelo script; mascaramento em tempo real na leitura/download Web (`masking.ticket_masker`); arquivo do usuário do agente (`0600`) com expurgo automático (`log_retention_days = 730`, §8.14) |
| Processo órfão com identidade desconhecida (Unix sem leitura de identidade) não é encerrado automaticamente (§8.12) | WARN `ORFAO_SEM_IDENTIDADE` para intervenção; o ticket é finalizado `ORPHAN_PROCESS` |
| Script que escreve log sem parar (§8.10): desde o CR-036 (D1) o teto do log local só alerta, e um script pode encher o `log_dir` | `log_dir` em partição própria ou compartilhada com alerta de uso (`DEPLOYMENT.md` §4.3), claim suspenso com pouco espaço livre (`log_dir_min_free_mb`, CR-008 R-25; só segura os tickets novos), WARNING `log local acima de <n> MB` para monitoramento e expurgo periódico (`log_retention_days`, padrão 730 dias) |
| Diretórios de Upload (`tbsss_upload_dirs`, Fase 2) e Entradas de Scripts (`<input_base_dir>/script_<id>/`, §5.10.1) em disco sem limpeza automática: envios pelas telas vão até `upload_max_size_mb` (tela Configurações, 15 GiB padrão) | partição própria com alerta de uso (DEPLOYMENT §4.3 e §19); controle por `ALLOW_DELETE` (Upload) / RBAC `SCRIPT_INPUT_ACCESS` + escopo de scripts (Entradas de Scripts) e limpeza operacional |
| Regex gravada antes do CR-007 fora do subconjunto seguro (§6.2) | Continua valendo até a próxima gravação do parâmetro, que exige a correção; a revisão dos parâmetros com regex faz parte da implantação do CR-007 |
| Logs em disco compartilhado (Fase 4): montagem ausente no servidor web torna leitura/download de logs temporariamente indisponíveis | Aviso claro na tela do ticket sem erro 500; retenção automática de `log_retention_days` (tela Configurações, CR-040; padrão 730 dias) e limpeza periódica pelo agente (§8.14) |
| Host do agente fora do ar sem religar: o startup check não roda e um processo que tenha sobrevivido nele não é encerrado | O ticket vira `NODE_OFFLINE`; a operação recupera o host antes de religá-lo, e o startup check limpa na religação |

## 15. Diagramas

### 15.1 Arquitetura

```mermaid
flowchart LR
    pessoa["Usuário"]
    browser["Navegador"]

    subgraph web["Nós Web (1..N)"]
        wsgi["Servidor web próprio / WSGI"]
        controllers["Controllers"]
        services["Services e regras de negócio<br/>RBAC, validação e compilação"]
        factory["repo_factory"]
        ui_repos["Contratos e repositórios da UI<br/>Oracle"]
        browser --> wsgi --> controllers --> services --> factory --> ui_repos
    end

    subgraph agente["Agentes Scheduler (1..N por servidor executor)"]
        entry["run_scheduler.py"]
        loop["scheduler_loop.py<br/>desdobro, claim e monitoramento"]
        batch["Repositórios batch Oracle<br/>agenda, fila e log"]
        executor["executor.py"]
        guards["path_guard.py<br/>env_builder.py"]
        platform["plataforma POSIX<br/>spawn e encerramento"]
        script["Script homologado<br/>conta do agente (CR-032)"]
        execution_log["Log de execução em disco compartilhado"]
        entry --> loop
        loop --> batch
        loop --> executor --> guards --> platform
        platform --> script
        script --> execution_log
        loop --> execution_log
    end

    oracle[("Oracle Database<br/>estado, tickets, agenda,<br/>auditoria")]
    pessoa --> browser --> wsgi
    ui_repos --> oracle
    batch --> oracle
```

Os nós Web e os agentes são processos separados. O daemon é iniciado exclusivamente por `run_scheduler.py`; o nó Web não inicia nem sinaliza processos executados. Web e agentes usam sempre o Oracle, também no DEV. O `FAKE` só existe quando um teste o injeta (`repo_factory.configure`), e só onde há a pasta `dev/`; nunca é backend do DEV. Cada agente tem o seu `instance/<nome>/` e a sua trava de instância, então cabem vários no mesmo servidor.

### 15.2 Fluxo de criação e execução de um ticket

```mermaid
flowchart TD
    start["Solicitação manual na UI<br/>ou ocorrência de agendamento"]
    manual{"Origem manual?"}
    authorize["Validar sessão, RBAC,<br/>script e ambiente"]
    manual_ticket["Criar ticket e snapshot<br/>imutável das respostas e do argv"]
    schedule["Agente desdobra ocorrência<br/>e cria ticket com snapshot"]
    pending["Ticket PENDING<br/>aguarda scheduled_at"]
    select["Agente seleciona candidato<br/>do ambiente que atende"]
    claim["Claim transacional:<br/>lock, checagem de limite<br/>e transição condicional"]
    claimed{"Claim confirmado?"}
    precheck["Validar snapshot, caminho,<br/>interpretador e arquivo"]
    valid{"Pré-validação aprovada?"}
    spawn["Iniciar pelo mecanismo POSIX<br/>com a conta do agente"]
    spawned{"Spawn concluído?"}
    monitor["Monitorar processo:<br/>heartbeat, cancelamento e timeout"]
    finish["Encerrar grupo, flush final<br/>e finalizar ticket"]
    precheck_failed["Finalizar como FAILED<br/>PRECHECK_FAILED"]
    spawn_failed["Finalizar como FAILED<br/>SPAWN_ERROR"]
    terminal["Ticket em estado terminal"]
    wait["Aguardar próximo ciclo<br/>ou nova tentativa conforme estado"]

    start --> manual
    manual -- "Sim" --> authorize --> manual_ticket --> pending
    manual -- "Não" --> schedule --> pending
    pending --> select --> claim --> claimed
    claimed -- "Não" --> wait
    claimed -- "Sim" --> precheck --> valid
    valid -- "Não" --> precheck_failed --> terminal
    valid -- "Sim" --> spawn --> spawned
    spawned -- "Não" --> spawn_failed --> terminal
    spawned -- "Sim" --> monitor --> finish --> terminal
```
