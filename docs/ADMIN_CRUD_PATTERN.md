# Padrão de CRUD administrativo

Este padrão foi definido no F4.1 (ambientes) e vale para todos os cadastros do F4.2 ao F4.5. A referência de implementação está em:

* `src/sss/web/controllers/admin_environments.py`
* `src/sss/services/admin_environments_service.py`
* `src/sss/services/admin_crud.py`
* `src/sss/web/templates/admin_environments/`

As regras de negócio estão no README §4.4 e §10 (padrões globais e tabela 1).

## Camadas

| Camada | Arquivo | Responsabilidade |
|---|---|---|
| Controller | `src/sss/web/controllers/admin_<entity>.py` | Aplica o guarda `_require_func(_FUNC)` e restringe o método HTTP com `_require_method` (os dois de `sss.web.app.security`), lê `request.post_vars` (no `form`, o id vem de `request.args(0)`; no `save` e no `toggle_active`, do campo `id` do POST) com um teto defensivo por campo (sempre **acima** do limite do campo, para que o service veja o excesso e o recuse; nada é cortado sem aviso), chama o service, define o flash e renderiza ou redireciona. Não contém regra de negócio. |
| Service | `src/sss/services/admin_<entity>_service.py` | Não importa a camada web (o web2py e o `gluon` saíram no CR-021) e recebe `ctx` e `ip` como parâmetros. Reconfirma a funcionalidade com `admin_crud.require_feature`, valida os campos, calcula a versão e o detalhe de auditoria e chama o repositório. O módulo expõe as funções `list_page`, `form`, `save` e `toggle_active` (mais as específicas, como `save_matrix` e `who_can` nos perfis, `save_homologation`, `save_parameters` e `preview` nos scripts, `test_regex` nos parâmetros e `reset_password` e `unlock` nos usuários), que delegam ao serviço padrão do processo, criado sob demanda (`_service()`). |
| Base comum | `src/sss/services/admin_crud.py` | Fornece `version` (com `sensitive=`), `expected`, `text`, `normalize`, `identifier`, `free_text`, `changes_detail`, `insert_detail`, `free_detail`, `truncate_detail`, `audit_entry`, `require_feature`, `require_admin`, `AccessDenied`, `OperationDenied`, o campo geral `GENERAL_FIELD` (`_geral`) e as mensagens padrão: `MSG_CONFLICT` (`ui_helpers.message("conflict")`) e `MSG_FAILURE`. |
| Repositório | `repo_<agregado>` | A inclusão e a alteração recebem `audit=` e gravam a linha de `tbsss_audit` na **mesma** operação. A alteração recebe `expected=` e faz um `UPDATE` condicional. O ator da auditoria também preenche as colunas de registro (`created_*` na inclusão, `updated_*` na alteração; CR-006, README §10); sem ator, a gravação é recusada. |

## Telas e ações

| Ação | Método | Comportamento |
|---|---|---|
| `index` | GET | Filtros com `components/filters.html`, tabela com `components/table.html` (colunas `active` e `action`) e paginação com `components/pagination.html`. Ordenação definida pelo repositório. O `total` vem limitado a 10.001: acima de 10.000, a paginação mostra "mais de 10.000 registros" e não oferece "Última" (CR-007, R-29). |
| `form[/id]` | GET | Uma única view para inclusão (sem id) e edição. Campos com `components/form_field.html`. Na edição, a chave natural fica `read_only` e o servidor ignora o valor enviado. Também na edição, o quadro **Registro** (`components/record.html`, CR-006) mostra quem criou o registro e quando, e a última alteração ("Nunca alterado" enquanto `updated_at` for nulo). O service entrega, na chave `record` do dicionário do `form()`, o resultado de `ui_helpers.record_info(rec, ctx)` (`created_at`, `created_by`, `updated_at` e `updated_by`): o login do ator só vai para quem tem `VIEW_AUDIT` ou é administrador; os demais veem "você", "Sistema (…)" ou "outra pessoa" (CR-007, D6). |
| `save` | POST + CSRF | O `Origin` e o token CSRF de todo POST são validados centralmente em `sss.web.app.security` (`_check_origin_and_csrf`, chamada por `before_request`), e o controller não os repete. Em caso de sucesso, grava o flash e redireciona para o `index`. A exceção é o cadastro de scripts, que volta ao `form` para mostrar avisos e atalhos (README §8.5). Em caso de erro, responde **200**, reapresenta o que foi digitado e destaca os campos. O primeiro campo inválido recebe `autofocus`. Valor acima do limite ou fora do formato é recusado, nunca truncado (README §10, "Texto nos cadastros"). |
| `toggle_active` | POST + CSRF | O botão fica no **formulário de edição**, e não na lista, e abre `components/confirm_modal.html`. O modal diz a consequência e o impacto da ação: no ambiente, os agendamentos ativos afetados e a quantidade de scripts homologados nele; no perfil, a quantidade e os logins dos usuários ativos afetados (README §4.3.B.1); no parâmetro vinculado a script ativo, a desativação é bloqueada e os scripts são listados. Depois redireciona de volta para o `form`. |

