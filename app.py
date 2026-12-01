import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.templating import Jinja2Templates

from tools import executar_acao_backend, preparar_acao

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"

app = FastAPI(title="Gideon")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

SYSTEM_PROMPT = """Você é o Gideon, um assistente direto, rápido e prestativo.
Quando o usuário pedir uma ação do sistema ou aplicativo, você pode incluir no final da resposta uma tag no formato:
[ACAO]{"tipo":"abrir_app","alvo":"notepad"}[/ACAO]
Tipos suportados: abrir_app, youtube, whatsapp, pedir_lanche.
Quando for apenas conversa, responda normalmente sem tag [ACAO].
"""


def _esta_na_render() -> bool:
    return bool(
        (os.getenv("RENDER") or "").strip()
        or (os.getenv("RENDER_SERVICE_ID") or "").strip()
        or (os.getenv("DISABLE_LOCAL_ACTIONS") or "").strip().lower() in ("1", "true", "yes")
    )


def _obter_config_llm() -> Dict[str, str]:
    api_key = (
        os.getenv("LLM_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or os.getenv("OPENROUTER_API_KEY")
        or ""
    ).strip()

    base_url = (
        os.getenv("LLM_API_URL")
        or os.getenv("OPENAI_BASE_URL")
        or os.getenv("OLLAMA_HOST")
        or ""
    ).strip().rstrip("/")

    modelo = (
        os.getenv("LLM_MODEL")
        or os.getenv("MODEL_NAME")
        or ("gpt-4o-mini" if api_key else "qwen3.5:4b")
    ).strip()

    if not base_url:
        base_url = "https://api.openai.com/v1" if api_key else "http://127.0.0.1:11434"

    return {
        "api_key": api_key,
        "base_url": base_url,
        "modelo": modelo,
    }


def _extrair_acao(texto: str) -> Optional[Dict[str, Any]]:
    match = re.search(r"\[ACAO\]\s*(\{.*?\})\s*\[/ACAO\]", texto, flags=re.DOTALL)
    if not match:
        return None
    try:
        dados = json.loads(match.group(1))
        return dados if isinstance(dados, dict) else None
    except Exception:
        return None


def _limpar_texto_acao(texto: str) -> str:
    return re.sub(r"\[ACAO\]\s*\{.*?\}\s*\[/ACAO\]", "", texto, flags=re.DOTALL).strip()


async def _consultar_modelo(mensagens: List[Dict[str, str]]) -> str:
    cfg = _obter_config_llm()
    base_url = cfg["base_url"]
    api_key = cfg["api_key"]
    modelo = cfg["modelo"]

    payload_msgs = [{"role": "system", "content": SYSTEM_PROMPT}] + mensagens

    async with httpx.AsyncClient(timeout=90.0) as client:
        if "/api/chat" in base_url or (
            not api_key
            and ("11434" in base_url or "localhost" in base_url or "127.0.0.1" in base_url)
        ):
            url = base_url if base_url.endswith("/api/chat") else f"{base_url}/api/chat"
            resp = await client.post(
                url,
                json={
                    "model": modelo,
                    "messages": payload_msgs,
                    "stream": False,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            return ((data.get("message") or {}).get("content") or "").strip()

        url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        resp = await client.post(
            url,
            headers=headers,
            json={
                "model": modelo,
                "messages": payload_msgs,
                "temperature": 0.7,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices") or []
        if choices and isinstance(choices[0], dict):
            msg = choices[0].get("message") or {}
            return (msg.get("content") or "").strip()
        return ""


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    cfg = _obter_config_llm()
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "modelo": cfg["modelo"],
        },
    )


@app.post("/chat")
async def chat_endpoint(request: Request):
    body = await request.json()
    mensagem = (body.get("mensagem") or body.get("message") or "").strip()
    historico = body.get("historico") if isinstance(body.get("historico"), list) else []

    if not mensagem:
        return JSONResponse({"erro": "Mensagem vazia."}, status_code=400)

    mensagens_limpas: List[Dict[str, str]] = []
    for item in historico[-10:]:
        if (
            isinstance(item, dict)
            and item.get("role") in ("user", "assistant")
            and isinstance(item.get("content"), str)
        ):
            mensagens_limpas.append({"role": item["role"], "content": item["content"]})
    mensagens_limpas.append({"role": "user", "content": mensagem})

    async def stream_resposta():
        try:
            resposta_bruta = await _consultar_modelo(mensagens_limpas)
            acao_raw = _extrair_acao(resposta_bruta)
            texto_visivel = _limpar_texto_acao(resposta_bruta)

            if texto_visivel:
                yield texto_visivel

            if acao_raw:
                acao_prep = preparar_acao(acao_raw)
                if _esta_na_render():
                    yield "\n\n[Ações locais ficam disponíveis apenas na instância local do Gideon.]"
                else:
                    resultado_acao = executar_acao_backend(acao_prep)
                    detalhe = resultado_acao.get("detalhe", "")
                    if detalhe:
                        yield f"\n\n[{detalhe}]"
        except httpx.HTTPStatusError as exc:
            yield f"[Erro HTTP {exc.response.status_code}: {exc.response.text[:200]}]"
        except Exception as exc:
            yield f"[Erro: {exc}]"

    return StreamingResponse(stream_resposta(), media_type="text/plain; charset=utf-8")
