# -*- coding: utf-8 -*-
"""OperTools: local HexChat operator menus, monitors, and diagnostics."""
import collections
import datetime
import html.parser
import http.client
import ipaddress
import json
import os
import queue
import re
import socket
import ssl
import tempfile
import threading
import urllib.parse
import webbrowser

import hexchat

__module_name__ = "OperTools"
__module_version__ = "1.1.1"
__module_description__ = "Manual IRC operator tools and local-only monitoring"
CONFIG = os.path.join(hexchat.get_info("configdir"), "opertools.json")
LABELS = {
    "notices": ">>ot-notices<<",
    "highlights": ">>ot-highlights<<",
    "watch": ">>ot-watch<<",
}
NICK = re.compile(r"^[A-Za-z0-9\[\]{}\\|`_^][A-Za-z0-9\[\]{}\\|`_^\-]{0,63}$")
CHANNEL = re.compile(r"^[#&][^\x00-\x20,\x7f]{1,99}$")
SERVER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]{0,252}$")
URL_RE = re.compile(r"https?://[^\s<>\x00-\x1f\x7f]+", re.I)
FORMAT = re.compile(r"\x03(?:\d{1,2}(?:,\d{1,2})?)?|\x04(?:[0-9A-Fa-f]{6}(?:,[0-9A-Fa-f]{6})?)?|[\x02\x0f\x11\x16\x1d\x1e\x1f]")
HISTORY = {k: collections.deque(maxlen=100) for k in LABELS}
LINKS = collections.deque(maxlen=50)
NEXT_ID = 1
RESULTS = queue.Queue(maxsize=1)
BUSY = False
ALIVE = True
SETTINGS = {"notices": True, "highlights": True, "urls": True, "watch": [], "services": {}}


def clean(s, limit=350):
    s = FORMAT.sub("", str(s))
    return "".join(c for c in s if ord(c) >= 32 and ord(c) != 127 and
                   c not in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")[:limit]


def fold(s):
    # HexChat's comparison follows the current IRC server casemapping.
    return str(s).lower().translate(str.maketrans("[]\\~", "{}|^"))


def eq(a, b):
    try:
        return hexchat.nickcmp(str(a), str(b)) == 0
    except Exception:
        return fold(a) == fold(b)


def info(ctx, key):
    try:
        return ctx.get_info(key) or ""
    except Exception:
        return ""


def name(ctx):
    return clean(info(ctx, "network") or info(ctx, "server") or "local", 100)


def say(s):
    hexchat.prnt("\x0310[OperTools]\x0f " + clean(s, 700))


def load_settings():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("Expected settings object.")
        for k in ("notices", "highlights", "urls"):
            if isinstance(data.get(k), bool):
                SETTINGS[k] = data[k]
        entries = data.get("watch", [])
        if isinstance(entries, list):
            SETTINGS["watch"] = [[n, c] for item in entries[:128]
                                 if isinstance(item, list) and len(item) == 2
                                 for n, c in [item]
                                 if isinstance(n, str) and isinstance(c, str) and
                                 0 < len(n) <= 100 and CHANNEL.fullmatch(c)]
        profiles = data.get("services", {})
        if isinstance(profiles, dict):
            for net, profile in list(profiles.items())[:128]:
                if (isinstance(net, str) and isinstance(profile, dict)
                        and profile.get("style") in ("atheme", "anope")
                        and profile.get("ban") in ("AKILL", "KLINE")):
                    SETTINGS["services"][net.casefold()] = {"style":profile["style"], "ban":profile["ban"]}
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError):
        say("Could not read saved settings; defaults are active.")


def save_settings():
    try:
        fd, tmp = tempfile.mkstemp(prefix=".opertools-", dir=os.path.dirname(CONFIG))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(SETTINGS, f, indent=2)
                f.write("\n")
            os.replace(tmp, CONFIG)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    except OSError:
        say("Could not save settings; changes are active for this session.")


def watched(ctx, channel):
    net = name(ctx).casefold()
    return any(n.casefold() == net and eq(c, channel)
               for n, c in SETTINGS["watch"])


def connection_id(ctx):
    for c in hexchat.get_list("channels") or []:
        try:
            if c.context == ctx:
                return c.id
        except Exception:
            pass
    return None


