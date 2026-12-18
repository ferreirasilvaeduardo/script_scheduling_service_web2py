# Script Scheduling Service (SSS) — Catálogo de Scripts Utilitários

Documento de especificação, governança e catálogo operacional dos **14 scripts utilitários de manipulação de arquivos** homologados e cadastrados por padrão no SSS.

---

## 1. Visão Geral

Para atender aos cenários operacionais frequentes de manipulação de arquivos corporativos (compactação, descompactação, divisão, consolidação, conversão de encoding, deduplicação, higienização, filtros e cálculo de integridade criptográfica), foram homologados **14 scripts utilitários**, desenvolvidos em conformidade com as diretrizes do projeto:

- **Runtime:** Compatíveis com Python 3.6.0+ (sintaxe e biblioteca padrão da 3.6.0; validados de 3.6.0 a 3.13) e Shell POSIX (`/bin/bash` e `/bin/sh`).
- **Segurança e Isolamento:**
  - Caminhos recebidos do agente, que já passaram pelo `path_guard` no disparo (README §8.5); o `descompactar_zip` recusa *zip slip* (entrada com `..` ou caminho absoluto);
  - Leitura em *streaming* / blocos (*chunks*) para arquivos de grande porte, com baixo uso de memória;
  - Parâmetros sanitizados sem injeção de comandos.
- **Localização dos Fontes:**
  - **Repositório (DEV):** `scripts_ambiente/utilitarios/`; o agente usa a pasta base `<RAIZ>/scripts_ambiente`. Inclui também o módulo auxiliar `scripts_ambiente/utilitarios/sss_context.py` (`load_sss_context()`), zero dependências externas e compatível com Python 3.6.0+, para leitura de `SSS_CONTEXT_FILE` (incorporar `load_sss_context()` garante portabilidade inclusive quando o agente estiver com `[agent] python_isolated = true` sob `python3 -I`; no padrão `python_isolated = false`, módulos locais e `PYTHONPATH` via `env_passthrough` funcionam normalmente).
  - **Instalação no servidor:** `<RAIZ>/scripts_ambiente/utilitarios/`, na pasta base padrão do agente (`scripts_ambiente/`, sem `script_base_dir` no `config.ini`; CR-028 e CR-032), a partir do `utilitarios.tar.gz` gerado pelo `make package` (§6.1). O pacote da aplicação (`tools/package.py`) não leva `scripts_ambiente/`, e o `sss-update.sh` preserva essa pasta: com utilitário novo, extraia o `utilitarios.tar.gz` de novo.
- **Cadastro no catálogo (CR-023):** o seed cadastra os 14 scripts com caminho relativo à pasta base do agente (`utilitarios/<arquivo>`). O mesmo cadastro vale no DEV e no PROD; só a pasta base muda.

---

## 2. Matriz dos 14 Scripts Utilitários

