# -*- coding: utf-8 -*-
"""Gera o documento de evidencias da homologacao (DEV ou PROD real, CR-033) a partir do results.json do capture_evidence.js.

Uso (da pasta tools/, Python 3 com python-docx):
    SSS_EVIDENCE_DATE=AAAAMMDD [SSS_EVIDENCE_ROUND=n] python3 build_evidence_docx.py [pasta_evidencias] [saida.docx]
Rodadas conhecidas em RODADAS (20261022: CR-016; 20261023: CR-017; 20261023_r2: CR-018; 20261023_r3: CR-019
e CR-020; 20261024_r2: CR-021a-c; 20261024_r4: CR-021e; 20261024_r6: CR-021f). Padrao: a data do
dia (como o capture_evidence.js), ../evidence_<data>[_r<n>] -> ../../../docs/homologation/SSS_Homologation_Evidence_<AAAA-MM-DD>[_r<n>].docx
Rodadas ate 20261030_r4: seed antigo (historico: perfis ADMINISTRATOR/OPERATOR_PROD/OPERATOR_HML/READ_ONLY e scripts
em dev/scripts). Rodadas novas (depois do 11966d7) marcam "massa_propria": True: seed com ADMINISTRADOR, OPERADOR
e CONSULTA e o caso PREPARO do roteiro (perfil HOMOLOG_RESTRITO e usuario homolog.restrito, ADAPTACAO_MASSA_PROPRIA).
"""
import io
import json
import os
import re
import calendar
import struct
import sys
import time

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

AQUI = os.path.dirname(os.path.abspath(__file__))
HOMOLOG = os.path.dirname(AQUI)
APP = os.path.dirname(os.path.dirname(os.path.dirname(HOMOLOG)))
# Mesmo padrao do capture_evidence.js: a data do dia.
RUN_DATE = os.environ.get("SSS_EVIDENCE_DATE") or time.strftime("%Y%m%d")
DATE_ISO = "%s-%s-%s" % (RUN_DATE[:4], RUN_DATE[4:6], RUN_DATE[6:])
DATE_BR = "%s/%s/%s" % (RUN_DATE[6:], RUN_DATE[4:6], RUN_DATE[:4])
ROUND = os.environ.get("SSS_EVIDENCE_ROUND", "")
RUN_TAG = RUN_DATE + ("_r" + ROUND if ROUND else "")
SUFFIX = "_r" + ROUND if ROUND else ""
STAMP = "HOMOLOG_" + RUN_DATE + ("R" + ROUND if ROUND else "")
EVID = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HOMOLOG, "evidence_" + RUN_TAG)
SAIDA = sys.argv[2] if len(sys.argv) > 2 else os.path.join(APP, "docs", "homologation",
                                                          "SSS_Homologation_Evidence_%s%s.docx" % (DATE_ISO, SUFFIX))
ROXO = RGBColor(0x4A, 0x0A, 0x64)
VERDE = RGBColor(0x1B, 0x6E, 0x3A)
VERMELHO = RGBColor(0xB0, 0x1C, 0x1C)
AMBAR = RGBColor(0x8A, 0x5A, 0x00)

ORDEM = ["PREPARO", "CT-01", "CT-02", "CT-03", "MASSA", "CT-04", "CT-05", "CT-06", "CT-07", "CT-08", "CT-09", "CT-10",
         "CT-11", "CT-12", "CT-13", "CT-14", "CT-15", "CT-16", "CT-17", "CT-18", "CT-19", "CT-20", "CT-21",
         "CT-22", "CT-23", "CT-24", "CT-25", "CT-26", "CT-27", "CT-28", "CT-29", "CT-30", "CT-31",
         "CT-32", "CT-33", "CT-34", "CT-35", "CT-36", "CT-37", "CT-38", "CT-39", "CT-40", "CT-41",
         "CT-42", "CT-43", "CT-44", "CT-45", "CT-46", "CT-47", "CT-49", "ENCERRAMENTO", "CT-48"]

# Adaptacao de cada caso ao DEV real (o manual de 18/10 foi escrito sobre a massa simulada do FAKE).
# Historico: os textos abaixo e os das rodadas ate 20261030_r4 citam o seed antigo (OPERATOR_HML, op.hml,
# READ_ONLY) e a pasta dev/scripts; nas rodadas com "massa_propria" o ADAPTACAO_MASSA_PROPRIA os substitui.
ADAPTACAO = {
    "CT-01": u"Igual ao manual. A troca válida de senha do admin usou a senha escolhida pelo responsável pela "
             u"homologação; os demais usuários seguem com a senha inicial documentada (DEPLOYMENT.md §5.3).",
    "CT-03": u"HOMOLOGACAO → GFPREPROD; o perfil OPERATOR_HML do DEV tem CLONE6, CLONE7 e GFPREPROD.",
    "CT-04": u"carga_diaria → contar_linhas_arquivo; o histórico mostra as execuções reais do dia.",
    "CT-05": u"carga_diaria em PRODUCAO → gerar_hash_arquivo em CLONE2. Os 14 utilitários do seed são liberados "
             u"aos três perfis operacionais, então não há script fora do perfil para mostrar na etapa 1.",
    "CT-06": u"O ticket rodando é uma compactação real de 3 GB de texto (nível 9, cerca de 4 minutos).",
    "CT-07": u"Os tickets #11 e #30 do FAKE → ticket longo rodando e um ticket que deu erro de verdade "
             u"(arquivo inexistente, código de retorno 2). A exibição segura do log usa um caminho com "
             u"<script> e <b>, ecoado pelo próprio script.",
    "CT-08": u"O ticket esperando foi criado com Agendar para daqui a 2 horas (o agente real pega os imediatos em "
             u"segundos).",
    "CT-09": u"Ticket #19 do FAKE → ticket real do op.prod (gerar_hash_arquivo em CLONE2); o vínculo obrigatório "
             u"temporário foi o termo_busca, desfeito ao final.",
    "CT-11": u"HOMOLOG2 → ambiente %s_<hhmm>, desativado ao final; a confirmação de desativação "
             u"foi aberta no GFPREPROD e cancelada." % STAMP,
    "CT-12": u"CONSULTA → READ_ONLY; OPERADOR_HML → OPERATOR_HML; DESENV (inativo) → CLONE7; VER_AUDITORIA → "
             u"VIEW_AUDIT. A revisão foi cancelada (matriz inalterada).",
    "CT-13": u"carga_diaria → contar_linhas_arquivo; HOMOLOGACAO → GFPREPROD.",
    "CT-14": u"O usuário bloqueado foi produzido de verdade: 5 tentativas erradas do consulta, depois "
             u"desbloqueado pela tela. A redefinição válida do op.prod usou a própria senha inicial.",
    "CT-15": u"data_ref/documento_cliente → parâmetro sigiloso documento_cliente_hml criado pela tela "
             u"(regex ^[0-9]{11}$), sem vínculo com scripts.",
    "CT-16": u"carga_diaria → contar_linhas_arquivo; o caminho original foi restaurado no fim. Pela regra "
             u"atual (CR-011), o arquivo é conferido pelo agente na execução, não pelo nó web.",
    "CT-17": u"Regra nova %s_DIARIA_<hhmm>, diária com a primeira execução em poucos minutos; o "
             u"agente real criou o ticket no horário (CT-18)." % STAMP,
    "CT-18": u"A regra pausada do FAKE não existe no DEV; a agenda mostra a regra do CT-17.",
    "CT-19": u"Códigos atuais da auditoria: TICKET_CANCEL e AUDIT_EXPORT (antes TICKET_CANCELAR e AUD_EXPORTAR).",
    "CT-20": u"Um único agente real (srv-linux-local-01); os agentes agt-host01/02 eram simulados pelo FAKE.",
    "CT-21": u"Ticket fora do escopo do op.hml: um ticket real de CLONE2.",
    "CT-23": u"PRODUCAO → ambiente criado no CT-11; ticket #17 → ticket real do op.prod.",
    "CT-24": u"Responsável inativo e link simbólico seguem a regra atual (ver Observações).",
    "CT-25": u"SHA-256 retirado pelo CR-011; a matriz do OPERATOR_PROD voltou ao original no fim.",
}

# Ressalvas (o caso passou, com observacao relevante para o responsavel).
_RESSALVA_1022 = {
    "CT-05": u"Destaque de produção fixo no nome PRODUCAO (ticket_service.PRODUCTION_ENVIRONMENT): não aparece "
             u"para nenhum ambiente do DEV.",
    "CT-20": u"Estados Atrasado/Em risco/Offline e quadros de atenção não reproduzíveis com um único agente "
             u"saudável.",
    "CT-24": u"Cenário de responsável inativo não reproduzível no DEV sem mudar permissões (coberto pelos testes "
             u"automatizados).",
}

_DEFEITOS_1022 = [
    (u"Linha de situação ao vivo vazia em 4 telas",
     u"views/tickets/index.html, views/tickets/detail.html, views/audit/agents.html, views/admin_profiles/matrix.html",
     u"O template mostrava x-text=\"state\", mas os componentes Alpine expõem statusText. Desde o CR-016a não "
     u"apareciam: \"Atualizada às …\" da lista de tickets, \"Atualizado às …\" do painel de agentes, a situação do "
     u"visualizador de log (\"Acompanhando a execução\", \"Atualização pausada\") e a contagem de alterações "
     u"pendentes da matriz.",
     u"Corrigido; conferido no CT-06, CT-12 e CT-20."),
    (u"Duração típica \"cerca de menos de 1 minuto\"",
     u"modules/ticket_service.py (histórico do script)",
     u"O prefixo \"cerca de\" era somado ao texto \"menos de 1 minuto\".",
     u"Corrigido (abaixo de 1 minuto: \"menos de 1 minuto\"); teste novo em test_catalog_service."),
    (u"Caminho longo estoura a janela de confirmação do disparo",
     u"static/css/sss.css (.sss-summary-answers)",
     u"As respostas do resumo (caminhos de arquivo sem espaço) não quebravam linha e passavam da borda do modal.",
     u"Corrigido (quebra em qualquer ponto); conferido na figura de confirmação do CT-05."),
]

_OBSERVACOES_1022 = [
    u"Destaque de ambiente de produção: só o ambiente chamado PRODUCAO recebe o selo vermelho e a confirmação "
    u"\"AMBIENTE DE PRODUÇÃO\" (ticket_service.PRODUCTION_ENVIRONMENT). No DEV nenhum ambiente tem esse nome; "
    u"recomenda-se torná-lo configurável antes da implantação em produção.",
    u"Cancelamento no agente real: o log não ganha a linha \"processo encerrado por cancelamento (SIGTERM)\", "
    u"que só existia na simulação do FAKE; o motivo aparece no Detalhe técnico (CANCELLED / CANCEL_USER).",
    u"Scripts PYTHON3 rodam com -I e saída em buffer: o log de um script Python aparece quando o buffer descarrega "
    u"(no fim, ou nunca, se o processo for cancelado). Scripts SH/BASH escrevem na hora.",
    u"Sufixo do id da mensagem de erro dos campos: components/form_field.html usa \"-erro\" e os formulários próprios "
    u"(disparo, regra) usam \"-error\". Sem efeito para o usuário; resquício do CR-016, cuja tradução foi encerrada.",
]


# Rodada de 23/10/2026 (CR-017): o que mudou nas telas e a massa de um banco DEV recriado.
_ADAPTACAO_1023 = {
    "CT-02": u"Painel sem o cartão de disparo e sem o menu repetido (CR-017b): o disparo fica no item de menu "
             u"Rodar um script.",
    "CT-04": u"Rotinas disponíveis passou a se chamar Rodar um script (CR-017b), com o botão Agendar para quem tem "
             u"Regras de Agendamento (CR-017c).",
    "CT-05": u"carga_diaria em PRODUCAO → gerar_hash_arquivo em CLONE2. A escolha do script é feita nos cartões de "
             u"Rodar um script; o comando aparece só na confirmação (sem a pré-visualização separada, CR-017b). "
             u"Todos os ambientes do DEV estão marcados como produção no cadastro (CR-017a), então o alerta e o botão "
             u"vermelho aparecem.",
    "CT-26": u"Caso novo do CR-017: o perfil OPERATOR_HML perdeu VIEW_LOGS por alguns segundos (para mostrar o item "
             u"Tickets de quem só dispara) e o limpar_linhas_vazias ficou homologado em um ambiente e depois em "
             u"nenhum (disparo e regra direto ao formulário; quadro Quem pode rodar). Tudo foi desfeito no próprio "
             u"caso.",
}

_OBSERVACOES_1023 = [
    u"Banco do DEV recriado no CR-017a (rollback, implantação e validação dos scripts de docs/sql/): os "
    u"registros da rodada de 22/10 não existem mais, e a massa desta rodada foi criada do zero pelas telas.",
    u"Ambiente de produção agora é uma marcação do cadastro (tbsss_environments.is_production, CR-017a). O seed "
    u"marca os 5 ambientes do DEV como produção; por isso o alerta aparece em todo disparo.",
    u"Cancelamento no agente real: o log não ganha a linha \"processo encerrado por cancelamento (SIGTERM)\", "
    u"que só existia na simulação do FAKE; o motivo aparece no Detalhe técnico (CANCELLED / CANCEL_USER).",
    u"Scripts PYTHON3 rodam com -I e saída em buffer: o log de um script Python aparece quando o buffer descarrega "
    u"(no fim, ou nunca, se o processo for cancelado). Scripts SH/BASH escrevem na hora.",
    u"Três verificações da primeira passada (menu com Administração, alerta de produção e coluna Produção) "
    u"procuravam o texto como escrito, mas a tela o exibe em maiúsculas por CSS. O roteiro passou a comparar sem "
    u"diferenciar maiúsculas, e o CT-02, o CT-05 e o CT-11 foram executados de novo; por isso há um segundo "
    u"ambiente %s_<hhmm> (também inativo) e um segundo ticket do CT-05." % STAMP,
]

# Rodada 2 de 23/10/2026 (CR-018), no mesmo banco da rodada da manha (sem recriar).
_ADAPTACAO_1023R2 = dict(_ADAPTACAO_1023, **{
    "CT-01": u"O admin já usava a senha escolhida pelo responsável pela homologação (rodada da manhã no mesmo "
             u"banco); a troca válida repetiu essa senha. Os demais usuários seguem com a senha inicial "
             u"documentada (DEPLOYMENT.md §5.3).",
    "CT-03": u"HOMOLOGACAO → GFPREPROD. Os botões Rodar em… saíram (CR-018b): a tela mostra quantos scripts o "
             u"usuário pode rodar e leva aos cartões de Rodar um script. Funcionalidades com os nomes do menu.",
    "CT-06": u"Coluna Situação e motivo de erro em nome simples (CR-018b). Filtro por solicitante só para quem vê "
             u"logins; para o consulta, um login alheio na URL é ignorado (CR-018a).",
    "CT-07": u"Os tickets #11 e #30 do FAKE → ticket longo rodando e um ticket que deu erro de verdade. No ticket "
             u"encerrado o log termina com \"Log completo.\" (CR-018b).",
    "CT-11": u"HOMOLOG2 → ambiente %s_<hhmm>, desativado ao final. O GFPREPROD do seed foi editado (produção "
             u"desmarcada e remarcada), o que só funciona com o DSN sem porta aceito (CR-018g)." % STAMP,
    "CT-12": u"CONSULTA → READ_ONLY; OPERADOR_HML → OPERATOR_HML; DESENV (inativo) → CLONE7; VER_AUDITORIA → "
             u"VIEW_AUDIT. A revisão foi cancelada (matriz inalterada). Perfil novo %s_P<hhmm>: a inclusão abre a "
             u"matriz (CR-018b); desativado ao final." % STAMP,
    "CT-13": u"carga_diaria → contar_linhas_arquivo; HOMOLOGACAO → GFPREPROD. Motivos com o nome do cadastro "
             u"(\"tem Rodar Scripts\", CR-018b).",
    "CT-15": u"Parâmetro sigiloso documento_cliente_hml (já criado na rodada da manhã). O caminho_arquivo, usado "
             u"por script ativo, mostra o aviso no lugar do botão Desativar (CR-018b).",
    "CT-17": u"Regra nova %s_DIARIA_<hhmm>, diária com a primeira execução em poucos minutos; o agente real "
             u"criou o ticket no horário (CT-18). Filtro de ambiente em lista (CR-018b)." % STAMP,
    "CT-19": u"Ações e entidades com nomes simples na tela, com o código ao lado (CR-018b); o CSV continua com os "
             u"códigos.",
    "CT-27": u"Caso novo do CR-018: o OPERATOR_HML ficou sem Consultar Tickets por alguns segundos (cancelar só "
             u"quem enxerga); a regex do caminho_arquivo e o arquivo do contar_linhas_arquivo foram trocados para "
             u"mostrar os avisos e desfeitos no próprio caso; tempos de abertura registrados (CR-018c).",
})

_OBSERVACOES_1023R2 = [
    u"Segunda rodada do dia, no mesmo banco da rodada da manhã (sem recriar): os registros HOMOLOG_20261023_* "
    u"continuam lá, e os desta rodada têm a marca %s." % STAMP,
    u"Antes desta rodada o repositório foi movido para /portaloptrib/TESHUVA/SSS/DEV/web2py; os caminhos dos "
    u"arquivos de entrada nas telas já são os novos.",
    u"Uma primeira passada desta rodada foi descartada: o link /opt/automacoes/scripts/utilitarios ainda apontava "
    u"para o caminho antigo do repositório, e os tickets terminaram com erro (as verificações do CR-018 passaram). "
    u"Depois de refazer o link, a rodada foi executada do zero. Os registros daquela passada ficam no banco com a "
    u"mesma marca (tickets com erro, ambiente e perfil inativos, regra pausada).",
    u"Agente iniciado com o config padrão do DEV (CR-018d): os interpretadores estão no instance/config.ini local, "
    u"sem cópia separada.",
    u"Nomes das funcionalidades (Rodar Scripts, Consultar Tickets) aplicados ao banco do DEV pelo MERGE do "
    u"init_db (CR-018b), sem recriar.",
    u"Cancelamento no agente real: o log não ganha a linha \"processo encerrado por cancelamento (SIGTERM)\", "
    u"que só existia na simulação do FAKE; o motivo aparece no Detalhe técnico (CANCELLED / CANCEL_USER).",
    u"Scripts PYTHON3 rodam com -I e saída em buffer: o log de um script Python aparece quando o buffer descarrega "
    u"(no fim, ou nunca, se o processo for cancelado). Scripts SH/BASH escrevem na hora.",
]

