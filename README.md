# Plantão — sysadmin de bolso · pocket sysadmin

**Live demo:** https://plantao-cammh.sprites.app
Built for [Fly.io Hack-mas 2026](https://fly.io/hackmas/) — a personal
agent running on a [Sprite](https://fly.io/docs/sprites/) and using a
Sprites **GitHub connector** (the key never enters the Sprite).

![Plantão home](docs/home.png)

## English

### The problem

When a small site or mailbox breaks, the owner gets a cryptic error —
a 403, a bounced email, an expired certificate — and no idea what it
means or what to do next. Hiring a sysadmin for every scare is not an
option, and generic checkers answer in jargon.

### What Plantão does

Plantão is a pocket sysadmin with ten years of web-hosting scar tissue
baked in. Two ways in, one screen:

1. **Diagnose a domain.** Real checks, no mocks: DNS (A/AAAA/MX/TXT/
   NS/CNAME, IPv6), SPF and DMARC, TLS issuer/expiry/days left,
   HTTP→HTTPS redirect chain step by step, response time, visible
   server technology and the five security headers. You get a
   **0–100 score** with the scoring rule printed on screen, severity
   per area (DNS, TLS, HTTP, Email, Security), a plain-language
   explanation and **ordered next steps with copy-ready commands and
   config snippets**.
2. **Paste a log.** Apache/Nginx, PHP, Exim, Dovecot, cPanel, MySQL,
   ModSecurity, disk/quota and certificate errors: 30 deterministic
   hosting rules explain what happened, the likely cause and the fix,
   quoting the exact log line that proves each finding. Nothing from
   the log is ever executed.

Reports are saved through the **Sprites GitHub connector** into a
private repository, so Plantão has memory: the next diagnosis of the
same domain compares score and severity with the previous ones and
draws a **history chart with trend line**.

![Domain diagnosis, score 100/100](docs/diagnostico.png)

![Log diagnosis](docs/log.png)

### Architecture

- **Python standard library only.** No dependencies, no build step,
  no external AI calls. `app.py` serves the single screen on port
  8080; `plantao.py` is the checking engine; `logdiag.py` is the log
  rule engine; `salvar_relatorio.py` talks to GitHub through the
  Sprites connector gateway (`sprite.internal`) — **no token ever
  lives inside the Sprite**.
- Runs as a persistent service on a Fly.io Sprite; wakes on request,
  sleeps when idle. Built and run inside Fly's free welcome credit
  with a hard US$ 1/month spend limit and no card on file.
- Safety rails: private/loopback IPs are refused (including after
  redirects), per-IP and global rate limits, log input capped at
  64 KB and HTML-escaped.

### Run it yourself

```bash
python3 app.py            # web UI on :8080
python3 plantao.py example.com   # CLI diagnosis
```

Saving reports needs a Sprites GitHub connector authorized for the
Sprite name prefix; without it, diagnosis and log analysis still work
and saving simply reports that the connector is unavailable.

### Honest limits

The score is a declared heuristic, not a full audit. Snippets are
starting points — CSP/SPF must be adapted to the real site/provider.
Log rules cover 30 known hosting patterns; an unknown log gets an
honest "no known pattern" instead of a guess.

---

## Português

### O problema

Quando o site ou o e-mail de uma empresa pequena quebra, o dono recebe
um erro críptico — um 403, um e-mail devolvido, um certificado vencido
— sem saber o que significa nem o que fazer. Contratar um sysadmin a
cada susto não é opção, e os checadores genéricos respondem em
tecniquês.

### O que o Plantão faz

O Plantão é um sysadmin de bolso com dez anos de cicatriz de
hospedagem web embutidos. Duas entradas, uma tela só:

1. **Diagnosticar um domínio.** Checagens reais, sem simulação: DNS
   (A/AAAA/MX/TXT/NS/CNAME, IPv6), SPF e DMARC, TLS com emissor,
   validade e dias restantes, cadeia de redirecionamento HTTP→HTTPS
   passo a passo, tempo de resposta, tecnologia visível e os cinco
   cabeçalhos de segurança. O resultado traz **nota 0–100** com o
   critério impresso na tela, gravidade por área (DNS, TLS, HTTP,
   E-mail, Segurança), explicação em português simples e **próximos
   passos ordenados com comandos e configurações prontos para
   copiar**.
2. **Colar um log.** Apache/Nginx, PHP, Exim, Dovecot, cPanel, MySQL,
   ModSecurity, disco/quota e certificado: 30 regras determinísticas
   de hospedagem explicam o que aconteceu, a causa provável e a
   correção, citando a linha exata do log que prova cada achado. Nada
   do log é executado.

Os relatórios são salvos pelo **conector GitHub dos Sprites** num
repositório privado, então o Plantão tem memória: o próximo
diagnóstico do mesmo domínio compara nota e gravidade com os
anteriores e desenha um **gráfico de histórico com tendência**.

### Arquitetura

- **Só biblioteca padrão do Python.** Sem dependências, sem build,
  sem IA externa. `app.py` serve a tela única na porta 8080;
  `plantao.py` é o motor de checagem; `logdiag.py` é o motor de
  regras de log; `salvar_relatorio.py` fala com o GitHub pelo gateway
  do conector (`sprite.internal`) — **nenhum token vive dentro do
  Sprite**.
- Roda como serviço persistente num Sprite da Fly.io; acorda na
  requisição e dorme ocioso. Construído e operado dentro do crédito
  gratuito de boas-vindas, com teto duro de US$ 1/mês e sem cartão.
- Proteções: IP privado/loopback recusado (inclusive após redirect),
  rate limit por IP e global, log limitado a 64 KB e com HTML
  escapado.

### Rodar local

```bash
python3 app.py                   # tela web na :8080
python3 plantao.py exemplo.com.br  # diagnóstico no terminal
```

Salvar relatórios exige um conector GitHub dos Sprites autorizado
para o prefixo do nome do Sprite; sem ele, diagnóstico e log
funcionam e o salvar apenas avisa que o conector está indisponível.

### Limites honestos

A nota é heurística declarada, não auditoria completa. Os trechos de
configuração são ponto de partida — CSP/SPF precisam de ajuste ao
site/provedor reais. As regras de log cobrem 30 padrões conhecidos de
hospedagem; log desconhecido recebe um honesto "nenhum padrão
conhecido" em vez de chute.

## License

MIT — see [LICENSE](LICENSE). By [Percio Castelo](https://perciocastelo.com.br)
([@sr00t3d](https://github.com/sr00t3d)).
