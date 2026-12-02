"""情报小节 -> 命令行的规范化。

一条情报小节的本质是「一条命令 + 它的原始回显」。前端要在提示符后面显示这条
命令，所以它必须在数据里就是明确的，不能让渲染层去猜。这里做两件事：

1. **生成时**：模型交回来的 context 若某节没有 `$ <命令>` 开头，先尝试从回显
   里还原（笔记里常留着 `root@kali:~# nmap ...` 或工具 banner），还原成功就补
   上 `$ ...` 再入库；还原不了说明这一节根本不是命令回显（纯叙述），交给调用方
   决定是判废还是只记警告。
2. **下发时**：历史库里的老靶机没有这行，`normalize_context()` 在 `/api/get_lab`
   出口做一次无损补全，前端永远只需要读 `$ ` 那一行。

不改数据库里的原始内容 —— 补全发生在读路径上，随时可以回滚。
"""

import re

# 能作为命令首词的常见工具。只用来兜底判断「这行像不像命令行」，
# 判错了也只是补一行显示，不影响情报内容本身。
SHELL_BINS = frozenset("""
nmap masscan arp-scan gobuster ffuf wfuzz dirb feroxbuster nikto wpscan whatweb
curl wget ssh scp sftp ftp smbclient smbmap rpcclient enum4linux nxc netexec
crackmapexec ldapsearch showmount mount umount exportfs sqlmap hydra medusa
cadaver davtest
searchsploit msfconsole nc ncat socat chisel ping dig nslookup whois host traceroute
evil-winrm psexec wmiexec smbexec atexec xfreerdp rdesktop sshpass proxychains
mysql psql redis-cli mongo sqlite3
python python3 perl ruby bash sh zsh cat ls grep find awk sed head tail less more
whoami id uname ps psql netstat ss lsof ifconfig ipconfig ip net route arp
systeminfo getcap crontab sudo su groups lsblk env export echo cd cp mv rm mkdir
touch chmod chown tar unzip 7z base64 strings xxd file git docker tcpdump responder
john hashcat
""".split())

# Kali 的两行提示符：第一行是装饰，第二行才是命令
#   ┌──(kali㉿kali)-[~/scans]
#   └─$ unzip config_backup.zip
_KALI_L1_RE = re.compile(r'^\s*┌──\(')
_KALI_L2_RE = re.compile(r'^\s*└─\$\s+(\S.*)$')
# 交互式会话里的子提示符（ftp>、smb: \>）不是命令入口
_SUBPROMPT_RE = re.compile(r'^(?:[\w.:-]+>|smb:\s*\\>)')
# root@kali:~# / user@box:~$ / [root@host ~]#
_PROMPT_RE = re.compile(r'^(?:\[[\w.@-]+[^\]]*\]|[\w.-]+@[\w.-]+:[^\s#$]*)\s*[#$>]\s+(.+)$')
# /etc/passwd 的数据行
_PASSWD_RE = re.compile(r'^[a-z_][\w.-]*:[x*]?:\d+:\d+:')
_PORT_TABLE_RE = re.compile(r'^PORT\s+STATE\s+SERVICE', re.M)
# 笔记里直接贴的原始 HTTP 报文（Burp / 浏览器的 Copy as raw）
_HTTP_REQ_RE = re.compile(r'^(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS)\s+(\S+)\s+HTTP/1\.[01]\s*$', re.M)
_HOST_HDR_RE = re.compile(r'^Host:\s*(\S+)\s*$', re.M | re.I)
_IP_RE = re.compile(r'\b(?:\d{1,3}\.){3}\d{1,3}\b')
_URL_RE = re.compile(r'https?://[^\s"\'<>)\]]+', re.I)


def split_sections(context: str):
    """把 context 切成 [(标题, 正文)]，标题是 `## ` 后面那一行。"""
    out = []
    for part in re.split(r'^##\s+', context or '', flags=re.M)[1:]:
        lines = part.split('\n')
        out.append((lines[0].strip(), '\n'.join(lines[1:]).strip()))
    return out


def _canon_kali(body: str) -> str:
    """把 Kali 两行提示符折成标准的 `$ <命令>`。

    老数据/模型偶尔会直接贴终端截图里的样子（`┌──(kali㉿kali)-[~/scans]` +
    `└─$ unzip ...`）。装饰行留着既占地方又和统一头部重复，这里只保留命令。
    """
    if '└─$' not in body:
        return body
    out = []
    for line in body.split('\n'):
        if _KALI_L1_RE.match(line):
            continue
        m = _KALI_L2_RE.match(line)
        if m:
            out.append('$ ' + m.group(1).strip())
            continue
        out.append(line)
    return '\n'.join(out)


