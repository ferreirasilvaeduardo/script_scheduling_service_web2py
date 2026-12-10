# Documentação Técnica: Implantação e Resolução de Problemas do SSS

## 1. Contexto e Topologia da Arquitetura

O **Script Scheduling Service (SSS)** foi implantado no servidor corporativo sob isolamento hermético (sem acesso externo à internet e sem Git no servidor de aplicação).

* **Servidor de Destino:** `10.129.164.55` (usuário `mastersafgf`)
* **Bastion / Jump Host:** `10.238.10.109` (Clone 7)
* **Interpretador Python Homologado:** `/portaloptrib/TESHUVA/sparta/python3.8/bin/python3` (Python 3.8.5)
* **Ambientes e Portas:**
  * **DEV:** `/portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service` (Web na porta `18000`, prefixo Oracle `tbsdev_`)
  * **PROD:** `/portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service` (Web na porta `18001`, prefixo Oracle `tbsprd_`)
* **Topologia de Processos por Ambiente:**
  * 1 Nó Web (`web0001`)
  * 5 Agentes de Execução (`agente0001` a `agente0005`), associados respectivamente aos nós lógicos `GFPREPROD`, `CLONE2`, `CLONE1`, `CLONE6` e `CLONE7`.

---

## 2. Diagnóstico dos Incidentes Encontrados

Durante a inicialização e validação inicial do ambiente via `scripts/check_env.py` e tentativa de autenticação na interface Web, foram identificados os seguintes erros:

1. **`Sondagem do candidato Oracle 'thick' falhou: codigo=IMPORT_ERROR categoria=LIBRARY`**
   * *Causa Raiz:* O subprocesso de sondagem não encontrou os binários de bibliotecas dinâmicas do cliente Oracle (`libclntsh.so`) no caminho de busca do sistema (`LD_LIBRARY_PATH`), pois a sessão de execução do shell não carregava as variáveis corporativas.
2. **`ModuleNotFoundError: No module named 'oracledb'`**
   * *Causa Raiz:* O pacote moderno `python-oracledb` não se encontrava instalado no ambiente Python 3.8 corporativo. O driver disponível e funcional no servidor era o clássico `cx_Oracle` (versão para Oracle 12c).
3. **`HTTP 500` no login (`ocorrencia=195303d65f43` - `Falha fatal: candidato forçado 'thick' falhou`)**
   * *Causa Raiz:* O processo `web0001` havia sido iniciado antes da reconfiguração do driver e sem as bibliotecas carregadas na memória do processo. A configuração mantinha `driver_mode = auto`/`thick`, falhando antes de acionar a contingência.

---

## 3. Ações Corretivas Aplicadas

### 3.1 Identificação das Bibliotecas do Oracle 12c
A varredura no servidor localizou as bibliotecas compartilhadas do cliente 12c no caminho:
* **`ORACLE_HOME`:** `/opt/oracle/product/12c/client`
* **Diretório de Bibliotecas (`LD_LIBRARY_PATH`):** `/opt/oracle/product/12c/client/lib`

### 3.2 Criação do Arquivo de Ambiente Isolado (`instance/env.sh`)
Para evitar alterações invasivas no `~/.bash_profile` do usuário corporativo e proteger as definições contra sobrescrita durante futuras atualizações de código na pasta `bin/`, foi criado um arquivo de variáveis dedicado dentro da pasta imutável `instance/`:

```bash
cat << 'EOF' > /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/instance/env.sh
export PYTHON="/portaloptrib/TESHUVA/sparta/python3.8/bin/python3"
export ORACLE_HOME="/opt/oracle/product/12c/client"
export SSS_IC_DIR="/opt/oracle/product/12c/client/lib"
export LD_LIBRARY_PATH="/opt/oracle/product/12c/client/lib:$LD_LIBRARY_PATH"
export SSS_LOCALE="en_US.utf8"
export LC_ALL="en_US.utf8"
export LANG="en_US.utf8"
EOF
chmod 600 /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/instance/env.sh

# Replicação para o ambiente de PROD
cp -p /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/instance/env.sh \
      /portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service/instance/env.sh
```

### 3.3 Forçamento do Driver para `cx_oracle`
Nos arquivos de configuração de banco de dados (`instance/common.ini`), o modo do driver foi explicitado para utilizar diretamente a biblioteca homologada:

```bash
sed -i 's/driver_mode = auto/driver_mode = cx_oracle/' /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/instance/common.ini
sed -i 's/driver_mode = auto/driver_mode = cx_oracle/' /portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service/instance/common.ini
```

### 3.4 Reinicialização Controlada dos Serviços

Com o ambiente carregado na sessão:
```bash
source /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/instance/env.sh

# Reinício em DEV
cd /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service
bin/sss-ctl.sh stop
bin/sss-ctl.sh start

# Reinício em PROD
cd /portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service
bin/sss-ctl.sh stop
bin/sss-ctl.sh start
```

---

## 4. Topologia de Túneis SSH e Acesso Local

O tráfego HTTP das portas Web foi viabilizado por meio de duas pernas de túnel SSH:

```
[ Navegador Local ] 
       │ (18000 / 18001)
       ▼
[ Máquina Local ] ──── SSH Tunnel ────► [ Bastion / Clone 7 (10.238.10.109) ]
                                                        │
                                                   SSH Tunnel
                                                        │
                                                        ▼
                                       [ Servidor Destino (10.129.164.55) ]
                                          ├── DEV Web (127.0.0.1:18000)
                                          └── PROD Web (127.0.0.1:18001)
```

1. **Perna Servidor Destino $\leftrightarrow$ Bastion (`10.238.10.109`):**
   * Gerenciada pelo script `/portaloptrib/TESHUVA/SSS/.bkp/sss_tunel-109/sss-tunel-109.sh` mantido em execução na Clone 7.
2. **Perna Bastion $\leftrightarrow$ Máquina Local:**
   * Conexão estabelecida apontando para as portas locais `18000` (DEV) e `18001` (PROD):
     ```bash
     ssh -L 18000:127.0.0.1:18000 -L 18001:127.0.0.1:18001 mastersafgf@10.238.10.109 -N
     ```

---

## 5. Roteiro de Verificação e Homologação

Para validar a integridade dos serviços em qualquer momento:

```bash
# 1. Checagem de portas ativas no servidor destino
netstat -tulpn 2>/dev/null | grep -E "18000|18001"

# 2. Checagem de processos ativos (deve listar 12 daemons Python)
ps -ef | grep run_ | grep -v grep

# 3. Status individual via control script
cd /portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service && bin/sss-ctl.sh status
cd /portaloptrib/TESHUVA/SSS/PROD/script_scheduling_service && bin/sss-ctl.sh status
```