def monitor_ctx(source, kind, create=True):
    label = LABELS[kind]
    ident = connection_id(source)
    server = info(source, "server")
    if not server or ident is None:
        return None
    def find():
        for c in hexchat.get_list("channels") or []:
            if c.channel == label and c.id == ident and c.server == server:
                return c.context
        return None
    target = find()
    if not target and create:
        source.command("QUERY -nofocus " + label)
        target = find()
        if target:
            target.prnt("[OperTools] Local display only. Chat input is blocked here.")
            # Do not change global HexChat logging preferences.
    return target


def record(ctx, kind, msg):
    line = f"{name(ctx)} | {clean(msg)}"
    stamp = datetime.datetime.now().strftime("%H:%M:%S")
    HISTORY[kind].append((stamp, line))
    target = monitor_ctx(ctx, kind)
    if target:
        target.prnt("\x0310[OT]\x0f " + line)
    else:
        # Still available via /ot recent, without writing to an unrelated tab.
        pass


def get_url_info(url):
    try:
        u = urllib.parse.urlsplit(url)
        if u.scheme.lower() not in ("http", "https") or not u.hostname or u.username or u.password:
            return None
        if len(url) > 1500 or any(ord(c) < 32 for c in url):
            return None
        return u
    except ValueError:
        return None


def remember_urls(ctx, ch, text):
    global NEXT_ID
    for value in URL_RE.findall(text)[:8]:
        url = value.rstrip(".,;!?)]}")
        if get_url_info(url) is None:
            continue
        if any(x[1] == url and x[2] == name(ctx) and eq(x[3], ch) for x in LINKS):
            continue
        LINKS.append((NEXT_ID, url, name(ctx), ch))
        NEXT_ID += 1


def highlighted(ctx, text):
    nick = info(ctx, "nick")
    if not nick:
        return False
    # Compare whole IRC nick tokens, including RFC1459 bracket characters.
    return any(eq(w, nick) for w in re.findall(r"[A-Za-z0-9\[\]{}\\|`_^~\-]+", text))


def incoming(word, eol, event):
    try:
        ctx = hexchat.get_context()
        if len(word) < 3:
            return hexchat.EAT_NONE
        source = str(word[0]).lstrip(":")
        nick = source.split("!", 1)[0]
        if event in ("WALLOPS", "OPERWALL", "LOCOPS"):
            if SETTINGS["notices"]:
                payload = eol[2].lstrip(":") if len(eol) > 2 else ""
                record(ctx, "notices", f"{event} {nick}: {payload}")
            return hexchat.EAT_NONE
        target = str(word[2]).lstrip(":")
        if event == "NOTICE":
            # Only server-origin notices; never copy ordinary private notices.
            if SETTINGS["notices"] and "!" not in source and "." in source:
                payload = eol[3].lstrip(":") if len(eol) > 3 else ""
                record(ctx, "notices", f"{nick}: {payload}")
            return hexchat.EAT_NONE
        if not CHANNEL.fullmatch(target):
            return hexchat.EAT_NONE
        if eq(nick, info(ctx, "nick")):
            return hexchat.EAT_NONE
        watching = watched(ctx, target)
        if event == "PRIVMSG":
            payload = eol[3].lstrip(":") if len(eol) > 3 else ""
            if payload.startswith("\x01"):
                if not payload.startswith("\x01ACTION "):
                    return hexchat.EAT_NONE
                payload = "* " + payload[8:].rstrip("\x01")
            is_hit = SETTINGS["highlights"] and highlighted(ctx, payload)
            if watching:
                record(ctx, "watch", f"{target} <{nick}> {payload}")
            if is_hit:
                record(ctx, "highlights", f"{target} <{nick}> {payload}")
            if SETTINGS["urls"] and (watching or is_hit):
                remember_urls(ctx, target, payload)
        elif watching:
            if event == "MODE":
                # Do not record mode arguments: they may include channel keys.
                modes = word[3] if len(word) > 3 else ""
                record(ctx, "watch", f"{target} {nick} MODE {modes}")
            elif event == "KICK":
                victim = word[3] if len(word) > 3 else "?"
                record(ctx, "watch", f"{target} {nick} kicked {victim}")
            elif event in ("JOIN", "PART"):
                record(ctx, "watch", f"{target} {nick} {event}")
    except Exception:
        # Never interfere with the client or expose raw IRC frames in errors.
        pass
    return hexchat.EAT_NONE


