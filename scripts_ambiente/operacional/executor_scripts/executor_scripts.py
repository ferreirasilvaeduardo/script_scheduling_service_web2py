#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""# Executor SQL, PL/SQL e Python

Executa scripts SQL, blocos PL/SQL anônimos e scripts Python. O executor valida a
entrada antes de executar, seleciona um backend Oracle, registra cada etapa e
guarda resultados e artefatos em um diretório exclusivo por execução.

## Contratos principais

- `AUTO` escolhe SQL*Plus quando disponível e só recorre ao driver Python quando
    o executável não está no `PATH`; falha do SQL*Plus não troca de backend.
- Para scripts `.py`, `TRCONECTAR_ORACLE=S` abre a conexão antes de `main(config)`;
    o padrão `N` não abre conexão automaticamente.
- SQL*Plus aplica `TRASPAS_CSV` com `QUOTE ON` (`S`) ou `QUOTE OFF` (`N`,
    padrão). Com `QUOTE OFF`, o SQL*Plus não coloca aspas externas nem escapa
    delimitadores ou quebras de linha nos valores. Para spools não vazios,
    linhas em branco (LF ou CRLF) são removidas via `LC_ALL=C awk '/[^ \t\r]/'`
    em arquivo temporário antes de eventual divisão por `TRQUEBRA`.
- O CSV do driver Python aplica `TRASPAS_CSV` e escapes. Na divisão, o
    cabeçalho se repete e são contados registros CSV, não linhas físicas.
- O cursor Oracle recebe `arraysize=5000` antes de `execute()`. Após verificar
    as colunas, usa lote de 5.000 registros sem LOB ou um registro com LOB.
    Para LOB, o ajuste posterior para `1` não garante que o buffer interno do
    driver seja reduzido, pois o tamanho inicial foi definido antes da execução.
- Scripts `.py` podem pedir uma conexão gerenciada com
    `-CONECTAR_ORACLE_EXECUCAO S` ou `TRCONECTAR_ORACLE=S`; o padrão é `N`.
- No driver Python, textos e CLOB/NCLOB preservam espaços e quebras de linha;
    CLOB/NCLOB são lidos em blocos de até 65.536 unidades UCS-2. BLOB/BFILE são
    lidos em blocos de até 65.536 bytes e viram representação textual Python de
    bytes; spools maiores que 64 KiB usam o diretório temporário do sistema.
- `DBMS_OUTPUT` é recebido em lotes de até 1.000 linhas e escrito no cliente;
    o buffer Oracle é habilitado sem limite explícito e pode crescer no servidor
    até o bloco acabar. O driver usa o tipo `SYS.DBMSOUTPUT_LINESARRAY`, que
    precisa estar acessível ao usuário do banco.
- INPUT é movido para a pasta da execução após a tentativa; CONFIG é copiado
    para essa pasta e permanece na origem. Nas definições arquivadas, somente
    credenciais reconhecidas são mascaradas; outros valores sensíveis permanecem.
    Se o arquivamento e o mascaramento forem bem-sucedidos, a cópia não
    mascarada é removida. Resultados e arquivos intermediários da execução
    recebem nomes exclusivos.
- O conteúdo SQL/PLSQL/Python após substituições é registrado no log. Conexões e
    valores associados a nomes de parâmetros sensíveis conhecidos são mascarados;
    segredos escritos diretamente como literais podem não ser reconhecidos.
- SQL*Plus e o driver Oracle Python arquivam o SQL/PLSQL substituído como `.sql`;
    scripts Python são copiados como `.py`. Essas cópias preservam os valores
    substituídos, inclusive eventuais segredos, e não entram automaticamente no ZIP.
- A telemetria de disco faz uma medição de `TMPDIR` por consulta que contém
    BLOB. Ela informa espaço, mas não reserva espaço nem interrompe a execução se
    estiver baixo.
- Em `INPUT` e `CONFIG`, `-MAX_PARALELISMO_PARAMETROS_EXECUCAO` (padrão `1`)
    permite executar múltiplos itens em paralelo via `ProcessPoolExecutor`, com
    até `min(max_paralelismo, total_itens)` workers isolados. Com valor `1` ou
    apenas um item, a execução ocorre sequencialmente no processo principal.
    Compactação ZIP, arquivamento `INPUT`/`CONFIG` e consolidação de falhas,
    avisos e `config.erro_encontrado` ocorrem sempre no processo principal.

## Requisitos e dependências

- Python 3.6 ou superior.
- Para SQL/PLSQL: SQL*Plus e/ou `oracledb` ou `cx_Oracle`, conforme o backend.
- Para o modo `oracledb=THICK`: Oracle Client instalado e inicializável.
- Scripts Python de entrada devem definir uma função chamável `main(config)`.
- A conexão padrão é lida de `/arquivos/CONNET_SH/DB_conn.txt`, quando o arquivo
    existe e pode ser lido; a biblioteca padrão pode sobrescrever esse valor.
    Também pode ser informada pela CLI ou por `TRCONEXAO`.

## Diretórios

Por padrão, os caminhos são relativos à raiz `DEV` ou `PROD`, identificada a
partir deste arquivo. Quando a biblioteca padrão do projeto é carregada,
`configuracoes.py` pode sobrescrever os diretórios de entrada, saída e log.
Sem a biblioteca padrão, as variáveis de ambiente
`DIRETORIO_LOG_EXECUTOR_SCRIPT_SQL_PLSQL_PY`,
`DIRETORIO_GERACAO_ARQUIVOS_EXECUTOR_SCRIPT_SQL_PLSQL_PY` e
`DIRETORIO_ENTRADA_EXECUTOR_SCRIPT_SQL_PLSQL_PY` podem sobrescrever esses
caminhos. As pastas necessárias são criadas automaticamente.

- Scripts SQL: `entradas/executor_script_sql_plsql_py/sqls`
- Scripts Python: `entradas/executor_script_sql_plsql_py/pys`
- Definições INPUT: `entradas/executor_script_sql_plsql_py/inputs`
- Definições CONFIG: `entradas/executor_script_sql_plsql_py/configs`
- Resultados: `saidas/geral/executor_script_sql_plsql_py/AAAAmmdd/HHmmss/<id>`
- Logs: `log/executor_script_sql_plsql_py/AAAAmmdd/HHmmss`

Cada execução recebe uma pasta de resultados com data, hora e identificador
único. O SQL enviado ao SQL*Plus e a cópia executada de um script Python também
ficam nessa pasta. Os logs usam pastas próprias por data e hora.

## Modos de entrada

### TERMINAL

Executa exatamente um arquivo `.sql` ou `.py`, localizado pelo nome ou prefixo.
`-ENTRADA_EXECUCAO` é obrigatório e deve terminar em `.sql` ou `.py`; a extensão
define a pasta de busca. A busca não diferencia maiúsculas de minúsculas e precisa
encontrar exatamente um arquivo.

```bash
python3 DEV/scripts/executor_script_sql_plsql_py/executor_script_sql_plsql_py.py \
        -TIPO_EXECUCAO TERMINAL \
        -ENTRADA_EXECUCAO consulta.sql \
        -FERRAMENTA_SQL_EXECUCAO PYTHON \
        -MODO_ORACLE_EXECUCAO THICK \
        -ASPAS_CSV_EXECUCAO N \
        -PARAMETROS_EXECUCAO CODIGO=123
```

`-PARAMETROS_EXECUCAO` aceita zero ou mais valores `CHAVE=VALOR` e só é permitido
em TERMINAL. Cada chave deve existir no conteúdo como `[:CHAVE]`; a substituição
não diferencia maiúsculas de minúsculas. Valores e chaves são removidos de
espaços externos. Parâmetros reservados do executor não podem ser redefinidos em
`-PARAMETROS_EXECUCAO`, mas marcadores `[:TR...]` presentes no script (exceto
`[:TRCONTEUDO]`, `[:TRMAX_PARALELISMO]` e `[:TRLISTA]`) são substituídos
automaticamente pelos valores efetivos da execução (`[:TRCONEXAO]` com
credenciais mascaradas).

### INPUT e CONFIG

Cada definição é um arquivo `.txt`, `.ini`, `.config` ou `.conf`, com um par
`CHAVE=VALOR` por linha. Linhas vazias e linhas cujo primeiro caractere não
branco seja `#` ou `;` são ignoradas. A primeira ocorrência de `=` separa chave
e valor; chaves duplicadas, chaves vazias e os parâmetros reservados
`TRCONTEUDO`, `TRMAX_PARALELISMO` e `TRLISTA` são rejeitados.

- INPUT lê definições de `entradas/executor_script_sql_plsql_py/inputs` e move
    cada definição processada para a pasta de resultados após a tentativa de
    execução, inclusive quando a execução falha. A definição arquivada contém
    credenciais reconhecidas mascaradas; a versão não mascarada é removida após
    o mascaramento bem-sucedido.
- CONFIG lê definições de `entradas/executor_script_sql_plsql_py/configs` e
    copia cada definição processada para a pasta de resultados após a tentativa
    de execução, inclusive quando ela falha, mantendo o original em `configs`.
    As credenciais reconhecidas na cópia arquivada são mascaradas; essa cópia
    não é incluída automaticamente no ZIP dos resultados.
- `TRSCRIPT` é obrigatório e identifica exatamente um SQL ou Python nas pastas
    `sqls` ou `pys`. Um valor terminado em `.PY` seleciona um script Python.
- As opções `TR...` ausentes usam os padrões correspondentes da CLI.
- Parâmetros adicionais são substituídos por marcadores `[:CHAVE]` no script.
    Cada parâmetro adicional precisa corresponder a um marcador existente.
    Marcadores de parâmetros reservados `[:TR...]` presentes no script (exceto
    `[:TRCONTEUDO]`, `[:TRMAX_PARALELISMO]` e `[:TRLISTA]`) também são
    substituídos pelos valores efetivos (`[:TRCONEXAO]` com credenciais
    mascaradas).
- Quando há mais de um item em `INPUT` ou `CONFIG` e
    `-MAX_PARALELISMO_PARAMETROS_EXECUCAO` é maior que `1`, os itens são
    executados em paralelo em processos separados.

Exemplo:

```ini
TRSCRIPT=consulta.sql
TRCONEXAO=usuario/senha@servico
TRFERRAMENTA_SQL=PYTHON
TRMODO_ORACLE=THICK
TRVALIDAR_PARAMETROS=S
TRDL=;
TRASPAS_CSV=N
TRQUEBRA=0
TRZIP=N
TRNOME_SAIDA=resultado
CODIGO=123
```

## Argumentos da linha de comando

Argumentos de CLI e opções equivalentes de INPUT/CONFIG:

| Argumento | Opção INPUT/CONFIG | Padrão | Descrição |
| --- | --- | --- | --- |
| `-TIPO_EXECUCAO` | — | `TERMINAL` | `TERMINAL`, `INPUT` ou `CONFIG`. |
| `-ENTRADA_EXECUCAO` | — | Obrigatório | Nome ou prefixo; em TERMINAL, terminado em `.sql` ou `.py`. |
| `-CONEXAO_EXECUCAO` | `TRCONEXAO` | Arquivo de conexão, se disponível | Conexão Oracle no formato `usuario/senha@dsn`. Necessária para SQL/PLSQL e para `.py` com conexão gerenciada. |
| `-CONECTAR_ORACLE_EXECUCAO` | `TRCONECTAR_ORACLE` | `N` | Com `S`, abre uma conexão gerenciada para `.py`; exige `TRCONEXAO`. |
| `-DELIMITADOR_EXECUCAO` | `TRDL` | `;` | Um único caractere delimitador CSV. |
| `-ASPAS_CSV_EXECUCAO` | `TRASPAS_CSV` | `N` | `S` coloca campos CSV entre aspas (`QUOTE_ALL` no driver Python; `QUOTE ON` no SQL*Plus); `N` omite aspas externas (driver Python escapa caracteres especiais; SQL*Plus usa `QUOTE OFF` sem escape). |
| `-QUEBRA_ARQUIVO_EXECUCAO` | `TRQUEBRA` | `0` | Máximo de registros CSV ou linhas TXT por parte; `0` desativa a divisão. |
| `-ZIPAR_ARQUIVOS_EXECUCAO` | `TRZIP` | `S` | `S` compacta os resultados registrados do item; `N` não cria ZIP. |
| `-NOME_SAIDA_EXECUCAO` | `TRNOME_SAIDA` | Nome do script | Nome-base, sem caminho. Um identificador único e a extensão são acrescentados. |
| `-FERRAMENTA_SQL_EXECUCAO` | `TRFERRAMENTA_SQL` | `AUTO` | `AUTO`, `SQLPLUS` ou `PYTHON`. |
| `-MODO_ORACLE_EXECUCAO` | `TRMODO_ORACLE` | `AUTO` | `AUTO`, `THIN` ou `THICK` para `oracledb`. |
| `-VALIDAR_PARAMETROS_EXECUCAO` | `TRVALIDAR_PARAMETROS` | `S` | `S` rejeita marcadores sem valor; `N` avisa e permite que permaneçam no script. |
| `-PARAMETROS_EXECUCAO` | — | Vazio | Pares `CHAVE=VALOR`; exclusivo de TERMINAL. |
| `-MAX_PARALELISMO_PARAMETROS_EXECUCAO` | — | `1` | Máximo de itens em paralelo (`ProcessPoolExecutor`) em INPUT/CONFIG; inteiro `>= 1` (`> 1` é rejeitado em TERMINAL). |

`TRDL` deve conter exatamente um caractere, `TRQUEBRA` deve ser um inteiro não
negativo e `-MAX_PARALELISMO_PARAMETROS_EXECUCAO` deve ser um inteiro maior ou
igual a `1` (valores maiores que `1` só são aceitos em INPUT ou CONFIG). Para
SQL*Plus, o delimitador deve ser ASCII imprimível e diferente de aspas duplas.
Opções com escolhas aceitam somente os valores listados. Um `NOME_SAIDA` não
pode conter caminho, aspas ou caracteres de controle.

No parser de fallback, `--LOG-- [CAMINHO]` é uma opção avançada, omitida do
`-h`. Um nome simples é criado na pasta de log padrão; um caminho com diretório
é usado como informado. Com a biblioteca padrão, o log é gerenciado por ela.
Use `-h` para consultar a ajuda da CLI da instalação atual.

## Substituição e validação de parâmetros

Em TERMINAL, INPUT e CONFIG, além dos parâmetros customizados `CHAVE=VALOR`,
marcadores `[:TR...]` correspondentes às opções reservadas efetivas (exceto
`[:TRCONTEUDO]`, `[:TRMAX_PARALELISMO]` e `[:TRLISTA]`) presentes no script são
substituídos automaticamente; para `[:TRCONEXAO]`, o valor inserido no script
tem as credenciais mascaradas.

`TRVALIDAR_PARAMETROS=S` (padrão) rejeita `[:CHAVE]` sem valor antes da execução.
Com `N`, o executor registra aviso e mantém o marcador; o banco pode rejeitar o
SQL/PLSQL resultante. A substituição é textual, sem bind variables: use apenas
com entradas confiáveis e valide os valores de acordo com o SQL esperado.

### Correção pendente: falso sucesso SQL*Plus

Com `TRVALIDAR_PARAMETROS=N`, uma consulta com marcador não substituído pode
gerar `SP2-0552` apenas no spool. Foi observado SQL*Plus retornando código zero
nessa situação: o executor pode registrar a mensagem de erro como CSV e informar
sucesso. Com código zero e sem erro no arquivo de diagnóstico, a cauda do spool
não é examinada. Isso também pode afetar outros erros SQL*Plus com esse padrão.

A correção ainda não foi implementada. Ela deve identificar esses erros sem
confundi-los com dados legítimos, preservar a gravação em fluxo e evitar reler o
arquivo inteiro. Até lá, mantenha `TRVALIDAR_PARAMETROS=S` e confira os
resultados; isso evita o caso de marcador pendente observado, mas não garante a
detecção de todos os erros `SP2-`.

## Seleção do backend Oracle

`AUTO` escolhe SQL*Plus quando `sqlplus` está no `PATH`; só usa o driver Python
quando SQL*Plus não está disponível. Uma falha do SQL*Plus não provoca fallback
automático para o driver. `SQLPLUS` exige o executável no `PATH`. `PYTHON` força
`oracledb`/`cx_Oracle`.

- `oracledb` é tentado antes de `cx_Oracle`.
- `MODO_ORACLE=AUTO` tenta Thin e depois Thick; se permitido, pode tentar
    `cx_Oracle` como backend Thick.
- `THIN` não precisa do Oracle Client. `THICK` precisa de um Oracle Client válido.
- O modo do `oracledb` é global ao processo; depois de inicializado em Thick, o
    mesmo processo não pode voltar a Thin (na execução paralela, cada worker
    executa em seu próprio processo isolado).
- `cx_Oracle` só é tentado quando o modo selecionado não é `THIN`.
- SQL*Plus não tem timeout neste executor. Seus diagnósticos são gravados em
    arquivo temporário, lidos em fluxo e removidos após a execução; o executor
    mantém uma cauda limitada a 64 KiB e procura códigos `ORA-`, `SP2-` e `PLS-`.
    Quando o retorno ou o diagnóstico já indica falha, também procura esses
    códigos nos últimos 64 KiB do spool. A limitação de falso sucesso descrita
    acima permanece pendente.

SQL*Plus aplica `WHENEVER SQLERROR/OSERROR ... ROLLBACK` e grava o resultado com
`SPOOL`. A conexão é enviada em um arquivo temporário restrito, removido após o
término do SQL*Plus. A substituição de variáveis SQL*Plus é desativada durante o
`CONNECT` e reativada antes do script. Em terminação forçada, arquivos
temporários podem permanecer no diretório de saída. Uma conexão informada pela
CLI pode ficar visível na lista de processos.
Para consultas e comandos SQL, o SQL*Plus usa `ARRAYSIZE 5000`, `TERMOUT OFF`,
`HEADING ON` e `MARKUP CSV ON` com `QUOTE ON` (`TRASPAS_CSV=S`) ou `QUOTE OFF`
(`TRASPAS_CSV=N`). Para blocos PL/SQL, garante `/` isolado em linha própria ao
final do arquivo `.sql` e configura `SERVEROUTPUT ON SIZE UNLIMITED`,
`HEADING OFF`, `MARKUP CSV OFF` e `TRIMOUT ON` (sem `TERMOUT OFF`), permitindo
a captura da saída de `DBMS_OUTPUT` no spool. Quando o spool tem conteúdo, o
executor remove linhas em branco (LF ou CRLF) com `LC_ALL=C awk '/[^ \t\r]/'`
gravando um arquivo temporário (`.awk_*`) no mesmo diretório e substituindo o
original após sucesso (o que pode exigir espaço adicional próximo ao tamanho do
spool e tempo de leitura e gravação integral). Em caso de falha do `awk`, o
aviso é registrado, o temporário é removido e o spool original é mantido. Para
`PLSQL`, se o spool ficar vazio (0 bytes) após a remoção de linhas em branco, a
execução conclui com sucesso sem registrar arquivo vazio para ZIP ou download.
Com `TRZIP=S`, as fontes dos resultados são removidas após a compactação
bem-sucedida. O script executado pode alterar essas configurações.

Para SQL*Plus (consultas SQL), `SPARTA_SQLPLUS_LONG` define o `SET LONG` em
bytes, de 1 a 2.000.000.000; o padrão é 16.777.216 (16 MiB). Valores LONG, LOB
ou XMLType acima do limite podem ser truncados pelo SQL*Plus. Consultas com
colunas LONG podem exigir memória proporcional ao limite configurado; ajuste-o à
capacidade do host. `SET LONGCHUNKSIZE` é definido como 65.536 bytes e o próprio
script SQL pode alterar esses parâmetros. O executor registra o limite
configurado no log.

## Execução de scripts Python

O executor copia o script para a pasta exclusiva da execução, carrega o módulo e
chama `main(config)`. O diretório da cópia é temporariamente acrescentado a
`sys.path`.

`config` é uma instância de `Configuracoes`. As propriedades de uso mais comum
são `config.diretorio_outputs`, `config.diretorio_sqls`, `config.diretorio_pys`,
`config.diretorio_inputs`, `config.diretorio_configs`, `config.argumentos`,
`config.erro_encontrado`, `config.aviso_acionado`, `config.conexao` e
`config.driver_oracle`.

