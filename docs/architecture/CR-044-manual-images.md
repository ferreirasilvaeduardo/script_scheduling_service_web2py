# CR-044: imagens da homologação no manual do usuário, também na tela

| Campo | Valor |
|---|---|
| Status | **Concluído** em 2026-12-19 (I0 a I4; ensaio do `CT-40` no DEV do 3067 em 19/12/2026 (pacote `2612191828`, `PREPARO CT-40 ENCERRAMENTO`: 11/11, 52/52 e 4/4; `evidence_20261219_3067_dev_cr044`)). Este documento é histórico: valem o README e o AGENTS |
| Origem | Pedido do responsável pelo produto (19/12/2026): colocar as capturas da homologação no `docs/manual/MANUAL_DO_USUARIO.md` e mostrá-las também na tela do SSS (menu AJUDA → Manual do usuário). Muda a regra do CR-043 §4, em que imagem vira o texto alternativo |
| Decisões | D-I1 a D-I5 = opção recomendada (19/12/2026, autorização contínua; §1) |
| Precedência | Enquanto o CR-044 estiver em andamento, o README e o AGENTS descrevem o **código atual**. Cada fase leva a sua parte deste documento para o README e o AGENTS no mesmo commit do código (§9). Ao fim da I4, este documento vira histórico |

## 1. Decisões

| Decisão | Escolha | Resumo |
|---|---|---|
| D-I1 | **A** | As imagens ficam em `docs/manual/img/`, versionadas no git. Entram só as capturas citadas pelo manual (na rodada 20261219, 103 figuras e 16,8 MiB; a maior com 1,07 MiB). Só PNG, nome no padrão `^[A-Za-z0-9_-]{1,60}\.png$` e limite de proteção `IMAGE_MAX_BYTES` de 2 MiB por arquivo. A pasta vai no pacote: o `tools/package.py` já leva `docs/`, exceto `docs/homologation` |
| D-I2 | **A** | A pasta é mantida por uma ferramenta de homologação, `dev/others/homologation/tools/manual/sync_manual_images.py` (só stdlib), e não à mão (§6) |
| D-I3 | **A** | Rota própria `docs/image/<nome>`, com login e a mesma regra de acesso do manual (todo usuário ativo), sem auditoria (§4) |
| D-I4 | **A** | Só o manual ganha imagens. No `README.md` e no `AGENTS.md`, e para qualquer destino fora da pasta de imagens do manual, a imagem continua virando o texto alternativo, como no CR-043 (§3) |
| D-I5 | **A** | Cada figura aparece uma vez no `.md`, logo depois do primeiro trecho que a cita ("Figura N"), em parágrafo próprio, com a legenda "Figura N — <legenda da rodada>" (§6) |

Regras de desenho:
* **Só stdlib**, Python 3.6.0+, sem biblioteca de terceiros, como no CR-043.
* **Lista fechada:** o nome da imagem vem do pedido, mas só serve se casar com o padrão da D-I1 e se o caminho real ficar dentro de `docs/manual/img/`. Nenhuma outra pasta é servida.
* **Sem mudança de esquema nem de RBAC:** nenhuma tabela, coluna ou funcionalidade nova; `SCHEMA_VERSION = 1`, 24 tabelas e 20 funcionalidades.
* **Hermético:** a CSP não muda (`img-src 'self' data:` já permite imagem do próprio servidor). Nenhum `<script>`, `style=` ou atributo de evento no HTML gerado.
* **Sem segredo:** só entram capturas de rodada que passou pela conferência de vazamento do `docs/HOMOLOGATION_RUNBOOK.md` §11 (senha do admin, senha do banco e `enc1:` em zero).

## 2. Onde ficam e quem pode ver

| Item | Valor |
|---|---|
| Pasta | `docs/manual/img/` (relativa à raiz da aplicação) |
| Arquivos aceitos | PNG, nome `^[A-Za-z0-9_-]{1,60}\.png$`, arquivo regular, não oculto, não link simbólico, até `IMAGE_MAX_BYTES` (2 MiB) |
| Acesso | todo usuário autenticado e ativo (a regra do manual, chave `manual` do CR-043 §2); sem login, a ida para o login |
| Documentos com imagem | só `manual` |

