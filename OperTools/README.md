# OperTools 1.1.1

A standalone HexChat Python 3 plugin for IRC operators: local monitoring, diagnostics, URL review and services-first moderation drafts. It complements NetworkEnforcer Menu and PyLink Manager, but neither is required.

## Features

- Network status, connected server, lag, channel count and send-queue display.
- Separate local tabs for server notices, nickname highlights and explicitly watched channels.
- Bounded in-memory recent history and URL collection.
- Manual WHOIS, TRACE, STATS, LINKS and LUSERS diagnostics.
- Services-first moderation drafts via ChanServ and OperServ, with per-network Atheme/Anope syntax and configurable AKILL/KLINE command name.
- Nickname and tab context menus, plus a top-level OperTools menu.
- Manual URL metadata, browser opening and public HTTPS title preview.
- No automatic moderation, automatic HTTP requests, password collection or external logging service.

Version 1.1.1 adds safer draft handling, single-nickname selection behavior, credential/raw relay command rejection in the generic OperServ console, connection-specific monitor lookup, redacted URL query/fragment display and menu rebuild support, while preserving the earlier feature set.

## Installation

Requires HexChat with its Python 3 plugin interface. No external Python dependencies.

Download [OperTools.py](OperTools.py) using GitHub's raw/download action. On a typical Linux installation:

```bash
mkdir -p ~/.config/hexchat/addons
cp ~/Downloads/OperTools.py ~/.config/hexchat/addons/
```

Unload or remove an earlier OperTools script before installing this version. Restart HexChat or load the script through the plugin manager. Open **OperTools** in the menu bar, right-click a nickname, or right-click a channel tab.

## Local monitoring

```text
/ot status
/ot show notices
/ot show highlights
/ot watch add #example
/ot watch list
/ot show watch
/ot recent watch
/ot watch remove #example
```

Notices and nickname highlights are enabled by default. Channel watching requires explicit opt-in; only incoming events in watched channels are mirrored into the local monitor. Ordinary private chat and user-origin notices are not copied. Watch settings are scoped by the current network label.

Use `/ot notices off`, `/ot highlights off` or `/ot urls off` to disable individual features. The monitor history is held in memory; local monitor tabs may be included in HexChat's normal chat logs if logging is enabled. The plugin does not change global logging settings. Keep operator logs and private channel content protected. Ordinary chat input, SAY and ME are blocked in the plugin's monitor tabs; explicit native HexChat commands are not a complete security boundary.

## Services and moderation

Configure the service syntax for the active network:

```text
/ot os style atheme
/ot os banname AKILL
/ot os help AKILL
/ot os list
```

Alternative profile:

```text
/ot os style anope
/ot os banname AKILL
```

The default is Atheme-style AKILL. Check the actual IRC network's services HELP output before using any write action. Module availability and the operator privileges on each network vary. Some deployments use different syntax or service names; this plugin uses the conventional service names.

| Action | Local command |
| --- | --- |
| WHOIS and TRACE | `/ot whois Nick`, `/ot trace Nick` |
| Channel moderation draft | `/ot draft kick Nick`, `/ot draft ban Nick` |
| Operator or voice modes | `/ot draft op Nick`, `/ot draft voice Nick` |
| Temporary network ban draft | `/ot draft kline Nick` |
| Remove a network ban draft | `/ot draft unkline` |
| Channel information draft | `/ot draft chaninfo` |
| Generic OperServ draft | `/ot os INFO` |
| OperServ help | `/ot os help` |
| Ban list query | `/ot os list`, `/ot os list full` (Atheme) |

Right-click exactly one nickname to use target-specific entries. Moderation entries stage editable `/msg` commands in the current input box and require an operator to review, complete, and press Enter. Existing input is not overwritten. Diagnostics and explicit help/list queries may send immediately. No ban is automatically applied by the plugin.

The network-ban draft defaults to a ten-minute temporary ban; review or change the time and supply an appropriate reason before sending. On standard Atheme, individual KILL creates a HELP KILL draft rather than substituting a larger-impact channel action. For CONNECT/SQUIT/WALLOPS, the draft is a services help request, not a raw IRCd command. Services REHASH, JUPE and network bans are high-impact manual operations. Inspect the target and effect before sending. The operator's actual services permissions still apply; OperTools does not grant privileges or bypass protections.

The plugin refuses credential/login commands and raw relay commands in its generic OperServ draft console. Use your trusted native IRC client interface to authenticate separately. Never share credentials.

## URL review

```text
/ot urls
/ot urlinfo 1
/ot preview 1
/ot open 1
```

URLs are remembered only from watched channels or nickname highlights when URL collection is enabled. The most recent 50 are kept in memory, with URL query strings and fragments omitted from the URL-list display. Paths can still contain sensitive text; treat URLs as untrusted. No HTTP request occurs merely by receiving a link.

Preview is explicit, allows HTTPS on port 443 only, resolves DNS once and pins the connection to a public address, validates TLS, rejects non-public addresses, follows no redirects, and reads at most 64 KiB of HTML. It uses one background preview worker at a time. A preview or browser open may expose your IP address and the requested URL to the selected site; browser opens use your browser's normal behavior and may follow redirects. Do not open suspicious links just because they appeared in chat.

## Configuration and troubleshooting

The local `opertools.json` file in HexChat's configuration directory stores only preferences, watched channel names/network labels and service profiles. Do not publish your local settings or chat logs. No credentials are required by the plugin.

Use `/ot help` for the command list and `/ot rebuild` to rebuild the menus. The plugin removes its own old menu roots before adding new entries, keeping full callbacks quoted for HexChat.

## Testing

From the repository root:

```bash
python3 -m unittest discover -s OperTools/tests -v
python3 -m py_compile OperTools/OperTools.py
```

The 12 offline regression tests cover menu cleanup, single-target validation, preserving input, service profiles, watch history, private-message exclusion, connection isolation, malformed settings, URL display redaction and rejecting private-address/non-HTTPS previews. No live IRC or HTTP requests are performed by these tests. The 1.1.1 packaging changes require live client verification; begin with status, monitoring and service HELP rather than write actions.

[MIT license](../LICENSE).
