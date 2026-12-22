"""Offline regression tests for the HexChat PyLink Manager."""
import importlib.util
import shlex
import sys
import types
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "PyLinkManager.py"


class FakeHexChat(types.ModuleType):
    def __init__(self):
        super().__init__("hexchat")
        self.menu = {"PyLink Manager": None, "PyLink Manager/old": "SHRELAYDRAFT",
                     "Unrelated/Item": "other"}
        self.commands, self.messages = [], []
        self.prefs = {}
        self.net = "Example IRC"
        self.server = "irc.example.invalid"
        self.channel = "#example"
        self.inputbox = ""
        self.EAT_ALL = 3

    def command(self, command):
        if command.startswith("MENU "):
            args = shlex.split(command)
            assert len(args) in (3, 4), args
            path = args[2]
            if args[1] == "DEL":
                self.menu = {p: v for p, v in self.menu.items()
                             if p != path and not p.startswith(path + "/")}
            else:
                self.menu.setdefault(path, args[3] if len(args) == 4 else None)
        else:
            self.commands.append(command)

    def get_info(self, key):
        return {"network": self.net, "server": self.server, "channel": self.channel,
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


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.h = FakeHexChat()
        prior = sys.modules.get("hexchat")
        sys.modules["hexchat"] = self.h
        self.addCleanup(self.restore, prior)
        spec = importlib.util.spec_from_file_location("pylinkmenutest", SOURCE)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)

    @staticmethod
    def restore(prior):
        if prior is None:
            sys.modules.pop("hexchat", None)
        else:
            sys.modules["hexchat"] = prior

    def invoke(self, text):
        words = text.lstrip("/").split()
        self.h.callback(words, [" ".join(words[i:]) for i in range(len(words))], None)

    def click(self, path):
        self.invoke(self.h.menu["PyLink Manager/" + path])

    def setup_slot(self, slot="1", bot="RelayBot", mode="core"):
        self.invoke(f"PYLINKMANAGER setup {slot} {bot} {mode}")

    def submit_draft(self, replacements=()):
        command = self.h.commands[-1]
        self.assertTrue(command.startswith("SETTEXT "))
        for old, new in replacements:
            command = command.replace(old, new)
        self.invoke(command[len("SETTEXT "):])

    def test_stale_menu_cleaned_and_quoted(self):
        self.assertNotIn("PyLink Manager/old", self.h.menu)
        self.assertEqual(self.h.menu["Unrelated/Item"], "other")
        for path, callback in self.h.menu.items():
            if callback and path.startswith("PyLink Manager/"):
                self.assertTrue(callback.startswith("PYLINKMANAGER "))
        self.invoke("PYLINKMANAGER rebuild")
        self.h.unload(None)
        self.assertEqual(self.h.menu, {"Unrelated/Item": "other"})

    def test_unconfigured_blocks(self):
        self.click("Bot 1 - unconfigured/Information/Status")
        self.assertFalse(self.h.commands)

    def test_all_menu_actions_draft_only(self):
        self.setup_slot()
        self.setup_slot("2", "OtherBot", "extended")
        for path, callback in list(self.h.menu.items()):
            if callback and callback.startswith("PYLINKMANAGER draft "):
                self.invoke(callback)
                self.assertTrue(self.h.commands[-1].startswith("SETTEXT "))
        self.assertEqual(len(self.h.commands), len(self.m.ACTIONS))
        self.assertFalse(any(c.startswith("MSG ") for c in self.h.commands))

    def test_two_independent_slots(self):
        self.setup_slot()
        self.h.net = "Second IRC"
        self.setup_slot("2", "OtherBot", "extended")
        self.click("Bot 1 - RelayBot/Information/Status")
        self.assertFalse(self.h.commands)
        self.click("Bot 2 - OtherBot/Information/Status")
        self.submit_draft()
        self.assertEqual(self.h.commands[-1], "MSG OtherBot status")
        self.h.net = "Example IRC"
        self.click("Bot 1 - RelayBot/Information/Status")
        self.submit_draft()
        self.assertEqual(self.h.commands[-1], "MSG RelayBot status")
        self.assertIn("PyLink Manager/Bot 2 - OtherBot/Command help/spawnclient", self.h.menu)
        self.assertNotIn("PyLink Manager/Bot 1 - RelayBot/Command help/spawnclient", self.h.menu)

    def test_link_template_and_submit(self):
        self.setup_slot()
        self.click("Bot 1 - RelayBot/Relay management/Link remote channel")
        self.assertTrue(self.h.commands[-1].endswith("link <remote-network> <remote-channel> #example"))
        self.submit_draft((("<remote-network>", "remote"), ("<remote-channel>", "#remote")))
        self.assertEqual(self.h.commands[-1], "MSG RelayBot link remote #remote #example")

    def test_no_autosend_or_overwrite(self):
        self.setup_slot()
        self.h.inputbox = "unsent"
        self.click("Bot 1 - RelayBot/Relay management/Destroy relay - review carefully")
        self.assertFalse(self.h.commands)

    def test_placeholders_and_prohibited_commands(self):
        self.setup_slot()
        self.click("Bot 1 - RelayBot/Relay management/Destroy relay - review carefully")
        self.submit_draft()
        self.assertTrue(self.h.commands[-1].startswith("SETTEXT "))
        data = self.m.profile("1")
        for body in ("identify password", "disconnect remote", "rehash", "link remote #test --force-ts",
                     "destroy -f #test", "linked <network>", "help spawnclient",
                     "link remote #x\r\nquit"):
            with self.subTest(body=body), self.assertRaises(ValueError):
                self.m.check_body(body, data)

    def test_wrong_network_after_draft(self):
        self.setup_slot()
        self.click("Bot 1 - RelayBot/Information/Status")
        self.h.net = "Unrelated"
        self.submit_draft()
        self.assertTrue(self.h.commands[-1].startswith("SETTEXT "))

    def test_profile_changed_after_draft(self):
        self.setup_slot()
        self.click("Bot 1 - RelayBot/Information/Status")
        self.setup_slot(bot="ChangedBot")
        self.submit_draft()
        self.assertTrue(self.h.commands[-1].startswith("SETTEXT "))

    def test_invalid_setup_reset_and_disconnected(self):
        self.invoke("PYLINKMANAGER setup 1 invalid,nick extended")
        self.assertIsNone(self.m.profile("1"))
        self.setup_slot()
        self.assertIsNotNone(self.m.profile("1"))
        self.h.server = None
        self.click("Bot 1 - RelayBot/Information/Status")
        self.assertFalse(self.h.commands)
        self.invoke("PYLINKMANAGER reset 1")
        self.assertIsNone(self.m.profile("1"))

    def test_nonchannel_context(self):
        self.setup_slot()
        self.h.channel = "RelayBot"
        self.click("Bot 1 - RelayBot/Relay management/Create current channel relay")
        self.assertTrue(self.h.commands[-1].endswith("create <local-channel>"))


if __name__ == "__main__":
    unittest.main()
