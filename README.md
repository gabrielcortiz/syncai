# SyncAI

O SyncAI é um projeto acadêmico individual de Engenharia de Software da UNIPAMPA para o Marco 3 da disciplina de Laboratório de Engenharia de Software Aplicada em Negócios I. Seu objetivo é reduzir o trabalho manual de atualização de tarefas em ferramentas como o Trello a partir de atas e outros documentos de projeto. Toda alteração externa dependerá da aprovação humana da proposta correspondente.

## Demonstração

O SyncAI identifica no documento analisado que a tarefa "implementar tela de login" foi concluída e propõe mover o cartão para **Concluído**. A alteração só é aplicada no Trello após a aprovação humana.

![Tela Revisão de sugestões do SyncAI com a proposta de mudar o status da tarefa "implementar tela de login" de "Em andamento" para "Concluído", com evidência, justificativa e botões Aprovar, Editar e Rejeitar](docs/images/revisao-sugestoes.png)

<table>
  <tr>
    <th>Antes da aprovação</th>
    <th>Depois da aprovação</th>
  </tr>
  <tr>
    <td><img src="docs/images/trello-antes.png" alt="Quadro do Trello antes da aprovação, com o cartão &quot;implementar tela de login&quot; na lista Em andamento"></td>
    <td><img src="docs/images/trello-depois.png" alt="Quadro do Trello depois da aprovação, com o cartão &quot;implementar tela de login&quot; na lista Concluído"></td>
  </tr>
</table>

A seção **Histórico** registra cada sugestão com a decisão humana e o resultado da execução.

![Tela Histórico do SyncAI com três registros do Trello; o cabeçalho da tabela e a primeira linha, referente à tarefa "implementar tela de login" executada, estão destacados](docs/images/historico.png)

## Funcionalidades

A interface Streamlit aceita arquivos TXT em UTF-8, com ou sem BOM, e texto colado manualmente. Após a validação, o conteúdo é exibido como texto simples. O limite é de 1 MB (1.000.000 bytes) por documento. Arquivos com extensão diferente de TXT, codificação inválida, conteúdo vazio ou caracteres de controle inválidos geram mensagens de erro.

A ação **Validar documento** funciona localmente. **Analisar com Gemini** envia o texto ao provedor e consulta um catálogo local de tarefas fictícias associado à ata de demonstração. A interface exibe as propostas com evidências, justificativas e alertas para revisão humana.

## Execução local

Use Python 3.11 ou superior. Em Linux, macOS ou WSL, execute na raiz do projeto:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

No PowerShell, crie o ambiente com `python -m venv .venv` e ative com `.\.venv\Scripts\Activate.ps1`. Os comandos de instalação e execução são os mesmos.

Para habilitar a análise, use `.env.example` como modelo para criar um `.env` local, ou use seu arquivo existente. Configure `GEMINI_API_KEY` sem versionar o arquivo. `GEMINI_MODEL` é opcional e assume `gemini-3.5-flash-lite`. A validação local funciona sem chave.

Abra o endereço exibido pelo Streamlit, envie [a ata fictícia](examples/ata_reuniao.txt) em **Análise de documentos** e selecione **Analisar com Gemini**. A barra lateral dá acesso à revisão e ao [catálogo de demonstração](examples/demo_tasks.py).

## Revisão humana e execução local

1. Compare o valor atual com a proposta em **Revisão de sugestões**. Use os indicadores e o filtro para acompanhar as decisões. Todos os itens começam pendentes. Os alertas aparecem no card, e a evidência e a justificativa ficam em uma seção expansível.
2. Clique em **Editar** e depois em **Salvar edição** para corrigir o valor antes de decidir. Prazos usam `AAAA-MM-DD`. Títulos, responsáveis e status aceitam texto de uma linha, com até 300 caracteres. Campos vazios não são aceitos nesta etapa. A interface preserva a proposta original e identifica o valor manual, que passa por verificações locais. A justificativa e os alertas do Validador se referem à proposta original.
3. Escolha **Aprovar** ou **Rejeitar**. Para aprovar uma proposta com alertas, confirme que os examinou e decidiu prosseguir com o valor em revisão. Uma proposta aprovada ainda pode ser rejeitada antes da aplicação.
4. Confira a lista selecionada e clique em **Aplicar alterações aprovadas**. O Executor compara cada campo com o valor exibido na revisão, bloqueia propostas aprovadas duplicadas ou conflitantes para o mesmo campo e registra o resultado de cada tentativa. Uma tentativa com falha permanece aprovada com erro registrado. Para reconsiderá-la, inicie uma nova análise.

Sem Trello configurado, a execução altera apenas o catálogo fictício da sessão. As decisões, os resultados e o catálogo atualizado são mantidos durante os reruns do Streamlit. Uma nova análise descarta a rodada de revisão anterior e consulta o catálogo atualizado. O estado se perde ao encerrar a sessão, pois as decisões ainda ficam em memória.

## Integração com o Trello

