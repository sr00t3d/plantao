#!/usr/bin/env python3
"""Diagnóstico de log do Plantão — regras de hospedagem, sem IA externa.

Análise determinística por padrões reais de Apache/Nginx, PHP, Exim,
Dovecot, cPanel/WHM, MySQL, ModSecurity, disco/quota e certificado.
Heurística de sysadmin declarada: cada achado mostra a linha que o
provou. Nada do log é executado; o texto é só lido.
"""
import re
from datetime import datetime, timezone

LIMITE_BYTES = 64 * 1024
ORDEM = {"ALTA": 0, "MEDIA": 1, "BAIXA": 2, "OK": 3}

# Cada regra: serviço, padrão, gravidade, título, o que é (português
# simples), causa provável, correção passo a passo, comando p/ copiar.
REGRAS = [
    # --- disco / quota (derruba tudo, vem primeiro) ---
    dict(servico="Disco", gravidade="ALTA",
         padrao=r"No space left on device",
         titulo="Disco cheio no servidor",
         oque="O servidor ficou sem espaço em disco. Site, e-mail e banco "
              "param de gravar e começam a falhar de formas estranhas.",
         causa="Logs, backups, e-mails acumulados ou um site que cresceu "
               "além da conta.",
         correcao=["Veja onde o espaço foi: rode o comando ao lado.",
                   "Apague logs antigos e backups velhos (nunca o mais recente).",
                   "No cPanel, confira o uso por conta em 'Disk Usage'.",
                   "Se for VPS, aumente o disco ou limpe /var/log e /tmp."],
         comando="df -h && du -sh /var/log/* /home/* 2>/dev/null | sort -h | tail -20"),
    dict(servico="Disco", gravidade="ALTA",
         padrao=r"Disk quota exceeded|quota exceeded|over quota|mailbox is full|Mailbox quota",
         titulo="Quota estourada (conta ou caixa de e-mail)",
         oque="A conta de hospedagem ou a caixa de e-mail atingiu o limite "
              "de espaço do plano. E-mail novo é recusado e o site pode "
              "não conseguir gravar arquivos.",
         causa="Caixa de e-mail sem limpeza, backup dentro da própria conta "
               "ou plano pequeno para o uso.",
         correcao=["No cPanel: 'Email Accounts' mostra o uso de cada caixa.",
                   "Apague e-mails antigos com anexo grande e esvazie a lixeira.",
                   "Mova backups para fora da conta.",
                   "Se o uso é legítimo, aumente a quota/plano no WHM."],
         comando="du -sh ~/mail/* ~/public_html 2>/dev/null | sort -h"),
    # --- certificado ---
    dict(servico="Certificado", gravidade="ALTA",
         padrao=r"certificate has expired|SSL certificate expired|certificado expirado|AH01909.*expir|verify error:num=10",
         titulo="Certificado SSL expirado",
         oque="O certificado HTTPS venceu. O navegador mostra aviso de "
              "segurança e muita gente desiste de entrar no site.",
         causa="Renovação automática (AutoSSL/Let's Encrypt) falhou ou o "
               "certificado pago não foi renovado.",
         correcao=["No cPanel: SSL/TLS Status → rode o AutoSSL no domínio.",
                   "Confira se o DNS do domínio aponta para este servidor.",
                   "Se usa Cloudflare, confira o modo SSL (Full/Strict)."],
         comando="echo | openssl s_client -connect DOMINIO:443 -servername DOMINIO 2>/dev/null | openssl x509 -noout -dates"),
    dict(servico="Certificado", gravidade="MEDIA",
         padrao=r"SSL handshake failure|sslv3 alert|tlsv1 alert|handshake_failure|AH02261|AutoSSL.*(fail|error)",
         titulo="Falha de handshake SSL/TLS ou do AutoSSL",
         oque="Cliente e servidor não conseguiram fechar a conexão segura, "
              "ou a emissão/renovação automática do certificado falhou.",
         causa="Certificado para outro domínio, SNI errado, validação do "
               "AutoSSL barrada por DNS ou .htaccess.",
         correcao=["Confira se o certificado cobre exatamente este domínio.",
                   "Teste a validação: o domínio precisa resolver para o servidor.",
                   "Veja o log do AutoSSL no WHM para o motivo exato."],
         comando="curl -vk https://DOMINIO 2>&1 | head -30"),
    # --- Apache / Nginx ---
    dict(servico="Apache", gravidade="MEDIA",
         padrao=r"AH01630|client denied by server configuration",
         titulo="Apache bloqueou o acesso (client denied)",
         oque="O Apache negou a visita por regra de configuração — é o "
              "famoso erro 403. Não é o site quebrado: é uma regra barrando.",
         causa=".htaccess com 'Deny'/'Require', permissão de pasta, ou regra "
               "de segurança do servidor.",
         correcao=["Confira o .htaccess da pasta citada na linha do log.",
                   "Permissões certas: pastas 755, arquivos 644.",
                   "Se foi IP bloqueado, libere no CSF/Imunify."],
         comando="grep -RInE 'Deny|Require|Allow' ~/public_html/.htaccess"),
    dict(servico="Apache", gravidade="MEDIA",
         padrao=r"AH01276|Directory index forbidden",
         titulo="Pasta sem página inicial (Directory index forbidden)",
         oque="Alguém acessou uma pasta sem index.php/index.html e o "
              "servidor, por segurança, não lista os arquivos: erro 403.",
         causa="Falta o arquivo inicial na pasta, ou o site foi enviado "
               "para a pasta errada.",
         correcao=["Confirme se o index está na pasta certa (public_html).",
                   "Se o site é WordPress, o index.php precisa existir na raiz."],
         comando="ls -la ~/public_html/index.*"),
    dict(servico="Apache", gravidade="ALTA",
         padrao=r"AH00161|MaxRequestWorkers|server reached.*MaxClients",
         titulo="Apache lotado (MaxRequestWorkers)",
         oque="O servidor atingiu o limite de visitas simultâneas e passou "
              "a recusar/enfileirar gente. O site fica lento ou fora do ar "
              "justamente no pico.",
         causa="Pico de tráfego, ataque, ou PHP lento segurando os workers.",
         correcao=["Veja o que está segurando: mod_status ou 'top'.",
                   "Ative cache (LiteSpeed Cache/Redis) para aliviar o PHP.",
                   "Se o plano permite, suba MaxRequestWorkers com cuidado de RAM."],
         comando="ps aux | grep -E 'httpd|apache|php' | wc -l"),
    dict(servico="Nginx", gravidade="ALTA",
         padrao=r"upstream timed out|upstream prematurely closed|no live upstreams|connect\(\) failed.*upstream",
         titulo="Nginx não conseguiu falar com o PHP/app (upstream)",
         oque="O Nginx recebeu a visita, mas o PHP-FPM (ou o app atrás dele) "
              "não respondeu a tempo: erro 502/504 para o visitante.",
         causa="PHP-FPM parado, pool lotado, ou script muito lento.",
         correcao=["Confira se o PHP-FPM está rodando e reinicie se preciso.",
                   "Aumente pm.max_children se houver RAM sobrando.",
                   "Ache o script lento no log do PHP-FPM (slow log)."],
         comando="systemctl status php-fpm; tail -50 /var/log/php-fpm/error.log"),
    dict(servico="Apache/Nginx", gravidade="MEDIA",
         padrao=r"Premature end of script headers|End of script output before headers",
         titulo="Script morreu antes de responder (erro 500)",
         oque="O script (geralmente PHP/CGI) quebrou antes de entregar a "
              "página. O visitante vê erro 500.",
         causa="Erro fatal no código, permissão de execução ou limite de "
               "memória/tempo — o detalhe costuma estar nas linhas vizinhas.",
         correcao=["Procure 'PHP Fatal error' nas linhas perto desta.",
                   "Confira permissão de execução (755 em CGI).",
                   "Ative o log de erros do PHP para ver a causa real."],
         comando="tail -100 ~/logs/error_log 2>/dev/null || tail -100 /usr/local/apache/logs/error_log"),
    dict(servico="Apache/Nginx", gravidade="BAIXA",
         padrao=r"File does not exist|No such file or directory.*(GET|POST|favicon)",
         titulo="Arquivo pedido não existe (404)",
         oque="Pedidos a arquivos que não estão no servidor. Um ou outro é "
              "normal (favicon, robôs); muitos do mesmo arquivo indicam "
              "link quebrado ou varredura de invasor.",
         causa="Link antigo, imagem apagada ou robô testando caminhos.",
         correcao=["Se o arquivo deveria existir, restaure/envie de novo.",
                   "Se é robô varrendo wp-admin etc., o WAF cuida; só observe."],
         comando="awk '{print $7}' ~/logs/access_log | sort | uniq -c | sort -rn | head"),
    dict(servico="Apache/Nginx", gravidade="MEDIA",
         padrao=r"Permission denied.*(AH|open|access)|\(13\)Permission denied",
         titulo="Permissão negada ao ler arquivo/pasta",
         oque="O servidor web tentou ler algo e o sistema negou. Resultado: "
              "403/500 para o visitante.",
         causa="Permissão ou dono (owner) errado após upload/migração.",
         correcao=["Pastas 755, arquivos 644, dono = usuário da conta.",
                   "No cPanel, o File Manager mostra e corrige permissões."],
         comando="find ~/public_html -type d ! -perm 755 | head; find ~/public_html -type f ! -perm 644 | head"),
    # --- PHP ---
    dict(servico="PHP", gravidade="ALTA",
         padrao=r"Allowed memory size of \d+ bytes exhausted",
         titulo="PHP estourou a memória (memory exhausted)",
         oque="O script pediu mais memória do que o limite do PHP permite e "
              "foi morto no meio: página branca ou erro 500.",
         causa="Plugin/tema pesado, importação grande ou memory_limit baixo.",
         correcao=["Suba o memory_limit (ex.: 512M) no MultiPHP INI Editor.",
                   "Se continuar, o culpado é código: desative plugins um a um.",
                   "Importações grandes: faça em lotes menores."],
         comando="grep -i memory_limit ~/public_html/.user.ini ~/public_html/php.ini 2>/dev/null"),
    dict(servico="PHP", gravidade="MEDIA",
         padrao=r"Maximum execution time of \d+ seconds exceeded",
         titulo="PHP estourou o tempo máximo de execução",
         oque="O script demorou mais que o limite (geralmente 30s) e foi "
              "interrompido. Comum em importação, backup e relatório.",
         causa="Tarefa pesada demais para uma requisição web, ou servidor lento.",
         correcao=["Suba max_execution_time (ex.: 300) só para a tarefa.",
                   "Prefira rodar tarefas longas por cron/CLI, não pelo navegador."],
         comando="php -i | grep -E 'max_execution_time|memory_limit'"),
    dict(servico="PHP", gravidade="ALTA",
         padrao=r"PHP Fatal error|Fatal error:",
         titulo="Erro fatal do PHP",
         oque="O código quebrou de um jeito que o PHP não consegue continuar. "
              "A página morre ali — geralmente tela branca ou 500.",
         causa="Plugin/tema incompatível com a versão do PHP, arquivo "
               "corrompido ou função que não existe mais.",
         correcao=["A linha do log diz o arquivo: comece por ele.",
                   "WordPress: renomeie a pasta do plugin citado para desativar.",
                   "Confira a versão do PHP da conta (MultiPHP Manager)."],
         comando="grep -i 'fatal error' ~/logs/error_log | tail -5"),
    dict(servico="PHP", gravidade="MEDIA",
         padrao=r"PHP Parse error|Parse error: syntax error",
         titulo="Erro de sintaxe no PHP",
         oque="Um arquivo PHP tem erro de escrita e nem chega a rodar.",
         causa="Edição manual com erro, upload cortado ou código de versão "
               "nova do PHP rodando em versão velha.",
         correcao=["Abra o arquivo/linha citados e corrija a sintaxe.",
                   "Se veio de atualização, restaure o arquivo do backup."],
         comando="php -l ARQUIVO_CITADO.php"),
    dict(servico="PHP", gravidade="BAIXA",
         padrao=r"PHP Warning|PHP Notice|PHP Deprecated",
         titulo="Avisos do PHP (Warning/Notice/Deprecated)",
         oque="Não derrubam o site, mas avisam que algo está torto: função "
              "velha, variável sem valor, arquivo não encontrado.",
         causa="Código antigo rodando em PHP novo, ou plugin abandonado.",
         correcao=["Anote o arquivo citado e atualize plugin/tema.",
                   "Nunca exiba esses avisos ao visitante (display_errors Off)."],
         comando="grep -ciE 'PHP (Warning|Notice|Deprecated)' ~/logs/error_log"),
    # --- Exim / e-mail ---
    dict(servico="Exim", gravidade="MEDIA",
         padrao=r"Sender verify failed|sender verify defer|Unrouteable address|unknown user|no such user here",
         titulo="Exim recusou: remetente/destinatário não verificado",
         oque="O servidor de e-mail recusou a mensagem porque o endereço "
              "não pôde ser confirmado ou não existe.",
         causa="Conta de e-mail apagada, domínio sem MX válido, ou spam "
               "forjando remetente.",
         correcao=["Confira se a conta de e-mail existe no cPanel.",
                   "Confira o registro MX do domínio.",
                   "Se é spam forjado, é o filtro trabalhando: nada a fazer."],
         comando="dig +short MX DOMINIO; exim -bt conta@DOMINIO"),
    dict(servico="Exim", gravidade="MEDIA",
         padrao=r"relay not permitted|authentication required|SMTP AUTH|535 Incorrect authentication",
         titulo="Envio recusado: falta autenticação SMTP",
         oque="Alguém tentou enviar e-mail pelo servidor sem se autenticar, "
              "e o Exim barrou — como deve ser, senão vira spam aberto.",
         causa="Programa de e-mail ou site configurado sem usuário/senha "
               "SMTP, ou porta errada.",
         correcao=["Configure SMTP autenticado: porta 465 (SSL) ou 587 (TLS).",
                   "Usuário é o e-mail completo; confira a senha da conta."],
         comando="openssl s_client -connect DOMINIO:465 -quiet </dev/null 2>/dev/null | head -3"),
    dict(servico="Exim", gravidade="MEDIA",
         padrao=r"retry time not reached|defer \(\d+\): retry|temporarily rejected|Connection refused.*(25|465|587)|SMTP error from remote mail server",
         titulo="E-mail preso na fila (defer/retry)",
         oque="A mensagem não foi entregue nem recusada de vez: ficou na "
              "fila tentando de novo. Quem enviou acha que foi; quem espera, "
              "não recebe.",
         causa="Servidor de destino fora do ar, greylisting, ou seu IP em "
               "lista de bloqueio (blacklist).",
         correcao=["Veja a fila e o motivo de cada mensagem (comando ao lado).",
                   "Confira se o IP do servidor está em blacklist (mxtoolbox).",
                   "Confira SPF/DKIM/DMARC do domínio remetente."],
         comando="exim -bp | head -20; exiqsumm"),
    dict(servico="Exim", gravidade="MEDIA",
         padrao=r"SpamAssassin|spam score|identified as spam|Message rejected as spam|rejected after DATA.*spam",
         titulo="Mensagem barrada como spam",
         oque="O filtro antispam considerou a mensagem spam e barrou. Se era "
              "e-mail legítimo, o remetente precisa ajustar a 'lição de casa'.",
         causa="SPF/DKIM falhando, conteúdo com cara de spam ou IP mal reputado.",
         correcao=["Confira SPF, DKIM e DMARC do domínio (Email Deliverability no cPanel).",
                   "Peça o cabeçalho da mensagem recusada para ver a pontuação.",
                   "Evite anexo executável e link encurtado em e-mail legítimo."],
         comando="dig +short TXT DOMINIO; dig +short TXT _dmarc.DOMINIO"),
    dict(servico="Exim", gravidade="BAIXA",
         padrao=r"spool file is locked|queue run.*locked|Failed to create spool",
         titulo="Fila do Exim travada (spool locked)",
         oque="O arquivo da fila de e-mail ficou travado e o Exim não "
              "consegue processar as mensagens.",
         causa="Processo morto no meio, disco cheio ou permissão do spool.",
         correcao=["Confira disco cheio primeiro (df -h).",
                   "Reinicie o Exim pelo WHM (Restart Services)."],
         comando="df -h /var; ls -la /var/spool/exim/input | head"),
    # --- Dovecot ---
    dict(servico="Dovecot", gravidade="MEDIA",
         padrao=r"dovecot.*(auth failed|authentication failure|password mismatch)|imap-login.*auth failed|pop3-login.*auth failed",
         titulo="Login de e-mail falhando (Dovecot)",
         oque="Alguém não consegue entrar na caixa de e-mail: senha errada, "
              "conta inexistente ou tentativa de invasão testando senhas.",
         causa="Senha trocada e o celular/Outlook com a antiga — ou ataque "
               "de força bruta.",
         correcao=["Atualize a senha em todos os aparelhos da conta.",
                   "Muitas tentativas de IPs estranhos: ative o cPHulk e "
                   "exija senha forte."],
         comando="grep -i 'auth failed' /var/log/maillog | tail -20"),
    dict(servico="Dovecot", gravidade="MEDIA",
         padrao=r"dovecot.*(Permission denied|maildir.*permission|mkdir.*failed)",
         titulo="Dovecot sem permissão nas pastas de e-mail",
         oque="O servidor de leitura de e-mail não consegue abrir/criar as "
              "pastas da caixa. O webmail abre vazio ou dá erro.",
         causa="Dono/permissão errados após migração ou restauração.",
         correcao=["Rode a correção de permissões de e-mail do cPanel.",
                   "Confira dono = usuário da conta em ~/mail."],
         comando="/scripts/mailperm USUARIO_DA_CONTA"),
    # --- cPanel / WHM ---
    dict(servico="cPanel", gravidade="ALTA",
         padrao=r"account.*suspended|suspended.*account|bandwidth limit exceeded|Bandwidth Limit Exceeded",
         titulo="Conta suspensa ou banda estourada",
         oque="A conta foi suspensa (pagamento, abuso ou limite) ou estourou "
              "a banda do mês. Site e e-mail fora do ar até resolver.",
         causa="Fatura, limite do plano ou suspensão por spam/abuso.",
         correcao=["WHM → List Accounts mostra o motivo da suspensão.",
                   "Resolva a causa antes de reativar (spam volta a suspender)."],
         comando="whmapi1 listaccts | grep -A3 -i suspend"),
    dict(servico="cPanel", gravidade="MEDIA",
         padrao=r"already exists.*(domain|account)|domain.*already exists|addondomain.*fail",
         titulo="Domínio já existe em outra conta",
         oque="O cPanel recusou criar o domínio porque ele já está cadastrado "
              "em alguma conta do servidor.",
         causa="Domínio esquecido numa conta antiga ou DNS zone órfã.",
         correcao=["WHM → busca pelo domínio mostra em qual conta está.",
                   "Remova da conta antiga ou apague a zona DNS órfã."],
         comando="grep -RIl DOMINIO /var/cpanel/userdata/ 2>/dev/null | head"),
    # --- MySQL ---
    dict(servico="MySQL", gravidade="ALTA",
         padrao=r"Too many connections|max_connections",
         titulo="MySQL lotado (too many connections)",
         oque="O banco atingiu o limite de conexões simultâneas. O site "
              "mostra 'Error establishing a database connection'.",
         causa="Pico de visitas, plugin que abre conexão e não fecha, ou "
               "limite baixo para o plano.",
         correcao=["Ative cache de página para reduzir consultas.",
                   "Veja quem está conectado: SHOW PROCESSLIST.",
                   "Se houver RAM, suba max_connections com moderação."],
         comando="mysql -e 'SHOW STATUS LIKE \"Threads_connected\"; SHOW PROCESSLIST;' | head -20"),
    dict(servico="MySQL", gravidade="ALTA",
         padrao=r"marked as crashed|Table.*is crashed|Incorrect key file",
         titulo="Tabela do MySQL corrompida (marked as crashed)",
         oque="Uma tabela do banco quebrou — geralmente queda de energia/"
              "disco cheio no meio de uma gravação.",
         causa="Disco cheio, servidor desligado à força ou falha de hardware.",
         correcao=["Rode o reparo da tabela (comando ao lado).",
                   "Confira disco cheio: é a causa mais comum.",
                   "Se não reparar, restaure o banco do backup."],
         comando="mysqlcheck --repair --all-databases"),
    dict(servico="MySQL", gravidade="MEDIA",
         padrao=r"Access denied for user.*using password|Access denied for user",
         titulo="MySQL recusou o login do site",
         oque="O site tentou entrar no banco com usuário/senha que o MySQL "
              "não aceita. Resultado: erro de conexão com o banco.",
         causa="Senha do banco trocada sem atualizar o wp-config/config, ou "
               "usuário sem permissão naquele banco.",
         correcao=["Confira usuário/senha no arquivo de configuração do site.",
                   "No cPanel, MySQL Databases → adicione o usuário ao banco "
                   "com todas as permissões."],
         comando="grep -E 'DB_(NAME|USER|PASSWORD|HOST)' ~/public_html/wp-config.php"),
    dict(servico="MySQL", gravidade="MEDIA",
         padrao=r"MySQL server has gone away|Lost connection to MySQL|Lock wait timeout exceeded|Deadlock found",
         titulo="Conexão com o MySQL caiu no meio",
         oque="A conversa entre site e banco foi interrompida: consulta "
              "longa demais, banco reiniciando ou trava entre consultas.",
         causa="Consulta pesada, importação grande ou MySQL reiniciado por "
               "falta de memória.",
         correcao=["Veja se o MySQL reiniciou (log de erro do MySQL).",
                   "Consultas longas: índice faltando é o suspeito nº 1."],
         comando="tail -50 /var/lib/mysql/*.err 2>/dev/null | tail -20"),
    # --- ModSecurity ---
    dict(servico="ModSecurity", gravidade="MEDIA",
         padrao=r"ModSecurity: Access denied|ModSecurity.*\[id \"?\d+|modsecurity.*blocked",
         titulo="WAF bloqueou a requisição (ModSecurity)",
         oque="O firewall de aplicação achou a requisição suspeita e barrou "
              "com 403. Pode ser ataque de verdade — ou cliente legítimo "
              "barrado por regra sensível demais.",
         causa="Regra do WAF casando com envio de formulário, upload ou "
               "plugin do site.",
         correcao=["Anote o id da regra na linha do log.",
                   "Se é uso legítimo, desative só aquela regra para o domínio "
                   "(ModSecurity Tools no cPanel/WHM).",
                   "Nunca desligue o WAF inteiro por causa de uma regra."],
         comando="grep -i modsecurity /usr/local/apache/logs/error_log | tail -5"),
]

