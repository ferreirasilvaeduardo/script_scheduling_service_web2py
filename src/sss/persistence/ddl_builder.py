# -*- coding: utf-8 -*-
"""Construtor puro de DDL e seed Oracle 11gR2 a partir de sql_ident (F7.1).

Gera instrucoes DDL fase a fase, sem importar drivers Oracle nem depender do web2py.
Totalmente idempotente e aderente ao README §9, §10, §11.1 e AGENTS §4.
"""
import collections
import re
import unicodedata

from sss.core import sql_ident

# Estrutura representativa de uma instrucao DDL
DDLItem = collections.namedtuple("DDLItem", [
    "phase", "kind", "name", "sql", "entity"
])

# Catalogo canonico de funcionalidades (README §4.3.D)
# Tuplas: (modulo, codigo, nome de exibicao, finalidade)
FEATURE_CATALOG = (
    ("OPERATION", "EXEC_SCRIPT", "Rodar Scripts", "Preencher questionários e abrir tickets"),
    ("OPERATION", "VIEW_LOGS", "Consultar Tickets", "Acompanhar os tickets e ler o log em tempo quase real"),
    ("OPERATION", "CANCEL_TICKET", "Cancelar Tickets", "Cancelar tickets de terceiros nos ambientes consultados (com Consultar Tickets)"),
    ("OPERATION", "DOWNLOAD_OUTPUT", "Baixar Saídas", "Navegar pelas saídas dos tickets nos ambientes do perfil e baixar o zip ou um arquivo"),
    ("OPERATION", "UPLOAD_ACCESS", "Upload de Arquivos", "Acessar o explorador de diretórios de Upload em disco (enviar, baixar, criar pastas e excluir conforme cadastro)"),
    ("OPERATION", "SCRIPT_INPUT_ACCESS", "Entradas de Scripts",
     "Acessar o explorador de arquivos de entrada dos scripts liberados ao perfil"),
    ("ADMIN", "MANAGE_USERS", "Gestão de Usuários", "Gerenciar operadores e credenciais"),
    ("ADMIN", "MANAGE_PROFILES", "Gestão de Perfis", "Gerenciar perfis e matrizes de permissão"),
    ("ADMIN", "MANAGE_ENVIRONMENTS", "Gestão de Ambientes", "Gerenciar ambientes e DSNs"),
    ("ADMIN", "MANAGE_AGENT_ENVS", "Gerenciar Agentes por Ambiente",
     "Definir quais agentes atendem cada ambiente (tbsss_agent_envs)"),
    ("ADMIN", "MANAGE_SCRIPTS", "Gestão de Scripts", "Cadastrar rotinas e homologação por ambiente"),
    ("ADMIN", "MANAGE_SCRIPT_FILES", "Arquivos de Scripts", "Gerenciar arquivos, pastas e versões de backup em scripts_ambiente/"),
    ("ADMIN", "MANAGE_PARAMETERS", "Gestão de Parâmetros", "Gerenciar perguntas e flags reutilizáveis"),
    ("ADMIN", "VIEW_PARAM_RECORDS", "Consultar Parâmetros Compartilhados",
     "Consultar parâmetros compartilhados entregues aos scripts de cada ticket em params.csv"),
    ("ADMIN", "MANAGE_PARAM_RECORDS", "Gerenciar Parâmetros Compartilhados",
     "Criar, editar, ativar, desativar e excluir parâmetros compartilhados entregues em params.csv"),
    ("ADMIN", "MANAGE_SCHEDULES", "Regras de Agendamento", "Criar e gerenciar recorrências"),
    ("ADMIN", "MANAGE_UPLOAD_DIRS", "Diretórios de Upload", "Cadastrar e gerenciar diretórios físicos de Upload em disco"),
    ("ADMIN", "MANAGE_SETTINGS", "Gerenciar Configurações",
     "Ajustar os parâmetros do sistema guardados no banco (tbsss_settings); sem cadastro vale o padrão"),
    ("ADMIN", "MANAGE_EXEC_GROUPS", "Grupos de Execução",
     "Cadastrar grupos de scripts que rodam em sequência, com a regra de falha de cada passo"),
    # CR-043 (D-M1): leitura do README e do AGENTS na tela; o manual do usuario nao exige funcionalidade.
    ("ADMIN", "VIEW_TECH_DOCS", "Documentação Técnica",
     "Ler a documentação técnica (README e AGENTS) na tela"),
    ("ADMIN", "VIEW_AUDIT", "Auditoria", "Consultar a trilha de auditoria e os agentes"),
)

# Catalogo padrao de ambientes atendidos (nome, descricao, conexao)
# (nome, descricao, conexao, is_production). is_production so vale na inclusao: o MERGE nao desfaz o cadastro (CR-017).
DEFAULT_ENVIRONMENTS = (
    ("CLONE2", "BRTLVLTS1199PL (10.238.10.209)", "10.238.55.146/gfprod", "Y"),
    ("CLONE1", "BRTLVLTS1198PL (10.238.10.208)", "10.238.55.145/gfprod", "Y"),
    ("CLONE6", "BRTLVLTS3089SL (10.238.10.210)", "10.238.45.230/svc_gfprodc6", "Y"),
    ("CLONE7", "BRTLVLTS1216PL (10.238.10.109)", "10.238.45.230/svc_gfprodc7", "Y"),
    ("GFPREPROD", "BRTLVLTY3067SL (10.129.177.188)", "10.129.177.188/GFPR", "Y"),
)

# Vinculo padrao agente -> ambientes (Etapa 2, D6 de 17/12/2026): a topologia temporaria da Etapa 1.
# (codigo do agente, nomes de ambiente de DEFAULT_ENVIRONMENTS). O MERGE so inclui o que falta.
DEFAULT_AGENT_ENVS = (
    ("agente0001", ("GFPREPROD",)),
    ("agente0002", ("CLONE1", "CLONE2", "CLONE6", "CLONE7")),
)

# Catalogo padrao de perfis operacionais e administrativos (nome, descricao, is_admin, funcionalidades, ambientes)
DEFAULT_PROFILES = (
    ("ADMINISTRADOR", "Acesso irrestrito a todas as funcionalidades e ambientes", "Y", (
        "EXEC_SCRIPT", "VIEW_LOGS", "CANCEL_TICKET", "DOWNLOAD_OUTPUT", "UPLOAD_ACCESS",
        "SCRIPT_INPUT_ACCESS",
        "MANAGE_USERS", "MANAGE_PROFILES", "MANAGE_ENVIRONMENTS", "MANAGE_AGENT_ENVS", "MANAGE_SCRIPTS",
        "MANAGE_SCRIPT_FILES", "MANAGE_PARAMETERS", "VIEW_PARAM_RECORDS", "MANAGE_PARAM_RECORDS",
        "MANAGE_SCHEDULES", "MANAGE_UPLOAD_DIRS", "MANAGE_SETTINGS", "MANAGE_EXEC_GROUPS", "VIEW_TECH_DOCS",
        "VIEW_AUDIT"
    ), ("CLONE2", "CLONE1", "CLONE6", "CLONE7", "GFPREPROD")),
    ("OPERADOR", "Operador Geral de Ambientes", "N", (
        "EXEC_SCRIPT", "VIEW_LOGS", "CANCEL_TICKET", "DOWNLOAD_OUTPUT"
    ), ("CLONE2", "CLONE1", "CLONE6", "CLONE7", "GFPREPROD")),
    ("CONSULTA", "Perfil de Apenas Leitura e Consulta", "N", (
        "VIEW_LOGS",
    ), ("CLONE2", "CLONE1", "CLONE6", "CLONE7", "GFPREPROD")),
)

# Catalogo padrao de usuarios de homologacao e demonstracao (login, nome, nome do perfil)
DEFAULT_USERS = (
    ("admin", "Super Administrador", "ADMINISTRADOR"),
    ("op.prod", "Operador Producao", "OPERADOR"),
    ("consulta", "Auditor e Consulta", "CONSULTA"),
)

# Login do --admin-login: a mesma regra dos logins da tela (admin_users_service).
_RE_SEED_LOGIN = re.compile(r"[a-z0-9._-]{3,30}")


def seed_users(admin_login=None, admin_name=None):
    """Usuarios do seed: (login, nome, perfil, alvo). O alvo recebe a senha e o nome informados (decisao 18 B):
    o admin sem --admin-login ou com --admin-login admin; com outro login, um usuario a mais no perfil ADMINISTRADOR,
    e o admin fica como os demais. ValueError com login invalido ou de outro usuario do seed."""
    target = admin_login or "admin"
    if not _RE_SEED_LOGIN.fullmatch(target):
        raise ValueError("--admin-login invalido: use de 3 a 30 caracteres a-z, 0-9, ponto, _ ou -")
    if any(login == target and profile != "ADMINISTRADOR" for login, _name, profile in DEFAULT_USERS):
        raise ValueError("--admin-login %s e um usuario do seed com outro perfil" % target)
    users = [(login, admin_name if (login == target and admin_name) else name, profile, login == target)
             for login, name, profile in DEFAULT_USERS]
    if target not in [u[0] for u in DEFAULT_USERS]:
        users.append((target, admin_name or "Administrador", "ADMINISTRADOR", True))
    return users


# Hash PBKDF2 da senha padrao de homologacao/demonstracao (senha: Sss@Homolog2026!)
HOMOLOGATION_DEFAULT_PASSWORD_HASH = "pbkdf2_sha256$200000$8007db1bd770663178d0f1b1a129140c$9d9604af27e21326e982e5e7c64bfdd868c0995a97181b5a9695149755852d63"

# Catalogo padrao de parametros reutilizaveis de utilitarios (codigo, param_nomeado, label, descricao, tipo, opcoes, vpadrao)
DEFAULT_PARAMETERS = (
    ("arq_origem", "--origem", "Arquivo ou Pasta de Origem", "Caminho do arquivo ou pasta a ser processado", "TEXT", None, None),
    ("arq_destino", "--destino", "Arquivo ou Pasta de Destino", "Caminho do arquivo de saida ou diretorio destino", "TEXT", None, None),
    ("arq_zip", "--arquivo-zip", "Arquivo ZIP", "Caminho do pacote compactado .zip", "TEXT", None, None),
    ("arq_tar", "--arquivo-tar", "Arquivo TAR.GZ", "Caminho do pacote compactado .tar.gz", "TEXT", None, None),
    ("nivel_compressao", "--nivel", "Nivel de Compressao (1-9)", "Nivel de compactacao zlib de 1 (rapido) a 9 (maximo)", "NUMBER", None, "6"),
    ("linhas_por_parte", "--linhas-por-parte", "Linhas por Parte", "Quantidade maxima de linhas em cada parte dividida", "NUMBER", None, "1000"),
    ("prefixo_saida", "--prefixo-saida", "Prefixo dos Arquivos Gerados", "Prefixo do caminho das partes geradas", "TEXT", None, "/tmp/parte_"),
    ("padrao_origem", "--padrao-origem", "Padrao de Origem (Glob)", "Mascara glob dos arquivos a serem juntados (ex: /tmp/parte_*)", "TEXT", None, "/tmp/parte_*"),
    ("enc_origem", "--enc-origem", "Codificacao de Origem", "Codificacao de caracteres atual do arquivo", "SELECT", '{"ISO-8859-1":"ISO-8859-1 (Latin1)","UTF-8":"UTF-8","CP1252":"Windows CP1252","ASCII":"ASCII"}', "ISO-8859-1"),
    ("enc_destino", "--enc-destino", "Codificacao de Destino", "Nova codificacao de caracteres desejada", "SELECT", '{"UTF-8":"UTF-8","ISO-8859-1":"ISO-8859-1 (Latin1)","CP1252":"Windows CP1252"}', "UTF-8"),
    ("termo_busca", "--busca", "Texto a Localizar", "String ou termo a ser pesquisado nas linhas", "TEXT", None, None),
    ("termo_substituicao", "--substituicao", "Texto Substituto", "Nova string que substituira o texto localizado", "TEXT", None, None),
    ("flag_ordenar", "--ordenar", "Ordenar Resultado", "Indica se deve ordenar alfabeticamente ou manter ordem", "SELECT", '{"S":"Sim (Ordenar)","N":"Nao (Preservar ordem)"}', "S"),
    ("tipo_hash", "--algoritmo", "Algoritmo de Hash", "Algoritmo criptografico de integridade", "SELECT", '{"sha256":"SHA-256 (Recomendado)","md5":"MD5","sha1":"SHA-1"}', "sha256"),
    ("termo_filtro", "--padrao", "Padrao de Filtragem", "Texto a ser filtrado nas linhas do arquivo", "TEXT", None, None),
    ("flag_inverter", "--inverter", "Inverter Selecao", "Se ativado, seleciona as linhas que nao possuem o padrao", "SELECT", '{"N":"Nao (Manter correspondencias)","S":"Sim (Excluir correspondencias)"}', "N"),
    ("flag_numerico", "--numerico", "Ordenacao Numerica", "Trata o inicio das linhas como valor numerico", "SELECT", '{"N":"Nao (Alfanumerica)","S":"Sim (Numerica)"}', "N"),
    ("flag_reverso", "--reverso", "Ordem Reversa (Decrescente)", "Ordena de tras para frente", "SELECT", '{"N":"Nao (Crescente)","S":"Sim (Decrescente)"}', "N"),
    ("caminho_arquivo", None, "Caminho do Arquivo", "Caminho do arquivo a ser analisado", "TEXT", None, None),
)

