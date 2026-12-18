# CR-043: documentos Markdown em HTML na tela

| Campo | Valor |
|---|---|
| Status | **Encerrado** em 2026-12-18: fases M0 (este documento), M1 (código), P5 (aditivo no DEV do GFPR) e M2 (caso `CT-40` e manual) concluídas (§10). Este documento é histórico; o README e o AGENTS descrevem o código |
| Origem | Pedido do responsável pelo produto (18/12/2026): ler na tela web, em HTML gerado sob demanda, o manual do usuário (`docs/manual/MANUAL_DO_USUARIO.md`), para todo usuário autenticado, e o `README.md` e o `AGENTS.md`, restritos a uma funcionalidade nova, concedida no seed só ao `ADMINISTRADOR` |
| Decisões | D-M1 = A, D-M2 = A, D-M3 = A e D-M4 = A (18/12/2026, §1) |
| Precedência | Enquanto o CR-043 estiver em andamento, o README e o AGENTS descrevem o **código atual**. Cada fase leva a sua parte deste documento para o README e o AGENTS no mesmo commit do código (§10). Ao fim da M2, este documento vira histórico |

## 1. Decisões

| Decisão | Escolha | Resumo |
|---|---|---|
| D-M1 | **A** | A funcionalidade nova (`VIEW_TECH_DOCS`, §6) chega aos bancos já criados por um script aditivo próprio, `docs/sql/05_add_view_tech_docs_<owner>_<prefixo>.sql`, gerado pelo `generate_sql`: só o `MERGE` da funcionalidade e do vínculo com o `ADMINISTRADOR`, reexecutável e conferido pelo `99_validate`. A aplicação em banco compartilhado (GFPR, 3067, PROD) é feita só com autorização operacional à parte (fase P5 no DEV do GFPR) |
| D-M2 | **A** | O CR-043 entra logo depois do commit da fase G3 do CR-042 (`be42e24`) e antes da G4. As fases G4 e G5 do CR-042 passam a contar 20 funcionalidades e o menu com a seção de ajuda (§3) |
| D-M3 | **A** | Teste de mutação com um mutador próprio, só stdlib, `dev/tools/mutation_docs.py`, pelo alvo `make test-mutation-docs`: aplica, um por vez, uma lista fixa de mutantes ao conversor e ao serviço e exige que cada um derrube pelo menos um teste. Fica fora do `check-all` e da `test-matrix`; o resultado (mortos e sobreviventes) vai ao relatório §9 da M1 |
| D-M4 | **A** | Link externo (`http`, `https`) vira texto, com o endereço por extenso entre parênteses, sem `href`. Só as âncoras da própria página e os links para os documentos da lista fechada (§2) ficam clicáveis. Nenhuma página do SSS navega para fora (AGENTS §2.3) |

Regras de desenho aprovadas com o plano M0 a M2:
* **Só stdlib:** o conversor é próprio, em Python 3.6.0+, sem biblioteca de Markdown de terceiros.
* **Lista fechada:** nenhum caminho de arquivo vem do pedido; a rota escolhe uma chave fixa (§2).
* **Sem mudança de esquema:** nenhuma tabela ou coluna nova; `SCHEMA_VERSION = 1` e as 24 tabelas continuam. Só o catálogo de funcionalidades ganha uma linha.
* **Hermético:** a CSP atual (`default-src 'self'; script-src 'self'; style-src 'self'; ...`) não muda; nenhum `<script>`, nenhum `style=` e nenhum atributo de evento no HTML gerado.

## 2. Documentos e acesso (lista fechada)

| Chave | Arquivo (relativo à raiz da aplicação) | Acesso |
|---|---|---|
| `manual` | `docs/manual/MANUAL_DO_USUARIO.md` | todo usuário autenticado |
| `readme` | `README.md` | `VIEW_TECH_DOCS` |
| `agents` | `AGENTS.md` | `VIEW_TECH_DOCS` |