def _looks_like_command(line: str) -> bool:
    """粗筛「这行像不像一条真会被 shell 执行的命令」。

    只为拒绝回显里那些长得像命令的噪声，不做语法分析：
    `cd ok, cwd=/`（ftp 应答）、`id | username | password`（表格）、
    `host: localhost`（配置片段）、`smbclient -L //10.10.15.77.../ -N`（省略号）。
    误判只会少补一行，不会改动情报正文。
    """
    if not line or len(line) > 400:
        return False
    # `<target>` / `<IP>` 是占位符，不是可执行命令；`>` 重定向和 `<?php` 代码是合法的
    if re.search(r'<[A-Za-z_][\w-]*>', line):
        return False
    if '...' in line:
        return False
    if re.search(r',\s*cwd\s*=', line):
        return False
    if re.match(r'^[^/\s]+:\s', line):      # host: localhost / key: value
        return False
    for seg in line.split('|'):
        seg = seg.strip()
        if not seg:
            continue
        tok = seg.split()[0]
        if tok.split('/')[-1] not in SHELL_BINS and not tok.startswith(('./', '/')):
            return False
    return True


def explicit_command(body: str):
    """小节正文第一行本身就是 `$ <命令>` 时，取出这条命令。"""
    for line in body.split('\n'):
        line = line.strip()
        if not line:
            continue
        m = re.match(r'^\$\s+(\S.*)$', line)
        return m.group(1).strip() if m and _looks_like_command(m.group(1).strip()) else None
    return None


def _find_dollar_line(body: str):
    """正文任意位置已有 `$ <命令>` 时，返回 (行号, 命令)。"""
    for i, raw in enumerate(body.split('\n')):
        m = re.match(r'^\s*\$\s+(\S.*)$', raw)
        if m:
            cmd = m.group(1).strip()
            if _looks_like_command(cmd):
                return i, cmd
    return None, None


def _first_command_line(body: str):
    """从回显里捡出第一条真命令行（笔记里往往留着原始输入）。"""
    for raw in body.split('\n'):
        line = raw.strip()
        # 真实 curl 的 URL 很容易超长（长参数 + 目录穿越），别因为长度把它当叙述跳过
        if not line or len(line) > 400:
            continue
        if line[0] in '#|>':
            continue
        had_prompt = False
        m = _KALI_L2_RE.match(line)
        if m:
            line, had_prompt = m.group(1).strip(), True
        m = _PROMPT_RE.match(line)
        if m:
            line, had_prompt = m.group(1).strip(), True
        if not line or _SUBPROMPT_RE.match(line) or _PASSWD_RE.match(line):
            continue
        if not _looks_like_command(line):
            continue
        m = re.match(r'^([A-Za-z0-9_./-]+)\s*(.*)$', line)
        if not m:
            continue
        bin_ = m.group(1).split('/')[-1]
        if not had_prompt:
            if bin_ != bin_.lower() or bin_ not in SHELL_BINS:
                continue
        args = m.group(2).strip()
        if not args and bin_ not in ('id', 'whoami', 'ls', 'pwd', 'ipconfig', 'systeminfo'):
            continue
        return line
    return None


def _http_replay(body: str, ip_fallback: str = None):
    """笔记里贴的是原始 HTTP 报文时，还原成等价的 curl。

    这类小节很常见（LFI / 越权 / 手动改包），正文以 `GET /path HTTP/1.1` + `Host:`
    开头，之前会判成「叙述」补不出命令 —— 其实它是最好还原的一种。
    """
    m = _HTTP_REQ_RE.search(body)
    if not m:
        return None
    method, path = m.group(1), m.group(2)
    if path.lower().startswith(('http://', 'https://')):
        url = path
    else:
        host = _HOST_HDR_RE.search(body)
        host = host.group(1) if host else ip_fallback
        if not host:
            return None
        url = 'http://%s%s' % (host, path if path.startswith('/') else '/' + path)
    if method == 'GET':
        return 'curl -s "%s"' % url
    return 'curl -s -X %s "%s"' % (method, url)


