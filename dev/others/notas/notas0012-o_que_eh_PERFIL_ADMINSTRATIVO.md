Analyzed form.html:L1-83
Ran check all effects of is_admin in services and rbac

O marcador **`Perfil administrativo`** (coluna `is_admin = 'Y'` em `tbsss_profiles`, tela [form.html](file:///portaloptrib/TESHUVA/SSS/DEV/script_scheduling_service/src/sss/web/templates/admin_profiles/form.html#L68-L72)) define que o perfil tem **acesso administrativo irrestrito (superusuário)** no SSS.

### O que ele libera automaticamente
Quando está marcado (como no perfil `ADMINISTRADOR`), qualquer usuário ativo desse perfil:

* **Dispensa a matriz de permissões:** tem acesso automático a **todas as 14 funcionalidades**, **todos os ambientes** e **todos os scripts** — inclusive novos ambientes ou scripts criados no futuro, sem precisar marcá-los na matriz.
* **Privilégios exclusivos de administrador** (mesmo se um perfil operacional receber funcionalidades administrativas):
  * Usar **Prioridade 1** (mais alta) em tickets e agendamentos.
  * **Reexecutar** tickets de outros usuários (operadores só reexecutam os próprios).
  * **Ver logins reais** de outros solicitantes e filtrar por solicitante na fila de tickets.
  * **Criar, editar, desativar ou redefinir senha** de outros administradores e perfis administrativos.
  * Configurar **expressões regulares (regex)** no Dicionário de Parâmetros.

### O que ele **NÃO** dispensa
* **Regras de negócio e segurança do catálogo:** o script ainda precisa estar **Ativo**, o ambiente precisa estar **Ativo** e o script precisa estar **homologado** naquele ambiente (`tbsss_script_env`).
* **Status ativo:** o próprio usuário e o próprio perfil precisam estar ativos (`active = 'Y'`).

### Proteções do sistema
* Um administrador **não pode remover** o marcador `Perfil administrativo` nem desativar o **próprio perfil** (ou o **último administrador ativo** do sistema).
* Apenas um administrador pode criar ou alterar um perfil com esse marcador.