# Catalogo padrao de scripts utilitarios de demonstracao (nome, descricao, grupo, categoria, etapa, interpretador, path_file, param_type, max_par, timeout_seg, params)
DEFAULT_SCRIPTS = (
    ("zipar_arquivos", "Compacta arquivo ou pasta em formato ZIP", "UTILITARIOS", "ARQUIVOS", "COMPACTACAO", "python3", "utilitarios/zipar_arquivos.py", "NAMED", 2, 1800, (
        ("arq_origem", 1, "Y", None),
        ("arq_destino", 2, "Y", None),
        ("nivel_compressao", 3, "N", "6"),
    )),
    ("descompactar_zip", "Extrai arquivos de pacote ZIP para pasta destino com protecao segura", "UTILITARIOS", "ARQUIVOS", "DESCOMPACTACAO", "python3", "utilitarios/descompactar_zip.py", "NAMED", 2, 1800, (
        ("arq_zip", 1, "Y", None),
        ("arq_destino", 2, "Y", None),
    )),
    ("quebrar_arquivo", "Divide arquivo texto em partes menores por quantidade de linhas", "UTILITARIOS", "ARQUIVOS", "DIVISAO", "python3", "utilitarios/quebrar_arquivo.py", "NAMED", 2, 1800, (
        ("arq_origem", 1, "Y", None),
        ("linhas_por_parte", 2, "N", "1000"),
        ("prefixo_saida", 3, "N", "/tmp/parte_"),
    )),
    ("juntar_arquivos", "Concatena blocos de arquivos ordenados em arquivo consolidado final", "UTILITARIOS", "ARQUIVOS", "CONCATENACAO", "python3", "utilitarios/juntar_arquivos.py", "NAMED", 2, 1800, (
        ("padrao_origem", 1, "Y", "/tmp/parte_*"),
        ("arq_destino", 2, "Y", None),
    )),
    ("converter_encoding", "Converte codificacao de caracteres de arquivo texto (ex: ISO-8859-1 para UTF-8)", "UTILITARIOS", "ARQUIVOS", "CONVERSAO", "python3", "utilitarios/converter_encoding.py", "NAMED", 2, 1800, (
        ("arq_origem", 1, "Y", None),
        ("arq_destino", 2, "Y", None),
        ("enc_origem", 3, "N", "ISO-8859-1"),
        ("enc_destino", 4, "N", "UTF-8"),
    )),
    ("substituir_texto", "Localiza e substitui texto em arquivo gerando copia atualizada", "UTILITARIOS", "ARQUIVOS", "TRANSFORMACAO", "python3", "utilitarios/substituir_texto.py", "NAMED", 2, 1800, (
        ("arq_origem", 1, "Y", None),
        ("arq_destino", 2, "Y", None),
        ("termo_busca", 3, "Y", None),
        ("termo_substituicao", 4, "Y", None),
    )),
    ("remover_duplicadas", "Remove linhas duplicadas de arquivo texto preservando ordem ou ordenando", "UTILITARIOS", "ARQUIVOS", "HIGIENIZACAO", "python3", "utilitarios/remover_duplicadas.py", "NAMED", 2, 1800, (
        ("arq_origem", 1, "Y", None),
        ("arq_destino", 2, "Y", None),
        ("flag_ordenar", 3, "N", "S"),
    )),
    ("gerar_hash_arquivo", "Calcula hash criptografico (SHA256, MD5, SHA1) para conferencia de integridade", "UTILITARIOS", "ARQUIVOS", "AUDITORIA", "python3", "utilitarios/gerar_hash_arquivo.py", "NAMED", 2, 1800, (
        ("arq_origem", 1, "Y", None),
        ("tipo_hash", 2, "N", "sha256"),
    )),
    ("compactar_targz", "Cria pacote compactado .tar.gz a partir de arquivo ou pasta", "UTILITARIOS", "ARQUIVOS", "COMPACTACAO", "bash", "utilitarios/compactar_targz.sh", "NAMED", 2, 1800, (
        ("arq_origem", 1, "Y", None),
        ("arq_destino", 2, "Y", None),
    )),
    ("descompactar_targz", "Extrai pacote compactado .tar.gz para pasta destino com verificacao", "UTILITARIOS", "ARQUIVOS", "DESCOMPACTACAO", "bash", "utilitarios/descompactar_targz.sh", "NAMED", 2, 1800, (
        ("arq_tar", 1, "Y", None),
        ("arq_destino", 2, "Y", None),
    )),
    ("contar_linhas_arquivo", "Conta linhas, palavras e bytes de arquivo texto (modo posicional/sequencial)", "UTILITARIOS", "ARQUIVOS", "ANALISE", "sh", "utilitarios/contar_linhas_arquivo.sh", "POSITIONAL", 2, 600, (
        ("caminho_arquivo", 1, "Y", None),
    )),
    ("filtrar_linhas", "Filtra linhas de arquivo baseado em padrao de texto com opcao de inverter", "UTILITARIOS", "ARQUIVOS", "FILTRAGEM", "bash", "utilitarios/filtrar_linhas.sh", "NAMED", 2, 1800, (
        ("arq_origem", 1, "Y", None),
        ("arq_destino", 2, "Y", None),
        ("termo_filtro", 3, "Y", None),
        ("flag_inverter", 4, "N", "N"),
    )),
    ("ordenar_arquivo", "Ordena linhas de arquivo texto com opcoes numerica e reversa", "UTILITARIOS", "ARQUIVOS", "ORGANIZACAO", "sh", "utilitarios/ordenar_arquivo.sh", "NAMED", 2, 1800, (
        ("arq_origem", 1, "Y", None),
        ("arq_destino", 2, "Y", None),
        ("flag_numerico", 3, "N", "N"),
        ("flag_reverso", 4, "N", "N"),
    )),
    ("limpar_linhas_vazias", "Remove espacos em branco excedentes e linhas vazias de arquivo texto", "UTILITARIOS", "ARQUIVOS", "HIGIENIZACAO", "bash", "utilitarios/limpar_linhas_vazias.sh", "NAMED", 2, 1800, (
        ("arq_origem", 1, "Y", None),
        ("arq_destino", 2, "Y", None),
    )),
)

# -----------------------------------------------------------------------------
# Dicionario de Governanca de Dados (Metadados para COMMENT ON TABLE/COLUMN)
# -----------------------------------------------------------------------------
RECORD_COLUMN_DESCRIPTIONS = {
    "created_at": "Data e hora da criacao do registro no banco de dados (imutavel)",
    "created_by": "Identificador do usuario ou servico responsavel pela criacao (imutavel)",
    "updated_at": "Data e hora da ultima alteracao de negocio (nulo ate a primeira alteracao)",
    "updated_by": "Identificador do usuario ou servico responsavel pela ultima alteracao",
}

TABLE_COMMENTS = {
    "environments": "Cadastro de ambientes operacionais para execucao de rotinas (PRODUCAO, HOMOLOGACAO, CLONES)",
    "profiles": "Perfis de acesso para autorizacao baseada em papeis (RBAC)",
    "features": "Catalogo canonico de permissoes e operacoes controladas pelo sistema",
    "profile_feature": "Matriz associativa de permissoes que vincula perfis a funcionalidades autorizadas",
    "profile_env": "Associacao que delimita os ambientes onde cada perfil possui autorizacao",
    "scripts": "Catalogo de rotinas e scripts homologados para execucao automatizada",
    "profile_script": "Associacao que define quais rotinas cada perfil tem permissao para disparar",
    "script_env": "Homologacao tecnica que associa rotinas aos ambientes onde podem rodar",
    "users": "Cadastro de operadores do sistema, credenciais e controle de sessao",
    "parameters": "Dicionario de perguntas, variaveis e flags reutilizaveis em scripts",
    "script_param": "Composicao e ordenacao dos parametros exigidos por cada rotina",
    "schedules": "Regras de execucao periodica automatica ou avulsa de rotinas",
    "tickets": "Fila de execucao, ciclo de vida e historico de execucao de scripts",
    "agents": "Registro, versao e sinais de vida dos daemons executores instalados",
    "audit": "Trilha de auditoria imutavel para conformidade e rastreabilidade",
    "control": "Linha unica de controle global com a versao do esquema instalada",
    "upload_dirs": "Diretorios fisicos de Upload em disco gerenciados pela interface Web e injetados no sss_context.env (Fase 2)",
    "param_records": "Registros de parametros globais sincronizados pelo agente em params.csv (SSS_PARAMS_CSV)",
    "agent_envs": "Vinculo que define quais agentes atendem cada ambiente (lido pelo agente a cada ciclo)",
    "settings": "Valores configurados das chaves do catalogo por escopo; sem linha vale o padrao do sistema (CR-040)",
    "exec_groups": "Grupos de execucao: scripts que rodam em sequencia, cada passo como um ticket comum (CR-042)",
    "exec_group_steps": "Passos ordenados de cada grupo de execucao: script, ambiente, regra de falha e respostas fixas",
    "group_runs": "Execucoes de grupo; uma em andamento por grupo, avancada pelo ciclo do orquestrador (CR-042)",
    "group_run_steps": "Passos de cada execucao de grupo, com o snapshot do disparo e o ticket atual do passo",
}

