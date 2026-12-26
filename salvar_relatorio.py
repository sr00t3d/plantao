#!/usr/bin/env python3
"""Salva relatorio do Plantao no GitHub usando o conector Sprites.

Roda DENTRO do Sprite: descobre o gateway com `sprite-env connectors find
github --json` e chama a API do GitHub pelo gateway, sem token no Sprite
(a credencial fica na organizacao Fly.io; o gateway anexa na saida).
Destino: repo privado plantao-relatorios na conta do conector.
"""
import base64, json, subprocess, urllib.request, urllib.error
from datetime import datetime, timezone

REPO = "plantao-relatorios"

def gateway():
    # Descoberta por HTTP interno (o binario sprite-env nao roda no contexto
    # do servico): lista os conectores que este Sprite pode usar.
    req = urllib.request.Request(
        "http://sprite.internal/v1/gateway/list?provider=github",
        headers={"User-Agent": "Plantao/0.2"})
    with urllib.request.urlopen(req, timeout=30) as r:
        dados = json.loads(r.read())
    achado = []
    def procurar(x):
        if isinstance(x, dict):
            if x.get("provider") == "github" and x.get("gateway_base_url"):
                achado.append(x["gateway_base_url"])
            for v in x.values():
                procurar(v)
        elif isinstance(x, list):
            for v in x:
                procurar(v)
    procurar(dados.get("connections", dados))
    if not achado:
        raise RuntimeError("conector GitHub nao aparece como utilizavel por este Sprite")
    return achado[0].rstrip("/")

