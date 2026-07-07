"""
agente.py — Passo 3: primeira ferramenta (listar_arquivos).
Aqui o chat vira agente: o modelo decide QUANDO e COM QUAIS argumentos
chamar a ferramenta; nós apenas executamos e devolvemos o resultado.
"""
import os
import sys
import anthropic
import json
from datetime import datetime

MODELO = "claude-haiku-4-5"

# D3: o agente só enxerga a pasta-raiz passada como argumento
RAIZ = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")

cliente = anthropic.Anthropic()


ARQUIVO_TRACE = f"trace_{datetime.now():%Y%m%d_%H%M%S}.jsonl"

def trace(evento: str, **dados) -> None:
    """Registra um evento do agente no arquivo .jsonl da sessao."""
    registro = {"ts": datetime.now().isoformat(timespec="seconds"),
                "evento": evento, **dados}
    with open(ARQUIVO_TRACE, "a", encoding="utf-8") as f:
        f.write(json.dumps(registro, ensure_ascii=False) + "\n")

# ---------- Ferramentas (lado Python: as implementações) ----------

def listar_arquivos(subpasta: str = ".") -> str:
    """Lista arquivos e pastas dentro de RAIZ/subpasta."""
    alvo = os.path.abspath(os.path.join(RAIZ, subpasta))
    if not alvo.startswith(RAIZ):  # trava de segurança da D3
        return "ERRO: caminho fora da pasta-raiz permitida."
    try:
        itens = []
        for nome in sorted(os.listdir(alvo)):
            caminho = os.path.join(alvo, nome)
            marcador = "[DIR] " if os.path.isdir(caminho) else "      "
            itens.append(f"{marcador}{nome}")
        return "\n".join(itens) if itens else "(pasta vazia)"
    except Exception as e:
        return f"ERRO: {e}"
    

MAX_CHARS_ARQUIVO = 8000  # trava de custo: arquivos grandes são truncados

def ler_arquivo(caminho: str) -> str:
    """Lê o conteúdo de um arquivo de texto dentro da raiz."""
    alvo = os.path.abspath(os.path.join(RAIZ, caminho))
    if not alvo.startswith(RAIZ):
        return "ERRO: caminho fora da pasta-raiz permitida."
    try:
        with open(alvo, "rb") as f:
            bruto = f.read()
        if bruto.startswith(b"\xff\xfe") or bruto.startswith(b"\xfe\xff"):
            conteudo = bruto.decode("utf-16")
        else:
            conteudo = bruto.decode("utf-8", errors="replace")
        if len(conteudo) > MAX_CHARS_ARQUIVO:
            return (conteudo[:MAX_CHARS_ARQUIVO]
                    + f"\n\n[TRUNCADO: arquivo tem {len(conteudo)} caracteres; "
                    f"mostrando os primeiros {MAX_CHARS_ARQUIVO}]")
        return conteudo if conteudo else "(arquivo vazio)"
    except Exception as e:
        return f"ERRO: {e}"

def buscar_texto(termo: str, subpasta: str = ".") -> str:
    """Busca um termo (case-insensitive) em arquivos de texto da raiz."""
    alvo = os.path.abspath(os.path.join(RAIZ, subpasta))
    if not alvo.startswith(RAIZ):
        return "ERRO: caminho fora da pasta-raiz permitida."
    IGNORAR_PASTAS = {".git", ".venv", "venv", "__pycache__", "node_modules",
                      "media", "staticfiles"}
    EXTENSOES = {".py", ".html", ".css", ".js", ".txt", ".md", ".json",
                 ".yml", ".yaml", ".cfg", ".ini", ".toml"}
    ocorrencias = []
    termo_lower = termo.lower()
    for pasta, dirs, arquivos in os.walk(alvo):
        dirs[:] = [d for d in dirs if d not in IGNORAR_PASTAS]
        for nome in arquivos:
            if os.path.splitext(nome)[1].lower() not in EXTENSOES:
                continue
            caminho = os.path.join(pasta, nome)
            try:
                with open(caminho, "r", encoding="utf-8", errors="replace") as f:
                    for num, linha in enumerate(f, 1):
                        if termo_lower in linha.lower():
                            rel = os.path.relpath(caminho, RAIZ)
                            ocorrencias.append(f"{rel}:{num}: {linha.strip()[:120]}")
                            if len(ocorrencias) >= 50:
                                ocorrencias.append("[LIMITE: 50 ocorrencias; refine a busca]")
                                return "\n".join(ocorrencias)
            except Exception:
                continue
    return "\n".join(ocorrencias) if ocorrencias else f"Nenhuma ocorrencia de '{termo}'."