* Os três arquivos já vão no pacote de implantação (`tools/package.py`: `docs/` e `AGENTS.md`, `README.md`); o empacotamento não muda.
* **Raiz da aplicação:** a mesma de onde o processo web carrega `src/` (a raiz do repositório no DEV, a pasta da versão no servidor).
* **Conferência antes de abrir:** `os.path.realpath` do arquivo dentro do `realpath` da raiz (`os.path.commonpath`), arquivo regular e não oculto. Arquivo ausente, fora da raiz (inclusive por link simbólico) ou maior que o limite de proteção (§5) dá `404` e um WARN no log, sem o caminho real na tela.
* **Autorização:** sem login, a ida para o login como em toda rota; com login e sem `VIEW_TECH_DOCS` nos documentos técnicos, `403`. O administrador (`is_admin`) vê tudo, como no resto do RBAC.

## 3. Telas, rotas e menu

* **Controller `docs`** (nome técnico em inglês), ações `manual`, `readme` e `agents`, só `GET` e `HEAD` (outro método, `405`). Chave fora da lista não existe como ação (`404`).
* **Template `docs/view.html`:** título do documento, data e hora da última alteração do arquivo, barra com os documentos que o usuário pode abrir, sumário (títulos de nível 2 e 3, com âncoras) e o corpo convertido. Estilo só por classe em `src/sss/web/static/css/sss.css` (`.sss-doc` e filhas: títulos, tabelas, `pre`, `code`, citação), responsivo (README §2.4.1: sem rolagem horizontal da página; tabela e bloco de código largos rolam dentro da própria caixa).
* **Menu:** seção nova **AJUDA**, depois de ADMINISTRAÇÃO, com "Manual do usuário" (todo usuário autenticado: item sem funcionalidade exigida, suporte novo no `ui_menu`) e "Documentação técnica" (`VIEW_TECH_DOCS`, abre o `README.md`; a barra da página leva ao `AGENTS.md`).
* **Mapa de telas (README §2.4.3)** e **tabela de rotas do CT-37:** as três rotas entram na M1 e no caso de homologação da M2.
* **Leitura não é auditada**, como as demais consultas; só o log de acesso do web.

## 4. Conversor (`src/sss/core/markdown_html.py`)

Função pura, sem estado, mypy estrito: texto Markdown em UTF-8 → (HTML seguro, sumário). Nenhum dado do arquivo vai ao HTML sem passar por `html.escape(..., quote=True)`. O HTML sai como `str`, porque a camada `core` não importa a `web` (`tests/architecture/test_layers.py`); só o controller `docs` o marca como `Markup`, e só a partir deste conversor (definido na M1).

