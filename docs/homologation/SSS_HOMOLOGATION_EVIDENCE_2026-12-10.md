# Homologação no DEV do servidor brtlvlty3067sl (CentOS 6), prefixo fixo tbsdev_ (Fase 1+2) real: Registro de Evidências

**Data:** 10/12/2026 15:37:37 a 16:52:12 (horário de Brasília)

**Ambiente:** DEV do servidor brtlvlty3067sl (CentOS 6), prefixo fixo tbsdev_ (Fase 1+2), banco Oracle, servidor web próprio (scripts/run_web.py → sss.cli.run_web), código em src/sss (CR-022b) em `127.0.0.1:18000 no 3067, via tunel SSH em duas pernas pelo bastion Clone 7 (10.238.10.109 -> 10.129.164.55)`, agente `agente0001 a agente0005 (um por ambiente)`
**Resultado geral:** 366 de 366 verificações OK; 111 figuras.

Documento completo, com as telas: `SSS_Homologation_Evidence_2026-12-10.docx` (mesma pasta). Gerado por `dev/others/homologation/tools/capture_evidence.js` e `build_evidence_docx.py`; o resultado bruto de cada verificação está em `dev/others/homologation/evidence_20261210/results.json`. Nenhuma senha foi registrada.

## Resultado por caso

| Caso | Título | Verificações | Figuras | Resultado |
|---|---|---|---|---|
| — | Preparação: perfil restrito e usuário de teste da homologação (massa própria, pela tela) | 11/11 | 2 | OK |
| CT-01 | Login, sessão e troca de senha | 12/12 | 3 | OK |
| CT-02 | Painel inicial por perfil | 9/9 | 4 | OK |
| CT-03 | O que eu posso fazer | 10/10 | 1 | OK |
| — | Preparação da massa: tickets reais criados pelas telas e executados pelo agente | 11/11 | 0 | OK |
| CT-04 | Rodar um script (cartões) e histórico do script | 8/8 | 2 | OK |
| CT-05 | Disparo de script (criação de ticket) | 15/15 | 6 | OK |
| CT-06 | Lista de tickets, filtros e escopo | 11/11 | 4 | OK |
| CT-07 | Detalhe do ticket e visualizador de log | 8/8 | 2 | OK |
| CT-08 | Cancelamento de ticket | 8/8 | 2 | OK |
| CT-09 | Reexecução de ticket | 8/8 | 2 | OK |
| CT-10 | Perfil somente leitura (consulta) | 5/5 | 3 | OK |
| CT-11 | Gestão de Ambientes | 15/15 | 5 | OK |
| CT-12 | Gestão de Perfis e matriz de permissões | 10/10 | 5 | OK |
| CT-13 | Quem pode o quê | 6/6 | 1 | OK |
| CT-14 | Gestão de Usuários | 10/10 | 2 | OK |
| CT-15 | Dicionário de Parâmetros | 6/6 | 3 | OK |
| CT-16 | Gestão de Scripts, homologação e vínculo de parâmetros | 14/14 | 5 | OK |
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
| CT-28 | CR-020a: Saídas — navegação e download do zip ou de um arquivo | 12/12 | 4 | OK |
| CT-29 | Fase 2: Diretórios de Upload — cadastro administrativo, validações físicas e RBAC | 11/11 | 4 | OK |
| CT-30 | Fase 1/2: pasta de trabalho persistente (SSS_WORK_DIR) e sss_context.env (0600) | 5/5 | 1 | OK |
| CT-31 | CR-023: caminho relativo à pasta base do agente | 6/6 | 3 | OK |
| CT-32 | CR-025 a CR-027: interpretador do disparo, do #! e do cadastro | 41/41 | 6 | OK |
| CT-33 | Fase 2: Módulo Upload — File Explorer em disco, RBAC/flags, auditoria e SSS_UPLOAD_* no script | 26/26 | 8 | OK |
| — | Encerramento: regras da homologação pausadas (ficam como evidência, sem rodar) e usuário de teste desativado | 2/2 | 1 | OK |

## Defeitos encontrados e corrigidos

- **Colisao da variavel de template 'item' com o menu de layout.html em Diretorios de Upload** (`src/sss/web/controllers/admin_upload_dirs.py e src/sss/web/templates/admin_upload_dirs/form.html (CT-29)`): O laco {{for item in section['items']:}} de layout.html sobrescrevia a variavel 'item' do formulario com o ultimo item do menu (VIEW_AUDIT), ocultando #field-active e o quadro Registro na edicao. Corrigido renomeando para 'upload_dir'; pacote atualizado no DEV do 3067 via bin/sss-update.sh e CT-29 repetido com 100% de aprovacao.

## Observações e diferenças em relação ao manual

- Homologacao completa do DEV no servidor brtlvlty3067sl (10.129.164.55) apos instalacao limpa da Fase 1 (sss_context.env 0600 e parametros sensiveis em memoria) e Fase 2 (Modulo Upload 100% em disco com File Explorer, tbsss_upload_dirs, retencao de SSS_WORK_DIR por 365 dias, remocao de Entradas/Pasta de Arquivos e governanca obrigatoria agente*/web*). Marca HOMOLOG_20261210.
- Esquema Oracle 11gR2+ com 19 tabelas (tbsdev_*) e 13 funcionalidades RBAC (UPLOAD_ACCESS e MANAGE_UPLOAD_DIRS), seed em portugues (ADMINISTRADOR, OPERADOR, CONSULTA) e massa propria (PREPARO: HOMOLOG_RESTRITO e homolog.restrito com as 5 funcionalidades operacionais).
- Especificidades validadas no 3067 (CentOS 6 / Python 3.8.5 Sparta / Oracle Client 12.2): driver_mode=cx_oracle em instance/common.ini (com secao [storage]), instance/env.sh (0600) com en_US.utf8, crontab atualizado e acesso web via tunel SSH em duas pernas pelo bastion Clone 7.
- Massa de teste de 2 GB gerada em DEV/var/shared/homolog_massa/.
- O admin comecou na senha inicial do seed, trocou no CT-01 e voltou a ela no encerramento (SSS_ADMIN_RESET=seed).

## Ressalvas

- **CT-20:** Estados Atrasado/Em risco/Offline e quadros de atenção não reproduzíveis com os cinco agentes saudáveis (um por ambiente).
- **CT-24:** Cenário de responsável inativo não reproduzível no DEV sem mudar permissões (coberto pelos testes automatizados).

## Verificações que não passaram

Nenhuma.