1. Crie um quadro com as listas usadas como status (por exemplo, **A fazer**, **Em andamento** e **Concluído**) e adicione os membros que podem ser responsáveis.
2. Gere a API key em [Power-Up Admin](https://trello.com/power-ups/admin) (crie um Power-Up e abra a aba **API key**) e, na mesma página, gere o token pelo link **Token**.
3. Preencha `TRELLO_API_KEY`, `TRELLO_API_TOKEN` e `TRELLO_BOARD_ID` no `.env` local. O ID é o código da URL `trello.com/b/<ID>/...`. Nunca versione esse arquivo.
4. Reinicie o Streamlit. A barra lateral indica **Catálogo: quadro do Trello** e oferece **Recarregar do Trello**.

O SyncAI lê os cartões abertos do quadro e usa o código curto do cartão como identificador. O nome do cartão é o título, a lista é o status, os membros são o responsável e o prazo é convertido para data no fuso `TRELLO_TIMEZONE` (padrão `America/Sao_Paulo`). Ao aplicar uma alteração aprovada, o Executor relê o cartão e só grava se o campo ainda tiver o valor exibido na revisão. Status e responsável precisam corresponder exatamente a uma lista ou a um membro do quadro (sem diferenciar maiúsculas e minúsculas); não há correspondência aproximada, então um status sugerido como "Feito" não é aplicado a uma lista chamada "Concluído". Para não remover membros, a alteração de responsável é bloqueada quando o cartão tem mais de um membro. Respostas incompletas do Trello são informadas como erro, sem interromper o app. Se o carregamento do quadro falhar, o app não tenta de novo automaticamente: use **Recarregar do Trello**. A chave e o token vão no cabeçalho `Authorization`, nunca na URL.

## Histórico

Cada análise e suas sugestões ficam gravadas em SQLite (módulo nativo `sqlite3`), no arquivo local `syncai.db` (ignorado pelo Git; o caminho pode ser alterado com `SYNCAI_DB_PATH`). São registrados a origem (catálogo simulado ou Trello), a data/hora, o identificador e o título da tarefa, o campo, o valor anterior, a proposta original, o valor manual (quando houver edição), a evidência, a justificativa, os alertas, a decisão humana com data/hora e o resultado da execução. Falhas de execução ficam no estado **Falha na execução**, com a mensagem de erro, e nunca como executadas.

A análise é registrada uma vez, ao clicar em **Analisar com Gemini**; os reruns do Streamlit apenas atualizam as mesmas linhas. A seção **Histórico** do menu lateral lista os registros com filtros por estado e origem e se mantém após reiniciar o app. O documento integral e as credenciais não são armazenados, apenas o tamanho do documento e o trecho usado como evidência.

## Arquitetura

| Componente | Responsabilidade |
| --- | --- |
| `app.py` e `.streamlit/config.toml` | Entrada de documentos, mensagens de validação, prévia e tema visual. |
| `services/documents.py` | Leitura UTF-8 e validação compartilhada entre a interface e o orquestrador. |
| `models/tasks.py` | Tarefas, evidências, sugestões, resultados de validação e estados de aprovação. |
| `models/review.py` | Proposta original, valor manual, tarefa no momento da revisão e histórico de execução da rodada. |
| `agents/contracts.py` e `agents/gemini_agents.py` | Contratos e implementações do Analista e do Validador. |
| `services/gemini.py` | Configuração do Google Gen AI SDK, chamadas de ferramentas e validação de respostas JSON. |
| `services/task_catalog.py` | Busca local de tarefas por ID ou título, somente leitura. |
| `workflows/analysis.py` e `workflows/orchestrator.py` | Configuração da análise e encaminhamento das propostas à revisão humana. |
| `review_ui.py` e `services/review.py` | Controles de revisão e validação determinística das decisões. |
| `services/executor.py` | Aplicação com verificação do valor atual e registro de sucessos e falhas. Recebe o catálogo, a rodada e a função de gravação (local ou Trello) e devolve o catálogo e a rodada atualizados. |
| `services/history.py` | Persistência do histórico em SQLite, separada da interface: registro de análises, atualização idempotente de decisões e execuções e consulta com filtros. |
| `services/trello.py` | Cliente da API REST do Trello: leitura do quadro e gravação de campos aprovados com verificação de conflito. |

Cada agente recebe o documento como dado separado das instruções do sistema. O Analista escolhe a consulta local e só pode propor alterações para tarefas retornadas pela ferramenta. O código exige evidência literal e valida os campos e as datas antes de construir a proposta. O Validador confere localmente a existência da tarefa, a evidência e a redundância. Para as propostas que passam nas verificações locais, o Validador consulta as tarefas correspondentes e avalia o lote em uma única chamada. O próprio código associa cada resposta à proposta pelo índice. A validação semântica usa o contexto do documento para apontar ambiguidades, contradições e valores sem suporte. Uma proposta fundamentada pode ter uma lista de alertas vazia e permanecer pendente de aprovação humana.

A análise aceita até 24 KB (24.000 bytes) e até dez propostas por execução. Ao atingir o teto, a interface avisa que a análise pode estar incompleta. O Analista usa até duas chamadas ao Gemini, uma para escolher a consulta local e outra para gerar propostas. O Validador usa até uma chamada para o lote inteiro. São no máximo três chamadas por documento, com uma tentativa por chamada. Todas as propostas saem do orquestrador com estado pendente, inclusive as que têm alertas.

Referências oficiais do Gemini sobre [chamadas de funções](https://ai.google.dev/gemini-api/docs/function-calling) e [saídas estruturadas](https://ai.google.dev/gemini-api/docs/structured-output).

## Testes

```bash
python -m pytest -q
```

Os testes executam sem chave e sem rede; o Trello é simulado e as variáveis `TRELLO_*` do `.env` são ignoradas. Eles cobrem entrada e análise de documentos, revisão humana, edições inválidas, conflitos, valores desatualizados, execução única, persistência da interface entre reruns e o histórico em SQLite, sempre em bancos temporários.

## Próximas etapas