def guard(word, eol, ignored):
    if hexchat.get_info("channel") in LABELS.values():
        say("This is a local monitor tab. Select a real channel/query to send text.")
        return hexchat.EAT_ALL
    return hexchat.EAT_NONE


def status():
    rows = hexchat.get_list("channels") or []
    seen = set()
    for row in rows:
        if row.id in seen:
            continue
        seen.add(row.id)
        state = "connected" if row.flags & 1 else ("connecting" if row.flags & 2 else "offline")
        lag = str(row.lag) + " ms" if state == "connected" and row.lag >= 0 else "n/a"
        count = sum(x.id == row.id and x.type == 2 for x in rows)
        say(f"{row.network or row.server or '?'} | {row.server or '?'} | {state} | lag: {lag} | channels: {count} | queued: {row.queue} bytes")
    if not rows:
        say("No IRC server contexts.")


def valid_nick(value):
    return bool(NICK.fullmatch(value))


def require_channel(ctx):
    ch = info(ctx, "channel")
    if not CHANNEL.fullmatch(ch):
        raise ValueError("Select a real channel first.")
    return ch


def service_profile(ctx):
    return SETTINGS["services"].get(name(ctx).casefold(), {"style":"atheme","ban":"AKILL"})


def put_draft(ctx, command):
    if not info(ctx, "server"):
        raise ValueError("Select a connected IRC network.")
    if info(ctx, "inputbox"):
        raise ValueError("Finish or clear the existing input first.")
    # IRC service commands are only staged on the current network.
    if not command.startswith("/msg ") or any(ord(c)<32 or ord(c)==127 for c in command):
        raise ValueError("Invalid service draft.")
    ctx.command("SETTEXT " + command)
    say("Services draft placed in the input box. Review it before pressing Enter; nothing was sent.")


def mask_token(value):
    return bool(re.fullmatch(r"[^\s\x00-\x1f\x7f]{1,200}", value))


def ban_add(ctx, target):
    if not (valid_nick(target) or ("@" in target and mask_token(target))):
        raise ValueError("Specify a nickname or user@host mask.")
    p=service_profile(ctx)
    if p["style"] == "anope":
        return f"/msg OperServ {p['ban']} ADD +10m {target} "
    return f"/msg OperServ {p['ban']} ADD {target} !T 10 "


def os_command(ctx, args):
    if not info(ctx, "server"):
        raise ValueError("Select a connected IRC network.")
    p=service_profile(ctx)
    if not args:
        say("OperServ | "+name(ctx)+" | "+p["style"]+" | ban command: "+p["ban"])
        say("/ot os list | help [command] | style atheme/anope | banname AKILL/KLINE | <service command>")
        return
    action=args[0].lower()
    if action in {"identify","login","register","pass","password","setpass","sendpass","resetpass","raw","inject"}:
        raise ValueError("Credential and raw relay commands are not accepted by OperTools.")
    if action in ("style","banname"):
        if len(args)==1:
            say(name(ctx)+": "+p["style"]+" / "+p["ban"]);return
        if len(args)!=2:
            raise ValueError("Specify one style or ban command.")
        new=dict(p)
        if action=="style":
            if args[1].lower() not in ("atheme","anope"):
                raise ValueError("Use atheme or anope.")
            new["style"]=args[1].lower()
        else:
            if args[1].upper() not in ("AKILL","KLINE"):
                raise ValueError("Use AKILL or KLINE.")
            new["ban"]=args[1].upper()
        if len(SETTINGS["services"])>=128 and name(ctx).casefold() not in SETTINGS["services"]:
            raise ValueError("Service profiles limit reached.")
        SETTINGS["services"][name(ctx).casefold()]=new
        save_settings()
        say(name(ctx)+": "+new["style"]+" / "+new["ban"]+"; verify HELP on that network.")
        return
    if action=="list":
        if len(args)>2 or (len(args)==2 and args[1].lower()!="full"):
            raise ValueError("Use /ot os list [full].")
        if len(args)==2 and p["style"]=="anope":
            raise ValueError("FULL is an Atheme option; check /ot os help AKILL on this network.")
        ctx.command("MSG OperServ "+p["ban"]+" LIST"+(" FULL" if len(args)==2 else ""))
        return
    if action=="help":
        if len(args)>2 or (len(args)==2 and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,29}",args[1])):
            raise ValueError("Use /ot os help [command].")
        ctx.command("MSG OperServ HELP"+(" "+args[1].upper() if len(args)==2 else ""))
        return
    # General service actions are always drafts, including uppercase and
    # network-specific aliases. No raw IRCd command fallback.
    if any(not mask_token(x) for x in args):
        raise ValueError("Invalid service command argument.")
    put_draft(ctx, "/msg OperServ "+" ".join(args))