Para o executor abrir uma conexão antes de `main(config)`, informe
`-CONECTAR_ORACLE_EXECUCAO S` ou `TRCONECTAR_ORACLE=S` e forneça `TRCONEXAO`.
O handle e o módulo do driver ficam em `config.conexao` e `config.driver_oracle`.
O padrão `N` mantém o comportamento atual. O executor fecha a conexão ao terminar
o item e usa `atexit` como proteção no encerramento normal. Para uma conexão
criada pelo próprio script, atribua o handle a `config.conexao` para transferir
sua gestão ao executor; não feche manualmente essa conexão. Handles mantidos em
outras variáveis não são gerenciados. `atexit` não cobre terminação forçada do
processo.

Exemplo de uso quando `TRCONECTAR_ORACLE=S`:

```python
def main(config):
    cursor = config.conexao.cursor()
    try:
        cursor.execute('SELECT 1 FROM dual')
        return 0 if cursor.fetchone()[0] == 1 else 1
    finally:
        cursor.close()
```

`main(config)` indica sucesso ao retornar `None`, `True` ou o inteiro `0`.
`False` ou qualquer outro inteiro/valor não nulo indica falha. Exceções também
são registradas como falha do item. Arquivos criados diretamente pelo script
Python não são renomeados, divididos ou amostrados automaticamente; grave-os em
`config.diretorio_outputs` e, se desejar incluí-los no ZIP/download do item,
registre os caminhos em `config.lista_compactar_arquivos_gerados`. Na execução
paralela, cada script recebe uma instância isolada de `Configuracoes` (com
`config.argumentos` serializado como `argparse.Namespace`), e os arquivos
registrados em `lista_compactar_arquivos_gerados`, bem como
`config.erro_encontrado` e `config.aviso_acionado`, são consolidados no
processo principal ao término do item.

## Resultados SQL e PL/SQL

- Consulta SQL gera CSV com cabeçalho quando há registros. O driver Python
    também grava o cabeçalho para consulta sem linhas; SQL*Plus registra um CSV
    vazio, sem cabeçalho, quando a consulta não retorna registros.
- O driver Python define `arraysize=5000`
    antes de `execute()` e busca até 5.000 linhas por lote; se a descrição
    contiver LOB, ajusta `arraysize` e busca uma linha por vez. A mudança após
    `execute()` não garante redução do buffer interno usado pelo driver.
- DML e DDL sem conjunto de resultados (um comando por arquivo `.sql` no driver
    Python) são confirmados com `commit()` e registram a quantidade afetada
    quando o driver a fornece.
- Bloco PL/SQL é identificado por `DECLARE` ou `BEGIN`, depois de comentários
    iniciais. Pelo driver Python, eventual `/` isolado em linha própria ao final
    é removido antes de `cursor.execute()`, o executor habilita `DBMS_OUTPUT`,
    confirma a transação e grava cada linha recebida em TXT. Não é criado TXT
    pelo driver se não houver linhas de saída.
- `DBMS_OUTPUT` é habilitado sem limite explícito no servidor Oracle. A gravação
    em lotes reduz as chamadas ao banco, mas o servidor ainda pode manter a saída
    em buffer até o bloco terminar. Cada lote pode conter até 1.000 linhas de
    até 32.767 bytes, com memória proporcional ao conteúdo. A resolução do tipo
    `SYS.DBMSOUTPUT_LINESARRAY` ocorre antes da execução do bloco.
- No driver Python, CLOB/NCLOB são lidos em blocos de até 65.536 unidades UCS-2,
    preservando espaços e quebras de linha. Caracteres Unicode suplementares
    ocupam duas unidades e não são divididos entre blocos. BLOB/BFILE são lidos
    em blocos de até 65.536 bytes e serializados como representação textual
    Python de bytes (`b'...'`). Spools BLOB acima de 64 KiB usam arquivo
    temporário no diretório de `tempfile`.
- SQL*Plus pode manter uma cópia `.sql` gerada na pasta da execução.

`TRQUEBRA` divide resultados sem contar o cabeçalho CSV. Cada parte recebe
cabeçalho próprio (quando CSV) e sufixo `_parte_NNN`. CSV do driver Python e CSV
do SQL*Plus com `TRASPAS_CSV=S` (`QUOTE ON`) são divididos por registros CSV;
CSV do SQL*Plus com `TRASPAS_CSV=N` (`QUOTE OFF`) é dividido por linhas físicas
repetindo o cabeçalho sem aplicar escape `\`; TXT é dividido por linhas físicas.
Se a divisão não for necessária, o arquivo original é mantido. A divisão de CSV
processa um registro por vez e sua memória depende do tamanho desse registro.
Durante a escrita pelo driver e a divisão com leitor CSV, o limite global de
leitura de campos é ampliado temporariamente e restaurado; ele não limita o
`csv.writer`.

`TRZIP=S` cria um ZIP com os arquivos de resultado registrados para o item e
remove os arquivos de origem após a compactação bem-sucedida (quando
`TRNOME_SAIDA` é informado, pontos no nome-base são preservados no nome do ZIP).
Arquivos arbitrários criados por scripts Python não são incluídos
automaticamente. Quando todas as entradas concluem com sucesso e há exatamente
um arquivo final disponível (ZIP ou arquivo único com `TRZIP=N`), o log registra
`##DOWNLOAD_DIR:` e `##DOWNLOAD_ARQ:`.

## Logs, amostras e espaço em disco

Os logs vão para stdout e para arquivo UTF-8. Registram etapas, parâmetros
efetivos, conteúdo final dos scripts, backend, caminhos, tempos, resultados e
resumo final. Credenciais em conexões e valores de parâmetros com nomes
sensíveis conhecidos são mascarados. Literais sensíveis escritos diretamente no
script podem não ser reconhecidos; proteja também o acesso aos logs e às cópias
arquivadas. Erros são destacados; evite colocar conteúdo sensível nos resultados
amostrados.

- De todas as saídas, caminho e tamanho são registrados. São amostrados no máximo
    cinco arquivos por item: três primeiros e dois últimos.
- Cada amostra usa até 1 MiB no início e 1 MiB no fim; registra até dez linhas
    físicas por extremidade e limita cada trecho a 1.000 caracteres. Campos CSV
    multilinha podem aparecer divididos na amostra; isso não altera o arquivo.
- Para consultas com BLOB, o log registra espaço livre inicial de `TMPDIR` uma
    vez por consulta e agrega a quantidade, o total e o maior tamanho dos BLOBs
    que foram armazenados temporariamente em disco.
- A telemetria informa espaço; não reserva espaço nem interrompe a execução se
    ele estiver baixo. Falta de espaço pode causar erro de escrita.

## Códigos de saída

- `0`: todas as entradas foram executadas com sucesso.
- `1`: uma ou mais execuções falharam ou algum procedimento sinalizou aviso.
- `2`: erro de sintaxe/argumentos tratado pelo `argparse` antes de iniciar o
    executor ou versão de Python inferior à mínima.
- `10`: um script Python definiu `config.erro_encontrado = True`.
- `93`: entrada/configuração inválida ou exceção não tratada pelo fluxo principal.
- `94`: opção inválida rejeitada pela integração com a biblioteca padrão do
    projeto ou validação de `-MAX_PARALELISMO_PARAMETROS_EXECUCAO`.

Para conferir as opções disponíveis na instalação atual, execute:

```bash
python3 DEV/scripts/executor_script_sql_plsql_py/executor_script_sql_plsql_py.py -h
```

## Algoritmo de execução

1. Interpreta os argumentos, carrega a conexão padrão quando disponível, cria as
    pastas de entrada/saída e configura os logs.
2. Valida o tipo e o nome da entrada. TERMINAL deve resolver para exatamente um
    `.sql` ou `.py`; INPUT/CONFIG deve resolver definições aceitas no diretório
    correspondente.
3. Para INPUT/CONFIG, lê pares `CHAVE=VALOR`, aplica padrões, valida opções e
    resolve `TRSCRIPT` para exatamente um script. Para TERMINAL, lê o script e
    aplica os valores de `-PARAMETROS_EXECUCAO`. Em todos os modos, substitui
    também marcadores reservados `[:TR...]` presentes no script (exceto
    `[:TRCONTEUDO]`, `[:TRMAX_PARALELISMO]` e `[:TRLISTA]`, com `[:TRCONEXAO]`
    mascarado).
4. Verifica conexão, delimitador, limites, opções e marcadores `[:CHAVE]`. Se a
    validação falhar, registra o erro e encerra sem executar os itens.
5. Se `-MAX_PARALELISMO_PARAMETROS_EXECUCAO` for `1` ou houver apenas um item,
    executa os itens sequencialmente no processo principal. Caso contrário,
    descarrega os buffers de saída/log (`_descarregar_logs_antes_fork()`),
    serializa o estado de `Configuracoes` e despacha os itens em paralelo via
    `ProcessPoolExecutor(max_workers=min(max_paralelismo, total_itens))`. Para
    cada item validado, registra os parâmetros efetivos com mascaramento de
    segredos reconhecidos e inicia o tempo da execução.
6. Se `TRSCRIPT` for `.py`, copia e importa o módulo, chama `main(config)` e
    considera sucesso apenas para `None`, `True` ou `0`.
7. Para SQL/PLSQL, seleciona o backend: PYTHON força o driver; SQLPLUS exige o
    executável; AUTO prefere SQL*Plus quando disponível e usa o driver Python
    apenas quando ele não está no `PATH`.
8. SQL*Plus recebe a conexão e comandos de execução e grava o spool diretamente.
    Diagnósticos são lidos em fluxo; códigos Oracle detectados, retorno diferente
    de zero ou spool ausente marcam falha. Spool vazio é aceito para blocos
    PL/SQL e scripts iniciados por `INSERT`, `UPDATE`, `DELETE`, `MERGE`,
    `TRUNCATE`, `CREATE`, `DROP`, `ALTER`, `SELECT` ou `WITH`. Para
    `SELECT`/`WITH`, o CSV vazio é registrado sem cabeçalho.
9. O driver Python conecta no modo Oracle escolhido. Para consulta, executa o
    SQL, busca em lotes e grava CSV; LOBs são tratados em blocos e BLOBs grandes
    usam spool temporário. Para PL/SQL, executa e confirma o bloco, depois grava
    `DBMS_OUTPUT` em lotes quando houver conteúdo.
10. Se `TRQUEBRA` for maior que zero, divide CSV/TXT em partes, repetindo o
     cabeçalho CSV sem contá-lo no limite (TXT de PL/SQL é dividido por linhas
     físicas sem cabeçalho nem aspas CSV). Registra caminhos, tamanhos e
     amostras.
11. No processo principal, conforme cada item termina, consolida arquivos
     gerados, `erro_encontrado` e `aviso_acionado`; com `TRZIP=S`, compacta os
     resultados registrados do item; caso contrário, os disponibiliza para
     download; em seguida move a definição em INPUT ou arquiva uma cópia
     mascarada em CONFIG, mantendo o original. Continua para os demais itens,
     mesmo se um deles falhar.
12. Consolida sucessos, falhas, avisos e `config.erro_encontrado`, registra o
     resumo e retorna o código final do processo.

## Fluxo de acionamento das funções

```text
__main__
└── main()
    ├── _parsear_argumentos()
    ├── Configuracoes(...)
    │   └── _criar_diretorios()
    ├── _configurar_arquivo_logger() (sem efeito com a biblioteca padrão)
    ├── _validar_parametros_entrada(config)
    │   ├── TERMINAL
    │   │   └── _validar_entrada_terminal(config, script)
    │   └── INPUT / CONFIG
    │       └── _validar_entradas_parametrizadas(config)
    ├── execução dos itens validados
    │   ├── sequencial (max_paralelismo <= 1 ou 1 item)
    │   │   └── _executar_item_sequencial(...)
    │   └── paralela (max_paralelismo > 1 e > 1 item)
    │       ├── _descarregar_logs_antes_fork()
    │       ├── _serializar_config_para_worker(config)
    │       └── ProcessPoolExecutor -> _executar_item_worker(...)
    │           ├── _reconstruir_config_no_worker(estado_config)
    │           └── _executar_item_sequencial(...)
    │               ├── _log_parametros_item(parametros)
    │               └── _executar_item_validado(config, parametros)
    │                   ├── script .py (verificado antes da ferramenta SQL)
    │                   │   └── _executar_script_python(...)
    │                   │       ├── copiar e carregar módulo; validar main(config)
    │                   │       ├── _conectar_driver_oracle(...) se TRCONECTAR_ORACLE=S
    │                   │       ├── executar main(config)
    │                   │       └── finally: fechar conexão gerenciada e limpar módulo/sys.path
    │                   └── script SQL/PLSQL: selecionar backend
    │                       ├── PYTHON, ou AUTO sem SQL*Plus
    │                       │   └── _executar_sql_driver(...)
    │                       │       ├── _conectar_driver_oracle(...)
    │                       │       ├── executar SQL/DML/DDL ou PL/SQL e gravar saída, se houver
    │                       │       ├── dividir resultado e registrar/amostrar arquivos
    │                       │       └── finally: fechar cursor e conexão
    │                       └── SQLPLUS, ou AUTO com SQL*Plus disponível
    │                           └── _executar_sqlplus(...)
    │                               ├── executar SQL*Plus via shell e here-doc
    │                               ├── _ler_saida_sqlplus(...)
    │                               ├── limpar linhas em branco via awk se spool não vazio
    │                               └── dividir resultado se solicitado e registrar/amostrar arquivos
    ├── finally por item no processo principal: _finalizar_item(...)
    │   ├── compactar resultados registrados se TRZIP=S;
    │   │   caso contrário, preparar arquivos para download
    │   ├── mover e mascarar definição se TIPO=INPUT
    │   └── copiar e mascarar definição se TIPO=CONFIG
    ├── consolidar falhas, avisos e config.erro_encontrado
    └── retornar código; __main__ atribui log.ret quando aplicável e chama sys.exit()
```

