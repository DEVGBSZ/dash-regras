# Dashboard de Demandas de Regras e PdC's

Dashboard em Dash para acompanhamento gerencial de demandas e consultas técnicas do Jira.

## Funcionalidades

- visão geral com Kanban e filtros;
- resultados mensais e anuais;
- alocação por responsáveis e participantes;
- linha do tempo anual com campos recolhíveis;
- detalhes dos tickets e links para o Jira;
- modos claro e escuro;
- sincronização manual e automática dos conectores Jira de Regras, PdC e Cartas.

Na aba **Etapas gerais**, tickets do tipo Jira `Estudo` aparecem em uma coluna própria, divididos entre em andamento e finalizados. Eles seguem separados dos totais de demandas e consultas técnicas e respeitam os filtros de espaço e período.

## Configuração local

Crie um ambiente virtual, instale as dependências e configure as variáveis descritas em `.env.example` no ambiente do sistema.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe .\app.py
```

A aplicação fica disponível em `http://127.0.0.1:8060`. Ao iniciar com
`app.py`, digite `r` e Enter no mesmo terminal para reiniciar, ou `q` e Enter
para encerrar.

Para iniciar com reinício pelo terminal, use:

```powershell
& "$env:TEMP\grpc-xlsx-python\python.exe" .\rodar_dashboard.py
```

Na mesma janela, digite `r` e pressione Enter para reiniciar. Digite `q` e Enter
para encerrar. Ao reiniciar, atualize a página do navegador se necessário.

### Executável local para Windows

Para gerar o `.exe` com as dependências instaladas, execute:

```powershell
.\build_exe.ps1 -PythonPath ".\.venv\Scripts\python.exe"
```

O arquivo fica em `dist\Dashboard GRPC - Atualizacao Automatica.exe`. Se existirem os
arquivos locais `.procedimentos-feed-url` e `.cartas-feed-url`, o script os coloca ao
lado do executável. Mantenha-os na mesma pasta para consultar esses conectores sem
variáveis de ambiente. Eles contêm URLs de acesso e são configurações privadas.

Enquanto o executável estiver aberto, o dashboard atualiza os dados a cada 30 minutos
e mantém o botão de atualização manual. Para mudar o intervalo, defina
`DASHBOARD_AUTO_SYNC_MINUTES` antes de abrir o `.exe`; `0` desativa a atualização
automática. O executável grava o snapshot Jira e o cache de equipes em
`%LOCALAPPDATA%\Dashboard GRPC`. Ao fechar o executável, as atualizações param.

## Consultar demandas de Procedimentos

A URL Appfire de Procedimentos fica no arquivo local `.procedimentos-feed-url`, ignorado pelo Git. O botão **Atualizar dados** lê esse feed e inclui os itens de PDC em todas as abas. O filtro **Espaço** alterna entre Regras, Procedimentos e Ambos, com **Ambos** selecionado inicialmente; nas abas de acompanhamento, ele também vale para Visão geral, Alocação por pessoa, Linha do tempo, Cards e exportação Excel. Na hospedagem, configure `JIRA_PROCEDIMENTOS_FEED_URL` no ambiente do servidor.

No terminal PowerShell, dentro desta pasta, execute:

```powershell
.\.venv\Scripts\python.exe .\consultar_demandas_procedimentos.py
```

O comando lê a entidade `Issues` diretamente do Appfire e mostra a chave e o tipo de todas as issues retornadas pelo JQL do conector. O título também aparece quando o campo `Resumo` está selecionado no conector. Ele não grava snapshot nem modifica a base do dashboard. A consulta pode demorar conforme o tamanho e o tempo de resposta do feed. Se o Appfire devolver páginas vazias continuamente, a leitura para após três minutos sem novos registros, sem concluir que o projeto não tem issues. Para esperar mais tempo, acrescente `--max-wait 600` ao comando.

## Consultar registros de Cartas

No PowerShell, dentro desta pasta, execute:

```powershell
.\.venv\Scripts\python.exe .\consultar_cartas.py
```

O comando mostra chave, título, status, número da carta, processo/SEI, responsável,
recebimento e data de envio diretamente do conector Appfire de Cartas. Campos vazios ou não exportados aparecem
como `[não exportado]`. Ele não altera o snapshot do dashboard. Se o Appfire continuar
enviando páginas vazias, a consulta informa que não foi concluída; não interpreta
isso como ausência de cartas. Para investigar mais páginas, use
`--max-empty-pages 12 --max-wait 180`.

Se os três conectores começarem a devolver páginas vazias com `@odata.nextLink`,
o problema está na extração do Appfire. No editor de cada conector, marque
**Do not use cache for next refresh**, salve e tente a sincronização novamente.
O dashboard preserva o último snapshot válido e interrompe cedo as consultas
dependentes de um feed cuja tabela `Issues` falhou.

