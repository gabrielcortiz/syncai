# SyncAI

## Contexto
Projeto acadêmico da UNIPAMPA, disciplina Laboratório de Engenharia de Software Aplicada em Negócios I, professor Fabio Paulo Basso.
Entrega do Marco 3: 06/12/2026.

## Objetivo
Interpretar documentos e sugerir alterações em tarefas de ferramentas de gestão mediante aprovação humana.

## Stack
Python, Streamlit, Gemini (gemini-3.5-flash-lite), Pydantic, pytest, Git e WSL.

## Arquitetura
- Analista: identifica alterações.
- Validador: verifica evidências e inconsistências.
- Orquestrador: coordena os agentes.
- Revisão humana: aprovar, editar ou rejeitar.
- Executor: aplica alterações autorizadas.

## Estado atual
- MVP local funcional.
- Interface redesenhada.
- 53 testes aprovados localmente no último estado conhecido.
- Claude Web relatou integração Trello e 67 testes aprovados, mas o push falhou.
- Conta Trello criada.

## Próximas etapas
- Verificar e recuperar integração Trello.
- Configurar credenciais e testar integração real.
- SQLite e histórico.
- Docker e GitHub Actions (opcionais).
- Validação real, modelo de negócio, propriedade intelectual, KTH e documentação.

## Comandos
- Ambiente: source .venv/bin/activate
- Aplicação: python -m streamlit run app.py
- Testes: python -m pytest -q

## Regras
- Responda em português.
- Trabalhe em pequenas etapas.
- Preserve funcionalidades existentes.
- Execute testes após alterações.
- Nunca exponha credenciais do .env.
- Não faça commit ou push sem autorização.
- Preserve a aprovação humana antes de alterações no Trello.
- Não invente resultados de testes ou validações.

## Economia de tokens
- Seja direto e conciso.
- Não repita informações.
- Leia somente arquivos relevantes.
- Evite análises desnecessárias do repositório.
- Reutilize código existente.
- Não duplique o README.
- Atualize este arquivo quando houver mudanças relevantes.
