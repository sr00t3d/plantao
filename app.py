#!/usr/bin/env python3
"""Plantão — tela única premium (Hack-mas Fly.io). Stdlib apenas, porta 8080.

GET / formulário; POST /diagnosticar resultado por área com nota;
POST /salvar grava o relatório no GitHub pelo conector Sprites
(sem token neste processo) e compara com o diagnóstico anterior.

Visual: ícones SVG inline estilo Lucide (stroke, sprite embutido,
sem CDN/fonte externa), caixas em camadas cinza-carvão + âmbar,
separadores entre seções, microinterações discretas.
"""
import html
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import logdiag
import plantao
import salvar_relatorio

DOMINIO = re.compile(r"^(?=.{4,253}$)([a-z0-9-]+\.)+[a-z]{2,}$")
_ultimo = {}
_lock = threading.Lock()


def pode(ip):
    agora = time.time()
    with _lock:
        if agora - _ultimo.get(ip, 0) < 15 or agora - _ultimo.get("*", 0) < 3:
            return False
        _ultimo[ip] = agora
        _ultimo["*"] = agora
        return True


# --- Ícones SVG inline (estilo Lucide: stroke 2, cantos redondos) ---
# Sprite embutido: nenhuma dependência de CDN/fonte que possa cair.
_ICONES = {
    "sino": "<path d='M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9'/>"
            "<path d='M10.3 21a1.94 1.94 0 0 0 3.4 0'/>",
    "globo": "<circle cx='12' cy='12' r='10'/><path d='M2 12h20'/>"
             "<path d='M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 "
             "15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z'/>",
    "cadeado": "<rect x='3' y='11' width='18' height='11' rx='2'/>"
               "<path d='M7 11V7a5 5 0 0 1 10 0v4'/>",
    "pulso": "<path d='M22 12h-4l-3 9L9 3l-3 9H2'/>",
    "email": "<rect x='2' y='4' width='20' height='16' rx='2'/>"
             "<path d='m22 7-10 6L2 7'/>",
    "escudo": "<path d='M12 22s8-3.6 8-10V5l-8-3-8 3v7c0 6.4 8 10 8 10z'/>"
              "<path d='m9 11.5 2 2 4-4.5'/>",
    "ok": "<circle cx='12' cy='12' r='10'/><path d='m8.5 12.5 2.5 2.5 5-5.5'/>",
    "alerta": "<path d='M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9"
              "a2 2 0 0 0-3.4 0z'/><path d='M12 9v4'/><path d='M12 17h.01'/>",
    "erro": "<circle cx='12' cy='12' r='10'/><path d='m15 9-6 6'/><path d='m9 9 6 6'/>",
    "info": "<circle cx='12' cy='12' r='10'/><path d='M12 16v-4'/><path d='M12 8h.01'/>",
    "copiar": "<rect x='9' y='9' width='13' height='13' rx='2'/>"
              "<path d='M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1'/>",
    "busca": "<circle cx='11' cy='11' r='8'/><path d='m21 21-4.3-4.3'/>",
    "historico": "<path d='M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8'/>"
                 "<path d='M3 3v5h5'/><path d='M12 7v5l4 2'/>",
    "passos": "<path d='M10 6h11'/><path d='M10 12h11'/><path d='M10 18h11'/>"
              "<path d='M4 6h1v4'/><path d='M4 10h2'/>"
              "<path d='M6 18H4c0-1 2-2 2-3s-1-1.5-2-1'/>",
    "terminal": "<path d='m4 17 6-6-6-6'/><path d='M12 19h8'/>",
    "salvar": "<path d='M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z'/>"
              "<path d='M17 21v-8H7v8'/><path d='M7 3v5h8'/>",
    "ramo": "<path d='M6 3v12'/><circle cx='18' cy='6' r='3'/><circle cx='6' cy='18' r='3'/>"
            "<path d='M18 9a9 9 0 0 1-9 9'/>",
    "medidor": "<path d='m12 14 4-4'/><path d='M3.34 19a10 10 0 1 1 17.32 0'/>",
    "camadas": "<path d='m12 2 9 5-9 5-9-5 9-5z'/><path d='m3 12 9 5 9-5'/>"
               "<path d='m3 17 9 5 9-5'/>",
    "seta": "<path d='M5 12h14'/><path d='m12 5 7 7-7 7'/>",
    "brilho": "<path d='M12 3v3'/><path d='M12 18v3'/><path d='M3 12h3'/><path d='M18 12h3'/>"
              "<path d='m5.6 5.6 2.2 2.2'/><path d='m16.2 16.2 2.2 2.2'/>"
              "<path d='m18.4 5.6-2.2 2.2'/><path d='m7.8 16.2-2.2 2.2'/>",
    "arquivo": "<path d='M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z'/>"
               "<path d='M14 2v6h6'/><path d='M16 13H8'/><path d='M16 17H8'/>"
               "<path d='M10 9H8'/>",
    "grafico": "<path d='M3 3v18h18'/><path d='M7 15l4-5 3 3 5-7'/>",
    "chave": "<path d='M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18v3h3l6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.1-.7-.7-2.1z'/>",
}

