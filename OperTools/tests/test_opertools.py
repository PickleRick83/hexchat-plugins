"""Mocked regression tests with no live IRC or HTTP requests."""
import importlib.util
import json
from pathlib import Path
import shlex
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / "OperTools.py"


class Context:
    def __init__(self, h, channel="#test", ident=1):
        self.h = h
        self.channel = channel
        self.ident = ident
        self.messages = []

    def get_info(self, key):
        return {"channel": self.channel, "network": "Example IRC",
                "server": "irc.example.invalid", "nick": "Admin",
                "inputbox": self.h.inputbox}.get(key)

    def command(self, command):
        self.h.commands.append(command)
        if command.startswith("QUERY -nofocus "):
            self.h.contexts.append(Context(self.h, command.split()[-1], self.ident))

    def prnt(self, text):
        self.messages.append(text)


class FakeHexChat(types.ModuleType):
    def __init__(self, configdir):
        super().__init__("hexchat")
        self.configdir = configdir
        self.menu = {"OperTools": None, "OperTools/Old": "OT",
                     "Unrelated/Item": "other"}
        self.commands, self.messages = [], []
        self.inputbox = ""
        self.EAT_ALL, self.EAT_NONE, self.PRI_HIGHEST = 3, 0, 127
        self.context = Context(self)
        self.contexts = [self.context]

    def command(self, command):
        if command.startswith("MENU "):
            args = shlex.split(command)
            assert len(args) in (3, 4), args
            path = args[2]
            if args[1] == "DEL":
                self.menu = {p: v for p,v in self.menu.items()
                             if p != path and not p.startswith(path + "/")}
            else:
                self.menu.setdefault(path, args[3] if len(args) == 4 else None)
        else:
            self.context.command(command)

    def get_info(self, key):
        return self.configdir if key == "configdir" else self.context.get_info(key)

    def get_context(self):
        return self.context

    def get_list(self, key):
        return [types.SimpleNamespace(context=c, channel=c.channel, id=c.ident,
                 network="Example IRC", server="irc.example.invalid", flags=1,
                 lag=23, queue=0, type=2 if c.channel.startswith("#") else 3)
                for c in self.contexts] if key == "channels" else []

    def nickcmp(self, a, b):
        return 0 if a.casefold() == b.casefold() else 1

    def prnt(self, text):
        self.messages.append(text)

    def hook_command(self, name, callback, **kwargs):
        if name == "OT":
            self.callback = callback

    def hook_server(self, *args, **kwargs):
        pass

    def hook_timer(self, *args, **kwargs):
        pass

    def hook_unload(self, callback):
        self.unload = callback


class OperToolsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.h = FakeHexChat(self.tmp.name)
        previous = sys.modules.get("hexchat")
        sys.modules["hexchat"] = self.h
        self.addCleanup(self.restore, previous)
        spec = importlib.util.spec_from_file_location("opertoolstest", SOURCE)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)

    @staticmethod
    def restore(previous):
        if previous is None:
            sys.modules.pop("hexchat", None)
        else:
            sys.modules["hexchat"] = previous

    def invoke(self, text):
        words = text.split()
        self.h.callback(words, [" ".join(words[i:]) for i in range(len(words))], None)

    def test_menus_and_rebuild(self):
        self.assertNotIn("OperTools/Old", self.h.menu)
        self.assertIn("OperTools/OperServ/Network bans (AKILL/KLINE)", self.h.menu)
        self.assertEqual(self.h.menu["$NICK/OperTools/Kick draft"], "OT draft kick %a")
        self.h.menu["OperTools/Network status"] = "OT"
        self.invoke("OT rebuild")
        self.assertEqual(self.h.menu["OperTools/Network status"], "OT status")
        self.h.unload(None)
        self.assertEqual(self.h.menu, {"Unrelated/Item": "other"})

    def test_service_draft_and_input_preserved(self):
        self.invoke("OT draft kick Example")
        self.assertEqual(self.h.commands[-1], "SETTEXT /msg ChanServ KICK #test Example ")
        self.h.commands.clear()
        self.h.inputbox = "unsent chat"
        self.invoke("OT draft kick Example")
        self.assertFalse(self.h.commands)

    def test_multi_nick_and_credential_guards(self):
        for cmd in ("OT draft kick Alpha Beta", "OT draft kline Alpha Beta",
                    "OT whois Alpha Beta", "OT trace Alpha Beta",
                    "OT os identify password", "OT os RAW KILL Alpha"):
            self.invoke(cmd)
        self.assertFalse(self.h.commands)

    def test_atheme_and_anope_drafts(self):
        self.invoke("OT draft kline *@example.invalid")
        self.assertEqual(self.h.commands[-1], "SETTEXT /msg OperServ AKILL ADD *@example.invalid !T 10 ")
        self.invoke("OT os style anope")
        self.invoke("OT draft kline *@example.invalid")
        self.assertEqual(self.h.commands[-1], "SETTEXT /msg OperServ AKILL ADD +10m *@example.invalid ")
        self.invoke("OT os banname KLINE")
        self.invoke("OT os list")
        self.assertEqual(self.h.commands[-1], "MSG OperServ KLINE LIST")
        profile = json.loads(Path(self.m.CONFIG).read_text())["services"]["example irc"]
        self.assertEqual(profile, {"style":"anope","ban":"KLINE"})

    def test_atheme_kill_help_not_mass_action(self):
        self.invoke("OT draft kill Example")
        self.assertEqual(self.h.commands[-1], "SETTEXT /msg OperServ HELP KILL")

    def test_watch_and_private_messages(self):
        self.invoke("OT watch add #test")
        self.m.incoming([":User!u@host", "PRIVMSG", "#test", ":hi Admin"],
                        ["", "", "", ":hi Admin https://example.invalid/path?q=token#secret"], "PRIVMSG")
        self.assertEqual(len(self.m.HISTORY["watch"]), 1)
        self.assertEqual(len(self.m.HISTORY["highlights"]), 1)
        self.assertEqual(len(self.m.LINKS), 1)
        self.m.incoming([":User!u@host", "PRIVMSG", "Admin", ":private"], ["", "", "", ":private"], "PRIVMSG")
        self.assertEqual(len(self.m.HISTORY["watch"]), 1)
        self.assertEqual(len(self.m.HISTORY["highlights"]), 1)
        self.invoke("OT urls")
        self.assertNotIn("token", self.h.messages[-1])
        self.assertNotIn("secret", self.h.messages[-1])
        self.assertIn("query/fragment hidden", self.h.messages[-1])
        self.assertFalse(any(c.startswith(("MSG ", "QUOTE ")) for c in self.h.commands))

    def test_mode_arguments_not_recorded(self):
        self.invoke("OT watch add #test")
        self.m.incoming([":User!u@host", "MODE", "#test", "+k", "private-key"], [], "MODE")
        self.assertEqual(len(self.m.HISTORY["watch"]), 1)
        self.assertNotIn("private-key", self.m.HISTORY["watch"][-1][1])

    def test_monitor_connection_isolation(self):
        unrelated = Context(self.h, self.m.LABELS["watch"], ident=2)
        self.h.contexts.append(unrelated)
        self.m.record(self.h.context, "watch", "test")
        self.assertFalse(unrelated.messages)
        target = self.m.monitor_ctx(self.h.context, "watch", False)
        self.assertEqual(target.ident, 1)
        self.assertTrue(target.messages)
        unknown = Context(self.h, "#other", ident=3)
        self.assertIsNone(self.m.monitor_ctx(unknown, "watch"))

    def test_local_chat_guard(self):
        self.h.context.channel = self.m.LABELS["notices"]
        self.assertEqual(self.m.guard([], [], None), self.h.EAT_ALL)
        self.h.context.channel = "#test"
        self.assertEqual(self.m.guard([], [], None), self.h.EAT_NONE)

    def test_malformed_config_ignored(self):
        Path(self.m.CONFIG).write_text("[]")
        self.m.load_settings()
        self.assertTrue(self.m.SETTINGS["notices"])
        self.assertIn("defaults are active", self.h.messages[-1])

    def test_preview_blocks_private_dns(self):
        with patch.object(self.m.socket, "getaddrinfo", return_value=[(0,0,0,"",("127.0.0.1",443))]), \
             patch.object(self.m.socket, "create_connection") as connect:
            self.m.title_worker("https://example.invalid/", 7)
            connect.assert_not_called()
        self.assertIn("Private or non-public destination blocked", self.m.RESULTS.get_nowait())

    def test_preview_https_only(self):
        with patch.object(self.m.socket, "getaddrinfo") as lookup:
            self.m.title_worker("http://example.invalid/", 8)
            lookup.assert_not_called()
        self.assertIn("Preview requires HTTPS", self.m.RESULTS.get_nowait())


if __name__ == "__main__":
    unittest.main()