# Rodada 3 de 23/10/2026 (CR-019 e CR-020), no banco do DEV recriado no CR-020b.
_ADAPTACAO_1023R3 = dict(_ADAPTACAO_1023R2, **{
    "CT-01": ADAPTACAO["CT-01"] + u" O banco foi recriado no CR-020b, então o admin voltou à senha inicial.",
    "CT-15": u"Parâmetro sigiloso documento_cliente_hml criado pela tela (banco recriado). O caminho_arquivo, "
             u"usado por script ativo, mostra o aviso no lugar do botão Desativar (CR-018b).",
    "CT-28": u"Caso novo do CR-020a. Nenhum script do seed grava na pasta de saída: o diagnóstico "
             u"dev/scripts/diagnostico/gerar_saida.sh foi cadastrado pela tela (diag_gerar_saida, só GFPREPROD), "
             u"rodado pelo admin e desativado no fim; o op.prod navegou e baixou como outra pessoa.",
    "CT-29": u"Caso novo do CR-020b a 020d, com o agente real: envio pela tela do op.hml para o GFPREPROD, entrega, "
             u"retrato, EXISTS, substituição com confirmação, subpasta recusada, 413 acima de 50 MiB e um ticket do "
             u"contar_linhas_arquivo que leu o arquivo enviado.",
    "CT-30": u"Caso novo do CR-019: o diagnóstico dev/scripts/diagnostico/pasta_trabalho.sh foi cadastrado pela tela "
             u"(diag_pasta_trabalho, só GFPREPROD), rodado e desativado no fim. O DEV tem [agent] script_work_dir ligado.",
})

_OBSERVACOES_1023R3 = [
    u"Terceira rodada do dia. O banco do DEV foi recriado no CR-020b (02 → 01 → 99): os registros das rodadas "
    u"anteriores não existem mais, e a massa desta rodada foi criada do zero pelas telas (marca %s)." % STAMP,
    u"Telas novas desde a rodada 2: Saídas (CR-020a, funcionalidade Baixar Saídas) e Entrada (CR-020d, Enviar "
    u"Arquivos), ambas concedidas no seed a ADMINISTRATOR, OPERATOR_PROD e OPERATOR_HML; o READ_ONLY recebe 403.",
    u"A entrada pela tela vai pelo banco: o agente grava o arquivo pelo helper put-input como o usuário de "
    u"execução e publica o retrato da pasta; o web nunca acessa o disco do agente.",
    u"O purge dos envios (CR-020e) não aparece nesta rodada: o purge.py não roda no DEV (purge_user vazio). A "
    u"etapa foi ensaiada no CR-020e contra o banco do DEV (conteúdos esvaziados e PURGE auditado).",
    u"Os dois scripts de diagnóstico (diag_gerar_saida e diag_pasta_trabalho) ficam cadastrados e inativos; Rodar "
    u"um script continua com os 14 utilitários do seed.",
    u"Cancelamento no agente real: o log não ganha a linha \"processo encerrado por cancelamento (SIGTERM)\", "
    u"que só existia na simulação do FAKE; o motivo aparece no Detalhe técnico (CANCELLED / CANCEL_USER).",
    u"Scripts PYTHON3 rodam com -I e saída em buffer: o log de um script Python aparece quando o buffer descarrega "
    u"(no fim, ou nunca, se o processo for cancelado). Scripts SH/BASH escrevem na hora.",
]

_AGENTE_PADRAO = (u"Agente iniciado com bin/sss-scheduler.sh e uma cópia do instance/config.ini do DEV com o mesmo "
                  u"agent_id (srv-linux-local-01), os mesmos ambientes e as mesmas pastas, acrescentando apenas "
                  u"interpreters = PYTHON3=/usr/bin/python3,BASH=/bin/bash,SH=/bin/sh (o padrão é vazio, e sem "
                  u"interpretadores o agente não pega tickets).")
_SENHAS_PADRAO = u"No CT-01 a senha do admin foi trocada pela tela para a senha escolhida pelo responsável pela homologação."

