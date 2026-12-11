# Homologação no DEV do servidor brtlvlty3067sl (CentOS 6), pacote 2612111211, prefixo fixo tbsdev_ (instalacao limpa) real: Registro de Evidências

**Data:** 11/12/2026 13:29:51 a 13:58:19 (horário de Brasília)

**Ambiente:** DEV do servidor brtlvlty3067sl (CentOS 6), pacote 2612111211, prefixo fixo tbsdev_ (instalacao limpa), banco Oracle, servidor web próprio (scripts/run_web.py → sss.cli.run_web), código em src/sss (CR-022b) em `127.0.0.1:18000 no 3067, via tunel SSH em duas pernas pelo bastion Clone 7 (10.238.10.109 -> 10.129.164.55)`, agente `agente0001 a agente0005 (um por ambiente)`
**Resultado geral:** 386 de 386 verificações OK; 113 figuras.

Documento completo, com as telas: `SSS_Homologation_Evidence_2026-12-11.docx` (mesma pasta). Gerado por `dev/others/homologation/tools/capture_evidence.js` e `build_evidence_docx.py`; o resultado bruto de cada verificação está em `dev/others/homologation/evidence_20261211/results.json`. Nenhuma senha foi registrada.

## Resultado por caso

| Caso | Título | Verificações | Figuras | Resultado |
|---|---|---|---|---|
| — | Preparação: perfil restrito e usuário de teste da homologação (massa própria, pela tela) | 13/13 | 2 | OK |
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
| CT-16 | Gestão de Scripts, homologação e vínculo de parâmetros | 17/17 | 5 | OK |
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
| CT-32 | CR-025 a CR-027: interpretador do disparo, do #! e do cadastro | 41/41 | 6 | OK |
| CT-33 | Fase 2: Módulo Upload — File Explorer em disco, RBAC/flags, auditoria e SSS_UPLOAD_* no script | 31/31 | 9 | OK |
| — | Encerramento: regras da homologação pausadas (ficam como evidência, sem rodar) e usuário de teste desativado | 6/6 | 1 | OK |

## Defeitos encontrados e corrigidos

Nenhum.

## Observações e diferenças em relação ao manual

- Homologacao completa do DEV no servidor brtlvlty3067sl (10.129.164.55) apos recriacao limpa do banco (tbsdev_*, 19 tabelas, 13 funcionalidades RBAC) e implantacao do pacote 2612111211 (commit base 3080c40). Marca HOMOLOG_20261211.
- Novas coberturas validadas na bateria (36 casos, 386/386 verificacoes OK): criacao automatica de SSS_ENTRADA_CONTAR_LINHAS_ARQUIVO e bloqueio de colisao no CT-16; fluxo confirm_create em 2 etapas com CODE > 30 caracteres (ate 500) no CT-29; modo 0640 (child_umask=0027) em SSS_WORK_DIR no CT-30; resolucao de #!/usr/bin/env python3 via env_builder.child_path e python_isolated=false no CT-32; selo Link simbolico, download e exclusao preservando o alvo + desativacao em cascata de SSS_ENTRADA_DIAG_UPLOAD_DIRS no CT-33; e conferencia de 0 diag_* e 0 SSS_ENTRADA_DIAG_* ativos no ENCERRAMENTO.
- Na primeira passada (384/386 OK), duas assercoes recem-adicionadas ao roteiro no CT-29 falharam por diferenca de texto esperado (o controller exibe a mensagem especifica 'Diretorio fisico criado no servidor e cadastro de Upload salvo com sucesso.') e permissao efetiva 0700 sob umask 077 do processo web (sem defeito no produto). Ajustado o capture_evidence.js e repetido o CT-29 com 100% de aprovacao.
- Pasta scripts_ambiente/diagnostico/ mantida no DEV do 3067 (com #! de interp_py36.py apontando para /portaloptrib/TESHUVA/sparta/python3.8/bin/python3.8) e massa de 2 GB em DEV/var/shared/homolog_massa/.
- O admin comecou na senha inicial do seed, trocou no CT-01 e voltou a ela no encerramento (SSS_ADMIN_RESET=seed).

## Ressalvas

- **CT-20:** Estados Atrasado/Em risco/Offline e quadros de atenção não reproduzíveis com os cinco agentes saudáveis (um por ambiente).
- **CT-24:** Cenário de responsável inativo não reproduzível no DEV sem mudar permissões (coberto pelos testes automatizados).

## Verificações que não passaram

Nenhuma.