COLUMN_COMMENTS = {
    "environments": {
        "id": "Identificador unico sequencial do ambiente (chave primaria)",
        "name": "Nome mnemonico unico do ambiente em maiusculas (chave natural imutavel)",
        "description": "Descricao detalhada do ambiente, servidor host e finalidade",
        "connection": "String de conexao ou alias DSN/TNS sugerido para o banco de dados do ambiente",
        "environment_user": "Usuario do banco de dados do ambiente; credencial opcional",
        "environment_password_enc": "Senha do ambiente cifrada no formato enc1; nunca armazenada em claro",
        "active": "Indicador de vigencia do ambiente (Y=Ativo, N=Inativo)",
        "is_production": "Ambiente de producao: o disparo mostra alerta e confirmacao em vermelho (Y/N)",
    },
    "profiles": {
        "id": "Identificador unico sequencial do perfil (chave primaria)",
        "name": "Nome unico de identificacao do perfil (ex: ADMINISTRADOR, OPERADOR)",
        "description": "Finalidade e escopo de atuacao dos usuarios vinculados ao perfil",
        "is_admin": "Indicador de perfil com poderes administrativos plenos (Y/N)",
        "perm_version": "Versao incremental das permissoes para invalidacao de sessoes ativas",
        "active": "Indicador de vigencia do perfil no sistema (Y=Ativo, N=Inativo)",
    },
    "features": {
        "id": "Identificador unico sequencial da funcionalidade (chave primaria)",
        "code": "Codigo mnemonico unico da operacao (ex: EXEC_SCRIPT, VIEW_LOGS, CANCEL_TICKET)",
        "module": "Modulo funcional do sistema ao qual a operacao pertence (OPERATION, ADMIN)",
        "name": "Nome amigavel de exibicao da funcionalidade na interface",
        "description": "Descricao clara das acoes permitidas por esta funcionalidade",
        "active": "Indicador de vigencia da funcionalidade no sistema (Y/N)",
    },
    "profile_feature": {
        "id": "Identificador unico sequencial do vinculo (chave primaria)",
        "profile_id": "Identificador do perfil associado (FK para tbsss_profiles)",
        "feature_id": "Identificador da funcionalidade autorizada (FK para tbsss_features)",
    },
    "profile_env": {
        "id": "Identificador unico sequencial do vinculo (chave primaria)",
        "profile_id": "Identificador do perfil autorizado (FK para tbsss_profiles)",
        "environment_id": "Identificador do ambiente autorizado (FK para tbsss_environments)",
    },
    "scripts": {
        "id": "Identificador unico sequencial do script (chave primaria)",
        "name": "Nome unico da rotina (ex: carga_diaria, relatorio_mensal)",
        "description": "Detalhamento da finalidade, regras e impacto da execucao do script",
        "interpreter": "Interpretador do cadastro (python, python3, sh, bash), usado quando nem o digitado nem o #! existem no servidor",
        "path_file": "Caminho normalizado do script: absoluto ou relativo a [agent] script_base_dir de cada agente",
        "script_group": "Grupo de exibicao da rotina na tela (obrigatorio, ate 50 caracteres)",
        "category": "Categoria de negocio ou agrupador funcional da rotina (obrigatorio, ate 50 caracteres)",
        "stage": "Etapa do processo de negocio a que a rotina pertence (obrigatorio, ate 50 caracteres)",
        "param_type": "Montagem dos argumentos (NAMED, POSITIONAL, NONE)",
        "max_parallel_env": "Maximo de execucoes simultaneas da rotina no mesmo ambiente",
        "timeout_s": "Tempo maximo de execucao em segundos; nulo usa o script_timeout_s do agente",
        "active": "Indicador de disponibilidade da rotina para novas execucoes (Y/N)",
        "sort_order": "Ordem de exibicao no catalogo e no disparo (0 a 99999, padrao 100; empate pelo nome)",
    },
    "profile_script": {
        "id": "Identificador unico sequencial do vinculo (chave primaria)",
        "profile_id": "Identificador do perfil autorizado (FK para tbsss_profiles)",
        "script_id": "Identificador da rotina homologada (FK para tbsss_scripts)",
    },
    "script_env": {
        "id": "Identificador unico sequencial da homologacao (chave primaria)",
        "script_id": "Identificador do script homologado (FK para tbsss_scripts)",
        "environment_id": "Identificador do ambiente onde a rotina e permitida (FK para tbsss_environments)",
    },
    "users": {
        "id": "Identificador unico sequencial do usuario (chave primaria)",
        "login": "Identificador de login do usuario (chave natural imutavel)",
        "name": "Nome completo do operador para identificacao",
        "password_hash": "Hash criptografico da senha gerado via PBKDF2-SHA256 (200k iteracoes)",
        "profile_id": "Identificador do perfil de acesso atribuido (FK para tbsss_profiles)",
        "active": "Indicador se o usuario esta ativo (Y=Ativo, N=Bloqueado/Inativo)",
        "session_epoch": "Contador de revogacao de sessoes ativas para seguranca",
        "failed_attempts": "Numero de tentativas consecutivas de autenticacao incorretas",
        "locked_until": "Data e hora limite de bloqueio temporario por excesso de falhas",
        "last_login_at": "Data e hora do ultimo login bem-sucedido",
        "password_changed_at": "Data e hora da ultima troca de senha",
    },
    "parameters": {
        "id": "Identificador unico sequencial do parametro (chave primaria)",
        "code": "Codigo mnemonico unico do parametro (ex: DATA_REF, FORMATO)",
        "param_flag": "Opcao de linha de comando do parametro (ex: --data, -f), usada na montagem NAMED",
        "label": "Rotulo de exibicao amigavel apresentado no formulario ao usuario",
        "component_type": "Tipo de componente visual (TEXTO, NUMERO, DATA, SELECT, RADIO, CHECKBOX)",
        "description": "Texto explicativo de orientacao ao operador",
        "validation_regex": "Expressao regular segura para validacao do valor inserido",
        "options_json": "Opcoes selecionaveis em formato JSON para componentes do tipo lista",
        "default_value": "Valor pre-definido padrao sugerido no formulario",
        "sensitive": "Indicador se o dado e confidencial e deve ser mascarado em logs (Y/N)",
        "active": "Indicador de vigencia do parametro no sistema (Y/N)",
    },
    "script_param": {
        "id": "Identificador unico sequencial da associacao (chave primaria)",
        "script_id": "Identificador do script (FK para tbsss_scripts)",
        "parameter_id": "Identificador do parametro associado (FK para tbsss_parameters)",
        "sort_order": "Posicao de apresentacao do campo no questionario de execucao",
        "required": "Indicador se o preenchimento e mandatorio para esta rotina (Y/N)",
        "default_value_override": "Valor padrao especifico que sobrescreve o valor do parametro para este script",
    },
    "schedules": {
        "id": "Identificador unico sequencial do agendamento (chave primaria)",
        "name": "Titulo descritivo da regra de agendamento",
        "script_id": "Identificador da rotina a ser executada (FK para tbsss_scripts)",
        "environment": "Nome do ambiente onde a rotina deve ser disparada (FK para tbsss_environments)",
        "user_id": "Operador responsavel pelo agendamento (FK para tbsss_users)",
        "priority": "Nivel de prioridade da execucao (1=Critico a 4=Baixa)",
        "recurrence_type": "Tipo de periodicidade (ONCE, DAILY, WEEKLY, MONTHLY, CRON)",
        "cron_expression": "Expressao cron no formato padrao de 5 campos (minuto hora dia mes dsem)",
        "run_time": "Horario de disparo no formato HH:MM para recorrencias diarias/semanais/mensais",
        "week_days": "Dias da semana selecionados (1=Dom a 7=Sab) para agendamento semanal",
        "month_day": "Dia do mes (1 a 31) para agendamento mensal",
        "params_json": "Parametros congelados configurados para o agendamento em JSON (VARCHAR2)",
        "start_date": "Data inicial de vigencia do agendamento",
        "end_date": "Data final limite para expiracao do agendamento",
        "next_run_at": "Data e hora exatas calculadas para o proximo disparo",
        "last_run_at": "Data e hora em que ocorreu o ultimo disparo",
        "last_ticket_id": "Identificador do ticket mais recente gerado por esta regra",
        "pause_reason": "Motivo formal em caso de suspensao da regra (ex: USER_INACTIVE, MANUAL)",
        "active": "Indicador de vigencia da regra (Y=Ativo, N=Pausado/Concluido)",
    },
    "tickets": {
        "id": "Identificador unico sequencial do ticket de execucao (chave primaria)",
        "script_id": "Identificador da rotina solicitada (FK para tbsss_scripts)",
        "environment": "Nome do ambiente alvo da execucao (FK para tbsss_environments)",
        "requested_by": "Login do operador que solicitou a execucao (FK para tbsss_users)",
        "source_ip": "Endereco IP do cliente que originou o pedido",
        "agent_id": "Identificador do daemon do agente que executou o ticket",
        "status": "Situacao da execucao (PENDING, RUNNING, SUCCESS, FAILED, CANCELLED)",
        "priority": "Prioridade de atendimento na fila (1=Critico, 2=Alta, 3=Normal, 4=Baixa)",
        "cancel_requested": "Indicador se o cancelamento foi requisitado pelo operador (Y/N)",
        "process_id": "Identificador do processo (PID) no sistema operacional do servidor",
        "process_start": "Identidade do processo do script (instante de inicio no sistema operacional)",
        "script_path": "Caminho real do script executado, resolvido pelo agente (CR-023); vazio antes do inicio",
        "interpreter_path": "Interpretador digitado no disparo (caminho ou nome, CR-026); vazio quando nao informado",
        "interpreter_used": "Interpretador executado (digitado, #! ou do cadastro, CR-027); vazio antes do inicio",
        "return_code": "Codigo de retorno do script (0=sucesso; negativo para fim forcado pelo SSS)",
        "scheduled_at": "Data e hora agendadas para o processamento",
        "started_at": "Data e hora efetivas do inicio da execucao pelo agente",
        "finished_at": "Data e hora de conclusao ou encerramento da execucao",
        "heartbeat_at": "Data e hora da ultima confirmacao de atividade do processo",
        "parent_ticket_id": "Identificador do ticket pai em caso de reexecucao",
        "schedule_id": "Identificador da regra de agendamento de origem (se houver)",
        "status_reason": "Codigo tecnico do motivo de falha ou cancelamento",
        "submitted_params": "Copia fiel dos parametros de entrada fornecidos na solicitacao (VARCHAR2)",
    },
    "agents": {
        "id": "Identificador unico sequencial do agente (chave primaria)",
        "code": "Codigo identificador unico do agente (ex: agt-node01)",
        "hostname": "Nome de rede (hostname) da maquina servidora do agente",
        "daemon_pid": "Identificador de processo (PID) do daemon no servidor",
        "version": "Versao do software do servico em execucao no agente",
        "environments": "Lista separada por virgulas dos ambientes atendidos por este no",
        "platform": "Sistema operacional da maquina servidora (POSIX)",
        "script_base_dir": "Pasta base dos scripts com caminho relativo ([agent] script_base_dir); vazio sem base",
        "critical_config": "Configuracao critica que deve ser igual em todos os agentes ativos",
        "status": "Estado de operacao do no (ACTIVE, STOPPED)",
        "started_at": "Data e hora de inicializacao do daemon",
        "heartbeat_at": "Data e hora do sinal periodico de disponibilidade mais recente",
    },
    "audit": {
        "id": "Identificador unico sequencial do evento de auditoria (chave primaria)",
        "created_at": "Data e hora exatas da realizacao do evento auditado",
        "actor": "Identificador do operador ou servico que executou a acao",
        "source_ip": "Endereco IP do cliente que solicitou a operacao",
        "action": "Codigo mnemonico da acao executada (ex: CREATE, TICKET_CREATE)",
        "entity": "Nome da tabela ou entidade alvo afetada",
        "entity_id": "Identificador numerico do registro alvo afetado",
        "detail": "Texto descritivo ou dados em formato estruturado sobre o evento",
    },
    "control": {
        "id": "Identificador unico da linha de controle global (sempre 1)",
        "schema_version": "Numero da versao estrutural do banco de dados atualmente instalada",
        "version_applied_at": "Data e hora de aplicacao da versao de esquema atual",
        "version_applied_by": "Identificador de quem realizou a aplicacao do esquema",
    },
    "upload_dirs": {
        "id": "Identificador unico sequencial do diretorio de Upload (chave primaria)",
        "code": "Codigo POSIX unico em maiusculas (ex.: CARGA_FISCAL), usado em SSS_UPLOAD_<CODE>_DIR",
        "name": "Nome de exibicao do diretorio na interface Web",
        "path": "Caminho fisico em disco (ou relativo a shared_base_dir resolvido no cadastro)",
        "allow_upload": "Permite enviar arquivos e criar subpastas no explorador (Y/N)",
        "allow_download": "Permite baixar arquivos e subpastas compactadas em zip (Y/N)",
        "allow_delete": "Permite excluir arquivos e subpastas no explorador (Y/N)",
        "active": "Indicador de vigencia do diretorio (Y=Ativo, N=Inativo)",
    },
    "param_records": {
        "id": "Identificador unico sequencial do registro de parametro CSV (chave primaria)",
        "group_code": "Codigo de agrupamento do conjunto de parametros (ate 500 caracteres)",
        "active": "Indicador de vigencia do registro para exportacao em params.csv (Y=Ativo, N=Inativo)",
        "sort_order": "Ordem de classificacao dentro do grupo na exportacao em params.csv",
        "description": "Descricao ou finalidade do registro de parametro",
        "val_01": "Valor posicional 01 exportado no params.csv (ate 500 caracteres)",
        "val_02": "Valor posicional 02 exportado no params.csv (ate 500 caracteres)",
        "val_03": "Valor posicional 03 exportado no params.csv (ate 500 caracteres)",
        "val_04": "Valor posicional 04 exportado no params.csv (ate 500 caracteres)",
        "val_05": "Valor posicional 05 exportado no params.csv (ate 500 caracteres)",
        "val_06": "Valor posicional 06 exportado no params.csv (ate 500 caracteres)",
        "val_07": "Valor posicional 07 exportado no params.csv (ate 500 caracteres)",
        "val_08": "Valor posicional 08 exportado no params.csv (ate 500 caracteres)",
        "val_09": "Valor posicional 09 exportado no params.csv (ate 500 caracteres)",
        "val_10": "Valor posicional 10 exportado no params.csv (ate 500 caracteres)",
    },
    "agent_envs": {
        "id": "Identificador unico sequencial do vinculo (chave primaria)",
        "agent_code": "Codigo do agente (agente*) que atende o ambiente, mesmo de tbsss_agents.code",
        "environment_id": "Identificador do ambiente atendido (FK para tbsss_environments)",
    },
    "settings": {
        "id": "Identificador unico sequencial da configuracao (chave primaria)",
        "scope": "Escopo da chave: GLOBAL, um agente (agente*) ou uma instancia web (web*)",
        "setting_key": "Chave do catalogo sss_config.SCHEMA (nome tecnico em ingles)",
        "setting_value": "Valor configurado em texto, validado pelo catalogo antes de gravar",
    },
    "exec_groups": {
        "id": "Identificador unico sequencial do grupo (chave primaria)",
        "name": "Nome unico do grupo de execucao",
        "description": "Finalidade do grupo, mostrada na tela",
        "active": "Indicador de vigencia do grupo; inativo nao e disparado nem retomado (Y/N)",
    },
    "exec_group_steps": {
        "id": "Identificador unico sequencial do passo (chave primaria)",
        "group_id": "Grupo ao qual o passo pertence",
        "step_order": "Posicao do passo no grupo, de 1 em diante, sem buracos",
        "script_id": "Script executado no passo",
        "environment": "Ambiente em que o passo roda",
        "on_failure": "O que fazer quando o passo falha: STOP encerra a execucao, CONTINUE segue para o proximo",
        "params_json": "Respostas fixas do passo, no formato do params_json dos agendamentos",
    },
    "group_runs": {
        "id": "Identificador unico sequencial da execucao (chave primaria)",
        "group_id": "Grupo executado",
        "status": "Situacao da execucao (RUNNING, SUCCESS, FAILED, CANCELLED)",
        "priority": "Prioridade dos tickets da execucao (1 a 4)",
        "requested_by": "Login de quem disparou; solicitante dos tickets da execucao",
        "source_ip": "IP de origem do disparo",
        "current_step": "Passo em andamento ou o ultimo que rodou",
        "step_count": "Numero de passos do snapshot da execucao",
        "started_at": "Data e hora do disparo ou da ultima retomada",
        "finished_at": "Data e hora do fim da execucao; limpa na retomada",
    },
    "group_run_steps": {
        "id": "Identificador unico sequencial do passo da execucao (chave primaria)",
        "run_id": "Execucao a qual o passo pertence",
        "step_order": "Posicao do passo na execucao",
        "script_id": "Script do passo, copiado do cadastro no disparo",
        "environment": "Ambiente do passo, copiado do cadastro no disparo",
        "on_failure": "Regra de falha do passo, copiada do cadastro no disparo (STOP ou CONTINUE)",
        "submitted_params": "Snapshot do passo compilado no disparo, copiado para o ticket na criacao",
        "ticket_id": "Ticket atual do passo; na retomada, o ticket novo",
        "status": "Situacao do passo (WAITING = nao rodou, QUEUED, SUCCESS, FAILED, CANCELLED)",
    },
}


def _format_column(col_name, col_info):
    """Formata a declaracao de uma coluna em CREATE TABLE."""
    parts = [col_name, col_info["tipo"]]
    if col_info.get("default") is not None:
        parts.append("DEFAULT {}".format(col_info["default"]))
    if col_info.get("not_null"):
        parts.append("NOT NULL")
    return "    {}".format(" ".join(parts))