# Historico das rodadas (cada uma com o seed e as pastas da epoca); as novas herdam da anterior parecida.
RODADAS = {
    "20261022": {"commit": u"07e424f (encerramento do CR-016) mais as correções desta homologação, no mesmo commit "
                           u"deste documento",
                 "adaptacao": {}, "ressalva": _RESSALVA_1022, "defeitos": _DEFEITOS_1022,
                 "observacoes": _OBSERVACOES_1022},
    "20261023": {"commit": u"dedf93a (CR-017 concluído: 017a a 017d) mais o roteiro ajustado, no mesmo commit "
                           u"deste documento",
                 "adaptacao": _ADAPTACAO_1023,
                 "ressalva": dict((k, v) for k, v in _RESSALVA_1022.items() if k != "CT-05"),
                 "defeitos": [], "observacoes": _OBSERVACOES_1023},
    "20261023_r2": {"commit": u"d4cf9a9 (CR-018: 018a a 018d, 018f e 018g) e a mudança de pasta (b7ac268, "
                              u"bc3f31b), mais o roteiro ajustado, no mesmo commit deste documento",
                    "adaptacao": _ADAPTACAO_1023R2,
                    "ressalva": dict((k, v) for k, v in _RESSALVA_1022.items() if k != "CT-05"),
                    "defeitos": [], "observacoes": _OBSERVACOES_1023R2,
                    "agente": u"Agente iniciado com bin/sss-scheduler.sh e o config padrão do DEV "
                              u"(instance/config.ini, agent_id srv-linux-local-01), que já traz os interpretadores "
                              u"PYTHON3, BASH e SH (CR-018d).",
                    "senhas": u"O admin já estava com a senha escolhida pelo responsável pela homologação (rodada da "
                              u"manhã); no CT-01 a troca válida repetiu essa senha.",
                    "registros": u" Nesta rodada também: o perfil %s_P<hhmm> (inativo) e, no CT-27, a permissão Consultar "
                                 u"Tickets do OPERATOR_HML, a regex do caminho_arquivo e o arquivo do "
                                 u"contar_linhas_arquivo, todos desfeitos no próprio caso." % STAMP},
}
RODADAS["20261023_r3"] = {
    "commit": u"97c8687 (CR-020 concluído; CR-019 em aa7bc1f) mais o roteiro com o CT-28 a CT-30, no mesmo commit "
              u"deste documento",
    "adaptacao": _ADAPTACAO_1023R3,
    "ressalva": dict((k, v) for k, v in _RESSALVA_1022.items() if k != "CT-05"),
    "defeitos": [], "observacoes": _OBSERVACOES_1023R3,
    "agente": RODADAS["20261023_r2"]["agente"],
    "registros": u" Nesta rodada também: o perfil %s_P<hhmm> (inativo), os scripts de diagnóstico diag_gerar_saida "
                 u"e diag_pasta_trabalho (inativos), os envios da tela de Entrada e a subpasta tela_r3 na pasta de "
                 u"entrada do contar_linhas_arquivo no GFPREPROD." % STAMP,
}
RODADAS["20261024_r2"] = {
    "commit": u"479f54b (CR-021a a 021c: sem Alpine.js e sem gluon.current em modules/; correção da parada antes do "
              u"claim no scheduler) mais o roteiro ajustado e o bin/start_local.sh corrigido, no mesmo commit deste "
              u"documento",
    "adaptacao": dict(_ADAPTACAO_1023R3, **{
        "CT-01": ADAPTACAO["CT-01"] + u" O banco não foi recriado desde a rodada 3 de 23/10: o admin já estava com a "
                                      u"senha escolhida (SSS_ADMIN_START=new).",
    }),
    "ressalva": dict((k, v) for k, v in _RESSALVA_1022.items() if k != "CT-05"),
    "defeitos": [
        (u"Roteiro sem o botão Criar ticket",
         u"dev/others/homologation/tools/capture_evidence.js",
         u"O roteiro clicava em button[data-summary-trigger], gancho do JavaScript antigo que saiu com o Alpine "
         u"(CR-021b2). Na rodada 1 deste dia o modal de disparo não abriu, nenhum ticket foi criado e 48 verificações "
         u"falharam em cascata (227 OK).",
         u"Corrigido: o roteiro usa o contrato novo ([data-component=\"ticketTrigger\"] [data-action=\"open\"]) e o "
         u"test_frontend_components confere que todo [data-*] dos seletores do roteiro existe no HTML ou no JS. "
         u"Rodada 2: 283 OK, 0 falha."),
        (u"Servidor local do DEV não subia",
         u"bin/start_local.sh",
         u"O diagnóstico antes de subir ainda lia current.sss_cfg, que deixou de existir no CR-021c.",
         u"Corrigido: lê app_context.require_config(); o test_app_context confere que nenhum código lê o contexto "
         u"antigo."),
    ],
    "observacoes": [
        u"Segunda rodada do dia. A primeira (evidence_20261024) parou no botão Criar ticket do roteiro (ver "
        u"Defeitos); esta rodada repetiu todos os casos com a marca %s." % STAMP,
        u"Telas sem Alpine.js desde o CR-021b: os componentes são JavaScript próprio (static/js/app/dom.js), sem "
        u"expressão no HTML. Os textos, as classes e o comportamento das telas não mudaram; os casos de matriz, "
        u"homologação, parâmetros, regra de agendamento, disparo, log, Entrada e listas passaram sem ajuste de "
        u"resultado esperado.",
        u"O agente desta rodada já tem a correção da parada (479f54b): com o .stop ou o sinal, não faz claim nem "
        u"desdobro na volta seguinte.",
        u"Cancelamento no agente real: o log não ganha a linha \"processo encerrado por cancelamento (SIGTERM)\", "
        u"que só existia na simulação do FAKE; o motivo aparece no Detalhe técnico (CANCELLED / CANCEL_USER).",
    ],
    "agente": u"Agente iniciado com scripts/run_scheduler.py (Python 3.6.15 com o driver Oracle, modo thick) e o "
              u"config padrão do DEV (instance/config.ini, agent_id srv-linux-local-01, interpretadores PYTHON3, BASH "
              u"e SH); servidor web pelo bin/start_local.sh na porta 18000.",
    "senhas": u"O admin já estava com a senha escolhida pelo responsável pela homologação (rodada 3 de 23/10); no "
              u"CT-01 a troca válida repetiu essa senha.",
    "registros": RODADAS["20261023_r3"]["registros"].replace("tela_r3", "tela_r2"),
}
RODADAS["20261024_r4"] = {
    "commit": u"ee3b3a8 (CR-021e1: aplicação no servidor web próprio, sem web2py em execução) mais o CR-021e2 "
              u"(launchers, start_local/stop_local e a correção da raiz do endereço), no mesmo commit deste documento",
    "adaptacao": RODADAS["20261024_r2"]["adaptacao"],
    "ressalva": RODADAS["20261024_r2"]["ressalva"],
    "defeitos": [
        (u"Endereço raiz com 404",
         u"modules/web/routing.py e modules/web/app.py",
         u"Na rodada 3 deste dia (evidence_20261024_r3), o primeiro passo do CT-01 falhou: o servidor novo devolvia "
         u"404 em / e em /script_scheduling_service/, onde o web2py levava ao login. A faixa do ambiente também não "
         u"apareceu, porque a página era a de erro (281 OK, 2 falhas, todas no CT-01).",
         u"Corrigido: / responde 303 para /script_scheduling_service/, e a raiz da aplicação é default/index, como "
         u"no web2py (D4); testes novos em test_web_routing e test_web_app. Rodada 4: 283 OK, 0 falha."),
    ],
    "observacoes": [
        u"Quarta rodada do dia, a primeira com o servidor web próprio (scripts/run_web.py, CR-021e): o web2py não "
        u"roda mais a aplicação. A rodada 3 parou no endereço raiz (ver Defeitos); esta repetiu todos os casos com "
        u"a marca %s." % STAMP,
        u"Telas, textos e comportamento iguais aos do web2py: antes desta rodada, o HTML de 37 páginas foi comparado "
        u"com o do web2py para admin, op.prod e consulta (111 de 111 iguais, a única diferença documentada é a "
        u"vitrine de DEV).",
        u"Servidor web subido e parado pelo bin/start_local.sh e bin/stop_local.sh, que agora usam o "
        u"bin/sss-web.sh com o run_web.py (parada por SIGTERM, esperando as requisições em andamento).",
        u"Cancelamento no agente real: o log não ganha a linha \"processo encerrado por cancelamento (SIGTERM)\", "
        u"que só existia na simulação do FAKE; o motivo aparece no Detalhe técnico (CANCELLED / CANCEL_USER).",
    ],
    "agente": u"Agente iniciado com bin/sss-scheduler.sh (Python 3.6.15 com o driver Oracle) e o config padrão do DEV "
              u"(instance/config.ini, agent_id srv-linux-local-01, interpretadores PYTHON3, BASH e SH); servidor web "
              u"próprio pelo bin/start_local.sh na porta 18000; agente parado pelo bin/sss-stop.sh.",
    "senhas": RODADAS["20261024_r2"]["senhas"],
    "servidor_web": u"servidor web próprio (scripts/run_web.py)",
    "registros": RODADAS["20261023_r3"]["registros"].replace("tela_r3", "tela_r4"),
}
RODADAS["20261024_r6"] = {
    "commit": u"2377a5c (CR-021f1 a 021f3: web2py fora do repositório e do pacote) mais o CR-021f4 (documentação e o "
              u"roteiro corrigido), no mesmo commit deste documento",
    "adaptacao": RODADAS["20261024_r2"]["adaptacao"],
    "ressalva": RODADAS["20261024_r2"]["ressalva"],
    "defeitos": [
        (u"Roteiro lia a situação do ticket na página inteira",
         u"dev/others/homologation/tools/capture_evidence.js",
         u"Na rodada 5 deste dia (evidence_20261024_r5), o filtro pela situação Rodando do CT-06 saiu vazio (282 OK, "
         u"1 falha). O roteiro esperava o ticket longo \"rodando\" procurando a palavra na página inteira do detalhe, "
         u"mas a barra de etapas sempre tem \"Rodando\": o ticket ainda estava na fila quando o filtro rodou (o "
         u"agente o pegou 10 s depois). Defeito antigo do roteiro, que passava porque o agente costumava pegar o "
         u"ticket antes.",
         u"Corrigido: a situação é lida só do selo do visualizador de log ([data-ref=\"badgeLabel\"]). Rodada 6: "
         u"283 OK, 0 falha."),
    ],
    "observacoes": [
        u"Rodada final do CR-021, com o repositório já sem web2py (sem gluon/, web2py.py, anyserver.py e "
        u"routes.py): servidor web próprio (scripts/run_web.py) subido pelo bin/start_local.sh, agente real e Oracle. "
        u"Marca %s." % STAMP,
        u"Antes desta rodada, o pacote sem web2py foi gerado de uma cópia limpa e ensaiado em DEV (CR-021f3): "
        u"subida pelo bin/sss-web.sh, raiz, login, estáticos, cabeçalhos de segurança, origem estranha e parada.",
        u"Cancelamento no agente real: o log não ganha a linha \"processo encerrado por cancelamento (SIGTERM)\", "
        u"que só existia na simulação do FAKE; o motivo aparece no Detalhe técnico (CANCELLED / CANCEL_USER).",
    ],
    "agente": RODADAS["20261024_r4"]["agente"],
    "senhas": RODADAS["20261024_r2"]["senhas"],
    "servidor_web": u"servidor web próprio (scripts/run_web.py), sem web2py no repositório",
    "registros": RODADAS["20261023_r3"]["registros"].replace("tela_r3", "tela_r6"),
}
RODADAS["20261025_r2"] = {
    "commit": u"289247c (CR-022a: aplicação na raiz do repositório, sem web2py/ nem applications/) mais a correção "
              u"do roteiro, no mesmo commit deste documento",
    "adaptacao": RODADAS["20261024_r2"]["adaptacao"],
    "ressalva": RODADAS["20261024_r2"]["ressalva"],
    "defeitos": [
        (u"Roteiro reaproveitava o cadastro dos scripts de diagnóstico com o caminho antigo",
         u"dev/others/homologation/tools/capture_evidence.js",
         u"Na rodada 1 deste dia (evidence_20261025), os tickets do diag_gerar_saida e do diag_pasta_trabalho "
         u"terminaram em PRECHECK_FAILED (NOT_FOUND), com 275 OK e 8 falhas no CT-26 e no CT-30. Os dois scripts "
         u"foram cadastrados por rodadas anteriores com o caminho da pasta antiga do repositório "
         u"(.../DEV/web2py/applications/...), e o roteiro reativava o cadastro sem conferir o arquivo.",
         u"Corrigido: ao reaproveitar o cadastro, o roteiro grava pela tela o caminho atual do arquivo. Rodada 2: "
         u"283 OK, 0 falha."),
    ],
    "observacoes": [
        u"Rodada do CR-022a, com a aplicação na raiz do repositório e a pasta em "
        u"/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service: servidor web subido pelo bin/start_local.sh, "
        u"agente pelo bin/sss-scheduler.sh, Oracle. Marca %s." % STAMP,
        u"Antes desta rodada, o link /opt/automacoes/scripts/utilitarios foi refeito para a pasta nova e o pacote "
        u"foi gerado de uma cópia limpa do commit 289247c (só bin/ de produção e as pastas da aplicação).",
        RODADAS["20261024_r6"]["observacoes"][2],
    ],
    "agente": RODADAS["20261024_r4"]["agente"],
    "senhas": RODADAS["20261024_r2"]["senhas"],
    "servidor_web": u"servidor web próprio (scripts/run_web.py), aplicação na raiz do repositório",
    "registros": RODADAS["20261023_r3"]["registros"].replace("tela_r3", "tela_r2"),
}
RODADAS["20261025_r3"] = {
    "commit": u"c8874e9 (CR-022b3: pacote src/sss com as camadas config e core) mais o CR-022b4 (camadas platform e "
              u"persistence em src/sss), no mesmo commit deste documento",
    "adaptacao": RODADAS["20261024_r2"]["adaptacao"],
    "ressalva": RODADAS["20261024_r2"]["ressalva"],
    "defeitos": [],
    "observacoes": [
        u"Rodada do CR-022b4, depois de mover para o pacote src/sss as camadas config, core, platform e "
        u"persistence (conexão Oracle, repositórios Oracle e FAKE, primitivas de sistema operacional e o helper). "
        u"Servidor web pelo bin/start_local.sh, agente pelo bin/sss-scheduler.sh, Oracle. Marca %s." % STAMP,
        u"Antes desta rodada: suíte nas versões 3.6.0, 3.6.8 e 3.13.2 e bateria contra o Oracle real nos três "
        u"drivers; pacote gerado de cópia limpa, sem o FAKE.",
        u"Na primeira passada o navegador de captura (Chrome do Puppeteer) caiu no meio do CT-13 (\"Navigating "
        u"frame was detached\") e os casos seguintes não rodaram (\"Connection closed\"); falha da ferramenta, "
        u"não da aplicação. A execução foi retomada do CT-13 ao encerramento sobre o mesmo state.json, e os "
        u"resultados abaixo são os da retomada.",
        RODADAS["20261024_r6"]["observacoes"][2],
    ],
    "agente": RODADAS["20261024_r4"]["agente"],
    "senhas": RODADAS["20261024_r2"]["senhas"],
    "servidor_web": u"servidor web próprio (scripts/run_web.py), código em src/sss (CR-022b)",
    "registros": RODADAS["20261023_r3"]["registros"],
}
RODADAS["20261025_r4"] = {
    "commit": u"8e04490 (CR-022b4: camadas platform e persistence em src/sss) mais o CR-022b5 (camadas ui e "
              u"services em src/sss), no mesmo commit deste documento",
    "adaptacao": RODADAS["20261024_r2"]["adaptacao"],
    "ressalva": RODADAS["20261024_r2"]["ressalva"],
    "defeitos": [],
    "observacoes": [
        u"Rodada do CR-022b5, depois de mover para o pacote src/sss as camadas ui (catálogo de mensagens e menu) "
        u"e services (regras de negócio das telas e das ferramentas de operação), inclusive os imports feitos "
        u"dentro dos templates. Servidor web pelo bin/start_local.sh, agente pelo bin/sss-scheduler.sh, Oracle. "
        u"Marca %s." % STAMP,
        u"Antes desta rodada: suíte nas versões 3.6.0, 3.6.8 e 3.13.2 e bateria contra o Oracle real no 3.6.15 "
        u"(driver oracledb, modo Thick), com o agente do DEV parado; pacote gerado de cópia limpa, sem o FAKE.",
        RODADAS["20261024_r6"]["observacoes"][2],
    ],
    "agente": RODADAS["20261024_r4"]["agente"],
    "senhas": RODADAS["20261024_r2"]["senhas"],
    "servidor_web": u"servidor web próprio (scripts/run_web.py), código em src/sss (CR-022b)",
    "registros": RODADAS["20261023_r3"]["registros"],
}
RODADAS["20261025_r5"] = {
    "commit": u"8429a4c (CR-022b5: camadas ui e services em src/sss) mais o CR-022b6 (camada scheduler em "
              u"src/sss), no mesmo commit deste documento",
    "adaptacao": RODADAS["20261024_r2"]["adaptacao"],
    "ressalva": RODADAS["20261024_r2"]["ressalva"],
    "defeitos": [],
    "observacoes": [
        u"Rodada do CR-022b6, depois de mover para o pacote src/sss a camada scheduler (laço do agente, execução "
        u"dos scripts, ambiente do filho, envio do log, entrega da entrada, empacotamento da saída e desdobro da "
        u"agenda): o agente desta rodada executa os scripts pelo código movido. Servidor web pelo "
        u"bin/start_local.sh, agente pelo bin/sss-scheduler.sh, Oracle. Marca %s." % STAMP,
        RODADAS["20261025_r4"]["observacoes"][1],
        RODADAS["20261024_r6"]["observacoes"][2],
    ],
    "agente": RODADAS["20261024_r4"]["agente"],
    "senhas": RODADAS["20261024_r2"]["senhas"],
    "servidor_web": u"servidor web próprio (scripts/run_web.py), código em src/sss (CR-022b)",
    "registros": RODADAS["20261023_r3"]["registros"],
}
RODADAS["20261025_r6"] = {
    "commit": u"1775507 (CR-022b6: camada scheduler em src/sss) mais o CR-022b7 (camada web em src/sss), "
              u"no mesmo commit deste documento",
    "adaptacao": RODADAS["20261024_r2"]["adaptacao"],
    "ressalva": RODADAS["20261024_r2"]["ressalva"],
    "defeitos": [],
    "observacoes": [
        u"Rodada do CR-022b7, depois de mover para o pacote src/sss a camada web: núcleo (framework), montagem "
        u"(app), controllers, templates e arquivos estáticos. As URLs não mudaram; todas as telas e estáticos "
        u"desta rodada saem das pastas novas. Servidor web pelo bin/start_local.sh, agente pelo "
        u"bin/sss-scheduler.sh, Oracle. Marca %s." % STAMP,
        RODADAS["20261025_r4"]["observacoes"][1],
        RODADAS["20261024_r6"]["observacoes"][2],
    ],
    "agente": RODADAS["20261024_r4"]["agente"],
    "senhas": RODADAS["20261024_r2"]["senhas"],
    "servidor_web": u"servidor web próprio (scripts/run_web.py), código em src/sss (CR-022b)",
    "registros": RODADAS["20261023_r3"]["registros"],
}
RODADAS["20261025_r7"] = {
    "commit": u"a38d962 (CR-022b7: camada web em src/sss) mais o CR-022b8 (ferramentas de operação em sss.cli, "
              u"scripts/ como involucros e sem modules/), no mesmo commit deste documento",
    "adaptacao": RODADAS["20261024_r2"]["adaptacao"],
    "ressalva": RODADAS["20261024_r2"]["ressalva"],
    "defeitos": [],
    "observacoes": [
        u"Rodada do CR-022b8: o servidor web e o agente sobem pelos mesmos comandos (bin/start_local.sh e "
        u"bin/sss-scheduler.sh), agora pelos involucros de scripts/ que chamam o código em src/sss/cli; a pasta "
        u"modules/ saiu. Oracle. Marca %s." % STAMP,
        RODADAS["20261025_r4"]["observacoes"][1],
        RODADAS["20261024_r6"]["observacoes"][2],
    ],
    "agente": RODADAS["20261024_r4"]["agente"],
    "senhas": RODADAS["20261024_r2"]["senhas"],
    "servidor_web": u"servidor web próprio (scripts/run_web.py → sss.cli.run_web), código em src/sss (CR-022b)",
    "registros": RODADAS["20261023_r3"]["registros"],
}
RODADAS["20261025_r8"] = {
    "commit": u"f76563a (CR-022b9: pyproject.toml, 99 colunas e mypy estrito graduais) mais o CR-022b10 "
              u"(revisão da documentação e encerramento do CR-022b), no mesmo commit deste documento",
    "adaptacao": RODADAS["20261024_r2"]["adaptacao"],
    "ressalva": RODADAS["20261024_r2"]["ressalva"],
    "defeitos": [],
    "observacoes": [
        u"Rodada final do CR-022b (estrutura padrão): todo o código em src/sss, scripts/ só com os involucros, "
        u"portões de lint e de tipos com zero achados. Servidor web pelo bin/start_local.sh, agente pelo "
        u"bin/sss-scheduler.sh, Oracle. Marca %s." % STAMP,
        RODADAS["20261025_r4"]["observacoes"][1],
        RODADAS["20261024_r6"]["observacoes"][2],
    ],
    "agente": RODADAS["20261024_r4"]["agente"],
    "senhas": RODADAS["20261024_r2"]["senhas"],
    "servidor_web": u"servidor web próprio (scripts/run_web.py → sss.cli.run_web), código em src/sss (CR-022b)",
    "registros": RODADAS["20261023_r3"]["registros"],
}
RODADAS["20261025_r9"] = {
    "commit": u"29b9ebb (CR-023b: telas do caminho relativo e da pasta base) mais o CR-023c (seed e DEV com caminho "
              u"relativo, CT-31), no mesmo commit deste documento",
    "adaptacao": dict(RODADAS["20261024_r2"]["adaptacao"], **{
        "CT-01": ADAPTACAO["CT-01"] + u" As tabelas do DEV foram recriadas no CR-023a, então o admin voltou à senha "
                                      u"inicial.",
        "CT-31": u"Caso novo do CR-023: o painel de agentes mostra a pasta base do agente do DEV ([agent] "
                 u"script_base_dir = dev/scripts do repositório); o ticket do CT-05 (utilitarios/gerar_hash_arquivo.py, "
                 u"relativo) mostra o caminho executado; um diagnóstico com caminho relativo para arquivo ausente "
                 u"(diag_relativo_ausente, só GFPREPROD) termina em PRECHECK_FAILED (NOT_FOUND) e é desativado no fim.",
    }),
    "ressalva": RODADAS["20261024_r2"]["ressalva"],
    "defeitos": [],
    "observacoes": [
        u"Rodada do CR-023 (caminho relativo à pasta base do agente). As tabelas do DEV foram recriadas a pedido do "
        u"responsável (rollback do SSS e init_db): os registros das rodadas anteriores não existem mais, e o seed "
        u"cadastra os 14 scripts com caminho relativo (utilitarios/<arquivo>). Servidor web pelo bin/start_local.sh, "
        u"agente pelo bin/sss-scheduler.sh, Oracle. Marca %s." % STAMP,
        RODADAS["20261025_r4"]["observacoes"][1],
    ],
    "agente": RODADAS["20261024_r4"]["agente"],
    "senhas": u"Com as tabelas recriadas, o admin começou com a senha inicial documentada (DEPLOYMENT.md §5.3); "
              u"no CT-01 a troca válida usou a senha escolhida pelo responsável pela homologação.",
    "servidor_web": u"servidor web próprio (scripts/run_web.py → sss.cli.run_web), código em src/sss (CR-022b)",
    "seed_scripts": u"Scripts do seed e diagnósticos com caminho relativo (CR-023): utilitarios/<arquivo> e "
                    u"diagnostico/<arquivo>, resolvidos pelo agente na pasta base [agent] script_base_dir = dev/scripts "
                    u"do repositório.",
    "registros": RODADAS["20261023_r3"]["registros"],
}
RODADAS["20261026"] = {
    "commit": u"382e403 (CR-025b: telas do interpretador informado no disparo) mais o CR-025c (documentação com os "
              u"riscos e o CT-32), no mesmo commit deste documento",
    "adaptacao": dict(RODADAS["20261025_r9"]["adaptacao"], **{
        "CT-01": ADAPTACAO["CT-01"] + u" As tabelas do DEV foram recriadas no CR-025a, então o admin voltou à senha "
                                      u"inicial.",
        "CT-32": u"Caso novo do CR-025, com o agente real: diagnósticos dev/scripts/diagnostico/interp_*.* cadastrados "
                 u"pela tela (só GFPREPROD). Python definido no script com #! do Python 3.6 do pyenv; caminho completo "
                 u"do Python 3.13 do pyenv digitado no disparo; só o nome python3.12 (o do sistema, no PATH do agente); "
                 u"nome inexistente (INTERPRETER_NOT_FOUND) e shell definido no script sem #! (NO_SHEBANG). Detalhe com o "
                 u"interpretador informado e o usado, log com o interpretador que rodou e auditoria do disparo.",
    }),
    "ressalva": RODADAS["20261024_r2"]["ressalva"],
    "defeitos": [],
    "observacoes": [
        u"Rodada do CR-025 (interpretador informado no disparo e opções \"definido no script\"). As tabelas do DEV "
        u"foram recriadas a pedido do responsável; o agente do DEV tem PYTHON3, PYTHON (Python 3.6 do pyenv), BASH "
        u"e SH em [agent] interpreters. Servidor web pelo bin/start_local.sh, agente pelo bin/sss-scheduler.sh, "
        u"Oracle. Marca %s." % STAMP,
        u"Risco aceito pelo responsável pelo produto (README §8.5): quem pode disparar escolhe o executável que roda "
        u"o script; o digitado e o usado ficam no ticket e na auditoria.",
        u"Na primeira passada, a verificação da auditoria do CT-32 falhou: o detalhe longo fica recolhido em \"ver "
        u"mais\" e o roteiro lia só o texto visível (a linha estava gravada certa no banco). O roteiro passou a ler o "
        u"detalhe completo e o CT-32 foi rodado de novo; os resultados abaixo são os da segunda passada.",
    ],
    "agente": RODADAS["20261024_r4"]["agente"],
    "senhas": RODADAS["20261025_r9"]["senhas"],
    "servidor_web": RODADAS["20261025_r9"]["servidor_web"],
    "seed_scripts": RODADAS["20261025_r9"]["seed_scripts"],
    "registros": RODADAS["20261023_r3"]["registros"],
}
RODADAS["20261026_r2"] = dict(RODADAS["20261026"], **{
    "commit": u"a8d122e (CR-025c) mais o CR-025d (correções da revisão independente da documentação), no mesmo "
              u"commit deste documento",
    "adaptacao": dict(RODADAS["20261026"]["adaptacao"], **{
        "CT-01": ADAPTACAO["CT-01"] + u" O banco não foi recriado desde a rodada de 26/10: o admin já estava com a "
                                      u"senha escolhida (SSS_ADMIN_START=new).",
        "CT-32": RODADAS["20261026"]["adaptacao"]["CT-32"] + (
            u" No CR-025d entraram mais dois casos: Python definido no script com #!/usr/bin/env python3 (o -E -s "
            u"passou para depois do python3, porque o env não aceita -E) e o Python de um virtualenv digitado no "
            u"disparo (~/.sss_homolog_venv/bin/python3, um link), executado sem resolver o link: o log mostra o "
            u"prefixo do venv."),
    }),
    "observacoes": [
        u"Rodada do CR-025d. A revisão independente da documentação contra o código achou três defeitos de código, "
        u"corrigidos antes desta rodada: #!/usr/bin/env python3 no Python definido no script falhava (env -E); a "
        u"fila sem atendente acusava os \"definido no script\" como sem agente; o interpretador digitado era "
        u"executado pelo caminho real, e o Python de um virtualenv perdia o venv. Marca %s." % STAMP,
        u"Risco aceito pelo responsável pelo produto (README §8.5): quem pode disparar escolhe o executável que roda "
        u"o script; o digitado fica no snapshot e na auditoria do disparo, o usado no ticket.",
    ],
})
RODADAS["20261026_r4"] = dict(RODADAS["20261026"], **{
    "commit": u"dev/others (b911942) mais o CR-026 (ef6d90e: config simplificado e interpretador so no cadastro) "
              u"e a documentacao do CR-026d, no mesmo commit deste documento",
    "adaptacao": dict(RODADAS["20261026"]["adaptacao"], **{
        "CT-01": ADAPTACAO["CT-01"] + u" As tabelas do DEV foram recriadas no CR-026a, e a rodada r3 (incompleta, "
                                      u"ver as observações) já tinha trocado a senha: o admin começou com a senha "
                                      u"escolhida (SSS_ADMIN_START=new).",
        "CT-20": u"CR-026: o cartão do agente não tem mais lista de interpretadores; a verificação passou a conferir "
                 u"a pasta base dos scripts.",
        "CT-32": (u"Refeito no CR-026, com o agente real: cadastro com os quatro nomes (python3, python, bash, sh); "
                  u"diagnósticos dev/scripts/diagnostico/interp_*.* cadastrados pela tela (só GFPREPROD). #! do Python "
                  u"3.6 sem nada digitado; sem #!, o caminho do Python 3.13 digitado, só o nome python3.12, um nome "
                  u"inexistente (INTERPRETER_NOT_FOUND) e o Python de um virtualenv; sem #! e sem digitado, o "
                  u"cadastro (sh); #!/usr/bin/env python3; o #! vencendo o digitado; e o #! inexistente ignorado, com "
                  u"a linha [SSS] no log. Detalhe com o cadastrado, o informado e o usado; auditoria do disparo."),
    }),
    "observacoes": [
        u"Rodada do CR-026d (config simplificado e interpretador só no cadastro). As tabelas do DEV foram recriadas "
        u"no CR-026a; o config.ini do DEV ficou só com as chaves obrigatórias e as que fogem do padrão, sem "
        u"[agent] interpreters. Marca %s." % STAMP,
        u"A rodada r3 do mesmo dia ficou incompleta: a massa de teste (input/ na raiz) não existia mais, e o config.ini "
        u"do DEV tinha passado a usar outro agent_id e as pastas dev/input e dev/work. O roteiro passou a ler o "
        u"agent_id e as pastas do config.ini, a massa passou a ser gerada por tools/gerar_massa.py no input_dir (lote "
        u"de 4,5 GB para o ticket longo) e a rodada foi refeita como r4.",
        u"Risco aceito pelo responsável pelo produto (README §8.5): quem dispara escolhe o executável quando o "
        u"script não tem #! válido, e o #! vence o digitado.",
    ],
})
RODADAS["20261027"] = dict(RODADAS["20261026_r4"], **{
    "commit": u"a1c94fb (CR-027a: o interpretador digitado vence o #!) mais o roteiro do CR-027b, no mesmo commit "
              u"deste documento",
    "adaptacao": dict(RODADAS["20261026_r4"]["adaptacao"], **{
        "CT-01": ADAPTACAO["CT-01"] + u" O banco não foi recriado desde o CR-026a: o admin já estava com a senha "
                                      u"escolhida (SSS_ADMIN_START=new).",
        "CT-32": (u"Ajustado no CR-027: ajudas do cadastro e do disparo com a ordem nova (disparo, #!, cadastro); o "
                  u"nome digitado inexistente é pulado e vale o cadastro, com a linha [SSS] no log; o caminho do "
                  u"Python 3.13 digitado vence o #! do Python 3.6. Os demais casos do CR-026 continuam (#! sem "
                  u"digitado, só o nome, virtualenv, #!/usr/bin/env, #! inexistente, cadastro sh). A troca python "
                  u"<-> python3 do cadastro não é reproduzível neste servidor (tem os dois) e fica coberta pelos "
                  u"testes automatizados."),
    }),
    "observacoes": [
        u"Rodada do CR-027b (o interpretador digitado vence o #!; quem não existe é pulado; python <-> python3 no "
        u"cadastro). Marca %s." % STAMP,
        u"Risco aceito pelo responsável pelo produto (README §8.5): quem dispara escolhe o executável, e o digitado "
        u"vence o #!.",
        u"Depois da rodada completa, a revisão independente do CR-027b pediu o caso \"digitado inexistente cai para o "
        u"#!\" e o responsável decidiu gravar as tentativas também quando nenhum interpretador existe. O agente foi "
        u"reiniciado com esse código e o CT-32 foi rodado de novo, já com o caso novo; os resultados do CT-32 são os "
        u"dessa segunda passada.",
    ],
})
RODADAS["20261027_r2"] = dict(RODADAS["20261027"], **{
    "commit": u"a659169 (CR-028b) mais o CR-028c (estrutura por processo, helper_path, faixa pelo <TIPO>), no "
              u"mesmo commit deste documento",
    "observacoes": [
        u"Rodada do CR-028c: DEV na estrutura por processo (instance/web0001 e instance/agente0001, dados em "
        u"var/web0001 e var/agente0001), web e agente subidos pelo nome. Marca %s." % STAMP,
        u"A faixa de ambiente e o rodapé mostram o <TIPO> da pasta acima da raiz (DEV), e não o sss_env "
        u"(CR-028, D12).",
        u"O banco não foi recriado: o admin já estava com a senha escolhida (SSS_ADMIN_START=new).",
    ],
})
RODADAS["20261028"] = dict(RODADAS["20261027_r2"], **{
    "commit": u"5205959 (CR-032a a 032d2 e D19) mais as correções da revisão independente do 032d3, no mesmo "
              u"commit deste documento",
    "observacoes": [
        u"Rodada do CR-032 (032d3): sem sss_env (DEV e PROD com o mesmo comportamento), sem usuário de execução, "
        u"sudo nem helper (os scripts rodam com a conta do agente), sem papel monitor, um secrets.cfg e um "
        u"common.ini por servidor e as pastas criadas na subida. Marca %s." % STAMP,
        u"O DEV mostra [DEV] no título da aba e o cabeçalho em outra cor; web e agente registram na subida o "
        u"ambiente da instalação e de onde veio o [oracle] (instance/common.ini).",
        u"Web e agente subidos pelo bin/sss-keepalive.sh (web em 127.0.0.1:18000).",
        u"O banco não foi recriado: o admin já estava com a senha escolhida (SSS_ADMIN_START=new).",
        u"Uma primeira passada no mesmo dia saiu com a data padrão antiga do roteiro (20261023) e foi refeita; os "
        u"registros HOMOLOG_20261023_1308 que ela criou ficam no DEV como evidência inativa.",
    ],
})
RODADAS["20261028_r2"] = dict(RODADAS["20261028"], **{
    "commit": u"5c0383d (CR-032e) instalado pelo pacote em /portaloptrib/TESHUVA/SSS/PROD, mais o roteiro do "
              u"CR-033 no mesmo commit deste documento",
    "instalacao": u"PROD",
    "endereco": u"127.0.0.1:18100",
    "nome_agente": u"agente0001",
    "python": u"3.6.0",
    "web": u"Servidor web do PROD subido pelo bin/sss-keepalive.sh web0001:18100 (Python 3.6.0), com o "
           u"[oracle] do instance/common.ini do PROD (o mesmo banco do DEV).",
    "agente": u"Agente agente0001 do PROD subido pelo mesmo keepalive, com o config.ini do modelo do pacote "
              u"(instance/exemplos/) e os ambientes do DEV; sem [agent] interpreters (procura no PATH do terminal "
              u"que o subiu) e sem script_base_dir (pasta base padrão scripts_ambiente/).",
    "seed_scripts": u"Scripts do seed: cadastrados com caminho relativo (utilitarios/<arquivo>, CR-023), "
                    u"resolvidos na pasta base scripts_ambiente/ do PROD, que recebeu uma cópia do dev/scripts do "
                    u"repositório.",
    "defeitos": [
        (u"Roteiro: CT-30 esperava a pasta do HOME no singular", u"capture_evidence.js (CT-30)",
         u"Expectativa work/ticket_<n>/exec anterior ao CR-032e (pastas no plural); o agente gravou "
         u"works/ticket_<n>/exec, que é o correto.",
         u"Corrigido no roteiro; CT-30 repetido em 29/10/2026 com 4/4 OK. Não é defeito do produto."),
    ],
    "observacoes": [
        u"Rodada do CR-033: primeira homologação no PROD, instalado pelo pacote de implantação (DEPLOYMENT §3 e "
        u"§4.0), com o mesmo banco do DEV (decisão D1 A: os mesmos nomes web0001 e agente0001, com o DEV parado "
        u"durante toda a rodada). Marca %s." % STAMP,
        u"O PROD não mostra a faixa de ambiente nem o [DEV] no título; o rodapé diz \"Ambiente PROD\". Web e agente "
        u"registram na subida \"ambiente da instalacao: PROD\".",
        u"Web e agente subidos pelo bin/sss-keepalive.sh (web em 127.0.0.1:18100). Scripts de exemplo copiados do "
        u"dev/scripts do repositório para scripts_ambiente/ (a pasta base padrão); massa de teste gerada pelo "
        u"gerar_massa.py no var/agente0001/inputs do PROD.",
        u"O banco não foi recriado: o admin já estava com a senha escolhida (SSS_ADMIN_START=new).",
        u"A rodada completa rodou em 28/10/2026; o CT-30 foi repetido em 29/10/2026, depois da correção do roteiro "
        u"e de subir de novo o web e o agente pelo keepalive (a máquina tinha reiniciado e, sem crontab, nada os "
        u"subiu sozinho). Os resultados do CT-30 são os dessa segunda passada.",
    ],
})
RODADAS["20261029"] = dict(RODADAS["20261028_r2"], **{
    "commit": u"e0030e7 (CR-034) instalado no PROD pelo sss-update.sh, sobre o 5c0383d, com ensaio do retorno "
              u"(CR-035); o roteiro e o documento no mesmo commit deste documento",
    "web": u"Servidor web do PROD subido pelo bin/sss-keepalive.sh web0001:18100 (Python 3.6.0) depois da "
           u"atualização pelo bin/sss-update.sh, com o [oracle] do instance/common.ini do PROD (o mesmo banco do DEV).",
    "defeitos": [],
    "observacoes": [
        u"Rodada do CR-035: PROD atualizado no lugar pelo bin/sss-update.sh (DEPLOYMENT §18.1), de 5c0383d para "
        u"e0030e7 (CR-033 e CR-034), com o retorno ensaiado (volta ao 5c0383d e reaplicação); instance/ e "
        u"scripts_ambiente/ idênticos depois das três trocas. Marca %s." % STAMP,
        u"Mesmo banco do DEV, com os mesmos nomes web0001 e agente0001 e o DEV parado durante toda a rodada "
        u"(CR-033, D1 A).",
        u"O PROD não mostra a faixa de ambiente nem o [DEV] no título; o rodapé diz \"Ambiente PROD\". O "
        u"check_env.py --name do PROD conectou ao banco (CR-034, D6).",
        u"O banco não foi recriado: o admin já estava com a senha escolhida (SSS_ADMIN_START=new).",
    ],
})
RODADAS["20261029_r3"] = dict(RODADAS["20261028"], **{
    "commit": u"a485163 (CR-037b) mais o CR-037c (documentação e CT-33), no mesmo commit deste documento",
    "defeitos": [
        (u"Auditoria do envio substituído: a marca ficava fora do resumo da lista", u"files_service (CR-037)",
         u"A lista da auditoria mostra só os 80 primeiros caracteres do detalhe; o sha256 longo empurrava "
         u"\"substituído\" para o \"ver mais\".",
         u"Corrigido: \"substituído:\" no início e o sha256 no fim; CT-33 repetido com 19/19 OK."),
    ],
    "observacoes": [
        u"Rodada do CR-037 no DEV, já no prefixo ssdev_ (esquema recriado pelo init_db no 037a, com o seed "
        u"de 14 funcionalidades): o admin começou com a senha inicial do seed, trocada no CT-01. Marca %s." % STAMP,
        u"CT-33 novo: Pasta de Arquivos (CR-037), com o envio para inputs, a substituição confirmada, o "
        u"script de diagnóstico lendo SSS_FILES_INPUTS_DIR e gravando em SSS_FILES_OUTPUTS_DIR, o download "
        u"de um arquivo e da pasta em zip, a recusa do perfil consulta e a auditoria; nada vai ao banco.",
        u"A rodada completa teve 351/352: a única falha foi a do defeito acima. Depois da correção, o web "
        u"foi reiniciado e o CT-33 repetido (os resultados do CT-33 são os dessa passada).",
        u"Web e agente do DEV subidos pelo bin/sss-keepalive.sh (web em 127.0.0.1:18000); o PROD ficou "
        u"parado.",
        u"Depois das correções do batimento código x documentação (link em files/<ambiente>, limite do "
        u"corpo só logado, \"substituído\" só quando havia arquivo, auditoria que falha), o web foi "
        u"reiniciado e o CT-33 repetido de novo, com 19/19 OK.",
    ],
})
RODADAS["20261029_r4"] = dict(RODADAS["20261029"], **{
    "commit": u"3b56cbd (CR-037c) instalado no PROD pelo sss-update.sh, sobre o e0030e7, com os MERGE das "
              u"funcionalidades novas no tbsss_ (CR-038); o roteiro no mesmo commit deste documento",
    "defeitos": [
        (u"Roteiro: CT-33 procurava o sha256 só no texto visível da auditoria", u"capture_evidence.js (CT-33)",
         u"Desde a correção do CR-037c o sha256 fica no fim do detalhe, além dos 80 caracteres da lista "
         u"(no \"ver mais\").",
         u"O roteiro abre o detalhe antes de conferir; CT-33 repetido com 19/19 OK. Não é defeito do produto."),
    ],
    "observacoes": [
        u"Rodada do CR-038: PROD atualizado de e0030e7 para 3b56cbd (CR-036 e CR-037), nas tabelas do PROD "
        u"(tbsss_); o catálogo recebeu só os 8 MERGE das funcionalidades FILES_UPLOAD e FILES_DOWNLOAD e das "
        u"marcas nos perfis, sem init_db. Marca %s." % STAMP,
        u"CT-33 (Pasta de Arquivos) no PROD, com o diagnostico/pasta_arquivos.sh copiado para "
        u"scripts_ambiente/. O conteúdo ficou em var/agente0001/files do PROD; o banco guardou só a auditoria.",
        u"A rodada completa teve 351/352: a única falha foi a do roteiro acima; o CT-33 foi repetido.",
        u"O banco não foi recriado: o admin já estava com a senha escolhida (SSS_ADMIN_START=new).",
    ],
})
RODADAS["20261029_r5"] = dict(RODADAS["20261029_r3"], **{
    "commit": u"9b22a91 (CR-038) mais o ajuste do roteiro para um agente por ambiente, no mesmo commit deste "
              u"documento",
    "nome_agente": u"agente0001 a agente0005 (um por ambiente)",
    "ressalva": dict(RODADAS["20261029_r3"]["ressalva"], **{
        "CT-20": u"Estados Atrasado/Em risco/Offline e quadros de atenção não reproduzíveis com os cinco agentes "
                 u"saudáveis (um por ambiente)."}),
    "defeitos": [
        (u"Roteiro: dependia de um agente só", u"capture_evidence.js (CT-20, CT-23, CT-33)",
         u"CT-23 esperava o agente0001 no ticket do CLONE2, que agora é do agente0002; CT-33 esperava 1 arquivo "
         u"copiado, mas a pasta inputs é permanente e tinha o da rodada anterior; a nota do CT-20 dizia agente único.",
         u"O roteiro lê o agente de cada ambiente em instance/*/config.ini e conta os arquivos de inputs; CT-23 e "
         u"CT-33 repetidos (24/24). Não é defeito do produto."),
    ],
    "observacoes": [
        u"Primeira rodada do DEV com um agente por ambiente: agente0001 = GFPREPROD, agente0002 = CLONE2, "
        u"agente0003 = CLONE1, agente0004 = CLONE6 e agente0005 = CLONE7, todos subidos pelo bin/sss-keepalive.sh "
        u"(healthy_agents=5). Marca %s." % STAMP,
        u"A rodada completa teve 349/351: as duas falhas eram do roteiro (acima). Depois do ajuste, CT-23, CT-33 "
        u"e CT-20 foram repetidos.",
        u"O banco não foi recriado: o admin já estava com a senha escolhida (SSS_ADMIN_START=new).",
    ],
})
RODADAS["20261029_r6"] = dict(RODADAS["20261029_r4"], **{
    "commit": u"3b56cbd (CR-037c) no PROD, agora com um agente por ambiente (CR-039, só configuração); o roteiro "
              u"no mesmo commit deste documento",
    "nome_agente": u"agente0001 a agente0005 (um por ambiente)",
    "ressalva": dict(RODADAS["20261029_r4"]["ressalva"], **{
        "CT-20": RODADAS["20261029_r5"]["ressalva"]["CT-20"]}),
    "defeitos": [],
    "observacoes": [
        u"Rodada do CR-039: PROD com um agente por ambiente, como o DEV: agente0001 = GFPREPROD, agente0002 = "
        u"CLONE2, agente0003 = CLONE1, agente0004 = CLONE6 e agente0005 = CLONE7, todos subidos pelo "
        u"bin/sss-keepalive.sh (healthy_agents=5). Marca %s." % STAMP,
        u"No tbsss_tickets, cada ticket da rodada rodou no agente do seu ambiente (GFPREPROD no agente0001, "
        u"CLONE2 no agente0002, CLONE6 no agente0004); os sem agente são os cancelados antes do claim.",
        u"Rodada completa sem falha: 353/353 (o CT-01 tem no PROD a conferência do rodapé, que o DEV não tem).",
        u"O banco não foi recriado: o admin já estava com a senha escolhida (SSS_ADMIN_START=new).",
    ],
})
RODADAS["20261030_r2"] = dict(RODADAS["20261029_r5"], **{
    "commit": u"78fcd99 (PATH do filho com a pasta do Python do agente, decisao 13 A) instalado no DEV do servidor "
              u"brtlvlty3067sl pelo sss-update.sh; o roteiro remoto no mesmo commit",
    "instalacao": u"DEV do servidor brtlvlty3067sl (CentOS 6), prefixo s3dev_",
    "endereco": u"127.0.0.1:18000 no 3067, pelo túnel do bastion",
    "python": u"3.8.5 (Sparta)",
    "web": u"Servidor web do DEV do 3067 subido pelo bin/sss-keepalive.sh web0001:18000 (Python 3.8.5 do Sparta, "
           u"driver cx_Oracle com o cliente 12.2), acessado desta máquina pelo túnel do bastion "
           u"(dev/others/notas/sss-tunel-3067).",
    "agente": u"Agentes agente0001 a agente0005 do 3067 (um por ambiente), subidos pelo bin/sss-keepalive.sh, com "
              u"os avisos de locale (en_US.utf8 no lugar do C.UTF-8), de cliente 12.2 e de falta do call_timeout.",
    "seed_scripts": u"Scripts do seed em scripts_ambiente/utilitarios (0444/0555) e os de diagnóstico em "
                    u"scripts_ambiente/diagnostico, com o #! do interp_py36.py apontando para o Python 3.8.5 do Sparta.",
    "defeitos": [
        (u"Agente caía com locale -a em Latin-1", u"posix._run_short",
         u"No CentOS 6 o locale -a lista nomes em Latin-1 (bokm\u00e5l): UnicodeDecodeError na subida.",
         u"Saída lida em bytes e decodificada com substituição (37a1811)."),
        (u"Agente recusava a subida sem C.UTF-8", u"scheduler_loop / posix.pick_child_locale",
         u"O child_locale fixo C.UTF-8 não existe no CentOS 6.", u"Locale substituto com WARNING (decisão 9 B, 4b2f535)."),
        (u"Cliente Oracle 12.2 recusado", u"db_conn", u"Exigia o Instant Client 19.",
         u"Outra versão só avisa (decisão 10 A, 2a9b6fe)."),
        (u"DPI-1050 na conexão com cliente 12.2", u"db_conn.configure_session",
         u"O call_timeout exige cliente 18.1+; o hasattr já levantava o erro.",
         u"Sessão sem call_timeout, com WARNING (decisão 11 B, 5543c31 e 724203d)."),
        (u"#!/usr/bin/env python3 sem python3 no PATH do filho", u"env_builder",
         u"A rodada 1 deste servidor teve 12 falhas: os utilitários Python do seed caíam com "
         u"env: python3: No such file (o filho rodava com PATH=/usr/bin:/bin e o 3067 não tem /usr/bin/python3).",
         u"PATH do filho com a pasta do Python do agente no fim (decisão 13 A, 78fcd99)."),
    ],
    "observacoes": [
        u"Primeira homologação fora da máquina de desenvolvimento: o DEV do servidor brtlvlty3067sl (CentOS 6, "
        u"Python 3.8.5 do Sparta, cliente Oracle 12.2), instalado pelo roteiro docs/DEPLOYMENT-SERVER.md. O "
        u"roteiro rodou nesta máquina, com o navegador pelo túnel e o disco do servidor lido por ssh "
        u"(SSS_REMOTE_HOST e SSS_REMOTE_JUMP). Marca %s." % STAMP,
        u"CT-32 com os interpretadores do 3067: #! do Python 3.8.5 do Sparta, digitado /usr/bin/python2.6, "
        u"nome python3.8 e o virtualenv ~/.sss_homolog_venv; o #!/usr/bin/env python3 acha o Python do agente.",
        u"Massa reduzida: lote de 2 GB (o /portaloptrib tinha 7,4 GB livres), gerada no próprio servidor.",
        u"A rodada 2 teve 350/352: a MASSA e o CT-04 contaram um script a mais (diag_pasta_arquivos, que a "
        u"rodada 1 deixou ativo ao parar no CT-33 por uma falha de conexão do ssh). O CT-33 da rodada 2 o "
        u"desativou; a MASSA e o CT-04 foram repetidos (11/11 e 8/8).",
        u"O admin começou na senha inicial do seed na rodada 1 (trocada no CT-01) e na senha escolhida na rodada 2 "
        u"(SSS_ADMIN_START=new).",
    ],
})
RODADAS["20261030_r3"] = dict(RODADAS["20261030_r2"], **{
    "commit": u"97d7352 (Python dinâmico: keepalive e sss-update pelo executável do PYTHON, locale -a pelo PATH, "
              u"aviso de python 2) instalado no DEV do brtlvlty3067sl pelo sss-update.sh; crontab instalado",
    "defeitos": [
        (u"Roteiro: espera fixa de 1,5 s na confirmação do CT-32", u"capture_evidence.js (CT-32)",
         u"Pelo túnel do servidor remoto, a mensagem de formato inválido do interpretador às vezes chegava depois "
         u"da espera fixa.",
         u"O roteiro espera pela mensagem (até 10 s); CT-32 repetido com 41/41 OK. Não é defeito do produto."),
    ],
    "observacoes": [
        u"Rodada com o código de 97d7352 e o crontab de cada tipo instalado (passo 14 do DEPLOYMENT-SERVER): o "
        u"keepalive passou a cada 5 minutos durante a rodada sem subir nada em dobro, e o health.txt ficou com "
        u"SSS OK na primeira linha (avisos no health.err). Marca %s." % STAMP,
        u"Na subida, os agentes registram python -> /usr/bin/python (2.6.6) e python3 -> Python 3.8.5 do Sparta, "
        u"com o WARNING para cadastrar scripts Python 3 como python3.",
        u"A rodada completa teve 351/352: a única falha foi a do roteiro acima; o CT-32 foi repetido "
        u"(os resultados do CT-32 são os dessa passada).",
        u"O admin já estava com a senha escolhida (SSS_ADMIN_START=new); massa de 2 GB mantida no servidor.",
    ],
})
RODADAS["20261030_r4"] = dict(RODADAS["20261030_r3"], **{
    "commit": u"6d19438 (batimento docs x codigo de 30/10: nome logico da constraint, --admin-login, generate_sql, "
              u"cron install, log do init_db; SQL so ASCII da decisao 16 A) instalado no DEV do brtlvlty3067sl pelo "
              u"sss-update.sh (pacote 2610301500); o roteiro com a conferencia do nome repetido em 52a9cf8",
    "defeitos": [],
    "observacoes": [
        u"Rodada depois do batimento docs x codigo de 30/10 e do esquema s3dev_ refeito pela decisao 17 B (02, 01 e "
        u"99 com o SQL so ASCII): os textos do seed aparecem com acento certo na tela. Marca %s." % STAMP,
        u"CT-11 com a verificacao nova do batimento A1: gravar de novo o ambiente recem-criado mostra \u201cJa existe "
        u"um ambiente com este nome.\u201d, com a constraint uk_s3dev_env_name do banco traduzida pelo nome logico.",
        u"Rodada completa sem repeticao: 356/356 na primeira passada.",
        u"O admin comecou na senha inicial do seed (banco refeito), trocou no CT-01 e voltou a ela no encerramento "
        u"(SSS_ADMIN_RESET=seed, decisao 15); massa de 2 GB mantida no servidor.",
    ],
})

