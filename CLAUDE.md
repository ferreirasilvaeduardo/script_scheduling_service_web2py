# Diretrizes Mandatórias do Projeto SSS

Antes de planejar ou executar qualquer tarefa, você DEVE seguir rigorosamente, nesta ordem de leitura:

1. `AGENTS.md` na raiz (atenção especial a §2, §3, §5, §6, §8 e §9).
2. `README.md` na raiz (a aplicação é a raiz do repositório desde o CR-022a) (especificação de arquitetura e regras de negócio).

## Precedência

- `README.md` é a autoridade de negócio, dados e algoritmos; `AGENTS.md` é a autoridade de **como** codificar.
- Conflito entre `AGENTS.md` e `README.md`: **pare e reporte** no campo "Observações" do relatório (`AGENTS.md` §9), sem escolher uma das versões por conta própria.
- `CLAUDE.md` e `GEMINI.md` são só atalhos para os agentes: resumem as regras críticas e não criam regra nova. Divergência deles com `AGENTS.md` ou `README.md`: vale o `AGENTS.md`/`README.md`, e a divergência é reportada.
- `PROJECT_CONTEXT.md` é um resumo do estado do projeto e nunca prevalece sobre os demais.

## Regras Críticas de Execução

O mesmo bloco está no `CLAUDE.md` e no `GEMINI.md`; a fonte de cada regra é a seção citada.

