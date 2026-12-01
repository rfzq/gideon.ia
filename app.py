import json
import os
import re
from typing import Any, Dict, Optional, Tuple

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
import httpx

from tools import executar_acao_backend, preparar_acao

app = FastAPI(title="Gideon")
templates = Jinja2Templates(directory="templates")

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
MODELO = os.getenv("GIDEON_MODEL", "qwen3.5:4b")
MAX_MENSAGENS_HISTORICO = 8
ACAO_REGEX = re.compile(r"\[ACAO\]\s*(\{.*?\})\s*\[/ACAO\]", re.DOTALL)

SYSTEM_PROMPT = """
És o Gideon, assistente pessoal do Rafa no Windows. Responde sempre em português, curto, direto e natural.
Quando houver pedido explícito para executar uma ação, inclua APENAS UMA tag no final da resposta neste formato exato:
[ACAO]{"tipo":"abrir_app","alvo":"spotify"}[/ACAO]
[ACAO]{"tipo":"youtube","termo":"nome do canal ou video","tocar":true}[/ACAO]
[ACAO]{"tipo":"whatsapp","contato":"Neto","mensagem":"texto da mensagem"}[/ACAO]
[ACAO]{"tipo":"pedir_lanche","itens":["1 x-burguer","1 coca lata"],"observacoes":"sem cebola","endereco":"Rua X","pagamento":"Pix"}[/ACAO]
Regras:
1. Em conversa comum, NUNCA use [ACAO].
2. Para pedir lanche, só gere [ACAO] quando souber pelo menos os itens; se faltar item, pergunte antes.
3. Para WhatsApp, se faltar o destinatário ou o texto da mensagem, pergunte antes de gerar [ACAO].
"""

historico = [{"role": "system", "content": SYSTEM_PROMPT.strip()}]


def montar_mensagens():
    if len(historico) <= 1 + MAX_MENSAGENS_HISTORICO:
        return historico
    return [historico[0]] + historico[-MAX_MENSAGENS_HISTORICO:]


def extrair_acao(texto: str) -> Tuple[str, Optional[Dict[str, Any]]]:
    match = ACAO_REGEX.search(texto)
    if not match:
        return texto.strip(), None

    texto_limpo = ACAO_REGEX.sub("", texto).strip()
    try:
        dados = json.loads(match.group(1))
        if isinstance(dados, dict):
            return texto_limpo, preparar_acao(dados)
    except json.JSONDecodeError:
        pass
    return texto_limpo, None


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"request": request, "modelo": MODELO},
    )


@app.post("/executar")
async def executar(request: Request):
    dados = await request.json()
    acao = dados.get("acao")
    if not isinstance(acao, dict):
        return {"ok": False, "detalhe": "Payload inválido."}
    return executar_acao_backend(acao)


@app.post("/limpar")
async def limpar():
    del historico[1:]
    return {"ok": True}


@app.post("/chat")
async def chat(request: Request):
    dados = await request.json()
    mensagem = (dados.get("mensagem") or "").strip()
    if not mensagem:
        return {"erro": "Mensagem vazia"}

    historico.append({"role": "user", "content": mensagem})
    mensagens_envio = montar_mensagens()

    async def gerar_stream():
        buffer_total = []
        enviado_ate = 0
        try:
            async with httpx.AsyncClient(timeout=180.0) as client:
                async with client.stream(
                    "POST",
                    OLLAMA_URL,
                    json={
                        "model": MODELO,
                        "messages": mensagens_envio,
                        "stream": True,
                        "think": False,
                        "keep_alive": "30m",
                        "options": {
                            "num_ctx": 2048,
                            "num_predict": 240,
                            "temperature": 0.4,
                        },
                    },
                ) as resp:
                    resp.raise_for_status()
                    async for linha in resp.aiter_lines():
                        if not linha:
                            continue
                        payload = json.loads(linha)
                        parte = payload.get("message", {}).get("content", "")
                        if not parte:
                            continue

                        buffer_total.append(parte)
                        texto_atual = "".join(buffer_total)
                        idx_tag = texto_atual.find("[ACAO]")

                        if idx_tag == -1:
                            limite_seguro = max(enviado_ate, len(texto_atual) - 6)
                            if limite_seguro > enviado_ate:
                                yield texto_atual[enviado_ate:limite_seguro]
                                enviado_ate = limite_seguro
                        else:
                            if idx_tag > enviado_ate:
                                yield texto_atual[enviado_ate:idx_tag]
                                enviado_ate = idx_tag

            texto_final_bruto = "".join(buffer_total)
            idx_tag_final = texto_final_bruto.find("[ACAO]")
            if idx_tag_final == -1 and len(texto_final_bruto) > enviado_ate:
                yield texto_final_bruto[enviado_ate:]

            texto_limpo, acao_obj = extrair_acao(texto_final_bruto)
            if texto_limpo:
                historico.append({"role": "assistant", "content": texto_limpo})

            if acao_obj:
                yield f"\n__GIDEON_ACAO__{json.dumps(acao_obj, ensure_ascii=False)}__FIM_ACAO__"
        except Exception as erro:
            yield f"\n[Erro: {erro}]"

    return StreamingResponse(
        gerar_stream(),
        media_type="text/plain; charset=utf-8",
        headers={"X-Accel-Buffering": "no"},
    )