def draft(ctx, action, args):
    """Use the services layer rather than direct privileged IRCd commands."""
    ch_actions = ("kick", "ban", "kickban", "op", "deop", "voice", "devoice", "quiet", "unquiet")
    if action in ch_actions + ("kill", "kline", "akill") and len(args) != 1:
        raise ValueError("Specify exactly one nickname or target.")
    if action in ("unkline","unakill","jupe","sqline","sgline","unsqline","unsgline") and len(args)>1:
        raise ValueError("Specify at most one target.")
    if action in ch_actions:
        ch = require_channel(ctx)
        nick = args[0] if args else ""
        if not valid_nick(nick):
            raise ValueError("Specify one nickname.")
        if action in ("op","deop","voice","devoice"):
            mode={"op":"+o","deop":"-o","voice":"+v","devoice":"-v"}[action]
            command=f"/msg OperServ MODE {ch} {mode} {nick}"
        else:
            # Standard Atheme has individual channel actions in ChanServ,
            # not OperServ. Do not substitute mass CLEARCHAN or raw IRCd.
            command=f"/msg ChanServ {action.upper()} {ch} {nick}"
            if action in ("kick","kickban"):
                command+=" "
    elif action in ("kline","akill"):
        command=ban_add(ctx,args[0] if args else "")
    elif action in ("unkline","unakill"):
        target=args[0] if args else ""
        if target and not (mask_token(target) and (target.isdigit() or "@" in target)):
            raise ValueError("Specify a user@host mask or a single AKILL list number.")
        command="/msg OperServ "+service_profile(ctx)["ban"]+" DEL "+target
    elif action=="kill":
        target=args[0] if args else ""
        if not valid_nick(target):
            raise ValueError("Specify one nickname.")
        if service_profile(ctx)["style"]=="anope":
            command=f"/msg OperServ KILL {target} "
        else:
            # Atheme's standard 7.2 configuration has no individual
            # OperServ KILL command. Check actual network support first.
            command="/msg OperServ HELP KILL"
            say("Standard Atheme does not provide a single-user OperServ KILL. Check HELP; never substitute CLEARCHAN.")
    elif action in ("connect","squit","wallops"):
        # These are IRCd commands, not standard Atheme service equivalents.
        command="/msg OperServ HELP "+action.upper()
    elif action=="rehash":
        command="/msg OperServ REHASH"
        say("This rehashes Services, not the IRC daemon.")
    elif action=="jupe":
        host=args[0] if args else ""
        if host and not SERVER.fullmatch(host):
            raise ValueError("Specify a server name.")
        command="/msg OperServ JUPE "+host+" "
    elif action in ("sqline","sgline"):
        if service_profile(ctx)["style"]!="atheme":
            command="/msg OperServ HELP "+action.upper()
        else:
            target=args[0] if args else ""
            if target and not mask_token(target):
                raise ValueError("Specify a single target.")
            command=f"/msg OperServ {action.upper()} ADD {target} !T 10 " if target else f"/msg OperServ {action.upper()} ADD "
    elif action in ("unsqline","unsgline"):
        target=args[0] if args else ""
        if target and not mask_token(target):
            raise ValueError("Specify a mask or list number.")
        command=f"/msg OperServ {action[2:].upper()} DEL {target}"
    elif action in ("nickserv","chanserv","operserv","hostserv","memoserv","groupserv"):
        command="/msg "+action.capitalize()+" HELP"
    elif action=="chaninfo":
        command="/msg ChanServ INFO "+require_channel(ctx)
    elif action=="mode":
        command="/msg OperServ MODE "+require_channel(ctx)+" "
    else:
        raise ValueError("Unknown draft action. See /ot help.")
    put_draft(ctx, command)


class TitleParser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.inside = False
        self.parts = []
    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self.inside = True
    def handle_endtag(self, tag):
        if tag == "title":
            self.inside = False
    def handle_data(self, data):
        if self.inside and sum(map(len, self.parts)) < 500:
            self.parts.append(data)


