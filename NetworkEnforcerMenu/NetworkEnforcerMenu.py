"""NetworkEnforcer Menu — HexChat Python 3 plugin for NetworkEnforcer 1.0.0.

Install in ~/.config/hexchat/addons and load using /py load <path>.
Requests are sent privately to the explicitly configured bot and network.
Read-only queries and emergency stop are immediate; all other changes are
editable local drafts. The bot's own authorization and confirmation still apply.
No credentials are requested or saved. /ENFORCERMENU help displays local help.
"""
import json
import re
import string
from collections import namedtuple
import hexchat

__module_name__ = "NetworkEnforcer Menu"
__module_version__ = "1.0.0"
__module_description__ = "Configurable operator menu for the NetworkEnforcer Limnoria plugin"

ROOT = "NetworkEnforcer"
NICKROOT = "$NICK/NetworkEnforcer"
PREF = "networkenforcermenu_profile_v1"
ACTION = namedtuple("Action", "group label wire fields immediate")
ACTIONS = {}
NICK = r"[A-Za-z_\[\]\\`^{}|][A-Za-z0-9_\[\]\\`^{}|\-]{0,30}"
MASK = r"(?:\*|[^\s@!,/:*?]+)@[^\s@!,/*?]+"
IDENTITY = r"(?:account|nick|host|mask):[^\s,]+"
CHANNEL = r"#[^\s,\x07:]+"
KEYS = ("cross_messages", "cross_repeat", "connect_burst", "confirmed_threshold",
        "review_window_days", "blacklist_minutes")
CATEGORIES = ("flood", "repeat", "cross", "spam", "join", "connection")
FORBIDDEN = set("PASS OPER AUTHENTICATE WEBIRC CAP QUIT PRIVMSG NOTICE RAW INJECT "
                "IDENTIFY LOGIN REGISTER SETPASS SENDPASS RESETPASS SET CERT".split())

def add(key, group, label, wire, fields=(), immediate=False):
    ACTIONS[key] = ACTION(group, label, wire, tuple(fields), immediate)

# field names describe the input order; final free-text fields consume the rest.
for key, label, wire in (
    ("status", "Bot status", "status"), ("stats", "Incident statistics", "stats"),
    ("incidents", "Latest incidents", "incidents"), ("results", "Action results", "results"),
    ("offenders", "Confirmed offenders", "offenders"), ("database", "Database status", "database status"),
    ("today", "Report - today (UTC)", "report today"), ("weekly", "Report - 7 days", "report weekly"),
    ("monthly", "Report - 30 days", "report monthly"), ("whoami", "My enforcer role", "operator whoami"),
    ("help", "Bot command help", "help"),
):
    add(key, "Status and reports", label, wire, immediate=True)
add("history", "Status and reports", "History for nickname...", "history {}", ("nick",))
add("result", "Status and reports", "Evidence for action...", "result {}", ("id",))
add("results_page", "Status and reports", "Results by offset...", "results {}", ("offset",))
add("offenders_page", "Status and reports", "Offenders by offset...", "offenders {}", ("offset",))
add("success", "Status and reports", "Record verified success...", "action result {} success", ("id",))
add("failed", "Status and reports", "Record verified failure...", "action result {} failed", ("id",))

for key, label, wire, fields in (
    ("kill", "KILL nickname...", "kill {} {}", ("nick", "reason")),
    ("kline", "Temporary KLINE...", "kline {} {} {}", ("mask", "minutes", "reason")),
    ("unkline", "Remove KLINE...", "unkline {}", ("mask",)),
    ("akill", "Temporary AKILL (OperServ)...", "akill {} {} {}", ("target", "duration", "reason")),
    ("unakill", "Remove AKILL...", "unakill {}", ("entry",)),
    ("xline", "XLINE realname pattern...", "xline {} {}", ("pattern", "reason")),
    ("resv", "RESV nickname or channel...", "resv {} {}", ("reservation", "reason")),
    ("forcejoin", "FORCEJOIN...", "forcejoin {} {}", ("nick", "channel")),
    ("forcepart", "FORCEPART...", "forcepart {} {}", ("nick", "channel")),
    ("wallops", "WALLOPS announcement...", "wallops {}", ("message",)),
    ("global", "GLOBAL announcement...", "global {}", ("message",)),
    ("confirm", "Enter bot confirmation token...", "confirm {}", ("token",)),
):
    add(key, "Operator actions", label, wire, fields)