# 「Accessing / Visiting / Exploring / Attempting to access ... at <url>」这类引导句，
# 动作本身就是取这个页面 —— 动词和 URL 之间可能夹着几个词（"Attempting to access Tomcat Manager at"）
_NAV_RE = re.compile(r'\b(?:Accessing|Visiting|Requesting|Browsing|Exploring|Checking|Logging into'
                     r'|Connecting to|Attempting to access|Trying to access)\b'
                     r'[^.\n]{0,60}?(https?://[^\s,;)\]]+)', re.I)
_CRED_INLINE_RE = re.compile(r'\b(?:with|Using credentials)\s+([\w.\-]+:[^\s,;]+)')
# nginx / apache 的 access log 行
_ACCESS_LOG_RE = re.compile(r'^\S+ - - \[\d{2}/\w{3}/\d{4}:', re.M)
# SMB 连接失败（NT_STATUS_IO_TIMEOUT 之类）同样是 smbclient 的回显
_SMB_FAIL_RE = re.compile(r'Attempting to connect to SMB on\s+([\w.:\[\]-]+)', re.I)


def _synth_command(body: str, ip_fallback: str = None):
    """回显里没留命令时，按工具特征反推一条最可能的。"""
    replay = _http_replay(body, ip_fallback)
    if replay:
        return replay

    if _ACCESS_LOG_RE.search(body):
        return 'cat /var/log/apache2/access.log'

    smb_fail = _SMB_FAIL_RE.search(body)
    if smb_fail:
        return 'smbclient -L //%s/ -N' % smb_fail.group(1).rstrip('.')

    nav = _NAV_RE.search(body)
    if nav:
        url = nav.group(1).rstrip('.,;:')
        cred = _CRED_INLINE_RE.search(body)
        if cred and re.search(r'logging into|tomcat manager|/manager/html', body, re.I):
            return 'curl -s -u %s "%s"' % (cred.group(1), url)
        return 'curl -s "%s"' % url

    m = _IP_RE.search(body)
    ip = m.group(0) if m else ip_fallback
    m = _URL_RE.search(body)
    url = m.group(0) if m else None

    if (len(re.findall(r'^[a-z_][\w.-]*:[x*]?:\d+:\d+:', body, re.M)) >= 2):
        return 'cat /etc/passwd'
    if re.search(r'^uid=\d+\(', body, re.M):
        return 'id'
    if re.search(r'^Host Name:|^OS Name:\s+Microsoft', body, re.M | re.I):
        return 'systeminfo'

    if re.search(r'Starting Nmap|Nmap scan report|^PORT\s+STATE\s+SERVICE', body, re.M | re.I):
        flags = ['-sV', '-sC']
        if re.search(r'OS and Service detection performed|OS CPE', body, re.I):
            flags.append('-O')
        if re.search(r'Not shown: 65\d{3} closed', body):
            flags.append('-p-')
        if ip:
            flags.append(ip)
        return 'nmap ' + ' '.join(flags)

    # gobuster 的三种表头都见过：Starting / Gobuster vX on <host> / Gobuster vX dir mode on <url>
    if re.search(r'Starting gobuster|Gobuster v[\d.]+\s+(?:dir mode\s+)?on|Gobuster v[\d.]+\s+by'
                 r'|\(Status:\s*\d{3}\)', body, re.I):
        host = re.search(r'Gobuster v[\d.]+\s+(?:dir mode\s+)?on\s+([\w.:\[\]-]+)', body, re.I)
        against = re.search(r'against\s+(https?://\S+)', body, re.I)
        target = (against.group(1) if against else None) or url
        if not target and host:
            target = 'http://' + host.group(1)
        if not target and ip:
            target = 'http://' + ip
        if not target:
            return None
        return ('gobuster dir -u %s -w /usr/share/wordlists/dirb/common.txt' % target)

    if re.search(r'nikto', body, re.I) and re.search(r'Starting|Server:', body):
        return 'nikto -h %s' % (url or ip) if (url or ip) else None
    if re.search(r'whatweb', body, re.I):
        return 'whatweb -a 3 %s' % (url or ip) if (url or ip) else None
    if re.search(r'sqlmap', body, re.I):
        return 'sqlmap -u %s --batch' % url if url else None
    if re.search(r'^ftp>|Connected to ', body, re.M):
        return 'ftp %s' % ip if ip else None
    # 直接把 URL 丢给 curl 的场景（LFI / 目录穿越 / 单页探测）
    if url and (re.search(r'^HTTP/1\.[01]\s+\d{3}', body, re.M)
                or re.match(r'^https?://', body.strip())):
        return 'curl -s "%s"' % url
    if re.search(r'Sharename|Disk\s+Type', body, re.I):
        return 'smbclient -L //%s/ -N' % ip if ip else None
    if re.search(r'enum4linux', body, re.I):
        return 'enum4linux -a %s' % ip if ip else None
    if re.search(r'hydra', body, re.I):
        return ('hydra -l admin -P /usr/share/wordlists/rockyou.txt %s ssh' % ip) if ip else None
    return None