_ICONE_AREA = {"dns": "globo", "tls": "cadeado", "http": "pulso",
               "email": "email", "seguranca": "escudo"}
_ICONE_ESTADO = {"OK": "ok", "BAIXA": "info", "MEDIA": "alerta", "ALTA": "erro"}


def icone(nome, classe="ic"):
    return (f"<svg class='{classe}' viewBox='0 0 24 24' fill='none' "
            f"stroke='currentColor' stroke-width='2' stroke-linecap='round' "
            f"stroke-linejoin='round' aria-hidden='true' focusable='false'>"
            f"{_ICONES[nome]}</svg>")


def selo(estado):
    return (f"<span class='selo {estado}'>{icone(_ICONE_ESTADO[estado], 'ic ic-mini')}"
            f"{estado}</span>")


def separador(rotulo, icone_nome):
    return (f"<div class='sep' role='separator' aria-label='{html.escape(rotulo)}'>"
            f"<span class='sep-linha'></span>"
            f"<span class='sep-rotulo'>{icone(icone_nome, 'ic ic-mini')}{html.escape(rotulo)}</span>"
            f"<span class='sep-linha'></span></div>")


CSS = """
:root{--fundo:#121418;--painel:#1d2026;--painel2:#23262e;--painel3:#282c35;
--borda:#333845;--borda-suave:#2a2e37;--texto:#f2f3f5;--texto2:#c6cad2;
--muted:#9aa0ab;--ambar:#f5b942;--ambar2:#ffcf6e;--ok:#5fd68f;
--info:#8ec5ff;--media:#f5c86b;--alta:#ff9d94;--raio:18px;
--sombra:0 18px 40px rgba(0,0,0,.45),0 2px 8px rgba(0,0,0,.35);
--sombra-leve:0 8px 24px rgba(0,0,0,.35)}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;color:var(--texto);
margin:0;line-height:1.55;background:
radial-gradient(900px 480px at 85% -10%,rgba(245,185,66,.13),transparent 60%),
radial-gradient(760px 520px at -15% 8%,rgba(142,197,255,.07),transparent 60%),
linear-gradient(180deg,#15171c,var(--fundo) 340px)}
main{max-width:960px;margin:0 auto;padding:44px 18px 60px}
.ic{width:20px;height:20px;flex:none;vertical-align:-4px}
.ic-mini{width:14px;height:14px;vertical-align:-2px}
.ic-grande{width:26px;height:26px}
/* --- cabeçalho / marca --- */
.marca{display:flex;align-items:center;gap:16px}
.sino{width:56px;height:56px;border-radius:16px;flex:none;display:flex;align-items:center;
justify-content:center;color:#17191d;background:linear-gradient(145deg,var(--ambar2),var(--ambar) 55%,#e09a1f);
box-shadow:0 10px 26px rgba(245,185,66,.35),inset 0 1px 0 rgba(255,255,255,.5)}
.marca h1{font-size:38px;margin:0;letter-spacing:-.8px;line-height:1.05}
.marca .sub{color:var(--ambar);font-size:12.5px;font-weight:800;letter-spacing:2.2px;
text-transform:uppercase;margin-top:3px}
.tag{color:var(--texto2);margin:20px 0 0;font-size:16.5px;line-height:1.65;max-width:720px}
.tag b{color:var(--texto)}
/* --- caixa de busca --- */
.caixa{background:linear-gradient(180deg,var(--painel2),var(--painel));
border:1px solid var(--borda);border-radius:var(--raio);box-shadow:var(--sombra);
padding:22px;margin-top:26px;position:relative;overflow:hidden}
.caixa::before{content:'';position:absolute;inset:0 0 auto;height:1px;
background:linear-gradient(90deg,transparent,rgba(245,185,66,.55),transparent)}
form.busca{display:flex;gap:10px;flex-wrap:wrap}
.campo{flex:1;min-width:230px;display:flex;align-items:center;gap:10px;
background:#14161a;border:1px solid var(--borda);border-radius:13px;padding:0 15px;
transition:border-color .18s,box-shadow .18s}
.campo .ic{color:var(--muted)}
.campo:focus-within{border-color:var(--ambar);box-shadow:0 0 0 3px rgba(245,185,66,.22)}
.campo:focus-within .ic{color:var(--ambar)}
input{flex:1;min-width:0;padding:15px 0;border:0;background:transparent;
color:var(--texto);font-size:17px;outline:none}
input::placeholder{color:#6d737e}
button{padding:15px 24px;border:0;border-radius:13px;cursor:pointer;
background:linear-gradient(145deg,var(--ambar2),var(--ambar));color:#17191d;
font-weight:800;font-size:16px;display:inline-flex;align-items:center;gap:9px;
box-shadow:0 8px 20px rgba(245,185,66,.28),inset 0 1px 0 rgba(255,255,255,.45);
transition:transform .15s,filter .15s,box-shadow .15s}
button:hover{filter:brightness(1.06);transform:translateY(-1px)}
button:active{transform:translateY(0)}
button:disabled{opacity:.55;cursor:wait;transform:none}
button:focus-visible,a:focus-visible,summary:focus-visible{
outline:2px solid var(--ambar);outline-offset:2px}
button.sec{background:var(--painel3);color:var(--texto);border:1px solid var(--borda);
box-shadow:var(--sombra-leve)}
button.sec:hover{border-color:#454c5c}
/* --- faixa de áreas --- */
.areas-faixa{display:flex;flex-wrap:wrap;gap:8px;margin-top:18px}
.chip{display:inline-flex;align-items:center;gap:8px;padding:7px 13px;border-radius:999px;
background:rgba(255,255,255,.03);border:1px solid var(--borda-suave);
color:var(--texto2);font-size:13.5px;font-weight:600}
.chip .ic{width:15px;height:15px;color:var(--ambar)}
/* --- separadores --- */
.sep{display:flex;align-items:center;gap:14px;margin:38px 0 18px}
.sep-linha{flex:1;height:1px;background:linear-gradient(90deg,transparent,var(--borda),transparent)}
.sep-rotulo{display:inline-flex;align-items:center;gap:8px;color:var(--muted);
font-size:12px;font-weight:800;letter-spacing:2px;text-transform:uppercase;white-space:nowrap}
.sep-rotulo .ic{color:var(--ambar)}
/* --- hero / nota --- */
.hero{display:flex;gap:26px;align-items:center;flex-wrap:wrap;position:relative;overflow:hidden;
background:linear-gradient(150deg,var(--painel3),var(--painel) 60%);
border:1px solid var(--borda);border-radius:22px;box-shadow:var(--sombra);padding:28px}
.hero::before{content:'';position:absolute;inset:0 0 auto;height:1px;
background:linear-gradient(90deg,transparent,rgba(245,185,66,.6),transparent)}
.anel{width:132px;height:132px;border-radius:50%;display:flex;align-items:center;
justify-content:center;flex:none;box-shadow:0 0 0 6px rgba(255,255,255,.03),var(--sombra-leve)}
.anel b{background:linear-gradient(160deg,#262a32,#1b1e24);width:104px;height:104px;
border-radius:50%;display:flex;flex-direction:column;align-items:center;justify-content:center;
font-size:38px;line-height:1;letter-spacing:-1px;
box-shadow:inset 0 1px 0 rgba(255,255,255,.08)}
.anel small{font-size:11px;color:var(--muted);font-weight:700;letter-spacing:1px;margin-top:3px}
.hero-info{flex:1;min-width:240px}
.hero h2{margin:0 0 10px;font-size:27px;letter-spacing:-.4px;word-break:break-all}
.criterio{color:var(--muted);font-size:12.5px;line-height:1.6;margin:12px 0 0;max-width:580px}
.selo{display:inline-flex;align-items:center;gap:6px;padding:4px 12px;border-radius:999px;
font-weight:800;font-size:12.5px;letter-spacing:.4px;border:1px solid transparent;white-space:nowrap}
.ALTA{background:rgba(255,123,114,.14);color:var(--alta);border-color:rgba(255,123,114,.35)}
.MEDIA{background:rgba(245,185,66,.13);color:var(--media);border-color:rgba(245,185,66,.35)}
.BAIXA{background:rgba(142,197,255,.12);color:var(--info);border-color:rgba(142,197,255,.32)}
.OK{background:rgba(95,214,143,.12);color:var(--ok);border-color:rgba(95,214,143,.32)}
/* --- memória --- */
.hist{background:linear-gradient(160deg,#2a2417,#211d14);border:1px solid #57451a;
border-radius:var(--raio);box-shadow:var(--sombra-leve);padding:20px 24px}
.hist h3{margin:0 0 8px;font-size:16px;display:flex;align-items:center;gap:10px}
.hist h3 .ic{color:var(--ambar)}
.hist ul{margin:0;padding-left:20px}.hist li{line-height:1.65;color:var(--texto2)}
/* --- cards por área --- */
.grade{display:grid;grid-template-columns:repeat(auto-fit,minmax(272px,1fr));gap:16px}
.card{background:linear-gradient(180deg,var(--painel2),var(--painel));
border:1px solid var(--borda-suave);border-radius:var(--raio);
box-shadow:var(--sombra-leve);padding:20px;position:relative;
transition:transform .18s,border-color .18s,box-shadow .18s}
.card:hover{transform:translateY(-3px);border-color:#414856;box-shadow:var(--sombra)}
.card-topo{display:flex;align-items:flex-start;gap:13px}
.icone-caixa{width:44px;height:44px;border-radius:13px;flex:none;display:flex;
align-items:center;justify-content:center;color:var(--ambar);
background:linear-gradient(150deg,rgba(245,185,66,.18),rgba(245,185,66,.05));
border:1px solid rgba(245,185,66,.32);box-shadow:inset 0 1px 0 rgba(255,255,255,.07)}
.card h3{margin:2px 0 0;font-size:16px;line-height:1.35;flex:1}
.card p{color:var(--texto2);line-height:1.6;margin:14px 0 0}
.card ul{margin:10px 0 0;padding-left:18px;color:var(--muted);line-height:1.65;
font-size:14px;word-break:break-word}
.card ul.achados{list-style:none;padding-left:0}
.card ul.achados li{display:flex;gap:9px;align-items:flex-start;margin:9px 0;color:var(--texto2)}
.card ul.achados .selo{margin-top:1px}
details{margin-top:14px;border-top:1px dashed var(--borda-suave);padding-top:12px}
summary{cursor:pointer;color:var(--ambar);font-weight:700;font-size:14px;
display:flex;align-items:center;gap:8px;list-style:none}
summary::-webkit-details-marker{display:none}
summary .ic{transition:transform .18s}
details[open] summary .ic{transform:rotate(90deg)}
/* --- próximos passos --- */
.passos{background:linear-gradient(180deg,var(--painel2),var(--painel));
border:1px solid var(--borda-suave);border-radius:var(--raio);
box-shadow:var(--sombra-leve);padding:24px 26px}
.passos h3{margin:0 0 6px;font-size:18px;display:flex;align-items:center;gap:11px}
.passos h3 .ic{color:var(--ambar)}
.passos ol{list-style:none;counter-reset:passo;margin:14px 0 0;padding:0}
.passos li{counter-increment:passo;position:relative;padding:14px 0 14px 52px;
line-height:1.6;color:var(--texto2);border-top:1px solid var(--borda-suave)}
.passos li:first-child{border-top:0}
.passos li::before{content:counter(passo);position:absolute;left:0;top:12px;
width:34px;height:34px;border-radius:11px;display:flex;align-items:center;justify-content:center;
font-weight:800;color:#17191d;background:linear-gradient(145deg,var(--ambar2),var(--ambar));
box-shadow:0 6px 16px rgba(245,185,66,.25)}
.passos p{color:var(--texto2);margin:8px 0 0}
code{display:block;background:#101216;border:1px solid var(--borda-suave);border-radius:12px;
padding:13px 15px;margin-top:10px;font-size:13px;overflow-x:auto;white-space:pre;
color:#d8e6c3;box-shadow:inset 0 2px 8px rgba(0,0,0,.4)}
.copiar{padding:7px 13px;font-size:12.5px;border-radius:9px;margin-top:9px}
/* --- aviso / salvar --- */
.aviso{display:flex;gap:13px;align-items:flex-start;background:linear-gradient(180deg,var(--painel2),var(--painel));
border:1px solid var(--borda-suave);border-radius:var(--raio);
box-shadow:var(--sombra-leve);padding:20px 22px;margin-top:24px;color:var(--texto2);
word-break:break-word}
.aviso .ic{color:var(--ambar);margin-top:2px}
.salvar-caixa{display:flex;align-items:center;gap:18px;flex-wrap:wrap;margin-top:24px;
background:linear-gradient(150deg,#2a2417,var(--painel) 65%);
border:1px solid #57451a;border-radius:var(--raio);box-shadow:var(--sombra-leve);padding:22px 24px}
.salvar-caixa p{margin:0;flex:1;min-width:230px;color:var(--texto2);line-height:1.6}
.salvar-caixa b{color:var(--texto)}
a{color:var(--info)}
/* --- carregando / rodapé --- */
#carregando{display:none;margin-top:24px;color:var(--ambar);font-weight:700;
align-items:center;gap:12px}
.girando{width:20px;height:20px;border-radius:50%;flex:none;
border:3px solid rgba(245,185,66,.25);border-top-color:var(--ambar);
animation:girar .8s linear infinite}
@keyframes girar{to{transform:rotate(360deg)}}
footer{color:var(--muted);font-size:13px;line-height:1.7;text-align:center}
footer .ic{width:15px;height:15px;color:var(--ambar)}
/* --- colar um log --- */
.caixa h2{margin:0 0 6px;font-size:21px;display:flex;align-items:center;gap:11px}
.caixa h2 .ic{color:var(--ambar)}
.caixa .dica{color:var(--muted);margin:0 0 16px;line-height:1.6}
textarea{width:100%;min-height:168px;resize:vertical;background:#101216;
border:1px solid var(--borda);border-radius:13px;color:#d8e6c3;
font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:13px;
line-height:1.55;padding:14px 15px;outline:none;transition:border-color .18s,box-shadow .18s}
textarea:focus{border-color:var(--ambar);box-shadow:0 0 0 3px rgba(245,185,66,.22)}
textarea::placeholder{color:#6d737e}
.exemplos{display:flex;flex-wrap:wrap;gap:9px;margin:14px 0}
.exemplos button{padding:9px 15px;font-size:13.5px;border-radius:999px}
.log-acoes{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.log-acoes .limite{color:var(--muted);font-size:12.5px}
.achado{margin-top:16px}
.achado .prova{display:block;background:#101216;border:1px solid var(--borda-suave);
border-left:3px solid var(--ambar);border-radius:10px;padding:11px 14px;margin-top:12px;
font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px;
color:#e8d9ae;overflow-x:auto;white-space:pre-wrap;word-break:break-word}
.achado .rotulo{color:var(--muted);font-size:11.5px;font-weight:800;
letter-spacing:1.6px;text-transform:uppercase;margin-top:16px}
.achado ol{margin:8px 0 0;padding-left:20px;color:var(--texto2);line-height:1.65}
.contagem{color:var(--muted);font-size:12.5px;font-weight:700;white-space:nowrap}
/* --- gráfico de histórico --- */
.grafico{margin-top:16px;background:rgba(0,0,0,.22);border:1px solid var(--borda-suave);
border-radius:14px;padding:14px 10px 6px}
.grafico svg{width:100%;height:auto;display:block}
.grafico .legenda{color:var(--muted);font-size:12.5px;text-align:center;padding:4px 8px 10px}
@media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}
html{scroll-behavior:auto}}
@media(max-width:560px){main{padding:30px 14px 48px}.marca h1{font-size:30px}
.sino{width:48px;height:48px;border-radius:14px}.hero{padding:22px;gap:18px}
.anel{width:112px;height:112px}.anel b{width:88px;height:88px;font-size:32px}
button{width:100%;justify-content:center}.copiar{width:auto}
.passos{padding:20px}.passos li{padding-left:46px}}
"""