As entidades mestras nunca são excluídas, apenas desativadas (README §10).

**Variação: Agentes por Ambiente (Etapa 2, `admin_agent_envs`).** A tela edita uma associação, não uma entidade mestra: o service expõe só `list_page`, `form` e `save` (sem `toggle_active`), o `form/<id>` é sempre de um ambiente existente (não há inclusão) e o `save` substitui a lista de agentes do ambiente por diferença (insere e exclui em `tbsss_agent_envs`, nunca altera), com versão otimista própria calculada da lista lida e auditoria `AGENT_ENVS_UPDATE` na entidade `tbsss_environments`, sem carimbar `updated_*` do ambiente (README §2.4.3 e §10, tabela 19).

**Variação: Diretórios de Upload (Fase 2, `admin_upload_dirs`).** Sem `toggle_active`: `active` é um campo do formulário, e o `save` audita `DEACTIVATE` quando ele passa de `Y` para `N` (a reativação é `UPDATE`). Ao salvar, o service resolve o `path` relativo contra `[storage] shared_base_dir`, confere a pasta no disco (`isdir`, permissões de SO por `os.access`) e, com a pasta ainda inexistente, só a cria depois da confirmação explícita (`confirm_create`, README §5.11).

**Variação: Parâmetros Compartilhados (`admin_param_records`, decisão H-2).** É o único cadastro com exclusão física: além de `index`, `form` e `save`, tem `toggle` (ativa e desativa, auditando `DEACTIVATE` ou `ACTIVATE`) e `delete` (auditando `DELETE`), ambos com `MANAGE_PARAM_RECORDS`; a consulta aceita também `VIEW_PARAM_RECORDS`. O detalhe da auditoria é um resumo do registro, e não a lista `campo: antigo -> novo` (README §4.4 e §5.13).

**Variação: Grupos de Execução (CR-042, `admin_exec_groups`).** O `form` edita só o cabeçalho (nome e descrição) e mostra os passos; cada passo tem o seu formulário em etapas (`step_form` e `save_step`, decisão D-G11) e as ações `step_up`, `step_down` e `step_remove` (esta com confirmação), todas auditadas como `UPDATE` do grupo com o detalhe do passo. O `toggle_active` segue o padrão, mas a reativação audita `ACTIVATE` (README §2.4.3 e §4.4).

**Variação: Configurações (CR-040, `admin_settings`).** Não é cadastro de entidade: a lista mostra todas as chaves do catálogo (`settings_catalog`) de cada escopo (Global, cada `agente*` e cada `web*`), inclusive as não configuradas, que seguem o padrão do sistema. O `form/<escopo>/<chave>` edita um valor, validado pela função única do catálogo, e o `reset` ("Voltar ao padrão") apaga a linha; não há `toggle_active`. A versão otimista é própria (hash do valor lido ou da ausência de linha), e a auditoria é `SETTINGS_UPDATE` na entidade `tbsss_settings`, com `entity_id` nulo e o detalhe `<escopo> <chave>: <antes> -> <depois>` (README §4.3.D e §4.4).

## Texto dos campos (CR-003)

| Tipo de campo | Função | Regra |
|---|---|---|
| **Identificador** (nome de ambiente, de perfil, login, código de parâmetro) | `admin_crud.identifier` | **Não** é limpo: espaço no início ou no fim é recusado com "Não use espaços no início nem no fim.". O formato (maiúsculas, dígitos, `_` etc.) é validado depois |
| **Texto livre** (nome de usuário e de script, `label`, `description`, `script_group`, `category`, `stage`) | `admin_crud.free_text` | Recebe `strip()` antes da validação e recusa caracteres de controle (`\x00-\x1f`, `\x7f`) com mensagem própria; em `scripts`, `script_group`, `category` e `stage` são obrigatórios com teto de 50 caracteres (`NOT NULL` + `TRIM` no Oracle) |
| Qualquer campo | — | Acima do limite, é **recusado** com o tamanho máximo na mensagem; nunca é truncado (README §10, AGENTS §3.4). Só o `detail` da auditoria, que é gerado pelo sistema, é cortado em 1.000 caracteres com `...` |

## Concorrência na edição (sem coluna nova)