def build_ddl_statements(owner, prefix):
    """Gera todas as instrucoes DDL em ordem estrita de fases (README §11.1).

    Fases:
      1. Sequences (sq_*)
      2. Tabelas sem FK
      3. PK, UK e CK
      4. FKs
      5. Indices (incluindo FBIs e UNIQUE FBIs)
      6. Triggers (_bi e _bu de imutabilidade)

    Retorna lista de ItemDDL(fase, tipo, nome, sql, entidade).
    """
    sql_ident.validate_owner(owner)
    sql_ident.validate_prefix(prefix)
    schema = sql_ident.names(prefix)
    statements = []

    # -------------------------------------------------------------------------
    # FASE 1: Sequences
    # -------------------------------------------------------------------------
    for entity, t in schema.items():
        seq_name = t["sequence"]
        sql = "CREATE SEQUENCE {}.{} START WITH 1 INCREMENT BY 1 CACHE 20 NOCYCLE".format(
            owner, seq_name
        )
        statements.append(DDLItem(1, "SEQUENCE", seq_name, sql, entity))

    # -------------------------------------------------------------------------
    # FASE 2: Tabelas
    # -------------------------------------------------------------------------
    for entity, t in schema.items():
        table_name = t["tabela"]
        rows_cols = [_format_column(c_name, c_info) for c_name, c_info in t["colunas"].items()]
        body = ",\n".join(rows_cols)

        sql = "CREATE TABLE {}.{} (\n{}\n)".format(owner, table_name, body)
        statements.append(DDLItem(2, "TABLE", table_name, sql, entity))

    # -------------------------------------------------------------------------
    # FASE 3: Constraints (PK, UK, CK)
    # -------------------------------------------------------------------------
    for entity, t in schema.items():
        table_name = t["tabela"]

        # PK
        pk_name = t["pk"]
        columns_pk = ", ".join(sql_ident.TABLES[entity]["pk"]["colunas"])
        sql_pk = "ALTER TABLE {}.{} ADD CONSTRAINT {} PRIMARY KEY ({})".format(
            owner, table_name, pk_name, columns_pk
        )
        statements.append(DDLItem(3, "CONSTRAINT", pk_name, sql_pk, entity))

        # UKs
        for uk_name, uk_def in t["uks"].items():
            columns_uk = ", ".join(uk_def["colunas"])
            sql_uk = "ALTER TABLE {}.{} ADD CONSTRAINT {} UNIQUE ({})".format(
                owner, table_name, uk_name, columns_uk
            )
            statements.append(DDLItem(3, "CONSTRAINT", uk_name, sql_uk, entity))

        # CKs
        for ck_name, ck_def in t["cks"].items():
            expr_ck = ck_def["expr"]
            sql_ck = "ALTER TABLE {}.{} ADD CONSTRAINT {} CHECK ({})".format(
                owner, table_name, ck_name, expr_ck
            )
            statements.append(DDLItem(3, "CONSTRAINT", ck_name, sql_ck, entity))

    # -------------------------------------------------------------------------
    # FASE 4: Constraints (FK)
    # -------------------------------------------------------------------------
    for entity, t in schema.items():
        table_name = t["tabela"]
        for fk_name, fk_def in t["fks"].items():
            cols_fk = ", ".join(fk_def["colunas"])
            ref_table = fk_def["ref_tabela"]
            ref_cols = ", ".join(fk_def["ref_colunas"])
            on_del = " ON DELETE {}".format(fk_def["on_delete"]) if fk_def.get("on_delete") else ""
            sql_fk = "ALTER TABLE {}.{} ADD CONSTRAINT {} FOREIGN KEY ({}) REFERENCES {}.{} ({}){}".format(
                owner, table_name, fk_name, cols_fk, owner, ref_table, ref_cols, on_del
            )
            statements.append(DDLItem(4, "CONSTRAINT", fk_name, sql_fk, entity))

    # -------------------------------------------------------------------------
    # FASE 5: Indices
    # -------------------------------------------------------------------------
    for entity, t in schema.items():
        table_name = t["tabela"]
        for ix_name, ix_def in t["indices"].items():
            is_fbi = ix_def.get("fbi", False)
            is_single = ix_def.get("unico", False)

            if is_fbi:
                expr = ix_def["expr"]
                if is_single:
                    sql_ix = "CREATE UNIQUE INDEX {}.{} ON {}.{} {}".format(
                        owner, ix_name, owner, table_name, expr
                    )
                else:
                    sql_ix = "CREATE INDEX {}.{} ON {}.{} {}".format(
                        owner, ix_name, owner, table_name, expr
                    )
            else:
                cols_ix = ", ".join(ix_def["colunas"])
                sql_ix = "CREATE INDEX {}.{} ON {}.{} ({})".format(
                    owner, ix_name, owner, table_name, cols_ix
                )

            statements.append(DDLItem(5, "INDEX", ix_name, sql_ix, entity))

    # -------------------------------------------------------------------------
    # FASE 6: Triggers (_bi e _bu)
    # -------------------------------------------------------------------------
    for entity, t in schema.items():
        table_name = t["tabela"]
        seq_name = t["sequence"]
        tr_bi_name = t["trigger_bi"]

        # Trigger BEFORE INSERT condicional (template literal AGENTS §4.2) com cabecalho de governanca
        sql_tr_bi = (
            "-- ==============================================================================\n"
            "-- TRIGGER: {owner}.{trigger_name}\n"
            "-- TABELA ALVO: {owner}.{table_name}\n"
            "-- EVENTO: BEFORE INSERT ON {owner}.{table_name} FOR EACH ROW\n"
            "-- FINALIDADE DE GOVERNANCA: Atribuicao automatica condicional de PK via sequence\n"
            "-- {owner}.{sequence_name}. Preserva ID explicitamente informado (migracoes/carga).\n"
            "-- REGRA: AGENTS.md §4.2 e README §10.\n"
            "-- ==============================================================================\n"
            "CREATE OR REPLACE TRIGGER {owner}.{trigger_name}\n"
            "BEFORE INSERT ON {owner}.{table_name}\n"
            "FOR EACH ROW\n"
            "BEGIN\n"
            "    IF :NEW.id IS NULL THEN\n"
            "        SELECT {owner}.{sequence_name}.NEXTVAL INTO :NEW.id FROM DUAL;\n"
            "    END IF;\n"
            "END;"
        ).format(
            owner=owner,
            trigger_name=tr_bi_name,
            table_name=table_name,
            sequence_name=seq_name,
        )
        statements.append(DDLItem(6, "TRIGGER", tr_bi_name, sql_tr_bi, entity))

        # Trigger BEFORE UPDATE imutavel (quando configurada) com cabecalho de governanca
        if t.get("trigger_bu") and t.get("trigger_extra"):
            tr_bu_name = t["trigger_bu"]
            col_immutable = t["trigger_extra"]["coluna_imutavel"]
            sql_tr_bu = (
                "-- ==============================================================================\n"
                "-- TRIGGER: {owner}.{trigger_name}\n"
                "-- TABELA ALVO: {owner}.{table_name}\n"
                "-- EVENTO: BEFORE UPDATE ON {owner}.{table_name} FOR EACH ROW\n"
                "-- FINALIDADE DE GOVERNANCA: Garante a imutabilidade estrita da chave natural '{column}'.\n"
                "-- Bloqueia qualquer alteracao posterior de valor para preservar integridade de FKs.\n"
                "-- REGRA: README §10 e AGENTS.md §4.\n"
                "-- ==============================================================================\n"
                "CREATE OR REPLACE TRIGGER {owner}.{trigger_name}\n"
                "BEFORE UPDATE ON {owner}.{table_name}\n"
                "FOR EACH ROW\n"
                "BEGIN\n"
                "    IF :NEW.{column} <> :OLD.{column} THEN\n"
                "        RAISE_APPLICATION_ERROR(-20001, '{column} é imutável');\n"
                "    END IF;\n"
                "END;"
            ).format(
                owner=owner,
                trigger_name=tr_bu_name,
                table_name=table_name,
                column=col_immutable,
            )
            statements.append(DDLItem(6, "TRIGGER", tr_bu_name, sql_tr_bu, entity))

    return statements


def build_comment_statements(owner, prefix):
    """Gera declaracoes COMMENT ON TABLE e COMMENT ON COLUMN para todas as tabelas e colunas."""
    sql_ident.validate_owner(owner)
    sql_ident.validate_prefix(prefix)
    schema = sql_ident.names(prefix)
    commands = []

    for entity, t in schema.items():
        table_name = t["tabela"]
        desc_tab = TABLE_COMMENTS.get(entity, "Tabela {}".format(table_name))
        commands.append("COMMENT ON TABLE {}.{} IS '{}';".format(
            owner, table_name, _escape_sql(desc_tab)
        ))

        cols_entity = COLUMN_COMMENTS.get(entity, {})
        for c_name in t["colunas"]:
            if c_name in cols_entity:
                desc_col = cols_entity[c_name]
            elif c_name in RECORD_COLUMN_DESCRIPTIONS:
                desc_col = RECORD_COLUMN_DESCRIPTIONS[c_name]
            else:
                desc_col = "Coluna {} da tabela {}".format(c_name, table_name)
            commands.append("COMMENT ON COLUMN {}.{}.{} IS '{}';".format(
                owner, table_name, c_name, _escape_sql(desc_col)
            ))

    return commands


def build_ddl_script(owner, prefix, include_comments=True):
    """Gera script SQL completo pronto para visualizacao ou execucao via cliente."""
    statements = build_ddl_statements(owner, prefix)
    phases_titles = {
        1: "FASE 1: SEQUENCES",
        2: "FASE 2: TABELAS",
        3: "FASE 3: CONSTRAINTS (PK, UK, CK)",
        4: "FASE 4: CONSTRAINTS (FK)",
        5: "FASE 5: INDICES",
        6: "FASE 6: TRIGGERS",
    }

    rows = [
        "-- ==============================================================================",
        "-- Script Scheduling Service (SSS) - DDL Oracle 11gR2",
        "-- Gerado automaticamente a partir do registro sql_ident.py (F7.1)",
        "-- Owner: {}".format(owner),
        "-- Prefixo: {}".format(prefix),
        "-- ==============================================================================",
        "",
    ]

    phase_current = None
    for item in statements:
        if item.phase != phase_current:
            phase_current = item.phase
            rows.extend([
                "-- ------------------------------------------------------------------------------",
                "-- {}".format(phases_titles.get(phase_current, "FASE %d" % phase_current)),
                "-- ------------------------------------------------------------------------------",
                "",
            ])

        if item.kind == "TRIGGER":
            rows.append(item.sql)
            rows.append("/")
            rows.append("")
        else:
            rows.append(item.sql + ";")
            rows.append("")

    if include_comments:
        comments = build_comment_statements(owner, prefix)
        if comments:
            rows.extend([
                "-- ------------------------------------------------------------------------------",
                "-- FASE 7: DICIONARIO E GOVERNANCA DE DADOS (COMMENTS)",
                "-- ------------------------------------------------------------------------------",
                "",
            ])
            for c in comments:
                rows.append(c)
            rows.append("")

    return "\n".join(rows)


GRANT_ROLES = ("web", "agent")

# Tabelas dos grupos de execucao (CR-042, D-G1): entram no 01_deploy e, nos bancos v1 de 20 tabelas, pelo
# script aditivo 04_add_exec_groups (build_exec_groups_add_script).
EXEC_GROUP_ENTITIES = ("exec_groups", "exec_group_steps", "group_runs", "group_run_steps")  # CR-030: sem o papel purge; CR-032 (D8): sem o monitor


def build_grants_by_role(owner, prefix, user_roles):
    """Gera comandos GRANT para os usuarios informados por papel (README §11.1).

    user_roles: dict com mapeamento papel -> usuario Oracle, ex:
      {'web': 'sss_web', 'agent': 'sss_agente'}

    Nunca concede a PUBLIC. A conta de cada papel e validada como identificador Oracle (entra no
    texto do GRANT). Papel sem conta ou cuja conta e a dona do esquema nao recebe GRANT: o owner ja
    tem todos os privilegios e GRANT para si mesmo falha (ORA-01749); fica um comentario no lugar.
    """
    sql_ident.validate_owner(owner)
    sql_ident.validate_prefix(prefix)
    schema = sql_ident.names(prefix)
    commands = []

    unknown = sorted(set(user_roles or {}) - set(GRANT_ROLES))
    if unknown:
        raise ValueError("Papel de GRANT desconhecido: {}".format(", ".join(unknown)))
    user_roles = dict(user_roles or {})
    for role in GRANT_ROLES:
        usr = user_roles.get(role)
        if not usr:
            commands.append("-- papel {}: conta nao informada; nenhum GRANT gerado".format(role))
            continue
        try:
            sql_ident.validate_owner(usr)
        except ValueError:
            raise ValueError("Conta Oracle invalida para o papel {}".format(role))
        if usr.upper() == "PUBLIC":
            raise ValueError("PUBLIC nao pode receber GRANT (papel {})".format(role))
        if usr.upper() == owner.upper():
            commands.append("-- papel {}: usa a conta dona do esquema ({}); nenhum GRANT necessario".format(
                role, owner))
            user_roles[role] = None

    # 1. PAPEL: web
    usr_web = user_roles.get("web")
    if usr_web:
        registries_and_schedules = (
            "environments", "profiles", "features", "scripts",
            "users", "parameters", "schedules", "upload_dirs"
        )
        for ent in registries_and_schedules:
            commands.append("GRANT SELECT, INSERT, UPDATE ON {}.{} TO {};".format(
                owner, schema[ent]["tabela"], usr_web
            ))

        associations = (
            "profile_feature", "profile_env", "profile_script", "script_env", "script_param",
            "param_records",
        )
        for ent in associations:
            commands.append("GRANT SELECT, INSERT, UPDATE, DELETE ON {}.{} TO {};".format(
                owner, schema[ent]["tabela"], usr_web
            ))
        # Vinculo agente x ambiente: a tela grava por diferenca (insere e exclui, nunca altera).
        commands.append("GRANT SELECT, INSERT, DELETE ON {}.{} TO {};".format(
            owner, schema["agent_envs"]["tabela"], usr_web
        ))
        # Configuracoes (CR-040): a tela inclui, altera e volta ao padrao apagando a linha.
        commands.append("GRANT SELECT, INSERT, UPDATE, DELETE ON {}.{} TO {};".format(
            owner, schema["settings"]["tabela"], usr_web
        ))
        # Grupos de execucao (CR-042): o cadastro regrava os passos (DELETE); as execucoes nunca sao apagadas.
        for ent in ("exec_groups", "exec_group_steps"):
            commands.append("GRANT SELECT, INSERT, UPDATE, DELETE ON {}.{} TO {};".format(
                owner, schema[ent]["tabela"], usr_web
            ))
        for ent in ("group_runs", "group_run_steps"):
            commands.append("GRANT SELECT, INSERT, UPDATE ON {}.{} TO {};".format(
                owner, schema[ent]["tabela"], usr_web
            ))

        commands.append("GRANT SELECT, INSERT, UPDATE ON {}.{} TO {};".format(
            owner, schema["tickets"]["tabela"], usr_web
        ))
        commands.append("GRANT SELECT, INSERT ON {}.{} TO {};".format(
            owner, schema["audit"]["tabela"], usr_web
        ))
        commands.append("GRANT SELECT ON {}.{} TO {};".format(
            owner, schema["agents"]["tabela"], usr_web
        ))
        commands.append("GRANT SELECT ON {}.{} TO {};".format(
            owner, schema["control"]["tabela"], usr_web
        ))

        # Sequences para web (todas exceto as das tabelas que a web nao insere)
        for ent, t in schema.items():
            if ent not in ("agents", "control"):
                commands.append("GRANT SELECT ON {}.{} TO {};".format(
                    owner, t["sequence"], usr_web
                ))

    # 2. PAPEL: agente
    usr_agt = user_roles.get("agent")
    if usr_agt:
        registries_and_assoc = (
            "environments", "profiles", "features", "profile_feature", "profile_env",
            "scripts", "profile_script", "script_env", "users", "parameters", "script_param",
            "upload_dirs", "param_records", "agent_envs", "settings",
        )
        for ent in registries_and_assoc:
            commands.append("GRANT SELECT ON {}.{} TO {};".format(
                owner, schema[ent]["tabela"], usr_agt
            ))

        commands.append("GRANT SELECT, UPDATE ON {}.{} TO {};".format(
            owner, schema["schedules"]["tabela"], usr_agt
        ))
        commands.append("GRANT SELECT, INSERT, UPDATE ON {}.{} TO {};".format(
            owner, schema["tickets"]["tabela"], usr_agt
        ))
        commands.append("GRANT SELECT, INSERT, UPDATE ON {}.{} TO {};".format(
            owner, schema["agents"]["tabela"], usr_agt
        ))
        commands.append("GRANT INSERT ON {}.{} TO {};".format(
            owner, schema["audit"]["tabela"], usr_agt
        ))
        commands.append("GRANT SELECT ON {}.{} TO {};".format(
            owner, schema["control"]["tabela"], usr_agt
        ))
        # Grupos de execucao (CR-042, D-G2): o avanco le o cadastro e atualiza a execucao e os passos.
        for ent in ("exec_groups", "exec_group_steps"):
            commands.append("GRANT SELECT ON {}.{} TO {};".format(
                owner, schema[ent]["tabela"], usr_agt
            ))
        for ent in ("group_runs", "group_run_steps"):
            commands.append("GRANT SELECT, UPDATE ON {}.{} TO {};".format(
                owner, schema[ent]["tabela"], usr_agt
            ))

        # Sequences do agente: tickets, agentes e auditoria
        for ent in ("tickets", "agents", "audit"):
            commands.append("GRANT SELECT ON {}.{} TO {};".format(
                owner, schema[ent]["sequence"], usr_agt
            ))

    return commands


# -----------------------------------------------------------------------------
# DML Seed, Rollback e Script Completo de Implantacao
# -----------------------------------------------------------------------------

def _escape_sql(text):
    """Escapa aspas simples em literais SQL Oracle."""
    if text is None:
        return ""
    return str(text).replace("'", "''")


