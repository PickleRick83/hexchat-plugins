# PyLink Manager 1.0.0

A generic HexChat Python 3 client plugin for administering two independently configured [PyLink](https://github.com/PyLink/PyLink) relay bots. Based on the original draft-only operator menu. Works with the existing NetworkEnforcer Menu plugin without requiring it.

Every relay or information menu item prepares an editable draft. No network request is sent merely by clicking an action. The two slots can point to different bots on the same IRC network or on distinct IRC networks.

## Features

- Create, link, delink and destroy relay channels, with current channel prefilled when available.
- List linked channels, optionally by network.
- Bot status, version, general help and 35 core command-help topics.
- Optional six extra client-oriented command-help topics for compatible bots.
- Two independent saved profiles, each containing the bot nickname, exact HexChat network label and core/extended help setting.
- Private command delivery, explicit draft review and validation.
- Blocks wrong-network sends, invalid profiles and drafts created before a profile change.
- Rebuilds its own menu on load to avoid stale callback arguments; preserves unrelated menus.

This is a client-side convenience tool, not a replacement for PyLink authorization or a relay service. Extra help topics are not direct client-control actions. No passwords, IRC operator credentials, service login details, server configuration or relay data are included or stored. Check that your IRC network permits relays and ask the network's operators before creating cross-network links. PyLink's upstream project is archived; fork support and available commands may differ.

## Install

You need HexChat with its Python 3 interface loaded, and a working PyLink bot with suitable permissions. No third-party Python dependencies.

Download [PyLinkManager.py](PyLinkManager.py) using GitHub's raw/download option. On a typical Linux installation:

```bash
mkdir -p ~/.config/hexchat/addons
cp ~/Downloads/PyLinkManager.py ~/.config/hexchat/addons/
```

Unload/remove any older PyLink Manager script before installing this version, then restart HexChat (or load the file from the plugin manager). The **PyLink Manager** menu appears in the menu bar.

## Configure the two bot slots

No bots or network names are configured in the source. On a connected tab of the network where the first bot operates:

```text
/PYLINKMANAGER setup 1 RelayBot core
```

On a connected tab where the second bot operates:

```text
/PYLINKMANAGER setup 2 OtherRelayBot extended
```

Use your actual bot nicknames. The active HexChat network label is saved, independently for each slot. Slot 2 is optional. Use `core` for standard help topics (default) or `extended` to include join, msg, nick, part, quit and spawnclient **help only**. Configuration does not change either bot's server settings or its permissions.

Use `/PYLINKMANAGER settings` to verify the profile, then select **PyLink Manager → Bot 1 - RelayBot → Information → Status**. On the intended network, review and submit the draft. Authenticate separately as required by your PyLink instance. Never put a password in a menu draft or publish it in your configuration.

The saved network label is a local selection guard, not cryptographic authentication. Do not reuse the same label for different networks; use verified TLS and confirm the bot's identity.

## Relay management

| Menu action | PyLink command |
| --- | --- |
| Create current channel | `create #local` |
| Link remote channel | `link remote-network #remote #local` |
| Link same channel name | `link remote-network #channel` |
| Delink current channel | `delink #local` |
| Delink specific network | `delink #local remote-network` |
| Destroy relay | `destroy home-network #channel` |
| List linked channels | `linked` |
| Filter linked channels | `linked remote-network` |

Use real PyLink network IDs, not necessarily the display names in HexChat. On a query tab, replace the local channel placeholder manually. Channel names with #, &, + or ! prefixes are supported by the client validator; the server decides which are valid.

These templates follow the upstream relay plugin's [create/link/delink/destroy/linked definitions](https://github.com/PyLink/PyLink/blob/master/plugins/relay.py). Actual permissions and command behavior are determined by the running instance. In particular, destroying a relay affects all its linked networks. Review destructive drafts carefully and read the bot's response. Do not attempt to bypass a remote network's relay policy.

The generated draft contains `/PYLINKMANAGER send`, a slot number, a short nonsecret profile fingerprint and the complete PyLink command. Leave the slot and fingerprint unchanged, replace angle-bracket placeholders, and press Enter. The bot receives the reviewed command as a private message. The menu does not send direct IDENTIFY, rehash, disconnect, shutdown or other administrative commands outside its explicit relay/information allowlist; their help topics are provided for reference.

## Local commands

| Command | Purpose |
| --- | --- |
| `/PYLINKMANAGER setup 1 RelayBot core` | Configure slot 1 on the current connected network |
| `/PYLINKMANAGER setup 2 OtherRelayBot extended` | Configure slot 2 |
| `/PYLINKMANAGER settings` | Show detected network and profiles |
| `/PYLINKMANAGER rebuild` | Remove/recreate manager's own menus |
| `/PYLINKMANAGER reset 1` | Clear and disable slot 1 |
| `/PYLINKMANAGER help` | Local help |

## Testing

From the repository root:

```bash
python3 -m unittest discover -s PyLinkManager/tests -v
python3 -m py_compile PyLinkManager/PyLinkManager.py
```

Eleven offline mock tests cover menu quoting, stale menu cleanup, independent profiles, all draft actions, argument validation, wrong-network and changed-profile blocking, preserving existing input, and safe unload. The generic adaptation has not been tested against a live HexChat/PyLink connection. Verify with status/help first; no test sends actual network requests.

[MIT license](../LICENSE).