def infer_command(body: str, ip_fallback: str = None):
    """返回 (命令, 来源)，来源 ∈ explicit / replay / synth / None。"""
    cmd = explicit_command(body)
    if cmd:
        return cmd, 'explicit'
    cmd = _first_command_line(body)
    if cmd:
        return cmd, 'replay'
    cmd = _synth_command(body, ip_fallback)
    if cmd:
        return cmd, 'synth'
    return None, None


def normalize_context(context: str, strict: bool = False):
    """给每个缺少 `$ <命令>` 的小节补一行。

    返回 (新 context, 补齐的小节标题列表, 补不出来的小节标题列表)。
    strict=True 时连 `$` 行都没有的小节也算「补不出来」，用于生成端判断是否判废。
    """
    if not context:
        return context, [], []

    parts = re.split(r'(^##\s+.*$)', context, flags=re.M)
    if len(parts) < 2:
        return context, [], []

    # 整台靶机的目标 IP：有些小节（ftp 会话、LFI 回显）自己不写 IP
    m = _IP_RE.search(context)
    ctx_ip = m.group(0) if m else None

    fixed, bare = [], []
    out = [parts[0]]
    for i in range(1, len(parts), 2):
        head, body = parts[i], parts[i + 1] if i + 1 < len(parts) else ''
        title = re.sub(r'^##\s+', '', head).strip()
        body = _canon_kali(body)
        cmd = explicit_command(body)
        if cmd:
            out.append(head + body)
            continue
        # 命令写在正文中间（Kali 两行提示符折算后很常见）：提到标题下面，
        # 正文里删掉这一行，避免同一条命令显示两次。
        idx, mid_cmd = _find_dollar_line(body)
        if mid_cmd:
            lines = body.split('\n')
            del lines[idx]
            while lines and not lines[0].strip():
                lines.pop(0)
            rest = '\n'.join(lines)
            out.append(head + '\n$ ' + mid_cmd + ('\n' + rest if rest.strip() else ''))
            fixed.append(title)
            continue
        inferred, src = infer_command(body, ctx_ip)
        if inferred:
            lines = body.split('\n')
            idx = next((k for k, l in enumerate(lines) if l.strip()), None)
            if (src == 'replay' and idx is not None
                    and _PROMPT_RE.match(lines[idx].strip())):
                # 老数据把命令写在正文第一行（还带着 root@kali:~#），原地改写成
                # `$ <命令>`：既补上了标准格式，又不留下重复的一行。
                lines[idx] = '$ ' + inferred
                out.append(head + '\n'.join(lines))
            else:
                # 标题下面紧跟 `$ 命令`，与 prompt 要求的格式一致。
                # head 不含换行符，所以这里固定补一个 —— 原来按 body 前缀猜分隔符，
                # body 以空行开头时会拼成 `## 01. RECON$ nmap ...`（命令粘在标题上）。
                out.append(head + '\n$ ' + inferred + body)
            fixed.append(title)
        else:
            out.append(head + body)
            bare.append(title)
    return ''.join(out), fixed, bare


if __name__ == '__main__':  # 手工体检：python -m paperlab.intel_commands <db>
    import sqlite3
    import sys

    db = sys.argv[1] if len(sys.argv) > 1 else 'data/paperlab.db'
    conn = sqlite3.connect(db)
    total = fixed_n = bare_n = 0
    for lab_id, ctx in conn.execute('SELECT id, context FROM labs'):
        ctx = ctx or ''
        secs = split_sections(ctx)
        total += len(secs)
        _new, fixed, bare = normalize_context(ctx)
        fixed_n += len(fixed)
        bare_n += len(bare)
        if bare:
            print('%-28s %d 节补不出来：%s' % (lab_id[:28], len(bare), '、'.join(bare[:3])))
    print('小节 %d / 已补 %d / 仍缺 %d' % (total, fixed_n, bare_n))