| # | Nome da Rotina | Interpretador | Tipo Param | Grupo / Categoria / Etapa | Timeout (s) | Max Paralelo | Arquivo Físico |
|:---:|:---|:---:|:---:|:---|:---:|:---:|:---|
| 1 | `zipar_arquivos` | `python3` | `NAMED` | `UTILITARIOS` / `ARQUIVOS` / `COMPACTACAO` | 1800 | 2 | `zipar_arquivos.py` |
| 2 | `descompactar_zip` | `python3` | `NAMED` | `UTILITARIOS` / `ARQUIVOS` / `DESCOMPACTACAO` | 1800 | 2 | `descompactar_zip.py` |
| 3 | `quebrar_arquivo` | `python3` | `NAMED` | `UTILITARIOS` / `ARQUIVOS` / `DIVISAO` | 1800 | 2 | `quebrar_arquivo.py` |
| 4 | `juntar_arquivos` | `python3` | `NAMED` | `UTILITARIOS` / `ARQUIVOS` / `CONCATENACAO` | 1800 | 2 | `juntar_arquivos.py` |
| 5 | `converter_encoding` | `python3` | `NAMED` | `UTILITARIOS` / `ARQUIVOS` / `CONVERSAO` | 1800 | 2 | `converter_encoding.py` |
| 6 | `substituir_texto` | `python3` | `NAMED` | `UTILITARIOS` / `ARQUIVOS` / `TRANSFORMACAO` | 1800 | 2 | `substituir_texto.py` |
| 7 | `remover_duplicadas` | `python3` | `NAMED` | `UTILITARIOS` / `ARQUIVOS` / `HIGIENIZACAO` | 1800 | 2 | `remover_duplicadas.py` |
| 8 | `gerar_hash_arquivo` | `python3` | `NAMED` | `UTILITARIOS` / `ARQUIVOS` / `AUDITORIA` | 1800 | 2 | `gerar_hash_arquivo.py` |
| 9 | `compactar_targz` | `bash` | `NAMED` | `UTILITARIOS` / `ARQUIVOS` / `COMPACTACAO` | 1800 | 2 | `compactar_targz.sh` |
| 10 | `descompactar_targz` | `bash` | `NAMED` | `UTILITARIOS` / `ARQUIVOS` / `DESCOMPACTACAO` | 1800 | 2 | `descompactar_targz.sh` |
| 11 | `contar_linhas_arquivo` | `sh` | `POSITIONAL` | `UTILITARIOS` / `ARQUIVOS` / `ANALISE` | 600 | 2 | `contar_linhas_arquivo.sh` |
| 12 | `filtrar_linhas` | `bash` | `NAMED` | `UTILITARIOS` / `ARQUIVOS` / `FILTRAGEM` | 1800 | 2 | `filtrar_linhas.sh` |
| 13 | `ordenar_arquivo` | `sh` | `NAMED` | `UTILITARIOS` / `ARQUIVOS` / `ORGANIZACAO` | 1800 | 2 | `ordenar_arquivo.sh` |
| 14 | `limpar_linhas_vazias` | `bash` | `NAMED` | `UTILITARIOS` / `ARQUIVOS` / `HIGIENIZACAO` | 1800 | 2 | `limpar_linhas_vazias.sh` |

---

## 3. Gestão de Parâmetros Homologados (`tbsss_parameters`)

Neste documento, `tbsss_*` é o prefixo lógico das tabelas; o físico é `tbsdev_` no DEV e `tbsprd_` no PROD.

Os parâmetros abaixo são componentes reutilizáveis cadastrados no banco de dados e vinculados a cada rotina conforme as necessidades de entrada:

Na coluna "Orientação", o que se espera do valor: o seed não grava regex nem faixa, e quem valida o conteúdo é o próprio script (o SSS confere o tipo, as opções de `SELECT` e o tamanho, README §6).

| Código | Flag Nomeada | Rótulo (Label) | Tipo | Orientação | Valor Padrão |
|:---|:---:|:---|:---:|:---|:---:|
| `arq_origem` | `--origem` | Arquivo ou Pasta de Origem | `TEXT` | Caminho absoluto normalizado | — |
| `arq_destino` | `--destino` | Arquivo ou Pasta de Destino | `TEXT` | Caminho absoluto normalizado | — |
| `arq_zip` | `--arquivo-zip` | Arquivo ZIP | `TEXT` | Caminho do pacote `.zip` | — |
| `arq_tar` | `--arquivo-tar` | Arquivo TAR.GZ | `TEXT` | Caminho do pacote `.tar.gz` | — |
| `nivel_compressao` | `--nivel` | Nível de Compressão (1-9) | `NUMBER` | Faixa de 1 a 9 | `6` |
| `linhas_por_parte` | `--linhas-por-parte` | Linhas por Parte | `NUMBER` | Quantidade inteira positiva | `1000` |
| `prefixo_saida` | `--prefixo-saida` | Prefixo dos Arquivos Gerados | `TEXT` | Prefixo de caminho e nome | `/tmp/parte_` |
| `padrao_origem` | `--padrao-origem` | Padrão de Origem (Glob) | `TEXT` | Máscara de busca (ex: `/tmp/parte_*`) | `/tmp/parte_*` |
| `enc_origem` | `--enc-origem` | Codificação de Origem | `SELECT` | `ISO-8859-1`, `UTF-8`, `CP1252`, `ASCII` | `ISO-8859-1` |
| `enc_destino` | `--enc-destino` | Codificação de Destino | `SELECT` | `UTF-8`, `ISO-8859-1`, `CP1252` | `UTF-8` |
| `termo_busca` | `--busca` | Texto a Localizar | `TEXT` | String de busca | — |
| `termo_substituicao` | `--substituicao` | Texto Substituto | `TEXT` | Nova string | — |
| `flag_ordenar` | `--ordenar` | Ordenar Resultado | `SELECT` | `S` (Sim), `N` (Não) | `S` |
| `tipo_hash` | `--algoritmo` | Algoritmo de Hash | `SELECT` | `sha256`, `md5`, `sha1` | `sha256` |
| `termo_filtro` | `--padrao` | Padrão de Filtragem | `TEXT` | Termo para filtragem | — |
| `flag_inverter` | `--inverter` | Inverter Seleção | `SELECT` | `N` (Manter), `S` (Excluir) | `N` |
| `flag_numerico` | `--numerico` | Ordenação Numérica | `SELECT` | `N` (Alfanumérica), `S` (Numérica) | `N` |
| `flag_reverso` | `--reverso` | Ordem Reversa (Decrescente) | `SELECT` | `N` (Crescente), `S` (Decrescente) | `N` |
| `caminho_arquivo` | *(posicional)* | Caminho do Arquivo | `TEXT` | Argumento posicional 1 | — |

