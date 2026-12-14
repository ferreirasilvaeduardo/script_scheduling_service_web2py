# Homologação no DEV do servidor brtlvlty3067sl (CentOS 6), pacote 2612120530, prefixo fixo tbsdev_ (instalacao limpa via bin/sss-install.sh) real: Registro de Evidências

**Data:** 13/12/2026 14:38:34 a 15:08:51 (horário de Brasília)

**Ambiente:** DEV do servidor brtlvlty3067sl (CentOS 6), pacote 2612120530, prefixo fixo tbsdev_ (instalacao limpa via bin/sss-install.sh), banco Oracle, servidor web próprio (scripts/run_web.py → sss.cli.run_web), código em src/sss (CR-022b) em `127.0.0.1:18000 no 3067, via tunel SSH em duas pernas pelo bastion Clone 7 (10.238.10.109 -> 10.129.164.55)`, agente `agente0001 a agente0005 (um por ambiente)`
**Resultado geral:** 402 de 402 verificações OK; 114 figuras.

Documento completo, com as telas: `SSS_Homologation_Evidence_2026-12-13.docx` (mesma pasta). Gerado por `dev/others/homologation/tools/capture_evidence.js` e `build_evidence_docx.py`; o resultado bruto de cada verificação está em `dev/others/homologation/evidence_20261213/results.json`. Nenhuma senha foi registrada.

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
| CT-07 | Detalhe do ticket e visualizador de log | 8/8 | 2 | OK |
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
| CT-28 | CR-020a: Saídas — navegação e download do zip ou de um arquivo | 12/12 | 4 | OK |
| CT-29 | Fase 2: Diretórios de Upload — cadastro administrativo, validações físicas e RBAC | 16/16 | 5 | OK |
| CT-30 | Fase 1/2: pasta de trabalho persistente (SSS_WORK_DIR) e sss_context.env (0600) | 6/6 | 1 | OK |
| CT-31 | CR-023: caminho relativo à pasta base do agente | 6/6 | 3 | OK |
| CT-32 | CR-025 a CR-027: interpretador do disparo, do #! e do cadastro | 42/42 | 6 | OK |
| CT-33 | Fase 2: Módulo Upload — File Explorer em disco, RBAC/flags, auditoria e SSS_UPLOAD_* no script | 32/32 | 9 | OK |
| — | Encerramento: regras da homologação pausadas (ficam como evidência, sem rodar) e usuário de teste desativado | 6/6 | 1 | OK |

## Defeitos encontrados e corrigidos

Nenhum.

## Observações e diferenças em relação ao manual

- Homologacao completa do DEV no servidor brtlvlty3067sl (10.129.164.55) apos instalacao do zero via sss-install.sh do pacote 2612120530 (commit base 3076be9). Banco DEV com tbsdev_* (19 tabelas, 13 funcionalidades RBAC) e 15 scripts ativos (14 utilitarios do seed + 'Executor SQL, PL/SQL e Python', com SSS_ENTRADA_EXECUTOR_SQL_PL_SQL_E_PYTHON ativo). Marca HOMOLOG_20261213.
- Novas coberturas validadas na bateria (36 casos, 402/402 verificacoes OK, 114 figuras): atalhos rapidos no painel inicial por RBAC (CT-02); escolha entre 'Criar e ver detalhe' e 'Criar e ir para a lista' em disparo imediato (CT-05/CT-06); combo #auto-refresh (0..180s), selo Ligada/Desligada e 'Atualizar agora' (CT-06); redirecionamento automatico para /tickets/index e etiqueta 'Agendado p/' no disparo agendado (CT-08); ajuda de SSS_ENTRADA_<NOME> e montagem em scripts (CT-16); maxlength=100 em codigo/flag de parametros (CT-15); modos explicitos 0750/0640 sob umask 077 no Upload + troca automatica de diretorio e indicador de envio (CT-29/CT-33); e 'Opcoes avancadas (interpretador)' recolhido (CT-32).
- Na primeira passada (401/402 OK), apenas 1 assercao do roteiro no CT-23 falhou porque os 3 perfis do seed (ADMINISTRADOR, OPERADOR e CONSULTA) ja haviam sido editados pelo admin em 12/12/2026 11:00:11 ao liberar o script operacional (zero defeito de produto). Ajustado o CT-23 do capture_evidence.js para conferir o quadro Registro inalterado em um registro do seed sem edicao (ambiente CLONE2) quando CONSULTA ja estiver alterado, e repetido somente o CT-23 na mesma pasta (repeticao_ct23.log: 4/4 OK). Consolidado em results.json: 402/402 OK em 36 casos.
- Pasta scripts_ambiente/diagnostico/ implantada (com #! de interp_py36.py apontando para /portaloptrib/TESHUVA/sparta/python3.8/bin/python3.8) e massa de 2 GB gerada em DEV/var/shared/homolog_massa/.
- O admin comecou na senha inicial do seed, trocou no CT-01 e voltou a ela no encerramento (SSS_ADMIN_RESET=seed).

## Ressalvas

- **CT-20:** Estados Atrasado/Em risco/Offline e quadros de atenção não reproduzíveis com os cinco agentes saudáveis (um por ambiente).
- **CT-24:** Cenário de responsável inativo não reproduzível no DEV sem mudar permissões (coberto pelos testes automatizados).

## Verificações que não passaram

Nenhuma.
