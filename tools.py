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
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            dados = json.load(f)
            return dados if isinstance(dados, dict) else {"apps": {}, "contatos": {}, "loja": {}}
    except Exception:
        return {"apps": {}, "contatos": {}, "loja": {}}


def preparar_acao(dados: Dict[str, Any]) -> Dict[str, Any]:
    tipo = (dados.get("tipo") or "").strip().lower()
    cfg = carregar_config()

    if tipo == "abrir_app":
        alvo = (dados.get("alvo") or "").strip()
        apps_cfg = cfg.get("apps", {})
        caminho = apps_cfg.get(alvo.lower(), alvo) if isinstance(apps_cfg, dict) else alvo
        return {"tipo": "abrir_app", "alvo": alvo, "caminho": caminho}

    if tipo == "youtube":
        termo = (dados.get("termo") or "").strip()
        tocar = bool(dados.get("tocar", True))
        return {"tipo": "youtube", "termo": termo, "tocar": tocar}

    if tipo == "whatsapp":
        contato = (dados.get("contato") or "").strip()
        mensagem = (dados.get("mensagem") or "").strip()
        contatos_cfg = cfg.get("contatos", {})
        telefone = contatos_cfg.get(contato, "") if isinstance(contatos_cfg, dict) else ""
        return {
            "tipo": "whatsapp",
            "contato": contato,
            "telefone": telefone,
            "mensagem": mensagem,
        }

    if tipo == "pedir_lanche":
        loja_cfg = cfg.get("loja", {}) if isinstance(cfg.get("loja"), dict) else {}
        itens = dados.get("itens") if isinstance(dados.get("itens"), list) else []
        observacoes = (dados.get("observacoes") or "").strip()
        endereco = (dados.get("endereco") or loja_cfg.get("endereco_padrao") or "").strip()
        pagamento = (dados.get("pagamento") or loja_cfg.get("pagamento_padrao") or "").strip()
        return {
            "tipo": "pedir_lanche",
            "loja_nome": loja_cfg.get("nome", "Lanchonete"),
            "loja_whatsapp": loja_cfg.get("whatsapp", ""),
            "itens": itens,
            "observacoes": observacoes,
            "endereco": endereco,
            "pagamento": pagamento,
        }

    return {"tipo": tipo or "desconhecida", "raw": dados}


def executar_acao_backend(acao: Dict[str, Any]) -> Dict[str, Any]:
    tipo = (acao.get("tipo") or "").strip().lower()

    try:
        if tipo == "abrir_app":
            caminho = (acao.get("caminho") or acao.get("alvo") or "").strip()
            if not caminho:
                return {"ok": False, "detalhe": "Nenhum aplicativo ou comando informado."}
            if os.name == "nt":
                os.startfile(caminho)  # type: ignore[attr-defined]
            else:
                subprocess.Popen([caminho])
            return {"ok": True, "detalhe": f"Aberto: {caminho}"}

        if tipo == "youtube":
            termo = (acao.get("termo") or "").strip()
            if not termo:
                return {"ok": False, "detalhe": "Nenhum termo de pesquisa informado."}
            tocar = bool(acao.get("tocar", True))
            if tocar:
                try:
                    import pywhatkit  # type: ignore
                    pywhatkit.playonyt(termo)
                    return {"ok": True, "detalhe": f"Reproduzindo no YouTube: {termo}"}
                except Exception:
                    pass
            url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(termo)}"
            webbrowser.open(url)
            return {"ok": True, "detalhe": f"Pesquisa aberta no YouTube: {termo}"}

        if tipo == "whatsapp":
            telefone = "".join(ch for ch in str(acao.get("telefone") or "") if ch.isdigit())
            mensagem = (acao.get("mensagem") or "").strip()
            if not telefone:
                return {
                    "ok": False,
                    "detalhe": f"Contato '{acao.get('contato', '')}' sem número cadastrado no config.json.",
                }
            url = f"https://wa.me/{telefone}?text={urllib.parse.quote(mensagem)}"
            webbrowser.open(url)
            return {"ok": True, "detalhe": f"WhatsApp aberto para {acao.get('contato') or telefone}."}

        if tipo == "pedir_lanche":
            telefone = "".join(ch for ch in str(acao.get("loja_whatsapp") or "") if ch.isdigit())
            itens = acao.get("itens") or []
            linhas = ["*Pedido:*"] + [f"- {item}" for item in itens]
            if acao.get("observacoes"):
                linhas.append(f"*Obs:* {acao['observacoes']}")
            if acao.get("endereco"):
                linhas.append(f"*Endereço:* {acao['endereco']}")
            if acao.get("pagamento"):
                linhas.append(f"*Pagamento:* {acao['pagamento']}")
            texto = "\n".join(linhas)
            if telefone:
                url = f"https://wa.me/{telefone}?text={urllib.parse.quote(texto)}"
                webbrowser.open(url)
                return {"ok": True, "detalhe": "Pedido montado e enviado para o WhatsApp da loja."}
            return {"ok": False, "detalhe": "WhatsApp da loja não configurado no config.json."}

        return {"ok": False, "detalhe": f"Tipo de ação não suportado: {tipo}"}
    except Exception as erro:
        return {"ok": False, "detalhe": str(erro)}