def chamar(base, metodo, caminho, corpo=None):
    req = urllib.request.Request(
        base + caminho, method=metodo,
        data=json.dumps(corpo).encode() if corpo is not None else None,
        headers={"Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28",
                 "User-Agent": "Plantao/0.2",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}

def _dono_e_repo(base):
    status, eu = chamar(base, "GET", "/user")
    if status != 200:
        raise RuntimeError(f"gateway /user respondeu {status}: {eu.get('message','')}")
    dono = eu["login"]
    status, repo = chamar(base, "GET", f"/repos/{dono}/{REPO}")
    if status == 404:
        status, repo = chamar(base, "POST", "/user/repos", {
            "name": REPO, "private": True,
            "description": "Relatorios de diagnostico do Plantao (Hack-mas Fly.io)"})
        if status not in (200, 201):
            raise RuntimeError(f"criar repo respondeu {status}: {repo.get('message','')}")
    elif status != 200:
        raise RuntimeError(f"ler repo respondeu {status}: {repo.get('message','')}")
    return dono


def _gravar(base, dono, caminho, conteudo, mensagem):
    status, resp = chamar(base, "PUT", f"/repos/{dono}/{REPO}/contents/{caminho}", {
        "message": mensagem,
        "content": base64.b64encode(conteudo.encode()).decode()})
    if status not in (200, 201):
        raise RuntimeError(f"gravar relatorio respondeu {status}: {resp.get('message','')}")
    return resp.get("content", {}).get("html_url") or \
        f"https://github.com/{dono}/{REPO}/blob/main/{caminho}"


def salvar_markdown(dominio, conteudo):
    """Cria o repo privado se preciso e grava o relatorio. Retorna a URL."""
    base = gateway()
    dono = _dono_e_repo(base)
    agora = datetime.now(timezone.utc).strftime("%Y-%m-%d-%H%M%S")
    return _gravar(base, dono, f"relatorios/{agora}-{dominio}.md", conteudo,
                   f"Plantao: diagnostico de {dominio}")


def salvar_log_markdown(conteudo):
    """Grava relatorio de log em relatorios-log/ no mesmo repo privado."""
    base = gateway()
    dono = _dono_e_repo(base)
    agora = datetime.now(timezone.utc).strftime("%Y-%m-%d-%H%M%S")
    return _gravar(base, dono, f"relatorios-log/{agora}-log.md", conteudo,
                   "Plantao: diagnostico de log")


def historico_dados(dominio, limite=24):
    """Pontos do gráfico: [{data, nota, gravidade}] dos relatórios salvos.

    Lê via conector os relatórios do domínio (mais recentes até o limite)
    e extrai nota/gravidade de cada um. Vazio se não houver ou se o
    conector não responder — nunca inventa ponto.
    """
    import re
    try:
        base = gateway()
        status, eu = chamar(base, "GET", "/user")
        if status != 200:
            return []
        dono = eu["login"]
        status, itens = chamar(base, "GET", f"/repos/{dono}/{REPO}/contents/relatorios")
        if status != 200 or not isinstance(itens, list):
            return []
        arquivos = sorted(
            [i for i in itens if i.get("name", "").endswith(f"-{dominio}.md")],
            key=lambda i: i["name"])[-limite:]
        pontos = []
        for arq in arquivos:
            status, dados = chamar(
                base, "GET", f"/repos/{dono}/{REPO}/contents/{arq['path']}")
            if status != 200:
                continue
            texto = base64.b64decode(dados.get("content", "")).decode(
                "utf-8", "replace")
            m = re.search(r"Nota (\d+)/100", texto)
            if not m:
                continue
            g = re.search(r"gravidade maior: (\w+)", texto)
            pontos.append({"data": arq["name"][:10], "nota": int(m.group(1)),
                           "gravidade": g.group(1) if g else ""})
        return pontos
    except Exception:
        return []

def historico(dominio, nota_atual=None, gravidade_atual=None):
    """Lê relatórios anteriores do mesmo domínio via conector e compara.

    Retorna lista de frases em português (vazia se não houver anterior
    ou se o conector não estiver acessível — nunca inventa histórico).
    """
    import re
    try:
        base = gateway()
        status, eu = chamar(base, "GET", "/user")
        if status != 200:
            return []
        dono = eu["login"]
        status, itens = chamar(base, "GET", f"/repos/{dono}/{REPO}/contents/relatorios")
        if status != 200 or not isinstance(itens, list):
            return []
        anteriores = sorted(
            [i for i in itens if i.get("name", "").endswith(f"-{dominio}.md")],
            key=lambda i: i["name"])
        if not anteriores:
            return []
        ultimo = anteriores[-1]
        status, arq = chamar(base, "GET", f"/repos/{dono}/{REPO}/contents/{ultimo['path']}")
        if status != 200:
            return []
        texto = base64.b64decode(arq.get("content", "")).decode("utf-8", "replace")
        data = ultimo["name"][:10]
        frases = [f"Já houve {len(anteriores)} diagnóstico(s) deste domínio; "
                  f"o mais recente é de {data}."]
        m = re.search(r"Nota (\d+)/100", texto)
        if m and nota_atual is not None:
            antes = int(m.group(1))
            if antes == nota_atual:
                frases.append(f"A nota segue {nota_atual}/100, igual à de {data}.")
            elif nota_atual > antes:
                frases.append(f"A nota subiu de {antes} para {nota_atual}/100 desde {data}.")
            else:
                frases.append(f"A nota caiu de {antes} para {nota_atual}/100 desde {data} — algo piorou.")
        m = re.search(r"gravidade maior: (\w+)", texto)
        if m and gravidade_atual and m.group(1) == gravidade_atual and gravidade_atual != "OK":
            frases.append(f"A gravidade maior continua {gravidade_atual}, como em {data}: "
                          "o problema principal ainda não foi resolvido.")
        return frases
    except Exception:
        return []


if __name__ == "__main__":
    import sys
    dominio = sys.argv[1] if len(sys.argv) > 1 else "teste"
    texto = sys.stdin.read() or f"# Plantao: {dominio}\n\nRelatorio de teste do conector.\n"
    print(salvar_markdown(dominio, texto))