`_executar_item_validado()` escolhe `.py` antes de considerar a ferramenta SQL.
Para SQL, `PYTHON` usa o driver diretamente; `SQLPLUS` exige o executável; em
`AUTO`, SQL*Plus disponível é escolhido primeiro, sem fallback se sua execução
falhar. INPUT/CONFIG podem produzir vários itens, executados em sequência ou em
paralelo (`ProcessPoolExecutor`): a falha de um item é registrada e os demais
continuam. No processo principal, `_finalizar_item()` (no `finally` de cada
item) tenta compactar ou disponibilizar as saídas e arquivar a definição
INPUT/CONFIG, mesmo quando a execução falha.
"""

import os
import sys
if sys.version_info < (3, 6):
    sys.stderr.write('Este script requer Python 3.6 ou superior.\n')
    sys.exit(2)

import argparse
import csv
import copy
import atexit
from collections import deque
import io
import importlib.util
import logging
import datetime
import time
import re
import shutil
import shlex
import tempfile
import traceback
import unicodedata
import uuid
import zipfile
from itertools import islice
from typing import List, Optional
from concurrent.futures import ProcessPoolExecutor, as_completed

# Diretórios padrão do executor e dos arquivos de entrada e saída.
NOME_BASE_SCRIPT: str = os.path.splitext(os.path.basename(__file__))[0]
DIRETORIO_SCRIPT: str = os.path.dirname(os.path.abspath(__file__))
DIRETORIO_PADRAO: str = DIRETORIO_SCRIPT
DIRETORIO_RAIZ: str = os.path.dirname(os.path.dirname(DIRETORIO_PADRAO))
DATA_SISTEMA: str = str(datetime.datetime.now().strftime('%Y%m%d')).strip()
HORA_SISTEMA: str = str(datetime.datetime.now().strftime('%H%M%S')).strip()

DIRETORIO_LOG: str = DIRETORIO_PADRAO # os.path.join(DIRETORIO_RAIZ, 'log', NOME_BASE_SCRIPT)
DIRETORIO_GERACAO_ARQUIVOS: str = DIRETORIO_PADRAO # os.path.join(DIRETORIO_RAIZ, 'saidas', 'geral', NOME_BASE_SCRIPT)
DIR_ENTRADA: str = DIRETORIO_PADRAO # os.path.join(DIRETORIO_RAIZ, 'entradas', NOME_BASE_SCRIPT)
DIRETORIO_RELATORIO: str = DIRETORIO_GERACAO_ARQUIVOS

### 1. Direto no os.environ do processo filho (em memória)
### | Variável | Valor / Origem |
### | --- | --- |
### | `PATH` | `/usr/bin:/bin`, `/usr/local/bin`, `$ORACLE_HOME/bin`, `[agent] extra_path` e pasta do Python do agente |
### | `HOME` | `var/<agent_id>/works/ticket_<id>/exec` (também é o `cwd`) |
### | `TMPDIR` | `var/<agent_id>/works/ticket_<id>/exec/tmp` |
### | `LANG` e `LC_ALL` | Locale configurado no agente (no `3067`: `en_US.utf8`) |
### | `TZ` | Herdado do daemon, se definido (ex.: `America/Sao_Paulo`) |
### | `PYTHONDONTWRITEBYTECODE` | `1` |
### | `PYTHONIOENCODING` | `utf-8` |
### | `env_passthrough` do `config.ini` | Ex.: `ORACLE_HOME`, `TNS_ADMIN`, `NLS_LANG`, `LD_LIBRARY_PATH` (quando presentes no daemon e não bloqueadas) |
### | `SSS_CONTEXT_FILE` | Caminho absoluto do arquivo `var/<agent_id>/works/ticket_<id>/sss_context.env` (`0600`) |
### | `PADRAO_VALOR_RUN_CONEXAO_BD` e `SSS_ENVIRONMENT_CONNECTION` | `<user>/<password>@<dsn>` do ambiente (só quando há DSN + `[environment:<AMBIENTE>]` no `secrets.cfg`; mascaradas em logs) |
### | `SSS_PARAM_<CÓDIGO>` | Apenas parâmetros marcados como sigilosos (`sensitive = 'Y'`), nunca gravados em disco nem passados em `argv` |

### 2. Dentro do arquivo sss_context.env (lido via SSS_CONTEXT_FILE, permissão 0600)
### Todos os metadados e diretórios não sigilosos ficam gravados em formato POSIX (CHAVE=valor com shlex.quote):
### | Grupo | Variáveis |
### | --- | --- |
### | Ticket | `SSS_TICKET_ID`, `SSS_PARENT_TICKET_ID` (se reexecução), `SSS_EXECUTION_TYPE` (`MANUAL`/`AGENDADA`), `SSS_REQUESTED_BY`, `SSS_PRIORITY`, `SSS_STARTED_AT`, `SSS_SCHEDULED_AT`, `SSS_TIMEOUT_SECONDS` |
### | Agendamento (só se agendada) | `SSS_SCHEDULE_ID`, `SSS_SCHEDULE_NAME`, `SSS_RECURRENCE` |
### | Ambiente | `SSS_ENVIRONMENT`, `SSS_ENVIRONMENT_DESCRIPTION`, `SSS_ENVIRONMENT_DSN`, `SSS_ENVIRONMENT_USER` (sem senha) |
### | Script | `SSS_SCRIPT_ID`, `SSS_SCRIPT_NAME`, `SSS_INTERPRETER`, `SSS_SCRIPT_FILE`, `SSS_SCRIPT_DIR`, `SSS_SCRIPT_LINK` (se o caminho cadastrado for symlink/relativo diferente do arquivo real) |
### | Diretórios | `SSS_WORK_DIR` (`var/<agent_id>/works/ticket_<id>`, retido 365 dias), `SSS_OUTPUT_DIR` (coletado para a tela Saídas), `SSS_UPLOAD_DIRS` (lista `CODE1,CODE2`), `SSS_UPLOAD_<CODE>_DIR` (um por diretório ativo cadastrado em Diretórios de Upload) |
### | Logs e Agente | `SSS_LOG_DIR`, `SSS_LOG_FILE`, `SSS_AGENT_ID`, `SSS_AGENT_HOST`, `SSS_PLATFORM` (`LINUX`/`UNIX`), `SSS_VERSION` |
    


#=========================================================================================
### Leitura de Contexto SSS (`SSS_CONTEXT_FILE`) e Segredos em Memoria (`os.environ`)
###
### 1. Contexto nao sensivel em arquivo (`sss_context.env`, apontado por `SSS_CONTEXT_FILE`):
###    Metadados e diretorios (`SSS_TICKET_ID`, `SSS_REQUESTED_BY`, `SSS_ENVIRONMENT`,
###    `SSS_SCRIPT_FILE`, `SSS_LOG_DIR`, `SSS_OUTPUT_DIR`, `SSS_WORK_DIR`, `SSS_UPLOAD_DIRS`,
###    `SSS_UPLOAD_<CODE>_DIR`, `SSS_AGENT_ID`, etc.) sao carregados via `_load_sss_context()`,
###    compativel com `python3` padrão (`python_isolated = false`) e `python3 -I` sem depender de `PYTHONPATH`.
### 2. Segredos e credenciais exclusivamente em memoria (`os.environ`):
###    - `PADRAO_VALOR_RUN_CONEXAO_BD` / `SSS_ENVIRONMENT_CONNECTION` (mascaradas em logs)
###    - `SSS_PARAM_<CODIGO_MAIUSCULO>` para parametros marcados como `SENSITIVE = 'Y'`.
def _load_sss_context():
    context_file = os.environ.get('SSS_CONTEXT_FILE')
    if not context_file or not os.path.isfile(context_file):
        return {}
    ctx = {}
    with open(context_file, 'r', encoding='utf-8') as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, val = line.split('=', 1)
            tokens = shlex.split(val)
            ctx[key.strip()] = tokens[0] if tokens else ''
    return ctx


def _upload_code_slug(name):
    raw = str(name or '').strip()
    if not raw:
        return ''
    stem = re.sub(r'\.[A-Za-z][A-Za-z0-9]{0,5}$', '', raw)
    normalized = unicodedata.normalize('NFKD', stem)
    ascii_text = ''.join(ch for ch in normalized if ord(ch) < 128).upper()
    return re.sub(r'[^A-Z0-9_]+', '_', ascii_text).strip('_')


def _resolve_upload_input_dir(ctx, base_name):
    candidates = []
    for raw_name in (ctx.get('SSS_SCRIPT_NAME'), base_name):
        slug = _upload_code_slug(raw_name)
        if not slug:
            continue
        candidates.append('SSS_UPLOAD_SSS_ENTRADA_{}_DIR'.format(slug))
        candidates.append('SSS_UPLOAD_{}_DIR'.format(slug))
    for key in candidates:
        value = ctx.get(key)
        if value:
            return value
    return ''


_SSS_CTX = _load_sss_context()
SSS_LOG_DIR = _SSS_CTX.get('SSS_LOG_DIR')
SSS_WORK_DIR = _SSS_CTX.get('SSS_WORK_DIR')
SSS_OUTPUT_DIR = _SSS_CTX.get('SSS_OUTPUT_DIR')
SSS_UPLOAD_DIRS = _SSS_CTX.get('SSS_UPLOAD_DIRS')
SSS_UPLOAD_CODE_DIR = _resolve_upload_input_dir(_SSS_CTX, NOME_BASE_SCRIPT)
PADRAO_VALOR_RUN_CONEXAO_BD = (
    os.environ.get("SSS_ENVIRONMENT_CONNECTION")
    or os.environ.get("PADRAO_VALOR_RUN_CONEXAO_BD")
)
#=========================================================================================



STRING_CONEXAO_SUGERIDO: str = ''
CAMINHO_CONEXAO: str = os.path.join(
    os.path.sep, 'arquivos', 'CONNET_SH', 'DB_conn.txt')
if os.path.isfile(CAMINHO_CONEXAO):
    try:
        with open(CAMINHO_CONEXAO, 'r', encoding='utf-8') as arquivo_conexao:
            STRING_CONEXAO_SUGERIDO = arquivo_conexao.read().strip()
    except OSError as error:
        sys.stderr.write(
            'AVISO: não foi possível ler o arquivo de conexão: {}\n'.format(error))

EH_DEV = os.sep + 'DEV' + os.sep in DIRETORIO_PADRAO
IMPORTA_BIBLITECA_PADRAO = False
if os.path.isdir(DIRETORIO_RAIZ):
    sys.path.append(DIRETORIO_RAIZ)
    if os.path.isdir(os.path.join(DIRETORIO_RAIZ, 'lib')):
        sys.path.append(os.path.join(DIRETORIO_RAIZ, 'lib'))
        try:
            import configuracoes
            from comum import (log,
                               addParametro,
                               getParametro,
                               validarParametros)
            log.gerar_log_em_arquivo = True
            configuracoes.cnx_sql_charset = 'iso-8859-1'
            DIRETORIO_GERACAO_ARQUIVOS = configuracoes.dir_geracao_arquivos
            DIRETORIO_RELATORIO = DIRETORIO_GERACAO_ARQUIVOS
            DIR_ENTRADA = configuracoes.dir_entrada
            STRING_CONEXAO_SUGERIDO = configuracoes.string_conexao_sugerido
            DIRETORIO_LOG = configuracoes.dir_log
            IMPORTA_BIBLITECA_PADRAO = True
        except ModuleNotFoundError as error:
            print(f"ERRO ModuleNotFoundError >> {str(error)}")
        except ImportError as error:
            print(f"ERRO ImportError >> {str(error)}")
        except Exception as error:
            print(f"ERRO Exception >> {str(error)}")
if not IMPORTA_BIBLITECA_PADRAO:
    if not SSS_LOG_DIR or not SSS_WORK_DIR or not PADRAO_VALOR_RUN_CONEXAO_BD or not SSS_OUTPUT_DIR or not SSS_UPLOAD_CODE_DIR:
        msg_erro = (
            'ERRO: não foi possível determinar todos os parâmetros necessários.\n'
            'Valores atuais: SSS_LOG_DIR={}, SSS_WORK_DIR={}, '
            'PADRAO_VALOR_RUN_CONEXAO_BD={}, SSS_OUTPUT_DIR={}, '
            'SSS_UPLOAD_CODE_DIR={}\n'
        ).format(
            SSS_LOG_DIR, SSS_WORK_DIR, PADRAO_VALOR_RUN_CONEXAO_BD,
            SSS_OUTPUT_DIR, SSS_UPLOAD_CODE_DIR,
        )
        sys.stderr.write(msg_erro)
        print(msg_erro)
        exit(1)
    DIRETORIO_LOG = SSS_LOG_DIR
    DIRETORIO_GERACAO_ARQUIVOS = SSS_WORK_DIR
    DIRETORIO_RELATORIO = SSS_OUTPUT_DIR
    DIR_ENTRADA = SSS_UPLOAD_CODE_DIR
    STRING_CONEXAO_SUGERIDO = PADRAO_VALOR_RUN_CONEXAO_BD
    
_logger = logging.getLogger(NOME_BASE_SCRIPT)
_logger.setLevel(logging.INFO)
_logger.propagate = False
_formatador_log = logging.Formatter(
    '%(asctime)s [PID:%(process)d] %(levelname)s %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S')
_handler_console = logging.StreamHandler(sys.stdout)
_handler_console.setFormatter(_formatador_log)
_logger.addHandler(_handler_console)
_handler_arquivo = None


def _mascarar_credenciais(texto):
    """Oculta senhas em strings de conexão antes de registrar mensagens."""
    padrao = r'(?i)(?<![\w$#])("(?:[^"]|"")*"|[a-z0-9_.#$-]+)/("(?:[^"\r\n]|"")*"|[^@\s"]+)@'
    return re.sub(padrao, r'\1/****@', str(texto))


def _mascarar_valor_parametro(chave, valor):
    """Masca valores de parâmetros sensíveis e credenciais embutidas."""
    chave_normalizada = str(chave).strip().upper()
    if re.search(
            r'(PASS(?:WORD)?|SENHA|PWD|SECRET|TOKEN|API[_-]?KEY|PRIVATE[_-]?KEY)',
            chave_normalizada):
        return '******'
    return _mascarar_credenciais(valor)


def _configurar_arquivo_logger(caminho_log=None):
    """Configura o arquivo de log; um nome simples fica no diretório padrão."""
    if IMPORTA_BIBLITECA_PADRAO:
        return
    global _handler_arquivo
    if _handler_arquivo:
        _logger.removeHandler(_handler_arquivo)
        _handler_arquivo.close()

    if caminho_log and str(caminho_log).strip():
        caminho_log = str(caminho_log).strip()
        if not os.path.dirname(caminho_log):
            caminho_log = os.path.join(
                DIRETORIO_LOG, DATA_SISTEMA, HORA_SISTEMA, caminho_log)
    else:
        diretorio_log = os.path.join(
            DIRETORIO_LOG, DATA_SISTEMA, HORA_SISTEMA)
        nome_arquivo_log = '{}_{}_{}.log'.format(
            NOME_BASE_SCRIPT, DATA_SISTEMA, HORA_SISTEMA)
        caminho_log = os.path.join(diretorio_log, nome_arquivo_log)

    caminho_log = os.path.abspath(caminho_log)
    diretorio_log = os.path.dirname(caminho_log)
    os.makedirs(diretorio_log, exist_ok=True)
    _handler_arquivo = logging.FileHandler(caminho_log, encoding='utf-8')
    _handler_arquivo.setFormatter(_formatador_log)
    _logger.addHandler(_handler_arquivo)
    log.path_log = diretorio_log
    logger("Arquivo de log configurado: nome={}, local={}, caminho={}.".format(
        os.path.basename(caminho_log), diretorio_log, caminho_log))


def _nivel_logger(mensagem):
    """Infere o nível pelo prefixo para manter compatibilidade com logger(*args)."""
    mensagem_normalizada = str(mensagem).lstrip().upper()
    if mensagem_normalizada.startswith(('ERRO', 'FALHA')):
        return logging.ERROR
    if mensagem_normalizada.startswith(('AVISO', 'ATENÇÃO')):
        return logging.WARNING
    return logging.INFO


if not IMPORTA_BIBLITECA_PADRAO:
    def log(*args):
        """Registra mensagens usando o logger local quando a biblioteca falha."""
        if not args:
            return
        mensagem = ' '.join(str(argumento) for argumento in args)
        nivel = _nivel_logger(mensagem)
        if nivel >= logging.ERROR:
            mensagem_normalizada = mensagem.lstrip().upper()
            tipo_erro = 'FALHA' if mensagem_normalizada.startswith('FALHA') else 'ERRO'
            separador = '*' * 78
            mensagem = '\n{}\n*** {} DETECTADO ***\n{}\n{}\n'.format(
                separador, tipo_erro, mensagem, separador)
        mensagem_segura = _mascarar_credenciais(mensagem)
        try:
            _logger.log(nivel, mensagem_segura)
        except Exception:
            try:
                print('PRINT LOG:', mensagem_segura)
            except Exception as erro_impressao:
                print("Erro ao imprimir mensagem de log: {}".format(str(erro_impressao)))


def logger(*args):
    """Registra uma mensagem mascarada no console e no arquivo configurado."""
    if args:
        mensagem = ' '.join(str(argumento) for argumento in args)
        log(_mascarar_credenciais(mensagem))


class Configuracoes:
    """Agrupa argumentos, diretórios e estado mutável de uma execução."""

    def __init__(self,
                 *, # Força o uso de argumentos nomeados
                 argumentos=None,
                 diretorio_geracao_arquivos=DIRETORIO_GERACAO_ARQUIVOS,
                 dir_entrada=DIR_ENTRADA) -> None:
        ################################################################
        self.argumentos = argumentos
        self.arquivo_log = getattr(argumentos, 'arquivo_log', '')
        self.parametro_conexao_padrao = getattr(
            argumentos, 'conexao', STRING_CONEXAO_SUGERIDO)
        ################################################################      
        self.funcao_log = None
        self.cnx_sql_charset = 'iso-8859-1'
        self.unique_number_no_hyphen = str(uuid.uuid4()).replace("-", "")
        self.data_sistema: str = DATA_SISTEMA
        self.hora_sistema: str = HORA_SISTEMA
        self.data_hora_sistema: str = DATA_SISTEMA + '_' + HORA_SISTEMA
        self.data_hora_formatado: str = DATA_SISTEMA[:4] + '/' + DATA_SISTEMA[4:6] + '/' + DATA_SISTEMA[6:8] + ' ' + HORA_SISTEMA[:2] + ':' + HORA_SISTEMA[2:4] + ':' + HORA_SISTEMA[4:6]
        self.pid = os.getpid()
        self.identificacao_arquivo = self.data_sistema + self.hora_sistema + self.unique_number_no_hyphen
        self.num_cpus = os.cpu_count()
        self.erro_encontrado = False
        self.aviso_acionado = False
        self.quantidade_registro = 0
        self.json_retorno_consulta = None
        self.lista_compactar_arquivos_gerados = []
        self.quantidade_erro = 0
        self.conexao = None
        self.driver_oracle = None
        self.data_banco_dados = None        
        self.diretorio_outputs =  os.path.join(diretorio_geracao_arquivos, self.data_sistema , self.hora_sistema , self.unique_number_no_hyphen)
        self.diretorio_sqls = dir_entrada # os.path.join(dir_entrada, "sqls")
        self.diretorio_pys = dir_entrada # os.path.join(dir_entrada, "pys")
        self.diretorio_inputs = dir_entrada # os.path.join(dir_entrada, "inputs")
        self.diretorio_configs = dir_entrada # os.path.join(dir_entrada, "configs")
        self.lista_arquivos_entrada = []
        self.parametro_chave_valor = {}
        self._criar_diretorios()
        
    def _criar_diretorios(self):
        """Cria a árvore de entrada e saída necessária para esta execução."""
        os.makedirs(self.diretorio_outputs, exist_ok=True)
        os.makedirs(self.diretorio_sqls, exist_ok=True)
        os.makedirs(self.diretorio_inputs, exist_ok=True)
        os.makedirs(self.diretorio_configs, exist_ok=True)
        os.makedirs(self.diretorio_pys, exist_ok=True)

    def listar_arquivos_sqls(self, prefixo=None):
        """Lista scripts SQL que correspondem ao prefixo informado."""
        return [os.path.join(self.diretorio_sqls, f)
                for f in os.listdir(self.diretorio_sqls)
                if (os.path.isfile(os.path.join(self.diretorio_sqls, f))
                and str(f).strip().lower().endswith('.sql')
                and (prefixo is None or str(f).strip().lower().startswith(str(prefixo).strip().lower()))
                )
                ]
        
    def listar_arquivos_pys(self, prefixo=None):
        """Lista scripts Python que correspondem ao prefixo informado."""
        return [os.path.join(self.diretorio_pys, f)
                for f in os.listdir(self.diretorio_pys)
                if (os.path.isfile(os.path.join(self.diretorio_pys, f))
                and str(f).strip().lower().endswith('.py')
                and (prefixo is None or str(f).strip().lower().startswith(str(prefixo).strip().lower()))
                and str(f).strip().lower() != str(os.path.basename(__file__)).strip().lower()
                )
                ]
        
    def listar_arquivos_inputs(self,diretorio_inputs, prefixo=None, tipo="INPUT"):
        """Lista arquivos de parâmetros aceitos no diretório indicado."""
        return list(sorted([os.path.join(diretorio_inputs, f)
                for f in os.listdir(diretorio_inputs)
                if (os.path.isfile(os.path.join(diretorio_inputs, f)) 
                and  (str(f).strip().lower().endswith('.ini')
                      or str(f).strip().lower().endswith('.config')
                      or str(f).strip().lower().endswith('.conf')
                      )
                    and (prefixo is None or str(f).strip().lower().startswith(str(prefixo).strip().lower()))
                    and (tipo is None or str(os.path.splitext(f)[0]).strip().lower().endswith("__" + str(tipo).strip().lower()))
                )
                ]))
    

def _parsear_argumentos(argv: Optional[List[str]] = None):
    """Define e interpreta os argumentos da linha de comando."""
    def valida_sim_ou_nao(nome_parametro, valor_parametro):
        if str(valor_parametro).strip().upper() not in ['S', 'N']:
            log(f"ERRO: Parâmetro {nome_parametro} deve ser 'S' ou 'N'.")
            sys.exit(94)
    def valida_opcoes(nome_parametro, valor_parametro, opcoes_validas):
        if str(valor_parametro).strip().upper() not in opcoes_validas:
            log("ERRO: Parâmetro {} deve ser um destes valores: {}.".format(
                nome_parametro, ', '.join(opcoes_validas)))
            sys.exit(94)
    def valida_obrigatorio(nome_parametro, valor_parametro):
        if valor_parametro is None or str(valor_parametro).strip() == '':
            log(f"ERRO: Parâmetro {nome_parametro} é obrigatório.")
            sys.exit(94)
    
    if IMPORTA_BIBLITECA_PADRAO:
        argumentos = configuracoes
        addParametro('TIPO_EXECUCAO',
                    '-TIPO_EXECUCAO',
                    'Tipo de entrada a processar',
                    False,
                    'TERMINAL',
                    'TERMINAL')
        addParametro('ENTRADA_EXECUCAO',
                    '-ENTRADA_EXECUCAO',
                    'Nome do arquivo de entrada',
                    True,
                    'ENTRADA_EXECUCAO')
        addParametro('CONEXAO_EXECUCAO',
                    '-CONEXAO_EXECUCAO',
                    'Conexao padrao com o banco',
                    False,
                    STRING_CONEXAO_SUGERIDO,
                    STRING_CONEXAO_SUGERIDO)
        addParametro('CONECTAR_ORACLE_EXECUCAO',
                    '-CONECTAR_ORACLE_EXECUCAO',
                    'Abre conexão Oracle gerenciada para script Python: S ou N (padrão: N)',
                    False,
                    'N',
                    'N')
        addParametro('DELIMITADOR_EXECUCAO',
                    '-DELIMITADOR_EXECUCAO',
                    'Delimitador CSV de saída (padrão: ;)',
                    False,
                    ';',
                    ';')
        addParametro('ASPAS_CSV_EXECUCAO',
                    '-ASPAS_CSV_EXECUCAO',
                    'Aspas nos campos CSV (driver Python e SQL*Plus): S ou N (padrão: N)',
                    False,
                    'N',
                    'N')
        addParametro('QUEBRA_ARQUIVO_EXECUCAO',
                    '-QUEBRA_ARQUIVO_EXECUCAO',
                    'Máximo de linhas de dados por arquivo; 0 desativa a divisão',
                    False,
                    '0',
                    '0')
        addParametro('ZIPAR_ARQUIVOS_EXECUCAO',
                    '-ZIPAR_ARQUIVOS_EXECUCAO',
                    'Compacta os resultados gerados em ZIP: S ou N (padrão: S)',
                    False,
                    'S',
                    'S')
        addParametro('NOME_SAIDA_EXECUCAO',
                    '-NOME_SAIDA_EXECUCAO',
                    'Nome-base dos arquivos de resultado SQL/PLSQL',
                    False,
                    ' ',
                    ' ')
        addParametro('FERRAMENTA_SQL_EXECUCAO',
                    '-FERRAMENTA_SQL_EXECUCAO',
                    'Ferramenta para SQL/PLSQL: AUTO, PYTHON ou SQLPLUS (padrão: AUTO)',
                    False,
                    'AUTO',
                    'AUTO')
        addParametro('MODO_ORACLE_EXECUCAO',
                    '-MODO_ORACLE_EXECUCAO',
                    'Modo do driver oracledb: AUTO, THIN ou THICK (padrão: AUTO)',
                    False,
                    'AUTO',
                    'AUTO')
        addParametro('VALIDAR_PARAMETROS_EXECUCAO',
                    '-VALIDAR_PARAMETROS_EXECUCAO',
                    'Exige valores para todos os marcadores [:CHAVE]: S ou N (padrão: S)',
                    False,
                    'S',
                    'S')
        addParametro('PARAMETROS_EXECUCAO',
                    '-PARAMETROS_EXECUCAO',
                    'Parametros no formato CHAVE=VALOR',
                    False,
                    'CHAVE=VALOR',
                    ' ')
        addParametro('MAX_PARALELISMO_PARAMETROS_EXECUCAO',
                    '-MAX_PARALELISMO_PARAMETROS_EXECUCAO',
                    'Execução paralela de itens parametrizados do CONFIG/INPUT',
                    False,
                    '1',
                    '1')
        if not validarParametros():
            log("ERRO nos parametros de entrada! Favor validar ...")
            sys.exit(93)
        argumentos.tipo =  str(getParametro('TIPO_EXECUCAO')).strip().upper()
        if argumentos.tipo not in ['TERMINAL', 'INPUT', 'CONFIG']:
            log("ERRO: Tipo de execução inválido!")
            sys.exit(94)
        argumentos.max_paralelismo_parametros_execucao =  str(getParametro('MAX_PARALELISMO_PARAMETROS_EXECUCAO')).strip()
        valida_obrigatorio('MAX_PARALELISMO_PARAMETROS_EXECUCAO', argumentos.max_paralelismo_parametros_execucao)
        try:
            argumentos.max_paralelismo_parametros_execucao = int(argumentos.max_paralelismo_parametros_execucao)
        except ValueError:
            log("ERRO: Parâmetro MAX_PARALELISMO_PARAMETROS_EXECUCAO deve ser um inteiro maior ou igual a 1.")
            sys.exit(94)
        argumentos.entrada =  str(getParametro('ENTRADA_EXECUCAO')).strip().upper()
        valida_obrigatorio('ENTRADA_EXECUCAO', argumentos.entrada)
        argumentos.conexao =  str(getParametro('CONEXAO_EXECUCAO')).strip()
        # valida_obrigatorio('CONEXAO_EXECUCAO', argumentos.conexao)
        argumentos.conectar_oracle =  str(getParametro('CONECTAR_ORACLE_EXECUCAO')).strip().upper()
        valida_obrigatorio('CONECTAR_ORACLE_EXECUCAO', argumentos.conectar_oracle)
        argumentos.delimitador =  str(getParametro('DELIMITADOR_EXECUCAO')).strip()
        valida_obrigatorio('DELIMITADOR_EXECUCAO', argumentos.delimitador)
        argumentos.aspas_csv =  str(getParametro('ASPAS_CSV_EXECUCAO')).strip().upper()
        valida_obrigatorio('ASPAS_CSV_EXECUCAO', argumentos.aspas_csv)
        argumentos.quebra_arquivo =  str(getParametro('QUEBRA_ARQUIVO_EXECUCAO')).strip()
        valida_obrigatorio('QUEBRA_ARQUIVO_EXECUCAO', argumentos.quebra_arquivo)
        try:
            argumentos.quebra_arquivo = int(argumentos.quebra_arquivo)
        except ValueError:
            log("ERRO: Parâmetro QUEBRA_ARQUIVO_EXECUCAO deve ser um inteiro maior ou igual a zero.")
            sys.exit(94)
        argumentos.zipar_arquivos =  str(getParametro('ZIPAR_ARQUIVOS_EXECUCAO')).strip().upper()
        valida_obrigatorio('ZIPAR_ARQUIVOS_EXECUCAO', argumentos.zipar_arquivos)
        argumentos.nome_saida =  str(getParametro('NOME_SAIDA_EXECUCAO')).strip()
        # valida_obrigatorio('NOME_SAIDA_EXECUCAO', argumentos.nome_saida)
        argumentos.ferramenta_sql =  str(getParametro('FERRAMENTA_SQL_EXECUCAO')).strip().upper()
        valida_obrigatorio('FERRAMENTA_SQL_EXECUCAO', argumentos.ferramenta_sql)
        argumentos.modo_oracle =  str(getParametro('MODO_ORACLE_EXECUCAO')).strip().upper()
        valida_obrigatorio('MODO_ORACLE_EXECUCAO', argumentos.modo_oracle)
        argumentos.validar_parametros =  str(getParametro('VALIDAR_PARAMETROS_EXECUCAO')).strip().upper()
        valida_obrigatorio('VALIDAR_PARAMETROS_EXECUCAO', argumentos.validar_parametros)
        argumentos.parametros =  str(getParametro('PARAMETROS_EXECUCAO')).strip().split(' ')
        argumentos.parametros = [param for param in argumentos.parametros if str(param).strip()]
        valida_sim_ou_nao('CONECTAR_ORACLE_EXECUCAO', argumentos.conectar_oracle)
        valida_sim_ou_nao('ASPAS_CSV_EXECUCAO', argumentos.aspas_csv)
        valida_sim_ou_nao('ZIPAR_ARQUIVOS_EXECUCAO', argumentos.zipar_arquivos)
        valida_sim_ou_nao('VALIDAR_PARAMETROS_EXECUCAO', argumentos.validar_parametros)
        valida_opcoes('FERRAMENTA_SQL_EXECUCAO', argumentos.ferramenta_sql, ('AUTO', 'PYTHON', 'SQLPLUS'))
        valida_opcoes('MODO_ORACLE_EXECUCAO', argumentos.modo_oracle, ('AUTO', 'THIN', 'THICK'))
    else:    
        parser = argparse.ArgumentParser(description='Executor de scripts SQL/PLSQL/Python')
        parser.add_argument('-TIPO_EXECUCAO',
                            dest='tipo',
                            type=lambda valor: valor.strip().upper(),
                            choices=['TERMINAL', 'INPUT', 'CONFIG'],
                            default='TERMINAL', # Valor padrão caso não seja informado pelo usuário
                            help='Tipo de entrada a processar')
        parser.add_argument('-ENTRADA_EXECUCAO',
                            dest='entrada',
                            type=lambda valor: valor.strip().upper(),
                            required=True,
                            help='Nome ou prefixo do arquivo, terminado em .sql ou .py')
        parser.add_argument('-CONEXAO_EXECUCAO',
                            dest='conexao',
                            default=STRING_CONEXAO_SUGERIDO,
                            help='Conexao padrao com o banco')
        parser.add_argument('-CONECTAR_ORACLE_EXECUCAO',
                            dest='conectar_oracle',
                            type=lambda valor: valor.strip().upper(),
                            choices=['S', 'N'],
                            default='N',
                            help='Abre conexão Oracle gerenciada para script Python: S ou N (padrão: N)')
        parser.add_argument('-DELIMITADOR_EXECUCAO',
                            dest='delimitador',
                            type=lambda valor: valor.strip(),
                            default=';',
                            help='Delimitador padrao de execucao')
        parser.add_argument('-ASPAS_CSV_EXECUCAO',
                            dest='aspas_csv',
                            type=lambda valor: valor.strip().upper(),
                            choices=['S', 'N'],
                            default='N',
                            help='Aspas nos campos CSV (driver Python e SQL*Plus): S ou N (padrão: N)')
        parser.add_argument('-QUEBRA_ARQUIVO_EXECUCAO',
                            dest='quebra_arquivo',
                            type=int,
                            default=0,
                            help='Máximo de linhas de dados por arquivo; 0 desativa a divisão')
        parser.add_argument('-ZIPAR_ARQUIVOS_EXECUCAO',
                            dest='zipar_arquivos',
                            type=lambda valor: valor.strip().upper(),
                            choices=['S', 'N'],
                            default='S',
                            help='Compacta os resultados gerados em ZIP: S ou N (padrão: S)')
        parser.add_argument('-NOME_SAIDA_EXECUCAO',
                            dest='nome_saida',
                            type=lambda valor: valor.strip(),
                            default='',
                            help='Nome-base dos arquivos de resultado SQL/PLSQL')
        parser.add_argument('-FERRAMENTA_SQL_EXECUCAO',
                            dest='ferramenta_sql',
                            type=lambda valor: valor.strip().upper(),
                            choices=['AUTO', 'PYTHON', 'SQLPLUS'],
                            default='AUTO',
                            help='Ferramenta para SQL/PLSQL: AUTO, PYTHON ou SQLPLUS (padrão: AUTO)')
        parser.add_argument('-MODO_ORACLE_EXECUCAO',
                            dest='modo_oracle',
                            type=lambda valor: valor.strip().upper(),
                            choices=['AUTO', 'THIN', 'THICK'],
                            default='AUTO',
                            help='Modo do driver oracledb: AUTO, THIN ou THICK (padrão: AUTO)')
        parser.add_argument('-VALIDAR_PARAMETROS_EXECUCAO',
                            dest='validar_parametros',
                            type=lambda valor: valor.strip().upper(),
                            choices=['S', 'N'],
                            default='S',
                            help='Exige valores para todos os marcadores [:CHAVE]: S ou N (padrão: S)')
        parser.add_argument('-PARAMETROS_EXECUCAO',
                            dest='parametros',
                            nargs='*',
                            default=[],
                            help='Parametros no formato CHAVE=VALOR')
        parser.add_argument('-MAX_PARALELISMO_PARAMETROS_EXECUCAO',
                            dest='max_paralelismo_parametros_execucao',
                            type=int,
                            default=1,
                            help='Execução paralela de itens parametrizados do CONFIG/INPUT')
        parser.add_argument('--LOG--',
                            dest='arquivo_log',
                            nargs='?',
                            const='',
                            default='',
                            help=argparse.SUPPRESS)
        if EH_DEV:
            parser.add_argument('--USER_DB--',
                                dest='user_db',
                                type=lambda valor: valor.strip(),
                                help='Usuário do banco de dados para desenvolvimento')
        argumentos = parser.parse_args(argv)
    if argumentos.max_paralelismo_parametros_execucao < 1:
        log("ERRO: Parâmetro MAX_PARALELISMO_PARAMETROS_EXECUCAO deve ser um inteiro maior ou igual a 1.")
        sys.exit(94)
    elif argumentos.max_paralelismo_parametros_execucao > 1 and argumentos.tipo == 'TERMINAL':
        log("ERRO: Execução paralela só é aplicável a INPUT ou CONFIG.")
        sys.exit(94)
    return argumentos


def _conexao_sql_valida(parametros, caminho_script):
    """Exige conexão para SQL/PLSQL ou Python com conexão Oracle solicitada."""
    eh_script_python = os.path.splitext(caminho_script)[1].lower() == '.py'
    conectar_oracle = str(parametros.get(
        'TRCONECTAR_ORACLE', 'N')).strip().upper() == 'S'
    if conectar_oracle and not eh_script_python:
        logger("ERRO: TRCONECTAR_ORACLE só pode ser usado com scripts Python: {}.".format(
            caminho_script))
        return False
    if eh_script_python and not conectar_oracle:
        return True
    if str(parametros.get('TRCONEXAO', '')).strip():
        return True
    origem = 'script Python com conexão Oracle solicitada' if eh_script_python else 'script SQL/PLSQL'
    logger("ERRO: TRCONEXAO não foi informado para {}: {}.".format(
        origem, caminho_script))
    return False


def _nome_saida_valido(nome_saida, origem):
    """Impede que o nome-base de saída escape do diretório da execução."""
    nome_saida = str(nome_saida or '').strip()
    if nome_saida and (nome_saida in ('.', '..') or '/' in nome_saida
                       or '\\' in nome_saida or '"' in nome_saida
                       or any(ord(caractere) < 32 or 127 <= ord(caractere) <= 159
                              for caractere in nome_saida)):
        logger("ERRO: Nome de saída inválido em {}: informe apenas um nome de arquivo.".format(
            origem))
        return False
    return True


def _nome_base_saida(parametros):
    """Retorna o nome-base configurado ou usa o nome do script como padrão."""
    nome_saida = str(parametros.get('TRNOME_SAIDA', '') or '').strip()
    if nome_saida:
        return nome_saida
    return os.path.splitext(os.path.basename(parametros['TRSCRIPT']))[0]


def _aspas_csv_habilitadas(parametros):
    """Indica se os campos CSV devem ser delimitados por aspas duplas."""
    return str(parametros.get('TRASPAS_CSV', 'N')).strip().upper() == 'S'


def _opcoes_csv(delimitador, aspas_habilitadas):
    """Retorna opções consistentes para escrever CSV com ou sem aspas externas."""
    opcoes = {
        'delimiter': delimitador,
        'quoting': csv.QUOTE_ALL if aspas_habilitadas else csv.QUOTE_NONE,
    }
    if not aspas_habilitadas:
        opcoes['escapechar'] = '\\'
    return opcoes


def _registrar_espaco_disco(caminho, etapa, tamanho_entrada=0,
                            tamanho_temporario=0):
    try:
        uso = shutil.disk_usage(caminho)
    except OSError as erro:
        logger("AVISO: Não foi possível consultar espaço em disco em {} ({}).".format(
            caminho, type(erro).__name__))
        return None
    logger("Monitoramento de disco: etapa={}, caminho={}, livre={} bytes, "
        "entrada={} bytes, temporário={} bytes.".format(
            etapa, caminho, uso.free, tamanho_entrada, tamanho_temporario))
    return uso.free


def _log_parametros_item(parametros):
    """Registra parâmetros e conteúdo substituído, mascarando segredos conhecidos."""
    parametros_log = []
    for chave in sorted(parametros):
        if chave in ['TRCONTEUDO', 'TRMAX_PARALELISMO', 'TRLISTA']:
            continue
        valor_seguro = _mascarar_valor_parametro(chave, parametros[chave])
        parametros_log.append('{}={}'.format(chave, valor_seguro))
    logger("Parâmetros efetivos do item: {}".format(
        '; '.join(parametros_log) if parametros_log else '(nenhum)'))
    conteudo_log = str(parametros.get('TRCONTEUDO', ''))
    for chave, valor in parametros.items():
        if chave in ['TRCONTEUDO', 'TRMAX_PARALELISMO', 'TRLISTA']:
            continue
        valor_texto = str(valor).strip()
        if not valor_texto:
            continue
        valor_seguro = _mascarar_valor_parametro(chave, valor_texto)
        if valor_seguro != valor_texto:
            conteudo_log = conteudo_log.replace(valor_texto, valor_seguro)
    logger("Conteúdo do script após substituições (segredos conhecidos mascarados):\n{}".format(
        _mascarar_credenciais(conteudo_log)))


def _log_amostra_arquivo_saida(caminho):
    """Registra amostras em janelas limitadas no início e no fim do arquivo."""
    limite_linhas = 10
    limite_bytes = 1024 * 1024
    try:
        tamanho = os.path.getsize(caminho)
        with open(caminho, 'rb') as arquivo:
            if tamanho <= 2 * limite_bytes:
                dados_inicio = arquivo.read(tamanho)
                dados_finais = dados_inicio
                inicio_fim = 0
                inicio_fim_parcial = False
            else:
                dados_inicio = arquivo.read(limite_bytes)
                inicio_fim = tamanho - limite_bytes
                arquivo.seek(inicio_fim)
                dados_finais = arquivo.read(limite_bytes)
                arquivo.seek(inicio_fim - 1)
                inicio_fim_parcial = arquivo.read(1) != b'\n'
            partes_inicio = dados_inicio.split(b'\n', limite_linhas)
            if len(partes_inicio) > limite_linhas:
                linhas_iniciais = partes_inicio[:limite_linhas]
            else:
                if dados_inicio.endswith(b'\n'):
                    partes_inicio = partes_inicio[:-1]
                linhas_iniciais = partes_inicio
            inicio_limitado = (
                tamanho > len(dados_inicio) and len(linhas_iniciais) < limite_linhas)

        total_linhas = None
        if tamanho <= 2 * limite_bytes:
            total_linhas = dados_inicio.count(b'\n')
            if dados_inicio and not dados_inicio.endswith(b'\n'):
                total_linhas += 1

        linhas_finais = []
        fim = len(dados_finais)
        if dados_finais.endswith(b'\n'):
            fim -= 1
        while fim > 0 and len(linhas_finais) < limite_linhas:
            separador = dados_finais.rfind(b'\n', 0, fim)
            if separador < 0:
                linha = dados_finais[:fim]
                if inicio_fim_parcial:
                    linha = b'[linha parcial; inicio fora da amostra] ' + linha
                linhas_finais.append(linha.rstrip(b'\r'))
                break
            linhas_finais.append(dados_finais[separador + 1:fim].rstrip(b'\r'))
            fim = separador
        linhas_finais.reverse()
    except OSError as erro_leitura:
        logger("AVISO: Não foi possível ler amostra do arquivo de saída {} ({}).".format(
            caminho, type(erro_leitura).__name__))
        return

    def registrar_linha(numero, linha):
        linha = linha.decode('utf-8', errors='replace')
        if len(linha) > 1000:
            linha = linha[:1000] + ' ... [linha truncada]'
        logger("  linha {:04d}: {}".format(numero, linha))

    nome_arquivo = os.path.basename(caminho)
    if tamanho == 0:
        logger("Amostra do arquivo de saída {}: arquivo vazio.".format(nome_arquivo))
        return
    if total_linhas is not None and total_linhas <= limite_linhas:
        logger("Amostra do arquivo de saída {} ({} linha(s); início e fim coincidem):".format(
            nome_arquivo, total_linhas))
        for numero, linha in enumerate(linhas_iniciais, 1):
            registrar_linha(numero, linha)
        return

    logger("Amostra inicial do arquivo de saída {} (até 10 primeiras linhas):".format(
        nome_arquivo))
    for numero, linha in enumerate(linhas_iniciais, 1):
        registrar_linha(numero, linha)
    if inicio_limitado:
        logger("AVISO: amostra inicial limitada a {} MiB; linhas restantes não foram lidas.".format(
            limite_bytes // (1024 * 1024)))

    if total_linhas is None:
        linhas_finais_unicas = linhas_finais
        inicio_finais = 1
    else:
        inicio_finais = total_linhas - len(linhas_finais) + 1
        pular_sobrepostas = max(0, len(linhas_iniciais) - inicio_finais + 1)
        linhas_finais_unicas = linhas_finais[pular_sobrepostas:]
        inicio_finais += pular_sobrepostas
    if linhas_finais_unicas:
        logger("Amostra final do arquivo de saída {} (até 10 últimas linhas):".format(
            nome_arquivo))
        for numero, linha in enumerate(linhas_finais_unicas, inicio_finais):
            registrar_linha(numero, linha)
    if inicio_fim_parcial or (inicio_fim and len(linhas_finais) < limite_linhas):
        logger("AVISO: amostra final limitada à janela de até {} MiB.".format(
            limite_bytes // (1024 * 1024)))


def _log_arquivos_saida(arquivos_saida):
    """Registra metadados de todas as saídas e amostra no máximo cinco."""
    if not arquivos_saida:
        logger("Nenhum arquivo de saída foi gerado para este item.")
        return
    limite_amostras = 5
    quantidade_arquivos = len(arquivos_saida)
    if quantidade_arquivos > limite_amostras:
        indices_amostrados = set(range(3))
        indices_amostrados.update(range(quantidade_arquivos - 2, quantidade_arquivos))
    else:
        indices_amostrados = set(range(quantidade_arquivos))

    quantidade_amostras_omitidas = 0
    for indice, caminho in enumerate(arquivos_saida):
        caminho_absoluto = os.path.abspath(caminho)
        if os.path.isfile(caminho_absoluto):
            logger("Arquivo de saída gravado: nome={}, caminho={}, tamanho={} bytes.".format(
                os.path.basename(caminho_absoluto), caminho_absoluto,
                os.path.getsize(caminho_absoluto)))
            if indice in indices_amostrados:
                _log_amostra_arquivo_saida(caminho_absoluto)
            else:
                quantidade_amostras_omitidas += 1
        else:
            logger("AVISO: caminho de saída esperado não existe: {}.".format(
                caminho_absoluto))
    if quantidade_amostras_omitidas:
        logger("AVISO: Amostras omitidas para {} arquivo(s); limite por item: {} "
            "(três primeiros e dois últimos).".format(
                quantidade_amostras_omitidas, limite_amostras))


def _validar_marcadores_pendentes(conteudo, validar_parametros, origem):
    """Rejeita ou avisa sobre marcadores sem valor, conforme a opção do item."""
    marcadores = re.findall(r'\[:([^\]]+)\]', conteudo)
    if not marcadores:
        return True
    if str(validar_parametros).strip().upper() == 'S':
        logger("ERRO: Há parâmetros sem valor em {}: {}".format(
            origem, ', '.join(marcadores)))
        return False
    logger("AVISO: Validação de parâmetros pendentes desativada em {}; "
        "marcadores não substituídos: {}. A execução pode falhar no banco.".format(
            origem, ', '.join(marcadores)))
    return True


def _validar_entrada_terminal(configuracoes_dados, caminho_script):
    """Lê um script TERMINAL e aplica os marcadores recebidos pela CLI."""
    logger("Lendo script de entrada: {}.".format(os.path.abspath(caminho_script)))
    with open(caminho_script, 'r') as arquivo_script:
        conteudo = arquivo_script.read().strip()
    if not conteudo:
        logger("ERRO: Arquivo vazio encontrado! Favor verificar o arquivo: {}".format(
            caminho_script))
        return 93

    argumentos = configuracoes_dados.argumentos
    parametros_somente_terminal = {
        'TRLISTA' : [],
        'TRCONTEUDO': conteudo,
        'TRMAX_PARALELISMO': getattr(
            argumentos, 'max_paralelismo_parametros_execucao', 1),
        'TRSCRIPT': caminho_script,
        'TRCONEXAO': configuracoes_dados.parametro_conexao_padrao,
        'TRDL': argumentos.delimitador,
        'TRASPAS_CSV': argumentos.aspas_csv,
        'TRQUEBRA': argumentos.quebra_arquivo,
        'TRZIP': argumentos.zipar_arquivos,
        'TRNOME_SAIDA': argumentos.nome_saida,
        'TRFERRAMENTA_SQL': argumentos.ferramenta_sql,
        'TRMODO_ORACLE': argumentos.modo_oracle,
        'TRCONECTAR_ORACLE': getattr(argumentos, 'conectar_oracle', 'N'),
        'TRVALIDAR_PARAMETROS': argumentos.validar_parametros,
    }
    parametros_terminal = copy.deepcopy(parametros_somente_terminal)
    if not _nome_saida_valido(argumentos.nome_saida, 'linha de comando'):
        return 93
    quantidade_parametros_aplicados = 0
    for parametro_chave_valor in argumentos.parametros:
        if '=' not in parametro_chave_valor:
            logger("ERRO: Parametro de entrada invalido! Deve estar no formato CHAVE=VALOR. Valor recebido: {}".format(
                parametro_chave_valor))
            return 93
        parametro_chave, parametro_valor = parametro_chave_valor.split('=', 1)
        parametro_chave = str(parametro_chave).strip().upper()
        if not parametro_chave:
            logger("ERRO: A chave do parâmetro não pode estar vazia.")
            return 93
        logger("Parâmetro recebido via TERMINAL: {}={}".format(
            parametro_chave,
            _mascarar_valor_parametro(parametro_chave, parametro_valor)))
        if parametro_chave in parametros_terminal:
            logger("ERRO: Parâmetro reservado ou duplicado: {}".format(parametro_chave))
            return 93
        parametros_terminal[parametro_chave] = str(parametro_valor).strip()
        marcador_textual = '[:' + parametro_chave + ']'
        if marcador_textual not in parametros_terminal['TRCONTEUDO'].upper():
            logger("ERRO: Parametro de entrada nao encontrado no conteudo do arquivo! Chave: [{}]".format(
                parametro_chave))
            return 93
        marcador = re.compile(re.escape(marcador_textual), re.IGNORECASE)
        parametros_terminal['TRCONTEUDO'] = marcador.sub(
            lambda _match: str(parametro_valor).strip(),
            parametros_terminal['TRCONTEUDO'])
        quantidade_parametros_aplicados += 1
    for chave, valor in parametros_somente_terminal.items():
        if chave in ['TRCONTEUDO', 'TRMAX_PARALELISMO', 'TRLISTA']:
            continue
        marcador_textual = '[:' + chave + ']'
        if marcador_textual not in parametros_terminal['TRCONTEUDO'].upper():
            continue
        logger("Parâmetro somente terminal: {}={}".format(
            chave,
            _mascarar_valor_parametro(chave, valor)))
        if chave == 'TRCONEXAO':
            valor = _mascarar_credenciais(valor)
        marcador = re.compile(re.escape(marcador_textual), re.IGNORECASE)
        parametros_terminal['TRCONTEUDO'] = marcador.sub(
            lambda _match: str(valor).strip(),
            parametros_terminal['TRCONTEUDO'])
        quantidade_parametros_aplicados += 1
    if not _conexao_sql_valida(parametros_terminal, caminho_script):
        return 93
    configuracoes_dados.parametro_chave_valor = {'TERMINAL': parametros_terminal}
    logger("Script de entrada parametrizado: {}".format(caminho_script))
    logger("Parâmetros de substituição aplicados: {}".format(
        quantidade_parametros_aplicados))
    if not _validar_marcadores_pendentes(
            parametros_terminal['TRCONTEUDO'],
            parametros_terminal['TRVALIDAR_PARAMETROS'], caminho_script):
        return 93
    return 0


def _aplicar_padroes_parametros_arquivo(parametros, configuracoes_dados):
    """Preenche opções ausentes com os padrões da linha de comando."""
    padroes = {
        'TRLISTA': [],
        'TRMAX_PARALELISMO': getattr(
            configuracoes_dados.argumentos,
            'max_paralelismo_parametros_execucao', 1),
        'TRCONEXAO': configuracoes_dados.parametro_conexao_padrao,
        'TRDL': configuracoes_dados.argumentos.delimitador,
        'TRASPAS_CSV': configuracoes_dados.argumentos.aspas_csv,
        'TRQUEBRA': configuracoes_dados.argumentos.quebra_arquivo,
        'TRZIP': configuracoes_dados.argumentos.zipar_arquivos,
        'TRNOME_SAIDA': configuracoes_dados.argumentos.nome_saida,
        'TRFERRAMENTA_SQL': configuracoes_dados.argumentos.ferramenta_sql,
        'TRMODO_ORACLE': configuracoes_dados.argumentos.modo_oracle,
        'TRCONECTAR_ORACLE': getattr(
            configuracoes_dados.argumentos, 'conectar_oracle', 'N'),
        'TRVALIDAR_PARAMETROS': configuracoes_dados.argumentos.validar_parametros,
    }
    for chave, valor_padrao in padroes.items():
        parametros.setdefault(chave, valor_padrao) # Aplica valor padrão se não estiver presente no arquivo


def _normalizar_parametros_arquivo(parametros, origem):
    """Normaliza e valida opções de escolha e limite de linhas em INPUT/CONFIG."""
    parametros.setdefault('TRCONECTAR_ORACLE', 'N')
    escolhas_validas = {
        'TRFERRAMENTA_SQL': ('AUTO', 'PYTHON', 'SQLPLUS'),
        'TRMODO_ORACLE': ('AUTO', 'THIN', 'THICK'),
        'TRASPAS_CSV': ('S', 'N'),
        'TRZIP': ('S', 'N'),
        'TRCONECTAR_ORACLE': ('S', 'N'),
        'TRVALIDAR_PARAMETROS': ('S', 'N'),
    }
    for chave, valores_validos in escolhas_validas.items():
        valor = str(parametros[chave]).strip().upper()
        if valor not in valores_validos:
            logger("ERRO: {} deve ser um destes valores: {}. Arquivo: {}.".format(
                chave, ', '.join(valores_validos), origem))
            return False
        parametros[chave] = valor

    try:
        parametros['TRQUEBRA'] = int(parametros['TRQUEBRA'])
        if parametros['TRQUEBRA'] < 0:
            raise ValueError
    except (TypeError, ValueError):
        logger("ERRO: TRQUEBRA deve ser um inteiro maior ou igual a zero no arquivo {}.".format(
            origem))
        return False
    
    return True


def _validar_entradas_parametrizadas(configuracoes_dados):
    """Valida arquivos INPUT/CONFIG e prepara cada script associado."""
    configuracoes_dados.parametro_chave_valor = {}
    for arquivo in configuracoes_dados.lista_arquivos_entrada:
        logger("Arquivo: {}".format(arquivo))
        parametros_arquivo = {}
        configuracoes_dados.parametro_chave_valor[arquivo] = parametros_arquivo
        with open(arquivo, 'r') as arquivo_parametros:
            for numero_linha, linha in enumerate(arquivo_parametros, 1):
                if not linha.strip() or linha.lstrip().startswith(('#', ';')):
                    continue
                parametro_chave, separador, parametro_valor = linha.partition('=')
                parametro_chave = parametro_chave.strip().upper()
                if not separador or not parametro_chave:
                    logger("ERRO: Parâmetro inválido em {} (linha {}). Esperado CHAVE=VALOR.".format(
                        arquivo, numero_linha))
                    return 93
                if parametro_chave in parametros_arquivo:
                    logger("ERRO: Parâmetro duplicado {} no arquivo {} (linha {}).".format(
                        parametro_chave, arquivo, numero_linha))
                    return 93
                if parametro_chave in ['TRCONTEUDO', 'TRMAX_PARALELISMO', 'TRLISTA']:
                    logger("ERRO: Parâmetro reservado {} no arquivo {} (linha {}).".format(
                        parametro_chave, arquivo, numero_linha))
                    return 93
                logger("Parâmetro recebido no arquivo {} (linha {}): {}={}".format(
                    os.path.basename(arquivo), numero_linha, parametro_chave,
                    _mascarar_valor_parametro(parametro_chave, parametro_valor)))
                parametros_arquivo[parametro_chave] = parametro_valor.strip()

        quantidade_parametros_explicitos = len(parametros_arquivo)
        if quantidade_parametros_explicitos == 0:
            logger("ERRO: Nenhum parâmetro encontrado no arquivo: {}".format(arquivo))
            return 93
        _aplicar_padroes_parametros_arquivo(
            parametros_arquivo, configuracoes_dados)
        if not _nome_saida_valido(
                parametros_arquivo['TRNOME_SAIDA'], os.path.basename(arquivo)):
            return 93
        if not _normalizar_parametros_arquivo(parametros_arquivo, arquivo):
            return 93
        logger("Configuração carregada: {} parâmetro(s) explícito(s), {} efetivo(s) com padrões.".format(
            quantidade_parametros_explicitos, len(parametros_arquivo)))

        script_configurado = str(parametros_arquivo.get('TRSCRIPT', '')).strip()
        if not script_configurado:
            logger("ERRO: Parametro TRSCRIPT ausente ou vazio no arquivo: {}".format(arquivo))
            return 93
        if script_configurado.upper().endswith('.PY'):
            arquivos_script = configuracoes_dados.listar_arquivos_pys(script_configurado)
        else:
            arquivos_script = configuracoes_dados.listar_arquivos_sqls(script_configurado)
        if not arquivos_script:
            logger("ERRO: Nenhum arquivo encontrado para o TRSCRIPT: {}".format(script_configurado))
            return 93
        if len(arquivos_script) > 1:
            logger("ERRO: Mais de um arquivo encontrado para o TRSCRIPT: {}".format(script_configurado))
            return 93

        parametros_arquivo['TRSCRIPT'] = arquivos_script[0]
        if len(str(parametros_arquivo['TRDL'])) != 1:
            logger("ERRO: TRDL ({}) deve conter um único caractere no arquivo {}.".format(
                parametros_arquivo['TRDL'], arquivo))
            return 93
        if not _conexao_sql_valida(parametros_arquivo, parametros_arquivo['TRSCRIPT']):
            return 93
        logger("Script associado à configuração: {}".format(parametros_arquivo['TRSCRIPT']))

        with open(parametros_arquivo['TRSCRIPT'], 'r') as arquivo_script:
            conteudo = arquivo_script.read().strip()
        if not conteudo:
            logger("ERRO: Arquivo TRSCRIPT vazio: {}".format(parametros_arquivo['TRSCRIPT']))
            return 93
        parametros_arquivo['TRCONTEUDO'] = conteudo
        lista_parametros_reservados = [
                    'TRLISTA',
                    'TRSCRIPT',
                    'TRCONEXAO',
                    'TRCONTEUDO',
                    'TRMAX_PARALELISMO',
                    'TRDL',
                    'TRQUEBRA',
                    'TRZIP',
                    'TRNOME_SAIDA',
                    'TRFERRAMENTA_SQL',
                    'TRMODO_ORACLE',
                    'TRASPAS_CSV',
                    'TRCONECTAR_ORACLE',
                    'TRVALIDAR_PARAMETROS']
        quantidade_parametros_aplicados = 0
        for parametro_chave, parametro_valor in parametros_arquivo.items():
            if parametro_chave in lista_parametros_reservados:
                continue
            marcador_textual = '[:' + parametro_chave + ']'
            if marcador_textual not in conteudo.upper():
                logger("ERRO: Parâmetro {} não encontrado no script {}.".format(
                    parametro_chave, parametros_arquivo['TRSCRIPT']))
                return 93
            marcador = re.compile(re.escape(marcador_textual), re.IGNORECASE)
            conteudo = marcador.sub(lambda _match: str(parametro_valor).strip(), conteudo)
            parametros_arquivo['TRCONTEUDO'] = conteudo
            quantidade_parametros_aplicados += 1
        for chave in lista_parametros_reservados:
            if chave in ['TRCONTEUDO', 'TRMAX_PARALELISMO', 'TRLISTA']:
                continue
            if chave not in parametros_arquivo:
                continue
            marcador_textual = '[:' + chave + ']'
            if marcador_textual not in parametros_arquivo['TRCONTEUDO'].upper():
                continue
            valor = parametros_arquivo[chave]
            if chave == 'TRCONEXAO':
                valor = _mascarar_credenciais(valor) 
            marcador = re.compile(re.escape(marcador_textual), re.IGNORECASE)
            parametros_arquivo['TRCONTEUDO'] = marcador.sub(
                lambda _match: str(valor).strip(),
                parametros_arquivo['TRCONTEUDO'])
            conteudo = parametros_arquivo['TRCONTEUDO']
            quantidade_parametros_aplicados += 1
        logger("Script de entrada parametrizado: {} ({} parâmetros aplicados)".format(
            parametros_arquivo['TRSCRIPT'], quantidade_parametros_aplicados))
        if not _validar_marcadores_pendentes(
                conteudo, parametros_arquivo['TRVALIDAR_PARAMETROS'],
                parametros_arquivo['TRSCRIPT']):
            return 93
    return 0


def _validar_parametros_entrada(configuracoes_dados: Configuracoes) -> int:
    """Valida os argumentos, arquivos e parâmetros antes de iniciar execuções.

    Returns:
        int: 0 quando todos os itens estão válidos; 93 quando há erro de entrada.
    """
    numero_retorno: int = 0
    try:
        logger("*"*78)
        logger("Iniciando validação da entrada.")
        logger("Max paralelismo de parâmetros: {}".format(
            getattr(configuracoes_dados.argumentos,
                    'max_paralelismo_parametros_execucao', 1)))
        logger("Origem da execução: {}".format(configuracoes_dados.argumentos.tipo))
        logger("Entrada informada: {}".format(configuracoes_dados.argumentos.entrada))
        logger("Conexão padrão: {}".format(configuracoes_dados.argumentos.conexao))
        logger("Delimitador de execucao: {}".format(configuracoes_dados.argumentos.delimitador))
        logger("Aspas duplas nos campos CSV: {}.".format(
            configuracoes_dados.argumentos.aspas_csv))
        logger("Exigir substituição de marcadores: {}.".format(
            configuracoes_dados.argumentos.validar_parametros))
        logger("Linhas por arquivo de resultado: {}".format(
            configuracoes_dados.argumentos.quebra_arquivo))
        logger("Compactação dos resultados em ZIP: {}".format(
            configuracoes_dados.argumentos.zipar_arquivos))
        logger("Ferramenta SQL: {}; modo oracledb: {}.".format(
            configuracoes_dados.argumentos.ferramenta_sql,
            configuracoes_dados.argumentos.modo_oracle))
        logger("Nome-base de saída: {}.".format(
            configuracoes_dados.argumentos.nome_saida or '(nome do script)'))
        if configuracoes_dados.argumentos.parametros:
            logger("Quantidade de parâmetros recebidos no terminal: {}".format(len(configuracoes_dados.argumentos.parametros)))
        logger("*"*78)
        if (not configuracoes_dados.argumentos.entrada or not configuracoes_dados.argumentos.entrada.strip()):
            logger("ERRO: Parametros ENTRADA inválido! Favor verificar os parametros de entrada.")
            numero_retorno = 93
            return numero_retorno
        if (not configuracoes_dados.argumentos.tipo
            or not configuracoes_dados.argumentos.tipo.strip()
            or configuracoes_dados.argumentos.tipo not in ['TERMINAL', 'INPUT', 'CONFIG']):
            logger("ERRO: Parametro TIPO invalido! ['TERMINAL', 'INPUT', 'CONFIG'] Favor verificar os parametros de entrada.")
            numero_retorno = 93
            return numero_retorno
        if (not configuracoes_dados.argumentos.delimitador
            or not configuracoes_dados.argumentos.delimitador.strip()
            or len(configuracoes_dados.argumentos.delimitador.strip()) != 1):
            logger("ERRO: Parametro DELIMITADOR ausente ou invalido (diferente de 1 caractere)! Favor verificar os parametros de entrada.")
            numero_retorno = 93
            return numero_retorno
        if configuracoes_dados.argumentos.quebra_arquivo < 0:
            logger("ERRO: QUEBRA_ARQUIVO_EXECUCAO não pode ser negativo.")
            numero_retorno = 93
            return numero_retorno
        if configuracoes_dados.argumentos.tipo == 'INPUT':
            logger("Buscando definições INPUT em {}.".format(
                configuracoes_dados.diretorio_inputs))
            configuracoes_dados.lista_arquivos_entrada = configuracoes_dados.listar_arquivos_inputs(configuracoes_dados.diretorio_inputs,
                                                                        configuracoes_dados.argumentos.entrada)
        elif configuracoes_dados.argumentos.tipo == 'CONFIG':
            logger("Buscando definições CONFIG em {}.".format(
                configuracoes_dados.diretorio_configs))
            configuracoes_dados.lista_arquivos_entrada = configuracoes_dados.listar_arquivos_inputs(configuracoes_dados.diretorio_configs,
                                                                        configuracoes_dados.argumentos.entrada, tipo="CONFIG")
        elif configuracoes_dados.argumentos.tipo == 'TERMINAL' and configuracoes_dados.argumentos.entrada.strip().upper().endswith('.SQL'):
            logger("Buscando script SQL em {}.".format(
                configuracoes_dados.diretorio_sqls))
            configuracoes_dados.lista_arquivos_entrada = configuracoes_dados.listar_arquivos_sqls(configuracoes_dados.argumentos.entrada)
        elif configuracoes_dados.argumentos.tipo == 'TERMINAL' and configuracoes_dados.argumentos.entrada.strip().upper().endswith('.PY'):
            logger("Buscando script Python em {}.".format(
                configuracoes_dados.diretorio_pys))
            configuracoes_dados.lista_arquivos_entrada = configuracoes_dados.listar_arquivos_pys(configuracoes_dados.argumentos.entrada)
        else:
            logger("ERRO: Entrada TERMINAL deve ser o nome ou prefixo de um arquivo terminado em .SQL ou .PY.")
            numero_retorno = 93
            return numero_retorno
        logger("Arquivos de entrada localizados: {}".format(
            len(configuracoes_dados.lista_arquivos_entrada)))
        if not configuracoes_dados.lista_arquivos_entrada:
            logger("ERRO: Nenhum arquivo encontrado! Favor verificar os parametros de entrada.")
            numero_retorno = 93
            return numero_retorno
        if configuracoes_dados.argumentos.tipo == 'TERMINAL' and len(configuracoes_dados.lista_arquivos_entrada) != 1:
            logger("ERRO: Deve ser fornecido exatamente um arquivo!")
            numero_retorno = 93
            return numero_retorno
        if configuracoes_dados.argumentos.tipo != 'TERMINAL' and configuracoes_dados.argumentos.parametros:
            logger("ERRO: Entrada so e valida para o tipo TERMINAL!")
            numero_retorno = 93
            return numero_retorno        
        if configuracoes_dados.argumentos.tipo == 'TERMINAL':
            arquivo_dados = configuracoes_dados.lista_arquivos_entrada[0]
            logger("Arquivo encontrado: {}".format(arquivo_dados))
            return _validar_entrada_terminal(configuracoes_dados, arquivo_dados)
        return _validar_entradas_parametrizadas(configuracoes_dados)
    except Exception as descricao_erro_aux:
        logger("ERRO: Falha inesperada durante a validação: {}".format(descricao_erro_aux))
        logger("ERRO: Rastreamento da falha de validação:\n{}".format(traceback.format_exc()))
        numero_retorno = 93
    return numero_retorno


def _novo_caminho_saida(configuracoes_dados, nome_base, extensao):
    """Gera um caminho exclusivo para um artefato desta execução."""
    nome_arquivo = '{}_{}.{}'.format(nome_base, uuid.uuid4().hex, extensao)
    return os.path.join(configuracoes_dados.diretorio_outputs, nome_arquivo)


def _dividir_arquivo_resultado(caminho_arquivo, limite_linhas, delimitador=';',
                               csv_com_cabecalho=False,
                               csv_aspas=False,
                               csv_prefixo_vazio=False,
                               csv_com_escape=True):
    """Divide em fluxo; o cabeçalho CSV não conta e a memória não depende do limite."""
    limite_linhas = int(limite_linhas or 0)
    if limite_linhas <= 0 or not os.path.isfile(caminho_arquivo):
        return [caminho_arquivo]

    nome_base, extensao = os.path.splitext(caminho_arquivo)
    arquivos_criados = []
    arquivo_saida = None
    usar_csv = csv_com_cabecalho and (csv_aspas or csv_com_escape)
    limite_csv_anterior = csv.field_size_limit() if usar_csv else None

    try:
        if usar_csv:
            csv.field_size_limit(sys.maxsize)
        # Determine se a divisão é necessária sem materializar o primeiro lote.
        with open(caminho_arquivo, 'r', newline='', encoding='utf-8') as arquivo_entrada:
            if usar_csv:
                leitor = csv.reader(
                    arquivo_entrada, **_opcoes_csv(delimitador, csv_aspas))
            else:
                leitor = arquivo_entrada
            if csv_com_cabecalho:
                if csv_prefixo_vazio:
                    if usar_csv:
                        next((linha for linha in leitor if linha), None)
                    else:
                        next((linha for linha in leitor if linha.strip('\r\n')), None)
                else:
                    next(leitor, None)
            quantidade_verificada = sum(
                1 for _linha in islice(leitor, limite_linhas + 1))
        if quantidade_verificada <= limite_linhas:
            return [caminho_arquivo]

        numero_parte = 0
        linhas_na_parte = 0
        escritor = None
        with open(caminho_arquivo, 'r', newline='', encoding='utf-8') as arquivo_entrada:
            if usar_csv:
                leitor = csv.reader(
                    arquivo_entrada, **_opcoes_csv(delimitador, csv_aspas))
            else:
                leitor = arquivo_entrada
            if csv_com_cabecalho and csv_prefixo_vazio:
                if usar_csv:
                    cabecalho = next((linha for linha in leitor if linha), None)
                else:
                    cabecalho = next((linha for linha in leitor if linha.strip('\r\n')), None)
            else:
                cabecalho = next(leitor, None) if csv_com_cabecalho else None

            for linha in leitor:
                if arquivo_saida is None:
                    numero_parte += 1
                    caminho_parte = '{}_parte_{:03d}{}'.format(
                        nome_base, numero_parte, extensao)
                    arquivo_saida = open(
                        caminho_parte, 'w', newline='', encoding='utf-8')
                    arquivos_criados.append(caminho_parte)
                    if usar_csv:
                        escritor = csv.writer(
                            arquivo_saida,
                            **_opcoes_csv(delimitador, csv_aspas))
                        if cabecalho is not None:
                            escritor.writerow(cabecalho)
                    elif csv_com_cabecalho and cabecalho is not None:
                        arquivo_saida.write(cabecalho)

                if usar_csv:
                    escritor.writerow(linha)
                else:
                    arquivo_saida.write(linha)
                linhas_na_parte += 1
                if linhas_na_parte >= limite_linhas:
                    arquivo_saida.close()
                    arquivo_saida = None
                    escritor = None
                    linhas_na_parte = 0

        if arquivo_saida is not None:
            arquivo_saida.close()
            arquivo_saida = None

        os.remove(caminho_arquivo)
    except Exception:
        if arquivo_saida is not None:
            try:
                arquivo_saida.close()
            except OSError:
                pass
        for caminho_parte in arquivos_criados:
            try:
                os.remove(caminho_parte)
            except OSError:
                pass
        raise
    finally:
        if limite_csv_anterior is not None:
            csv.field_size_limit(limite_csv_anterior)

    logger("Resultado dividido em {} arquivo(s), com limite de {} linha(s) por parte: {}".format(
        len(arquivos_criados), limite_linhas, caminho_arquivo))
    return arquivos_criados


def _zipar_arquivos_gerados(configuracoes_dados, caminhos_arquivos, nome_origem,
                            preservar_extensao=False):
    """Cria um ZIP dos resultados registrados e remove as fontes após compactar."""
    arquivos_existentes = []
    for caminho in caminhos_arquivos:
        if os.path.isfile(caminho) and caminho not in arquivos_existentes:
            arquivos_existentes.append(caminho)
    if not arquivos_existentes:
        logger("AVISO: ZIP solicitado, mas não há arquivos gerados para compactar.")
        return None

    nome_origem_base = os.path.basename(str(nome_origem or '').strip())
    if preservar_extensao:
        nome_base = nome_origem_base or 'resultados'
    else:
        nome_base = os.path.splitext(nome_origem_base)[0] or 'resultados'
    caminho_zip = os.path.join(
        configuracoes_dados.diretorio_outputs,
        '{}_{}.zip'.format(nome_base, uuid.uuid4().hex))
    with zipfile.ZipFile(caminho_zip, 'w', compression=zipfile.ZIP_DEFLATED) as arquivo_zip:
        for caminho in arquivos_existentes:
            caminho_relativo = os.path.relpath(
                caminho, configuracoes_dados.diretorio_outputs)
            if caminho_relativo == os.pardir or caminho_relativo.startswith(os.pardir + os.path.sep):
                caminho_relativo = os.path.basename(caminho)
            arquivo_zip.write(caminho, arcname=caminho_relativo)
    for caminho in arquivos_existentes:
        logger("Arquivo removido: {}".format(caminho))
        os.remove(caminho)
    logger("Arquivo ZIP criado: {} ({} arquivo(s)); arquivos de origem removidos.".format(
        caminho_zip, len(arquivos_existentes)))
    return caminho_zip


def _mascarar_dados_arquivo(configuracoes_dados, caminho_arquivo):
    """Mascara credenciais reconhecidas em uma cópia do arquivo especificado."""
    if not os.path.isfile(caminho_arquivo):
        raise FileNotFoundError(
            "Arquivo não encontrado para mascaramento: {}".format(caminho_arquivo))
    caminho_mascarado = os.path.join(
        configuracoes_dados.diretorio_outputs,
        "mascarado_" + os.path.basename(caminho_arquivo))
    with open(caminho_arquivo, 'r', encoding='utf-8') as arquivo_origem, \
         open(caminho_mascarado, 'w', encoding='utf-8') as arquivo_destino:
        for linha in arquivo_origem:
            linha_mascarada = _mascarar_credenciais(linha)
            arquivo_destino.write(linha_mascarada)
    logger("Arquivo mascarado criado: {} -> {}".format(caminho_arquivo, caminho_mascarado))
    return caminho_mascarado


def _mover_arquivo_input_para_saida(configuracoes_dados, caminho_origem):
    """Arquiva a definição INPUT processada na pasta desta execução."""
    if not os.path.isfile(caminho_origem):
        raise FileNotFoundError(
            "Arquivo de entrada não encontrado para arquivamento: {}".format(caminho_origem))
    caminho_destino = os.path.join(
        configuracoes_dados.diretorio_outputs,
        os.path.basename(caminho_origem))
    caminho_movido = shutil.move(caminho_origem, caminho_destino)
    logger("Arquivo INPUT movido para saída: {} -> {}".format(caminho_origem, caminho_movido))
    if os.path.isfile(caminho_movido):
        caminho_mascarado = _mascarar_dados_arquivo(configuracoes_dados, caminho_movido)
        if caminho_mascarado and os.path.isfile(caminho_mascarado):
            logger("Arquivo original removido após mascaramento: {}".format(caminho_movido))
            if os.path.isfile(caminho_movido):
                os.remove(caminho_movido)
            caminho_movido = caminho_mascarado
    return caminho_movido


def _copiar_arquivo_config_para_saida(configuracoes_dados, caminho_origem):
    """Arquiva uma cópia da definição CONFIG sem alterar a origem."""
    if not os.path.isfile(caminho_origem):
        raise FileNotFoundError(
            "Arquivo CONFIG não encontrado para arquivamento: {}".format(caminho_origem))
    caminho_destino = os.path.join(
        configuracoes_dados.diretorio_outputs,
        os.path.basename(caminho_origem))
    caminho_copiado = shutil.copy2(caminho_origem, caminho_destino)
    logger("Arquivo CONFIG copiado para saída: {} -> {}".format(
        caminho_origem, caminho_copiado))
    if os.path.isfile(caminho_copiado):
        caminho_mascarado = _mascarar_dados_arquivo(configuracoes_dados, caminho_copiado)
        if caminho_mascarado and os.path.isfile(caminho_mascarado):
            logger("Arquivo original removido após mascaramento: {}".format(caminho_copiado))
            if os.path.isfile(caminho_copiado):
                os.remove(caminho_copiado)
            caminho_copiado = caminho_mascarado
    return caminho_copiado


def _fechar_conexao_script_python(configuracoes_dados, estado_conexao):
    """Fecha config.conexao e mantém referência para nova tentativa via atexit."""
    conexao = estado_conexao.get('conexao')
    if conexao is None:
        conexao = configuracoes_dados.conexao
        estado_conexao['conexao'] = conexao
    if conexao is None:
        return True

    if configuracoes_dados.conexao is conexao:
        configuracoes_dados.conexao = None
        configuracoes_dados.driver_oracle = None
    fechar = getattr(conexao, 'close', None)
    if not callable(fechar):
        logger("AVISO: config.conexao não oferece um método close().")
        estado_conexao['conexao'] = None
        return True
    try:
        fechar()
    except Exception as erro:
        logger("AVISO: Não foi possível fechar config.conexao ({}); "
            "haverá nova tentativa no encerramento do processo.".format(
                type(erro).__name__))
        return False

    logger("Conexão config.conexao fechada pelo executor.")
    estado_conexao['conexao'] = None
    return True


def _executar_script_python(configuracoes_dados, parametros):
    """Carrega uma cópia do script e chama sua função pública main(config)."""
    inicio_execucao = time.perf_counter()
    nome_base = os.path.splitext(os.path.basename(parametros['TRSCRIPT']))[0]
    caminho_copia = os.path.join(
        configuracoes_dados.diretorio_outputs,
        '{}_{}.py'.format(nome_base, uuid.uuid4().hex))
    with open(caminho_copia, 'w', encoding='utf-8') as arquivo_script:
        arquivo_script.write(parametros['TRCONTEUDO'])
    logger("Script Python preparado: origem={}, cópia={}".format(
        parametros['TRSCRIPT'], caminho_copia))
    logger("Diretório de trabalho disponibilizado ao script Python: {}.".format(
        os.path.abspath(configuracoes_dados.diretorio_outputs)))
    nome_modulo = 'sparta_job_{}'.format(uuid.uuid4().hex)
    spec = importlib.util.spec_from_file_location(nome_modulo, caminho_copia)
    if spec is None or spec.loader is None:
        raise ImportError("Não foi possível carregar o script Python: {}".format(parametros['TRSCRIPT']))
    modulo = importlib.util.module_from_spec(spec)
    diretorio_script = os.path.dirname(caminho_copia)
    adicionou_path = diretorio_script not in sys.path
    sys.modules[nome_modulo] = modulo
    if adicionou_path:
        sys.path.insert(0, diretorio_script)
    try:
        logger("Carregando módulo Python do script: {}.".format(caminho_copia))
        spec.loader.exec_module(modulo)
        logger("Módulo Python carregado; validando a função main(config).")
        funcao_main = getattr(modulo, 'main', None)
        if not callable(funcao_main):
            raise AttributeError("O script Python deve definir main.")
        logger("Iniciando main(config) do script Python: {}".format(
            os.path.basename(parametros['TRSCRIPT'])))
        estado_conexao = {}

        def fechar_conexao_ao_sair():
            return _fechar_conexao_script_python(
                configuracoes_dados, estado_conexao)

        atexit.register(fechar_conexao_ao_sair)
        try:
            if str(parametros.get('TRCONECTAR_ORACLE', 'N')).strip().upper() == 'S':
                driver_oracle, conexao_oracle = _conectar_driver_oracle(
                    str(parametros['TRCONEXAO']).strip(),
                    parametros.get('TRMODO_ORACLE', 'AUTO'))
                configuracoes_dados.driver_oracle = driver_oracle
                configuracoes_dados.conexao = conexao_oracle
                logger("Conexão Oracle disponibilizada em config.conexao; "
                    "driver={}.".format(driver_oracle.__name__))
            resultado = funcao_main(configuracoes_dados)
            logger("main(config) retornou valor do tipo {}.".format(
                type(resultado).__name__))
            if resultado is False or (resultado is not None and resultado is not True and (type(resultado) is not int or resultado != 0)):
                raise RuntimeError("main() retornou status de falha: {}".format(resultado))
            logger("Script Python concluído com sucesso: {} ({}s).".format(
                os.path.basename(parametros['TRSCRIPT']),
                round(time.perf_counter() - inicio_execucao, 2)))
            return True
        finally:
            conexao_fechada = fechar_conexao_ao_sair()
            if conexao_fechada and hasattr(atexit, 'unregister'):
                atexit.unregister(fechar_conexao_ao_sair)
    finally:
        sys.modules.pop(nome_modulo, None)
        if adicionou_path and diretorio_script in sys.path:
            sys.path.remove(diretorio_script)


def _remover_comentarios_sql_iniciais(conteudo):
    """Retorna o conteúdo após comentários e espaços iniciais."""
    restante = str(conteudo).lstrip()
    while restante.startswith('--') or restante.startswith('/*'):
        if restante.startswith('--'):
            fim_comentario = restante.find('\n')
            if fim_comentario < 0:
                return ''
            restante = restante[fim_comentario + 1:].lstrip()
        else:
            fim_comentario = restante.find('*/', 2)
            if fim_comentario < 0:
                return ''
            restante = restante[fim_comentario + 2:].lstrip()
    return restante


def _eh_bloco_plsql(conteudo):
    """Identifica blocos anônimos após ignorar comentários e espaços iniciais."""
    return re.match(r'^(DECLARE|BEGIN)\b',
                    _remover_comentarios_sql_iniciais(conteudo), re.IGNORECASE) is not None


def _normalizar_campo_oracle(valor):
    """Lê valores com interface de leitura, preservando o conteúdo textual."""
    if hasattr(valor, 'read'):
        valor = valor.read()
    return valor


def _tamanho_lote_oracle(descricao, driver):
    """Reduz o lote quando a consulta pode materializar valores LOB grandes."""
    for coluna in descricao:
        if len(coluna) > 1 and _tipo_lob_oracle(coluna[1], driver):
            return 1
    return 5000


def _tipo_lob_oracle(tipo_codigo, driver):
    """Classifica os tipos LOB conhecidos pelos drivers Oracle suportados."""
    nomes_tipos = (
        ('texto', ('DB_TYPE_CLOB', 'DB_TYPE_NCLOB', 'CLOB', 'NCLOB')),
        ('binario', ('DB_TYPE_BLOB', 'DB_TYPE_BFILE', 'BLOB', 'BFILE')))
    for categoria, nomes in nomes_tipos:
        for nome in nomes:
            tipo_driver = getattr(driver, nome, None)
            if tipo_driver is not None and tipo_codigo == tipo_driver:
                return categoria
    return None


_TAMANHO_BLOCO_LOB = 65536


def _iterar_lob_em_blocos(lob, inicio=0, fim=None, texto=False):
    if fim is None:
        fim = lob.size()
    deslocamento = inicio
    while deslocamento < fim:
        quantidade = min(_TAMANHO_BLOCO_LOB, fim - deslocamento)
        try:
            bloco = lob.read(deslocamento + 1, quantidade)
        except Exception as erro:
            codigo = getattr(erro.args[0], 'code', None) if erro.args else None
            if not texto or quantidade <= 1 or codigo != 22831:
                raise
            bloco = lob.read(deslocamento + 1, quantidade - 1)
        if not bloco:
            break
        yield deslocamento, bloco
        deslocamento += len(bloco.encode('utf-16-le')) // 2 if texto else len(bloco)


def _iterar_texto_lob(lob):
    for _inicio_bloco, bloco in _iterar_lob_em_blocos(lob, texto=True):
        yield bloco


def _repr_byte(valor, aspas):
    caractere = chr(valor)
    if caractere == aspas:
        return '\\' + caractere
    if valor == 92:
        return '\\\\'
    if valor == 9:
        return '\\t'
    if valor == 10:
        return '\\n'
    if valor == 13:
        return '\\r'
    if 32 <= valor < 127:
        return caractere
    return '\\x{:02x}'.format(valor)


def _iterar_repr_lob_binario(lob, monitor_spool=None):
    contem_aspas_simples = False
    contem_aspas_duplas = False
    tamanho_lob = lob.size()
    with tempfile.SpooledTemporaryFile(
            max_size=_TAMANHO_BLOCO_LOB, mode='w+b') as temporario:
        for _inicio_bloco, bloco in _iterar_lob_em_blocos(
                lob, fim=tamanho_lob):
            contem_aspas_simples = contem_aspas_simples or b"'" in bloco
            contem_aspas_duplas = contem_aspas_duplas or b'"' in bloco
            temporario.write(bloco)

        if tamanho_lob > _TAMANHO_BLOCO_LOB and monitor_spool is not None:
            monitor_spool['quantidade'] = (
                monitor_spool.get('quantidade', 0) + 1)
            monitor_spool['bytes_total'] = (
                monitor_spool.get('bytes_total', 0) + tamanho_lob)
            monitor_spool['maior_lob'] = max(
                monitor_spool.get('maior_lob', 0), tamanho_lob)

        aspas = '"' if contem_aspas_simples and not contem_aspas_duplas else "'"
        yield 'b' + aspas
        temporario.seek(0)
        while True:
            bloco = temporario.read(_TAMANHO_BLOCO_LOB)
            if not bloco:
                break
            yield ''.join(_repr_byte(valor, aspas) for valor in bytearray(bloco))
        yield aspas


def _escrever_texto_csv_em_blocos(arquivo_saida, blocos, delimitador,
                                  aspas_habilitadas):
    if aspas_habilitadas:
        arquivo_saida.write('"')
        for bloco in blocos:
            arquivo_saida.write(bloco.replace('"', '""'))
        arquivo_saida.write('"')
        return

    caracteres_escapar = set((delimitador, '"', '\\', '\r', '\n'))
    for bloco in blocos:
        trecho = []
        for caractere in bloco:
            if caractere in caracteres_escapar:
                trecho.append('\\')
            trecho.append(caractere)
        arquivo_saida.write(''.join(trecho))


def _escrever_linha_csv_com_lobs(arquivo_saida, linha, descricao, driver,
                                 delimitador, aspas_habilitadas,
                                 buffer_campo, escritor_campo,
                                 monitor_spool_lob=None):
    for indice, valor in enumerate(linha):
        if indice:
            arquivo_saida.write(delimitador)
        tipo_lob = (_tipo_lob_oracle(descricao[indice][1], driver)
                    if len(descricao[indice]) > 1 else None)
        if tipo_lob and hasattr(valor, 'size') and hasattr(valor, 'read'):
            blocos = (_iterar_texto_lob(valor)
                      if tipo_lob == 'texto'
                      else _iterar_repr_lob_binario(
                          valor, monitor_spool_lob))
            _escrever_texto_csv_em_blocos(
                arquivo_saida, blocos, delimitador, aspas_habilitadas)
        else:
            buffer_campo.seek(0)
            buffer_campo.truncate(0)
            escritor_campo.writerow([_normalizar_campo_oracle(valor)])
            arquivo_saida.write(buffer_campo.getvalue()[:-2])
    arquivo_saida.write('\r\n')


def _remover_rodape_plsql_sqlplus(caminho_arquivo):
    """Remove a mensagem padrão de conclusão e espaços finais do spool PL/SQL."""
    tamanho_arquivo = os.path.getsize(caminho_arquivo)
    if tamanho_arquivo == 0:
        return 0
    tamanho_bloco = 24576
    with open(caminho_arquivo, 'r+b') as arquivo:
        deslocamento = max(0, tamanho_arquivo - tamanho_bloco)
        arquivo.seek(deslocamento)
        bloco_final = arquivo.read()
        mensagem_final = b'PL/SQL procedure successfully completed.'
        posicao_mensagem = bloco_final.rfind(mensagem_final)
        if posicao_mensagem >= 0:
            inicio_linha = bloco_final.rfind(b'\n', 0, posicao_mensagem)
            bloco_final = bloco_final[:inicio_linha + 1 if inicio_linha >= 0 else 0]
        bloco_final = bloco_final.rstrip(b'\n\r \t')
        if bloco_final:
            bloco_final += b'\n'
        novo_tamanho = deslocamento + len(bloco_final)
        arquivo.seek(deslocamento)
        arquivo.write(bloco_final)
        arquivo.truncate(novo_tamanho)
    return max(0, tamanho_arquivo - novo_tamanho)


def _limpar_saida_sqlplus(caminho_arquivo, tipo_sql):
    """Limpa resíduos conhecidos do SQL*Plus conforme o formato da saída."""
    if tipo_sql != 'PLSQL' or not os.path.isfile(caminho_arquivo):
        return
    quantidade_removida = _remover_rodape_plsql_sqlplus(caminho_arquivo)
    if quantidade_removida:
        logger("Rodapé/espaços removidos do spool PL/SQL SQL*Plus: {} byte(s).".format(
            quantidade_removida))


def _ler_saida_sqlplus(stream, limite_cauda=65536, tamanho_bloco=8192):
    """Lê diagnósticos em blocos e retém cauda limitada e códigos Oracle."""
    padrao_erro = re.compile(br'(^|\s)((?:ORA-|SP2-|PLS-)\d+)', re.MULTILINE)
    codigos_erro = []
    partes_cauda = deque()
    tamanho_cauda = 0
    sobreposicao = b''

    while True:
        bloco = stream.read(tamanho_bloco)
        if not bloco:
            break
        trecho_verificacao = sobreposicao + bloco
        for correspondencia in padrao_erro.finditer(trecho_verificacao):
            codigo = correspondencia.group(2).decode('ascii', errors='replace')
            if codigo not in codigos_erro:
                codigos_erro.append(codigo)
        sobreposicao = trecho_verificacao[-64:]

        partes_cauda.append(bloco)
        tamanho_cauda += len(bloco)
        while tamanho_cauda > limite_cauda:
            excesso = tamanho_cauda - limite_cauda
            primeira_parte = partes_cauda[0]
            if len(primeira_parte) <= excesso:
                partes_cauda.popleft()
                tamanho_cauda -= len(primeira_parte)
            else:
                partes_cauda[0] = primeira_parte[excesso:]
                tamanho_cauda -= excesso

    cauda = b''.join(partes_cauda).decode('utf-8', errors='replace')
    return codigos_erro, cauda


def _executar_sqlplus(configuracoes_dados, parametros):
    """Executa SQL/PLSQL pelo SQL*Plus e registra a saída quando houver conteúdo."""
    inicio_execucao = time.perf_counter()
    conteudo_sql = parametros['TRCONTEUDO'].strip()
    tipo_sql = 'PLSQL' if _eh_bloco_plsql(conteudo_sql) else 'SQL'
    conexao = str(parametros['TRCONEXAO']).strip()
    delimitador = str(parametros['TRDL']).strip()
    aspas_csv = _aspas_csv_habilitadas(parametros)
    if '\n' in conexao or '\r' in conexao:
        logger('ERRO: A conexão SQL*Plus não pode conter quebras de linha.')
        return False
    if tipo_sql == 'SQL' and (len(delimitador) != 1 or delimitador == '"'
                              or not 33 <= ord(delimitador) <= 126):
        logger('ERRO: TRDL para SQL*Plus deve ser um caractere ASCII imprimível diferente de aspas duplas.')
        return False
    try:
        limite_long = int(os.environ.get('SPARTA_SQLPLUS_LONG', '16777216'))
        if not 1 <= limite_long <= 2000000000:
            raise ValueError()
    except ValueError:
        logger('ERRO: SPARTA_SQLPLUS_LONG deve ser um inteiro entre 1 e 2000000000 bytes.')
        return False
    nome_base = _nome_base_saida(parametros)
    identificador = uuid.uuid4().hex
    extensao_saida = 'txt' if tipo_sql == 'PLSQL' else 'csv'
    diretorio_outputs = os.path.abspath(configuracoes_dados.diretorio_outputs)
    caminho_saida = os.path.join(diretorio_outputs, '{}_{}.{}'.format(nome_base, identificador, extensao_saida))
    caminho_script = os.path.join(diretorio_outputs, '{}_{}.sql'.format(nome_base, identificador))
    if tipo_sql == 'PLSQL':
        # SQL*Plus precisa da barra isolada para executar um bloco anônimo.
        if not re.search(r'(?:^|\r?\n)[ \t]*/\s*$', conteudo_sql):
            conteudo_sql += '\n/'
        # Mantém o arquivo de comandos terminado por uma quebra de linha.
        if not conteudo_sql.endswith('\n'):
            conteudo_sql += '\n'
    elif not conteudo_sql.endswith(';'):
        conteudo_sql += ';'
    with open(caminho_script, 'w', encoding='utf-8') as arquivo_script:
        arquivo_script.write(conteudo_sql + '\n')
    if tipo_sql == 'PLSQL':
        comandos = [
            'WHENEVER OSERROR EXIT FAILURE ROLLBACK',
            'WHENEVER SQLERROR EXIT FAILURE ROLLBACK',
            'SET LINESIZE 32767',
            'SET TRIMSPOOL ON',
            'SET FEEDBACK OFF',
            'SET VERIFY OFF',
            'SET ECHO OFF',
            'SET PAGESIZE 0',
            "SET TRIMOUT ON",  # remove espaços em branco à direita na saída do terminal
        ]    
        comandos.extend(['SET SERVEROUTPUT ON SIZE UNLIMITED',
                         'SET HEADING OFF',
                         'SET MARKUP CSV OFF'])
    else:
        comandos = [
        'WHENEVER OSERROR EXIT FAILURE ROLLBACK',
        'WHENEVER SQLERROR EXIT FAILURE ROLLBACK',
        'SET LINESIZE 32767',
        'SET TRIMSPOOL ON', 
        'SET FEEDBACK OFF',
        'SET VERIFY OFF',
        'SET ECHO OFF',
        'SET PAGESIZE 0',
        'SET ARRAYSIZE 5000',
        'SET TERMOUT OFF',
        'SET LONG {}'.format(limite_long),
        'SET LONGCHUNKSIZE 65536',
        ]
        modo_aspas = 'ON' if aspas_csv else 'OFF'
        comandos.extend([
            'SET HEADING ON',
            'SET MARKUP CSV ON DELIMITER "{}" QUOTE {}'.format(
                delimitador, modo_aspas),
        ])
    comandos.extend([
        'SPOOL "{}"'.format(caminho_saida),
        '@"{}"'.format(caminho_script),
        'SPOOL OFF', 'EXIT SUCCESS',
    ])
    logger("Iniciando SQL*Plus: script={}, tipo={}, saída={}".format(
        parametros['TRSCRIPT'], tipo_sql, caminho_saida))
    if tipo_sql == 'SQL':
        logger("SQL*Plus SET LONG: limite={} bytes; valores maiores podem ser truncados.".format(limite_long))
    logger("Comandos a serem executados:\n{}".format('\n'.join(comandos)))
    with tempfile.NamedTemporaryFile(dir=diretorio_outputs,
                                     prefix='.sqlplus_', delete=False) as diagnostico:
        caminho_diagnostico = diagnostico.name
    caminho_conexao = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                         dir=diretorio_outputs,
                                         prefix='.sqlplus_conexao_', delete=False) as arquivo_conexao:
            caminho_conexao = arquivo_conexao.name
            arquivo_conexao.write('CONNECT {}\n'.format(conexao))
        comandos[2:2] = ['SET DEFINE OFF', '@"{}"'.format(caminho_conexao),
                 'SET DEFINE ON']
        comando_shell = (
            'cd {} && NLS_LANG=AMERICAN_AMERICA.AL32UTF8 sqlplus -S -L /nolog '
            '> {} 2>&1 << \'EOF\'\n{}\nEOF\n'.format(
                shlex.quote(diretorio_outputs),
                shlex.quote(caminho_diagnostico),
                '\n'.join(comandos)))
        retorno = os.system(comando_shell)
        codigo_retorno = retorno >> 8 if retorno > 255 else retorno
        with open(caminho_diagnostico, 'rb') as diagnostico:
            codigos_erro, saida = _ler_saida_sqlplus(diagnostico)
    finally:
        if caminho_conexao:
            os.remove(caminho_conexao)
        os.remove(caminho_diagnostico)

    logger("SQL*Plus encerrou: código={}, duração={}s.".format(
        codigo_retorno, round(time.perf_counter() - inicio_execucao, 2)))
    if codigo_retorno != 0 or codigos_erro:
        detalhe_saida = saida.strip()
        if os.path.isfile(caminho_saida):
            with open(caminho_saida, 'rb') as spool:
                spool.seek(max(0, os.path.getsize(caminho_saida) - 65536))
                codigos_spool, cauda_spool = _ler_saida_sqlplus(spool)
            for codigo in codigos_spool:
                if codigo not in codigos_erro:
                    codigos_erro.append(codigo)
            linhas_erro = [linha.strip() for linha in cauda_spool.splitlines()
                           if re.match(r'^\s*(?:ORA-|SP2-|PLS-)\d+', linha)]
            if linhas_erro:
                detalhe_saida = '\n'.join([detalhe_saida] + linhas_erro).strip()
        if codigos_erro:
            detalhe_saida = '{}\n{}'.format(
                ', '.join(codigos_erro), detalhe_saida).strip()
        logger("ERRO: SQL*Plus falhou (código {}): {}".format(
            codigo_retorno, _mascarar_credenciais(detalhe_saida)))
        return False
    if not os.path.isfile(caminho_saida):
        logger("ERRO: SQL*Plus terminou sem gerar o spool esperado: {}".format(caminho_saida))
        return False
    if os.path.getsize(caminho_saida) == 0:
        inicio_sql = _remover_comentarios_sql_iniciais(conteudo_sql)
        eh_dml = re.match(r'^(INSERT|UPDATE|DELETE|MERGE|TRUNCATE|CREATE|DROP|ALTER)\b', inicio_sql, re.IGNORECASE)
        if tipo_sql == 'PLSQL' or eh_dml:
            logger("SQL*Plus concluiu sem conteúdo de saída: {}".format(caminho_saida))
            return True
        if not re.match(r'^(SELECT|WITH)\b', inicio_sql, re.IGNORECASE):
            logger("ERRO: SQL*Plus gerou spool vazio para o comando: {}".format(caminho_saida))
            return False
        logger("AVISO: Consulta SQL*Plus sem registros; CSV vazio e sem cabeçalho: {}".format(caminho_saida))
    elif os.path.getsize(caminho_saida) > 0:
        logger("Removendo linhas em branco do spool via awk...")
        diretorio_saida = os.path.dirname(caminho_saida)
        caminho_tmp = os.path.join(diretorio_saida, f".awk_{os.path.basename(caminho_saida)}")    
        # LC_ALL=C desativa parsing multibyte, garantindo velocidade máxima de I/O
        comando_awk = (
            f"LC_ALL=C awk '/[^ \\t\\r]/' {shlex.quote(caminho_saida)} > {shlex.quote(caminho_tmp)} && "
            f"mv {shlex.quote(caminho_tmp)} {shlex.quote(caminho_saida)}"
        )
        retorno = os.system(comando_awk)
        codigo_retorno = retorno >> 8 if retorno > 255 else retorno
        if codigo_retorno != 0:
            logger(f"AVISO: awk retornou código de falha ({codigo_retorno}) ao limpar {caminho_saida}")
            if os.path.exists(caminho_tmp):
                os.remove(caminho_tmp)
        elif tipo_sql == 'PLSQL' and os.path.getsize(caminho_saida) == 0:
            logger("SQL*Plus concluiu sem conteúdo de saída: {}".format(caminho_saida))
            return True
    arquivos_saida = [caminho_saida]
    if int(parametros.get('TRQUEBRA', 0) or 0) > 0:
        arquivos_saida = _dividir_arquivo_resultado(
            caminho_saida,
            parametros['TRQUEBRA'],
            delimitador,
            csv_com_cabecalho=(tipo_sql == 'SQL'),
            csv_aspas=(aspas_csv if tipo_sql == 'SQL' else False),
            csv_prefixo_vazio=(tipo_sql == 'SQL'),
            csv_com_escape=False)
    if not parametros.get('TRLISTA', False):
        parametros['TRLISTA'] = []
    parametros['TRLISTA'].extend(arquivos_saida)
    configuracoes_dados.lista_compactar_arquivos_gerados.extend(arquivos_saida)
    _log_arquivos_saida(arquivos_saida)
    logger("SQL*Plus concluiu com sucesso em {}s; {} arquivo(s) de saída.".format(
        round(time.perf_counter() - inicio_execucao, 2), len(arquivos_saida)))
    return True


def _conectar_driver_oracle(conexao, modo_oracle='AUTO'):
    """Abre conexão Oracle no modo solicitado, tentando Thin antes de Thick em AUTO."""
    correspondencia = re.match(r'^([^/]+)/([^@]+)@(.+)$', conexao)
    if not correspondencia:
        raise ValueError("Formato de conexão inválido para driver Python.")
    usuario, senha, dsn = correspondencia.groups()
    modo_oracle = str(modo_oracle or 'AUTO').strip().upper()
    if modo_oracle not in ['AUTO', 'THIN', 'THICK']:
        raise ValueError("Modo Oracle inválido: {}.".format(modo_oracle))
    ultimo_erro = None
    driver_oracledb = None
    try:
        driver_oracledb = __import__('oracledb')
    except ImportError as error:
        ultimo_erro = error
        logger("AVISO: driver Oracle oracledb não está instalado.")

    if driver_oracledb is not None:
        modo_atual = 'THIN' if driver_oracledb.is_thin_mode() else 'THICK'
        modos_tentar = ['THIN', 'THICK'] if modo_oracle == 'AUTO' else [modo_oracle]
        for modo in modos_tentar:
            if modo == 'THIN' and modo_atual != 'THIN':
                ultimo_erro = RuntimeError(
                    "oracledb já foi inicializado em modo Thick e não pode voltar a Thin.")
                logger("AVISO: modo Thin indisponível; oracledb já está em modo Thick.")
                continue
            if modo == 'THICK' and modo_atual == 'THIN':
                try:
                    driver_oracledb.init_oracle_client()
                    modo_atual = 'THICK'
                except Exception as error:
                    ultimo_erro = error
                    logger("AVISO: não foi possível inicializar oracledb Thick ({}).".format(
                        type(error).__name__))
                    continue
            logger("Tentando conexão Oracle com oracledb {}.".format(modo.title()))
            try:
                conexao_db = driver_oracledb.connect(
                    user=usuario, password=senha, dsn=dsn)
                logger("Conexão Oracle aberta com oracledb {}.".format(modo.title()))
                return driver_oracledb, conexao_db
            except Exception as error:
                ultimo_erro = error
                logger("AVISO: conexão oracledb {} falhou ({}).".format(
                    modo.title(), type(error).__name__))

    if modo_oracle != 'THIN':
        logger("Verificando disponibilidade do driver Oracle cx_Oracle (modo Thick).")
        try:
            driver_cx_oracle = __import__('cx_Oracle')
        except ImportError as error:
            ultimo_erro = error
            logger("AVISO: driver Oracle cx_Oracle não está instalado.")
        else:
            try:
                conexao_db = driver_cx_oracle.connect(
                    user=usuario, password=senha, dsn=dsn)
                logger("Conexão Oracle aberta pelo driver cx_Oracle.")
                return driver_cx_oracle, conexao_db
            except Exception as error:
                ultimo_erro = error
                logger("AVISO: conexão pelo driver cx_Oracle falhou ({}).".format(
                    type(error).__name__))
    raise RuntimeError("Não foi possível abrir conexão Oracle: {}".format(
        _mascarar_credenciais(ultimo_erro)))


def _executar_sql_driver(configuracoes_dados, parametros):
    """Executa SQL/PLSQL com driver Oracle Python, por seleção ou fallback."""
    inicio_execucao = time.perf_counter()
    conteudo = parametros['TRCONTEUDO'].strip()
    tipo_sql = 'PLSQL' if _eh_bloco_plsql(conteudo) else 'SQL'
    caminho_copia_script = _novo_caminho_saida(
        configuracoes_dados, _nome_base_saida(parametros), 'sql')
    with open(caminho_copia_script, 'w', encoding='utf-8') as arquivo_script:
        arquivo_script.write(conteudo + '\n')
    logger("Cópia do SQL/PLSQL substituído arquivada: {}.".format(
        caminho_copia_script))
    conexao = str(parametros['TRCONEXAO']).strip()
    delimitador = str(parametros['TRDL']).strip()
    driver, conexao_db = _conectar_driver_oracle(
        conexao, parametros.get('TRMODO_ORACLE', 'AUTO'))
    logger("Iniciando execução pelo driver {}: script={}, tipo={}.".format(
        driver.__name__, parametros['TRSCRIPT'], tipo_sql))
    cursor = None
    caminho_saida = None
    try:
        cursor = conexao_db.cursor()
        cursor.arraysize = 5000
        delimitador_final = r';\s*$' if tipo_sql == 'SQL' else r'(?:^|\r?\n)[ \t]*/\s*$'
        conteudo_execucao = re.sub(delimitador_final, '', conteudo).rstrip()
        if tipo_sql == 'PLSQL':
            logger("Habilitando DBMS_OUTPUT e executando bloco PL/SQL.")
            tipo_linhas = conexao_db.gettype('SYS.DBMSOUTPUT_LINESARRAY')
            lines_var = cursor.var(tipo_linhas)
            num_lines_var = cursor.var(int)
            cursor.callproc('dbms_output.enable', [None])
            cursor.execute(conteudo_execucao)
            logger("Bloco PL/SQL executado; confirmando transação.")
            conexao_db.commit()
            quantidade_linhas_dbms = 0
            arquivo_saida = None
            try:
                while True:
                    lines_var.setvalue(0, tipo_linhas.newobject())
                    num_lines_var.setvalue(0, 1000)
                    cursor.callproc(
                        'dbms_output.get_lines', [lines_var, num_lines_var])
                    quantidade_lote = num_lines_var.getvalue()
                    if not quantidade_lote:
                        break
                    if arquivo_saida is None:
                        caminho_saida = _novo_caminho_saida(
                            configuracoes_dados, _nome_base_saida(parametros), 'txt')
                        arquivo_saida = open(
                            caminho_saida, 'w', encoding='utf-8')
                    for linha in lines_var.getvalue().aslist()[:quantidade_lote]:
                        arquivo_saida.write(linha or '')
                        arquivo_saida.write('\n')
                    quantidade_linhas_dbms += quantidade_lote
                    if quantidade_lote < 1000:
                        break
            finally:
                if arquivo_saida is not None:
                    arquivo_saida.close()
            logger("Leitura de DBMS_OUTPUT concluída: {} linha(s).".format(
                quantidade_linhas_dbms))
        else:
            logger("Executando consulta/comando SQL pelo driver {}.".format(
                driver.__name__))
            cursor.execute(conteudo_execucao)
            if cursor.description:
                tamanho_lote = _tamanho_lote_oracle(cursor.description, driver)
                cursor.arraysize = tamanho_lote
                tem_coluna_lob = any(
                    len(coluna) > 1 and _tipo_lob_oracle(coluna[1], driver)
                    for coluna in cursor.description)
                tem_coluna_blob = any(
                    len(coluna) > 1
                    and _tipo_lob_oracle(coluna[1], driver) == 'binario'
                    for coluna in cursor.description)
                if tamanho_lote == 1:
                    logger("Coluna LOB detectada; lote de leitura reduzido para 1 linha.")
                monitor_spool_lob = {}
                if tem_coluna_blob:
                    monitor_spool_lob['livre_inicial'] = (
                        _registrar_espaco_disco(
                            tempfile.gettempdir(),
                            'antes dos spools BLOB'))
                caminho_saida = _novo_caminho_saida(
                    configuracoes_dados, _nome_base_saida(parametros), 'csv')
                limite_csv_anterior = csv.field_size_limit()
                try:
                    csv.field_size_limit(sys.maxsize)
                    with open(caminho_saida, 'w', newline='', encoding='utf-8') as arquivo_saida:
                        opcoes_csv = _opcoes_csv(
                            delimitador, _aspas_csv_habilitadas(parametros))
                        escritor = csv.writer(
                            arquivo_saida, **opcoes_csv)
                        if tem_coluna_lob:
                            buffer_campo = io.StringIO()
                            escritor_campo = csv.writer(buffer_campo, **opcoes_csv)
                        escritor.writerow([coluna[0] for coluna in cursor.description])
                        quantidade_linhas = 0
                        while True:
                            lote = cursor.fetchmany(tamanho_lote)
                            if not lote:
                                break
                            quantidade_linhas += len(lote)
                            for linha in lote:
                                if tem_coluna_lob:
                                    _escrever_linha_csv_com_lobs(
                                        arquivo_saida, linha, cursor.description,
                                        driver, delimitador,
                                        _aspas_csv_habilitadas(parametros),
                                        buffer_campo, escritor_campo,
                                        monitor_spool_lob)
                                else:
                                    escritor.writerow([
                                        _normalizar_campo_oracle(valor)
                                        for valor in linha])
                finally:
                    csv.field_size_limit(limite_csv_anterior)
                if monitor_spool_lob.get('quantidade'):
                    logger("Monitoramento de spool BLOB: locators={}, bytes={}, "
                        "maior={} bytes, diretório={}, livre no início={} bytes.".format(
                            monitor_spool_lob['quantidade'],
                            monitor_spool_lob['bytes_total'],
                            monitor_spool_lob['maior_lob'],
                            tempfile.gettempdir(),
                            monitor_spool_lob['livre_inicial']))
                logger("Consulta SQL concluída: {} linha(s) exportada(s).".format(
                    quantidade_linhas))
            else:
                quantidade_afetada = cursor.rowcount
                conexao_db.commit()
                logger("Comando SQL concluído e confirmado; registros afetados: {}.".format(
                    quantidade_afetada))
        if not parametros.get('TRLISTA', False):
            parametros['TRLISTA'] = []
        if caminho_saida:
            arquivos_saida = _dividir_arquivo_resultado(
                caminho_saida,
                parametros.get('TRQUEBRA', 0),
                delimitador,
                csv_com_cabecalho=(tipo_sql == 'SQL'),
                csv_aspas=(_aspas_csv_habilitadas(parametros) if tipo_sql == 'SQL' else False))
            configuracoes_dados.lista_compactar_arquivos_gerados.extend(arquivos_saida)
            _log_arquivos_saida(arquivos_saida)
            logger("Resultado Oracle gravado em {} arquivo(s).".format(len(arquivos_saida)))
            parametros['TRLISTA'].extend(arquivos_saida)
        else:
            logger("Execução sem arquivo de saída: não houve linhas SQL nem mensagens DBMS_OUTPUT.")
        logger("Execução via {} concluída com sucesso em {}s: {}".format(
            driver.__name__, round(time.perf_counter() - inicio_execucao, 2),
            os.path.basename(parametros['TRSCRIPT'])))
        return True
    finally:
        if cursor is not None:
            cursor.close()
        conexao_db.close()


def _executar_item_validado(configuracoes_dados, parametros):
    """Seleciona o executor Python, SQL*Plus ou driver Oracle disponível."""
    if os.path.splitext(parametros['TRSCRIPT'])[1].lower() == '.py':
        logger("Backend selecionado: execução Python.")
        return _executar_script_python(configuracoes_dados, parametros)
    ferramenta_sql = str(parametros.get('TRFERRAMENTA_SQL', 'AUTO')).strip().upper()
    if ferramenta_sql == 'PYTHON':
        logger("Backend selecionado: driver Oracle Python solicitado.")
        return _executar_sql_driver(configuracoes_dados, parametros)
    if ferramenta_sql not in ['AUTO', 'SQLPLUS']:
        logger("ERRO: Ferramenta SQL inválida: {}.".format(ferramenta_sql))
        return False
    sqlplus_disponivel = shutil.which('sqlplus')
    if ferramenta_sql == 'SQLPLUS' and not sqlplus_disponivel:
        logger("ERRO: SQL*Plus foi solicitado, mas não está disponível no PATH.")
        return False
    if sqlplus_disponivel:
        logger("Backend selecionado: SQL*Plus disponível no PATH.")
        return _executar_sqlplus(configuracoes_dados, parametros)
    logger("SQL*Plus não encontrado; usando driver Oracle Python.")
    return _executar_sql_driver(configuracoes_dados, parametros)


def _extrair_argumentos_serializaveis(argumentos):
    """Extrai os atributos CLI de argumentos para um objeto serializável."""
    campos = (
        'tipo', 'entrada', 'conexao', 'conectar_oracle', 'delimitador',
        'aspas_csv', 'quebra_arquivo', 'zipar_arquivos', 'nome_saida',
        'ferramenta_sql', 'modo_oracle', 'validar_parametros', 'parametros',
        'max_paralelismo_parametros_execucao', 'arquivo_log', 'user_db',
    )
    dados = {}
    for campo in campos:
        if hasattr(argumentos, campo):
            dados[campo] = getattr(argumentos, campo)
    return argparse.Namespace(**dados)


def _serializar_config_para_worker(configuracoes_dados):
    """Cria um snapshot serializável de Configuracoes para processos filhos."""
    return {
        'argumentos': _extrair_argumentos_serializaveis(
            getattr(configuracoes_dados, 'argumentos', None)),
        'arquivo_log': getattr(configuracoes_dados, 'arquivo_log', ''),
        'parametro_conexao_padrao': getattr(
            configuracoes_dados, 'parametro_conexao_padrao', ''),
        'cnx_sql_charset': getattr(
            configuracoes_dados, 'cnx_sql_charset', 'iso-8859-1'),
        'unique_number_no_hyphen': getattr(
            configuracoes_dados, 'unique_number_no_hyphen', ''),
        'data_sistema': getattr(configuracoes_dados, 'data_sistema', DATA_SISTEMA),
        'hora_sistema': getattr(configuracoes_dados, 'hora_sistema', HORA_SISTEMA),
        'data_hora_sistema': getattr(
            configuracoes_dados, 'data_hora_sistema',
            DATA_SISTEMA + '_' + HORA_SISTEMA),
        'data_hora_formatado': getattr(
            configuracoes_dados, 'data_hora_formatado', ''),
        'identificacao_arquivo': getattr(
            configuracoes_dados, 'identificacao_arquivo', ''),
        'num_cpus': getattr(configuracoes_dados, 'num_cpus', os.cpu_count()),
        'diretorio_outputs': configuracoes_dados.diretorio_outputs,
        'diretorio_sqls': getattr(configuracoes_dados, 'diretorio_sqls', ''),
        'diretorio_pys': getattr(configuracoes_dados, 'diretorio_pys', ''),
        'diretorio_inputs': getattr(configuracoes_dados, 'diretorio_inputs', ''),
        'diretorio_configs': getattr(configuracoes_dados, 'diretorio_configs', ''),
        'lista_arquivos_entrada': list(
            getattr(configuracoes_dados, 'lista_arquivos_entrada', [])),
    }


def _reconstruir_config_no_worker(estado_config):
    """Reconstrói uma instância isolada de Configuracoes no processo worker."""
    config_worker = Configuracoes.__new__(Configuracoes)
    config_worker.argumentos = estado_config['argumentos']
    config_worker.arquivo_log = estado_config['arquivo_log']
    config_worker.parametro_conexao_padrao = estado_config['parametro_conexao_padrao']
    config_worker.funcao_log = log
    config_worker.cnx_sql_charset = estado_config['cnx_sql_charset']
    config_worker.unique_number_no_hyphen = estado_config['unique_number_no_hyphen']
    config_worker.data_sistema = estado_config['data_sistema']
    config_worker.hora_sistema = estado_config['hora_sistema']
    config_worker.data_hora_sistema = estado_config['data_hora_sistema']
    config_worker.data_hora_formatado = estado_config['data_hora_formatado']
    config_worker.pid = os.getpid()
    config_worker.identificacao_arquivo = estado_config['identificacao_arquivo']
    config_worker.num_cpus = estado_config['num_cpus']
    config_worker.erro_encontrado = False
    config_worker.aviso_acionado = False
    config_worker.quantidade_registro = 0
    config_worker.json_retorno_consulta = None
    config_worker.lista_compactar_arquivos_gerados = []
    config_worker.quantidade_erro = 0
    config_worker.conexao = None
    config_worker.driver_oracle = None
    config_worker.data_banco_dados = None
    config_worker.diretorio_outputs = estado_config['diretorio_outputs']
    config_worker.diretorio_sqls = estado_config['diretorio_sqls']
    config_worker.diretorio_pys = estado_config['diretorio_pys']
    config_worker.diretorio_inputs = estado_config['diretorio_inputs']
    config_worker.diretorio_configs = estado_config['diretorio_configs']
    config_worker.lista_arquivos_entrada = list(
        estado_config['lista_arquivos_entrada'])
    config_worker.parametro_chave_valor = {}
    return config_worker


def _executar_item_sequencial(configuracoes_dados, numero_item, total_itens,
                              chave_entrada, parametros):
    """Executa um item no processo atual e retorna resultado e artefatos."""
    inicio_item = time.perf_counter()
    indice_arquivos_gerados = len(
        configuracoes_dados.lista_compactar_arquivos_gerados)
    parametros['TRLISTA'] = []
    sucesso = False
    try:
        logger("Iniciando item {} de {}: {}".format(
            numero_item, total_itens, chave_entrada))
        _log_parametros_item(parametros)
        if not _executar_item_validado(configuracoes_dados, parametros):
            logger("ERRO: Execução do item {} falhou após {}s.".format(
                chave_entrada, round(time.perf_counter() - inicio_item, 2)))
        else:
            logger("Item {} concluído com sucesso em {}s.".format(
                chave_entrada, round(time.perf_counter() - inicio_item, 2)))
            sucesso = True
    except Exception as erro_execucao:
        logger("ERRO: Falha ao executar {} após {}s: {}".format(
            chave_entrada, round(time.perf_counter() - inicio_item, 2),
            erro_execucao))
        logger("ERRO: Rastreamento da falha de execução:\n{}".format(
            traceback.format_exc()))

    arquivos_gerados = []
    for caminho in (list(parametros.get('TRLISTA') or [])
                    + configuracoes_dados.lista_compactar_arquivos_gerados[
                        indice_arquivos_gerados:]):
        if caminho not in arquivos_gerados:
            arquivos_gerados.append(caminho)
    parametros['TRLISTA'] = arquivos_gerados
    return (
        chave_entrada,
        sucesso,
        arquivos_gerados,
        bool(configuracoes_dados.erro_encontrado),
        bool(configuracoes_dados.aviso_acionado),
    )


def _executar_item_worker(estado_config, numero_item, total_itens,
                          chave_entrada, parametros):
    """Executa um item em processo worker isolado e devolve estado consolidável."""
    config_worker = _reconstruir_config_no_worker(estado_config)
    config_worker.parametro_chave_valor = {chave_entrada: parametros}
    return _executar_item_sequencial(
        config_worker, numero_item, total_itens, chave_entrada, parametros)


def _descarregar_logs_antes_fork():
    """Descarrega buffers de saída e handlers de log antes de iniciar workers."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass
    handlers = set()
    if _handler_arquivo is not None:
        handlers.add(_handler_arquivo)
    for handler in logging.getLogger().handlers:
        handlers.add(handler)
    for objeto_logger in list(logging.Logger.manager.loggerDict.values()):
        if isinstance(objeto_logger, logging.Logger):
            for handler in objeto_logger.handlers:
                handlers.add(handler)
    for handler in handlers:
        try:
            handler.flush()
        except Exception:
            pass