JS = """
document.querySelector('form.busca').addEventListener('submit',function(){
 var b=this.querySelector('button');b.disabled=true;
 b.innerHTML='Diagnosticando…';
 document.getElementById('carregando').style.display='flex';});
var EXEMPLOS_LOG = __EXEMPLOS__;
function exemploLog(nome){
 var t=document.getElementById('log-texto');
 t.value=EXEMPLOS_LOG[nome];t.focus();
 t.scrollIntoView({behavior:'smooth',block:'center'});}
document.querySelector('form.log').addEventListener('submit',function(){
 var b=this.querySelector('button[type=submit]');b.disabled=true;
 b.innerHTML='Lendo o log…';});
function copiar(btn){var c=btn.previousElementSibling.innerText;
 navigator.clipboard.writeText(c).then(function(){btn.textContent='Copiado ✓';});}
"""


def pagina(corpo):
    chips = "".join(
        f"<span class='chip'>{icone(_ICONE_AREA[n])}{rotulo}</span>"
        for n, rotulo in [("dns", "DNS"), ("tls", "Certificado TLS"),
                          ("http", "Velocidade"), ("email", "E-mail SPF/DMARC"),
                          ("seguranca", "Segurança")])
    return ("<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<meta name='description' content='Plantão: diagnóstico de domínio "
            "em português simples, com nota, gravidade e próximos passos.'>"
            "<title>Plantão — sysadmin de bolso</title><style>" + CSS + "</style></head><body><main>"
            "<header><div class='marca'>"
            f"<div class='sino'>{icone('sino', 'ic ic-grande')}</div>"
            "<div><h1>Plantão</h1><div class='sub'>Sysadmin de bolso</div></div></div>"
            "<p class='tag'>Informe um domínio e receba o <b>diagnóstico completo em "
            "português simples</b> — DNS, certificado, velocidade, e-mail e segurança — "
            "com nota, gravidade e os próximos passos prontos para copiar.</p></header>"
            "<section class='caixa' aria-label='Diagnosticar domínio'>"
            "<form class='busca' method='post' action='/diagnosticar'>"
            f"<label class='campo'>{icone('globo')}"
            "<input name='dominio' placeholder='exemplo.com.br' required autofocus "
            "autocomplete='off' spellcheck='false' aria-label='Domínio para diagnosticar'></label>"
            f"<button>{icone('busca')}Diagnosticar</button></form>"
            f"<div class='areas-faixa' aria-label='Áreas verificadas'>{chips}</div>"
            "</section>"
            "<div id='carregando' role='status'><span class='girando'></span>"
            "Rodando as checagens reais no Sprite… DNS, TLS, HTTP, e-mail.</div>"
            + corpo +
            separador("Ou cole um log", "arquivo") +
            "<section class='caixa' aria-label='Diagnosticar um log'>"
            f"<h2>{icone('arquivo')}Colar um log e diagnosticar</h2>"
            "<p class='dica'>Cole o trecho do erro — Apache, Nginx, PHP, Exim, "
            "Dovecot, cPanel, MySQL, ModSecurity. O Plantão lê com regras de "
            "hospedagem de verdade e explica em português simples: o que é, "
            "a causa provável e a correção pronta para copiar. "
            "Nada do log é executado.</p>"
            "<div class='exemplos' aria-label='Exemplos de log'>"
            + "".join(
                f"<button type='button' class='sec' onclick=\"exemploLog('{nome}')\">"
                f"{icone('terminal', 'ic ic-mini')}{html.escape(rotulo)}</button>"
                for nome, (rotulo, _txt) in logdiag.EXEMPLOS.items())
            + "</div>"
            "<form class='log' method='post' action='/log'>"
            "<label class='sr' for='log-texto' hidden>Trecho do log</label>"
            "<textarea id='log-texto' name='log' required spellcheck='false' "
            "placeholder='Cole aqui as linhas do log… ex.: [error] AH01630: "
            "client denied by server configuration' "
            "aria-label='Trecho do log para diagnosticar'></textarea>"
            "<div class='log-acoes' style='margin-top:14px'>"
            f"<button type='submit'>{icone('busca')}Diagnosticar o log</button>"
            "<span class='limite'>Até 64 KB por vez · regras de sysadmin, "
            "sem IA externa</span></div></form></section>" +
            separador("Plantão · Hack-mas Fly.io", "brilho") +
            f"<footer>{icone('ramo')} Roda num Sprite da Fly.io e salva relatórios pelo "
            "conector GitHub, sem token no Sprite.<br>Checagens reais, só domínio "
            "público; IP privado é recusado.</footer>"
            "<script>" + JS.replace(
                "__EXEMPLOS__",
                json.dumps({n: t for n, (_r, t) in logdiag.EXEMPLOS.items()}))
            + "</script></main></body></html>")