---

## 4. Detalhamento Operacional dos Scripts

### 4.1 `zipar_arquivos` (Python 3)
- **Finalidade:** Compacta um arquivo individual ou uma árvore completa de diretórios em formato `.zip`.
- **Parâmetros:**
  1. `arq_origem` (`--origem`, obrigatório)
  2. `arq_destino` (`--destino`, obrigatório)
  3. `nivel_compressao` (`--nivel`, opcional, padrão `6`)
- **Nível de compressão:** inteiro de 1 a 9, aplicado em qualquer versão do Python (no 3.7+ pelo `compresslevel` do `zipfile`; no 3.6, cujo `zipfile` não aceita o nível, por um gravador próprio do script, com `zlib` em blocos e zip64 quando preciso). Fora da faixa ou não inteiro (ex.: `0`, `10`, `x`): mensagem no stderr e saída 2, sem criar o arquivo `.zip`.
- **Exemplo de Execução CLI:**
  ```bash
  python3 scripts_ambiente/utilitarios/zipar_arquivos.py --origem /dados/relatorios --destino /backup/relatorios.zip --nivel 9
  ```

### 4.2 `descompactar_zip` (Python 3)
- **Finalidade:** Extrai o conteúdo de um pacote `.zip` para um diretório de destino, incluindo proteção ativa contra *zip slip* (*path traversal*).
- **Parâmetros:**
  1. `arq_zip` (`--arquivo-zip`, obrigatório)
  2. `arq_destino` (`--destino`, obrigatório)
- **Exemplo de Execução CLI:**
  ```bash
  python3 scripts_ambiente/utilitarios/descompactar_zip.py --arquivo-zip /backup/relatorios.zip --destino /dados/relatorios_extracao
  ```

### 4.3 `quebrar_arquivo` (Python 3)
- **Finalidade:** Divide arquivos texto extensos em partes menores contendo no máximo $N$ linhas por bloco.
- **Parâmetros:**
  1. `arq_origem` (`--origem`, obrigatório)
  2. `linhas_por_parte` (`--linhas-por-parte`, opcional, padrão `1000`)
  3. `prefixo_saida` (`--prefixo-saida`, opcional, padrão `/tmp/parte_`)
- **Exemplo de Execução CLI:**
  ```bash
  python3 scripts_ambiente/utilitarios/quebrar_arquivo.py --origem /dados/extrato_anual.csv --linhas-por-parte 5000 --prefixo-saida /dados/partes/extrato_
  ```

### 4.4 `juntar_arquivos` (Python 3)
- **Finalidade:** Concatena em streaming blocos de arquivos particionados (ordenados alfanumericamente) gerando um arquivo consolidado final.
- **Parâmetros:**
  1. `padrao_origem` (`--padrao-origem`, obrigatório, padrão `/tmp/parte_*`)
  2. `arq_destino` (`--destino`, obrigatório)
