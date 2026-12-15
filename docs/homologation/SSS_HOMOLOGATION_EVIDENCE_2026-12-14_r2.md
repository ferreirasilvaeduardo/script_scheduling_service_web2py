# Homologação no DEV do servidor brtlvlty3067sl (CentOS 6), pacote 2612141716, prefixo fixo tbsdev_ (17 tabelas, zero LOBs, schema_version=1) real: Registro de Evidências

**Data:** 14/12/2026 17:57:24 a 18:24:45 (horário de Brasília)

**Ambiente:** DEV do servidor brtlvlty3067sl (CentOS 6), pacote 2612141716, prefixo fixo tbsdev_ (17 tabelas, zero LOBs, schema_version=1), banco Oracle, servidor web próprio (scripts/run_web.py → sss.cli.run_web), código em src/sss (CR-022b) em `127.0.0.1:18000 no 3067, via tunel SSH em duas pernas pelo bastion Clone 7 (10.238.10.109 -> 10.129.164.55)`, agente `agente0001 (multi-ambiente)`
**Resultado geral:** 410 de 410 verificações OK; 114 figuras.

Documento completo, com as telas: `SSS_Homologation_Evidence_2026-12-14_r2.docx` (mesma pasta). Gerado por `dev/others/homologation/tools/capture_evidence.js` e `build_evidence_docx.py`; o resultado bruto de cada verificação está em `dev/others/homologation/evidence_20261214_r2/results.json`. Nenhuma senha foi registrada.

## Resultado por caso

| Caso | Título | Verificações | Figuras | Resultado |
|---|---|---|---|---|
| — | Preparação: perfil restrito e usuário de teste da homologação (massa própria, pela tela) | 13/13 | 2 | OK |
| CT-01 | Login, sessão e troca de senha | 12/12 | 3 | OK |
| CT-02 | Painel inicial por perfil | 10/10 | 4 | OK |
| CT-03 | O que eu posso fazer | 10/10 | 1 | OK |
| — | Preparação da massa: tickets reais criados pelas telas e executados pelo agente | 11/11 | 0 | OK |
| CT-04 | Rodar um script (cartões) e histórico do script | 8/8 | 2 | OK |
| CT-05 | Disparo de script (criação de ticket) | 16/16 | 6 | OK |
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
| — | Encerramento: regras da homologação pausadas (ficam como evidência, sem rodar) e usuário de teste desativado | 6/6 | 1 | OK |

## Defeitos encontrados e corrigidos

Nenhum.

## Observações e diferenças em relação ao manual

- Homologacao completa das Fases 4 e 5 no DEV do servidor brtlvlty3067sl (10.129.164.55) sobre o pacote 2612141716 (commit 666a06c), apos limpeza dos esquemas Oracle para 17 tabelas (zero LOBs, sem *_TICKET_ANSWER). Marca HOMOLOG_20261214R2.
- A bateria completa aprovou 36/36 casos e 410/410 verificacoes na primeira passada (0 falhas, 114 figuras capturadas), validando Upload (Fase 2), Saidas (Fase 3), Logs 100% em disco compartilhado (Fase 4: arquivo 0600 em var/logs/, /logs/chunk e /logs/download em streaming e logs internos isolados em var/logs/internal/app/<instancia>/), esquema relacional de 17 tabelas sem LOBs (VARCHAR2(4000 CHAR)) e topologia consolidada com agente unico multi-ambiente agente0001 (Fase 5).
- Pasta scripts_ambiente/diagnostico/ mantida no DEV do 3067 (com #! de interp_py36.py apontando para /portaloptrib/TESHUVA/sparta/python3.8/bin/python3.8) e massa de 2 GB gerada em DEV/var/shared/homolog_massa/.
- O admin comecou na senha inicial do seed, trocou no CT-01 e voltou a ela no encerramento (SSS_ADMIN_RESET=seed), sem scripts diag_* ou SSS_ENTRADA_DIAG_* ativos.

## Ressalvas

- **CT-20:** Estados Atrasado/Em risco/Offline e quadros de atenção não reproduzíveis com um único agente real multi-ambiente; validados nos testes automatizados.
- **CT-24:** Cenário de responsável inativo não reproduzível no DEV sem mudar permissões (coberto pelos testes automatizados).

## Verificações que não passaram

Nenhuma.