# Decisao 16 A (2026-10-30): o SQL gerado para o DBA sai so com ASCII. Com o arquivo em UTF-8, um sqlplus com outro
# NLS_LANG (no 3067, WE8MSWIN1252) gravava "GestÃ£o" no lugar de "Gestão"; com UNISTR, o texto chega igual com
# qualquer NLS_LANG do cliente e qualquer conjunto de caracteres do banco.
_ASCII_FALLBACK = {u"\u00a7": "secao ", u"\u00ba": "o", u"\u00aa": "a", u"\u2014": "-", u"\u2013": "-",
                   u"\u201c": '"', u"\u201d": '"', u"\u2018": "'", u"\u2019": "'", u"\u2192": "->"}


def _ascii_text(text):
    """Texto livre (comentario, PROMPT) so com ASCII: sem acento, e o resto pela tabela ou "?"."""
    result = []
    for ch in unicodedata.normalize("NFKD", text):
        if ord(ch) < 128:
            result.append(ch)
        elif not unicodedata.combining(ch):
            result.append(_ASCII_FALLBACK.get(ch, "?"))
    return "".join(result)


def _unistr_literal(body):
    """Corpo de um literal '...' (aspas ja dobradas) -> UNISTR('...') so com ASCII (\\XXXX por caractere)."""
    out = []
    for ch in body:
        code = ord(ch)
        if ch == "\\":
            out.append("\\005C")
        elif code < 128:
            out.append(ch)
        elif code <= 0xFFFF:
            out.append("\\%04X" % code)
        else:  # fora do BMP: o par de substitutos do UTF-16
            code -= 0x10000
            out.append("\\%04X\\%04X" % (0xD800 + (code >> 10), 0xDC00 + (code & 0x3FF)))
    return "UNISTR('%s')" % "".join(out)


def ascii_sql(script):
    """O script com os literais nao ASCII em UNISTR e comentarios (--) e PROMPT sem acento (decisao 16 A).
    Um literal so com ASCII fica como esta; o script que ja e ASCII sai identico."""
    result = []
    i, n = 0, len(script)
    line_start = True
    while i < n:
        ch = script[i]
        if line_start and script.startswith("PROMPT", i):
            end = script.find("\n", i)
            end = n if end < 0 else end
            result.append(_ascii_text(script[i:end]))
            i, line_start = end, False
            continue
        if script.startswith("--", i):
            end = script.find("\n", i)
            end = n if end < 0 else end
            result.append(_ascii_text(script[i:end]))
            i, line_start = end, False
            continue
        if ch == "'":
            j = i + 1
            while j < n:
                if script[j] == "'":
                    if j + 1 < n and script[j + 1] == "'":
                        j += 2
                        continue
                    break
                j += 1
            body = script[i + 1:j]
            result.append(_unistr_literal(body) if any(ord(c) > 127 for c in body) else script[i:j + 1])
            i, line_start = j + 1, False
            continue
        result.append(ch if ord(ch) < 128 else _ascii_text(ch))
        line_start = ch == "\n"
        i += 1
    return "".join(result)


def build_seed_statements(owner, prefix, admin_login=None, admin_name=None, admin_password_hash=None):
    """Gera declaracoes SQL de seed inicial (Fase 7) via MERGE idempotente e estatisticas (Fase 8)."""
    sql_ident.validate_owner(owner)
    sql_ident.validate_prefix(prefix)
    schema = sql_ident.names(prefix)
    commands = []

    # 1. Funcionalidades canonicas
    tb_fea = "{}.{}".format(owner, schema["features"]["tabela"])
    sq_fea = "{}.{}".format(owner, schema["features"]["sequence"])
    for mod, code, name_disp, purpose in FEATURE_CATALOG:
        sql = (
            "MERGE INTO {tb} dst\n"
            "USING (SELECT '{code}' AS code FROM DUAL) src\n"
            "ON (dst.code = src.code)\n"
            "WHEN MATCHED THEN\n"
            "  UPDATE SET dst.name = '{name}',\n"
            "             dst.module = '{mod}',\n"
            "             dst.description = '{desc}',\n"
            "             dst.active = 'Y',\n"
            "             dst.updated_at = SYSDATE,\n"
            "             dst.updated_by = 'SYSTEM:init_db'\n"
            "  WHERE dst.active <> 'Y'\n"
            "     OR dst.name <> '{name}'\n"
            "     OR dst.module <> '{mod}'\n"
            "     OR dst.description <> '{desc}'\n"
            "WHEN NOT MATCHED THEN\n"
            "  INSERT (id, code, module, name, description, active, created_at, created_by)\n"
            "  VALUES ({sq}.NEXTVAL, '{code}', '{mod}', '{name}', '{desc}', 'Y', SYSDATE, 'SYSTEM:init_db');"
        ).format(
            tb=tb_fea,
            sq=sq_fea,
            code=_escape_sql(code),
            mod=_escape_sql(mod),
            name=_escape_sql(name_disp),
            desc=_escape_sql(purpose),
        )
        commands.append(sql)

    # 2. Ambientes padrao (inseridos antes dos perfis para permitir vinculo de profile_env)
    tb_env = "{}.{}".format(owner, schema["environments"]["tabela"])
    sq_env = "{}.{}".format(owner, schema["environments"]["sequence"])
    for env_name, env_desc, env_conn, env_prod in DEFAULT_ENVIRONMENTS:
        sql_env = (
            "MERGE INTO {tb} dst\n"
            "USING (SELECT '{name}' AS name FROM DUAL) src\n"
            "ON (dst.name = src.name)\n"
            "WHEN MATCHED THEN\n"
            "  UPDATE SET dst.description = '{desc}',\n"
            "             dst.connection = '{conn}',\n"
            "             dst.active = 'Y',\n"
            "             dst.updated_at = SYSDATE,\n"
            "             dst.updated_by = 'SYSTEM:init_db'\n"
            "  WHERE dst.active <> 'Y'\n"
            "     OR NVL(dst.description, '~') <> '{desc}'\n"
            "     OR NVL(dst.connection, '~') <> '{conn}'\n"
            "WHEN NOT MATCHED THEN\n"
            "  INSERT (id, name, description, connection, active, is_production, created_at, created_by)\n"
            "  VALUES ({sq}.NEXTVAL, '{name}', '{desc}', '{conn}', 'Y', '{prod}', SYSDATE, 'SYSTEM:init_db');"
        ).format(
            tb=tb_env,
            sq=sq_env,
            name=_escape_sql(env_name),
            desc=_escape_sql(env_desc),
            conn=_escape_sql(env_conn),
            prod=_escape_sql(env_prod),
        )
        commands.append(sql_env)

    # 3. Perfis padrao e matrizes de permissao (DEFAULT_PROFILES)
    tb_prf = "{}.{}".format(owner, schema["profiles"]["tabela"])
    sq_prf = "{}.{}".format(owner, schema["profiles"]["sequence"])
    tb_pfea = "{}.{}".format(owner, schema["profile_feature"]["tabela"])
    sq_pfea = "{}.{}".format(owner, schema["profile_feature"]["sequence"])
    tb_penv = "{}.{}".format(owner, schema["profile_env"]["tabela"])
    sq_penv = "{}.{}".format(owner, schema["profile_env"]["sequence"])

    for prf_name, prf_desc, is_adm, prf_features, prf_envs in DEFAULT_PROFILES:
        sql_prf = (
            "MERGE INTO {tb} dst\n"
            "USING (SELECT '{name}' AS name FROM DUAL) src\n"
            "ON (dst.name = src.name)\n"
            "WHEN MATCHED THEN\n"
            "  UPDATE SET dst.description = '{desc}',\n"
            "             dst.is_admin = '{is_adm}',\n"
            "             dst.active = 'Y',\n"
            "             dst.updated_at = SYSDATE,\n"
            "             dst.updated_by = 'SYSTEM:init_db'\n"
            "  WHERE dst.is_admin <> '{is_adm}'\n"
            "     OR dst.active <> 'Y'\n"
            "     OR NVL(dst.description, '~') <> '{desc}'\n"
            "WHEN NOT MATCHED THEN\n"
            "  INSERT (id, name, description, is_admin, perm_version, active, created_at, created_by)\n"
            "  VALUES ({sq}.NEXTVAL, '{name}', '{desc}', '{is_adm}', 1, 'Y', SYSDATE, 'SYSTEM:init_db');"
        ).format(
            tb=tb_prf, sq=sq_prf, name=_escape_sql(prf_name),
            desc=_escape_sql(prf_desc), is_adm=_escape_sql(is_adm)
        )
        commands.append(sql_prf)

        # 3a. Funcionalidades vinculadas ao perfil
        for f_code in prf_features:
            sql_pfea = (
                "MERGE INTO {tb_pfea} dst\n"
                "USING (\n"
                "  SELECT p.id AS profile_id, f.id AS feature_id\n"
                "    FROM {tb_prf} p, {tb_fea} f\n"
                "   WHERE p.name = '{prf_name}' AND f.code = '{f_code}'\n"
                ") src\n"
                "ON (dst.profile_id = src.profile_id AND dst.feature_id = src.feature_id)\n"
                "WHEN NOT MATCHED THEN\n"
                "  INSERT (id, profile_id, feature_id, created_at, created_by)\n"
                "  VALUES ({sq_pfea}.NEXTVAL, src.profile_id, src.feature_id, SYSDATE, 'SYSTEM:init_db');"
            ).format(
                tb_pfea=tb_pfea, sq_pfea=sq_pfea, tb_prf=tb_prf, tb_fea=tb_fea,
                prf_name=_escape_sql(prf_name), f_code=_escape_sql(f_code)
            )
            commands.append(sql_pfea)

        # 3b. Ambientes vinculados ao perfil
        for a_name in prf_envs:
            sql_penv = (
                "MERGE INTO {tb_penv} dst\n"
                "USING (\n"
                "  SELECT p.id AS profile_id, a.id AS environment_id\n"
                "    FROM {tb_prf} p, {tb_env} a\n"
                "   WHERE p.name = '{prf_name}' AND a.name = '{env_name}'\n"
                ") src\n"
                "ON (dst.profile_id = src.profile_id AND dst.environment_id = src.environment_id)\n"
                "WHEN NOT MATCHED THEN\n"
                "  INSERT (id, profile_id, environment_id, created_at, created_by)\n"
                "  VALUES ({sq_penv}.NEXTVAL, src.profile_id, src.environment_id, SYSDATE, 'SYSTEM:init_db');"
            ).format(
                tb_penv=tb_penv, sq_penv=sq_penv, tb_prf=tb_prf, tb_env=tb_env,
                prf_name=_escape_sql(prf_name), env_name=_escape_sql(a_name)
            )
            commands.append(sql_penv)

    # 3c. Vinculo padrao agente -> ambiente (DEFAULT_AGENT_ENVS; so inclui o que falta)
    tb_aenv = "{}.{}".format(owner, schema["agent_envs"]["tabela"])
    sq_aenv = "{}.{}".format(owner, schema["agent_envs"]["sequence"])
    for agent_code, agent_env_names in DEFAULT_AGENT_ENVS:
        for a_name in agent_env_names:
            sql_aenv = (
                "MERGE INTO {tb_aenv} dst\n"
                "USING (\n"
                "  SELECT '{agent_code}' AS agent_code, a.id AS environment_id\n"
                "    FROM {tb_env} a\n"
                "   WHERE a.name = '{env_name}'\n"
                ") src\n"
                "ON (dst.agent_code = src.agent_code AND dst.environment_id = src.environment_id)\n"
                "WHEN NOT MATCHED THEN\n"
                "  INSERT (id, agent_code, environment_id, created_at, created_by)\n"
                "  VALUES ({sq_aenv}.NEXTVAL, src.agent_code, src.environment_id, SYSDATE, 'SYSTEM:init_db');"
            ).format(
                tb_aenv=tb_aenv, sq_aenv=sq_aenv, tb_env=tb_env,
                agent_code=_escape_sql(agent_code), env_name=_escape_sql(a_name)
            )
            commands.append(sql_aenv)

    # 4. Parametros padrao reutilizaveis
    tb_prm = "{}.{}".format(owner, schema["parameters"]["tabela"])
    sq_prm = "{}.{}".format(owner, schema["parameters"]["sequence"])
    for code, p_nom, lbl, desc, tcomp, opts, vpad in DEFAULT_PARAMETERS:
        pnom_sql = "'{}'".format(_escape_sql(p_nom)) if p_nom else "NULL"
        opts_sql = "'{}'".format(_escape_sql(opts)) if opts else "NULL"
        vpad_sql = "'{}'".format(_escape_sql(vpad)) if vpad else "NULL"
        sql_prm = (
            "MERGE INTO {tb} dst\n"
            "USING (SELECT '{code}' AS code FROM DUAL) src\n"
            "ON (dst.code = src.code)\n"
            "WHEN MATCHED THEN\n"
            "  UPDATE SET dst.param_flag = {pname},\n"
            "             dst.label = '{lbl}',\n"
            "             dst.description = '{desc}',\n"
            "             dst.component_type = '{ctype}',\n"
            "             dst.options_json = {opts},\n"
            "             dst.default_value = {vdef},\n"
            "             dst.sensitive = 'N',\n"
            "             dst.active = 'Y',\n"
            "             dst.updated_at = SYSDATE,\n"
            "             dst.updated_by = 'SYSTEM:init_db'\n"
            "  WHERE dst.active <> 'Y'\n"
            "     OR NVL(dst.param_flag, '~') <> NVL({pname}, '~')\n"
            "     OR dst.label <> '{lbl}'\n"
            "     OR NVL(dst.description, '~') <> '{desc}'\n"
            "     OR dst.component_type <> '{ctype}'\n"
            "     OR NVL(dst.options_json, '~') <> NVL({opts}, '~')\n"
            "     OR NVL(dst.default_value, '~') <> NVL({vdef}, '~')\n"
            "WHEN NOT MATCHED THEN\n"
            "  INSERT (id, code, param_flag, label, description, component_type, options_json, default_value, validation_regex, sensitive, active, created_at, created_by)\n"
            "  VALUES ({sq}.NEXTVAL, '{code}', {pname}, '{lbl}', '{desc}', '{ctype}', {opts}, {vdef}, NULL, 'N', 'Y', SYSDATE, 'SYSTEM:init_db');"
        ).format(
            tb=tb_prm, sq=sq_prm, code=_escape_sql(code), pname=pnom_sql,
            lbl=_escape_sql(lbl), desc=_escape_sql(desc), ctype=_escape_sql(tcomp),
            opts=opts_sql, vdef=vpad_sql
        )
        commands.append(sql_prm)

    # 5. Scripts utilitarios padrao
    tb_scr = "{}.{}".format(owner, schema["scripts"]["tabela"])
    sq_scr = "{}.{}".format(owner, schema["scripts"]["sequence"])
    tb_senv = "{}.{}".format(owner, schema["script_env"]["tabela"])
    sq_senv = "{}.{}".format(owner, schema["script_env"]["sequence"])
    tb_pscr = "{}.{}".format(owner, schema["profile_script"]["tabela"])
    sq_pscr = "{}.{}".format(owner, schema["profile_script"]["sequence"])
    tb_sprm = "{}.{}".format(owner, schema["script_param"]["tabela"])
    sq_sprm = "{}.{}".format(owner, schema["script_param"]["sequence"])

    for s_name, s_desc, s_grp, s_cat, s_etp, s_int, s_path, s_tpar, s_paral, s_tmout, s_params in DEFAULT_SCRIPTS:
        sql_scr = (
            "MERGE INTO {tb} dst\n"
            "USING (SELECT '{name}' AS name FROM DUAL) src\n"
            "ON (dst.name = src.name)\n"
            "WHEN MATCHED THEN\n"
            "  UPDATE SET dst.description = '{desc}',\n"
            "             dst.script_group = '{grp}',\n"
            "             dst.category = '{cat}',\n"
            "             dst.stage = '{stage}',\n"
            "             dst.interpreter = '{interp}',\n"
            "             dst.path_file = '{pfile}',\n"
            "             dst.param_type = '{ptype}',\n"
            "             dst.max_parallel_env = {par},\n"
            "             dst.timeout_s = {tmout},\n"
            "             dst.active = 'Y',\n"
            "             dst.updated_at = SYSDATE,\n"
            "             dst.updated_by = 'SYSTEM:init_db'\n"
            "  WHERE dst.active <> 'Y'\n"
            "     OR NVL(dst.description, '~') <> '{desc}'\n"
            "     OR NVL(dst.script_group, '~') <> '{grp}'\n"
            "     OR NVL(dst.category, '~') <> '{cat}'\n"
            "     OR NVL(dst.stage, '~') <> '{stage}'\n"
            "     OR dst.interpreter <> '{interp}'\n"
            "     OR dst.path_file <> '{pfile}'\n"
            "     OR dst.param_type <> '{ptype}'\n"
            "     OR dst.max_parallel_env <> {par}\n"
            "     OR NVL(dst.timeout_s, 0) <> {tmout}\n"
            "WHEN NOT MATCHED THEN\n"
            "  INSERT (id, name, description, script_group, category, stage, interpreter, path_file, param_type, max_parallel_env, timeout_s, active, created_at, created_by)\n"
            "  VALUES ({sq}.NEXTVAL, '{name}', '{desc}', '{grp}', '{cat}', '{stage}', '{interp}', '{pfile}', '{ptype}', {par}, {tmout}, 'Y', SYSDATE, 'SYSTEM:init_db');"
        ).format(
            tb=tb_scr, sq=sq_scr, name=_escape_sql(s_name), desc=_escape_sql(s_desc),
            grp=_escape_sql(s_grp), cat=_escape_sql(s_cat), stage=_escape_sql(s_etp),
            interp=_escape_sql(s_int), pfile=_escape_sql(s_path), ptype=_escape_sql(s_tpar),
            par=s_paral, tmout=s_tmout
        )
        commands.append(sql_scr)

        # 5a. Homologacao do script nos 5 ambientes padrao
        for env_name, _, _, _ in DEFAULT_ENVIRONMENTS:
            sql_senv = (
                "MERGE INTO {tb_senv} dst\n"
                "USING (\n"
                "  SELECT s.id AS script_id, a.id AS environment_id\n"
                "    FROM {tb_scr} s, {tb_env} a\n"
                "   WHERE s.name = '{scr_name}' AND a.name = '{env_name}'\n"
                ") src\n"
                "ON (dst.script_id = src.script_id AND dst.environment_id = src.environment_id)\n"
                "WHEN NOT MATCHED THEN\n"
                "  INSERT (id, script_id, environment_id, created_at, created_by)\n"
                "  VALUES ({sq_senv}.NEXTVAL, src.script_id, src.environment_id, SYSDATE, 'SYSTEM:init_db');"
            ).format(
                tb_senv=tb_senv, sq_senv=sq_senv, tb_scr=tb_scr, tb_env=tb_env,
                scr_name=_escape_sql(s_name), env_name=_escape_sql(env_name)
            )
            commands.append(sql_senv)

        # 5b. Permissao do script para os perfis operacionais e administradores
        for prf_name, _, _, _, _ in DEFAULT_PROFILES:
            sql_pscr = (
                "MERGE INTO {tb_pscr} dst\n"
                "USING (\n"
                "  SELECT p.id AS profile_id, s.id AS script_id\n"
                "    FROM {tb_prf} p, {tb_scr} s\n"
                "   WHERE p.name = '{prf_name}' AND s.name = '{scr_name}'\n"
                ") src\n"
                "ON (dst.profile_id = src.profile_id AND dst.script_id = src.script_id)\n"
                "WHEN NOT MATCHED THEN\n"
                "  INSERT (id, profile_id, script_id, created_at, created_by)\n"
                "  VALUES ({sq_pscr}.NEXTVAL, src.profile_id, src.script_id, SYSDATE, 'SYSTEM:init_db');"
            ).format(
                tb_pscr=tb_pscr, sq_pscr=sq_pscr, tb_prf=tb_prf, tb_scr=tb_scr,
                prf_name=_escape_sql(prf_name), scr_name=_escape_sql(s_name)
            )
            commands.append(sql_pscr)

        # 5c. Vinculo dos parametros ao script
        for p_code, p_ord, p_req, p_vsub in s_params:
            vsub_sql = "'{}'".format(_escape_sql(p_vsub)) if p_vsub else "NULL"
            sql_sprm = (
                "MERGE INTO {tb_sprm} dst\n"
                "USING (\n"
                "  SELECT s.id AS script_id, p.id AS parameter_id\n"
                "    FROM {tb_scr} s, {tb_prm} p\n"
                "   WHERE s.name = '{scr_name}' AND p.code = '{p_code}'\n"
                ") src\n"
                "ON (dst.script_id = src.script_id AND dst.parameter_id = src.parameter_id)\n"
                "WHEN MATCHED THEN\n"
                "  UPDATE SET dst.sort_order = {sort_order},\n"
                "             dst.required = '{req}',\n"
                "             dst.default_value_override = {vovr},\n"
                "             dst.updated_at = SYSDATE,\n"
                "             dst.updated_by = 'SYSTEM:init_db'\n"
                "  WHERE dst.sort_order <> {sort_order}\n"
                "     OR dst.required <> '{req}'\n"
                "     OR NVL(dst.default_value_override, '~') <> NVL({vovr}, '~')\n"
                "WHEN NOT MATCHED THEN\n"
                "  INSERT (id, script_id, parameter_id, sort_order, required, default_value_override, created_at, created_by)\n"
                "  VALUES ({sq_sprm}.NEXTVAL, src.script_id, src.parameter_id, {sort_order}, '{req}', {vovr}, SYSDATE, 'SYSTEM:init_db');"
            ).format(
                tb_sprm=tb_sprm, sq_sprm=sq_sprm, tb_scr=tb_scr, tb_prm=tb_prm,
                scr_name=_escape_sql(s_name), p_code=_escape_sql(p_code),
                sort_order=p_ord, req=_escape_sql(p_req), vovr=vsub_sql
            )
            commands.append(sql_sprm)

    # 6. Controle de versao
    tb_ctl = "{}.{}".format(owner, schema["control"]["tabela"])
    sql_ctl = (
        "MERGE INTO {tb} dst\n"
        "USING (SELECT 1 AS id FROM DUAL) src\n"
        "ON (dst.id = src.id)\n"
        "WHEN NOT MATCHED THEN\n"
        "  INSERT (id, schema_version, version_applied_at, version_applied_by)\n"
        "  VALUES (1, {version}, SYSDATE, 'SYSTEM:init_db');"
    ).format(tb=tb_ctl, version=sql_ident.SCHEMA_VERSION)
    commands.append(sql_ctl)

    # 7. Usuarios padrao da aplicacao e homologacao (DEFAULT_USERS)
    tb_usr = "{}.{}".format(owner, schema["users"]["tabela"])
    sq_usr = "{}.{}".format(owner, schema["users"]["sequence"])

    for u_login, name_final, u_profile, target in seed_users(admin_login, admin_name):
        hash_final = admin_password_hash if (target and admin_password_hash) else HOMOLOGATION_DEFAULT_PASSWORD_HASH
        sql_usr = (
            "MERGE INTO {tb_usr} dst\n"
            "USING (\n"
            "  SELECT '{login}' AS login, p.id AS profile_id\n"
            "    FROM {tb_prf} p\n"
            "   WHERE p.name = '{profile}'\n"
            ") src\n"
            "ON (dst.login = src.login)\n"
            "WHEN MATCHED THEN\n"
            "  UPDATE SET dst.name = '{name}',\n"
            "             dst.profile_id = src.profile_id,\n"
            "             dst.active = 'Y',\n"
            "             dst.updated_at = SYSDATE,\n"
            "             dst.updated_by = 'SYSTEM:init_db'\n"
            "  WHERE dst.name <> '{name}'\n"
            "     OR dst.profile_id <> src.profile_id\n"
            "     OR dst.active <> 'Y'\n"
            "WHEN NOT MATCHED THEN\n"
            "  INSERT (id, login, name, password_hash, profile_id, active, session_epoch, failed_attempts, created_at, created_by)\n"
            "  VALUES ({sq_usr}.NEXTVAL, '{login}', '{name}', '{hash_s}', src.profile_id, 'Y', 0, 0, SYSDATE, 'SYSTEM:init_db');"
        ).format(
            tb_usr=tb_usr,
            tb_prf=tb_prf,
            sq_usr=sq_usr,
            login=_escape_sql(u_login),
            name=_escape_sql(name_final),
            profile=_escape_sql(u_profile),
            hash_s=_escape_sql(hash_final),
        )
        commands.append(sql_usr)

    return commands