RODADAS["20261107_r3"] = dict(RODADAS["20261029_r5"], **{
    "commit": u"a9ecb89 (revisao docs x codigo, passos 1 a 4: prefixo fixo tbsdev_/tbsprd_, perfis ADMINISTRADOR/"
              u"OPERADOR/CONSULTA, quadro Quem pode rodar retirado, env_label pelo install_env) no DEV desta maquina",
    "massa_propria": True,
    "ressalva": dict(RODADAS["20261029_r5"]["ressalva"], **{
        "CT-24": u"Perfil do seed alterado fora da aplicacao: no tbsdev_ os perfis ADMINISTRADOR e CONSULTA foram "
                 u"renomeados por SQL direto em 06/11/2026 (updated_by = SYSTEM:migration, sem auditoria). A "
                 u"verificacao aponta o dado corretamente; o codigo nao tem defeito (decisao do responsavel)."}),
    "defeitos": [],
    "observacoes": [
        u"Primeira rodada com a massa propria do roteiro (PREPARO: perfil HOMOLOG_RESTRITO e usuario "
        u"homolog.restrito) e o seed novo, no prefixo tbsdev_ do GFPR. Marca %s." % STAMP,
        u"O 3067 ficou no ar: roda o pacote 2610301500 (anterior ao a75e3c1, prefixos s3dev_/s3prd_), sem colisao "
        u"com o tbsdev_ desta rodada.",
        u"362/363: a unica falha e o CT-24 (perfil do seed alterado por SQL direto em 06/11), registrada como achado "
        u"de dado. As rodadas 1 e 2 do dia nao valem (ferramenta com o botao antigo do cartao; queda do tunel do "
        u"GFPR, ORA-12541).",
        u"O admin comecou na senha escolhida da rodada anterior (SSS_ADMIN_START=new).",
    ],
})