def escrever_arquivo(caminho: str, conteudo: str) -> str:
    """Escreve/sobrescreve um arquivo dentro da raiz, APOS confirmacao humana."""
    alvo = os.path.abspath(os.path.join(RAIZ, caminho))
    if not alvo.startswith(RAIZ):
        return "ERRO: caminho fora da pasta-raiz permitida."

    existe = os.path.exists(alvo)
    acao = "SOBRESCREVER" if existe else "criar"

    print("\n" + "=" * 60)
    print(f"[CONFIRMACAO] O agente quer {acao} o arquivo:")
    print(f"  {os.path.relpath(alvo, RAIZ)}  ({len(conteudo)} caracteres)")
    print("-" * 60)
    preview = conteudo[:600]
    print(preview + ("\n[...preview truncado...]" if len(conteudo) > 600 else ""))
    print("=" * 60)
    decisao = input("Autorizar? (s/N) > ").strip().lower()

    if decisao != "s":
        return "NEGADO: o usuario nao autorizou a escrita. Nao tente novamente sem necessidade."

    try:
        os.makedirs(os.path.dirname(alvo), exist_ok=True)
        with open(alvo, "w", encoding="utf-8") as f:
            f.write(conteudo)
        return f"OK: arquivo '{caminho}' gravado ({len(conteudo)} caracteres)."
    except Exception as e:
        return f"ERRO: {e}"

# ---------- Ferramentas (lado API: as declarações) ----------

FERRAMENTAS = [
    {
        "name": "listar_arquivos",
        "description": (
            "Lista os arquivos e subpastas de um diretório dentro da "
            "pasta-raiz do projeto sendo analisado. Use '.' para a raiz."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "subpasta": {
                    "type": "string",
                    "description": "Caminho relativo à raiz, ex.: '.' ou 'src'",
                }
            },
            "required": ["subpasta"],
        },
    },
    {
        "name": "ler_arquivo",
        "description": "Lê o conteúdo de um arquivo de texto. Arquivos grandes vêm truncados.",
        "input_schema": {
            "type": "object",
            "properties": {
                "caminho": {"type": "string",
                            "description": "Caminho relativo à raiz, ex.: 'core/views.py'"}
            },
            "required": ["caminho"],
        },
    },
    {
        "name": "buscar_texto",
        "description": ("Busca um termo em todos os arquivos de codigo/texto do projeto. "
                        "A busca e por SUBSTRING LITERAL, case-insensitive — NAO aceita "
                        "regex nem operadores como '|'. Para procurar varios termos, "
                        "faca uma chamada separada para cada um. Retorna arquivo:linha:trecho. "
                        "Use para localizar onde algo e definido antes de ler arquivos inteiros."),
        "input_schema": {
            "type": "object",
            "properties": {
                "termo": {"type": "string", "description": "Texto a procurar"},
                "subpasta": {"type": "string",
                             "description": "Restringe a busca a uma subpasta (opcional, padrão '.')"},
            },
            "required": ["termo"],
        },
    },
    {
        "name": "escrever_arquivo",
        "description": ("Cria ou sobrescreve um arquivo de texto dentro do projeto. "
                        "A escrita exige confirmacao do usuario no terminal; se for "
                        "negada, respeite a decisao."),
        "input_schema": {
            "type": "object",
            "properties": {
                "caminho": {"type": "string",
                            "description": "Caminho relativo a raiz, ex.: 'NOTAS.md'"},
                "conteudo": {"type": "string",
                             "description": "Conteudo completo do arquivo"},
            },
            "required": ["caminho", "conteudo"],
        },
    },
]

