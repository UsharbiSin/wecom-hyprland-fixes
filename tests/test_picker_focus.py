"""Only repair lost X input for the foreground WeCom window after GTK."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace as Namespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "native_focus", ROOT / "modules/native-file-picker/bridge.py")
bridge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bridge)


class PickerFocusTests(unittest.TestCase):
    def setUp(self):
        self.X = Namespace(PointerRoot=1, RevertToPointerRoot=1,
                           CurrentTime=0, IsViewable=2, AnyPropertyType=0)
        self.x = Mock()
        self.x.intern_atom.side_effect = lambda name: name
        self.x.get_input_focus.return_value.focus = 1
        self.root = self.x.screen().root
        self.root.get_full_property.return_value = Namespace(
            format=32, value=[10])
        self.w = self.x.create_resource_object.return_value
        self.w.get_wm_class.return_value = ("wxwork.exe", "wxwork.exe")
        self.w.get_attributes.return_value.map_state = 2
        self.props = {
            "_NET_WM_PID": Namespace(format=32, value=[123]),
            "_NET_WM_NAME": Namespace(value="企业微信".encode()),
        }
        self.w.get_full_property.side_effect = (
            lambda name, kind: self.props[name])

    def test_lost_pointer_root(self):
        bridge.focus_main(self.x, self.X, 123)
        self.x.create_resource_object.assert_called_once_with("window", 10)
        self.w.set_input_focus.assert_called_once_with(1, 0)
        self.x.sync.assert_called_once()

    def test_other_client_and_no_focus_are_untouched(self):
        for actual in (0, 300, self.w):
            self.x.get_input_focus.return_value.focus = actual
            bridge.focus_main(self.x, self.X, 123)
        self.w.set_input_focus.assert_not_called()

    def test_target_or_focus_changes_during_check(self):
        self.x.get_input_focus.side_effect = [
            Namespace(focus=1), Namespace(focus=11)]
        bridge.focus_main(self.x, self.X, 123)
        self.x.get_input_focus.side_effect = None
        self.root.get_full_property.side_effect = [
            Namespace(format=32, value=[i]) for i in (10, 11)]
        bridge.focus_main(self.x, self.X, 123)
        self.w.set_input_focus.assert_not_called()

    def test_wrong_pid_class_title_and_hidden(self):
        bridge.focus_main(self.x, self.X, 124)
        self.w.get_attributes.return_value.map_state = 1
        bridge.focus_main(self.x, self.X, 123)
        self.w.get_attributes.return_value.map_state = 2
        self.props["_NET_WM_NAME"].value = b"menu"
        bridge.focus_main(self.x, self.X, 123)
        self.props["_NET_WM_NAME"].value = "企业微信".encode()
        self.w.get_wm_class.return_value = ("other", "other")
        bridge.focus_main(self.x, self.X, 123)
        self.w.set_input_focus.assert_not_called()

    def test_old_close_does_not_steal_focus(self):
        state = Namespace(args=Namespace(prefix="/prefix"), generation=3,
                          request=None, shutting_down=False)
        with patch.object(bridge, "recover_input") as recover:
            for gen, pending, shutdown in ((2, None, False), (3, {}, False),
                                           (3, None, True)):
                state.request, state.shutting_down = pending, shutdown
                self.assertFalse(bridge.Bridge.after_close(state, gen))
            recover.assert_not_called()
            state.request, state.shutting_down = None, False
            self.assertFalse(bridge.Bridge.after_close(state, 3))
            recover.assert_called_once_with("/prefix")

    @patch.dict("os.environ", HYPRLAND_INSTANCE_SIGNATURE="test")
    @patch("subprocess.check_output")
    def test_foreground_requires_matching_process_and_prefix(self, call):
        entry = dict(pid=123, mapped=True, hidden=False, xwayland=True,
                     title="企业微信", **{"class": "wxwork.exe"})
        for key, value in (("pid", True), ("hidden", True), ("mapped", False),
                           ("class", "other"), ("title", "menu"),
                           ("xwayland", False)):
            call.return_value = json.dumps({**entry, key: value})
            self.assertIsNone(bridge.active_main(Path("/prefix")))
        call.return_value = json.dumps(entry)
        exe = b"C:\\Program Files (x86)\\WXWork\\WXWork.exe\0"
        for program, env, expected in (
            (b"other", b"WINEPREFIX=/prefix", None),
            (exe, b"WINEPREFIX=/prefix2", None),
            (exe, b"a=b\0WINEPREFIX=/prefix\0", 123),
        ):
            stat = Namespace(st_uid=bridge.os.getuid())
            with patch.object(Path, "stat", return_value=stat), \
                    patch.object(Path, "read_bytes", side_effect=[
                        program, env]):
                self.assertEqual(bridge.active_main(Path("/prefix")), expected)
