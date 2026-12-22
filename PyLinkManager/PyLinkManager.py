"""Configurable HexChat Python 3 PyLink relay manager.

Derived from the original draft-only relay manager. All menu actions prepare
editable drafts; only pressing Enter on a validated /PYLINKMANAGER send
command submits a private request to the configured bot.
"""
import hashlib
import json
import re
import hexchat

__module_name__ = "PyLink Manager"
__module_version__ = "1.0.0"
__module_description__ = "Two configurable PyLink operator menus with reviewable commands"

ROOT = "PyLink Manager"
PREF = "pylinkmanager_profile_v1_"
SLOTS = ("1", "2")
COMMON = """autoconnect chandesc claim clearqueue create delink destroy disconnect echo forcetag
help identify link linkacl linked list load loglevel logout mkpasswd modedelta purge rehash
reload reloadproto remote rpm save showchan shownet showuser shutdown status unload version""".split()
EXTRA = "join msg nick part quit spawnclient".split()
RELAY = {
    "Create current channel relay": "create {channel}",
    "Link remote channel": "link <remote-network> <remote-channel> {channel}",
    "Link same channel name": "link <remote-network> {channel}",
    "Delink current channel": "delink {channel}",
    "Delink specific network": "delink {channel} <network>",
    "Destroy relay - review carefully": "destroy <home-network> <channel>",
    "List linked channels": "linked",
    "Linked channels by network": "linked <network>",
}
GENERAL = {
    "Help": "help",
    "Status": "status",
    "Version": "version",
    "Command list help": "help list",
    "Network details help": "help shownet",
    "Channel details help": "help showchan",
    "User details help": "help showuser",
    "Access control help": "help linkacl",
}
ACTIONS = {}
NICK = re.compile(r"[A-Za-z_\[\]\\`^{}|][A-Za-z0-9_\[\]\\`^{}|\-]{0,30}")
CHANNEL = re.compile(r"[#&+!][^\x00-\x20\x7f,<>:]{1,100}")
NETWORK_ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}")


def say(text):
    hexchat.prnt("[PyLink Manager] " + text)


def network():
    return (hexchat.get_info("network") or "").strip()


def valid_profile(data):
    return (isinstance(data, dict) and set(data) == {"network", "bot", "extra"}
            and isinstance(data["network"], str)
            and 0 < len(data["network"]) <= 128
            and data["network"] == data["network"].strip()
            and all(32 <= ord(c) != 127 for c in data["network"])
            and isinstance(data["bot"], str) and NICK.fullmatch(data["bot"]) is not None
            and isinstance(data["extra"], bool))


def profile(slot):
    if slot not in SLOTS:
        return None
    raw = hexchat.get_pluginpref(PREF + slot)
    try:
        data = json.loads(raw) if isinstance(raw, str) else None
    except (TypeError, ValueError):
        return None
    return data if valid_profile(data) else None


def permitted(slot):
    data = profile(slot)
    if data is None:
        raise ValueError("Bot slot " + slot + " is not configured. Use /PYLINKMANAGER setup.")
    if not hexchat.get_info("server") or network().casefold() != data["network"].casefold():
        raise ValueError("Switch to the configured network: " + data["network"] + ".")
    return data


def fingerprint(data):
    # Binds an existing draft to its profile, not a security credential.
    encoded = json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:12]


def check_body(body, data):
    if not body or len(body.encode("utf-8")) > 350 or any(ord(c)<32 or ord(c)==127 for c in body):
        raise ValueError("Missing, oversized or invalid command.")
    if "<" in body or ">" in body:
        raise ValueError("Replace all placeholders before sending.")
    parts = body.split()
    command, args = parts[0].lower(), parts[1:]
    ch = lambda value: CHANNEL.fullmatch(value) is not None
    net = lambda value: NETWORK_ID.fullmatch(value) is not None
    help_commands = COMMON + (EXTRA if data["extra"] else [])
    ok = False
    if command == "help":
        ok = not args or (len(args) == 1 and args[0].lower() in help_commands)
    elif command in ("status", "version"):
        ok = not args
    elif command == "linked":
        ok = not args or (len(args) == 1 and net(args[0]))
    elif command == "create":
        ok = len(args) == 1 and ch(args[0])
    elif command == "link":
        ok = len(args) in (2, 3) and net(args[0]) and all(ch(a) for a in args[1:])
    elif command == "delink":
        ok = len(args) in (1, 2) and ch(args[0]) and (len(args) == 1 or net(args[1]))
    elif command == "destroy":
        ok = ((len(args) == 1 and ch(args[0]))
              or (len(args) == 2 and net(args[0]) and ch(args[1])))
    if not ok:
        raise ValueError("Unsupported or malformed command. Use the menu and the bot's help.")
    return " ".join([command] + args)