## Dados e segurança

Credenciais, tokens, snapshots do Jira e cache de membros não são versionados. Configure as credenciais como variáveis de ambiente no servidor. Nunca envie esses valores ao repositório.

O snapshot local do Jira é criado por `sync_jira.py`. Cartas agora são lidas do
conector Appfire do projeto `CARTA`, configurado por `JIRA_CARTAS_FEED_URL` ou pelo
arquivo local `.cartas-feed-url`, ignorado pelo Git. O feed é guardado no mesmo
snapshot DuckDB de Regras e PdC. A planilha anterior não é mais consultada. Em caso
de falha do conector, o último conjunto válido de cartas do Jira é preservado.

No conector atual, o número do processo está no campo **Processo SEI** e o endereço
do processo está em **Link do SEI**. Para cartas enviadas, selecione também
**Envio da Carta** (tipo data) no Appfire. O dashboard só exibe a data de envio
quando esse campo contém um valor no Jira. Depois de alterar a seleção de campos,
salve o conector e execute `consultar_cartas.py` para conferir o retorno.

Quando o Appfire exporta o responsável vazio, a sincronização consulta o responsável
diretamente no Jira, desde que `ATLASSIAN_EMAIL` e `ATLASSIAN_API_TOKEN` estejam
configurados no ambiente em que o dashboard roda. Sem essas credenciais, a ficha
indica **Não informado**; o nome do relator não substitui o responsável.
Essa mesma consulta traz os tickets vinculados à carta e mostra seus links na ficha
quando o Jira registra vínculos. Cartas sem vínculos não exibem essa seção.

Ao clicar em **Atualizar dados**, o mesmo processo atualiza os três conectores Jira e as equipes autorizadas.
Se uma fonte falhar, as demais continuam sendo atualizadas e o último conjunto válido
da fonte com falha é preservado.
O progresso acompanha as páginas e entidades de cada conector. Se o Appfire de Cartas
retornar seis páginas vazias consecutivas ou ultrapassar 90 segundos, a tentativa
termina com aviso e mantém as cartas da última sincronização válida.

## Servidor

O objeto WSGI está exposto como `app:server`. O `Procfile` inclui um comando Gunicorn para hospedagem em ambiente Linux.

### Persistência e sincronização automática

Na Railway, conecte um **Volume** ao serviço `dash-regras` com ponto de montagem `/data`.
O dashboard usa automaticamente `RAILWAY_VOLUME_MOUNT_PATH` para guardar somente o snapshot
DuckDB do Jira, o cache de equipes e o estado da última sincronização. O volume precisa ser anexado ao
serviço em execução; arquivos gravados durante o build não persistem nele.

Em hospedagens diferentes, defina `DASHBOARD_DATA_DIR` para um diretório persistente.
Os caminhos individuais `JIRA_SNAPSHOT_PATH`, `ATLASSIAN_TEAM_CACHE_PATH`,
`DASHBOARD_REFRESH_STATUS_PATH` têm precedência.

Na Railway, a primeira atualização começa ao iniciar se o snapshot estiver ausente ou
antigo, ou se o feed de Cartas ainda não constar no snapshot. Depois, o processo atualiza as fontes
a cada 30 minutos. Ajuste com `DASHBOARD_AUTO_SYNC_MINUTES`; use `0` para desativar.
Na execução local, a atualização automática vem desativada por padrão. O botão
**Atualizar dados** continua disponível em todos os ambientes. Os três feeds Jira e
a lista de equipes são atualizados; o resultado de cada fonte aparece no painel de atualização.
Se uma fonte falhar, a última base válida dessa fonte é mantida. O horário exibido é o
da última atualização bem-sucedida, e uma falha na tentativa mais recente é indicada.

O serviço usa um único processo Gunicorn. Caso seja necessário aumentar o número de
processos ou réplicas, mova o agendamento e o estado compartilhado para um coordenador
externo antes da mudança para evitar sincronizações simultâneas.

## Filtro da iniciativa de Cartas

Para excluir as cartas da iniciativa Histórico já na origem, configure a JQL do conector Appfire de Cartas como:

```jql
project = CARTA AND issuekey in portfolioChildIssuesOf("CARTA-15") AND issuetype in ("Carta Recebida", "Carta Enviada")
```

CARTA-15 é a iniciativa Controle de Processos. O dashboard confirma a hierarquia no Jira quando `ATLASSIAN_EMAIL` e `ATLASSIAN_API_TOKEN` estão configurados. Sem essas credenciais, ele usa o recorte definido no conector Appfire.

Para filtrar as cartas por Regra, PdC ou Regra e PdC, selecione também o campo
personalizado **Tipo** (`customfield_10159`) na seção **Custom** do conector.
**Tipo de item** é outro campo e deve continuar selecionado para distinguir
Cartas Recebidas e Enviadas dos épicos.