add("akilllist", "Operator actions", "AKILL list (OperServ)", "akilllist", immediate=True)

for name in ("whitelist", "blacklist"):
    group = name.capitalize()
    add(name+"_list", group, "List entries", name+" list", immediate=True)
    add(name+"_page", group, "List by offset...", name+" list {}", ("offset",))
    add(name+"_check", group, "Check identity...", name+" check {}", ("identity",))
    add(name+"_add", group, "Add identity...", name+" add {} {}", ("identity", "reason"))
    add(name+"_remove", group, "Remove identity...", name+" remove {}", ("identity",))
add("spam_list", "Spam rules", "List literal phrases", "spam list", immediate=True)
add("spam_add", "Spam rules", "Add literal phrase...", "spam add {}", ("phrase",))
add("spam_remove", "Spam rules", "Remove literal phrase...", "spam remove {}", ("phrase",))

add("review_list", "Incident review", "Pending reviews", "review list", immediate=True)
add("review_page", "Incident review", "Reviews by offset...", "review list {}", ("offset",))
add("review_confirm", "Incident review", "Confirm violation...", "review confirm {}", ("id",))
add("review_dismiss", "Incident review", "Dismiss false positive...", "review dismiss {}", ("id",))
add("policy_list", "Detection policy", "Show thresholds", "policy list", immediate=True)
add("policy_show", "Detection policy", "Response actions", "policy show", immediate=True)
for key in KEYS:
    add("threshold_"+key, "Detection policy/Thresholds", key.replace("_", " ")+"...",
        "policy set "+key+" {}", ("positive",))
for cat in CATEGORIES:
    for response in ("alert", "warn", "kill"):
        if response == "warn" and cat == "connection":
            continue
        if response == "kill" and cat not in ("flood", "repeat"):
            continue
        add("policy_"+cat+"_"+response, "Detection policy/"+cat.capitalize(),
            {"alert":"Alert only", "warn":"Warn", "kill":"Enable reviewed-account KILL"}[response],
            "policy "+cat+" "+response)

add("channels", "Channel policy", "List channel rules", "channels", immediate=True)
add("channels_page", "Channel policy", "Rules by offset...", "channels {}", ("offset",))
add("channel_show", "Channel policy", "Inspect channel...", "channel {}", ("channel",))
for mode in ("monitor", "ignore", "enforce"):
    add("channel_"+mode, "Channel policy", mode.capitalize()+" channel...", "channel {} "+mode, ("channel",))
for mode in ("monitor", "paused", "enforce"):
    add("mode_"+mode, "Global mode", mode.capitalize(), "mode "+mode)
add("stop_state", "Emergency", "Emergency stop status", "emergency status", immediate=True)
add("stop", "Emergency", "STOP enforcement now", "emergency stop", immediate=True)
add("resume", "Emergency", "Resume in monitor mode", "emergency resume")

add("staff_list", "Staff access", "List delegated accounts", "operator list", immediate=True)
add("staff_page", "Staff access", "List by offset...", "operator list {}", ("offset",))
add("staff_info", "Staff access", "Inspect account...", "operator info {}", ("account",))
for role in ("observer", "operator", "administrator"):
    add("staff_"+role, "Staff access/Grant role", role.capitalize()+"...", "operator add {} "+role, ("account",))
add("staff_remove", "Staff access", "Revoke account...", "operator remove {}", ("account",))
for service in ("ircd", "operserv", "nickserv", "chanserv"):
    add("console_"+service, "Advanced owner console", service+" command...", service+" {}", ("console",))

def say(text):
    hexchat.prnt("[NetworkEnforcer Menu] "+text)

def network():
    return (hexchat.get_info("network") or "").strip()

def valid_profile(data):
    if not isinstance(data, dict) or set(data) != {"network", "bot", "prefix", "channel"}:
        return False
    if not all(isinstance(value, str) for value in data.values()):
        return False
    net, bot, prefix, channel = (data[key] for key in ("network", "bot", "prefix", "channel"))
    allowed_prefix = set(string.punctuation) - set(("\"","'","\\"))
    if any(ord(c)<32 or ord(c)==127 for value in data.values() for c in value):
        return False
    return bool(0<len(net)<=128 and net==net.strip() and re.fullmatch(NICK, bot)
                and 1<=len(prefix)<=4 and all(c in allowed_prefix for c in prefix)
                and (channel=="-" or (len(channel)<=100 and re.fullmatch(CHANNEL, channel))))