def build_seed_script(owner, prefix, admin_login=None, admin_name=None, admin_password_hash=None):
    """Gera script SQL puro com DML de seed, estatisticas e COMMIT pronto para SQL*Plus."""
    commands = build_seed_statements(
        owner, prefix,
        admin_login=admin_login,
        admin_name=admin_name,
        admin_password_hash=admin_password_hash
    )
    schema = sql_ident.names(prefix)
    owner_u = owner.upper()

    tables_stats = [
        schema["features"]["tabela"].upper(),
        schema["profiles"]["tabela"].upper(),
        schema["profile_feature"]["tabela"].upper(),
        schema["profile_env"]["tabela"].upper(),
        schema["environments"]["tabela"].upper(),
        schema["agent_envs"]["tabela"].upper(),
        schema["parameters"]["tabela"].upper(),
        schema["scripts"]["tabela"].upper(),
        schema["script_env"]["tabela"].upper(),
        schema["profile_script"]["tabela"].upper(),
        schema["script_param"]["tabela"].upper(),
        schema["control"]["tabela"].upper(),
        schema["users"]["tabela"].upper(),
    ]

    rows_stats = [
        "    DBMS_STATS.GATHER_TABLE_STATS(ownname => '{own}', tabname => '{tab}', cascade => TRUE);".format(
            own=owner_u, tab=t
        )
        for t in tables_stats
    ]

    rows = [
        "-- ------------------------------------------------------------------------------",
        "-- FASE 7: SEED INICIAL (MERGE IDEMPOTENTE)",
        "-- ------------------------------------------------------------------------------",
        "",
    ]
    for cmd in commands:
        rows.append(cmd)
        rows.append("")

    rows.extend([
        "-- ------------------------------------------------------------------------------",
        "-- FASE 8: ESTATISTICAS INICIAIS DO OTIMIZADOR (CR-007, R-29)",
        "-- ------------------------------------------------------------------------------",
        "BEGIN",
    ])
    rows.extend(rows_stats)
    rows.extend([
        "END;",
        "/",
        "",
        "COMMIT;",
        "",
    ])

    return "\n".join(rows)


ROLLBACK_ENTITY_ORDER = (
    "group_run_steps",
    "group_runs",
    "exec_group_steps",
    "exec_groups",
    "settings",
    "agent_envs",
    "param_records",
    "upload_dirs",
    "tickets",
    "schedules",
    "script_param",
    "parameters",
    "script_env",
    "profile_script",
    "profile_env",
    "profile_feature",
    "scripts",
    "users",
    "features",
    "profiles",
    "environments",
    "agents",
    "audit",
    "control",
)


def build_rollback_statements(owner, prefix):
    """Gera lista de instrucoes DROP (Triggers, Tabelas com CASCADE PURGE e Sequences)."""
    sql_ident.validate_owner(owner)
    sql_ident.validate_prefix(prefix)
    schema = sql_ident.names(prefix)
    statements = []

    # 1. Triggers
    for entity in ROLLBACK_ENTITY_ORDER:
        t = schema[entity]
        if t.get("trigger_bu"):
            statements.append(("TRIGGER", t["trigger_bu"], "DROP TRIGGER {}.{};".format(owner, t["trigger_bu"])))
        if t.get("trigger_bi"):
            statements.append(("TRIGGER", t["trigger_bi"], "DROP TRIGGER {}.{};".format(owner, t["trigger_bi"])))

    # 2. Tabelas (Ordem reversa de dependencia com CASCADE CONSTRAINTS PURGE)
    for entity in ROLLBACK_ENTITY_ORDER:
        t = schema[entity]
        table = t["tabela"]
        statements.append(("TABLE", table, "DROP TABLE {}.{} CASCADE CONSTRAINTS PURGE;".format(owner, table)))

    # 3. Sequences
    for entity in ROLLBACK_ENTITY_ORDER:
        t = schema[entity]
        seq = t["sequence"]
        statements.append(("SEQUENCE", seq, "DROP SEQUENCE {}.{};".format(owner, seq)))

    return statements


def build_rollback_script(owner, prefix):
    """Gera script SQL puro para rollback total da implantacao no Oracle."""
    statements = build_rollback_statements(owner, prefix)

    rows = [
        "-- ==============================================================================",
        "-- Script Scheduling Service (SSS) - Rollback / Desinstalacao Oracle 11gR2+",
        "-- Gerado automaticamente a partir do registro sql_ident.py",
        "-- Owner: {}".format(owner),
        "-- Prefixo: {}".format(prefix),
        "-- ==============================================================================",
        "SET DEFINE OFF;",
        "SET SERVEROUTPUT ON;",
        "WHENEVER SQLERROR CONTINUE;",
        "",
        "-- ------------------------------------------------------------------------------",
        "-- 1. DROP TRIGGERS",
        "-- ------------------------------------------------------------------------------",
    ]

    for kind, name, sql in statements:
        if kind == "TRIGGER":
            rows.append(sql)

    rows.extend([
        "",
        "-- ------------------------------------------------------------------------------",
        "-- 2. DROP TABELAS (CASCADE CONSTRAINTS PURGE)",
        "-- ------------------------------------------------------------------------------",
    ])
    for kind, name, sql in statements:
        if kind == "TABLE":
            rows.append(sql)

    rows.extend([
        "",
        "-- ------------------------------------------------------------------------------",
        "-- 3. DROP SEQUENCES",
        "-- ------------------------------------------------------------------------------",
    ])
    for kind, name, sql in statements:
        if kind == "SEQUENCE":
            rows.append(sql)

    rows.extend([
        "",
        "PROMPT Rollback do SSS concluido com sucesso.",
        "EXIT;",
        "",
    ])

    return "\n".join(rows)