RODADAS["20261107_r4"] = dict(RODADAS["20261029_r6"], **{
    "commit": u"a9ecb89 empacotado pelo make package-local (BUILD 2611071331) e instalado em "
              u"/portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service pelo roteiro do DEPLOYMENT (paragrafos 3 e "
              u"4.0); esquema tbsprd_ novo, criado pelo 01_deploy e conferido pelo 99_validate",
    "massa_propria": True,
    "defeitos": [],
    "observacoes": [
        u"Ensaio de PROD com o prefixo fixo tbsprd_ (a75e3c1) e o seed novo, com o DEV desta maquina parado (CR-033, "
        u"D1) e web na porta 18100. Marca %s." % STAMP,
        u"Falha de ambiente na primeira passada: o pacote leva so scripts_ambiente/utilitarios/, e a pasta "
        u"diagnostico/ dos CT-28 a CT-33 nao existia na raiz. Corrigido o ambiente (copia da diagnostico/ com os "
        u"modos de so leitura, passo novo no runbook 3.2) e repetidos os CT-28 a CT-33; o CT-29 repetido junto, "
        u"sem necessidade, recusou o arquivo ja entregue e foi repetido de novo depois de tirar o arquivo da pasta.",
        u"Resultado consolidado: 365/365 (o CT-24 passa no esquema novo; no tbsdev_ ele aponta o perfil do seed "
        u"alterado por SQL direto em 06/11).",
        u"O admin comecou na senha inicial do seed (esquema novo). Ao final, o tbsprd_ e recriado vazio "
        u"(02, 01 e 99) para o PROD do 3067 nascer limpo (decisao do responsavel).",
    ],
})

RODADAS["20261207"] = dict(RODADAS["20261030_r4"], **{
    "commit": u"b240a66 (implantacao manual DEV/PROD no 3067 com prefixo fixo tbsdev_/tbsprd_, perfis "
              u"ADMINISTRADOR/OPERADOR/CONSULTA, driver_mode=cx_oracle e isolamento em instance/env.sh; "
              u"pacote 2612071022)",
    "instalacao": u"DEV do servidor brtlvlty3067sl (CentOS 6), prefixo fixo tbsdev_",
    "endereco": u"127.0.0.1:18000 no 3067, via tunel SSH em duas pernas pelo bastion Clone 7 (10.238.10.109 -> 10.129.164.55)",
    "web": u"Servidor web do DEV do 3067 subido pelo bin/sss-ctl.sh / bin/sss-keepalive.sh web0001:18000 "
           u"(Python 3.8.5 do Sparta, driver_mode=cx_oracle fixado em instance/common.ini com cliente 12.2, "
           u"variaveis de runtime em instance/env.sh com locale en_US.utf8), acessado desta maquina via "
           u"tunel SSH em duas pernas pelo bastion Clone 7 (10.238.10.109).",
    "agente": u"Agentes agente0001 a agente0005 do 3067 (um por ambiente: GFPREPROD, CLONE2, CLONE1, CLONE6, "
              u"CLONE7), subidos pelo bin/sss-ctl.sh / bin/sss-keepalive.sh, com driver_mode=cx_oracle, "
              u"instance/env.sh (en_US.utf8) e os avisos esperados de cliente 12.2 e ausencia de call_timeout.",
    "massa_propria": True,
    "defeitos": [],
    "observacoes": [
        u"Homologacao completa do DEV no servidor brtlvlty3067sl (10.129.164.55) apos a implantacao do pacote "
        u"2612071022 com prefixo fixo tbsdev_, seed em portugues (ADMINISTRADOR, OPERADOR, CONSULTA) e massa "
        u"propria do roteiro (PREPARO: perfil HOMOLOG_RESTRITO e usuario homolog.restrito). Marca %s." % STAMP,
        u"Especificidades de runtime validadas no 3067 (CentOS 6 / glibc 2.12 / Python 3.8.5 Sparta / Oracle "
        u"Client 12.2): driver_mode=cx_oracle fixado em instance/common.ini, variaveis isoladas em "
        u"instance/env.sh (chmod 600) com locale explicito en_US.utf8 e acesso web por tunel SSH em duas pernas "
        u"via bastion Clone 7 (10.238.10.109).",
        u"Massa de teste de 2 GB gerada em DEV/var/agente0001/inputs/ (mantendo 2,9 GB livres em /portaloptrib).",
        u"Ajuste de ambiente na primeira passada: 364/368 OK; as 4 falhas ocorreram apenas no CT-32 porque o "
        u"#! de scripts_ambiente/diagnostico/interp_py36.py no 3067 ainda apontava para o pyenv local "
        u"(/home/eduardof/.pyenv/versions/3.6.0/bin/python3.6). Corrigido o #! para "
        u"/portaloptrib/TESHUVA/sparta/python3.8/bin/python3.8 (modo 0555) e repetido o CT-32 "
        u"(repeticao_ct32.log: 41/41 OK). Consolidado final: 368/368 em 36 casos.",
        u"O admin comecou na senha inicial do seed, trocou no CT-01 e voltou a ela no encerramento "
        u"(SSS_ADMIN_RESET=seed, decisao 15).",
    ],
})

RODADAS["20261210"] = dict(RODADAS["20261207"], **{
    "commit": u"64f0899 + correcao CT-29 (Fase 1 sss_context.env 0600 + Fase 2: Modulo Upload "
              u"100% em disco, tbsss_upload_dirs, retencao SSS_WORK_DIR 365d, governanca "
              u"agente*/web*, 19 tabelas e 13 funcionalidades RBAC)",
    "instalacao": u"DEV do servidor brtlvlty3067sl (CentOS 6), prefixo fixo tbsdev_ (Fase 1+2)",
    "massa_propria": True,
    "fase2": True,
    "defeitos": [
        (u"Colisao da variavel de template 'item' com o menu de layout.html em Diretorios "
         u"de Upload",
         u"src/sss/web/controllers/admin_upload_dirs.py e "
         u"src/sss/web/templates/admin_upload_dirs/form.html (CT-29)",
         u"O laco {{for item in section['items']:}} de layout.html sobrescrevia a variavel "
         u"'item' do formulario com o ultimo item do menu (VIEW_AUDIT), ocultando #field-active "
         u"e o quadro Registro na edicao.",
         u"Corrigido renomeando para 'upload_dir'; pacote atualizado no DEV do 3067 via "
         u"bin/sss-update.sh e CT-29 repetido com 100% de aprovacao."),
    ],
    "observacoes": [
        u"Homologacao completa do DEV no servidor brtlvlty3067sl (10.129.164.55) apos "
        u"instalacao limpa da Fase 1 (sss_context.env 0600 e parametros sensiveis em memoria) "
        u"e Fase 2 (Modulo Upload 100%% em disco com File Explorer, tbsss_upload_dirs, retencao "
        u"de SSS_WORK_DIR por 365 dias, remocao de Entradas/Pasta de Arquivos e governanca "
        u"obrigatoria agente*/web*). Marca %s." % STAMP,
        u"Esquema Oracle 11gR2+ com 19 tabelas (tbsdev_*) e 13 funcionalidades RBAC "
        u"(UPLOAD_ACCESS e MANAGE_UPLOAD_DIRS), seed em portugues (ADMINISTRADOR, OPERADOR, "
        u"CONSULTA) e massa propria (PREPARO: HOMOLOG_RESTRITO e homolog.restrito com as 5 "
        u"funcionalidades operacionais).",
        u"Especificidades validadas no 3067 (CentOS 6 / Python 3.8.5 Sparta / Oracle Client "
        u"12.2): driver_mode=cx_oracle em instance/common.ini (com secao [storage]), "
        u"instance/env.sh (0600) com en_US.utf8, crontab atualizado e acesso web via tunel SSH "
        u"em duas pernas pelo bastion Clone 7.",
        u"Massa de teste de 2 GB gerada em DEV/var/shared/homolog_massa/.",
        u"O admin comecou na senha inicial do seed, trocou no CT-01 e voltou a ela no "
        u"encerramento (SSS_ADMIN_RESET=seed).",
    ],
})

RODADAS["20261211"] = dict(RODADAS["20261210"], **{
    "commit": u"3080c40 + atualizacao do roteiro de homologacao (pacote 2612111211: "
              u"sincronizacao SSS_ENTRADA_<SCRIPT>, confirm_create em 2 etapas, CODE ate 500 "
              u"chars, links simbolicos no Upload Explorer, python_isolated=false, "
              u"child_umask=0027, child_path estendido e PYTHONPATH no passthrough)",
    "instalacao": u"DEV do servidor brtlvlty3067sl (CentOS 6), pacote 2612111211, prefixo fixo "
                  u"tbsdev_ (instalacao limpa)",
    "massa_propria": True,
    "fase2": True,
    "defeitos": [],
    "observacoes": [
        u"Homologacao completa do DEV no servidor brtlvlty3067sl (10.129.164.55) apos "
        u"recriacao limpa do banco (tbsdev_*, 19 tabelas, 13 funcionalidades RBAC) e "
        u"implantacao do pacote 2612111211 (commit base 3080c40). Marca %s." % STAMP,
        u"Novas coberturas validadas na bateria (36 casos, 386/386 verificacoes OK): "
        u"criacao automatica de SSS_ENTRADA_CONTAR_LINHAS_ARQUIVO e bloqueio de colisao no "
        u"CT-16; fluxo confirm_create em 2 etapas com CODE > 30 caracteres (ate 500) no CT-29; "
        u"modo 0640 (child_umask=0027) em SSS_WORK_DIR no CT-30; resolucao de "
        u"#!/usr/bin/env python3 via env_builder.child_path e python_isolated=false no CT-32; "
        u"selo Link simbolico, download e exclusao preservando o alvo + desativacao em cascata "
        u"de SSS_ENTRADA_DIAG_UPLOAD_DIRS no CT-33; e conferencia de 0 diag_* e 0 "
        u"SSS_ENTRADA_DIAG_* ativos no ENCERRAMENTO.",
        u"Na primeira passada (384/386 OK), duas assercoes recem-adicionadas ao roteiro no "
        u"CT-29 falharam por diferenca de texto esperado (o controller exibe a mensagem "
        u"especifica 'Diretorio fisico criado no servidor e cadastro de Upload salvo com "
        u"sucesso.') e permissao efetiva 0700 sob umask 077 do processo web (sem defeito no "
        u"produto). Ajustado o capture_evidence.js e repetido o CT-29 com 100% de aprovacao.",
        u"Pasta scripts_ambiente/diagnostico/ mantida no DEV do 3067 (com #! de interp_py36.py "
        u"apontando para /portaloptrib/TESHUVA/sparta/python3.8/bin/python3.8) e massa de 2 GB "
        u"em DEV/var/shared/homolog_massa/.",
        u"O admin comecou na senha inicial do seed, trocou no CT-01 e voltou a ela no "
        u"encerramento (SSS_ADMIN_RESET=seed).",
    ],
})

RODADAS["20261213"] = dict(RODADAS["20261211"], **{
    "commit": u"3076be9 + atualizacao do roteiro de homologacao (pacote 2612120530: "
              u"instalacao limpa via sss-install.sh, autoload instance/env.sh, escolha de "
              u"destino no modal de disparo, combo #auto-refresh 3..180s + Atualizar agora, "
              u"Agendado p/ na fila, Saida + Log no topo do detalhe, Opcoes avancadas "
              u"(interpretador), atalhos rapidos RBAC, Upload com troca automatica + indicador "
              u"de envio + modos 0750/0640, parametros ate 100 chars, permissao minima os.R_OK "
              u"e omissao nao bloqueante de diretorio de upload ausente)",
    "instalacao": u"DEV do servidor brtlvlty3067sl (CentOS 6), pacote 2612120530, prefixo fixo "
                  u"tbsdev_ (instalacao limpa via bin/sss-install.sh)",
    "massa_propria": True,
    "fase2": True,
    "defeitos": [],
    "observacoes": [
        u"Homologacao completa do DEV no servidor brtlvlty3067sl (10.129.164.55) apos "
        u"instalacao do zero via sss-install.sh do pacote 2612120530 (commit base 3076be9). "
        u"Banco DEV com tbsdev_* (19 tabelas, 13 funcionalidades RBAC) e 15 scripts ativos "
        u"(14 utilitarios do seed + 'Executor SQL, PL/SQL e Python', com "
        u"SSS_ENTRADA_EXECUTOR_SQL_PL_SQL_E_PYTHON ativo). Marca %s." % STAMP,
        u"Novas coberturas validadas na bateria (36 casos, 402/402 verificacoes OK, 114 "
        u"figuras): atalhos rapidos no painel inicial por RBAC (CT-02); escolha entre "
        u"'Criar e ver detalhe' e 'Criar e ir para a lista' em disparo imediato (CT-05/CT-06); "
        u"combo #auto-refresh (0..180s), selo Ligada/Desligada e 'Atualizar agora' (CT-06); "
        u"redirecionamento automatico para /tickets/index e etiqueta 'Agendado p/' no "
        u"disparo agendado (CT-08); ajuda de SSS_ENTRADA_<NOME> e montagem em scripts "
        u"(CT-16); maxlength=100 em codigo/flag de parametros (CT-15); modos explicitos "
        u"0750/0640 sob umask 077 no Upload + troca automatica de diretorio e indicador de "
        u"envio (CT-29/CT-33); e 'Opcoes avancadas (interpretador)' recolhido (CT-32).",
        u"Na primeira passada (401/402 OK), apenas 1 assercao do roteiro no CT-23 falhou "
        u"porque os 3 perfis do seed (ADMINISTRADOR, OPERADOR e CONSULTA) ja haviam sido "
        u"editados pelo admin em 12/12/2026 11:00:11 ao liberar o script operacional (zero "
        u"defeito de produto). Ajustado o CT-23 do capture_evidence.js para conferir o quadro "
        u"Registro inalterado em um registro do seed sem edicao (ambiente CLONE2) quando "
        u"CONSULTA ja estiver alterado, e repetido somente o CT-23 na mesma pasta "
        u"(repeticao_ct23.log: 4/4 OK). Consolidado em results.json: 402/402 OK em 36 casos.",
        u"Pasta scripts_ambiente/diagnostico/ implantada (com #! de interp_py36.py apontando "
        u"para /portaloptrib/TESHUVA/sparta/python3.8/bin/python3.8) e massa de 2 GB gerada "
        u"em DEV/var/shared/homolog_massa/.",
        u"O admin comecou na senha inicial do seed, trocou no CT-01 e voltou a ela no "
        u"encerramento (SSS_ADMIN_RESET=seed).",
    ],
})