- **Compatibilidade:** Python 3.6 estrito. Não use sintaxes modernas proibidas (dataclasses, walrus operator, pos-only args, f-string com `=` do 3.8). F-strings simples são permitidas, porque existem no 3.6 (AGENTS §2.1; CR-034, D8).
- **Banco de Dados Oracle:** SQL 11gR2 estrito, com binds obrigatórios e nomes físicos só por `sql_ident` (AGENTS §3.1 e §4). Prefixo de tabela fixo por ambiente: `tbsdev_` no DEV e `tbsprd_` no PROD. O corte limpo autorizado em 16/12/2026 mantém `SCHEMA_VERSION = 1`, hoje com 24 tabelas (incluindo `tbsss_upload_dirs`, `tbsss_param_records`, `tbsss_agent_envs`, pela exceção de Agentes por Ambiente da Etapa 2, de 17/12/2026, `tbsss_settings`, pela exceção D-C2 do CR-040, de 18/12/2026, e as quatro dos grupos de execução, pela exceção D-G1 do CR-042, de 18/12/2026, com o script aditivo `04_add_exec_groups` para os bancos de 20 tabelas) e zero LOBs, mais a coluna `sort_order` de `tbsss_scripts`, pela exceção D-S1 do CR-041, de 18/12/2026; a exceção autorizada em 17/12/2026 acrescenta, ainda na versão 1, as colunas opcionais `environment_user` e `environment_password_enc` e a CK `ck_tbsss_env_cred` em `tbsss_environments` (esquema v1 anterior sem elas é incompatível e só é recriado com autorização operacional; AGENTS §4.16). Consulte README §11.1 antes de operar um banco existente.
- **Segredos (AGENTS §3.3 e §8; README §4.1):** nenhum segredo em código, `config.ini`, testes ou fixtures. A única exceção no banco é a senha de ambiente, guardada só como token autenticado `enc1:` em `tbsss_environments.environment_password_enc`; a chave fica em `[crypto] master_key` do `secrets.cfg` (mínimo de 32 bytes UTF-8); sem ela, vale a única exceção no código, `DEFAULT_CRYPTO_MASTER_KEY`, mascarada e com WARN na subida (decisão de 17/12/2026; em 3067/PROD use chave própria). Só o agente decifra, em memória, e registra a senha no `masking` antes de qualquer log; senha e token nunca vão para UI, auditoria, log ou `sss_context.env`.
- **Governança de Instâncias (Fase 2):** todo identificador de agente deve iniciar com `agente` (`agente*`) e toda instância web com `web` (`web*`), validado no boot. Os ambientes de cada agente vêm só do banco (`tbsss_agent_envs`, tela Agentes por Ambiente; Etapa 2): `[agent] environments` é recusada (código 11), o papel vem só do prefixo do nome (CR-040 C6) e `SSS_AGENTES` traz só os códigos (README §8.12 e §12.1).
- **CR-040 concluído (AGENTS §4.19):** a configuração fica no banco (`tbsss_settings`, tela Configurações, `MANAGE_SETTINGS`); a especificação `docs/architecture/CR-040-settings-in-database.md` é histórico e o caso de homologação é o `CT-39`. Sem cadastro, vale o padrão do sistema (catálogo `settings_catalog`), e a tela mostra todos os parâmetros configuráveis; no arquivo ficam só `[oracle]`, os caminhos do `[storage]`, `[app] name` e, no web, `[web] allowed_origins`.
- **CR-042 concluído (AGENTS §4.20):** grupos de execução encadeados (cada passo é um ticket comum, avançado pelo ciclo do orquestrador do agente em `scheduler/group_advance.py`); a especificação `docs/architecture/CR-042-exec-groups.md` é histórico e o caso de homologação é o `CT-41`. O avanço segue o molde do desdobro (uma transação por execução, `SKIP LOCKED`, `COMMIT` só no `group_advance`), e gravação que junta ticket e execução usa os auxiliares sem `COMMIT` do `RepoTicketsOracle`.
- **CR-043 concluído (AGENTS §4.21):** documentos Markdown em HTML na tela (manual do usuário para todo autenticado; `README.md` e `AGENTS.md` só com `VIEW_TECH_DOCS`), convertidos por `sss.core.markdown_html` (só stdlib, lista fechada de marcas e de arquivos); a especificação `docs/architecture/CR-043-docs-html.md` é histórico. Ao mexer no conversor, no serviço `docs_service`, no controller `docs` ou no menu, rode `make test-mutation-docs` e deixe zero sobreviventes.
- **Perfis e Acesso (RBAC):** Os 3 perfis padrão homologados são `ADMINISTRADOR`, `OPERADOR` e `CONSULTA`. O catálogo tem 20 funcionalidades, inclusive `VIEW_PARAM_RECORDS`, `MANAGE_PARAM_RECORDS`, `MANAGE_AGENT_ENVS`, `MANAGE_SETTINGS`, `MANAGE_EXEC_GROUPS` e `VIEW_TECH_DOCS` (estas quatro só no `ADMINISTRADOR`). Usuários padrão: `admin`, `op.prod` e `consulta`.
- **Scripts:** as ferramentas de homologação ficam em `dev/others/homologation/tools/`; em `<RAIZ>/scripts_ambiente/` ficam os scripts dos ambientes (exemplos, `utilitarios/` do seed e `diagnostico/` usados pelos casos de homologação).
- **Segurança & CSP:** Ambiente hermético (AGENTS §2.3). Nenhum `<script>` inline nem atributo de evento inline, nenhum `style=` inline (estilo só por classe CSS), nenhuma CDN nem URL remota. Todos os assets devem ser locais.
- **Relatórios:** Toda entrega deve finalizar com o relatório estrito no padrão de `AGENTS.md` §9, com veredito (PASS/FAIL) e checklist do §8.
- **Modo de Trabalho (AGENTS §1):** primeiro apresente o plano completo de execução e aguarde aprovação antes de modificar arquivos críticos.
- **Decisões (AGENTS §1):** apresente uma decisão por vez, com opções (A, B, ...) e a recomendação técnica justificada.
- **Lacuna documental (AGENTS §1):** se o `README.md` não especifica um comportamento, **pare**, não invente e peça decisão.
- **Escopo estrito (AGENTS §1):** implemente apenas o item solicitado; não refatore nem renomeie código fora do escopo.
- **Idioma (AGENTS §1; `CR-016`, README §2.8):** nomes técnicos novos em **inglês** (módulos, funções, variáveis, rotas, chaves de configuração, tabelas, colunas, binds). Textos de tela, mensagens, logs legíveis, docstrings, comentários e documentação em **português** com acentuação correta. O legado em português fica como está e só muda junto com alteração funcional do mesmo trecho.