def _finalizar_item(configuracoes_dados, argumentos, chave_entrada,
                    parametros, arquivos_gerados, falhas_execucao,
                    lista_para_downloader):
    """Compacta/registra saídas e arquiva a definição INPUT/CONFIG do item."""
    if parametros.get('TRZIP', 'S') == 'S':
        if arquivos_gerados:
            try:
                logger("Compactação solicitada para o item {}.".format(
                    chave_entrada))
                nome_saida_zip = str(parametros.get('TRNOME_SAIDA') or '').strip()
                caminho_zip = _zipar_arquivos_gerados(
                    configuracoes_dados,
                    arquivos_gerados,
                    nome_saida_zip or parametros.get('TRSCRIPT', chave_entrada),
                    preservar_extensao=bool(nome_saida_zip))
                if caminho_zip and os.path.isfile(caminho_zip):
                    lista_para_downloader.append(caminho_zip)
            except Exception as erro_zip:
                logger("ERRO: Não foi possível criar o ZIP do item {}: {}".format(
                    chave_entrada, erro_zip))
                if chave_entrada not in falhas_execucao:
                    falhas_execucao.append(chave_entrada)
        else:
            logger("AVISO: ZIP solicitado, mas não há arquivos gerados para compactar.")
    else:
        for arquivo in arquivos_gerados:
            if os.path.isfile(arquivo):
                lista_para_downloader.append(arquivo)
    if argumentos.tipo == 'INPUT':
        try:
            _mover_arquivo_input_para_saida(
                configuracoes_dados, chave_entrada)
        except Exception as erro_arquivamento:
            logger("ERRO: Não foi possível mover o arquivo INPUT {} para a saída: {}".format(
                chave_entrada, erro_arquivamento))
            if chave_entrada not in falhas_execucao:
                falhas_execucao.append(chave_entrada)
    elif argumentos.tipo == 'CONFIG':
        try:
            _copiar_arquivo_config_para_saida(
                configuracoes_dados, chave_entrada)
        except Exception as erro_arquivamento:
            logger("ERRO: Não foi possível copiar o arquivo CONFIG {} para a saída: {}".format(
                chave_entrada, erro_arquivamento))
            if chave_entrada not in falhas_execucao:
                falhas_execucao.append(chave_entrada)