RODADAS["20261214"] = dict(RODADAS["20261213"], **{
    "commit": u"1e18779 + atualizacao do CT-28 no roteiro (pacote local 2612141015: "
              u"Fase 3 — Saidas 100% em disco compartilhado, zero BLOB, 18 tabelas, "
              u"output_base_dir=var/outputs, output_retention_days=730, streaming ZIP/arquivo, "
              u"fallback <slug> para scripts renomeados/removidos e regeneracao completa das DDLs)",
    "instalacao": u"DEV do servidor brtlvlty3067sl (CentOS 6), pacote 2612141015, prefixo fixo "
                  u"tbsdev_ (recriacao limpa do banco + instalacao limpa via bin/sss-install.sh)",
    "massa_propria": True,
    "fase2": True,
    "fase3": True,
    "defeitos": [],
    "observacoes": [
        u"Homologacao completa do DEV no servidor brtlvlty3067sl (10.129.164.55) apos "
        u"recriacao limpa dos esquemas Oracle (tbsdev_/tbsprd_, 18 tabelas, zero BLOB, "
        u"13 funcionalidades RBAC) e instalacao limpa do pacote 2612141015 via "
        u"bin/sss-install.sh (commit 1e18779). Marca %s." % STAMP,
        u"A bateria completa aprovou 36/36 casos e 406/406 verificacoes na primeira passada "
        u"(0 falhas, 114 figuras capturadas), validando ponta a ponta a Fase 3 no CT-28: "
        u"preservacao fisica de resumo.txt e detalhes/relatorio de testes.csv em "
        u"var/outputs/gfpreprod/diag_gerar_saida/AAAA/MM/DD/HH/MI/ticket_<id>/ apos o fim "
        u"do ticket, download individual e .zip em streaming direto do detalhe "
        u"(/tickets/output/<id>) e da tela Operacao -> Saidas (/outputs/index), nome UTF-8, "
        u"auditoria OUTPUT_DOWNLOAD e fallback <slug> mantendo a pasta historica navegavel "
        u"(HTTP 200) mesmo apos desativacao do script diag_gerar_saida.",
        u"Configuracao validada no 3067: instance/common.ini com driver_mode=cx_oracle, "
        u"work_dir_retention_days=365, shared_base_dir=var/shared, upload_max_size_mb=15360, "
        u"output_base_dir=var/outputs e output_retention_days=730; instance/env.sh (0600) "
        u"com Python 3.8.5 Sparta, Oracle Client 12.2 e locale en_US.utf8.",
        u"Pasta scripts_ambiente/diagnostico/ mantida no DEV do 3067 (com #! de "
        u"interp_py36.py apontando para /portaloptrib/TESHUVA/sparta/python3.8/bin/python3.8) "
        u"e massa de 2 GB gerada em DEV/var/shared/homolog_massa/.",
        u"O admin comecou na senha inicial do seed, trocou no CT-01 e voltou a ela no "
        u"encerramento (SSS_ADMIN_RESET=seed), sem scripts diag_* ou SSS_ENTRADA_DIAG_* ativos.",
    ],
})
RODADAS["20261214_r2"] = dict(RODADAS["20261214"], **{
    "commit": u"666a06c + atualizacao do roteiro para Fases 4 e 5 (pacote local 2612141716: "
              u"Logs 100% em disco, zero LOBs VARCHAR2(4000 CHAR), 17 tabelas sem "
              u"tbsss_ticket_answer e agente unico multi-ambiente agente0001)",
    "instalacao": u"DEV do servidor brtlvlty3067sl (CentOS 6), pacote 2612141716, prefixo fixo "
                  u"tbsdev_ (17 tabelas, zero LOBs, schema_version=1)",
    "nome_agente": u"agente0001 (multi-ambiente)",
    "agente": u"Agente unico consolidado agente0001 do 3067 atendendo os 5 ambientes "
              u"(GFPREPROD, CLONE2, CLONE1, CLONE6, CLONE7; max_parallel_jobs=8), subido pelo "
              u"bin/sss-keepalive.sh com Python 3.8.5 do Sparta e cx_Oracle 8.3 (IC 12.2).",
    "ressalva": dict(RODADAS["20261214"]["ressalva"], **{
        "CT-20": u"Estados Atrasado/Em risco/Offline e quadros de atenção não reproduzíveis com "
                 u"um único agente real multi-ambiente; validados nos testes automatizados.",
    }),
    "massa_propria": True,
    "fase2": True,
    "fase3": True,
    "fase4": True,
    "fase5": True,
    "defeitos": [],
    "observacoes": [
        u"Homologacao completa das Fases 4 e 5 no DEV do servidor brtlvlty3067sl "
        u"(10.129.164.55) sobre o pacote 2612141716 (commit 666a06c), apos limpeza "
        u"dos esquemas Oracle para 17 tabelas (zero LOBs, sem *_TICKET_ANSWER). "
        u"Marca %s." % STAMP,
        u"A bateria completa aprovou 36/36 casos e 410/410 verificacoes na primeira passada "
        u"(0 falhas, 114 figuras capturadas), validando Upload (Fase 2), Saidas (Fase 3), "
        u"Logs 100% em disco compartilhado (Fase 4: arquivo 0600 em var/logs/, /logs/chunk "
        u"e /logs/download em streaming e logs internos isolados em var/logs/internal/app/"
        u"<instancia>/), esquema relacional de 17 tabelas sem LOBs (VARCHAR2(4000 CHAR)) "
        u"e topologia consolidada com agente unico multi-ambiente agente0001 (Fase 5).",
        u"Pasta scripts_ambiente/diagnostico/ mantida no DEV do 3067 (com #! de "
        u"interp_py36.py apontando para /portaloptrib/TESHUVA/sparta/python3.8/bin/"
        u"python3.8) e massa de 2 GB gerada em DEV/var/shared/homolog_massa/.",
        u"O admin comecou na senha inicial do seed, trocou no CT-01 e voltou a ela no "
        u"encerramento (SSS_ADMIN_RESET=seed), sem scripts diag_* ou SSS_ENTRADA_DIAG_* ativos.",
    ],
})
RODADAS["20261215_r2"] = dict(RODADAS["20261214_r2"], **{
    "commit": u"ecb2045 (Arquivos de Scripts d56209f + CT-34 6c38e2a + fix open-backups 0436de7 "
              u"+ ajustes roteiro 31206df/ecb2045), pacote local 2612151140",
    "instalacao": u"DEV do servidor brtlvlty3067sl (CentOS 6), pacote 2612151140, prefixo fixo "
                  u"tbsdev_ (17 tabelas, zero LOBs, 14 funcionalidades RBAC, schema_version=1)",
    "nome_agente": u"agente0001 a agente0005",
    "agente": u"5 agentes no 3067 (agente0001=GFPREPROD, agente0002=CLONE2, agente0003=CLONE1, "
              u"agente0004=CLONE6, agente0005=CLONE7; max_parallel_jobs=40), subidos pelo "
              u"bin/sss-keepalive.sh com Python 3.8.5 do Sparta e cx_Oracle 8.3 (IC 12.2).",
    "ressalva": dict(RODADAS["20261214"]["ressalva"], **{
        "CT-20": u"Estados Atrasado/Em risco/Offline e quadros de atenção não reproduzíveis com "
                 u"agentes saudáveis no ar; validados nos testes automatizados.",
    }),
    "script_files": True,
    "topo_5_agentes": True,
    "defeitos": [
        (u"Modal Versões (.bkp/) não listava backups em Arquivos de Scripts",
         u"src/sss/web/static/js/app/script_files.js (open-backups)",
         u"Na rodada 20261215 (r1, 431/432), o CT-34 acusou TimeoutError ao abrir Versões: "
         u"script_files.js chamava dom.clear e dom.part, métodos ausentes em dom.js.",
         u"Corrigido em 0436de7 (replaceChildren + querySelector('[data-part=...]')), protegendo "
         u"também via test_frontend_components.py e novo pacote 2612151140."),
    ],
    "observacoes": [
        u"Homologacao completa do modulo Arquivos de Scripts (MANAGE_SCRIPT_FILES) no DEV do "
        u"servidor brtlvlty3067sl (10.129.164.55) sobre o pacote 2612151140 (0436de7), com "
        u"esquemas DEV/PROD recriados do zero (17 tabelas, zero LOBs, 14 funcionalidades). "
        u"Marca %s." % STAMP,
        u"Na primeira passada desta rodada r2 (455/459 OK), tres ajustes exclusivos de roteiro "
        u"foram identificados e corrigidos em 31206df e ecb2045: CT-05 (agente rapido concluiu "
        u"antes do redirecionamento), CT-31 (diagScript atualiza path_file antes de reativar para "
        u"respeitar Decisao 1A) e CT-34 (bkpPath relativo e folder unico por repeticao).",
        u"Apos as repeticoes (PREPARO, CT-05, CT-31, CT-34 e ENCERRAMENTO), todos os 37 casos "
        u"aprovaram com 458/458 verificacoes OK (0 falhas) e 125 figuras capturadas.",
        u"O admin comecou na senha inicial do seed, trocou no CT-01 e voltou a ela no "
        u"encerramento (SSS_ADMIN_RESET=seed), sem scripts diag_* ativos nem pastas residuais "
        u"em scripts_ambiente/.",
    ],
})
RODADAS["20261217"] = dict(RODADAS["20261215_r2"], **{
    "commit": u"43c6728 (Etapa 2 Agentes por Ambiente e chave mestra padrao 1644892 + CT-36 3a7293f "
              u"+ correcoes de roteiro 43c6728), DEV local desta maquina",
    "instalacao": u"DEV local desta maquina (WSL2) contra o GFPR, prefixo fixo tbsdev_ recriado em "
                  u"17/12/2026 (19 tabelas, zero LOBs, 17 funcionalidades RBAC, schema_version=1)",
    "endereco": u"127.0.0.1:18003 (web0001 local)",
    "python": u"3.6.0",
    "web": u"Servidor web web0001 local subido pelo bin/sss-keepalive.sh web0001:18003 (Python 3.6.0, "
           u"driver_mode=thick), reiniciado antes da rodada para carregar o codigo da Etapa 2.",
    "nome_agente": u"agente0001 e agente0002",
    "agente": u"2 agentes locais (Etapa 2, vinculo pela tela Agentes por Ambiente em tbsss_agent_envs): "
              u"agente0001=GFPREPROD e agente0002=CLONE1, CLONE2, CLONE6 e CLONE7, subidos pelo "
              u"bin/sss-keepalive.sh com Python 3.6.0 e driver_mode=thick, sem [agent] environments.",
    "ressalva": dict(RODADAS["20261215_r2"]["ressalva"], **{
        "CT-20": u"Estados Atrasado/Em risco/Offline e quadros de atencao nao reproduziveis com "
                 u"agentes saudaveis no ar; validados nos testes automatizados.",
    }),
    "seed_scripts": u"Scripts do seed em scripts_ambiente/utilitarios e os de diagnostico em "
                    u"scripts_ambiente/diagnostico, com o #! do interp_py36.py apontando para o Python 3.6.0 "
                    u"do pyenv local.",
    "topo_5_agentes": False,
    "etapa2": True,
    "defeitos": [],
    "observacoes": [
        u"Homologacao completa do DEV local (web0001 na porta 18003, agente0001 e agente0002) apos a "
        u"recriacao autorizada do esquema tbsdev_ no GFPR (19 tabelas, 17 funcionalidades), com a "
        u"Etapa 2 (Agentes por Ambiente, CT-36) e a chave mestra padrao. Marca %s." % STAMP,
        u"Na passada completa (376/394 OK), 18 verificacoes falharam por defeitos exclusivos do "
        u"roteiro, sem erro no log do web: cadastro de script sem Grupo/Categoria/Etapa, "
        u"obrigatorios desde edbb563 (CT-16, CT-28, CT-30 a CT-32, CT-34), pasta "
        u"var/shared/carga_fiscal inexistente no DEV recriado sem confirmar a criacao fisica "
        u"(CT-29 e CT-33 em cascata), parametro caminho_arquivo no CT-35 e titulo flex no CT-36. "
        u"Corrigidos em 43c6728.",
        u"Apos a correcao, foram repetidos PREPARO, CT-16, CT-28 a CT-36 e ENCERRAMENTO na mesma "
        u"pasta (repeticao_roteiro.log: 253/253 OK). Resultado consolidado: 39 casos com "
        u"509/509 verificacoes OK e 134 figuras.",
        u"O admin estava na senha inicial do seed (esquema recriado), sem SSS_ADMIN_START, e "
        u"ficou na senha do ~/.sss_homolog_pw ao final; registros HOMOLOG_20261217_* "
        u"permanecem como evidencia.",
    ],
})
RODADAS["20261219"] = dict(RODADAS["20261217"], **{
    "commit": u"b6b4dd0 (homologacao minuciosa H0 a H8b, CR-040 a CR-043) + correcao de roteiro do CT-46, "
              u"DEV local desta maquina",
    "instalacao": u"DEV local desta maquina (WSL2) contra o GFPR, prefixo fixo tbsdev_ (24 tabelas, zero LOBs, "
                  u"20 funcionalidades RBAC, schema_version=1)",
    "endereco": u"127.0.0.1:18000 (web0001 local)",
    "web": u"Servidor web web0001 local subido pelo bin/sss-keepalive.sh web0001:18000 (Python 3.6.0, "
           u"driver_mode=thick), reiniciado na H6 para carregar a correcao da Nova Pasta no nivel 20.",
    "agente": u"2 agentes locais (vinculo pela tela Agentes por Ambiente em tbsss_agent_envs): "
              u"agente0001=GFPREPROD e agente0002=CLONE1, CLONE2, CLONE6 e CLONE7, subidos pelo "
              u"bin/sss-keepalive.sh com Python 3.6.0 e driver_mode=thick (religados pelo ensaio do CT-48).",
    "ressalva": dict(RODADAS["20261217"]["ressalva"], **{
        "CT-20": u"Estados Atrasado/Em risco/Offline e quadros de atencao nao reproduziveis com "
                 u"agentes saudaveis no ar; o Offline, a fila sem atendente e a regra atrasada foram "
                 u"conferidos no CT-48 (disruptivo, fora da rodada) e nos testes automatizados.",
    }),
    "defeitos": [],
    "observacoes": [
        u"Rodada oficial da homologacao minuciosa (H0 a H8a: CT-37 a CT-47) no DEV local, com os "
        u"CR-040 (Configuracoes), CR-041 (ordem dos scripts), CR-042 (grupos de execucao) e CR-043 "
        u"(documentos na tela). Marca %s." % STAMP,
        u"Na passada completa (857/861 OK), 4 verificacoes do CT-46 falharam por defeito do roteiro: "
        u"casos anteriores ja tinham aberto a arvore de Rodar um script na mesma aba, e o estado "
        u"guardado na sessao (sessionStorage) fazia a arvore abrir expandida. O roteiro passou a "
        u"limpar esse estado antes do caso; o CT-46 foi repetido na mesma pasta "
        u"(repeticao_ct46.log: 22/22 OK). Resultado consolidado: 50 casos com 861/861 "
        u"verificacoes OK.",
        u"Defeitos do produto achados nos ensaios da homologacao minuciosa e corrigidos antes desta "
        u"rodada: Nova Pasta no nivel 20 criava pasta que nao abria (4f215ed); mensagens do "
        u"visualizador sem acento (4f215ed); rolagem lateral em 360 px no Upload, em Arquivos de "
        u"Scripts e em Configuracoes (5970b39); subtitulo da tela de ambientes (13dff16).",
        u"O CT-48 (situacoes disruptivas: agentes parados de proposito) fica fora da rodada oficial "
        u"(decisao H-1) e passou no ensaio dedicado do DEV (24/24).",
        u"O admin estava na senha inicial do seed, sem SSS_ADMIN_START; com SSS_ADMIN_RESET=seed "
        u"voltou a ela no encerramento. Registros HOMOLOG_20261219_* permanecem como evidencia.",
    ],
})
RODADAS["20261219_r2"] = dict(RODADAS["20261219"], **{
    "commit": u"752d29a (codigo igual ao 5d11d39: pasta de entrada SSS_ENTRADA_* criada pelo agente "
              u"69d961a) instalado no DEV do 3067, pacote 2612191356",
    "instalacao": u"DEV do servidor brtlvlty3067sl (CentOS 6), pacote 2612191356, prefixo fixo tbsdev_ "
                  u"no GFPR (24 tabelas, zero LOBs, 20 funcionalidades RBAC, schema_version=1)",
    "endereco": u"127.0.0.1:18000 no 3067, via tunel SSH em duas pernas pelo bastion Clone 7 "
                u"(10.238.10.109 -> 10.129.164.55)",
    "python": u"3.8.5 (Sparta)",
    "web": u"Servidor web do DEV do 3067 subido pelo bin/sss-ctl.sh / bin/sss-keepalive.sh web0001:18000 "
           u"(Python 3.8.5 do Sparta, driver_mode=cx_oracle com cliente 12.2, variaveis de runtime em "
           u"instance/env.sh), acessado desta maquina via tunel SSH em duas pernas pelo bastion Clone 7.",
    "agente": u"2 agentes do 3067 (vinculo pela tela Agentes por Ambiente em tbsss_agent_envs): "
              u"agente0001=GFPREPROD e agente0002=CLONE1, CLONE2, CLONE6 e CLONE7, subidos pelo "
              u"bin/sss-keepalive.sh com Python 3.8.5 do Sparta e cx_Oracle 8.3 (IC 12.2).",
    "seed_scripts": u"Scripts do seed em scripts_ambiente/utilitarios e os de diagnostico em "
                    u"scripts_ambiente/diagnostico, copiados para o 3067 antes da rodada com o #! do "
                    u"interp_py36.py apontando para /portaloptrib/TESHUVA/sparta/python3.8/bin/python3.8.",
    "defeitos": [],
    "observacoes": [
        u"Homologacao completa (50 casos, inclusive a homologacao minuciosa CT-37 a CT-47) no DEV do "
        u"servidor brtlvlty3067sl, que usa as mesmas tabelas tbsdev_ do DEV local; o DEV local ficou "
        u"parado durante a rodada. Marca %s, para nao misturar com os registros HOMOLOG_20261219_* da "
        u"rodada oficial local." % STAMP,
        u"Antes da rodada, a pasta scripts_ambiente/diagnostico/ foi copiada para o 3067 (modos de so "
        u"leitura do runbook) e a massa de 2 GB foi gerada em DEV/var/shared/homolog_massa/; as duas "
        u"ficam la para as proximas rodadas.",
        u"Na passada completa (847/850 OK), o CT-28 parou com \"Execution context was destroyed\": o "
        u"roteiro baixava a saida de dentro do detalhe do ticket, que se atualiza sozinho, e pelo tunel "
        u"a pagina recarregava no meio da chamada. Com o CT-28 interrompido, o ENCERRAMENTO achou o "
        u"diag_gerar_saida e o SSS_ENTRADA_DIAG_* ainda ativos. Defeito do roteiro, nao do produto: "
        u"fetchInfo e fetchJson passaram a repetir a chamada depois da navegacao. CT-28 e ENCERRAMENTO "
        u"foram repetidos na mesma pasta (repeticao_ct28.log: 20/20 OK). Resultado consolidado: 50 "
        u"casos com 861/861 verificacoes OK e 183 figuras.",
        u"O admin comecou na senha inicial do seed e voltou a ela no encerramento da passada completa "
        u"(SSS_ADMIN_RESET=seed, conferido com um login); a repeticao do ENCERRAMENTO ja o encontrou "
        u"na senha inicial. Nenhum script diag_* nem diretorio SSS_ENTRADA_DIAG_* ficou ativo.",
    ],
})
RODADAS["20261224"] = dict(RODADAS["20261219"], **{
    "commit": u"b2cabc5 (desacoplamento SSS_ENTRADA_*, codigo do script + <input_base_dir>/script_<id>/, "
              u"tela Entradas de Scripts, SCRIPT_INPUT_ACCESS e SSS_SCRIPT_INPUT_DIR) + atualizacao do "
              u"roteiro de homologacao (CT-16, CT-37 113 rotas, CT-46 24 telas e CT-49), DEV local",
    "instalacao": u"DEV local desta maquina (WSL2) contra o GFPR, prefixo fixo tbsdev_ (24 tabelas, zero LOBs, "
                  u"21 funcionalidades RBAC, schema_version=1)",
    "web": u"Servidor web web0001 local subido pelo bin/sss-ctl.sh / bin/sss-keepalive.sh web0001:18000 "
           u"(Python 3.6.0, driver_mode=thick).",
    "agente": u"2 agentes locais (vinculo pela tela Agentes por Ambiente em tbsss_agent_envs): "
              u"agente0001=GFPREPROD e agente0002=CLONE1, CLONE2, CLONE6 e CLONE7, subidos pelo "
              u"bin/sss-ctl.sh / bin/sss-keepalive.sh com Python 3.6.0 e driver_mode=thick.",
    "defeitos": [],
    "observacoes": [
        u"Rodada local completa (51 casos: PREPARO, CT-01 a CT-47, CT-49 e ENCERRAMENTO) sobre o esquema "
        u"tbsdev_ limpo no GFPR (24 tabelas, 21 funcionalidades RBAC com SCRIPT_INPUT_ACCESS). Marca %s."
        % STAMP,
        u"Valida as entregas pos-CR-044: desacoplamento completo de SSS_ENTRADA_* (840d43c), coluna "
        u"Codigo e criacao idempotente de <input_base_dir>/script_<id>/ no cadastro/edicao de scripts "
        u"(4a1d815) e o modulo Entradas de Scripts (b2cabc5: tela inputs/*, RBAC SCRIPT_INPUT_ACCESS, "
        u"escopo 404 por perfil, bloqueio de symlinks, limite de 20 niveis, auditoria SCRIPT_INPUT_* e "
        u"SSS_SCRIPT_INPUT_DIR no sss_context.env do agente).",
        u"CT-37 ampliado para 113 rotas (incluindo as 6 rotas de inputs/*) e CT-46 para 24 telas "
        u"principais (incluindo /inputs/index em 360 a 1440 px e tema escuro).",
        u"O admin comecou na senha inicial do seed, sem SSS_ADMIN_START, e voltou a ela no encerramento "
        u"(SSS_ADMIN_RESET=seed, conferido com um login). Processos locais parados ao final; registros "
        u"HOMOLOG_20261224_* permanecem no banco como evidencia.",
    ],
})
# Massa propria do roteiro (decisao 3.a, depois do 11966d7): o seed so tem ADMINISTRADOR, OPERADOR e CONSULTA
# (admin, op.prod e consulta); o caso PREPARO do capture_evidence.js cria ou reaproveita, pela tela, o perfil
# HOMOLOG_RESTRITO e o usuario homolog.restrito. As rodadas com "massa_propria": True recebem estes textos por
# cima da adaptacao herdada (os textos das rodadas anteriores ficam como historico).
PRF_RESTRITO = u"HOMOLOG_RESTRITO"
USR_RESTRITO = u"homolog.restrito"
ADAPTACAO_FASE2 = {
    "PREPARO": u"Perfil restrito %s e usuário %s criados pela tela com as 5 funcionalidades "
               u"de operação da Fase 2 (EXEC_SCRIPT, VIEW_LOGS, CANCEL_TICKET, "
               u"DOWNLOAD_OUTPUT e UPLOAD_ACCESS), ambientes CLONE6, CLONE7 e GFPREPROD e "
               u"os 14 utilitários do seed." % (PRF_RESTRITO, USR_RESTRITO),
    "CT-29": u"Cadastro administrativo de Diretórios de Upload (ADMINISTRAÇÃO → Diretórios "
             u"de Upload, MANAGE_UPLOAD_DIRS): validações de CODE POSIX e existência física "
             u"em disco, cadastro/edição de CARGA_FISCAL -> var/shared/carga_fiscal, bloqueio "
             u"de duplicidade, quadro Registro, RBAC 403 para op.prod/consulta e auditoria.",
    "CT-30": u"Persistência de SSS_WORK_DIR (var/<agent_id>/works/ticket_<id>/) e "
             u"sss_context.env (0600) via SSS_CONTEXT_FILE, validados pelo diagnóstico "
             u"diagnostico/pasta_trabalho.sh e conferidos no disco após conclusão do ticket "
             u"(sem variáveis legadas).",
    "CT-33": u"Módulo Upload estilo File Explorer (OPERAÇÃO → Upload, UPLOAD_ACCESS): criação "
             u"de pasta via modal Nova Pasta, navegação por Breadcrumb e Subir um nível, "
             u"upload atômico (.sss_upload_tmp.*) com proteção contra sobrescrita e "
             u"substituição confirmada, download individual e .zip, bloqueio de path "
             u"traversal, consumo de SSS_UPLOAD_DIRS/SSS_UPLOAD_CARGA_FISCAL_DIR pelo script "
             u"diagnostico/upload_dirs.sh, exclusão com modal, 403 para consulta e trilha "
             u"completa na Auditoria.",
    "CT-49": u"Módulo Entradas de Scripts (OPERAÇÃO → Entradas de Scripts, SCRIPT_INPUT_ACCESS, "
             u"21ª funcionalidade): explorador POSIX confinado em <input_base_dir>/script_<id>/, "
             u"independente de tbsss_upload_dirs, com atalho na edição de scripts, Nova Pasta, "
             u"limite de 20 níveis, envio atômico (.sss_upload_tmp.*) com proteção contra "
             u"sobrescrita e substituição modal, download individual e .zip, bloqueio de path "
             u"traversal e symlinks, escopo de perfil (404 para script fora do perfil ou "
             u"inativo), execução real do diagnóstico diagnostico/entrada_script.sh validando "
             u"SSS_SCRIPT_INPUT_DIR no sss_context.env (sem SSS_INPUT_DIR), exclusão modal e "
             u"auditoria SCRIPT_INPUT_* na entidade Scripts.",
}
ADAPTACAO_MASSA_PROPRIA = {
    "PREPARO": u"Caso novo da massa própria do roteiro: o seed não tem mais perfil nem usuário de escopo restrito, "
               u"então o admin cria (ou reaproveita, de rodada anterior) pela tela o perfil %s, com as 7 "
               u"funcionalidades de operação, os ambientes CLONE6, CLONE7 e GFPREPROD (CLONE1 e CLONE2 fora) e os "
               u"14 utilitários do seed (os mesmos do OPERADOR), e o usuário %s nesse perfil, com a senha inicial "
               u"documentada (DEPLOYMENT.md §5.3)." % (PRF_RESTRITO, USR_RESTRITO),
    "CT-03": u"HOMOLOGACAO → GFPREPROD; o perfil restrito %s (massa própria) tem CLONE6, CLONE7 e GFPREPROD. A tela "
             u"mostra quantos scripts o usuário pode rodar e leva aos cartões de Rodar um script." % PRF_RESTRITO,
    "CT-05": u"carga_diaria em PRODUCAO → gerar_hash_arquivo em CLONE2. Os 14 utilitários do seed são liberados ao "
             u"OPERADOR e ao %s, então não há script fora do perfil para mostrar na etapa 1. A escolha do script "
             u"é feita nos cartões de Rodar um script; o comando aparece só na confirmação. Todos os ambientes do "
             u"seed estão marcados como produção no cadastro (CR-017a), então o alerta e o botão vermelho "
             u"aparecem." % PRF_RESTRITO,
    "CT-12": u"Perfis do seed: ADMINISTRADOR, OPERADOR e CONSULTA; o perfil restrito do manual → %s (massa própria); "
             u"DESENV (inativo) → CLONE7; VER_AUDITORIA → VIEW_AUDIT. A revisão foi cancelada (matriz inalterada). "
             u"Perfil novo %s_P<hhmm>: a inclusão abre a matriz (CR-018b); desativado ao final."
             % (PRF_RESTRITO, STAMP),
    "CT-13": u"carga_diaria → contar_linhas_arquivo; HOMOLOGACAO → GFPREPROD; perfis ADMINISTRADOR, OPERADOR e %s. "
             u"Motivos com o nome do cadastro (\"tem Rodar Scripts\", CR-018b)." % PRF_RESTRITO,
    "CT-14": u"O usuário bloqueado foi produzido de verdade: 5 tentativas erradas do consulta, depois desbloqueado "
             u"pela tela. A redefinição válida do op.prod usou a própria senha inicial. A lista tem os 3 usuários "
             u"do seed e o %s." % USR_RESTRITO,
    "CT-21": u"Ticket fora do escopo do %s: um ticket real de CLONE2." % USR_RESTRITO,
    "CT-25": u"SHA-256 retirado pelo CR-011; a matriz do OPERADOR voltou ao original no fim.",
    "CT-26": u"O perfil %s perdeu VIEW_LOGS por alguns segundos (para mostrar o item Tickets de quem só dispara) e o "
             u"limpar_linhas_vazias ficou homologado em um ambiente só (disparo e regra direto ao formulário). Tudo "
             u"foi desfeito no próprio caso. O quadro Quem pode rodar saiu da edição do script no fd43cae "
             u"(06/11/2026)." % PRF_RESTRITO,
    "CT-27": u"O %s ficou sem Consultar Tickets por alguns segundos (cancelar só quem enxerga); a regex do "
             u"caminho_arquivo e o arquivo do contar_linhas_arquivo foram trocados para mostrar os avisos e "
             u"desfeitos no próprio caso; tempos de abertura registrados (CR-018c)." % PRF_RESTRITO,
    "CT-28": u"Nenhum script do seed grava na pasta de saída: o diagnóstico diagnostico/gerar_saida.sh (na pasta base, "
             u"scripts_ambiente/diagnostico/ por padrão) foi cadastrado pela tela (diag_gerar_saida, só GFPREPROD), "
             u"rodado pelo admin e desativado no fim; o op.prod navegou e baixou como outra pessoa.",
    "CT-29": u"Com o agente real: envio pela tela do %s para o GFPREPROD, entrega, retrato, EXISTS, substituição com "
             u"confirmação, subpasta recusada, 413 acima de 50 MiB e um ticket do contar_linhas_arquivo que leu o "
             u"arquivo enviado." % USR_RESTRITO,
    "CT-30": u"O diagnóstico diagnostico/pasta_trabalho.sh (na pasta base, scripts_ambiente/diagnostico/ por padrão) "
             u"foi cadastrado pela tela (diag_pasta_trabalho, só GFPREPROD), rodado e desativado no fim.",
    "CT-31": u"O painel de agentes mostra a pasta base do agente ([storage] script_base_dir ou, sem a chave, "
             u"scripts_ambiente/ da raiz); o ticket do CT-05 (utilitarios/gerar_hash_arquivo.py, relativo) mostra o "
             u"caminho executado; um diagnóstico com caminho relativo para arquivo ausente (diag_relativo_ausente, "
             u"só GFPREPROD) termina em PRECHECK_FAILED (NOT_FOUND) e é desativado no fim.",
}

