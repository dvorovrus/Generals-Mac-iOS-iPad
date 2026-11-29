"""Regression checks: Reforged iPad touch controls and isolated option settings."""

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[3]


class ReforgedTouchAndOptions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patch = (ROOT / "ios/reforged/hub-runtime.patch").read_text(encoding="utf-8")
        cls.engine = (ROOT / "ios/reforged/ReforgedEngine.cpp").read_text(encoding="utf-8")
        cls.native = (ROOT / "GeneralsMD/Code/Main/IOSProfileLauncher.mm").read_text(encoding="utf-8")
        cls.web = (ROOT / "launcher_web/app.js").read_text(encoding="utf-8")

    def test_touch_translator_is_built_only_in_hub_runtime(self):
        self.assertIn("target_compile_definitions(sdldevice PRIVATE ZH_REFORGED_HUB_TOUCH)", self.patch)
        self.assertIn("if (dispatchIpadTouch( m_window, event ))", self.patch)
        self.assertIn("updateIpadLongPress( m_window )", self.patch)
        self.assertIn('SDL_SetHint(SDL_HINT_TOUCH_MOUSE_EVENTS, "0")', self.engine)
        self.assertIn("SDL_EVENT_FINGER_DOWN", self.patch)
        self.assertIn("SDL_EVENT_FINGER_CANCELED", self.patch)
        self.assertIn("SDL_EVENT_MOUSE_BUTTON_DOWN", self.patch)
        self.assertIn("SDL_EVENT_MOUSE_BUTTON_UP", self.patch)

    def test_real_mouse_untouched_and_pan_zoom_supported(self):
        self.assertIn("return false;", self.patch)
        self.assertIn("SDL_BUTTON_RIGHT", self.patch)
        self.assertIn("SDL_EVENT_MOUSE_WHEEL", self.patch)
        self.assertIn("SDL_EVENT_MOUSE_MOTION", self.patch)
        self.assertIn("SDL_GetWindowSize", self.patch)
        self.assertIn("SDL_GetTicksNS", self.patch)
        # The synthetic pointer is not a hardware mouse, so SDL_GetMouseFocus
        # must not hide it on iPad while the game window has app focus.
        self.assertIn("m_cursorInWindow = hasFocus;", self.patch)

    def test_reforged_options_are_isolated(self):
        self.assertIn('NSString *ReforgedOptionsPath()', self.native)
        self.assertIn('@"Library/Application Support/GeneralsX/Reforged"', self.native)
        self.assertIn('if ([profileId isEqualToString:@"reforged"])', self.native)
        self.assertIn("ReadKeyValueFile(ReforgedOptionsPath())", self.native)
        self.assertIn("WriteKeyValueFile(ReforgedOptionsPath(), options, &saveError)", self.native)
        self.assertIn("NSMutableDictionary *options = ReadKeyValueFile(ReforgedOptionsPath());", self.native)

    def test_local_start_zoom_not_multiplayer_max(self):
        self.assertIn("IPadStartCameraHeight", self.patch)
        self.assertIn("IPadStartCameraHeight", self.native)
        self.assertNotIn("TheWritableGlobalData->m_maxCameraHeight", self.patch)
        self.assertIn('profileId === "reforged"', self.web)
        self.assertIn("function renderReforgedSettings()", self.web)
        self.assertIn("Starting camera height", self.web)
        self.assertIn("multiplayer parity", self.web)

    def test_game_options_mapped_to_their_ini_keys(self):
        for key in (
            "OpenAtMaxZoom", "ZoomSpeed", "WheelZoomToCursor",
            "CameraShake", "IsometricCamera", "UseShadowVolumes",
            "UseShadowDecals", "UseCloudMap", "UseLightMap",
            "ShowTrees", "DynamicLOD",
        ):
            self.assertIn('options[@"' + key + '"]', self.native)


if __name__ == "__main__":
    unittest.main()