def cor_nota(nota):
    return "#5fd68f" if nota >= 85 else "#f5b942" if nota >= 60 else "#ff7b72"


def grafico_html(pontos, nota_atual):
    """SVG da nota ao longo dos diagnósticos salvos + o de agora."""
    serie = list(pontos) + [{"data": "agora", "nota": nota_atual, "gravidade": ""}]
    if len(serie) < 2:
        return ("<div class='grafico'><p class='legenda'>Este é o primeiro "
                "diagnóstico guardado na memória. Salve o relatório abaixo e "
                "o próximo plantão desenha aqui a evolução da nota.</p></div>")
    larg, alt, mx, my = 860, 240, 46, 22
    area_w, area_h = larg - mx - 18, alt - my - 34

    def xy(i, nota):
        x = mx + area_w * (i / (len(serie) - 1))
        y = my + area_h * (1 - nota / 100)
        return x, y

    partes = [f"<svg viewBox='0 0 {larg} {alt}' role='img' "
              f"aria-label='Gráfico da nota em {len(serie)} diagnósticos'>"]
    for g in (0, 25, 50, 75, 100):
        _x, y = xy(0, g)
        partes.append(
            f"<line x1='{mx}' y1='{y:.1f}' x2='{mx + area_w}' y2='{y:.1f}' "
            f"stroke='#333845' stroke-width='1' stroke-dasharray='3 5'/>"
            f"<text x='{mx - 8}' y='{y + 4:.1f}' fill='#9aa0ab' font-size='12' "
            f"text-anchor='end'>{g}</text>")
    coords = [xy(i, p["nota"]) for i, p in enumerate(serie)]
    # tendência simples (regressão linear) tracejada
    n = len(serie)
    sx = sum(range(n)); sy = sum(p["nota"] for p in serie)
    sxx = sum(i * i for i in range(n))
    sxy = sum(i * p["nota"] for i, p in enumerate(serie))
    denom = n * sxx - sx * sx
    if denom:
        inclin = (n * sxy - sx * sy) / denom
        base = (sy - inclin * sx) / n
        x1, y1 = xy(0, max(0, min(100, base)))
        x2, y2 = xy(n - 1, max(0, min(100, base + inclin * (n - 1))))
        partes.append(
            f"<line x1='{x1:.1f}' y1='{y1:.1f}' x2='{x2:.1f}' y2='{y2:.1f}' "
            "stroke='#8ec5ff' stroke-width='1.6' stroke-dasharray='6 5' opacity='.75'/>")
    linha = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    partes.append(
        f"<polygon points='{mx},{my + area_h} {linha} {mx + area_w},{my + area_h}' "
        "fill='rgba(245,185,66,.13)'/>"
        f"<polyline points='{linha}' fill='none' stroke='#f5b942' "
        "stroke-width='3' stroke-linejoin='round' stroke-linecap='round'/>")
    for (x, y), p in zip(coords, serie):
        rotulo = p["data"][8:10] + "/" + p["data"][5:7] if len(p["data"]) == 10 else p["data"]
        partes.append(
            f"<circle cx='{x:.1f}' cy='{y:.1f}' r='6' fill='#17191d' "
            f"stroke='{cor_nota(p['nota'])}' stroke-width='3'>"
            f"<title>{html.escape(p['data'])}: nota {p['nota']}/100</title></circle>"
            f"<text x='{x:.1f}' y='{y - 13:.1f}' fill='#f2f3f5' font-size='14' "
            f"font-weight='700' text-anchor='middle'>{p['nota']}</text>"
            f"<text x='{x:.1f}' y='{alt - 8}' fill='#9aa0ab' font-size='12' "
            f"text-anchor='middle'>{html.escape(rotulo)}</text>")
    partes.append("</svg>")
    return ("<div class='grafico'>" + "".join(partes) +
            "<p class='legenda'>Nota nos diagnósticos salvos no GitHub "
            "(tracejado azul: tendência). O último ponto é este diagnóstico.</p></div>")


