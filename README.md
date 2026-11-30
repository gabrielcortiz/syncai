# SyncAI

O SyncAI é um projeto acadêmico individual de Engenharia de Software da UNIPAMPA para o Marco 3 da disciplina de Laboratório de Engenharia de Software Aplicada em Negócios I. Seu objetivo é reduzir o trabalho manual de atualização de tarefas em ferramentas como o Trello a partir de atas e outros documentos de projeto. Toda alteração externa dependerá da aprovação humana da proposta correspondente.

## Primeira etapa

A interface Streamlit aceita arquivos TXT em UTF-8, com ou sem BOM, e texto colado manualmente. Após a validação, o conteúdo é exibido como texto simples. O limite é de 1 MB (1.000.000 bytes) por documento. Arquivos com extensão diferente de TXT, codificação inválida, conteúdo vazio ou caracteres de controle inválidos geram mensagens de erro.

## Execução local

Use Python 3.11 ou superior. Em Linux, macOS ou WSL, execute na raiz do projeto:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

No PowerShell, crie o ambiente com `python -m venv .venv` e ative com `.\.venv\Scripts\Activate.ps1`. Os comandos de instalação e execução são os mesmos.

Abra o endereço exibido pelo Streamlit. Para experimentar o upload, use [a ata de reunião fictícia](examples/ata_reuniao.txt). Esta etapa funciona sem credenciais. O arquivo `.env.example` lista variáveis reservadas para as integrações futuras.

## Arquitetura

| Componente | Responsabilidade |
| --- | --- |
| `app.py` e `.streamlit/config.toml` | Entrada de documentos, mensagens de validação, prévia e tema visual. |
| `services/documents.py` | Leitura UTF-8 e validação compartilhada entre a interface e o orquestrador. |
| `models/tasks.py` | Tarefas, campos atualizáveis, evidências, sugestões, resultados de validação e estados de aprovação. |
| `agents/contracts.py` | Contratos do Analista, que propõe alterações, e do Validador, que confere as propostas com as tarefas existentes e as evidências. |
| `workflows/orchestrator.py` | Orquestração em Python. Recebe as tarefas e os agentes, encaminha propostas ao Validador e devolve revisões pendentes. |

A interface atual chama apenas o serviço de documentos. Quando houver implementações dos agentes, o Orquestrador entregará as propostas validadas para revisão humana. A interface de revisão permitirá editar, aprovar ou rejeitar cada proposta. O Executor deverá aplicar ao Trello somente a versão da proposta aprovada pelo usuário.

O texto dos documentos é dado não confiável. Os contratos tratam esse texto como entrada de análise. As futuras implementações deverão manter o documento separado das instruções dos agentes e verificar evidências antes da revisão humana.

## Testes

```bash
python -m pytest -q
```

Os testes cobrem leitura e validação, entrada manual na interface, ausência de arquivo e orquestração com agentes substituídos no teste. O fluxo verifica que uma proposta segue para revisão com estado pendente e com os apontamentos do Validador.

## Próximas etapas

- Implementar o Analista e o Validador com a OpenAI API.
- Consultar tarefas do Trello e persistir propostas e decisões em SQLite.
- Implementar a edição, aprovação e rejeição de propostas na interface.
- Implementar o Executor do Trello e verificar a aprovação humana antes de cada alteração externa.