EXEMPLOS = {
    "apache": (
        "Apache — site dando 403/500",
        '[Mon Dec 26 09:14:02.123456 2026] [authz_core:error] [pid 8123] '
        '[client 187.44.10.9:51234] AH01630: client denied by server '
        'configuration: /home/cliente/public_html/admin\n'
        '[Mon Dec 26 09:15:44.654321 2026] [php:error] [pid 8130] '
        '[client 187.44.10.9:51240] PHP Fatal error: Allowed memory size of '
        '134217728 bytes exhausted (tried to allocate 2097152 bytes) in '
        '/home/cliente/public_html/wp-includes/formatting.php on line 5102\n'
        '[Mon Dec 26 09:16:01.111111 2026] [security2:error] [pid 8131] '
        '[client 45.155.204.7:60123] ModSecurity: Access denied with code '
        '403 (phase 2). Pattern match "union.*select" at ARGS:id. '
        '[id "942100"] [msg "SQL Injection Attack Detected"] '
        '[hostname "loja.exemplo.com.br"]\n'
        '[Mon Dec 26 09:17:20.222222 2026] [autoindex:error] [pid 8135] '
        '[client 187.44.10.9:51255] AH01276: Cannot serve directory '
        '/home/cliente/public_html/backup/: No matching DirectoryIndex found\n'),
    "exim": (
        "Exim — e-mail não chega nem sai",
        '2026-12-26 09:02:11 H=mail.fornecedor.com [198.51.100.23] '
        'F=<vendas@fornecedor.com> rejected RCPT <contato@minhaempresa.com.br>: '
        'Sender verify failed\n'
        '2026-12-26 09:05:37 1sAbCd-0004Xy-Zz == financeiro@cliente.com '
        'R=dkim_lookuphost T=dkim_remote_smtp defer (111): Connection refused '
        'SMTP error from remote mail server after initial connection\n'
        '2026-12-26 09:07:02 H=(laptop) [187.44.10.9] F=<eu@minhaempresa.com.br> '
        'rejected RCPT <cliente@gmail.com>: relay not permitted, '
        'authentication required\n'
        '2026-12-26 09:09:48 1sAbEf-0005Gh-Ij ** contato@minhaempresa.com.br: '
        'mailbox is full: retry timeout exceeded\n'
        '2026-12-26 09:11:15 H=spam.origem.ru [203.0.113.66] '
        'F=<premio@origem.ru> rejected after DATA: Message rejected as spam '
        '(SpamAssassin score 12.4)\n'),
    "cpanel": (
        "cPanel/PHP — WordPress quebrado",
        '[26-Dec-2026 09:20:11 America/Manaus] PHP Fatal error: Uncaught Error: '
        'Call to undefined function wp_cache_get() in '
        '/home/loja/public_html/wp-content/plugins/cache-turbo/cache.php:88\n'
        '[26-Dec-2026 09:21:03 America/Manaus] PHP Warning: '
        'mysqli_connect(): (HY000/1040): Too many connections in '
        '/home/loja/public_html/wp-includes/class-wpdb.php on line 1987\n'
        '[26-Dec-2026 09:22:47 America/Manaus] PHP Fatal error: Maximum '
        'execution time of 30 seconds exceeded in '
        '/home/loja/public_html/wp-admin/includes/import.php on line 412\n'
        'cPanel: Disk quota exceeded for user loja (5120/5120 MB) — '
        'AutoSSL failed to renew certificate for loja.exemplo.com.br\n'),
}