RODADA = RODADAS[RUN_TAG]
MASSA_PROPRIA = bool(RODADA.get("massa_propria"))
ADAPTACAO.update(RODADA["adaptacao"])
if MASSA_PROPRIA:
    ADAPTACAO.update(ADAPTACAO_MASSA_PROPRIA)
if RODADA.get("fase2"):
    ADAPTACAO.update(ADAPTACAO_FASE2)
if RODADA.get("fase3"):
    ADAPTACAO["CT-28"] = (
        u"Saídas 100% em disco compartilhado (Fase 3 — zero BLOB): o diagnóstico "
        u"diagnostico/gerar_saida.sh (diag_gerar_saida, só GFPREPROD) grava resumo.txt e "
        u"detalhes/relatório de testes.csv em SSS_OUTPUT_DIR ([storage] output_base_dir = "
        u"var/outputs, retenção 730 dias); os arquivos permanecem preservados em disco após "
        u"o término do ticket, com download individual e .zip em streaming pelo detalhe do "
        u"ticket (/tickets/output/<id>) e pela tela Saídas (/outputs/index), auditoria "
        u"OUTPUT_DOWNLOAD e navegação histórica acessível pelo fallback <slug> mesmo após "
        u"desativação do script."
    )
if RODADA.get("fase4"):
    ADAPTACAO["CT-07"] = (
        u"Logs 100% em disco compartilhado (Fase 4 — zero CLOB): o log do ticket é "
        u"gravado em var/logs/<ambiente>/<script>/AAAA/MM/DD/HH/MI/ticket_<id>_<PID>.log "
        u"(modo 0600) e servido pela Web via /logs/chunk e /logs/download em streaming com "
        u"mascaramento em tempo real; os logs internos ficam isolados em "
        u"var/logs/internal/app/<instância>/."
    )
if RODADA.get("fase5"):
    ADAPTACAO["CT-09"] = (
        u"Reexecução a partir de submitted_params JSON (VARCHAR2(4000 CHAR)): zero LOBs "
        u"no Oracle e esquema enxuto de 17 tabelas sem tbsss_ticket_answer."
    )
    ADAPTACAO["CT-20"] = (
        u"Topologia consolidada da Fase 5: agente único multi-ambiente (agente0001) "
        u"atendendo GFPREPROD, CLONE2, CLONE1, CLONE6 e CLONE7."
    )
if RODADA.get("topo_5_agentes"):
    ADAPTACAO["CT-20"] = (
        u"No DEV do 3067 a rodada executou com 5 agentes ativos (agente0001 a agente0005, um por "
        u"ambiente); a topologia consolidada em agente único multi-ambiente segue validada na "
        u"documentação e testes."
    )
if RODADA.get("etapa2"):
    # Textos herdados das fases anteriores com as contagens da epoca: a Etapa 2 tem 19 tabelas e 17 funcionalidades.
    if "CT-09" in ADAPTACAO:
        ADAPTACAO["CT-09"] = ADAPTACAO["CT-09"].replace(
            u"esquema enxuto de 17 tabelas sem tbsss_ticket_answer",
            u"esquema sem tbsss_ticket_answer (19 tabelas na Etapa 2)")
    ADAPTACAO["CT-20"] = (
        u"Etapa 2: os ambientes de cada agente vêm só do banco (tbsss_agent_envs, tela Agentes por "
        u"Ambiente); a rodada executou com agente0001 (GFPREPROD) e agente0002 (CLONE1, CLONE2, "
        u"CLONE6 e CLONE7), sem [agent] environments no config.ini."
    )
if RODADA.get("script_files"):
    ADAPTACAO["CT-34"] = (
        u"Módulo Arquivos de Scripts (MANAGE_SCRIPT_FILES — 14ª funcionalidade RBAC): "
        u"operações 100% em disco sobre [storage] script_base_dir (scripts_ambiente/), "
        u"upload múltiplo atômico tudo-ou-nada (Decisão 2A), recusa de sobrescrita de "
        u"symlink (Decisão 3A), backup e restauração em .bkp/, leitura somente texto "
        u"até 512 KiB, atalho Cadastrar como Script, bloqueio de exclusão contra scripts "
        u"ativos, validação física na reativação (Decisão 1A), RBAC 403 e auditoria "
        u"SCRIPT_FILE_* (entidade scripts_ambiente)."
    )