- **Exemplo de Execução CLI:**
  ```bash
  python3 scripts_ambiente/utilitarios/juntar_arquivos.py --padrao-origem "/dados/partes/extrato_*" --destino /dados/extrato_consolidado.csv
  ```

### 4.5 `converter_encoding` (Python 3)
- **Finalidade:** Converte a codificação de caracteres de arquivos texto (ex.: migração de bases legadas ISO-8859-1/Latin1 ou CP1252 para UTF-8).
- **Parâmetros:**
  1. `arq_origem` (`--origem`, obrigatório)
  2. `arq_destino` (`--destino`, obrigatório)
  3. `enc_origem` (`--enc-origem`, opcional, padrão `ISO-8859-1`)
  4. `enc_destino` (`--enc-destino`, opcional, padrão `UTF-8`)
- **Exemplo de Execução CLI:**
  ```bash
  python3 scripts_ambiente/utilitarios/converter_encoding.py --origem /dados/legado.txt --destino /dados/moderno_utf8.txt --enc-origem ISO-8859-1 --enc-destino UTF-8
  ```

### 4.6 `substituir_texto` (Python 3)
- **Finalidade:** Localiza e substitui ocorrências de strings em arquivos texto com geração de relatório de linhas afetadas.
- **Parâmetros:**
  1. `arq_origem` (`--origem`, obrigatório)
  2. `arq_destino` (`--destino`, obrigatório)
  3. `termo_busca` (`--busca`, obrigatório)
  4. `termo_substituicao` (`--substituicao`, obrigatório)
- **Exemplo de Execução CLI:**
  ```bash
  python3 scripts_ambiente/utilitarios/substituir_texto.py --origem /dados/config.ini --destino /dados/config_novo.ini --busca "10.0.0.1" --substituicao "10.0.0.2"
  ```

### 4.7 `remover_duplicadas` (Python 3)
- **Finalidade:** Remove linhas duplicadas de arquivos texto, com opção de manter a ordem original de inserção ou ordenar alfabeticamente.
- **Parâmetros:**
  1. `arq_origem` (`--origem`, obrigatório)
  2. `arq_destino` (`--destino`, obrigatório)
  3. `flag_ordenar` (`--ordenar`, opcional, padrão `S`)
- **Memória:** as linhas únicas ficam num `OrderedDict` até a gravação; o uso de memória cresce com a quantidade de linhas distintas (não é *streaming*).
- **Exemplo de Execução CLI:**
  ```bash
  python3 scripts_ambiente/utilitarios/remover_duplicadas.py --origem /dados/lista_emails.txt --destino /dados/lista_emails_unicos.txt --ordenar S
  ```

### 4.8 `gerar_hash_arquivo` (Python 3)
- **Finalidade:** Calcula a assinatura de integridade criptográfica (SHA-256, MD5 ou SHA-1) através de leitura em blocos (*streaming*), suportando arquivos de múltiplos gigabytes com baixo consumo de memória.
- **Parâmetros:**
  1. `arq_origem` (`--origem`, obrigatório)
  2. `tipo_hash` (`--algoritmo`, opcional, padrão `sha256`)
- **Exemplo de Execução CLI:**
  ```bash
  python3 scripts_ambiente/utilitarios/gerar_hash_arquivo.py --origem /dados/remessa.txt --algoritmo sha256
  ```

### 4.9 `compactar_targz` (Bash)
- **Finalidade:** Empacota e compacta arquivo ou pasta em formato `.tar.gz`.
- **Parâmetros:**
  1. `arq_origem` (`--origem`, obrigatório)
  2. `arq_destino` (`--destino`, obrigatório)
- **Exemplo de Execução CLI:**
  ```bash
  scripts_ambiente/utilitarios/compactar_targz.sh --origem /dados/arquivos --destino /backup/arquivos.tar.gz
  ```

### 4.10 `descompactar_targz` (Bash)
- **Finalidade:** Valida a integridade do arquivo `.tar.gz` e extrai o conteúdo no diretório de destino.
- **Parâmetros:**
  1. `arq_tar` (`--arquivo-tar`, obrigatório)
  2. `arq_destino` (`--destino`, obrigatório)