1. O `form` envia em campo oculto a `version`: o sha256 dos campos editáveis (`active` incluído) no momento da leitura. As colunas de registro (CR-006) não entram na versão nem no `expected`. Campo sensível entra no hash como marcador fixo (`<sensivel:preenchido>` ou `<sensivel:vazio>`, `admin_crud.FILLED_MARKER` e `EMPTY_MARKER`), nunca pelo valor. Uma troca concorrente feita só no valor sensível não gera conflito (README §10, "Consequência aceita").
2. O `save` ou o `toggle_active` do service relê o registro. Se a `version` enviada for diferente da atual, o resultado é conflito.
3. O service repassa os valores lidos como `expected=`. No ORACLE, o repositório trava a linha (`SELECT ... FOR UPDATE WAIT 5`), compara os valores atuais com o `expected` em Python (nulo igual a nulo) e só então faz o `UPDATE ... WHERE id = :id`, conferindo o `rowcount`; no FAKE, a mesma comparação sob o lock do store. Valor diferente (ou linha sumida) dá `RepoConflict` e nada é alterado. Com a linha travada desde a releitura, não sobra janela entre a leitura e a escrita.
4. Mensagem exibida (README §2.4.2): "Outra pessoa mudou este registro enquanto você editava. Recarregue a página para ver a versão nova e faça a sua alteração de novo." O formulário volta com os dados atuais e uma nova versão.

**Campo secreto não versionado (credencial do ambiente):** no cadastro de Ambientes, `environment_user` e a senha entram pelo formulário (`environment_password` e a opção `remove_environment_credential` para remover a credencial). O service cifra a senha com o `[crypto] master_key` (lido em `_service()`) e a grava só como token `enc1:` em `environment_password_enc`, que fica fora de `EDITABLE_FIELDS`; por isso o detalhe da auditoria não a mostra e registra apenas um marcador da ação sobre a credencial (`environment_credential: configured`, `updated` ou `removed`). O formulário recebe só o booleano `environment_credential_set`, nunca a senha nem o token, e a violação `ck_tbsss_env_cred` é mapeada para o campo `environment_password`.

## Erros

| Origem | Apresentação |
|---|---|
| Validação do service | Mensagem em português no campo (`errors['<campo>']`), e no topo a mensagem-padrão em duas partes: "Alguns campos precisam de correção. Os campos estão marcados em vermelho, com a explicação embaixo de cada um." (README §2.4.2) |
| `RepoViolation` | Mapeada por `constraint` para o campo, sempre pelo nome lógico com `tbsss_`, qualquer que seja o prefixo do banco (README §2.5 e §9.1). Exemplo: `uk_tbsss_env_name` (no banco, `uk_tbsdev_env_name` em DEV ou `uk_tbsprd_env_name` em PROD) vira "Já existe um ambiente com este nome." |
| `RepoConflict` | No `save`, `errors['_geral']` com `MSG_CONFLICT`; no `toggle_active`, o controller mostra `MSG_CONFLICT` no flash (aviso) e volta ao `form` |
| Outra `RepoError` | `errors['_geral']` com `MSG_FAILURE` ("Não foi possível salvar..."). O detalhe técnico (ORA-, SQL, traceback) vai só para o log. |
| Regra de negócio (ex.: último administrador, desativar o próprio usuário, tirar o próprio perfil de administrador) | `RepoViolation` com constraint de aplicação (`sss_*`), traduzida para `errors['_geral']` ou `OperationDenied(message)`, que o controller exibe no flash |
| Sem funcionalidade | 403 no controller (guarda) e `AccessDenied` no service |
| ID inexistente ou inválido | 404 |

## Auditoria

| Situação | Ação | Detalhe |
|---|---|---|
| Inclusão | `CREATE` | `campo: valor` somente dos campos preenchidos (vazios omitidos), com todos os campos do formulário e referências pelo nome (ex.: `profile: OPERADOR`; o nome do campo é o técnico, em inglês) |
| Alteração | `UPDATE` | `campo: antigo -> novo` (seta em ASCII, README §2.2), só dos campos que mudaram. Se nada mudou, nada é gravado nem auditado. |
| Desativação | `DEACTIVATE` | `active: Y -> N` mais o impacto (por exemplo, `agendamentos ativos afetados: 2`) |
| Reativação | `UPDATE` | `active: N -> Y` (exceções: `ACTIVATE` nos Parâmetros Compartilhados e nos Grupos de Execução) |

O detalhe passa sempre pelo `masking` (segredos registrados e senha em connect string), inclusive em vínculos, homologação e matriz, e é limitado a 1.000 caracteres (`VARCHAR2(1000 CHAR)`). A linha é gravada pelo repositório, na mesma operação da ação.

## Testes mínimos por cadastro

`tests/unit/services/test_admin_<entity>_service.py`, sobre o FAKE, cobre:
* inclusão;
* chave duplicada;
* campos inválidos, inclusive espaços em volta de identificador e caractere de controle em texto livre;
* valor acima do limite recusado, sem truncar;
* chave natural imutável;
* edição concorrente, tanto pela versão quanto pelo `expected` entre a leitura e a escrita;
* desativação com impacto;
* auditoria;
* colunas de registro: `created_*` com o ator na inclusão, `updated_*` nulos até a primeira alteração e preenchidos com o ator depois dela, inclusive na desativação (CR-006);
* perfil sem a funcionalidade.

Se o contrato do repositório mudar, o caso correspondente entra em `test_repo_contract.py`.