RESSALVA = RODADA["ressalva"]
DEFEITOS = RODADA["defeitos"]
OBSERVACOES = RODADA["observacoes"]
# Servidor web da rodada: web2py ate o CR-021e1; depois, o servidor proprio (scripts/run_web.py).
SERVIDOR_WEB = RODADA.get("servidor_web", u"web2py")
# Instalacao homologada (CR-033): ate a rodada 20261028, sempre o DEV na porta 18000.
INSTALACAO = RODADA.get("instalacao", u"DEV")
ENDERECO = RODADA.get("endereco", u"127.0.0.1:18000")
AGENTE = RODADA.get("nome_agente", u"srv-linux-local-01")
PYTHON = RODADA.get("python", u"3.6.15")

def local(iso):
    """ISO em UTC (registro do roteiro) -> 'dd/mm/aaaa hh:mm:ss' no horario desta maquina (o mesmo das telas)."""
    utc = calendar.timegm(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S"))
    return time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(utc))


def fim_local(inicio, fim):
    """Fim da rodada: so a hora no mesmo dia; com a data quando passou para outro dia (CR-033, CT-30 repetido)."""
    ini, end = local(inicio), local(fim)
    return end[11:] if end[:10] == ini[:10] else end


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


def shade(cell, hex_color):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tcpr.append(shd)


def set_col_widths(table, widths_cm):
    table.autofit = False
    for row in table.rows:
        for i, w in enumerate(widths_cm):
            row.cells[i].width = Cm(w)


def cell_text(cell, text, bold=False, color=None, size=9):
    cell.text = ""
    p = cell.paragraphs[0]
    run = p.add_run(text)
    run.bold = bold
    run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = color
    return p


def kv_table(doc, rows, widths=(4.2, 12.8)):
    t = doc.add_table(rows=0, cols=2)
    t.style = "Table Grid"
    for k, v in rows:
        r = t.add_row().cells
        cell_text(r[0], k, bold=True)
        shade(r[0], "EFE7F3")
        cell_text(r[1], v)
    set_col_widths(t, widths)
    doc.add_paragraph()
    return t


def add_toc(doc):
    p = doc.add_paragraph()
    run = p.add_run()
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), 'TOC \\o "1-2" \\h \\z \\u')
    run._r.append(fld)
    doc.add_paragraph(u"Se o sumário aparecer vazio, clique com o botão direito sobre ele e escolha "
                      u"\"Atualizar campo\".").runs[0].italic = True


def resultado_ct(ct_id, r):
    ok = all(c["ok"] for c in r["checks"])
    if not ok:
        return u"Não OK", VERMELHO
    if ct_id in RESSALVA:
        return u"OK com ressalva", AMBAR
    return u"OK", VERDE


def passos_manual():
    """Objetivo e usuarios de cada CT, do texto do manual (all_cts_steps.txt)."""
    txt = io.open(os.path.join(HOMOLOG, "all_cts_steps.txt"), encoding="utf-8").read()
    out = {}
    partes = re.split(r"^=== (CT-\d+\.?) ===$", txt, flags=re.M)
    for i in range(1, len(partes), 2):
        cid, corpo = partes[i], partes[i + 1]
        if cid.endswith("."):
            continue
        linhas = [l.strip() for l in corpo.splitlines() if l.strip()]
        obj = linhas[linhas.index("Objetivo") + 1] if "Objetivo" in linhas else ""
        usr = linhas[linhas.index(u"Usuário(s)") + 1] if u"Usuário(s)" in linhas else ""
        out[cid] = (obj, usr)
    return out


def main():
    res = json.load(io.open(os.path.join(EVID, "results.json"), encoding="utf-8"))
    state = json.load(io.open(os.path.join(EVID, "state.json"), encoding="utf-8"))
    manual = passos_manual()
    ids = [c for c in ORDEM if c in res]
    inicio = min(res[c]["started_at"] for c in ids)
    fim = max(res[c].get("finished_at", res[c]["started_at"]) for c in ids)
    total_chk = sum(len(res[c]["checks"]) for c in ids)
    total_ok = sum(1 for c in ids for k in res[c]["checks"] if k["ok"])
    total_fig = sum(len(res[c]["figures"]) for c in ids)

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    for m in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, m, Cm(2.0))
    st = doc.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(10)
    for name in ("Heading 1", "Heading 2", "Heading 3", "Title"):
        doc.styles[name].font.color.rgb = ROXO

    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.LEFT
    r = t.add_run(u"Script Scheduling Service (SSS)")
    r.font.size = Pt(14)
    r.font.color.rgb = ROXO
    doc.add_heading(u"Evidências de Homologação — %s real (Oracle e agente)" % INSTALACAO, 0)
    doc.add_paragraph(
        u"Execução real dos casos de teste do Manual de Homologação (UI Freeze, versão 2.5) sobre o ambiente %s: "
        u"banco Oracle, servidor web na porta %s e o agente %s executando os scripts de verdade. "
        u"Cada caso foi executado no navegador por um roteiro automatizado, que conferiu na própria página o "
        u"resultado esperado e capturou as telas." % (INSTALACAO, ENDERECO.split(":")[-1], AGENTE))
    kv_table(doc, [
        (u"Data da execução", u"%s a %s (horário de Brasília, o mesmo das telas)" % (local(inicio), fim_local(inicio, fim))),
        (u"Ambiente", u"%s — %s (Python %s) em http://%s, banco Oracle 19c (driver thick)"
         % (INSTALACAO, SERVIDOR_WEB, PYTHON, ENDERECO)),
        (u"Agente", AGENTE + u" (Linux), ambientes CLONE2, CLONE1, CLONE6, CLONE7 e GFPREPROD; "
                             u"interpretadores PYTHON3, BASH e SH"),
        (u"Base", u"Manual de Homologação — UI Freeze 2.5 (17/10/2026), adaptado aos dados do DEV"),
        (u"Commit de referência", RODADA["commit"]),
        (u"Execução", u"Roteiro dev/others/homologation/tools/capture_evidence.js (Chrome headless), %d verificações, "
                      u"%d figuras" % (total_chk, total_fig)),
        (u"Resultado geral", u"%d de %d verificações OK" % (total_ok, total_chk)),
        (u"Responsável pela homologação", u""),
    ])

    doc.add_heading(u"Sumário", 1)
    add_toc(doc)
    doc.add_page_break()

    # 1. Resumo
    doc.add_heading(u"1. Resumo da execução", 1)
    tb = doc.add_table(rows=1, cols=5)
    tb.style = "Table Grid"
    for i, h in enumerate((u"Caso", u"Título", u"Verificações", u"Figuras", u"Resultado")):
        cell_text(tb.rows[0].cells[i], h, bold=True)
        shade(tb.rows[0].cells[i], "4A0A64")
        tb.rows[0].cells[i].paragraphs[0].runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for c in ids:
        r = res[c]
        ok = sum(1 for k in r["checks"] if k["ok"])
        txt, cor = resultado_ct(c, r)
        row = tb.add_row().cells
        cell_text(row[0], c if c.startswith("CT") else u"—")
        cell_text(row[1], r["title"])
        cell_text(row[2], u"%d/%d" % (ok, len(r["checks"])))
        cell_text(row[3], str(len(r["figures"])))
        cell_text(row[4], txt, bold=True, color=cor)
    set_col_widths(tb, (1.6, 9.2, 2.2, 1.6, 2.4))
    doc.add_paragraph()

    # 2. Preparacao
    doc.add_heading(u"2. Preparação do ambiente", 1)
    doc.add_heading(u"2.1 Servidor web e agente", 2)
    for txt in (
            RODADA.get("web", u"Servidor web do DEV iniciado com bin/start_local.sh 18000 (Python 3.6.15), ligado "
                              u"ao Oracle do DEV."),
            RODADA.get("agente", _AGENTE_PADRAO),
            RODADA.get("seed_scripts", u"Scripts do seed: o cadastro aponta para /opt/automacoes/scripts/utilitarios/, "
                       u"instalado nesta máquina como link simbólico para dev/scripts/utilitarios/ do repositório "
                       u"(aceito pelo CR-011)."),
            u"Arquivos de entrada reais nas pastas de entrada de cada ambiente e script (CR-014): clientes, notas e "
            u"extrato em texto e um lote de 3 GB de texto para a compactação longa."):
        doc.add_paragraph(txt, style="List Bullet")
    doc.add_heading(u"2.2 Usuários e senhas", 2)
    if MASSA_PROPRIA:
        usuarios = (u"Usuários do seed: admin (ADMINISTRADOR), op.prod (OPERADOR) e consulta (CONSULTA), com a senha "
                    u"inicial documentada no DEPLOYMENT.md §5.3. Massa própria do roteiro (caso PREPARO): o perfil "
                    u"%s (7 funcionalidades de operação, CLONE6, CLONE7 e GFPREPROD, os 14 utilitários do seed) e "
                    u"o usuário %s, criados ou reaproveitados pela tela pelo admin, com a mesma senha inicial "
                    u"documentada; o usuário fica inativo no encerramento. " % (PRF_RESTRITO, USR_RESTRITO))
    else:
        # Historico: seed das rodadas ate 20261030_r4 (antes do 11966d7).
        usuarios = (u"Usuários do seed do DEV: admin (ADMINISTRATOR), op.prod (OPERATOR_PROD), op.hml (OPERATOR_HML) e "
                    u"consulta (READ_ONLY), com a senha inicial documentada no DEPLOYMENT.md §5.3. ")
    doc.add_paragraph(
        usuarios + RODADA.get("senhas", _SENHAS_PADRAO) +
        u" Nenhuma senha aparece neste documento, nas telas capturadas ou no roteiro.")
    doc.add_heading(u"2.3 Massa criada pelas telas", 2)
    m = res.get("MASSA")
    if m:
        doc.add_paragraph(u"Antes do CT-04, cinco tickets reais foram criados pelo assistente de disparo e executados "
                          u"pelo agente:")
        for k in m["checks"]:
            if k["desc"].startswith(u"Ticket"):
                doc.add_paragraph(k["desc"] + (u" — " + k["detail"] if k.get("detail") else u""), style="List Bullet")
    doc.add_heading(u"2.4 Registros mantidos como evidência", 2)
    doc.add_paragraph(
        u"Os registros criados ficam no banco do DEV, identificados pela marca %s: tickets e "
        u"execuções, o ambiente %s_<hhmm> (inativo), o parâmetro sigiloso documento_cliente_hml, o "
        u"parâmetro ct24_valor_<hhmm> e as regras %s_DIARIA_<hhmm> (pausadas no encerramento). "
        % (STAMP, STAMP, STAMP) +
        u"Alterações de cadastro feitas para testar (caminho de script, vínculo de parâmetro, permissão "
        u"MANAGE_USERS do %s) foram desfeitas pela tela no próprio caso." % (u"OPERADOR" if MASSA_PROPRIA else
                                                                             u"OPERATOR_PROD") +
        (u" O perfil %s fica ativo e o usuário %s inativo, para a próxima rodada reaproveitar."
         % (PRF_RESTRITO, USR_RESTRITO) if MASSA_PROPRIA else u"") + RODADA.get("registros", u"") +
        u" Tudo está na trilha de auditoria.")

    # 3. Defeitos e observacoes
    doc.add_heading(u"3. Defeitos encontrados e corrigidos", 1)
    td = doc.add_table(rows=1, cols=4)
    td.style = "Table Grid"
    for i, h in enumerate((u"Defeito", u"Onde", u"Causa", u"Situação")):
        cell_text(td.rows[0].cells[i], h, bold=True)
        shade(td.rows[0].cells[i], "EFE7F3")
    for d in DEFEITOS:
        row = td.add_row().cells
        for i, v in enumerate(d):
            cell_text(row[i], v)
    set_col_widths(td, (3.6, 4.0, 6.0, 3.4))
    doc.add_paragraph()
    doc.add_heading(u"4. Observações e diferenças em relação ao manual", 1)
    for o in OBSERVACOES:
        doc.add_paragraph(o, style="List Bullet")

    # 5. Casos
    doc.add_page_break()
    doc.add_heading(u"5. Casos de teste executados", 1)
    fig_n = 0
    for c in ids:
        r = res[c]
        doc.add_heading((u"%s — %s" % (c, r["title"])) if c.startswith("CT") else r["title"], 2)
        obj, usr = manual.get(c, (u"", u""))
        linhas = []
        if obj:
            linhas.append((u"Objetivo", obj))
        if usr:
            linhas.append((u"Usuário(s)", usr))
        if c in ADAPTACAO:
            linhas.append((u"Adaptação ao DEV", ADAPTACAO[c]))
        linhas.append((u"Executado em", local(r["started_at"])))
        if linhas:
            kv_table(doc, linhas)
        doc.add_heading(u"Verificações executadas", 3)
        tv = doc.add_table(rows=1, cols=4)
        tv.style = "Table Grid"
        for i, h in enumerate((u"#", u"Verificação (resultado esperado)", u"Obtido", u"Resultado")):
            cell_text(tv.rows[0].cells[i], h, bold=True)
            shade(tv.rows[0].cells[i], "EFE7F3")
        for n, k in enumerate(r["checks"], 1):
            row = tv.add_row().cells
            cell_text(row[0], str(n))
            cell_text(row[1], k["desc"])
            cell_text(row[2], k.get("detail", u""), size=8)
            cell_text(row[3], u"OK" if k["ok"] else u"Não OK", bold=True, color=VERDE if k["ok"] else VERMELHO)
        set_col_widths(tv, (0.8, 8.0, 6.2, 2.0))
        if r["notes"]:
            doc.add_heading(u"Observações", 3)
            for n in r["notes"]:
                doc.add_paragraph(n, style="List Bullet")
        if r["figures"]:
            doc.add_heading(u"Telas", 3)
        for f in r["figures"]:
            fig_n += 1
            path = os.path.join(EVID, f["file"])
            w, h = png_size(path)
            largura = 16.5
            altura = largura * h / float(w)
            if altura > 21.5:
                largura = 21.5 * w / float(h)
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.add_run().add_picture(path, width=Cm(largura))
            cap = doc.add_paragraph()
            cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            rr = cap.add_run(u"Figura %d — %s" % (fig_n, f["caption"]))
            rr.italic = True
            rr.font.size = Pt(9)
            u = cap.add_run(u"  (%s)" % f["url"])
            u.font.size = Pt(8)
            u.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
        doc.add_heading(u"Registro", 3)
        txt, cor = resultado_ct(c, r)
        reg = [(u"Resultado", txt)]
        if c in RESSALVA:
            reg.append((u"Ressalva", RESSALVA[c]))
        reg.append((u"Executado por", u"Roteiro automatizado capture_evidence.js, em %s" % DATE_BR))
        reg.append((u"Conferido por / data", u""))
        tr = kv_table(doc, reg)
        tr.rows[0].cells[1].paragraphs[0].runs[0].bold = True
        tr.rows[0].cells[1].paragraphs[0].runs[0].font.color.rgb = cor

    os.makedirs(os.path.dirname(SAIDA), exist_ok=True)
    doc.save(SAIDA)
    resumo_md(res, ids, inicio, fim, total_ok, total_chk, fig_n)
    print("gerado:", SAIDA, "| casos:", len(ids), "| verificacoes:", total_ok, "/", total_chk, "| figuras:", fig_n)


def resumo_md(res, ids, inicio, fim, total_ok, total_chk, total_fig):
    """Resumo em Markdown ao lado do .docx (como o registro do UI Freeze de 18/10)."""
    nao_ok = [(c, k) for c in ids for k in res[c]["checks"] if not k["ok"]]
    linhas = [
        u"# Homologação no %s real: Registro de Evidências" % INSTALACAO, u"",
        u"**Data:** %s a %s (horário de Brasília)" % (local(inicio), fim_local(inicio, fim)), u"",
        u"**Ambiente:** %s, banco Oracle, %s em `%s`, agente `%s`" % (INSTALACAO, SERVIDOR_WEB, ENDERECO, AGENTE),
        u"**Resultado geral:** %d de %d verificações OK; %d figuras." % (total_ok, total_chk, total_fig), u"",
        u"Documento completo, com as telas: `%s` (mesma pasta). "
        u"Gerado por `dev/others/homologation/tools/capture_evidence.js` e `build_evidence_docx.py`; o resultado bruto "
        u"de cada verificação está em `dev/others/homologation/evidence_%s/results.json`. Nenhuma senha foi "
        u"registrada." % (os.path.basename(SAIDA), RUN_TAG), u"",
        u"## Resultado por caso", u"",
        u"| Caso | Título | Verificações | Figuras | Resultado |", u"|---|---|---|---|---|",
    ]
    for c in ids:
        r = res[c]
        txt, _cor = resultado_ct(c, r)
        linhas.append(u"| %s | %s | %d/%d | %d | %s |" % (c if c.startswith("CT") else u"—", r["title"],
                      sum(1 for k in r["checks"] if k["ok"]), len(r["checks"]), len(r["figures"]), txt))
    linhas += [u"", u"## Defeitos encontrados e corrigidos", u""]
    for d in DEFEITOS:
        linhas.append(u"- **%s** (`%s`): %s %s" % d)
    if not DEFEITOS:
        linhas.append(u"Nenhum.")
    linhas += [u"", u"## Observações e diferenças em relação ao manual", u""]
    linhas += [u"- " + o for o in OBSERVACOES]
    linhas += [u"", u"## Ressalvas", u""]
    linhas += [u"- **%s:** %s" % (c, t) for c, t in sorted(RESSALVA.items())]
    linhas += [u"", u"## Verificações que não passaram", u""]
    linhas += ([u"- %s: %s (%s)" % (c, k["desc"], k.get("detail", u"")) for c, k in nao_ok] or [u"Nenhuma."])
    md = os.path.join(os.path.dirname(SAIDA), "SSS_HOMOLOGATION_EVIDENCE_%s%s.md" % (DATE_ISO, SUFFIX))
    io.open(md, "w", encoding="utf-8").write(u"\n".join(linhas) + u"\n")
    print("gerado:", md)


if __name__ == "__main__":
    main()