- **Exemplo de Execução CLI:**
  ```bash
  scripts_ambiente/utilitarios/descompactar_targz.sh --arquivo-tar /backup/arquivos.tar.gz --destino /dados/arquivos_extraidos
  ```

### 4.11 `contar_linhas_arquivo` (POSIX Sh)
- **Finalidade:** Executa análise volumétrica completa de arquivo texto (linhas totais, linhas preenchidas, linhas vazias, palavras e tamanho em bytes) usando modo posicional/sequencial.
- **Parâmetros:**
  1. `caminho_arquivo` (*posicional $1*, obrigatório)
- **Exemplo de Execução CLI:**
  ```bash
  scripts_ambiente/utilitarios/contar_linhas_arquivo.sh /dados/carga.csv
  ```

### 4.12 `filtrar_linhas` (Bash)
- **Finalidade:** Filtra linhas de arquivo baseado em padrão de texto, com suporte a inversão de seleção (`grep -v`).
- **Parâmetros:**
  1. `arq_origem` (`--origem`, obrigatório)
  2. `arq_destino` (`--destino`, obrigatório)
  3. `termo_filtro` (`--padrao`, obrigatório)
  4. `flag_inverter` (`--inverter`, opcional, padrão `N`)
- **Exemplo de Execução CLI:**
  ```bash
  scripts_ambiente/utilitarios/filtrar_linhas.sh --origem /dados/log.txt --destino /dados/erros.txt --padrao "ERROR" --inverter N
  ```

### 4.13 `ordenar_arquivo` (POSIX Sh)
- **Finalidade:** Ordena linhas de arquivo texto com opções para ordenação alfanumérica, numérica (`sort -n`) e reversa (`sort -r`).
- **Parâmetros:**
  1. `arq_origem` (`--origem`, obrigatório)
  2. `arq_destino` (`--destino`, obrigatório)
  3. `flag_numerico` (`--numerico`, opcional, padrão `N`)
  4. `flag_reverso` (`--reverso`, opcional, padrão `N`)
- **Exemplo de Execução CLI:**
  ```bash
  scripts_ambiente/utilitarios/ordenar_arquivo.sh --origem /dados/valores.txt --destino /dados/valores_ordenados.txt --numerico S --reverso N
  ```

### 4.14 `limpar_linhas_vazias` (Bash)
- **Finalidade:** Higieniza arquivos texto eliminando espaços em branco nas bordas e descartando linhas em branco ou contendo apenas espaços.
- **Parâmetros:**
  1. `arq_origem` (`--origem`, obrigatório)
  2. `arq_destino` (`--destino`, obrigatório)
- **Exemplo de Execução CLI:**
  ```bash
  scripts_ambiente/utilitarios/limpar_linhas_vazias.sh --origem /dados/bruto.txt --destino /dados/limpo.txt
  ```

---

## 5. Homologação, Perfis e Usuários Cadastrados no Oracle

Na implantação do banco de dados (via `scripts/init_db.py` ou script SQL `docs/sql/01_deploy_sss_openrisow_tbsprd.sql` no PROD / `docs/sql/01_deploy_sss_openrisow_tbsdev.sql` no DEV). As tabelas `tbsss_*` abaixo usam o prefixo lógico (físico `tbsdev_`/`tbsprd_`):

### 5.1 Homologação Técnica nos Ambientes (`tbsss_script_env`)
Todos os 14 scripts são automaticamente homologados para execução nos **5 ambientes padrão**:
- `CLONE2` (`10.238.55.146/gfprod`)
- `CLONE1` (`10.238.55.145/gfprod`)
- `CLONE6` (`10.238.45.230/svc_gfprodc6`)
- `CLONE7` (`10.238.45.230/svc_gfprodc7`)
- `GFPREPROD` (`10.129.177.188/GFPR`)
*Totalizando 70 registros de homologação técnica (14 scripts × 5 ambientes).*

### 5.2 Perfis de Acesso e Matriz de Autorização (`tbsss_profiles`, `tbsss_profile_feature`, `tbsss_profile_env`)
Foram configurados **3 perfis de acesso** (com nomes em português) com escopos operacionais e administrativos bem delineados:

| Perfil | Tipo | Funcionalidades Autorizadas (`tbsss_profile_feature`) | Ambientes Autorizados (`tbsss_profile_env`) |
|:---|:---:|:---|:---|
| `ADMINISTRADOR` | Super Administrador (`is_admin = 'Y'`) | Todas as 14 funcionalidades (`EXEC_SCRIPT`, `VIEW_LOGS`, `CANCEL_TICKET`, `DOWNLOAD_OUTPUT`, `UPLOAD_ACCESS`, `MANAGE_USERS`, `MANAGE_PROFILES`, `MANAGE_ENVIRONMENTS`, `MANAGE_SCRIPTS`, `MANAGE_SCRIPT_FILES`, `MANAGE_PARAMETERS`, `MANAGE_SCHEDULES`, `MANAGE_UPLOAD_DIRS`, `VIEW_AUDIT`) | Todos os 5 ambientes (`CLONE2`, `CLONE1`, `CLONE6`, `CLONE7`, `GFPREPROD`) |
| `OPERADOR` | Operacional (`is_admin = 'N'`) | `EXEC_SCRIPT`, `VIEW_LOGS`, `CANCEL_TICKET`, `DOWNLOAD_OUTPUT` (`UPLOAD_ACCESS` atribuível pela matriz do perfil) | Todos os 5 ambientes (`CLONE2`, `CLONE1`, `CLONE6`, `CLONE7`, `GFPREPROD`) |
| `CONSULTA` | Auditoria / Leitura (`is_admin = 'N'`) | Apenas leitura de logs e tickets (`VIEW_LOGS`) | Todos os 5 ambientes (`CLONE2`, `CLONE1`, `CLONE6`, `CLONE7`, `GFPREPROD`) |

*(Nota: o perfil `OPERATOR_HML` foi aposentado e retirado do catálogo e do seed).*

### 5.3 Liberação de Scripts por Perfil (`tbsss_profile_script`)
Todos os 14 scripts utilitários foram liberados para os 3 perfis operacionais cadastrados, totalizando **42 registros de permissão** (3 perfis × 14 scripts).

### 5.4 Usuários Padrão Cadastrados para Homologação e Demonstração (`tbsss_users`)
Para viabilizar a demonstração operacional e os testes de interface (conforme matriz utilizada na homologação das telas / UI Freeze), foram cadastrados **3 usuários padrão**:

| Login | Nome Completo | Perfil Atribuído | Privilégio Administrativo | Finalidade de Teste / Demonstração |
|:---|:---|:---|:---:|:---|
| `admin` | Super Administrador | `ADMINISTRADOR` | Sim (`is_admin = 'Y'`) | Acesso total a painéis administrativos, cadastros, agendamentos, trilha de auditoria e disparo de rotinas |
| `op.prod` | Operador Producao | `OPERADOR` | Não (`is_admin = 'N'`) | Disparo e acompanhamento de rotinas em ambientes de produção e clones |
| `consulta` | Auditor e Consulta | `CONSULTA` | Não (`is_admin = 'N'`) | Validação de acesso somente leitura, sem permissão para disparar scripts ou alterar cadastros |

*(Nota: o usuário `op.hml` foi descontinuado e removido do seed).*

> [!IMPORTANT]
> **Credenciais Padrão de Homologação / Demonstração:**
> - **Senha Inicial:** `Sss@Homolog2026!` (atende à política corporativa com 16 caracteres, maiúsculas, minúsculas, números e caracteres especiais).
> - **Hash no Banco:** Criptografado com PBKDF2-SHA256 (200.000 iterações): `pbkdf2_sha256$200000$8007db1bd770663178d0f1b1a129140c$9d9604af27e21326e982e5e7c64bfdd868c0995a97181b5a9695149755852d63`.
> - **Idempotência:** A rotina de seed em SQL e Python utiliza `MERGE INTO`, atualizando nome, perfil e reativando o usuário, mas **preserva o hash da senha existente** caso o operador já tenha trocado sua senha.