def log_resultado_html(r, texto, salvo_url=None, erro_salvar=None):
    partes = [
        separador("Resultado do log", "arquivo"),
        "<section class='hero' aria-label='Resumo do diagnóstico de log'>"
        f"<div class='anel' role='img' aria-label='{len(r['achados'])} problemas' "
        f"style='background:conic-gradient({cor_nota(100 if r['pior'] == 'OK' else 55 if r['pior'] == 'MEDIA' else 25 if r['pior'] == 'ALTA' else 80)} "
        "360deg,#343842 0)'>"
        f"<b>{len(r['achados'])}<small>problemas</small></b></div>"
        "<div class='hero-info'><h2>Diagnóstico do log</h2>"
        f"{selo(r['pior'])}"
        f"<p class='criterio'>{r['linhas']} linhas analisadas"
        + (" (trecho cortado em 64 KB)" if r["cortado"] else "")
        + f" · {html.escape(r['quando'])} · regras de hospedagem, sem IA externa. "
          "Cada achado mostra a linha que o provou.</p>"
        f"<p style='color:var(--texto2);line-height:1.65;margin:12px 0 0'>"
        f"{html.escape(r['veredito'])}</p></div></section>",
    ]
    if r["achados"]:
        partes.append(separador("Achados, do mais grave ao mais leve", "passos"))
        for a in r["achados"]:
            correcao = "".join(f"<li>{html.escape(p)}</li>" for p in a["correcao"])
            partes.append(
                "<article class='card achado'><div class='card-topo'>"
                f"<div class='icone-caixa'>{icone('chave', 'ic ic-grande')}</div>"
                f"<h3>{html.escape(a['titulo'])}</h3>{selo(a['gravidade'])}"
                f"<span class='contagem'>{html.escape(a['servico'])} · "
                f"{a['ocorrencias']}x</span></div>"
                f"<p>{html.escape(a['oque'])}</p>"
                f"<div class='rotulo'>Causa provável</div>"
                f"<p style='margin-top:4px'>{html.escape(a['causa'])}</p>"
                f"<div class='rotulo'>Correção, passo a passo</div>"
                f"<ol>{correcao}</ol>"
                f"<code>{html.escape(a['comando'])}</code>"
                f"<button type='button' class='sec copiar' onclick='copiar(this)' "
                f"aria-label='Copiar comando'>{icone('copiar', 'ic ic-mini')}Copiar</button>"
                f"<div class='rotulo'>Linha que provou</div>"
                f"<span class='prova'>{html.escape(a['prova'])}</span></article>")
    if salvo_url:
        partes.append(f"<div class='aviso'>{icone('ok')}<span>Relatório de log salvo "
                      f"via conector GitHub: <a href='{html.escape(salvo_url)}'>"
                      f"{html.escape(salvo_url)}</a></span></div>")
    elif erro_salvar:
        partes.append(f"<div class='aviso'>{icone('alerta')}<span>Não consegui salvar "
                      f"o relatório de log: {html.escape(erro_salvar)}</span></div>")
    else:
        partes.append(
            "<section class='salvar-caixa' aria-label='Salvar relatório de log'>"
            "<p><b>Guardar este diagnóstico de log?</b><br>O relatório vai para o "
            "GitHub pelo conector do Sprite, no repo privado de relatórios — "
            "sem token aqui dentro.</p>"
            "<form method='post' action='/salvar-log'>"
            f"<textarea name='log' hidden>{html.escape(texto)}</textarea>"
            f"<button class='sec'>{icone('salvar')}Salvar relatório no GitHub</button>"
            "</form></section>")
    return "".join(partes)