## 3. Conversor (`src/sss/core/markdown_html.py`)

* `convert` ganha um parâmetro opcional, `images`: o par (pasta das imagens relativa à raiz, endereço base da rota). Sem ele (README, AGENTS e chamadas antigas), nada muda: a imagem vira o texto alternativo.
* Com ele, `![legenda](destino)` vira `<img src="<base><nome>" alt="<legenda>" class="sss-doc-img" loading="lazy">` só quando o destino, resolvido a partir da pasta do documento com `posixpath.normpath`, é exatamente `<pasta das imagens>/<nome>` e o nome casa com o padrão da D-I1. Qualquer outro destino (externo, `data:`, `javascript:`, `..` para fora, outra pasta, outra extensão, nome fora do padrão, com `?` ou `#`) continua só o texto alternativo.
* A legenda passa por `html.escape(..., quote=True)` e só pode ter texto: marcação em linha dentro dela (ênfase, código, link) sai como texto escapado.
* **Lista fechada:** `ALLOWED_TAGS` ganha `img`; `ALLOWED_ATTRIBUTES` ganha `src`, `alt` e `loading`. `src` só aparece em `img`, sempre com o endereço da rota da §4; `loading` sempre `lazy`. Classe nova fixa: `sss-doc-img`.
* O conversor continua puro: não confere se o arquivo existe. A existência é conferida pelo teste do manual real (§7) e pela rota, que dá 404.

## 4. Serviço e rota

* **Serviço (`docs_service`):** o documento `manual` ganha a pasta de imagens (`image_dir = "docs/manual/img"`); README e AGENTS ficam sem. Método novo `image(ctx, name)`: confere acesso (como o manual), o nome (padrão da D-I1), o caminho real (`realpath` dentro do `realpath` da pasta, `commonpath`), arquivo regular, não link simbólico, não oculto e o limite. Devolve o caminho real e o tamanho. Recusa dá `ImageNotFound`, com WARN (`action=DOCS`) sem o caminho real na tela. O cache do HTML passa a considerar também o endereço base das imagens.
* **Controller `docs`:** ação nova `image`, só `GET` e `HEAD` (outro método, 405). Nome em `request.args(0)`; ausente ou recusado, 404 com a mensagem do documento. Resposta em streaming do disco, com `Content-Type: image/png`, `Content-Length`, `X-Content-Type-Options: nosniff` e `Cache-Control: private, max-age=3600` (a imagem não muda entre rodadas sem trocar o arquivo; as páginas continuam `no-store`). Sem `Content-Disposition` de anexo.
* **Leitura não é auditada**, como as demais consultas; só o log de acesso do web.
* **Rotas:** `docs/image` entra no registro de rotas e na tabela do CT-37 (acesso sem login leva ao login).

## 5. Tela e CSS

* `.sss-doc-img` em `src/sss/web/static/css/sss.css` (bloco `.sss-doc`): `max-width: 100%`, `height: auto`, borda fina e margem. Nenhuma rolagem lateral da página em 360 px (README §2.4.1).
* A legenda fica no parágrafo seguinte, em itálico pelo próprio Markdown (`*Figura N — legenda*`).

## 6. Ferramenta `sync_manual_images.py` e o `.md`