EXECUTORES = {
    "listar_arquivos": listar_arquivos,
    "ler_arquivo": ler_arquivo,
    "buscar_texto": buscar_texto,
    "escrever_arquivo": escrever_arquivo,
}

SYSTEM = (
    "Você é um agente explorador de código rodando em um terminal. "
    "Analisa a pasta de um projeto usando as ferramentas disponíveis. "
    "Seja eficiente: use buscar_texto para localizar antes de ler arquivos "
    "inteiros, e não liste pastas desnecessárias. "
    "Responda em português, em texto simples de terminal: sem markdown, "
    "sem tabelas, sem emojis."
)

# ---------- Loop agêntico ----------


MAX_ITERACOES = 15  # D7: teto de segurança do loop agêntico



def rodar_agente(tarefa: str) -> None:
    historico = [{"role": "user", "content": tarefa}]
    trace("inicio", tarefa=tarefa, raiz=RAIZ, modelo=MODELO)

    total_entrada = 0
    total_saida = 0

    for iteracao in range(1, MAX_ITERACOES + 1):
        resposta = cliente.messages.create(
            model=MODELO,
            max_tokens=8000,
            system=SYSTEM,
            tools=FERRAMENTAS,
            messages=historico,
        )
        total_entrada += resposta.usage.input_tokens
        total_saida += resposta.usage.output_tokens

        historico.append({"role": "assistant", "content": resposta.content})

        if resposta.stop_reason == "tool_use":
            resultados = []
            for bloco in resposta.content:
                if bloco.type == "text" and bloco.text.strip():
                    print(f"[agente pensa] {bloco.text.strip()}")
                    trace("pensamento", iteracao=iteracao, texto=bloco.text.strip())
                elif bloco.type == "tool_use":
                    print(f"[agente chama] {bloco.name}({bloco.input})")
                    saida = EXECUTORES[bloco.name](**bloco.input)
                    trace("ferramenta", iteracao=iteracao, nome=bloco.name,
                          argumentos=bloco.input,
                          resultado_resumo=saida[:200],
                          resultado_chars=len(saida))
                    resultados.append({
                        "type": "tool_result",
                        "tool_use_id": bloco.id,
                        "content": saida,
                    })
            historico.append({"role": "user", "content": resultados})

        elif resposta.stop_reason == "max_tokens":
            print("[aviso] resposta cortada por max_tokens; pedindo continuacao...")
            trace("corte_max_tokens", iteracao=iteracao)
            historico.append({
                "role": "user",
                "content": ("Sua resposta anterior foi cortada por atingir o limite "
                            "de tokens. Retome a tarefa de onde parou, sendo mais "
                            "conciso; se estava gerando um arquivo, gere uma versao "
                            "mais enxuta."),
            })

        else:
            final = "".join(b.text for b in resposta.content if b.type == "text")
            print(f"\n[agente responde]\n{final}\n")
            print(f"[sessao: {iteracao} iteracoes | tokens entrada={total_entrada}, "
                  f"saida={total_saida}]")
            trace("fim", iteracao=iteracao, resposta=final,
                  tokens_entrada=total_entrada, tokens_saida=total_saida)
            return

    print("\n[agente] Limite de iteracoes atingido sem resposta final.")
    trace("limite_iteracoes", tokens_entrada=total_entrada, tokens_saida=total_saida)

if __name__ == "__main__":
    print(f"Agente explorador — raiz: {RAIZ}\n")
    tarefa = input("tarefa> ").strip()
    rodar_agente(tarefa)