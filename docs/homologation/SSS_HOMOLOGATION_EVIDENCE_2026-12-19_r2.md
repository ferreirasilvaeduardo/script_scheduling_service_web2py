# Homologação no DEV do servidor brtlvlty3067sl (CentOS 6), pacote 2612191356, prefixo fixo tbsdev_ no GFPR (24 tabelas, zero LOBs, 20 funcionalidades RBAC, schema_version=1) real: Registro de Evidências

**Data:** 19/12/2026 16:22:50 a 17:30:36 (horário de Brasília)

**Ambiente:** DEV do servidor brtlvlty3067sl (CentOS 6), pacote 2612191356, prefixo fixo tbsdev_ no GFPR (24 tabelas, zero LOBs, 20 funcionalidades RBAC, schema_version=1), banco Oracle, servidor web próprio (scripts/run_web.py → sss.cli.run_web), código em src/sss (CR-022b) em `127.0.0.1:18000 no 3067, via tunel SSH em duas pernas pelo bastion Clone 7 (10.238.10.109 -> 10.129.164.55)`, agente `agente0001 e agente0002`
**Resultado geral:** 861 de 861 verificações OK; 183 figuras.

Documento completo, com as telas: `SSS_Homologation_Evidence_2026-12-19_r2.docx` (mesma pasta). Gerado por `dev/others/homologation/tools/capture_evidence.js` e `build_evidence_docx.py`; o resultado bruto de cada verificação está em `dev/others/homologation/evidence_20261219_r2/results.json`. Nenhuma senha foi registrada.

## Resultado por caso

| Caso | Título | Verificações | Figuras | Resultado |
|---|---|---|---|---|
| — | Preparação: perfil restrito e usuário de teste da homologação (massa própria, pela tela) | 13/13 | 2 | OK |
| CT-01 | Login, sessão e troca de senha | 12/12 | 3 | OK |
| CT-02 | Painel inicial por perfil | 10/10 | 4 | OK |
| CT-03 | O que eu posso fazer | 10/10 | 1 | OK |
| — | Preparação da massa: tickets reais criados pelas telas e executados pelo agente | 11/11 | 0 | OK |
| CT-04 | Rodar um script (cartões) e histórico do script | 8/8 | 2 | OK |
| CT-05 | Disparo de script (criação de ticket) | 17/17 | 6 | OK |
| CT-06 | Lista de tickets, filtros e escopo | 17/17 | 5 | OK |
| CT-07 | Detalhe do ticket e visualizador de log | 12/12 | 2 | OK |
| CT-08 | Cancelamento de ticket | 12/12 | 2 | OK |
| CT-09 | Reexecução de ticket | 8/8 | 2 | OK |
| CT-10 | Perfil somente leitura (consulta) | 5/5 | 3 | OK |
| CT-11 | Gestão de Ambientes | 15/15 | 5 | OK |
| CT-12 | Gestão de Perfis e matriz de permissões | 10/10 | 5 | OK |
| CT-13 | Quem pode o quê | 6/6 | 1 | OK |
| CT-14 | Gestão de Usuários | 10/10 | 2 | OK |
| CT-15 | Dicionário de Parâmetros | 7/7 | 3 | OK |
| CT-16 | Gestão de Scripts, homologação e vínculo de parâmetros | 29/29 | 7 | OK |
| CT-17 | Regras de Agendamento | 11/11 | 5 | OK |
| CT-18 | Agenda dos próximos 7 dias | 4/4 | 2 | OK |
| CT-19 | Auditoria: trilha, filtros e exportação CSV | 11/11 | 4 | OK |
| CT-20 | Painel de agentes | 4/4 | 1 | OK com ressalva |
| CT-21 | Controle de acesso direto pela URL | 8/8 | 1 | OK |
| CT-22 | Tema escuro e uso em celular | 2/2 | 4 | OK |
| CT-23 | Quadro Registro: quem criou e quem alterou | 4/4 | 3 | OK |
| CT-24 | Robustez do scheduler na interface | 11/11 | 3 | OK com ressalva |
| CT-25 | Correções da auditoria final | 9/9 | 2 | OK |
| CT-26 | CR-017: menu de tickets e um ambiente só | 7/7 | 2 | OK |
| CT-27 | CR-018: cancelar só quem enxerga, avisos ao mudar o cadastro e desempenho | 15/15 | 5 | OK |
| CT-28 | Fase 3: Saídas em disco compartilhado — navegação e download em streaming | 16/16 | 4 | OK |
| CT-29 | Fase 2: Diretórios de Upload — cadastro administrativo, validações físicas e RBAC | 16/16 | 5 | OK |
| CT-30 | Fase 1/2: pasta de trabalho persistente (SSS_WORK_DIR) e sss_context.env (0600) | 6/6 | 1 | OK |
| CT-31 | CR-023: caminho relativo à pasta base do agente | 6/6 | 3 | OK |
| CT-32 | CR-025 a CR-027: interpretador do disparo, do #! e do cadastro | 42/42 | 6 | OK |
| CT-33 | Fase 2: Módulo Upload — File Explorer em disco, RBAC/flags, auditoria e SSS_UPLOAD_* no script | 32/32 | 9 | OK |
| CT-34 | Arquivos de Scripts (MANAGE_SCRIPT_FILES) — disco compartilhado, .bkp/, vínculos e Decisões 1A/2A/3A | 52/52 | 11 | OK |
| CT-35 | Parâmetros Compartilhados: RBAC, validação, CRUD, params.csv e SSS_PARAMS_CSV | 29/29 | 4 | OK |
| CT-36 | Agentes por Ambiente (Etapa 2): vínculo pela tela, relido pelo agente sem reiniciar | 21/21 | 5 | OK |
| CT-37 | Segurança transversal: 403 por rota e perfil, 405, CSRF, Origin e cabeçalhos | 22/22 | 1 | OK |
| CT-38 | Auditoria minuciosa: login, padrão dos cadastros, Parâmetros Compartilhados, permissões e agentes | 33/33 | 3 | OK |
| CT-39 | Configurações (CR-040): padrão sem cadastro, gravação, recusa, sem reiniciar, voltar ao padrão, auditoria e 403 | 31/31 | 5 | OK |
| CT-40 | Documentos na tela (CR-043): manual para todos, README e AGENTS com VIEW_TECH_DOCS, HTML seguro e 403 | 40/40 | 4 | OK |
| CT-41 | Grupos de execução (CR-042): disparo, avanço pelo agente, falha com Continuar, retomada e cancelamento | 26/26 | 7 | OK |
| CT-42 | Cadastros (H3): credenciais de ambiente, conflito de versão, validações, limites e listas saneadas | 44/44 | 5 | OK |
| CT-43 | Disparo e tickets (H4): validações do disparo, acesso pela URL, sigiloso mascarado, cancelamento em cada estado e log | 38/38 | 4 | OK |
| CT-44 | Agendamentos (H5): tipos de regra com prévia e próxima execução, recusas, pausa e retomada na trilha e misfire | 30/30 | 4 | OK |
| CT-45 | Arquivos (H6): diretório sem envio, download ou exclusão, diretório inativo, limite de 20 níveis e visualização acima de 512 KiB | 37/37 | 6 | OK |
| CT-46 | Interface (H7): 360 px e tema escuro nas telas principais, árvore de Rodar um script, ordenação e painel de agentes | 22/22 | 5 | OK |
| CT-47 | Situações do agente (H8a): health, ambiente sem agente, fila sem atendente e vínculo relido sem reiniciar | 16/16 | 3 | OK |
| — | Encerramento: regras da homologação pausadas (ficam como evidência, sem rodar) e usuário de teste desativado | 4/4 | 1 | OK |