def title_worker(url, ident):
    result = ""
    conn = None
    try:
        u = get_url_info(url)
        if not u or u.scheme.lower() != "https" or u.port not in (None, 443):
            raise ValueError("Preview requires HTTPS on port 443.")
        host = u.hostname.encode("idna").decode("ascii")
        answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        ips = list(dict.fromkeys(r[4][0] for r in answers))
        if not ips:
            raise ValueError("No address returned.")
        # Resolve once and pin the socket to a public address; no redirects,
        # proxies, cookies or application credentials.
        for value in ips:
            ip = ipaddress.ip_address(value)
            if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
                raise ValueError("Private or non-public destination blocked.")
        pinned = ips[0]
        class PinnedHTTPS(http.client.HTTPSConnection):
            def connect(self):
                sock = socket.create_connection((pinned, 443), timeout=self.timeout)
                try:
                    self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
                except BaseException:
                    sock.close()
                    raise
        conn = PinnedHTTPS(host, 443, timeout=5, context=ssl.create_default_context())
        path = urllib.parse.quote(u.path or "/", safe="/%:@!$&'()*+,;=-._~")
        if u.query:
            path += "?" + urllib.parse.quote(u.query, safe="=&%/:?@!$'()*+,;~-._")
        conn.request("GET", path, headers={"User-Agent":"HexChat OperTools/1.0",
                                              "Accept":"text/html","Accept-Encoding":"identity",
                                              "Connection":"close"})
        res = conn.getresponse()
        if res.status != 200:
            raise ValueError(f"HTTP {res.status}; redirects are not followed.")
        if "text/html" not in res.getheader("Content-Type", "").lower():
            raise ValueError("Not HTML.")
        parser = TitleParser()
        parser.feed(res.read(65536).decode("utf-8", "replace"))
        title = clean(" ".join(" ".join(parser.parts).split()), 160)
        result = f"URL {ident} | {host} | {title or 'No title found in first 64 KiB'}"
    except (OSError, ValueError, UnicodeError, http.client.HTTPException) as exc:
        # Error class only for network failures; don't expose URLs/tokens.
        result = f"URL {ident} | preview unavailable: " + (clean(str(exc),150) if isinstance(exc,ValueError) else type(exc).__name__)
    except Exception:
        result = f"URL {ident} | preview unavailable"
    finally:
        if conn:
            conn.close()
        try:
            RESULTS.put_nowait(result)
        except queue.Full:
            pass


def tick(ignored):
    global BUSY
    if not ALIVE:
        return False
    try:
        result = RESULTS.get_nowait()
    except queue.Empty:
        return True
    BUSY = False
    say(result)
    return True


def help_text():
    for line in (
        "/ot rebuild | status | show <notices|highlights|watch> | recent <notices|highlights|watch>",
        "/ot watch add [#channel] | watch remove [#channel] | watch list",
        "/ot notices on/off | highlights on/off | urls on/off",
        "/ot whois <nick> | trace [nick] | stats <one letter> | links | lusers",
        "/ot draft <kick|ban|kickban|op|deop|voice|devoice|quiet|unquiet> <nick>",
        "/ot os list [full] | help [command] | style atheme/anope | banname AKILL/KLINE",
        "/ot os <service command and args> (draft only) | draft <kline|unkline|sqline|sgline|jupe|rehash> [target]",
        "/ot draft <kill|connect|squit|wallops> checks service support; no raw IRCd actions",
        "/ot draft <nickserv|chanserv|operserv|hostserv|memoserv|groupserv|chaninfo>",
        "/ot urls | urlinfo <id> | open <id> | preview <id> (explicit HTTPS request only)",
        "All moderation drafts require review and Enter. No auto enforcement or password collection.",
    ):
        say(line)


