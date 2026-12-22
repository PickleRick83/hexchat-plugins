"""Offline tests; no HexChat instance or IRC connection is used."""
import importlib.util
import json
from pathlib import Path
import shlex
import sys
import types
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "NetworkEnforcerMenu.py"


class FakeHexChat(types.ModuleType):
    def __init__(self):
        super().__init__("hexchat")
        self.commands = []
        self.messages = []
        self.prefs = {}
        self.net = "Example IRC"
        self.server = "irc.example.invalid"
        self.inputbox = ""
        self.EAT_ALL = 3
        self.menu = {"NetworkEnforcer": None,
                     "NetworkEnforcer/Status and reports/Bot status": "ENFORCERMENU",
                     "$NICK/NetworkEnforcer": None,
                     "$NICK/NetworkEnforcer/Draft KILL...": "ENFORCERMENU",
                     "Unrelated/Item": "other"}

    def command(self, command):
        if command.startswith("MENU "):
            # HexChat treats the callback as one token; adding an existing item
            # does not replace its callback. Simulate that behavior.
            args = shlex.split(command)
            assert len(args) in (3, 4), args
            path = args[2]
            if args[1] == "DEL":
                self.menu = {p: v for p, v in self.menu.items()
                             if p != path and not p.startswith(path + "/")}
            else:
                assert args[1] == "ADD"
                self.menu.setdefault(path, args[3] if len(args) == 4 else None)
        else:
            self.commands.append(command)

    def get_info(self, key):
        return {"network": self.net, "server": self.server,
                "inputbox": self.inputbox}.get(key)

    def get_pluginpref(self, key):
        return self.prefs.get(key)

    def set_pluginpref(self, key, value):
        self.prefs[key] = value
        return True

    def del_pluginpref(self, key):
        self.prefs.pop(key, None)
        return True

    def prnt(self, text):
        self.messages.append(text)

    def hook_command(self, name, callback, **kwargs):
        self.callback = callback

    def hook_unload(self, callback):
        self.unload = callback