def profile():
    raw = hexchat.get_pluginpref(PREF)
    try:
        data = json.loads(raw) if isinstance(raw, str) else None
    except (ValueError, TypeError):
        return None
    return data if valid_profile(data) else None

def permitted():
    data = profile()
    if not data:
        say("Not configured. On the intended network run /ENFORCERMENU setup <bot> <prefix> <#alerts or ->.")
        return None
    if not hexchat.get_info("server") or not network() or network().casefold() != data["network"].casefold():
        say("Blocked: switch to the configured network: "+data["network"]+".")
        return None
    return data

def clean(text):
    if any(ord(c)<32 or ord(c)==127 for c in text):
        raise ValueError("Control characters are not allowed.")
    return text.strip()

def validate(field, value):
    value = clean(value)
    if not value or re.fullmatch(r"<[^>]+>", value):
        raise ValueError("Replace <"+field+"> with a real value.")
    regex = {
        "nick": NICK, "mask": MASK, "identity": IDENTITY, "channel": CHANNEL,
        "account": r"account:[^\s,]+", "target": "(?:"+NICK+"|"+MASK+")",
        "entry": "(?:"+MASK+r"|[1-9][0-9]*)",
        "reservation": "(?:"+NICK+"|"+CHANNEL+")",
        "duration": r"[1-9][0-9]{0,4}[mhdw]?",
        "token": r"[A-Fa-f0-9]{8}", "id": r"#?[1-9][0-9]*",
        "offset": r"[0-9]+", "positive": r"[1-9][0-9]*",
        "minutes": r"[1-9][0-9]{0,4}", "pattern": r"\S+",
    }
    if field in regex and not re.fullmatch(regex[field], value):
        raise ValueError("Invalid "+field+".")
    if field == "minutes" and not 1<=int(value)<=10080:
        raise ValueError("KLINE duration must be 1–10080 minutes.")
    if field == "phrase" and not 4<=len(value)<=120:
        raise ValueError("Spam phrase must contain 4–120 characters.")
    if field == "console":
        command = value.split()[0]
        if not re.fullmatch(r"[A-Za-z]+", command) or command.upper() in FORBIDDEN:
            raise ValueError("Invalid or credential/relay command. Do not enter passwords.")
    return value

FREE = {"reason", "phrase", "message", "console"}

def render(action, tail):
    tail = clean(tail)
    values = []
    for field in action.fields:
        if field in FREE:
            item, tail = tail, ""
        else:
            parts = tail.split(None, 1)
            item = parts[0] if parts else ""
            tail = parts[1] if len(parts)>1 else ""
        values.append(validate(field, item))
    if tail:
        raise ValueError("Too many arguments.")
    body = action.wire.format(*values)
    if len(body.encode("utf-8"))>350:
        raise ValueError("Command is too long.")
    return body

def send(body):
    data = permitted()
    if data:
        # No direct IRC operator commands or channel broadcasts from HexChat.
        hexchat.command("MSG "+data["bot"]+" "+data["prefix"]+"enforcer "+body)
        say("Request sent privately to "+data["bot"]+"; check the bot reply for outcome.")

def choose(key, selected=None):
    if not permitted():
        return
    action = ACTIONS[key]
    if selected is not None:
        # %a invokes the nick-menu command once for the entire selection.
        # Reject multiple selections and never perform bulk actions.
        selected = validate("nick", selected)
        if not action.fields or action.fields[0] not in ("nick", "target"):
            raise ValueError("This action does not accept a selected nickname.")
    if action.immediate and not action.fields:
        send(render(action, ""))
        return
    if hexchat.get_info("inputbox"):
        say("Input box already contains text. Finish or clear it before opening a draft.")
        return
    args = ["<"+f+">" for f in action.fields]
    if selected is not None:
        args[0] = selected
    draft = "/ENFORCERMENU run "+key+(" "+" ".join(args) if args else "")
    hexchat.command("SETTEXT "+draft)
    say("Review the draft, replace placeholders, then press Enter. The bot may require a separate confirmation token.")

