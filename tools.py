import json
import os
import subprocess
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any, Dict

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"


def carregar_config() -> Dict[str, Any]:
    if not CONFIG_PATH.exists():
        return {"apps": {}, "contatos": {}, "loja": {}}
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {"apps": {}, "contatos": {}, "loja": {}}
    except Exception:
        return {"apps": {}, "contatos": {}, "loja": {}}


def preparar_acao(acao: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(acao, dict):
        return {"tipo": "desconhecido", "alvo": ""}
    tipo = str(acao.get("tipo") or "").strip().lower()
    alvo = str(acao.get("alvo") or acao.get("query") or acao.get("texto") or "").strip()
    extra = acao.get("extra") if isinstance(acao.get("extra"), dict) else {}
    return {"tipo": tipo, "alvo": alvo, "extra": extra}


def _abrir_app(alvo: str, apps_cfg: Dict[str, Any]) -> Dict[str, Any]:
    chave = alvo.strip().lower()
    caminho = apps_cfg.get(chave) or apps_cfg.get(alvo.strip()) or alvo.strip()
    if not caminho:
        return {"ok": False, "detalhe": "Nenhum aplicativo especificado."}
    if os.path.exists(caminho):
        subprocess.Popen([caminho], shell=False)
        return {"ok": True, "detalhe": f"Aplicativo iniciado: {alvo}"}
    try:
        os.startfile(caminho)  # type: ignore[attr-defined]
        return {"ok": True, "detalhe": f"Comando enviado para abrir: {alvo}"}
    except Exception:
        subprocess.Popen([caminho], shell=True)
        return {"ok": True, "detalhe": f"Aplicativo iniciado via shell: {alvo}"}


def _abrir_youtube(alvo: str) -> Dict[str, Any]:
    termo = alvo.strip()
    url = f"https://www.youtube.com/results?search_query={urllib.parse.quote(termo)}" if termo else "https://www.youtube.com"
    webbrowser.open(url)
    return {"ok": True, "detalhe": f"YouTube aberto: {termo or 'página inicial'}"}


def _abrir_whatsapp(alvo: str, contatos_cfg: Dict[str, Any]) -> Dict[str, Any]:
    texto = alvo.strip()
    numero = ""
    mensagem = ""
    for nome, num in contatos_cfg.items():
        if nome.lower() in texto.lower():
            numero = "".join(ch for ch in str(num) if ch.isdigit())
            break
    if ":" in texto:
        esq, dir_ = texto.split(":", 1)
        if not numero:
            numero = "".join(ch for ch in esq if ch.isdigit())
        mensagem = dir_.strip()
    elif not numero:
        digitos = "".join(ch for ch in texto if ch.isdigit())
        if len(digitos) >= 10:
            numero = digitos
        else:
            mensagem = texto
    if numero:
        url = f"https://wa.me/{numero}?text={urllib.parse.quote(mensagem)}" if mensagem else f"https://wa.me/{numero}"
    else:
        url = "https://web.whatsapp.com"
    webbrowser.open(url)
    return {"ok": True, "detalhe": f"WhatsApp aberto ({numero or 'web'})"}


def _pedir_lanche(alvo: str, loja_cfg: Dict[str, Any]) -> Dict[str, Any]:
    nome_loja = str(loja_cfg.get("nome") or "Loja")
    whatsapp_loja = "".join(ch for ch in str(loja_cfg.get("whatsapp") or "") if ch.isdigit())
    endereco = str(loja_cfg.get("endereco_padrao") or "")
    pagamento = str(loja_cfg.get("pagamento_padrao") or "")
    linhas = [f"Olá *{nome_loja}*, gostaria de fazer um pedido:"]
    if alvo:
        linhas.append(f"- Item/Pedido: {alvo}")
    if endereco:
        linhas.append(f"- Endereço: {endereco}")
    if pagamento:
        linhas.append(f"- Pagamento: {pagamento}")
    texto_pedido = "\n".join(linhas)
    url = f"https://wa.me/{whatsapp_loja}?text={urllib.parse.quote(texto_pedido)}" if whatsapp_loja else "https://web.whatsapp.com"
    webbrowser.open(url)
    return {"ok": True, "detalhe": f"Pedido preparado para {nome_loja}"}


def executar_acao_backend(acao: Dict[str, Any]) -> Dict[str, Any]:
    prep = preparar_acao(acao)
    tipo = prep["tipo"]
    alvo = prep["alvo"]
    cfg = carregar_config()
    apps_cfg = cfg.get("apps") if isinstance(cfg.get("apps"), dict) else {}
    contatos_cfg = cfg.get("contatos") if isinstance(cfg.get("contatos"), dict) else {}
    loja_cfg = cfg.get("loja") if isinstance(cfg.get("loja"), dict) else {}
    try:
        if tipo == "abrir_app":
            return _abrir_app(alvo, apps_cfg)
        if tipo == "youtube":
            return _abrir_youtube(alvo)
        if tipo == "whatsapp":
            return _abrir_whatsapp(alvo, contatos_cfg)
        if tipo == "pedir_lanche":
            return _pedir_lanche(alvo, loja_cfg)
        return {"ok": False, "detalhe": f"Tipo de ação não suportado: {tipo or 'vazio'}"}
    except Exception as exc:
        return {"ok": False, "detalhe": f"Falha ao executar ação '{tipo}': {exc}"}