## Defeitos encontrados e corrigidos

Nenhum.

## Observações e diferenças em relação ao manual

- Homologacao completa (50 casos, inclusive a homologacao minuciosa CT-37 a CT-47) no DEV do servidor brtlvlty3067sl, que usa as mesmas tabelas tbsdev_ do DEV local; o DEV local ficou parado durante a rodada. Marca HOMOLOG_20261219R2, para nao misturar com os registros HOMOLOG_20261219_* da rodada oficial local.
- Antes da rodada, a pasta scripts_ambiente/diagnostico/ foi copiada para o 3067 (modos de so leitura do runbook) e a massa de 2 GB foi gerada em DEV/var/shared/homolog_massa/; as duas ficam la para as proximas rodadas.
- Na passada completa (847/850 OK), o CT-28 parou com "Execution context was destroyed": o roteiro baixava a saida de dentro do detalhe do ticket, que se atualiza sozinho, e pelo tunel a pagina recarregava no meio da chamada. Com o CT-28 interrompido, o ENCERRAMENTO achou o diag_gerar_saida e o SSS_ENTRADA_DIAG_* ainda ativos. Defeito do roteiro, nao do produto: fetchInfo e fetchJson passaram a repetir a chamada depois da navegacao. CT-28 e ENCERRAMENTO foram repetidos na mesma pasta (repeticao_ct28.log: 20/20 OK). Resultado consolidado: 50 casos com 861/861 verificacoes OK e 183 figuras.
- O admin comecou na senha inicial do seed e voltou a ela no encerramento da passada completa (SSS_ADMIN_RESET=seed, conferido com um login); a repeticao do ENCERRAMENTO ja o encontrou na senha inicial. Nenhum script diag_* nem diretorio SSS_ENTRADA_DIAG_* ficou ativo.

## Ressalvas

- **CT-20:** Estados Atrasado/Em risco/Offline e quadros de atencao nao reproduziveis com agentes saudaveis no ar; o Offline, a fila sem atendente e a regra atrasada foram conferidos no CT-48 (disruptivo, fora da rodada) e nos testes automatizados.
- **CT-24:** Cenário de responsável inativo não reproduzível no DEV sem mudar permissões (coberto pelos testes automatizados).

## Verificações que não passaram

Nenhuma.
