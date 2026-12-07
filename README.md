# Dashboard de Demandas de Regras e PdC's

Dashboard em Dash para acompanhamento gerencial de demandas e consultas técnicas do Jira.

## Funcionalidades

- visão geral com Kanban e filtros;
- resultados mensais e anuais;
- alocação por responsáveis e participantes;
- linha do tempo anual com campos recolhíveis;
- detalhes dos tickets e links para o Jira;
- modos claro e escuro;
- sincronização manual dos dados do Jira e da aba `Acompanhamento Cartas` do SharePoint.

Na aba **Etapas gerais**, tickets do tipo Jira `Estudo` aparecem em uma coluna própria, divididos entre em andamento e finalizados. Eles seguem separados dos totais de demandas e consultas técnicas e respeitam os filtros de espaço e período.

## Configuração local

Crie um ambiente virtual, instale as dependências e configure as variáveis descritas em `.env.example` no ambiente do sistema.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe .\app.py
```

A aplicação fica disponível em `http://127.0.0.1:8060`.

## Consultar demandas de Procedimentos

A URL Appfire de Procedimentos fica no arquivo local `.procedimentos-feed-url`, ignorado pelo Git. O botão **Atualizar dados** lê esse feed e inclui os itens de PDC em todas as abas. O filtro **Espaço** alterna entre Regras, Procedimentos e Ambos, com **Ambos** selecionado inicialmente; nas abas de acompanhamento, ele também vale para Visão geral, Alocação por pessoa, Linha do tempo, Cards e exportação Excel. Na hospedagem, configure `JIRA_PROCEDIMENTOS_FEED_URL` no ambiente do servidor.

No terminal PowerShell, dentro desta pasta, execute:

```powershell
.\.venv\Scripts\python.exe .\consultar_demandas_procedimentos.py
```

O comando lê a entidade `Issues` diretamente do Appfire e mostra a chave e o tipo de todas as issues retornadas pelo JQL do conector. O título também aparece quando o campo `Resumo` está selecionado no conector. Ele não grava snapshot nem modifica a base do dashboard. A consulta pode demorar conforme o tamanho e o tempo de resposta do feed. Se o Appfire devolver páginas vazias continuamente, a leitura para após três minutos sem novos registros, sem concluir que o projeto não tem issues. Para esperar mais tempo, acrescente `--max-wait 600` ao comando.

## Dados e segurança

Credenciais, tokens, snapshots do Jira e cache de membros não são versionados. Configure as credenciais como variáveis de ambiente no servidor. Nunca envie esses valores ao repositório.

O snapshot local do Jira é criado por `sync_jira.py`. As cartas são lidas diretamente de
`Z:\GRPC\09.Administrativo\atualização de planilha de demandas GRPC.xlsm` (via o caminho UNC equivalente
`\\AGM\GEREG\GRPC\09.Administrativo\...`). O arquivo é processado em memória e nenhuma cópia local da planilha é criada. A aplicação
persiste somente os registros normalizados da aba `Acompanhamento Cartas`, para que a tela continue disponível
caso uma atualização posterior falhe.

O caminho pode ser alterado por `LETTERS_WORKBOOK_PATH`. Em servidores Linux, o link do OneDrive é usado
quando o compartilhamento de rede não está acessível. No Windows, esse fallback precisa de
`LETTERS_ALLOW_REMOTE_FALLBACK=true`. O cache de registros pode usar
um volume persistente por meio de `SHAREPOINT_CARDS_CACHE_PATH`.

Para links protegidos, o fallback de servidor usa uma aplicação Microsoft Entra com permissão de aplicação
`Files.Read.All`: configure `MICROSOFT_TENANT_ID`, `MICROSOFT_CLIENT_ID` e `MICROSOFT_CLIENT_SECRET`.

No aplicativo local para Windows, também é possível usar a sessão corporativa do módulo Microsoft Graph sem
configurar segredo de aplicação. Execute `autenticar_sharepoint.cmd` uma vez, conclua o login com a conta que
tem acesso à planilha e volte ao dashboard. A sessão fica protegida no perfil do Windows e é reutilizada nas
próximas atualizações.

Se a política do tenant bloquear o aplicativo padrão Microsoft Graph Command Line Tools com `AADSTS50105`, um
administrador deve atribuir o usuário ao aplicativo empresarial e consentir `Files.Read`. Como alternativa,
configure `MICROSOFT_CLIENT_ID` e `MICROSOFT_TENANT_ID` de uma aplicação pública corporativa autorizada antes
de executar o autenticador. Para execução sem usuário em servidor, use as três credenciais de aplicação
descritas acima.

Ao clicar em **Atualizar dados**, o mesmo processo atualiza o Jira, as equipes autorizadas e a aba
`Acompanhamento Cartas`. Se uma fonte falhar, as demais continuam sendo atualizadas e o último conjunto válido
da fonte com falha é preservado.

## Servidor

O objeto WSGI está exposto como `app:server`. O `Procfile` inclui um comando Gunicorn para hospedagem em ambiente Linux.

### Persistência e sincronização automática

Na Railway, conecte um **Volume** ao serviço `dash-regras` com ponto de montagem `/data`.
O dashboard usa automaticamente `RAILWAY_VOLUME_MOUNT_PATH` para guardar somente o snapshot
DuckDB do Jira e os caches normalizados de equipes e cartas, além do estado da última
sincronização. A planilha não é copiada para o volume. O volume precisa ser anexado ao
serviço em execução; arquivos gravados durante o build não persistem nele.

Em hospedagens diferentes, defina `DASHBOARD_DATA_DIR` para um diretório persistente.
Os caminhos individuais `JIRA_SNAPSHOT_PATH`, `ATLASSIAN_TEAM_CACHE_PATH`,
`SHAREPOINT_CARDS_CACHE_PATH` e `DASHBOARD_REFRESH_STATUS_PATH` têm precedência.

Na Railway, a primeira atualização começa ao iniciar se o snapshot estiver ausente ou
antigo, ou se o cache de cartas estiver ausente. Depois, o processo atualiza as fontes
a cada 30 minutos. Ajuste com `DASHBOARD_AUTO_SYNC_MINUTES`; use `0` para desativar.
Na execução local, a atualização automática vem desativada por padrão. O botão
**Atualizar dados** continua disponível em todos os ambientes. Jira, equipes e cartas
são buscados em paralelo e o resultado de cada fonte aparece no painel de atualização.
Se uma fonte falhar, a última base válida dessa fonte é mantida. O horário exibido é o
da última atualização bem-sucedida, e uma falha na tentativa mais recente é indicada.

O serviço usa um único processo Gunicorn. Caso seja necessário aumentar o número de
processos ou réplicas, mova o agendamento e o estado compartilhado para um coordenador
externo antes da mudança para evitar sincronizações simultâneas.