def ot(word, eol, ignored):
    global BUSY
    try:
        args = list(word[1:])
        action = args.pop(0).lower() if args else "help"
        ctx = hexchat.get_context()
        if action == "help":
            help_text()
        elif action == "rebuild":
            create_menus()
            say("Rebuilt OperTools menus.")
        elif action == "status":
            status()
        elif action in ("show", "recent"):
            kind = args[0].lower() if args else ""
            if kind not in LABELS:
                raise ValueError("Choose notices, highlights or watch.")
            if action == "show":
                target = monitor_ctx(ctx, kind)
                if target:
                    target.command("GUI FOCUS")
                else:
                    raise ValueError("Select an IRC server tab first.")
            else:
                for stamp, line in list(HISTORY[kind])[-10:]:
                    say(stamp + " " + line)
                if not HISTORY[kind]:
                    say("No events recorded yet.")
        elif action == "watch":
            op = args.pop(0).lower() if args else "list"
            if op == "list":
                say("Watched channels: " + (", ".join(n + "/" + c for n,c in SETTINGS["watch"]) or "none"))
            elif op in ("add", "remove"):
                ch = args[0] if args else require_channel(ctx)
                if not CHANNEL.fullmatch(ch) or not info(ctx, "server") or name(ctx) == "local":
                    raise ValueError("Select a connected network and specify a channel.")
                old = [x for x in SETTINGS["watch"] if not (x[0].casefold()==name(ctx).casefold() and eq(x[1],ch))]
                if op == "add":
                    if len(old) >= 128:
                        raise ValueError("Watch list full.")
                    old.append([name(ctx), ch])
                SETTINGS["watch"] = old
                save_settings()
                say(f"{op}: {name(ctx)}/{ch}")
            else:
                raise ValueError("Use watch add/remove/list.")
        elif action in ("notices","highlights","urls") and args:
            if args[0].lower() not in ("on","off"):
                raise ValueError("Use on or off.")
            SETTINGS[action] = args[0].lower() == "on"
            save_settings()
            say(action + ": " + args[0].lower())
        elif action == "urls":
            if not LINKS:
                say("No URLs captured; add a watched channel first.")
            for ident,url,net,ch in list(LINKS)[-10:]:
                u = get_url_info(url)
                if u:
                    display = urllib.parse.urlunsplit((u.scheme, u.netloc, u.path, "", ""))
                    display += " [query/fragment hidden]" if u.query or u.fragment else ""
                else:
                    display = "(invalid URL)"
                say(f"{ident} | {net}/{ch} | {clean(display,180)}")
        elif action in ("urlinfo", "open", "preview"):
            if len(args) != 1 or not args[0].isdigit():
                raise ValueError("Specify a URL ID from /ot urls.")
            ident = int(args[0])
            match = next((x for x in LINKS if x[0] == ident), None)
            if not match:
                raise ValueError("URL no longer in the recent list.")
            url = match[1]
            u = get_url_info(url)
            if u is None:
                raise ValueError("Invalid URL.")
            if action == "urlinfo":
                say(f"{ident} | {u.scheme} | {u.hostname} | port {u.port or (443 if u.scheme=='https' else 80)} | query present: {'yes' if u.query else 'no'}")
            elif action == "open":
                webbrowser.open(url, new=2)
                say("Opening selected URL in the system browser.")
            else:
                if BUSY:
                    raise ValueError("A preview request is already running.")
                if u.scheme != "https" or u.port not in (None,443):
                    raise ValueError("Preview supports only public HTTPS on port 443.")
                BUSY = True
                say("Requesting title from the selected website; this exposes your public IP to it.")
                threading.Thread(target=title_worker,args=(url,ident),daemon=True).start()
        elif action in ("whois","trace","stats","links","lusers"):
            if not info(ctx, "server"):
                raise ValueError("Select a connected IRC server.")
            if action == "whois":
                if len(args)!=1 or not valid_nick(args[0]):
                    raise ValueError("Use /ot whois <nick>.")
                command = "QUOTE WHOIS "+args[0]
            elif action == "trace":
                if len(args)>1 or (args and not valid_nick(args[0]) and not SERVER.fullmatch(args[0])):
                    raise ValueError("Use /ot trace [nick or server].")
                command = "QUOTE TRACE"+(" "+args[0] if args else "")
            elif action == "stats":
                if len(args)!=1 or not re.fullmatch(r"[A-Za-z]",args[0]):
                    raise ValueError("Use /ot stats <one letter>.")
                command = "QUOTE STATS "+args[0]
            else:
                command = "QUOTE "+action.upper()
            ctx.command(command)
        elif action == "os":
            os_command(ctx,args)
        elif action == "draft":
            if not args:
                raise ValueError("Use /ot draft <action> [target].")
            draft(ctx, args.pop(0).lower(), args)
        else:
            raise ValueError("Unknown command. Try /ot help.")
    except ValueError as exc:
        say(str(exc))
    except Exception:
        say("Operation could not be completed. Check the active network/context.")
    return hexchat.EAT_ALL


