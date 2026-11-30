# SyncAI

O SyncAI é um projeto acadêmico individual de Engenharia de Software da UNIPAMPA para o Marco 3 da disciplina de Laboratório de Engenharia de Software Aplicada em Negócios I. Seu objetivo é reduzir o trabalho manual de atualização de tarefas em ferramentas como o Trello a partir de atas e outros documentos de projeto. Toda alteração externa dependerá da aprovação humana da proposta correspondente.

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

Abra o endereço exibido pelo Streamlit, envie [a ata fictícia](examples/ata_reuniao.txt) e selecione **Analisar com Gemini**. As tarefas do [catálogo de demonstração](examples/demo_tasks.py) são exibidas na página.

## Arquitetura

| Componente | Responsabilidade |
| --- | --- |
| `app.py` e `.streamlit/config.toml` | Entrada de documentos, mensagens de validação, prévia e tema visual. |
| `services/documents.py` | Leitura UTF-8 e validação compartilhada entre a interface e o orquestrador. |
| `models/tasks.py` | Tarefas, evidências, sugestões, resultados de validação e estados de aprovação. |
| `agents/contracts.py` e `agents/gemini_agents.py` | Contratos e implementações do Analista e do Validador. |
| `services/gemini.py` | Configuração do Google Gen AI SDK, chamadas de ferramentas e validação de respostas JSON. |
| `services/task_catalog.py` | Busca local de tarefas por ID ou título, somente leitura. |
| `workflows/analysis.py` e `workflows/orchestrator.py` | Configuração da análise e encaminhamento das propostas à revisão humana. |

Cada agente recebe o documento como dado separado das instruções do sistema. O Analista escolhe a consulta local e só pode propor alterações para tarefas retornadas pela ferramenta. O código exige evidência literal e valida os campos e as datas antes de construir a proposta. O Validador confere localmente a existência da tarefa, a evidência e a redundância. Para as propostas que passam nas verificações locais, o Validador consulta as tarefas correspondentes e avalia o lote em uma única chamada. O próprio código associa cada resposta à proposta pelo índice. A validação semântica usa o contexto do documento para apontar ambiguidades, contradições e valores sem suporte. Uma proposta fundamentada pode ter uma lista de alertas vazia e permanecer pendente de aprovação humana.

A análise aceita até 24 KB (24.000 bytes) e até dez propostas por execução. Ao atingir o teto, a interface avisa que a análise pode estar incompleta. O Analista usa até duas chamadas ao Gemini, uma para escolher a consulta local e outra para gerar propostas. O Validador usa até uma chamada para o lote inteiro. São no máximo três chamadas por documento, com uma tentativa por chamada. Todas as propostas saem do orquestrador com estado pendente, inclusive as que têm alertas.

Referências oficiais do Gemini sobre [chamadas de funções](https://ai.google.dev/gemini-api/docs/function-calling) e [saídas estruturadas](https://ai.google.dev/gemini-api/docs/structured-output).

## Testes

```bash
python -m pytest -q
```

Os testes executam sem chave e sem rede. Eles cobrem entrada e validação de documentos, consultas locais, respostas inválidas, erros da API e encaminhamento das propostas à revisão pendente.

## Próximas etapas

- Consultar tarefas do Trello e persistir propostas e decisões em SQLite.
- Implementar a edição, aprovação e rejeição de propostas na interface.
- Implementar o Executor do Trello e verificar a aprovação humana antes de cada alteração externa.