def _literal_list(names):
    """Lista IN de literais com nomes do registro sql_ident (ja validados), em maiusculas.

    Quebra a cada 6 nomes: o SQL*Plus recusa linhas com mais de 2.499 caracteres (SP2-0027).
    """
    literals = ["'{}'".format(n.upper()) for n in names]
    groups = [", ".join(literals[i:i + 6]) for i in range(0, len(literals), 6)]
    return ",\n      ".join(groups)


def _seed_rows_by_table(owner, prefix):
    """Quantidade de MERGE do seed por tabela (minimo esperado logo apos a implantacao)."""
    schema = sql_ident.names(prefix)
    by_table = dict((t["tabela"].upper(), ent) for ent, t in schema.items())
    count = collections.OrderedDict((ent, 0) for ent in schema)
    mark = "MERGE INTO {}.".format(owner).upper()
    for cmd in build_seed_statements(owner, prefix):
        text = cmd.lstrip()
        if text.upper().startswith(mark):
            ent = by_table.get(text[len(mark):].split(None, 1)[0].upper())
            if ent:
                count[ent] += 1
    return count


def build_validation_script(owner, prefix):
    """Gera o 99_validate_deploy.sql a partir do registro sql_ident (SQL*Plus, somente leitura).

    Compara esperado x encontrado: objetos (tabelas, sequences, triggers, constraints e indices pelos
    nomes do registro), objetos invalidos, GRANTs a PUBLIC (proibidos), versao do esquema e o minimo de
    linhas do seed. Cada verificacao sai com OK ou FALHA e um resumo final. Owner e prefixo vem dos
    parametros; nenhum hash de senha e exibido (AGENTS §3.3), so se a senha esta definida.
    """
    sql_ident.validate_owner(owner)
    sql_ident.validate_prefix(prefix)
    schema = sql_ident.names(prefix)
    own = owner.upper()

    tables = [t["tabela"] for t in schema.values()]
    sequences = [t["sequence"] for t in schema.values()]
    triggers = []
    constraints = []
    indexes = []
    for t in schema.values():
        triggers.extend(n for n in (t.get("trigger_bi"), t.get("trigger_bu")) if n)
        constraints.append(t["pk"])
        for group in ("uks", "fks", "cks"):
            constraints.extend(t[group].keys())
        indexes.extend(t["indices"].keys())
    objects = tables + sequences + triggers + indexes

    def chk(order, label, rule, value, sql_contagem):
        return ("SELECT {o} AS sort_order, '{r}' AS verificacao, '{g}' AS regra, {v} AS esperado, "
                "({s}) AS encontrado FROM DUAL").format(o=order, r=label, g=rule, v=value, s=sql_contagem)

    mapping = [
        chk(1, "TABELAS", "=", len(tables),
            "SELECT COUNT(*) FROM all_tables WHERE owner = '{}' AND table_name IN ({})".format(
                own, _literal_list(tables))),
        chk(2, "SEQUENCES", "=", len(sequences),
            "SELECT COUNT(*) FROM all_sequences WHERE sequence_owner = '{}' AND sequence_name IN ({})".format(
                own, _literal_list(sequences))),
        chk(3, "TRIGGERS HABILITADAS", "=", len(triggers),
            "SELECT COUNT(*) FROM all_triggers WHERE owner = '{}' AND status = 'ENABLED' "
            "AND trigger_name IN ({})".format(own, _literal_list(triggers))),
        chk(4, "CONSTRAINTS HABILITADAS", "=", len(constraints),
            "SELECT COUNT(*) FROM all_constraints WHERE owner = '{}' AND status = 'ENABLED' "
            "AND constraint_name IN ({})".format(own, _literal_list(constraints))),
        chk(5, "INDICES VALIDOS", "=", len(indexes),
            "SELECT COUNT(*) FROM all_indexes WHERE owner = '{}' AND status = 'VALID' "
            "AND index_name IN ({})".format(own, _literal_list(indexes))),
        chk(6, "OBJETOS INVALIDOS", "=", 0,
            "SELECT COUNT(*) FROM all_objects WHERE owner = '{}' AND status = 'INVALID' "
            "AND object_name IN ({})".format(own, _literal_list(objects))),
        chk(7, "GRANTS A PUBLIC", "=", 0,
            "SELECT COUNT(*) FROM all_tab_privs WHERE table_schema = '{}' AND grantee = 'PUBLIC' "
            "AND table_name IN ({})".format(own, _literal_list(tables + sequences))),
    ]

    tab = dict((ent, "{}.{}".format(owner, t["tabela"])) for ent, t in schema.items())
    data = [
        chk(10, "VERSAO DO ESQUEMA", "=", sql_ident.SCHEMA_VERSION,
            "SELECT MAX(schema_version) FROM {}".format(tab["control"])),
    ]
    for n, (ent, min_value) in enumerate(_seed_rows_by_table(owner, prefix).items()):
        data.append(chk(11 + n, "LINHAS " + schema[ent]["tabela"].upper(), ">=", min_value,
                         "SELECT COUNT(*) FROM {}".format(tab[ent])))

    def relatorio(parts):
        union = "\n  UNION ALL ".join(parts)
        detail = (
            "WITH chk AS (\n  " + union + "\n)\n"
            "SELECT verificacao, regra || ' ' || esperado AS esperado, encontrado,\n"
            "       CASE WHEN (regra = '=' AND encontrado = esperado) OR (regra = '>=' AND encontrado >= esperado)\n"
            "            THEN 'OK' ELSE 'FALHA' END AS resultado\n"
            "  FROM chk ORDER BY sort_order;"
        )
        summary = (
            "WITH chk AS (\n  " + union + "\n)\n"
            "SELECT CASE WHEN COUNT(*) = 0 THEN 'OK: nenhuma falha'\n"
            "            ELSE 'FALHA: ' || COUNT(*) || ' verificacao(oes) divergente(s)' END AS resumo\n"
            "  FROM chk\n"
            " WHERE NOT ((regra = '=' AND encontrado = esperado) OR (regra = '>=' AND encontrado >= esperado))\n"
            "    OR encontrado IS NULL;"
        )
        return [detail, "", summary]

    rows = [
        "-- ==============================================================================",
        "-- Script Scheduling Service (SSS) - Validacao da Implantacao Oracle 11gR2+",
        "-- Gerado automaticamente a partir do registro sql_ident.py (somente leitura)",
        "-- Owner: {}".format(owner),
        "-- Prefixo: {}".format(prefix),
        "-- Cada verificacao mostra OK ou FALHA; procure tambem ORA-/SP2- no SPOOL.",
        "-- ==============================================================================",
        "SET DEFINE OFF;",
        "SET LINESIZE 200 PAGESIZE 200 FEEDBACK OFF VERIFY OFF ECHO OFF TRIMSPOOL ON;",
        "WHENEVER SQLERROR CONTINUE;",
        "COLUMN verificacao FORMAT A40",
        "COLUMN esperado FORMAT A12",
        "COLUMN encontrado FORMAT 999999999",
        "COLUMN resultado FORMAT A9",
        "COLUMN resumo FORMAT A60",
        "",
        "PROMPT ==============================================================================",
        "PROMPT 1. OBJETOS NO DICIONARIO (esperado pelo registro x encontrado)",
        "PROMPT ==============================================================================",
    ]
    rows.extend(relatorio(mapping))
    rows.extend([
        "",
        "PROMPT ==============================================================================",
        "PROMPT 2. VERSAO DO ESQUEMA E MINIMO DE LINHAS DO SEED",
        "PROMPT (se as tabelas nao existirem, esta secao falha com ORA-00942: veja a secao 1)",
        "PROMPT ==============================================================================",
    ])
    rows.extend(relatorio(data))
    rows.extend([
        "",
        "PROMPT ==============================================================================",
        "PROMPT 3. USUARIOS E PERFIS (sem hash de senha)",
        "PROMPT ==============================================================================",
        "COLUMN login FORMAT A20",
        "COLUMN name FORMAT A30",
        "COLUMN perfil FORMAT A20",
        "COLUMN admin FORMAT A5",
        "COLUMN active FORMAT A5",
        "COLUMN senha_definida FORMAT A14",
        "SELECT u.id, u.login, u.name, p.name AS perfil, p.is_admin AS admin, u.active,",
        "       CASE WHEN u.password_hash IS NULL THEN 'N' ELSE 'Y' END AS senha_definida",
        "  FROM {} u JOIN {} p ON p.id = u.profile_id".format(tab["users"], tab["profiles"]),
        " ORDER BY u.id;",
        "",
        "PROMPT ==============================================================================",
        "PROMPT 4. SCRIPTS CADASTRADOS",
        "PROMPT ==============================================================================",
        "COLUMN name FORMAT A25",
        "COLUMN interpreter FORMAT A13",
        "COLUMN param_type FORMAT A10",
        "COLUMN path_file FORMAT A70",
        "SELECT id, name, interpreter, param_type, max_parallel_env AS paral, timeout_s AS tmout,",
        "       active, path_file",
        "  FROM {}".format(tab["scripts"]),
        " ORDER BY id;",
        "",
        "PROMPT ==============================================================================",
        "PROMPT 5. ACESSO POR PERFIL (funcionalidades, ambientes e scripts liberados)",
        "PROMPT ==============================================================================",
        "COLUMN perfil FORMAT A20",
        "SELECT p.name AS perfil, p.is_admin AS admin, p.active,",
        "       (SELECT COUNT(*) FROM {} x WHERE x.profile_id = p.id) AS funcionalidades,".format(tab["profile_feature"]),
        "       (SELECT COUNT(*) FROM {} x WHERE x.profile_id = p.id) AS environments,".format(tab["profile_env"]),
        "       (SELECT COUNT(*) FROM {} x WHERE x.profile_id = p.id) AS scripts".format(tab["profile_script"]),
        "  FROM {} p".format(tab["profiles"]),
        " ORDER BY p.name;",
        "",
        "PROMPT ==============================================================================",
        "PROMPT 6. GRANTS NOS OBJETOS DO SSS (README 11.1: so contas dos papeis; nunca PUBLIC)",
        "PROMPT ==============================================================================",
        "SET FEEDBACK ON",
        "COLUMN grantee FORMAT A30",
        "COLUMN privilege FORMAT A12",
        "SELECT grantee, privilege, COUNT(*) AS objetos",
        "  FROM all_tab_privs",
        " WHERE table_schema = '{}' AND table_name IN ({})".format(own, _literal_list(tables + sequences)),
        " GROUP BY grantee, privilege",
        " ORDER BY grantee, privilege;",
        "SET FEEDBACK OFF",
        "",
        "PROMPT Fim da validacao do SSS.",
        "EXIT;",
        "",
    ])
    return "\n".join(rows)


# CR-024: nome base de cada arquivo SQL gerado; o owner e o prefixo (sem o '_' final) vao antes do .sql.
SQL_FILE_BASES = {
    "deploy": "01_deploy_sss",
    "rollback": "02_rollback_sss",
    "grants": "03_grants_sss",
    "add_exec_groups": "04_add_exec_groups",
    "add_view_tech_docs": "05_add_view_tech_docs",
    "add_script_input_access": "06_add_script_input_access",
    "validate": "99_validate_deploy",
}


def sql_file_name(kind: str, owner: str, prefix: str) -> str:
    """Nome do arquivo SQL gerado (CR-024): <base>_<owner>_<prefixo>.sql, em minusculas.

    Ex.: ('deploy', 'OPENRISOW', 'tbsss_') -> '01_deploy_sss_openrisow_tbsss.sql'. Owner e prefixo ja sao
    identificadores validados (sql_ident), entao o nome so tem letras, numeros e '_'.
    """
    return "%s_%s_%s.sql" % (SQL_FILE_BASES[kind], owner.lower(), prefix.rstrip("_").lower())


def build_full_deploy_script(owner, prefix,
                             admin_login=None, admin_name=None, admin_password_hash=None,
                             user_roles=None):
    """Gera script SQL autocontido com DDL, DML Seed, Estatisticas e Grants para execucao direta.

    Para no primeiro erro (WHENEVER SQLERROR EXIT FAILURE ROLLBACK, revisao de 2026-10-20): um
    esquema parcial nunca e anunciado como sucesso. Reaplicar exige o 02_rollback antes (ciclo
    02 -> 01 -> 99). Os GRANTs seguem so os papeis do README §11.1; nada e concedido a PUBLIC
    (tbsss_users guarda password_hash).
    """
    sql_ddl = build_ddl_script(owner, prefix)
    sql_seed = build_seed_script(
        owner, prefix,
        admin_login=admin_login,
        admin_name=admin_name,
        admin_password_hash=admin_password_hash
    )

    parts = [
        "SET DEFINE OFF;",
        "SET SERVEROUTPUT ON;",
        "-- Qualquer erro interrompe a implantacao com codigo de saida diferente de zero e sem a mensagem de",
        "-- sucesso. Para reaplicar sobre um esquema existente, rode antes o %s." % (
            sql_file_name("rollback", owner, prefix)),
        "WHENEVER SQLERROR EXIT FAILURE ROLLBACK;",
        "WHENEVER OSERROR EXIT FAILURE ROLLBACK;",
        "",
        sql_ddl,
        "",
        sql_seed,
    ]

    parts.extend([
        "-- ==============================================================================",
        "-- GRANTS POR PAPEL (README §11.1); nenhum GRANT a PUBLIC",
        "-- ==============================================================================",
        "",
    ])
    parts.extend(build_grants_by_role(owner, prefix, user_roles or {}))
    parts.append("")

    parts.extend([
        "PROMPT Implantacao do SSS concluida com sucesso!",
        "EXIT;",
        "",
    ])

    return "\n".join(parts)