def resultado_html(d, historico, salvo_url=None, erro_salvar=None, pontos=None):
    cor = cor_nota(d["nota"])
    partes = [
        separador("Resultado do plantão", "medidor"),
        "<section class='hero' aria-label='Nota e gravidade'>"
        f"<div class='anel' role='img' aria-label='Nota {d['nota']} de 100' "
        f"style='background:conic-gradient({cor} {d['nota'] * 3.6}deg,#343842 0)'>"
        f"<b>{d['nota']}<small>/ 100</small></b></div>"
        f"<div class='hero-info'><h2>{html.escape(d['host'])}</h2>"
        f"<span class='selo {d['gravidade']}'>"
        f"{icone(_ICONE_ESTADO[d['gravidade']], 'ic ic-mini')}"
        f"Gravidade maior: {d['gravidade']}</span>"
        f"<p class='criterio'>{html.escape(plantao.CRITERIO_NOTA)}</p></div></section>"
    ]
    itens = "".join(f"<li>{html.escape(h)}</li>" for h in historico)
    partes.append(
        separador("Memória do plantão", "historico") +
        f"<section class='hist'><h3>{icone('grafico')}Evolução da nota</h3>"
        + (f"<ul>{itens}</ul>" if itens else "")
        + grafico_html(pontos or [], d["nota"]) + "</section>")
    cards = []
    for a in d["areas"]:
        achados = "".join(
            f"<li>{selo(g)}<span>{html.escape(t)}</span></li>"
            for g, t in a["achados"])
        detalhes = "".join(f"<li>{html.escape(x)}</li>" for x in a["detalhes"])
        cards.append(
            f"<article class='card'><div class='card-topo'>"
            f"<div class='icone-caixa'>{icone(_ICONE_AREA.get(a['nome'], 'info'), 'ic ic-grande')}</div>"
            f"<h3>{html.escape(a['titulo'])}</h3>{selo(a['estado'])}</div>"
            f"<p>{html.escape(a['resumo'])}</p>"
            + (f"<ul class='achados'>{achados}</ul>" if achados else "")
            + f"<details><summary>{icone('seta', 'ic ic-mini')}Detalhe técnico</summary>"
              f"<ul>{detalhes}</ul></details></article>")
    partes.append(separador("Áreas verificadas", "camadas") +
                  "<section class='grade'>" + "".join(cards) + "</section>")
    partes.append(separador("Próximos passos", "passos"))
    if d["passos"]:
        lis = []
        for p in d["passos"]:
            item = f"<li>{html.escape(p['texto'])}"
            if p["comando"]:
                item += (f"<code>{html.escape(p['comando'])}</code>"
                         f"<button type='button' class='sec copiar' onclick='copiar(this)' "
                         f"aria-label='Copiar comando'>{icone('copiar', 'ic ic-mini')}Copiar</button>")
            lis.append(item + "</li>")
        partes.append(f"<section class='passos'><h3>{icone('terminal')}"
                      "Nesta ordem, sem pressa</h3><ol>"
                      + "".join(lis) + "</ol></section>")
    else:
        partes.append(f"<section class='passos'><h3>{icone('ok')}Nada quebrado</h3>"
                      "<p>As checagens passaram. O plantão pode dormir.</p></section>")
    if salvo_url:
        partes.append(f"<div class='aviso'>{icone('ok')}<span>Relatório salvo via "
                      f"conector GitHub: <a href='{html.escape(salvo_url)}'>"
                      f"{html.escape(salvo_url)}</a></span></div>")
    elif erro_salvar:
        partes.append(f"<div class='aviso'>{icone('alerta')}<span>Não consegui salvar "
                      f"o relatório: {html.escape(erro_salvar)}</span></div>")
    else:
        partes.append(
            "<section class='salvar-caixa' aria-label='Salvar relatório'>"
            f"<p><b>Guardar este diagnóstico?</b><br>O relatório vai para o GitHub pelo "
            "conector do Sprite — sem token aqui dentro — e o próximo plantão compara "
            "com este.</p>"
            "<form method='post' action='/salvar'>"
            f"<input type='hidden' name='dominio' value='{html.escape(d['host'])}'>"
            f"<button class='sec'>{icone('salvar')}Salvar relatório no GitHub</button>"
            "</form></section>")
    return "".join(partes)