def dispatch(word, word_eol, userdata):
    try:
        sub = word[1].casefold() if len(word)>1 else "help"
        if len(word)<2:
            say("No action argument received. If you clicked a menu item, run /ENFORCERMENU rebuild.")
        if sub == "help":
            say("Use the NetworkEnforcer menu or right-click a nickname. "
                "/ENFORCERMENU setup <bot> <prefix> <#alerts or -> | settings | reset | rebuild | choose <action> | run <action> [args].")
            say("All requests are private; no password storage or automatic confirmation.")
        elif sub == "settings":
            data = profile()
            say("Version: "+__module_version__+" | Current network: "+(network() or "(none)"))
            if data:
                say("Configured network: "+data["network"]+" | Bot: "+data["bot"]+
                    " | Prefix: "+data["prefix"]+" | Alerts: "+data["channel"])
            else:
                say("No valid profile; operator requests disabled.")
        elif sub == "setup":
            if len(word)!=5 or not network() or not hexchat.get_info("server"):
                raise ValueError("On the intended connected network: /ENFORCERMENU setup <bot> <prefix> <#alerts or ->")
            data = dict(network=network(), bot=word[2], prefix=word[3], channel=word[4])
            if not valid_profile(data):
                raise ValueError("Invalid bot nickname, prefix, network name or alert channel.")
            encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            if len(encoded.encode("utf-8"))>450:
                raise ValueError("Profile is too long.")
            if not hexchat.set_pluginpref(PREF, encoded) or profile() != data:
                raise ValueError("Could not save and verify profile.")
            say("Configured "+data["bot"]+" on network "+data["network"]+". Verify this is the intended IRC network.")
        elif sub == "rebuild":
            build_menu()
            say("Rebuilt "+str(len(ACTIONS))+" actions (v"+__module_version__+").")
        elif sub == "reset":
            hexchat.del_pluginpref(PREF)
            if profile() is not None:
                raise ValueError("Could not clear profile.")
            say("Profile cleared. Operator requests disabled.")
        elif sub in ("choose", "nick", "run"):
            if len(word)<3 or word[2] not in ACTIONS:
                raise ValueError("Unknown menu action.")
            key = word[2]
            tail = word_eol[3] if len(word_eol)>3 else ""
            if sub == "run":
                if permitted():
                    send(render(ACTIONS[key], tail))
            elif sub == "nick":
                choose(key, tail)
            else:
                if tail:
                    raise ValueError("Unexpected menu argument.")
                choose(key)
        elif sub == "query":
            data = permitted()
            if data:
                hexchat.command("QUERY "+data["bot"])
        elif sub == "alerts":
            data = permitted()
            if data and data["channel"]!="-":
                hexchat.command("JOIN "+data["channel"])
            elif data:
                say("No alert channel configured.")
        else:
            raise ValueError("Unknown command. Use /ENFORCERMENU help.")
    except (ValueError, KeyError) as err:
        say(str(err))
    return hexchat.EAT_ALL

def menu_add(path, command=None):
    # HexChat MENU expects the entire callback to be one quoted argument.
    hexchat.command('MENU ADD "'+path+'"'+(' "'+command+'"' if command else ''))

def clear_menu():
    # HexChat's menu_add retains the command of an existing path.
    # Delete our menu roots before rebuilding, including all descendants.
    hexchat.command('MENU DEL "'+NICKROOT+'"')
    hexchat.command('MENU DEL "'+ROOT+'"')

def build_menu():
    clear_menu()
    menu_add(ROOT)
    menu_add(ROOT+"/Open bot private chat", "ENFORCERMENU query")
    menu_add(ROOT+"/Join configured alert channel", "ENFORCERMENU alerts")
    groups = set()
    for key, action in ACTIONS.items():
        parent = ROOT
        for part in action.group.split("/"):
            parent += "/"+part
            if parent not in groups:
                menu_add(parent)
                groups.add(parent)
        menu_add(parent+"/"+action.label, "ENFORCERMENU choose "+key)
    menu_add(ROOT+"/Local settings", "ENFORCERMENU settings")
    menu_add(ROOT+"/Menu help", "ENFORCERMENU help")
    menu_add(NICKROOT)
    for key, label in (("history", "View history..."), ("kill", "Draft KILL..."),
                       ("akill", "Draft temporary AKILL..."), ("forcejoin", "Draft FORCEJOIN..."),
                       ("forcepart", "Draft FORCEPART...")):
        menu_add(NICKROOT+"/"+label, "ENFORCERMENU nick "+key+" %a")

def unload(userdata):
    clear_menu()
    say("Unloaded.")

hexchat.hook_command("ENFORCERMENU", dispatch, help="/ENFORCERMENU help")
hexchat.hook_unload(unload)
build_menu()
say("Loaded v"+__module_version__+". Open the NetworkEnforcer menu. /ENFORCERMENU settings")