# Codigos Oracle de "o objeto ja existe" no script aditivo (CR-042, D-G1): nome em uso (ORA-00955), PK ja existe
# (ORA-02260), UK ja existe (ORA-02261), nome de constraint em uso (ORA-02264), FK ja existe (ORA-02275) e lista de
# colunas ja indexada (ORA-01408). Qualquer outro erro interrompe o script.
ADD_SCRIPT_EXISTS_CODES = (-955, -2260, -2261, -2264, -2275, -1408)


def _create_if_missing(sql):
    """Bloco PL/SQL que executa o CREATE/ALTER e ignora so os codigos de "ja existe" (reexecucao segura)."""
    return "\n".join([
        "BEGIN",
        "  EXECUTE IMMEDIATE '{}';".format(_escape_sql(sql)),
        "EXCEPTION",
        "  WHEN OTHERS THEN",
        "    IF SQLCODE NOT IN ({}) THEN".format(", ".join(str(c) for c in ADD_SCRIPT_EXISTS_CODES)),
        "      RAISE;",
        "    END IF;",
        "END;",
        "/",
    ])


def build_exec_groups_add_script(owner, prefix, user_roles=None):
    """Script aditivo do CR-042 (D-G1) para um banco v1 de 20 tabelas: so acrescenta, nada apaga nem altera.

    Cria as sequences, tabelas, constraints, indices e triggers das tabelas 21 a 24 (EXEC_GROUP_ENTITIES), os
    comentarios e os GRANTs dessas tabelas, e faz o MERGE da funcionalidade MANAGE_EXEC_GROUPS e do vinculo com
    o ADMINISTRADOR. Cada CREATE/ALTER fica num bloco que ignora "ja existe"; as triggers sao CREATE OR REPLACE,
    os GRANTs e os MERGE sao idempotentes: o script pode rodar de novo. O 99_validate confere o resultado.
    """
    sql_ident.validate_owner(owner)
    sql_ident.validate_prefix(prefix)
    schema = sql_ident.names(prefix)
    entities = set(EXEC_GROUP_ENTITIES)
    rows = [
        "-- ==============================================================================",
        "-- Script Scheduling Service (SSS) - Script aditivo do CR-042 (grupos de execucao)",
        "-- Para um banco v1 de 20 tabelas: cria as tabelas 21 a 24 e a funcionalidade",
        "-- MANAGE_EXEC_GROUPS. Nao apaga nem altera nada; pode rodar de novo.",
        "-- Rode com autorizacao operacional e confira com o {}.".format(
            sql_file_name("validate", owner, prefix)),
        "-- Owner: {}".format(owner),
        "-- Prefixo: {}".format(prefix),
        "-- ==============================================================================",
        "SET DEFINE OFF;",
        "SET SERVEROUTPUT ON;",
        "WHENEVER SQLERROR EXIT FAILURE ROLLBACK;",
        "WHENEVER OSERROR EXIT FAILURE ROLLBACK;",
        "",
    ]
    for item in build_ddl_statements(owner, prefix):
        if item.entity not in entities:
            continue
        rows.append("-- {} {}".format(item.kind, item.name))
        if item.kind == "TRIGGER":
            rows.extend([item.sql, "/"])
        else:
            rows.append(_create_if_missing(item.sql))
        rows.append("")

    rows.append("-- Comentarios")
    tables = set(schema[e]["tabela"] for e in entities)
    for comment in build_comment_statements(owner, prefix):
        target = comment.split(" IS ", 1)[0].split()[-1].split(".")
        if target[1] in tables:
            rows.append(comment)
    rows.append("")

    rows.append("-- Funcionalidade MANAGE_EXEC_GROUPS e vinculo com o ADMINISTRADOR")
    for statement in build_seed_statements(owner, prefix):
        if "'MANAGE_EXEC_GROUPS'" in statement:
            rows.append(statement)
    rows.extend(["COMMIT;", ""])

    rows.append("-- GRANTs das tabelas novas por papel (README secao 11.1)")
    names_new = set()
    for e in entities:
        names_new.update(("{}.{} ".format(owner, schema[e]["tabela"]), "{}.{} ".format(owner, schema[e]["sequence"])))
    for grant in build_grants_by_role(owner, prefix, user_roles or {}):
        if grant.startswith("--") or any(n in grant for n in names_new):
            rows.append(grant)
    rows.extend([
        "",
        "PROMPT Script aditivo do CR-042 concluido com sucesso!",
        "EXIT;",
        "",
    ])
    return "\n".join(rows)


def build_view_tech_docs_add_script(owner, prefix):
    """Script aditivo do CR-043 (D-M1) para um banco v1 ja criado: so a funcionalidade VIEW_TECH_DOCS.

    Faz o MERGE da funcionalidade e do vinculo com o ADMINISTRADOR, os mesmos do seed; nenhuma tabela,
    coluna ou GRANT muda. Os MERGE sao idempotentes: o script pode rodar de novo. O 99_validate confere
    a contagem de funcionalidades e de vinculos.
    """
    sql_ident.validate_owner(owner)
    sql_ident.validate_prefix(prefix)
    rows = [
        "-- ==============================================================================",
        "-- Script Scheduling Service (SSS) - Script aditivo do CR-043 (documentos em HTML)",
        "-- Para um banco v1 ja criado: inclui a funcionalidade VIEW_TECH_DOCS e o vinculo",
        "-- com o ADMINISTRADOR. Nao apaga nem altera nada; pode rodar de novo.",
        "-- Rode com autorizacao operacional e confira com o {}.".format(
            sql_file_name("validate", owner, prefix)),
        "-- Owner: {}".format(owner),
        "-- Prefixo: {}".format(prefix),
        "-- ==============================================================================",
        "SET DEFINE OFF;",
        "SET SERVEROUTPUT ON;",
        "WHENEVER SQLERROR EXIT FAILURE ROLLBACK;",
        "WHENEVER OSERROR EXIT FAILURE ROLLBACK;",
        "",
        "-- Funcionalidade VIEW_TECH_DOCS e vinculo com o ADMINISTRADOR",
    ]
    for statement in build_seed_statements(owner, prefix):
        if "'VIEW_TECH_DOCS'" in statement:
            rows.append(statement)
    rows.extend([
        "COMMIT;",
        "",
        "PROMPT Script aditivo do CR-043 concluido com sucesso!",
        "EXIT;",
        "",
    ])
    return "\n".join(rows)


def build_script_input_access_add_script(owner, prefix):
    """Script aditivo para um banco v1 ja criado: so a funcionalidade SCRIPT_INPUT_ACCESS.

    Faz o MERGE da funcionalidade e do vinculo com o ADMINISTRADOR, os mesmos do seed; nenhuma
    tabela, coluna ou GRANT muda. Os MERGE sao idempotentes: o script pode rodar de novo. O
    99_validate confere a contagem de funcionalidades e de vinculos.
    """
    sql_ident.validate_owner(owner)
    sql_ident.validate_prefix(prefix)
    rows = [
        "-- ==============================================================================",
        "-- Script Scheduling Service (SSS) - Script aditivo (Entradas de Scripts)",
        "-- Para um banco v1 ja criado: inclui a funcionalidade SCRIPT_INPUT_ACCESS e o",
        "-- vinculo com o ADMINISTRADOR. Nao apaga nem altera nada; pode rodar de novo.",
        "-- Rode com autorizacao operacional e confira com o {}.".format(
            sql_file_name("validate", owner, prefix)),
        "-- Owner: {}".format(owner),
        "-- Prefixo: {}".format(prefix),
        "-- ==============================================================================",
        "SET DEFINE OFF;",
        "SET SERVEROUTPUT ON;",
        "WHENEVER SQLERROR EXIT FAILURE ROLLBACK;",
        "WHENEVER OSERROR EXIT FAILURE ROLLBACK;",
        "",
        "-- Funcionalidade SCRIPT_INPUT_ACCESS e vinculo com o ADMINISTRADOR",
    ]
    for statement in build_seed_statements(owner, prefix):
        if "'SCRIPT_INPUT_ACCESS'" in statement:
            rows.append(statement)
    rows.extend([
        "COMMIT;",
        "",
        "PROMPT Script aditivo de Entradas de Scripts concluido com sucesso!",
        "EXIT;",
        "",
    ])
    return "\n".join(rows)


def build_phase2_cleanup_script(owner, prefix):
    """Script SQL idempotente (ASCII) de corte limpo da Fase 2 sobre esquema existente.

    Executa:
      1. DROP TABLE ... CASCADE CONSTRAINTS PURGE e DROP SEQUENCE das 3 estruturas legadas de Entrada
         (input_delivery, input_listing, input_upload);
      2. Remocao das funcionalidades obsoletas (UPLOAD_INPUT, FILES_UPLOAD, FILES_DOWNLOAD) em
         profile_feature e features;
      3. Criacao da tabela upload_dirs, sequence, trigger BI, PK/UK/CK/indice e comentarios;
      4. MERGE das novas funcionalidades (UPLOAD_ACCESS, MANAGE_UPLOAD_DIRS) e vinculo ao ADMINISTRADOR.
    """
    sql_ident.validate_owner(owner)
    sql_ident.validate_prefix(prefix)
    owner_u = owner.upper()
    schema = sql_ident.names(prefix)
    upl = schema["upload_dirs"]
    fea_tbl = "%s.%s" % (owner_u, schema["features"]["tabela"])
    pfea_tbl = "%s.%s" % (owner_u, schema["profile_feature"]["tabela"])
    prf_tbl = "%s.%s" % (owner_u, schema["profiles"]["tabela"])
    seq_fea = "%s.%s" % (owner_u, schema["features"]["sequence"])
    seq_pfea = "%s.%s" % (owner_u, schema["profile_feature"]["sequence"])

    legacy_tables = ("input_delivery", "input_listing", "input_upload")
    lines = [
        "SET DEFINE OFF;",
        "SET SERVEROUTPUT ON;",
        "WHENEVER SQLERROR EXIT FAILURE ROLLBACK;",
        "WHENEVER OSERROR EXIT FAILURE ROLLBACK;",
        "",
        "-- ==============================================================================",
        "-- FASE 2 (CORTE LIMPO): REMOCAO DE ENTRADAS LEGADAS E CRIACAO DE UPLOAD_DIRS",
        "-- Owner: %s | Prefixo: %s" % (owner_u, prefix),
        "-- ==============================================================================",
        "",
        "PROMPT 1/4 Removendo tabelas e sequences legadas de Entradas...",
    ]
    for ent in legacy_tables:
        tname = "%s.%s%s" % (owner_u, prefix, ent)
        sname = "%s.sq_%s%s" % (owner_u, prefix, ent)
        lines.extend([
            "BEGIN",
            "    EXECUTE IMMEDIATE 'DROP TABLE %s CASCADE CONSTRAINTS PURGE';" % tname,
            "EXCEPTION WHEN OTHERS THEN",
            "    IF SQLCODE != -942 THEN RAISE; END IF;",
            "END;",
            "/",
            "BEGIN",
            "    EXECUTE IMMEDIATE 'DROP SEQUENCE %s';" % sname,
            "EXCEPTION WHEN OTHERS THEN",
            "    IF SQLCODE != -2289 THEN RAISE; END IF;",
            "END;",
            "/",
        ])

    lines.extend([
        "",
        "PROMPT 2/4 Removendo permissoes legadas (UPLOAD_INPUT, FILES_UPLOAD, FILES_DOWNLOAD)...",
        "DELETE FROM %s WHERE feature_id IN (" % pfea_tbl,
        "    SELECT id FROM %s WHERE code IN ('UPLOAD_INPUT', 'FILES_UPLOAD', 'FILES_DOWNLOAD')" % fea_tbl,
        ");",
        "DELETE FROM %s WHERE code IN ('UPLOAD_INPUT', 'FILES_UPLOAD', 'FILES_DOWNLOAD');" % fea_tbl,
        "",
        "PROMPT 3/4 Criando tabela, sequence, constraints e comentarios de upload_dirs...",
    ])

    for item in build_ddl_statements(owner_u, prefix):
        if item.entity == "upload_dirs":
            sql_stmt = item.sql.rstrip()
            if item.kind in ("TRIGGER_BI", "TRIGGER_BU"):
                lines.append(sql_stmt)
                lines.append("/")
            else:
                if not sql_stmt.endswith(";"):
                    sql_stmt += ";"
                lines.append(sql_stmt)
            lines.append("")
    upl_ref = "%s.%s" % (owner_u, upl["tabela"])
    for comment_sql in build_comment_statements(owner_u, prefix):
        if upl_ref in comment_sql:
            cstmt = comment_sql.rstrip()
            if not cstmt.endswith(";"):
                cstmt += ";"
            lines.append(cstmt)
    lines.append("")

    lines.extend([
        "PROMPT 4/4 Cadastrando funcionalidades UPLOAD_ACCESS e MANAGE_UPLOAD_DIRS...",
    ])
    for mod, code, name, desc in FEATURE_CATALOG:
        if code not in ("UPLOAD_ACCESS", "MANAGE_UPLOAD_DIRS"):
            continue
        lines.extend([
            "MERGE INTO %s tgt" % fea_tbl,
            "USING (SELECT '%s' AS code FROM DUAL) src" % code,
            "ON (tgt.code = src.code)",
            "WHEN MATCHED THEN UPDATE SET",
            "    tgt.name = '%s'," % _escape_sql(name),
            "    tgt.module = '%s'," % _escape_sql(mod),
            "    tgt.description = '%s'," % _escape_sql(desc),
            "    tgt.active = 'Y',",
            "    tgt.updated_at = SYSDATE,",
            "    tgt.updated_by = 'SYSTEM:seed'",
            "WHEN NOT MATCHED THEN INSERT",
            "    (id, code, name, module, description, active, created_at, created_by)",
            "VALUES",
            "    (%s.NEXTVAL, '%s', '%s', '%s', '%s', 'Y', SYSDATE, 'SYSTEM:seed');" % (
                seq_fea, _escape_sql(code), _escape_sql(name), _escape_sql(mod), _escape_sql(desc),
            ),
            "",
            "INSERT INTO %s (id, profile_id, feature_id, created_at, created_by)" % pfea_tbl,
            "SELECT %s.NEXTVAL, p.id, f.id, SYSDATE, 'SYSTEM:seed'" % seq_pfea,
            "FROM %s p, %s f" % (prf_tbl, fea_tbl),
            "WHERE p.name = 'ADMINISTRADOR' AND f.code = '%s'" % code,
            "  AND NOT EXISTS (",
            "      SELECT 1 FROM %s pf WHERE pf.profile_id = p.id AND pf.feature_id = f.id" % pfea_tbl,
            "  );",
            "",
        ])

    lines.extend([
        "COMMIT;",
        "PROMPT Corte limpo da Fase 2 (%s) concluido com sucesso!" % upl["tabela"],
        "EXIT;",
        "",
    ])
    return ascii_sql("\n".join(lines))