* Uso: `python sync_manual_images.py <pasta da rodada> [--check]`, com Python 3.6.0+ (só stdlib).
* Lê o `results.json` da rodada na ordem do `ORDEM` do `build_evidence_docx.py` (a mesma numeração global de figuras usada pelo manual e pelo documento de evidências) e as citações "Figura N" e "Figuras N a M"/"N e M" do `MANUAL_DO_USUARIO.md`.
* Para cada figura citada: copia o PNG para `docs/manual/img/<arquivo da rodada>` (só se mudou) e garante, logo depois do parágrafo ou item que a cita primeiro, o bloco `![<legenda>](img/<arquivo>)` seguido de `*Figura N — <legenda>*`. Um bloco já presente é atualizado, nunca duplicado.
* Apaga de `docs/manual/img/` os PNG que o manual não cita mais e os blocos de figura de números que o texto não cita.
* Recusa (código 2, sem gravar nada) figura citada que não existe na rodada, PNG acima do limite e nome fora do padrão.
* `--check`: só confere (pasta e blocos em dia com o manual), código 1 se algo mudaria; usado no teste da §7.
* Detalhes fixados na I3: a citação num título não conta para o lugar do bloco, salvo quando só o título cita a figura (aí o bloco vai para o fim da seção); dentro de um item de lista, o bloco entra no fim do item (inclusive das sublistas), com a indentação do conteúdo do item e uma linha em branco antes, para não partir a lista numerada; a legenda também é recusada (código 2) quando tem caractere que o conversor leria como marcação (`[`, `]`, `*`, crase, `\`, `<`, `>`, `|` ou `_` no começo ou no fim de palavra).

## 7. Testes e mutação

* **Conversor:** imagem aceita só com `images` e destino na pasta; `alt` e `src` escapados; destinos recusados (externo, `data:`, `javascript:` em qualquer grafia, `..`, outra pasta, outra extensão, nome fora do padrão, `?`/`#`); README e AGENTS reais sem `img`; o manual real só com tags e atributos permitidos.
* **Serviço:** nome fora do padrão, `../`, link simbólico (dentro e para fora), ausente, oculto, pasta, acima do limite, usuário inativo; o manual real só cita imagens que existem em `docs/manual/img/` e cabem no limite.
* **Web (`test_webapp.py`):** rota no registro; sem login vai ao login; 200 com `image/png`, `nosniff` e `Content-Length`; `HEAD`; 404; 405; página do manual com `img` e sem `style=` ou evento.
* **Ferramenta:** cópia, bloco inserido uma vez, atualização sem duplicar, remoção do que deixou de ser citado, recusas e `--check`.
* **Mutação:** `make test-mutation-docs` ganha mutantes da imagem (aceitar destino fora da pasta, tirar o escape do `alt`, pular a conferência do nome, do `realpath` ou do link simbólico, servir sem login) e termina com zero sobreviventes.
* **Portões:** `make check-all`, `make test-architecture`, `make test-all`, `make test-matrix`, `git diff --check` e o relatório §9 do AGENTS.

## 8. Fora do escopo

* Imagens no `README.md` e no `AGENTS.md`, em outros documentos ou em outro formato que não PNG.
* Upload de imagem pela tela, zoom ou galeria com JavaScript.
* Mudança de CSP.

## 9. Fases e partes do README e do AGENTS

| Fase | Entrega | README / AGENTS no mesmo commit |
|---|---|---|
| I0 (feita) | Este documento e notas de "CR-044 em andamento"; decisões D-I1 a D-I5 | README (nota no §2.4.3); AGENTS §4.21; `CLAUDE.md`, `GEMINI.md` e `PROJECT_CONTEXT.md` |
| I1 (feita) | Conversor (§3), testes e mutantes do conversor (27 mutantes, 27 mortos) | AGENTS §4.21 (lista de marcas) e tabela de testes |
| I2 (feita) | Serviço e rota (§4), CSS (§5), testes e mutantes (40 mutantes, 40 mortos); exceção ao `no-store` por `response.private_cache_s` no `after_request` | README §2.4.3 (rota nova); AGENTS §4.21 |
| I3 (feita) | Ferramenta (§6), imagens em `docs/manual/img/` e o `.md` com as figuras; gerador do `.docx` sem mudança | README §2.4.3 (manual com figuras); runbook (passo da ferramenta depois de cada rodada oficial) |
| I4 (feita; ensaio do `CT-40` no DEV do 3067 em 19/12/2026 (pacote `2612191828`, `PREPARO CT-40 ENCERRAMENTO`: 11/11, 52/52 e 4/4; `evidence_20261219_3067_dev_cr044`)) | `CT-40` confere a imagem na tela (carrega, 404 para nome inválido, login exigido); ensaio no DEV quando a R-23 permitir | runbook e manual de casos; AGENTS §4.21 (fim do CR-044) |

Commit e push por fase (autorização contínua). Nenhuma escrita em banco nem no 3067/PROD.
