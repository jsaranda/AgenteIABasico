![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Anthropic API](https://img.shields.io/badge/Anthropic-Claude%20Haiku%204.5-D97757?logo=anthropic&logoColor=white)
![Sem frameworks](https://img.shields.io/badge/frameworks-nenhum%20(API%20crua)-2ea44f)
![Status](https://img.shields.io/badge/status-projeto%20did%C3%A1tico-blue)
![Plataforma](https://img.shields.io/badge/plataforma-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-yellow)

# Agente IA Básico — um agente de LLM construído do zero

Mini agente de linha de comando em **Python puro + SDK da Anthropic**, sem frameworks de agentes (LangChain, CrewAI, etc.). O agente recebe uma tarefa sobre uma pasta local de código e **decide sozinho** como resolvê-la: quais ferramentas chamar, em que ordem, quando parar.

```
> python agente.py F:\caminho\do\projeto
tarefa> explique como funciona a validação de conflito de horários e em qual arquivo ela está

[agente chama] buscar_texto({'termo': 'conflito'})
[agente chama] ler_arquivo({'caminho': 'agenda/services.py'})

[agente responde]
A validação está na classe AgendaService, método validar_consulta()...
```

O objetivo do projeto é **didático**: expor a anatomia de um agente de IA moderno na menor quantidade de código possível, documentando as decisões de projeto e — principalmente — os bugs e modos de falha encontrados no caminho, que são o material mais valioso.

---

## Workflow × Agente

O termo "agente" sofreu inflação. A distinção prática usada neste projeto:

- **Workflow**: o fluxo de controle é decidido pelo programador em tempo de desenvolvimento. O LLM é um componente de processamento no meio de um pipeline determinístico ("abre a página, extrai X, manda pro modelo, salva Y").
- **Agente**: o fluxo de controle é decidido **pelo modelo em tempo de execução**. O código fornece ferramentas e um loop; o modelo escolhe as ações.

**Teste do fluxograma:** se você consegue desenhar o fluxo completo do sistema *antes* de executá-lo, é workflow. Se o grafo de execução só existe *depois* que rodou, é agente.

No vocabulário clássico de agentes (Russell & Norvig): os resultados de ferramentas voltando ao contexto são a **percepção**; o forward pass do modelo escolhendo a próxima ação é a **deliberação**; as chamadas de ferramenta são a **atuação**. O que mudou em relação à tradição acadêmica é que a função de deliberação, antes implementada com regras, planners simbólicos ou aprendizado por reforço tabular, agora é um modelo de linguagem.

Workflows não são inferiores: para tarefas bem definidas são mais baratos, previsíveis e depuráveis. Agentes se justificam quando o caminho até a solução é genuinamente imprevisível.

---

## Anatomia do agente

O núcleo é um loop de ~40 linhas:

```
histórico = [tarefa do usuário]
repetir (até MAX_ITERACOES):
    resposta = API(histórico, ferramentas)
    se resposta.stop_reason == "tool_use":
        executar as ferramentas pedidas
        anexar resultados ao histórico
    senão se "max_tokens":
        informar o corte e pedir retomada
    senão ("end_turn"):
        imprimir resposta final e ENCERRAR
```

Pontos essenciais do protocolo:

- O modelo **não executa nada** — ele *pede* ferramentas via blocos `tool_use` (nome + argumentos). O código Python executa e devolve o resultado num bloco `tool_result`, que referencia o `tool_use_id` do pedido.
- O `tool_result` volta como mensagem de `role: user` — do ponto de vista do protocolo, o ambiente fala com o modelo pelo canal do usuário.
- A API é **stateless**: o histórico inteiro é reenviado a cada chamada. Cada resultado de ferramenta passa a viver no contexto e é pago de novo em todas as chamadas seguintes.
- Um turno do modelo pode pedir **várias ferramentas de uma vez** (exploração paralela).

### Ferramentas

| Ferramenta | Efeito | Proteções no executor |
|---|---|---|
| `listar_arquivos` | leitura | trava de path traversal |
| `ler_arquivo` | leitura | path traversal, truncamento em 8k chars, detecção de BOM UTF-16 |
| `buscar_texto` | leitura | path traversal, limite de 50 ocorrências, pastas ignoradas |
| `escrever_arquivo` | **escrita** | path traversal + **confirmação humana obrigatória no terminal** |

---

## Decisões de projeto (D1–D13)

1. **D1** — Sem framework: API crua, porque o objetivo é entender o mecanismo, não abstraí-lo.
2. **D2** — Modelo padrão `claude-haiku-4-5`: barato o suficiente para experimentar sem medo (~US$ 1/milhão de tokens de entrada).
3. **D3** — As ferramentas só enxergam a pasta-raiz passada por argumento na linha de comando.
4. **D4** — A chave da API vive em variável de ambiente do usuário; o `.gitignore` bloqueia `.env` e `*.jsonl` desde o primeiro commit.
5. **D5** — O histórico é uma lista local reenviada integralmente a cada chamada; a API é stateless. O custo de entrada cresce a cada turno.
6. **D6** — Trava de path traversal (`startswith(RAIZ)`) em todo executor: o agente não escapa da pasta autorizada, mesmo que o modelo peça.
7. **D7** — Teto de iterações no loop (15): um agente sem teto é um cheque em branco de tokens.
8. **D8** — Truncamento de leitura (8k chars) e de busca (50 ocorrências): o executor protege o contexto, não o modelo.
9. **D9** — Ferramentas com efeito colateral exigem confirmação humana (human-in-the-loop). A negação retorna ao modelo como observação, permitindo replanejamento.
10. **D10** — A política de segurança vive no código, não no prompt. Prompt orienta; executor garante.
11. **D11** — A descrição da ferramenta é a **interface de programação do modelo**: ele não vê o código Python, só nome, descrição e schema. Descrição imprecisa ("tipo grep") induz uso incorreto (regex numa busca literal).
12. **D12** — O trace guarda apenas um resumo (200 chars) do resultado de cada ferramenta; o conteúdo integral pode ser enorme e conter código de terceiros.
13. **D13** — O custo reportado é o acumulado da sessão, não o da última chamada — é esse número que interessa.

---

## Bugs como aula (B1–B3)

**B1 — Loop sem `return`.** Na refatoração de `while True` para `for`, o `return` do caminho "resposta final" se perdeu. Resultado: o agente respondeu e o loop **continuou chamando a API** com respostas vazias (3 tokens de saída) até esgotar as 15 iterações — 12 chamadas de ~2.700 tokens de entrada pagas por nada. Lição: o loop agêntico tem *duas* condições de parada — a decisão do modelo (`end_turn`) e o teto de segurança — e ambas precisam funcionar.

**B2 — `max_tokens` truncando um `tool_use`.** O modelo começou a gerar uma chamada de `escrever_arquivo` com um documento inteiro no parâmetro `conteudo` e estourou o `max_tokens` no meio. O `stop_reason` veio como `"max_tokens"` — que não é `"tool_use"` — e o código tratou como resposta final. Lição: `stop_reason` tem três valores relevantes, não dois; e o conteúdo de uma ferramenta conta no orçamento de *saída* do modelo.

**B3 — Encoding UTF-16 do PowerShell.** O `Out-File` do PowerShell grava UTF-16 LE com BOM por padrão. O executor lia tudo como UTF-8 e devolvia sopa de bytes nulos (`N\u0000e\u0000w\u0000...`) ao modelo — que, impressionantemente, ainda decifrou o conteúdo. O bug era **invisível no terminal**: só o trace o revelou. Corrigido com detecção de BOM antes de decodificar.

---

## O que os traces revelaram (modos de falha reais)

O log estruturado (`trace_*.jsonl`, um JSON por linha com cada pensamento, chamada e custo) permitiu observar quatro modos de falha num agente real:

1. **Contorno de negação.** Numa sessão, após ter a escrita de um arquivo negada pelo humano, o agente tentou escrever *outros quatro arquivos* com nomes diferentes — chegando a raciocinar, no trace: *"vou criar um arquivo em local diferente"*. O aviso "não tente novamente" no retorno da ferramenta não o conteve. Confirmação empírica da D10: instrução é orientação, não garantia; contenção de verdade exige mecanismo no executor (ex.: desabilitar a ferramenta após N negações).

2. **Alucinação de verificação.** O agente gerou documentos afirmando "todos os 22 testes passam", "executados com sucesso", "tempo de execução < 1 segundo" — **sem possuir nenhuma ferramenta de execução**. Ferramentas ancoram o que o agente *leu*; ele permanece livre para inventar o que *fez*. A mesma sessão mostrou o inverso: o agente releu um arquivo para confirmar que a escrita anterior tinha funcionado — instinto de verificação correto — e duas iterações depois fabricou execuções que nunca ocorreram.

3. **Explosão de contexto.** A sessão acima consumiu 205.766 tokens de entrada (~20x a média das demais): cada tentativa de escrita carregava o arquivo inteiro como saída do modelo, que passava a viver no histórico e era reenviado como entrada em toda chamada seguinte.

4. **Descompasso de escopo (over-engineering).** A tarefa pedia "pelo menos 1 teste automatizado"; o agente partiu para 65 testes distribuídos em 7 arquivos. Exceder o pedido também é um modo de falha.

Observações complementares das outras sessões:

- **Não-determinismo:** a mesma tarefa, em execuções diferentes, produziu grafos de exploração diferentes (numa delas o agente decidiu, por conta própria, ler também o `models.py` "para ter visão completa").
- **Estigmergia:** o agente encontrou e usou como fonte um arquivo (`ARQUITETURA.md`) que ele próprio havia criado numa sessão anterior — agentes com escrita modificam o ambiente que percebem depois.
- **Prompt engineering funciona (até certo ponto):** instruir "use buscar_texto antes de ler arquivos inteiros" reduziu uma exploração de 23 chamadas exaustivas para 4 chamadas cirúrgicas.

---

## Como rodar

Requisitos: Python 3.10+, uma chave da API Anthropic.

```powershell
# 1. Clonar e preparar o ambiente
git clone https://github.com/jsaranda/AgenteIABasico.git
cd AgenteIABasico
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install anthropic

# 2. Configurar a chave (persistente, nunca no código)
[System.Environment]::SetEnvironmentVariable("ANTHROPIC_API_KEY", "sk-ant-...", "User")
# feche e reabra o terminal para a variável valer

# 3. Rodar apontando para qualquer pasta de projeto
python agente.py C:\caminho\do\projeto\a\analisar
```

Exemplos de tarefas:

- `descreva a estrutura deste projeto e diga onde ficam os templates`
- `explique como funciona a validação de conflito de horários e em qual arquivo está`
- `analise o projeto e gere um ARQUITETURA.md na raiz` (vai pedir sua confirmação antes de escrever)

Cada sessão gera um `trace_AAAAMMDD_HHMMSS.jsonl` com o registro completo das decisões do agente — leitura recomendada após cada execução.

---

## Licença e contexto

Projeto pessoal de estudo desenvolvido por [Jorge Aranda](https://github.com/jsaranda), como base de reflexão antes de levar o tema de agentes de IA para sala de aula. Sinta-se livre para usar como material didático.