class MenuTests(unittest.TestCase):
    def setUp(self):
        self.h = FakeHexChat()
        previous = sys.modules.get("hexchat")
        sys.modules["hexchat"] = self.h
        self.addCleanup(self.restore_hexchat, previous)
        spec = importlib.util.spec_from_file_location("menutest", SOURCE)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)

    @staticmethod
    def restore_hexchat(previous):
        if previous is None:
            sys.modules.pop("hexchat", None)
        else:
            sys.modules["hexchat"] = previous

    def invoke(self, text):
        words = text.split()
        self.h.callback(words, [" ".join(words[i:]) for i in range(len(words))], None)

    def click(self, path, selected=None):
        command = self.h.menu[path]
        self.invoke(command.replace("%a", selected) if selected is not None else command)

    def setup_profile(self, bot="ExampleBot", prefix="!", channel="#staff"):
        self.invoke(f"ENFORCERMENU setup {bot} {prefix} {channel}")

    def test_menu_count_and_cleanup(self):
        self.assertEqual(len(self.m.ACTIONS), 91)
        self.assertEqual(len(self.h.menu), 123)  # 122 plugin paths + unrelated
        self.assertEqual(self.h.menu["Unrelated/Item"], "other")
        for p, command in self.h.menu.items():
            if command and p != "Unrelated/Item":
                self.assertTrue(command.startswith("ENFORCERMENU "))
        self.h.menu["NetworkEnforcer/Status and reports/Bot status"] = "ENFORCERMENU"
        self.invoke("ENFORCERMENU rebuild")
        self.assertEqual(self.h.menu["NetworkEnforcer/Status and reports/Bot status"],
                         "ENFORCERMENU choose status")
        self.h.unload(None)
        self.assertEqual(self.h.menu, {"Unrelated/Item": "other"})

    def test_unconfigured_blocks_all_sends(self):
        for text in ("choose status", "choose stop", "run kill Alice repeated flood",
                     "query", "alerts"):
            self.invoke("ENFORCERMENU " + text)
        self.assertEqual(self.h.commands, [])

    def test_setup_and_private_query(self):
        self.setup_profile("OtherBot", "%", "#ops")
        self.click("NetworkEnforcer/Status and reports/Bot status")
        self.assertEqual(self.h.commands, ["MSG OtherBot %enforcer status"])
        self.invoke("ENFORCERMENU query")
        self.invoke("ENFORCERMENU alerts")
        self.assertEqual(self.h.commands[-2:], ["QUERY OtherBot", "JOIN #ops"])

    def test_network_guard_and_disconnected(self):
        self.setup_profile()
        self.h.net = "Unrelated"
        self.invoke("ENFORCERMENU choose status")
        self.invoke("ENFORCERMENU run kill Alice repeated flood")
        self.assertFalse(self.h.commands)
        self.h.net = "Example IRC"
        self.h.server = None
        self.invoke("ENFORCERMENU choose status")
        self.assertFalse(self.h.commands)

    def test_bad_configuration(self):
        for setup in ("bad,nick ! #staff", "ExampleBot x #staff",
                      "ExampleBot ! staff", "ExampleBot !", "ExampleBot \\\\ #staff"):
            self.invoke("ENFORCERMENU setup " + setup)
        self.assertIsNone(self.m.profile())
        self.h.prefs[self.m.PREF] = "{broken"
        self.invoke("ENFORCERMENU choose status")
        self.assertFalse(self.h.commands)
        self.assertIsNone(self.m.profile())

    def test_optional_alert_channel_reset(self):
        self.setup_profile(channel="-")
        self.invoke("ENFORCERMENU alerts")
        self.assertFalse(self.h.commands)
        self.invoke("ENFORCERMENU reset")
        self.assertIsNone(self.m.profile())
        self.invoke("ENFORCERMENU choose status")
        self.assertFalse(self.h.commands)

    def test_persisted_configuration(self):
        self.setup_profile()
        saved = json.loads(self.h.prefs[self.m.PREF])
        self.assertEqual(saved, dict(network="Example IRC", bot="ExampleBot", prefix="!", channel="#staff"))
        self.assertEqual(self.m.profile(), saved)

    def test_draft_and_nick_popup(self):
        self.setup_profile()
        self.click("NetworkEnforcer/Operator actions/KILL nickname...")
        self.assertEqual(self.h.commands[-1], "SETTEXT /ENFORCERMENU run kill <nick> <reason>")
        self.click("$NICK/NetworkEnforcer/Draft KILL...", "Alice")
        self.assertEqual(self.h.commands[-1], "SETTEXT /ENFORCERMENU run kill Alice <reason>")
        before = len(self.h.commands)
        self.click("$NICK/NetworkEnforcer/Draft KILL...", "Alice Bob")
        self.assertEqual(len(self.h.commands), before)
        self.invoke("ENFORCERMENU run kill Alice repeated flood")
        self.assertEqual(self.h.commands[-1], "MSG ExampleBot !enforcer kill Alice repeated flood")

    def test_preserves_existing_input(self):
        self.setup_profile()
        self.h.inputbox = "unsent chat"
        self.invoke("ENFORCERMENU choose kill")
        self.assertFalse(self.h.commands)

    def test_confirmation_not_automatic(self):
        self.setup_profile()
        self.invoke("ENFORCERMENU run kline *@example.invalid 60 test")
        self.assertEqual(self.h.commands, ["MSG ExampleBot !enforcer kline *@example.invalid 60 test"])
        self.invoke("ENFORCERMENU choose confirm")
        self.assertEqual(self.h.commands[-1], "SETTEXT /ENFORCERMENU run confirm <token>")
        self.invoke("ENFORCERMENU run confirm 1234abcd")
        self.assertEqual(self.h.commands[-1], "MSG ExampleBot !enforcer confirm 1234abcd")

    def test_emergency_stop_resume(self):
        self.setup_profile()
        self.invoke("ENFORCERMENU choose stop")
        self.invoke("ENFORCERMENU choose resume")
        self.assertEqual(self.h.commands, ["MSG ExampleBot !enforcer emergency stop",
                                          "SETTEXT /ENFORCERMENU run resume"])

    def test_argument_validation(self):
        self.setup_profile()
        for text in ("kill <nick> <reason>", "kline *@* 60 reason",
                     "kline *@example.invalid 10081 reason",
                     "console_ircd OPER secret", "console_nickserv IDENTIFY secret",
                     "confirm bad", "mode_enforce extra"):
            self.invoke("ENFORCERMENU run " + text)
        self.assertFalse(self.h.commands)
        with self.assertRaises(ValueError):
            self.m.render(self.m.ACTIONS["kill"], "Alice reason\r\nOPER password")

    def test_all_action_templates(self):
        values = dict(nick="TestUser", reason="test reason", id="12", offset="0",
                      mask="*@example.invalid", minutes="60", target="TestUser", duration="1h",
                      entry="4", pattern="test*", reservation="#test", channel="#test",
                      message="test announcement", token="1234abcd", identity="account:testuser",
                      phrase="example spam", positive="12", account="account:testuser", console="HELP")
        for key, action in self.m.ACTIONS.items():
            with self.subTest(key=key):
                self.assertTrue(self.m.render(action, " ".join(values[f] for f in action.fields)))


if __name__ == "__main__":
    unittest.main()