def analisar(texto):
    """Retorna dict com resumo e achados. Nunca executa nada do log."""
    bruto = texto.encode("utf-8", "replace")
    cortado = len(bruto) > LIMITE_BYTES
    if cortado:
        texto = bruto[:LIMITE_BYTES].decode("utf-8", "replace")
    linhas = [l.rstrip() for l in texto.splitlines() if l.strip()]
    achados = []
    for regra in REGRAS:
        padrao = re.compile(regra["padrao"], re.I)
        casadas = [l for l in linhas if padrao.search(l)]
        if casadas:
            achados.append({
                "servico": regra["servico"], "gravidade": regra["gravidade"],
                "titulo": regra["titulo"], "oque": regra["oque"],
                "causa": regra["causa"], "correcao": regra["correcao"],
                "comando": regra["comando"], "ocorrencias": len(casadas),
                "prova": casadas[0][:300]})
    achados.sort(key=lambda a: (ORDEM[a["gravidade"]], -a["ocorrencias"]))
    pior = achados[0]["gravidade"] if achados else "OK"
    if not achados:
        veredito = ("Nenhum padrão conhecido de problema neste trecho. "
                    "Se o erro continua, cole mais linhas em volta do horário "
                    "do problema — principalmente as que têm 'error' ou 'failed'.")
    elif pior == "ALTA":
        veredito = ("Tem problema sério aqui: comece pelo primeiro achado, "
                    "que é o que mais provavelmente derrubou o serviço.")
    elif pior == "MEDIA":
        veredito = ("Nada pegando fogo, mas há coisa quebrando a experiência "
                    "de quem usa. Resolva na ordem mostrada.")
    else:
        veredito = "Só avisos leves neste trecho. Vale anotar e acompanhar."
    return {"linhas": len(linhas), "cortado": cortado, "achados": achados,
            "pior": pior, "veredito": veredito,
            "quando": datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")}


def markdown(r):
    md = ["# Plantão: diagnóstico de log", "",
          f"**{len(r['achados'])} problema(s) conhecido(s)** · pior gravidade: "
          f"{r['pior']} · {r['linhas']} linhas analisadas · {r['quando']}", "",
          r["veredito"], "",
          "_Análise por regras de hospedagem (heurística de sysadmin, sem IA "
          "externa). Cada achado mostra a linha que o provou._", ""]
    for a in r["achados"]:
        md += [f"## [{a['gravidade']}] {a['titulo']} ({a['servico']}, "
               f"{a['ocorrencias']}x)", "", a["oque"], "",
               f"**Causa provável:** {a['causa']}", "", "**Correção:**"]
        md += [f"{i}. {p}" for i, p in enumerate(a["correcao"], 1)]
        md += ["", "```", a["comando"], "```", "",
               "Linha que provou:", "", f"> {a['prova']}", ""]
    md += ["Gerado pelo Plantão rodando num Sprite da Fly.io (Hack-mas), "
           "salvo via conector GitHub sem token no Sprite."]
    return "\n".join(md) + "\n"