class Handler(BaseHTTPRequestHandler):
    def responder(self, corpo, status=200):
        dados = pagina(corpo).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        self.responder("")

    def do_POST(self):
        tamanho = int(self.headers.get("Content-Length", 0))
        if tamanho > 160 * 1024:
            return self.responder(
                f"<div class='aviso'>{icone('alerta')}<span>Trecho grande demais. "
                "Cole no máximo 64 KB do log, em volta do horário do problema."
                "</span></div>", 413)
        form = parse_qs(self.rfile.read(tamanho).decode("utf-8", "replace"))
        if not pode(self.client_address[0]):
            return self.responder(
                f"<div class='aviso'>{icone('historico')}<span>Calma: um diagnóstico "
                "a cada poucos segundos, para o plantão não queimar o crédito.</span></div>", 429)
        if self.path in ("/log", "/salvar-log"):
            texto = form.get("log", [""])[0]
            if not texto.strip():
                return self.responder(
                    f"<div class='aviso'>{icone('alerta')}<span>Cole um trecho "
                    "do log ou use um dos exemplos.</span></div>", 400)
            r = logdiag.analisar(texto)
            if self.path == "/salvar-log":
                try:
                    url = salvar_relatorio.salvar_log_markdown(logdiag.markdown(r))
                    return self.responder(log_resultado_html(r, texto, salvo_url=url))
                except Exception as e:
                    return self.responder(log_resultado_html(r, texto, erro_salvar=str(e)))
            return self.responder(log_resultado_html(r, texto))
        host = (form.get("dominio", [""])[0].strip().lower()
                .removeprefix("https://").removeprefix("http://").split("/")[0])
        if not DOMINIO.match(host):
            return self.responder(
                f"<div class='aviso'>{icone('alerta')}<span>Domínio inválido. "
                "Exemplo: exemplo.com.br</span></div>", 400)
        d = plantao.diagnosticar(host)
        historico = salvar_relatorio.historico(host, d["nota"], d["gravidade"])
        pontos = salvar_relatorio.historico_dados(host)
        if self.path == "/salvar":
            try:
                url = salvar_relatorio.salvar_markdown(
                    host, plantao.markdown(d, historico))
                return self.responder(resultado_html(
                    d, historico, salvo_url=url, pontos=pontos))
            except Exception as e:
                return self.responder(resultado_html(
                    d, historico, erro_salvar=str(e), pontos=pontos))
        self.responder(resultado_html(d, historico, pontos=pontos))

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
