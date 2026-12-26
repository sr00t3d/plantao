#!/usr/bin/env python3
"""Plantão — sysadmin de bolso (Hack-mas Fly.io).

Checagens reais, só biblioteca padrão: DNS (A/AAAA/MX/TXT/NS/CNAME via
consulta DNS direta), TLS, cadeia de redirecionamento HTTP→HTTPS, tempo
de resposta, cabeçalhos de segurança, SPF/DMARC e IPv6. Diagnóstico em
português simples por área, nota 0–100 com critério declarado e próximos
passos com configuração pronta para copiar. Só domínio público: IP
privado/loopback é recusado (inclusive em redirecionamento).
Uso CLI: python3 plantao.py dominio.com.br
"""
import http.client
import ipaddress
import socket
import ssl
import struct
import sys
import time
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

# ---------- DNS ----------
TIPOS = {"A": 1, "NS": 2, "CNAME": 5, "MX": 15, "TXT": 16, "AAAA": 28}
_TIPO_NOME = {v: k for k, v in TIPOS.items()}


def _resolver():
    try:
        for linha in open("/etc/resolv.conf"):
            partes = linha.split()
            if len(partes) >= 2 and partes[0] == "nameserver":
                ip = ipaddress.ip_address(partes[1])
                if ip.version == 4:
                    return partes[1]
    except Exception:
        pass
    return "1.1.1.1"


def _nome_dns(buf, pos):
    rotulos, saltou, fim = [], False, pos
    while True:
        n = buf[pos]
        if n == 0:
            if not saltou:
                fim = pos + 1
            break
        if n & 0xC0 == 0xC0:
            ponteiro = struct.unpack(">H", buf[pos:pos + 2])[0] & 0x3FFF
            if not saltou:
                fim = pos + 2
            pos, saltou = ponteiro, True
            continue
        rotulos.append(buf[pos + 1:pos + 1 + n].decode("utf-8", "replace"))
        pos += 1 + n
    return ".".join(rotulos), fim


def _consultar_doh(host, tipo):
    """Reserva via DNS-over-HTTPS (Cloudflare) se o UDP estiver bloqueado."""
    import json
    import urllib.request
    req = urllib.request.Request(
        f"https://cloudflare-dns.com/dns-query?name={host}&type={tipo}",
        headers={"Accept": "application/dns-json", "User-Agent": "Plantao/0.3"})
    with urllib.request.urlopen(req, timeout=8) as r:
        dados = json.loads(r.read())
    saida = []
    for resp in dados.get("Answer", []):
        if resp.get("type") != TIPOS[tipo]:
            continue
        valor = resp.get("data", "").strip()
        if tipo == "TXT":
            valor = valor.strip('"').replace('" "', "")
        elif tipo in ("NS", "CNAME"):
            valor = valor.rstrip(".")
        elif tipo == "MX":
            pref, _, nome = valor.partition(" ")
            valor = f"{pref} {nome.rstrip('.')}"
        saida.append(valor)
    return saida


def consultar_dns(host, tipo):
    """Consulta DNS direta (UDP), com reserva DoH. Lista de strings."""
    try:
        return _consultar_udp(host, tipo)
    except Exception:
        return _consultar_doh(host, tipo)


def _consultar_udp(host, tipo):
    qname = b"".join(bytes([len(p)]) + p.encode() for p in host.split(".")) + b"\x00"
    pacote = struct.pack(">HHHHHH", 0x504C, 0x0100, 1, 0, 0, 0) + qname + struct.pack(">HH", TIPOS[tipo], 1)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(5)
        s.sendto(pacote, (_resolver(), 53))
        buf, _ = s.recvfrom(4096)
    _, _, qd, an, _, _ = struct.unpack(">HHHHHH", buf[:12])
    pos = 12
    for _ in range(qd):
        _, pos = _nome_dns(buf, pos)
        pos += 4
    saida = []
    for _ in range(an):
        _, pos = _nome_dns(buf, pos)
        rtype, _cls, _ttl, rdlen = struct.unpack(">HHIH", buf[pos:pos + 10])
        pos += 10
        rdata, fim = buf[pos:pos + rdlen], pos + rdlen
        nome_tipo = _TIPO_NOME.get(rtype)
        if nome_tipo == tipo:
            if tipo == "A" and rdlen == 4:
                saida.append(socket.inet_ntoa(rdata))
            elif tipo == "AAAA" and rdlen == 16:
                saida.append(socket.inet_ntop(socket.AF_INET6, rdata))
            elif tipo in ("NS", "CNAME"):
                saida.append(_nome_dns(buf, pos)[0])
            elif tipo == "MX" and rdlen > 2:
                pref = struct.unpack(">H", rdata[:2])[0]
                saida.append(f"{pref} {_nome_dns(buf, pos + 2)[0]}")
            elif tipo == "TXT":
                textos, i = [], 0
                while i < rdlen:
                    n = rdata[i]
                    textos.append(rdata[i + 1:i + 1 + n].decode("utf-8", "replace"))
                    i += 1 + n
                saida.append("".join(textos))
        pos = fim
    return saida


