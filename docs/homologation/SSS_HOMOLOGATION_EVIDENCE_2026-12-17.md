# Homologação no DEV local desta maquina (WSL2) contra o GFPR, prefixo fixo tbsdev_ recriado em 17/12/2026 (19 tabelas, zero LOBs, 17 funcionalidades RBAC, schema_version=1) real: Registro de Evidências

**Data:** 17/12/2026 18:45:59 a 19:45:00 (horário de Brasília)

**Ambiente:** DEV local desta maquina (WSL2) contra o GFPR, prefixo fixo tbsdev_ recriado em 17/12/2026 (19 tabelas, zero LOBs, 17 funcionalidades RBAC, schema_version=1), banco Oracle, servidor web próprio (scripts/run_web.py → sss.cli.run_web), código em src/sss (CR-022b) em `127.0.0.1:18003 (web0001 local)`, agente `agente0001 e agente0002`
**Resultado geral:** 509 de 509 verificações OK; 134 figuras.

Documento completo, com as telas: `SSS_Homologation_Evidence_2026-12-17.docx` (mesma pasta). Gerado por `dev/others/homologation/tools/capture_evidence.js` e `build_evidence_docx.py`; o resultado bruto de cada verificação está em `dev/others/homologation/evidence_20261217/results.json`. Nenhuma senha foi registrada.

## Resultado por caso

| Caso | Título | Verificações | Figuras | Resultado |
|---|---|---|---|---|
| — | Preparação: perfil restrito e usuário de teste da homologação (massa própria, pela tela) | 11/11 | 2 | OK |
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
| CT-16 | Gestão de Scripts, homologação e vínculo de parâmetros | 18/18 | 5 | OK |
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
| — | Encerramento: regras da homologação pausadas (ficam como evidência, sem rodar) e usuário de teste desativado | 4/4 | 1 | OK |

## Defeitos encontrados e corrigidos

Nenhum.

## Observações e diferenças em relação ao manual

- Homologacao completa do DEV local (web0001 na porta 18003, agente0001 e agente0002) apos a recriacao autorizada do esquema tbsdev_ no GFPR (19 tabelas, 17 funcionalidades), com a Etapa 2 (Agentes por Ambiente, CT-36) e a chave mestra padrao. Marca HOMOLOG_20261217.
- Na passada completa (376/394 OK), 18 verificacoes falharam por defeitos exclusivos do roteiro, sem erro no log do web: cadastro de script sem Grupo/Categoria/Etapa, obrigatorios desde edbb563 (CT-16, CT-28, CT-30 a CT-32, CT-34), pasta var/shared/carga_fiscal inexistente no DEV recriado sem confirmar a criacao fisica (CT-29 e CT-33 em cascata), parametro caminho_arquivo no CT-35 e titulo flex no CT-36. Corrigidos em 43c6728.
- Apos a correcao, foram repetidos PREPARO, CT-16, CT-28 a CT-36 e ENCERRAMENTO na mesma pasta (repeticao_roteiro.log: 253/253 OK). Resultado consolidado: 39 casos com 509/509 verificacoes OK e 134 figuras.
- O admin estava na senha inicial do seed (esquema recriado), sem SSS_ADMIN_START, e ficou na senha do ~/.sss_homolog_pw ao final; registros HOMOLOG_20261217_* permanecem como evidencia.

## Ressalvas

- **CT-20:** Estados Atrasado/Em risco/Offline e quadros de atencao nao reproduziveis com agentes saudaveis no ar; validados nos testes automatizados.
- **CT-24:** Cenário de responsável inativo não reproduzível no DEV sem mudar permissões (coberto pelos testes automatizados).

## Verificações que não passaram

Nenhuma.