def main() -> int:
    """Orquestra validação, execução dos itens e definição do código de saída.

    Returns:
        int: 0 em sucesso, 1 em falha de execução/aviso, 10 quando um script
            sinaliza erro ou 93 em erro de configuração/entrada.
    """
    inicio_execucao = time.perf_counter()
    numero_retorno: int = 0
    itens_execucao = []
    falhas_execucao = []
    lista_para_downloader = []
    try:
        logger("Preparando execução: interpretando argumentos da linha de comando.")
        argumentos = _parsear_argumentos()
        if not argumentos:
            logger("ERRO: Argumentos não fornecidos.")
            numero_retorno = 1
            logger("Execução finalizada com código {} em {}s.".format(
                numero_retorno, round(time.perf_counter() - inicio_execucao, 2)))
            return numero_retorno
        configuracoes_dados = Configuracoes(argumentos=argumentos)
        logger("Diretórios de entrada e saída preparados.")
        _configurar_arquivo_logger(configuracoes_dados.arquivo_log)
        configuracoes_dados.funcao_log = log
        logger("="*78)
        logger("Iniciando {}: tipo={}, entrada={}.".format(
            NOME_BASE_SCRIPT, argumentos.tipo, argumentos.entrada))
        logger("Diretório de saída: {}".format(configuracoes_dados.diretorio_outputs))
        inicio_validacao = time.perf_counter()
        numero_retorno = _validar_parametros_entrada(configuracoes_dados)
        logger("Etapa de validação encerrada: código={}, duração={}s.".format(
            numero_retorno, round(time.perf_counter() - inicio_validacao, 2)))
        if int(numero_retorno) != 0:
            logger("Validação encerrada com código {}.".format(numero_retorno))
            logger("Execução finalizada com código {} em {}s.".format(
                numero_retorno, round(time.perf_counter() - inicio_execucao, 2)))
            return numero_retorno
        itens_execucao = list(configuracoes_dados.parametro_chave_valor.items())
        if not itens_execucao:
            logger("ERRO: A validação não produziu scripts para execução.")
            logger("Execução finalizada com código 93 em {}s.".format(
                round(time.perf_counter() - inicio_execucao, 2)))
            return 93
        logger("Validação concluída; {} item(ns) pronto(s) para execução.".format(
            len(itens_execucao)))
        max_paralelismo = int(
            getattr(argumentos, 'max_paralelismo_parametros_execucao', 1) or 1)
        total_itens = len(itens_execucao)
        if max_paralelismo <= 1 or total_itens <= 1:
            for numero_item, (chave_entrada, parametros) in enumerate(itens_execucao, 1):
                arquivos_gerados = []
                try:
                    (chave_resultado, sucesso, arquivos_gerados,
                     erro_item, aviso_item) = _executar_item_sequencial(
                        configuracoes_dados, numero_item, total_itens,
                        chave_entrada, parametros)
                    if erro_item:
                        configuracoes_dados.erro_encontrado = True
                    if aviso_item:
                        configuracoes_dados.aviso_acionado = True
                    if not sucesso:
                        falhas_execucao.append(chave_resultado)
                finally:
                    _finalizar_item(
                        configuracoes_dados, argumentos, chave_entrada,
                        parametros, arquivos_gerados, falhas_execucao,
                        lista_para_downloader)
        else:
            qtd_workers = min(max_paralelismo, total_itens)
            logger("Iniciando execução paralela: {} item(ns) com até {} worker(s).".format(
                total_itens, qtd_workers))
            _descarregar_logs_antes_fork()
            estado_config = _serializar_config_para_worker(configuracoes_dados)
            with ProcessPoolExecutor(max_workers=qtd_workers) as executor:
                futuros = {
                    executor.submit(
                        _executar_item_worker,
                        estado_config,
                        numero_item,
                        total_itens,
                        chave_entrada,
                        parametros,
                    ): (numero_item, chave_entrada, parametros)
                    for numero_item, (chave_entrada, parametros) in enumerate(
                        itens_execucao, 1)
                }
                for futuro in as_completed(futuros):
                    _numero_item, chave_entrada, parametros = futuros[futuro]
                    arquivos_gerados = []
                    try:
                        (chave_resultado, sucesso, arquivos_gerados,
                         erro_item, aviso_item) = futuro.result()
                        parametros['TRLISTA'] = list(arquivos_gerados)
                        for caminho in arquivos_gerados:
                            if caminho not in configuracoes_dados.lista_compactar_arquivos_gerados:
                                configuracoes_dados.lista_compactar_arquivos_gerados.append(caminho)
                        if erro_item:
                            configuracoes_dados.erro_encontrado = True
                        if aviso_item:
                            configuracoes_dados.aviso_acionado = True
                        if not sucesso:
                            falhas_execucao.append(chave_resultado)
                    except Exception as erro_futuro:
                        logger("ERRO: Falha não tratada no item {}: {}".format(
                            chave_entrada, erro_futuro))
                        logger("ERRO: Rastreamento da falha do item:\n{}".format(
                            traceback.format_exc()))
                        falhas_execucao.append(chave_entrada)
                    finally:
                        _finalizar_item(
                            configuracoes_dados, argumentos, chave_entrada,
                            parametros, arquivos_gerados, falhas_execucao,
                            lista_para_downloader)
        if falhas_execucao:
            logger("Execução concluída com falhas em {} entrada(s): {}".format(
                len(falhas_execucao), ', '.join(str(item) for item in falhas_execucao)))
            numero_retorno = 1
        else:
            if lista_para_downloader:
                logger("Arquivos para download: {}".format(', '.join(lista_para_downloader)))
                if len(lista_para_downloader) == 1:
                    logger('##DOWNLOAD_DIR:%s'%(str(os.path.dirname(lista_para_downloader[0]))))
                    logger('##DOWNLOAD_ARQ:%s'%(str(os.path.basename(lista_para_downloader[0]))))
            logger("Todas as entradas validadas foram executadas com sucesso.")
        if configuracoes_dados.erro_encontrado:
            numero_retorno = 10
            logger('ERRO: Um procedimento sinalizou erro por meio de erro_encontrado. Consulte os logs do procedimento.')
        elif configuracoes_dados.aviso_acionado or int(numero_retorno) == 1:
            numero_retorno = 1
            configuracoes_dados.aviso_acionado = True
            logger('AVISO no(s) procedimento(s)! Verificar os logs.')     
    except Exception as descricao_erro:
        logger("ERRO: Falha não tratada no executor: {}".format(descricao_erro))
        logger("ERRO: Rastreamento da falha principal:\n{}".format(traceback.format_exc()))
        numero_retorno = 93
    quantidade_sucesso = max(0, len(itens_execucao) - len(falhas_execucao))
    logger("Resumo final: itens={}, sucesso={}, falha={}, código de retorno={}.".format(
        len(itens_execucao), quantidade_sucesso, len(falhas_execucao), numero_retorno))
    logger("Execução finalizada com código {} em {}s.".format(
        numero_retorno, round(time.perf_counter() - inicio_execucao, 2)))
    logger("="*78)
    return numero_retorno


if __name__ == "__main__":
    numero_retorno: int = main()
    if IMPORTA_BIBLITECA_PADRAO:
        log.ret = numero_retorno
    sys.exit(numero_retorno)
