# NetworkEnforcer Menu 1.0.0

A configurable HexChat Python 3 plugin for operators using the [NetworkEnforcer 1.0.0 Limnoria plugin](https://github.com/PickleRick83/limnoria-plugins/tree/main/NetworkEnforcer). It adds a top-level **NetworkEnforcer** menu containing 91 action templates, and a nickname right-click menu.

This is the first generic release, developed from a privately tested operator menu. The generic configuration and mocked regression tests have been tested offline; verify the configuration on your live HexChat client before using it in production.

## Features

- Status, incident history, confirmation evidence, daily/weekly/monthly reports.
- Manual KILL, KLINE, AKILL, removal, IRC operator commands and service console.
- Whitelist, blacklist, literal spam rules and incident review.
- Thresholds, response policies, global and channel modes.
- Staff roles and emergency stop/resume.
- Right-click shortcuts for history, KILL, temporary AKILL and forced channel actions.
- A single explicitly configured network, bot nickname, command prefix and optional alert channel.
- Private message delivery, editable action drafts, separate confirmation tokens, no stored passwords.
- Rebuilds its own menu roots on startup to avoid retaining stale command callbacks.

The IRCd and NetworkEnforcer bot must already provide the requested permissions. The menu does not grant permissions, issue IRC operator commands directly, detect abuse itself or automatically approve any action. Read the [NetworkEnforcer command reference](https://github.com/PickleRick83/limnoria-plugins/blob/main/NetworkEnforcer/COMMANDS.md).

## Requirements

- HexChat with its Python 3 plugin interface active.
- A running Limnoria bot with NetworkEnforcer 1.0.0 installed and configured for your IRC network.
- The appropriate authenticated services account and bot authorization. Use TLS and verify the identity of the bot/network before submitting requests.
- No third-party Python dependencies.

## Installation

Download [NetworkEnforcerMenu.py](NetworkEnforcerMenu.py) (use GitHub's Raw/download button) and place it in your HexChat addons directory. A typical Linux installation is:

```bash
mkdir -p ~/.config/hexchat/addons
cp ~/Downloads/NetworkEnforcerMenu.py ~/.config/hexchat/addons/
```

Alternatively use HexChat's plugin manager to load the script. Restart HexChat to autoload it. If upgrading from a previous copy, unload or remove the old script first. You should see a top-level **NetworkEnforcer** menu.

## Configure your bot

No target is configured by default. The plugin fails closed and sends nothing until explicitly configured.

Switch to a tab on the intended IRC network and enter (replace every example value):

```text
/ENFORCERMENU setup ExampleBot ! #staff
/ENFORCERMENU settings
/ENFORCERMENU choose status
```

- `ExampleBot`: your Limnoria bot's actual nickname.
- `!`: the bot's configured command prefix (1–4 ASCII punctuation characters, excluding quotes and backslash).
- `#staff`: your private alert channel, or `-` to disable the Join alert channel menu entry's network action.
- The exact current HexChat network label is saved automatically. A different network label, missing connection, invalid profile or reset prevents requests.

The profile is stored using HexChat's plugin preferences, not in source code. Setup replaces the previous profile. Only one network profile is supported. The network label is a local selection guard, not cryptographic server or account authentication; do not reuse the same label for different networks. Verify the intended TLS connection and trusted bot before use.

## Using the menus

Use **NetworkEnforcer → Status and reports → Bot status** first. Read-only queries without input fields send immediately as private messages (for example `/msg ExampleBot !enforcer status`). Actions with inputs and changes are editable drafts in the current input box, without replacing existing input.

For example, the KILL menu prepares:

```text
/ENFORCERMENU run kill <nick> <reason>
```

Replace the placeholders, review the request, then press Enter. If the bot requires confirmation, it returns a token; choose **Operator actions → Enter bot confirmation token** and enter that token after reviewing the original request. The menu never automatically confirms. KILL and other manual enforcement commands are constrained by bot-side authorization and protection rules.

The **Emergency → STOP enforcement now** action intentionally sends immediately. Resume is a draft. The bot remains the authority for role checks, validity of a command, results, and stopping or resuming enforcement. Requests that are queued are not necessarily executed.

Right-click one nickname to draft a user-specific action. Multiple selected nicknames are rejected. Do not type credentials into any advanced console. The advanced console is a powerful owner-only path and may not apply ordinary whitelist checks (see the bot's documentation).

| Local command | Description |
| --- | --- |
| `/ENFORCERMENU setup ExampleBot ! #staff` | Set the current network and bot profile |
| `/ENFORCERMENU settings` | Show version and active profile |
| `/ENFORCERMENU rebuild` | Delete and rebuild this plugin's menus |
| `/ENFORCERMENU reset` | Clear saved profile; disable requests |
| `/ENFORCERMENU help` | Local help |

If all clicks show the help message instead, ensure only one version is loaded, then run `/ENFORCERMENU rebuild`. HexChat menu callbacks require quoting as one argument, and existing menu entries do not replace their callback merely by adding the same path.

## Testing

From the repository root:

```bash
python3 -m unittest discover -s NetworkEnforcerMenu/tests -v
python3 -m py_compile NetworkEnforcerMenu/NetworkEnforcerMenu.py
```

The 13 offline tests mock HexChat's Python interface, including command token parsing and retaining existing menu callbacks. They validate all 91 templates, menu creation and cleanup, configuration, network blocking, draft handling, no auto-confirmation, argument validation and emergency controls. No test sends commands to a real IRC server. Start live testing with the read-only status and role commands; do not test punitive actions against live users.

MIT licensed; see the repository [LICENSE](../LICENSE).