def publico(host):
    infos = socket.getaddrinfo(host, None)
    ips = sorted({i[4][0] for i in infos})
    for ip in ips:
        addr = ipaddress.ip_address(ip)
        # 198.18.0.0/15 = fake-IP de proxy (teste local); no Sprite o DNS é real
        if not addr.is_global and addr not in ipaddress.ip_network("198.18.0.0/15"):
            raise ValueError(f"{host} resolve para IP não público ({ip}); recusado.")
    return ips


# ---------- TLS / HTTP ----------
def tls_info(host):
    ctx = ssl.create_default_context()
    with socket.create_connection((host, 443), timeout=8) as s:
        with ctx.wrap_socket(s, server_hostname=host) as ss:
            cert = ss.getpeercert()
            fim = datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
            inicio = datetime.strptime(cert["notBefore"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
            emissor = dict(x[0] for x in cert.get("issuer", []))
            san = [v for k, v in cert.get("subjectAltName", []) if k == "DNS"]
            return {
                "dias": (fim - datetime.now(timezone.utc)).days,
                "valido_ate": fim.date().isoformat(),
                "emitido_em": inicio.date().isoformat(),
                "emissor": emissor.get("organizationName", "?"),
                "versao": ss.version(),
                "cifra": ss.cipher()[0] if ss.cipher() else "?",
                "nomes": san,
            }


def _requisicao(url):
    u = urlparse(url)
    publico(u.hostname)  # guarda anti-SSRF também em redirect
    caminho = u.path or "/"
    if u.query:
        caminho += "?" + u.query
    if u.scheme == "https":
        conn = http.client.HTTPSConnection(u.hostname, 443, timeout=10,
                                           context=ssl.create_default_context())
    else:
        conn = http.client.HTTPConnection(u.hostname, 80, timeout=10)
    t0 = time.time()
    try:
        conn.request("GET", caminho, headers={"User-Agent": "Plantao/0.3", "Accept": "*/*"})
        r = conn.getresponse()
        r.read(65536)
        cab = {k.lower(): v for k, v in r.getheaders()}
        return r.status, cab, round((time.time() - t0) * 1000)
    finally:
        conn.close()


def cadeia(url, maximo=5):
    """Segue redirecionamentos manualmente e devolve a cadeia inteira."""
    passos, atual = [], url
    for _ in range(maximo + 1):
        status, cab, ms = _requisicao(atual)
        passos.append({"url": atual, "status": status, "ms": ms, "cabecalhos": cab})
        destino = cab.get("location")
        if status in (301, 302, 303, 307, 308) and destino:
            atual = urljoin(atual, destino)
            continue
        break
    return passos


CABECALHOS_SEGURANCA = {
    "strict-transport-security": ("HSTS", 'add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;'),
    "content-security-policy": ("CSP", 'add_header Content-Security-Policy "default-src \'self\'" always;  # ajustar às origens reais do site'),
    "x-content-type-options": ("X-Content-Type-Options", "add_header X-Content-Type-Options nosniff always;"),
    "x-frame-options": ("X-Frame-Options", "add_header X-Frame-Options SAMEORIGIN always;"),
    "referrer-policy": ("Referrer-Policy", 'add_header Referrer-Policy "strict-origin-when-cross-origin" always;'),
}

ORDEM = {"ALTA": 0, "MEDIA": 1, "BAIXA": 2}


def _area(nome, titulo):
    return {"nome": nome, "titulo": titulo, "estado": "OK", "resumo": "",
            "detalhes": [], "achados": []}


def _pior(area, gravidade):
    if area["estado"] == "OK" or ORDEM[gravidade] < ORDEM[area["estado"]]:
        area["estado"] = gravidade


def diagnosticar(host):
    """Diagnóstico estruturado. Retorna dict com áreas, nota e passos."""
    host = (host.strip().lower().removeprefix("https://")
            .removeprefix("http://").split("/")[0].split(":")[0])
    areas = {n: _area(n, t) for n, t in [
        ("dns", "DNS — o endereço do site"),
        ("tls", "Certificado TLS — o cadeado"),
        ("http", "HTTP — o site responde?"),
        ("email", "E-mail — SPF e DMARC"),
        ("seguranca", "Segurança — cabeçalhos"),
    ]}
    passos, nota = [], 100

    def passo(texto, comando=None):
        if texto not in [p["texto"] for p in passos]:
            passos.append({"texto": texto, "comando": comando})

    # --- DNS ---
    dns = areas["dns"]
    registros = {}
    for tipo in ("A", "AAAA", "MX", "TXT", "NS", "CNAME"):
        try:
            registros[tipo] = consultar_dns(host, tipo)
        except Exception as e:
            registros[tipo] = []
            dns["detalhes"].append(f"Consulta {tipo} falhou: {e}")
    try:
        ips = publico(host)
    except Exception as e:
        dns["estado"] = "ALTA"
        dns["resumo"] = "O domínio não resolve: para o visitante, o site não existe."
        dns["detalhes"].append(str(e))
        passo("Conferir a zona DNS no provedor e a propagação.", f"dig +short {host}")
        return _fechar(host, areas, 20, passos, registros)
    dns["detalhes"] += [f"A: {', '.join(registros['A']) or '—'}",
                        f"AAAA (IPv6): {', '.join(registros['AAAA']) or 'sem IPv6'}",
                        f"MX: {', '.join(registros['MX']) or 'sem MX'}",
                        f"NS: {', '.join(registros['NS']) or '—'}"]
    if registros["CNAME"]:
        dns["detalhes"].append(f"CNAME: {', '.join(registros['CNAME'])}")
    outros_txt = [t for t in registros["TXT"] if not t.lower().startswith("v=spf1")]
    if outros_txt:
        dns["detalhes"].append(f"TXT: {len(registros['TXT'])} registro(s) "
                                f"({len(outros_txt)} de verificação/outros, conteúdo omitido)")
    ipv6 = bool(registros["AAAA"])
    if not ipv6:
        nota -= 2
        dns["achados"].append(("BAIXA", "sem IPv6 (AAAA): parte dos visitantes modernos chega por caminho mais longo"))
        _pior(dns, "BAIXA")
        passo("Publicar registro AAAA se o servidor/CDN tiver IPv6.")
    dns["resumo"] = (f"Resolve para {', '.join(ips[:4])}"
                     + (" com IPv6." if ipv6 else ", ainda sem IPv6."))

    # --- E-mail: SPF/DMARC ---
    email = areas["email"]
    spf = [t for t in registros["TXT"] if t.lower().startswith("v=spf1")]
    try:
        dmarc = [t for t in consultar_dns(f"_dmarc.{host}", "TXT")
                 if t.lower().startswith("v=dmarc1")]
    except Exception:
        dmarc = []
    email["detalhes"] = [f"MX: {', '.join(registros['MX']) or 'sem MX'}",
                         f"SPF: {spf[0] if spf else 'ausente'}",
                         f"DMARC: {dmarc[0] if dmarc else 'ausente'}"]
    if not registros["MX"]:
        nota -= 5
        email["achados"].append(("MEDIA", "sem registro MX: o domínio não recebe e-mail"))
        _pior(email, "MEDIA")
        passo("Criar os registros MX do provedor de e-mail, se o domínio deve receber correio.")
    if not spf:
        nota -= 5
        email["achados"].append(("MEDIA", "sem SPF: qualquer servidor pode fingir enviar e-mail como este domínio"))
        _pior(email, "MEDIA")
        passo("Publicar SPF com os remetentes reais (ajustar o include ao provedor).",
              f'{host}.  TXT  "v=spf1 include:_spf.provedor.example -all"')
    if not dmarc:
        nota -= 5
        email["achados"].append(("MEDIA", "sem DMARC: sem política contra falsificação do domínio"))
        _pior(email, "MEDIA")
        passo("Publicar DMARC começando em monitoramento e apertar depois.",
              f'_dmarc.{host}.  TXT  "v=DMARC1; p=none; rua=mailto:dmarc@{host}"')
    elif "p=none" in dmarc[0].replace(" ", ""):
        nota -= 2
        email["achados"].append(("BAIXA", "DMARC em p=none: só monitora, ainda não bloqueia falsificação"))
        _pior(email, "BAIXA")
        passo("Depois de ler os relatórios DMARC, subir para p=quarantine e p=reject.")
    email["resumo"] = ("SPF e DMARC presentes." if spf and dmarc
                       else "Falta proteção contra falsificação de e-mail (ver achados).")

    # --- TLS ---
    tls_area = areas["tls"]
    try:
        t = tls_info(host)
        tls_area["detalhes"] = [
            f"Válido até {t['valido_ate']} ({t['dias']} dias restantes)",
            f"Emitido em {t['emitido_em']} por {t['emissor']}",
            f"Protocolo {t['versao']}, cifra {t['cifra']}",
            f"Nomes no certificado: {', '.join(t['nomes'][:6]) or '—'}",
        ]
        if t["dias"] < 0:
            nota -= 35
            tls_area["achados"].append(("ALTA", "certificado vencido: o navegador bloqueia o site"))
            _pior(tls_area, "ALTA")
            passo("Renovar o certificado agora (AutoSSL/Let's Encrypt no painel).")
        elif t["dias"] < 15:
            nota -= 15
            tls_area["achados"].append(("MEDIA", f"certificado vence em {t['dias']} dias"))
            _pior(tls_area, "MEDIA")
            passo("Renovar o certificado esta semana e conferir a renovação automática.")
        elif t["dias"] < 30:
            nota -= 7
            tls_area["achados"].append(("BAIXA", f"certificado vence em {t['dias']} dias"))
            _pior(tls_area, "BAIXA")
            passo("Confirmar que a renovação automática do certificado está ativa.")
        tls_area["resumo"] = f"Cadeado válido por mais {t['dias']} dias ({t['emissor']})."
    except Exception as e:
        nota -= 35
        tls_area["estado"] = "ALTA"
        tls_area["resumo"] = "O HTTPS não fecha: o visitante vê aviso de segurança."
        tls_area["detalhes"].append(f"Falha TLS: {e}")
        tls_area["achados"].append(("ALTA", "HTTPS não fecha"))
        passo("Instalar/renovar o certificado e conferir a cadeia completa.",
              f"openssl s_client -connect {host}:443 -servername {host} </dev/null")

    # --- HTTP / redirecionamentos ---
    http_area = areas["http"]
    cab_final = {}
    try:
        passos_http = cadeia(f"https://{host}/")
        final = passos_http[-1]
        cab_final = final["cabecalhos"]
        for p in passos_http:
            http_area["detalhes"].append(f"{p['url']} → {p['status']} em {p['ms']} ms")
        tech = []
        if cab_final.get("server"):
            tech.append(f"Server: {cab_final['server']}")
        if cab_final.get("x-powered-by"):
            tech.append(f"X-Powered-By: {cab_final['x-powered-by']}")
        if cab_final.get("cf-ray"):
            tech.append("atrás da Cloudflare (cf-ray presente)")
        if cab_final.get("via"):
            tech.append(f"Via: {cab_final['via']}")
        http_area["detalhes"] += tech or ["Servidor não se identifica nos cabeçalhos."]
        if final["status"] >= 500:
            nota -= 30
            http_area["achados"].append(("ALTA", f"servidor responde {final['status']}"))
            _pior(http_area, "ALTA")
            passo("Ler o error_log do domínio e do PHP antes de reiniciar qualquer serviço.")
        elif final["status"] >= 400:
            nota -= 10
            http_area["achados"].append(("MEDIA", f"página inicial responde {final['status']}"))
            _pior(http_area, "MEDIA")
        if final["ms"] > 3000:
            nota -= 10
            http_area["achados"].append(("MEDIA", f"resposta lenta ({final['ms']} ms)"))
            _pior(http_area, "MEDIA")
            passo("Medir TTFB e cache antes de culpar a hospedagem.", f"curl -o /dev/null -s -w '%{{time_starttransfer}}s\\n' https://{host}/")
        elif final["ms"] > 1500:
            nota -= 5
            http_area["achados"].append(("BAIXA", f"resposta em {final['ms']} ms, dá para melhorar"))
            _pior(http_area, "BAIXA")
        http_area["resumo"] = f"HTTPS responde {final['status']} em {final['ms']} ms."
        http_area["status_final"] = final["status"]
        http_area["ms_final"] = final["ms"]
    except Exception as e:
        nota -= 30
        http_area["estado"] = "ALTA"
        http_area["resumo"] = "O site não responde em HTTPS."
        http_area["detalhes"].append(f"Falha HTTPS: {e}")
        http_area["achados"].append(("ALTA", "site não responde em HTTPS"))
        passo("Conferir se o serviço web está de pé e a porta 443 aberta.",
              f"curl -v https://{host}/")
    try:
        passos_http2 = cadeia(f"http://{host}/")
        for p in passos_http2:
            http_area["detalhes"].append(f"{p['url']} → {p['status']} em {p['ms']} ms")
        if not passos_http2[-1]["url"].startswith("https://"):
            nota -= 10
            http_area["achados"].append(("MEDIA", "HTTP não redireciona para HTTPS: visitante pode ficar na versão sem cadeado"))
            _pior(http_area, "MEDIA")
            passo("Forçar redirecionamento 301 de HTTP para HTTPS.",
                  "return 301 https://$host$request_uri;  # nginx, bloco da porta 80")
    except Exception as e:
        http_area["detalhes"].append(f"HTTP (porta 80) falhou: {e}")

    # --- Cabeçalhos de segurança ---
    seg = areas["seguranca"]
    faltantes = []
    for chave, (rotulo, snippet) in CABECALHOS_SEGURANCA.items():
        presente = chave in cab_final or (
            chave == "x-frame-options" and "frame-ancestors" in cab_final.get("content-security-policy", ""))
        seg["detalhes"].append(f"{rotulo}: {'presente — ' + cab_final[chave][:110] if presente and chave in cab_final else 'presente via CSP' if presente else 'AUSENTE'}")
        if not presente:
            faltantes.append((rotulo, snippet))
    if faltantes:
        nota -= 3 * len(faltantes)
        for rotulo, snippet in faltantes:
            seg["achados"].append(("BAIXA", f"sem cabeçalho {rotulo}"))
            passo(f"Adicionar {rotulo} (nginx; adaptar se for Apache/CDN).", snippet)
        _pior(seg, "BAIXA")
        seg["resumo"] = f"{5 - len(faltantes)} de 5 cabeçalhos de segurança presentes."
    else:
        seg["resumo"] = "Os 5 cabeçalhos de segurança estão presentes."

    return _fechar(host, areas, max(0, nota), passos, registros)


def _fechar(host, areas, nota, passos, registros):
    achados = [(g, t, a["titulo"]) for a in areas.values() for g, t in a["achados"]]
    achados.sort(key=lambda x: ORDEM[x[0]])
    return {
        "host": host,
        "quando": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "nota": nota,
        "gravidade": achados[0][0] if achados else "OK",
        "areas": list(areas.values()),
        "achados": achados,
        "passos": passos,
        "registros": registros,
    }


CRITERIO_NOTA = ("Nota 0–100: começa em 100 e desconta — DNS quebrado −60 (teto 20), "
                 "TLS vencido/quebrado −35, HTTPS 5xx ou sem resposta −30, certificado "
                 "<15 dias −15, HTTP sem redirect −10, lentidão −5/−10, sem MX/SPF/DMARC "
                 "−5 cada, cada cabeçalho de segurança ausente −3, sem IPv6 −2.")


def markdown(d, historico=None):
    md = [f"# Plantão: {d['host']}", "",
          f"**Nota {d['nota']}/100** · gravidade maior: {d['gravidade']} · {d['quando']}",
          "", f"_{CRITERIO_NOTA}_", ""]
    if historico:
        md += ["## Comparado ao diagnóstico anterior", ""] + [f"- {h}" for h in historico] + [""]
    for a in d["areas"]:
        md += [f"## {a['titulo']} — {a['estado']}", "", a["resumo"], ""]
        md += [f"- {x}" for x in a["detalhes"]]
        md += [f"- **[{g}]** {t}" for g, t in a["achados"]] + [""]
    if d["passos"]:
        md += ["## Próximos passos, nesta ordem", ""]
        for i, p in enumerate(d["passos"], 1):
            md.append(f"{i}. {p['texto']}")
            if p["comando"]:
                md += ["", "   ```", f"   {p['comando']}", "   ```", ""]
    else:
        md += ["Nada quebrado nas checagens. O plantão pode dormir.", ""]
    md += ["Gerado pelo Plantão rodando num Sprite da Fly.io (Hack-mas), "
           "salvo via conector GitHub sem token no Sprite."]
    return "\n".join(md) + "\n"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(1)
    print(markdown(diagnosticar(sys.argv[1])))