MENU_ROOTS = ["OperTools", "$NICK/OperTools", "$TAB/OperTools"]
def menu(path, command=None):
    hexchat.command('MENU ADD "' + path + '"' + (' "'+command+'"' if command else ""))
def create_menus():
    for root in MENU_ROOTS:
        hexchat.command('MENU DEL "'+root+'"')
        menu(root)
    for label, cmd in (("Network status","OT status"),("Server notices","OT show notices"),
                       ("Highlights","OT show highlights"),("Watched channels","OT show watch"),
                       ("Recent URLs","OT urls"),("Help","OT help")):
        menu("OperTools/"+label,cmd)
    for submenu in ("Diagnostics","OperServ","Services"):
        menu("OperTools/"+submenu)
    for label,cmd in (("STATS u","OT stats u"),("STATS l","OT stats l"),
                      ("TRACE","OT trace"),("LINKS","OT links"),("LUSERS","OT lusers")):
        menu("OperTools/Diagnostics/"+label,cmd)
    for label,cmd in (
        ("Network bans (AKILL/KLINE)","OT os list"),
        ("Network bans with reasons","OT os list full"),
        ("Remove network ban draft","OT draft unkline"),
        ("SQLINE list draft","OT os SQLINE LIST"),
        ("SQLINE add draft","OT draft sqline"),
        ("SQLINE remove draft","OT draft unsqline"),
        ("SGLINE list draft","OT os SGLINE LIST"),
        ("SGLINE add draft","OT draft sgline"),
        ("SGLINE remove draft","OT draft unsgline"),
        ("Channel MODE draft","OT draft mode"),
        ("Services INFO draft","OT os INFO"),
        ("Services UPTIME draft","OT os UPTIME"),
        ("SOPER LIST draft","OT os SOPER LIST"),
        ("SPECS draft","OT os SPECS"),
        ("MODLIST draft","OT os MODLIST"),
        ("Services REHASH draft","OT draft rehash"),
        ("JUPE draft","OT draft jupe"),
        ("OperServ HELP","OT os help"),
        ("KILL command help","OT os help KILL"),
        ("CONNECT command help","OT os help CONNECT"),
        ("SQUIT command help","OT os help SQUIT")):
        menu("OperTools/OperServ/"+label,cmd)
    for service in ("NickServ","ChanServ","OperServ","HostServ","MemoServ","GroupServ"):
        menu("OperTools/Services/"+service+" help","OT draft "+service.lower())
    menu("OperTools/Services/Channel INFO","OT draft chaninfo")
    for label,cmd in (("WHOIS","OT whois %a"),("TRACE","OT trace %a"),
                       ("Kick draft","OT draft kick %a"),("Ban draft","OT draft ban %a"),
                       ("Kickban draft","OT draft kickban %a"),("Op draft","OT draft op %a"),
                       ("Deop draft","OT draft deop %a"),("Voice draft","OT draft voice %a"),
                       ("Devoice draft","OT draft devoice %a"),("Quiet draft","OT draft quiet %a"),
                       ("AKILL / KLINE draft","OT draft kline %a"),("OperServ KILL support/draft","OT draft kill %a")):
        menu("$NICK/OperTools/"+label,cmd)
    menu("$TAB/OperTools/Watch this channel","OT watch add")
    menu("$TAB/OperTools/Stop watching this channel","OT watch remove")
    menu("$TAB/OperTools/Channel INFO draft","OT draft chaninfo")


def unload(ignored):
    global ALIVE
    ALIVE = False
    for root in MENU_ROOTS:
        hexchat.command('MENU DEL "'+root+'"')
    say("Unloaded.")


load_settings()
hexchat.hook_command("OT", ot, help="/OT help - operator tools and local monitors")
for event in ("PRIVMSG","NOTICE","WALLOPS","OPERWALL","LOCOPS","JOIN","PART","MODE","KICK"):
    hexchat.hook_server(event, incoming, userdata=event)
for command in ("","SAY","ME"):
    hexchat.hook_command(command,guard,priority=hexchat.PRI_HIGHEST)
hexchat.hook_timer(500,tick)
hexchat.hook_unload(unload)
create_menus()
say("Loaded v"+__module_version__+". Services-first moderation. Type /ot help. No automatic moderation or URL requests.")