* **Blocos suportados:** títulos ATX `#` a `######`; parágrafos; listas com marcador (`*`, `-`, `+`) e numeradas, com aninhamento por indentação; tabelas no formato GFM (linha de cabeçalho, linha `---` com alinhamento `:`, células por `|`, `\|` como barra literal); blocos de código cercados (` ``` ` e `~~~`, com a linguagem ignorada) e indentados; citações `>`; linha horizontal `---`/`***`; quebras de bloco por linha em branco.
* **Em linha:** código entre crases (conteúdo só escapado, sem outra marcação), `**negrito**`, `*itálico*`/`_itálico_`, `***negrito e itálico***`, escape por `\`, links `[texto](destino)` e imagens `![alt](destino)`. `_` no meio da palavra (`nome_tecnico`) não é ênfase.
* **Tabela e código em linha (M1):** `|` dentro de código em linha não divide a célula (o `AGENTS.md` tem `` `X | Y` `` numa tabela); `\|` continua valendo.
* **HTML cru no Markdown** (tags, comentários, entidades) sai como texto escapado, nunca como marcação.
* **Tags de saída (lista fechada):** `h1`–`h6`, `p`, `ul`, `ol`, `li`, `table`, `thead`, `tbody`, `tr`, `th`, `td`, `pre`, `code`, `blockquote`, `hr`, `strong`, `em`, `a`, `span`. **Atributos:** `id` (títulos), `href` (só em `a`, validado abaixo), `class` (lista fixa do conversor, para alinhamento de célula e marca de link externo).
* **`id` dos títulos (ajustado na M1):** o padrão do GitHub (minúsculas, pontuação removida, cada espaço vira `-`), em ASCII (acentos removidos por `unicodedata`); repetidos ganham `-1`, `-2`, ... como no GitHub. Assim os links internos já escritos no manual (`#1-o-que-é-o-sss`, 14 no total) continuam clicáveis: o destino da âncora passa pela mesma conversão para ASCII. Título sem texto aproveitável vira `secao`.
* **Links (D-M4):**
  * `#âncora` → `href="#âncora"`, com a âncora em ASCII minúsculo e só `[a-z0-9_-]`; outra âncora → só o texto;
  * caminho relativo que, resolvido a partir da pasta do documento, cai num arquivo da lista fechada (§2), com ou sem `#âncora` → `href` para a rota da chave (`/script_scheduling_service/docs/<chave>#âncora`);
  * `http://` e `https://` → texto do link seguido do endereço por extenso entre parênteses, sem `href`;
  * qualquer outro esquema (`javascript:`, `data:`, `vbscript:`, `file:`, ...), com maiúsculas, espaços ou entidades no meio, e qualquer outro caminho relativo → só o texto do link.
* **Imagens:** viram o texto alternativo, sem `img` (nenhum arquivo além da lista fechada é servido).
* **Robustez:** linha de tabela malformada vira parágrafo; bloco de código sem fechamento vai até o fim do documento; nenhuma entrada gera exceção (a M1 testa os três documentos reais).

## 5. Serviço (`src/sss/services/docs_service.py`)

* Recebe `ctx` e a chave, aplica o §2 e devolve título, data da alteração, sumário, corpo (`Markup`) e a barra de documentos do usuário.
* **Limite:** `DOC_MAX_BYTES = 10 MiB` por arquivo, só como proteção contra arquivo trocado ou corrompido (o `README.md` tem hoje cerca de 430 KB). O que importa é a funcionalidade ficar no ar: um teste da M1 falha quando qualquer documento da lista passa da metade do limite, e aí o limite é aumentado no mesmo commit, antes de chegar ao servidor. Acima do limite, `404` com WARN.
* **Desempenho:** a conversão é linear no tamanho do texto, e o cache (abaixo) faz com que cada versão do arquivo seja convertida uma vez por processo web.
* **Cache em memória por chave**, protegido por trava, invalidado por `(st_mtime_ns, st_size, st_ino)` do `os.stat`, conferido a cada pedido: documento atualizado aparece no pedido seguinte, sem reiniciar o web. O `st_ino` cobre a troca do arquivo por cópia que preserva a data (`rsync -a`, `cp -p`), que grava um arquivo novo. Nunca guarda o resultado de um arquivo recusado.
* **Leitura em UTF-8**, com caractere inválido trocado (`errors="replace"`), sem derrubar a página.

## 6. Funcionalidade `VIEW_TECH_DOCS`

* **20ª funcionalidade** do catálogo (`ddl_builder.FEATURE_CATALOG`), descrição "Ler a documentação técnica (README e AGENTS) na tela". No seed, só no `ADMINISTRADOR` (os perfis `OPERADOR` e `CONSULTA` não a recebem).
* Entra no seed FAKE, no `init_db` (`MERGE` pelo catálogo), no `01_deploy` e no `99_validate` gerados (contagem 20) e no aditivo `05_add` (D-M1).
* **Texto das contagens:** README §4.3 e §10, AGENTS, `CLAUDE.md`, `GEMINI.md` e `PROJECT_CONTEXT.md` passam de 19 para 20 funcionalidades na M1.
* **Bancos já criados:** recebem a funcionalidade só pelo `05_add`; antes dele, o `99_validate` acusa a falta, e a tela de documentos técnicos só abre para o administrador (`is_admin`).

## 7. Segurança

* CSP, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy` e `Cache-Control: no-store` (usuário logado) continuam os de hoje (`security.py`).
* O HTML gerado é o único `Markup` montado a partir do conteúdo de arquivo, e só pelo conversor do §4.
* Os documentos não guardam segredo (AGENTS §3.3); o conversor não lê nada além do arquivo da lista.

## 8. Testes e mutação

* **Conversor:** cada construção do §4; XSS (`<script>`, `<img onerror=...>`, `javascript:`/`JaVaScRiPt:`/`java&#x73;cript:` e `data:` em links, aspas em texto de link e de título, HTML cru, comentários); tabelas e listas malformadas; os três documentos reais convertidos sem exceção e só com tags e atributos da lista fechada.
* **Serviço:** lista fechada; `../`, link simbólico para fora da raiz, arquivo ausente, oculto, pasta e acima do limite; RBAC (403 sem `VIEW_TECH_DOCS`, manual para qualquer autenticado, administrador vê tudo); cache reaproveitado e invalidado por mudança de `mtime`, de tamanho ou por troca do arquivo (mesma data e tamanho, outro `st_ino`); os três documentos reais abaixo da metade do limite (§5), para o limite ser aumentado antes de tirar a funcionalidade do ar.
* **Web (`tests/functional/test_webapp.py`):** rotas no registro; `403`, `404`, `405`; cabeçalhos de segurança; HTML sem `<script>` inline, sem `style=` e sem atributo de evento; menu com a seção AJUDA por perfil.
* **Mutação (D-M3):** `make test-mutation-docs`, com mutantes como tirar um `html.escape`, aceitar `javascript:`, pular a conferência de `realpath`/`commonpath`, inverter a checagem de funcionalidade, não invalidar o cache e aceitar atributo fora da lista. Na M1: 22 mutantes (11 no conversor, 8 no serviço, 2 no controller e 1 no menu), 22 mortos.
* **Portões de toda fase:** `make check-all`, `make test-architecture`, `make test-all`, `make test-matrix` (3.6.0, 3.6.8, 3.6.15 e 3.13.2), `git diff --check` e o relatório §9 do AGENTS.

## 9. Fora do escopo

* Outros documentos (`PROJECT_CONTEXT.md`, `docs/architecture/`, `docs/DEPLOYMENT*.md`, manuais `.docx`) e busca no texto.
* Edição dos documentos pela tela, exportação em PDF e imagens.
* Mudança de CSP ou qualquer JavaScript novo.

## 10. Fases e partes do README e do AGENTS

| Fase | Entrega | README / AGENTS no mesmo commit |
|---|---|---|
| M0 (feita) | Este documento e notas de "CR-043 em andamento"; decisões D-M1 a D-M4 | README (notas no topo e no §2.4.3); AGENTS §4.21; `CLAUDE.md`, `GEMINI.md` e `PROJECT_CONTEXT.md` |
| M1 (feita) | Conversor, serviço, controller `docs`, template e CSS, seção AJUDA no menu, `VIEW_TECH_DOCS` no catálogo, nos seeds e no SQL gerado, aditivo `05_add`, testes e mutador `make test-mutation-docs` | README §2.4.3, §4.3, §9.2, §10 e §11.1; AGENTS (contagens e tabela de testes); `CLAUDE.md` e `GEMINI.md` (contagens) |
| P5 (feita) | `05_add` no `tbsdev_` do GFPR e `99_validate` (0 FALHA), com autorização à parte: 2 linhas gravadas (a funcionalidade e o vínculo com o `ADMINISTRADOR`), 20 funcionalidades e 0 FALHA | — |
| M2 (feita) | Caso de homologação `CT-40` (o número seguinte ao `CT-39`; a proposta da D-G9 do CR-042 passou a `CT-41`), seção 6.4 "Manual e documentação na tela" no manual do usuário e manuais pelos geradores, ensaio no DEV (`PREPARO`, `CT-40` e `ENCERRAMENTO`, 55/55, 40/40 no `CT-40`) | runbook e manual de casos; AGENTS §4.21 (fim do CR-043) |

Commit e push só com autorização, uma fase por vez. Nenhuma escrita em banco compartilhado sem pedido explícito.