### 5.5 Vínculos no Catálogo de Parâmetros (`tbsss_script_param`)
Foram criados **38 vínculos de parâmetros**, estabelecendo ordem de exibição no formulário, obrigatoriedade e valores de substituição padrão para cada uma das 14 rotinas.

---

## 6. Procedimento de Instalação e Execução em Produção

### 6.1 Instalação dos Arquivos Físicos no Servidor Linux

Com a conta do SSS, sem root (DEPLOYMENT §4.0: um usuário de SO só), a partir do `utilitarios.tar.gz` gerado pelo `make package` / `make package-local` (DEPLOYMENT §3).

* **Cobertura completa do seed SQL:** os **únicos** scripts pré-cadastrados nos SQLs (`01_deploy_sss_<owner>_<prefixo>.sql`) de **DEV** e **PROD** são exclusivamente estes **14 utilitários** de `scripts_ambiente/utilitarios/` — e todos eles (mais o auxiliar `sss_context.py`, totalizando **15 arquivos**) já vêm dentro do `utilitarios.tar.gz`. Numa instalação limpa que use apenas os scripts pré-cadastrados no SQL, **nenhum outro arquivo de `scripts_ambiente/` precisa ser copiado** para o servidor (`operacional/`, `diagnostico/`, etc. só vão ao servidor se cadastrados manualmente pela tela ou na homologação em DEV).
* As entradas do tar já trazem o caminho `scripts_ambiente/utilitarios/`:

```bash
# na pasta do pacote, depois do sha256sum -c SHA256SUMS
tar -xzf utilitarios.tar.gz -C <RAIZ>
cd <RAIZ>
# padrao oficial: pastas 0555, arquivos 0444 e scripts .py/.sh 0555 (o agente recusa script gravavel por grupo ou por outros; README §8.5, AGENTS §3.2)
find scripts_ambiente/utilitarios -type d -exec chmod 0555 {} +
find scripts_ambiente/utilitarios -type f -exec chmod 0444 {} +
find scripts_ambiente/utilitarios -type f \( -name '*.py' -o -name '*.sh' \) -exec chmod 0555 {} +
```

**Modos (padrão oficial, o mesmo no DEPLOYMENT §1.3/§3 e no DEPLOYMENT-SERVER passo 10):** `scripts_ambiente/` com `0755` (o agente a cria assim); dentro de `scripts_ambiente/utilitarios/`, pastas `0555`, arquivos `0444` e `.py`/`.sh` `0555`; o resto da árvore fica com o modo de quem instala (o agente só exige arquivo não gravável por grupo nem por outros).

O pacote da aplicação (`tools/package.py`) não leva `scripts_ambiente/`, e o `sss-update.sh` preserva essa pasta: numa versão com utilitário novo ou alterado, devolva a escrita à conta (`chmod -R u+w scripts_ambiente/utilitarios`), extraia o `utilitarios.tar.gz` de novo e reaplique os modos.

Nada a configurar no `config.ini` do agente: sem `[storage] script_base_dir`, a pasta base é `scripts_ambiente/` (CR-023, CR-028; DEPLOYMENT §9). Ensaiado no PROD (CR-033 e CR-035).

### 6.2 Execução do Script SQL via SQL*Plus

Para criar o esquema com o catálogo num banco vazio:

```bash
# PROD (no DEV: docs/sql/01_deploy_sss_openrisow_tbsdev.sql)
sqlplus usuario_owner/senha@//host:porta/servico @docs/sql/01_deploy_sss_openrisow_tbsprd.sql
```

O `01_deploy_sss_<owner>_<prefixo>.sql` não roda sobre um esquema existente (para do primeiro erro; reaplicar exige o `02_rollback_sss_<owner>_<prefixo>.sql` antes, apagando os dados). Num banco em uso, **não rode o `scripts/init_db.py`**: ele reaplica o seed inteiro por `MERGE INTO` e devolve ao padrão (e reativa) ambientes, parâmetros, scripts, perfis e usuários mudados pela tela. O catálogo dos utilitários num banco em uso é mantido pela tela (Scripts e Parâmetros, com auditoria); quando uma versão traz funcionalidade nova no catálogo, aplique só os blocos `MERGE` indicados na nota da versão, copiados do `01_deploy` dela (DEPLOYMENT §18.2).