def draft(action_id):
    if action_id not in ACTIONS:
        raise ValueError("Unknown menu action. Rebuild the menus.")
    slot, template = ACTIONS[action_id]
    data = permitted(slot)
    if hexchat.get_info("inputbox"):
        raise ValueError("Finish or clear the existing input before creating a draft.")
    current = hexchat.get_info("channel") or ""
    if not CHANNEL.fullmatch(current):
        current = "<local-channel>"
    line = "/PYLINKMANAGER send " + slot + " " + fingerprint(data) + " " + template.replace("{channel}", current)
    hexchat.command("SETTEXT " + line)
    say("Draft for " + data["bot"] + ": review the command, replace placeholders and press Enter when ready.")


def send(slot, stamp, body):
    data = permitted(slot)
    if stamp != fingerprint(data):
        raise ValueError("The profile changed; discard this draft and create a new one.")
    checked = check_body(body, data)
    hexchat.command("MSG " + data["bot"] + " " + checked)
    say("Request sent privately to " + data["bot"] + "; inspect the bot reply for the result.")


def dispatch(word, word_eol, userdata):
    try:
        sub = word[1].lower() if len(word) > 1 else "help"
        if sub == "help":
            say("/PYLINKMANAGER setup <1|2> <bot> [core|extended] | settings | rebuild | reset <1|2>")
            say("Configure each slot on the intended network. All menu actions create drafts.")
        elif sub == "settings":
            say("Version " + __module_version__ + " | Current network: " + (network() or "(none)"))
            for slot in SLOTS:
                data = profile(slot)
                say("Bot " + slot + ": " + (data["bot"] + " on " + data["network"] +
                    " (" + ("extended" if data["extra"] else "core") + ")" if data else "not configured"))
        elif sub == "setup":
            if len(word) not in (4, 5) or word[2] not in SLOTS or not network() or not hexchat.get_info("server"):
                raise ValueError("On the intended connected network: /PYLINKMANAGER setup <1|2> <bot> [core|extended]")
            mode = word[4].lower() if len(word) == 5 else "core"
            if mode not in ("core", "extended"):
                raise ValueError("Select core or extended.")
            data = dict(network=network(), bot=word[3], extra=mode == "extended")
            if not valid_profile(data):
                raise ValueError("Invalid bot nickname or network.")
            encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            if len(encoded.encode("utf-8")) > 450:
                raise ValueError("Profile is too long.")
            if not hexchat.set_pluginpref(PREF + word[2], encoded) or profile(word[2]) != data:
                raise ValueError("Could not save and verify profile.")
            build_menu()
            say("Configured bot " + word[2] + ": " + data["bot"] + " on " + data["network"] + ".")
        elif sub == "reset":
            if len(word) != 3 or word[2] not in SLOTS:
                raise ValueError("Use /PYLINKMANAGER reset <1|2>.")
            hexchat.del_pluginpref(PREF + word[2])
            if profile(word[2]) is not None:
                raise ValueError("Could not clear profile.")
            build_menu()
            say("Bot " + word[2] + " disabled.")
        elif sub == "rebuild":
            build_menu()
            say("Rebuilt PyLink menus.")
        elif sub == "draft":
            if len(word) != 3:
                raise ValueError("Invalid menu action.")
            draft(word[2])
        elif sub == "send":
            if len(word) < 5 or word[2] not in SLOTS:
                raise ValueError("Use a menu-generated draft.")
            send(word[2], word[3], word_eol[4])
        else:
            raise ValueError("Unknown command. Use /PYLINKMANAGER help.")
    except (ValueError, KeyError, IndexError) as err:
        say(str(err))
    return hexchat.EAT_ALL


def menu_add(path, callback=None):
    # Entire callback must be one MENU argument.
    hexchat.command('MENU ADD "' + path + '"' + (' "' + callback + '"' if callback else ''))


def add_group(path, slot, group_id, items):
    menu_add(path)
    for index, (label, template) in enumerate(items.items()):
        key = slot + "_" + group_id + "_" + str(index)
        ACTIONS[key] = (slot, template)
        menu_add(path + "/" + label, "PYLINKMANAGER draft " + key)


def clear_menu():
    hexchat.command('MENU DEL "' + ROOT + '"')


def build_menu():
    # Existing paths retain the previous callback in HexChat.
    clear_menu()
    ACTIONS.clear()
    menu_add(ROOT)
    for slot in SLOTS:
        data = profile(slot)
        base = ROOT + "/Bot " + slot + (" - " + data["bot"] if data else " - unconfigured")
        menu_add(base)
        add_group(base + "/Relay management", slot, "relay", RELAY)
        add_group(base + "/Information", slot, "info", GENERAL)
        supported = COMMON + (EXTRA if data and data["extra"] else [])
        add_group(base + "/Command help", slot, "help", {c: "help " + c for c in sorted(supported)})
    menu_add(ROOT + "/Settings", "PYLINKMANAGER settings")
    menu_add(ROOT + "/Setup help", "PYLINKMANAGER help")
    menu_add(ROOT + "/Rebuild menus", "PYLINKMANAGER rebuild")


def unload(_):
    clear_menu()
    say("Unloaded.")


hexchat.hook_command("PYLINKMANAGER", dispatch, help="/PYLINKMANAGER help")
hexchat.hook_unload(unload)
build_menu()
say("Loaded v" + __module_version__ + ". All menu actions create drafts; /PYLINKMANAGER help.")
