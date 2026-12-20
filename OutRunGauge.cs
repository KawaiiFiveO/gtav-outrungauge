using System;
using System.Collections.Generic;
using System.Globalization;
using System.Windows.Forms;
using GTA;
using GTA.Native;

namespace OutRunGauge
{
    /// <summary>
    /// OutRun 2's tachometer with the F50 dial, speed, gear strip, and rev lamp, drawn from outrungauge.ytd in pixels of a screen
    /// 720 high. Layout is in dial radii (R) from the dial's center, measured on OutRun 2 screenshots; native sizes are
    /// OutRun 2's sprite pixels, where R is 48.
    /// </summary>
    public sealed class OutRunGauge : Script
    {
        const string Dict = "outrungauge";
        const float ScreenHeight = 720f;
        const float BaseRadius = 76f;

        // Dial: texture covers 800 px of the 1024 px source, whose ring radius is 383.5 px. Ticks run clockwise from
        // 12 o'clock, 0 at Angle0 and 100 (×100 rpm) Sweep degrees on.
        const float DialSpan = 800f / 383.5f;
        const float Angle0 = 196.6f, Sweep = 259.6f, DialMax = 100f;
        // Needle: 64×512 at twice the source dial's scale, tip up, pivot at its center.
        const float NeedleW = 128f / 383.5f, NeedleH = 1024f / 383.5f;

        // Speed: right edge and bottom of the digits, native size and pitch; unit label's left edge and bottom.
        const float SpeedRight = 1.70f, SpeedBottom = 1.0f, DigitW = 30f, DigitH = 34f, DigitPitch = 24f;
        const float UnitLeft = 1.72f, UnitBottom = 1.02f, KmhWidth = 0.60f, MphWidth = 0.55f;

        // Gear strip: top left, first box's center from the strip's left edge, box pitch, and middle, native.
        const float GearLeft = -0.78f, GearTop = 1.20f, GearBox0 = 8f, GearPitch = 13f, GearMid = 9f;

        // REV label's and lamp's centers.
        const float RevX = 1.48f, RevY = -1.06f, LampX = 1.33f, LampY = -0.54f;

        // Gauge's extent past the dial center to the right and down, for placing it from the screen corner.
        const float ExtentRight = UnitLeft + KmhWidth, ExtentDown = GearTop + 18f / 48f;

        const float FadeTime = 0.25f, NeedleTime = 0.05f, ThrottleOn = 0.9f;
        // Rev lamp's flash: time on, then the same off.
        const int FlashMs = 100;
        const int MissingAfterMs = 5000;
        const int DrawOrderBeforeHud = 1, DrawOrderDefault = 4;
        const int ControlAccelerate = 71;

        // Pixel boxes in the atlases, x1, y1, x2, y2, from build_textures.py.
        const float DigitsSize = 512f, AtlasWidth = 512f, AtlasHeight = 256f;
        static readonly Dictionary<string, int[]> Boxes = new Dictionary<string, int[]>
        {
            ["0"] = new[] { 4, 4, 124, 140 },
            ["1"] = new[] { 132, 4, 252, 140 },
            ["2"] = new[] { 260, 4, 380, 140 },
            ["3"] = new[] { 388, 4, 508, 140 },
            ["4"] = new[] { 4, 148, 124, 284 },
            ["5"] = new[] { 132, 148, 252, 284 },
            ["6"] = new[] { 260, 148, 380, 284 },
            ["7"] = new[] { 388, 148, 508, 284 },
            ["8"] = new[] { 4, 292, 124, 428 },
            ["9"] = new[] { 132, 292, 252, 428 },
            ["kmh"] = new[] { 0, 432, 128, 512 },
            ["mph"] = new[] { 132, 432, 263, 512 },
            ["strip6"] = new[] { 0, 0, 328, 72 },
            ["strip5"] = new[] { 0, 76, 276, 148 },
            ["frame"] = new[] { 280, 76, 344, 164 },
            ["g1"] = new[] { 348, 76, 372, 124 },
            ["g2"] = new[] { 376, 76, 422, 124 },
            ["g3"] = new[] { 426, 76, 468, 124 },
            ["g4"] = new[] { 0, 168, 49, 216 },
            ["g5"] = new[] { 53, 168, 97, 216 },
            ["g6"] = new[] { 101, 168, 146, 216 },
            ["gR"] = new[] { 150, 168, 198, 216 },
            ["rev"] = new[] { 0, 0, 184, 88 },
            ["lamp"] = new[] { 188, 0, 308, 120 },
            ["lit"] = new[] { 312, 0, 456, 144 },
        };

        readonly float scale, offsetX, offsetY, idleRpm, topRpm, revRpm;
        readonly string units;
        readonly Keys toggleKey;

        bool enabled = true, missingNotified, blue, revving, lit;
        int startTime, revStart;
        float visibility, needle, width;

        // Last shown values, kept for the fade-out.
        int speed, gear, gearCount = 6;

        public OutRunGauge()
        {
            scale = GetFloat("Scale", 1f);
            offsetX = GetFloat("OffsetX", 20f);
            offsetY = GetFloat("OffsetY", 16f);
            idleRpm = GetFloat("IdleRpm", 1000f) / 100f;
            topRpm = GetFloat("TopRpm", 8500f) / 100f;
            revRpm = GetFloat("RevRpm", 8000f) / 100f;
            units = Settings.GetValue("Gauge", "Units", "auto").Trim().ToLowerInvariant();
            Enum.TryParse(Settings.GetValue("Gauge", "ToggleKey", "").Trim(), true, out toggleKey);

            startTime = Game.GameTime;
            Function.Call(Hash.REQUEST_STREAMED_TEXTURE_DICT, Dict, false);
            Tick += OnTick;
            KeyDown += OnKeyDown;
            Aborted += (s, e) => Function.Call(Hash.SET_STREAMED_TEXTURE_DICT_AS_NO_LONGER_NEEDED, Dict);
        }

        /// <summary>INI float in [Gauge], read with a period as the decimal point whatever the Windows region.</summary>
        float GetFloat(string key, float fallback)
        {
            string text = Settings.GetValue("Gauge", key, fallback.ToString(CultureInfo.InvariantCulture));
            return float.TryParse(text, NumberStyles.Float, CultureInfo.InvariantCulture, out float value) ? value : fallback;
        }

        void OnKeyDown(object sender, KeyEventArgs e)
        {
            if (toggleKey != Keys.None && e.KeyCode == toggleKey)
            {
                enabled = !enabled;
            }
        }

        void OnTick(object sender, EventArgs e)
        {
            bool loaded = Function.Call<bool>(Hash.HAS_STREAMED_TEXTURE_DICT_LOADED, Dict);
            if (!loaded)
            {
                Function.Call(Hash.REQUEST_STREAMED_TEXTURE_DICT, Dict, false);
                if (!missingNotified && Game.GameTime - startTime > MissingAfterMs)
                {
                    missingNotified = true;
                    // Natives, not Notification: its methods differ between the two script hooks.
                    Function.Call(Hash.BEGIN_TEXT_COMMAND_THEFEED_POST, "STRING");
                    Function.Call(Hash.ADD_TEXT_COMPONENT_SUBSTRING_PLAYER_NAME, "~b~OutRunGauge~w~: outrungauge.ytd not found.");
                    Function.Call(Hash.END_TEXT_COMMAND_THEFEED_POST_TICKER, false, true);
                }
                return;
            }

            float dt = Game.LastFrameTime;
            Ped player = Game.Player.Character;
            Vehicle car = player.CurrentVehicle;
            bool show = enabled && car != null && car.Driver == player && HasGauge(car) && !IsHudHidden();
            if (show)
            {
                Measure(car, dt);
            }
            visibility = Approach(visibility, show ? 1f : 0f, dt / FadeTime);
            if (visibility <= 0f)
            {
                return;
            }
            // The draw order is shared by every SHVDN script, so it's put back right after.
            Function.Call(Hash.SET_SCRIPT_GFX_DRAW_ORDER, DrawOrderBeforeHud);
            Draw();
            Function.Call(Hash.SET_SCRIPT_GFX_DRAW_ORDER, DrawOrderDefault);
        }

        static bool HasGauge(Vehicle car)
        {
            int model = car.Model.Hash;
            return Function.Call<bool>(Hash.IS_THIS_MODEL_A_CAR, model) || Function.Call<bool>(Hash.IS_THIS_MODEL_A_BIKE, model)
                || Function.Call<bool>(Hash.IS_THIS_MODEL_A_QUADBIKE, model);
        }

        static bool IsHudHidden()
        {
            return Function.Call<bool>(Hash.IS_HUD_HIDDEN) || Function.Call<bool>(Hash.IS_PAUSE_MENU_ACTIVE)
                || Function.Call<bool>(Hash.IS_CUTSCENE_PLAYING) || Function.Call<bool>(Hash.IS_PLAYER_SWITCH_IN_PROGRESS)
                || Function.Call<bool>(Hash.IS_SCREEN_FADED_OUT);
        }

        void Measure(Vehicle car, float dt)
        {
            // GTA's RPM is 0.2 at idle and 1.0 at the limiter.
            float rpm = car.IsEngineRunning ? car.CurrentRPM : 0f;
            float reading = rpm < 0.2f ? rpm / 0.2f * idleRpm : idleRpm + (rpm - 0.2f) / 0.8f * (topRpm - idleRpm);
            needle += (reading - needle) * (1f - (float)Math.Exp(-dt / NeedleTime));
            if (needle >= revRpm && !revving)
            {
                revStart = Game.GameTime;
            }
            revving = needle >= revRpm;
            lit = revving && (Game.GameTime - revStart) / FlashMs % 2 == 0;

            float metersPerSecond = car.Speed;
            float shown = Metric() ? metersPerSecond * 3.6f : metersPerSecond * 2.236936f;
            speed = Math.Min(999, (int)shown);

            gear = car.CurrentGear;
            gearCount = car.HighGear <= 5 ? 5 : 6;

            float throttle = Function.Call<float>(Hash.GET_DISABLED_CONTROL_NORMAL, 0, ControlAccelerate);
            blue = throttle > ThrottleOn;
        }

        bool Metric()
        {
            switch (units)
            {
                case "kmh": return true;
                case "mph": return false;
                default: return Function.Call<bool>(Hash.SHOULD_USE_METRIC_MEASUREMENTS);
            }
        }

        void Draw()
        {
            width = ScreenHeight * GTA.UI.Screen.AspectRatio;
            float r = BaseRadius * scale;
            float n = r / 48f;
            float cx = width - offsetX - ExtentRight * r;
            float cy = ScreenHeight - offsetY - ExtentDown * r;
            int alpha = (int)(255 * visibility);

            Sprite("dial", cx, cy, DialSpan * r, DialSpan * r, 0f, alpha);
            float angle = Angle0 + Math.Max(0f, Math.Min(1f, needle / DialMax)) * Sweep;
            Sprite("needle", cx, cy, NeedleW * r, NeedleH * r, angle, alpha);

            // Blue while the accelerator is held past ThrottleOn.
            DrawSpeed(blue ? "digits_blue" : "digits_orange", cx, cy, r, n, alpha);

            DrawGears(cx + GearLeft * r, cy + GearTop * r, n, alpha);
            DrawRev(cx, cy, r, n, alpha);
        }

        void DrawSpeed(string texture, float cx, float cy, float r, float n, int alpha)
        {
            if (alpha <= 0)
            {
                return;
            }
            string text = speed.ToString("000", CultureInfo.InvariantCulture);
            float left = cx + SpeedRight * r - DigitPitch * n * (text.Length - 1) - DigitW * n;
            float middle = cy + SpeedBottom * r - DigitH * n / 2f;
            for (int i = 0; i < text.Length; i++)
            {
                Atlas(texture, text[i].ToString(), left + i * DigitPitch * n + DigitW * n / 2f, middle, DigitW * n, DigitH * n,
                    DigitsSize, DigitsSize, alpha);
            }

            string unit = Metric() ? "kmh" : "mph";
            int[] b = Boxes[unit];
            float w = (Metric() ? KmhWidth : MphWidth) * r;
            float h = w * (b[3] - b[1]) / (b[2] - b[0]);
            Atlas(texture, unit, cx + UnitLeft * r + w / 2f, cy + UnitBottom * r - h / 2f, w, h, DigitsSize, DigitsSize, alpha);
        }

        void DrawGears(float left, float top, float n, int alpha)
        {
            string strip = gearCount == 5 ? "strip5" : "strip6";
            int[] s = Boxes[strip];
            float k = n / 4f;
            Atlas("gears", strip, left + (s[2] - s[0]) * k / 2f, top + (s[3] - s[1]) * k / 2f, (s[2] - s[0]) * k,
                (s[3] - s[1]) * k, AtlasWidth, AtlasHeight, alpha);

            // Reverse shows R in the first box; gears past the strip show in its last box.
            int box = gear <= 0 ? 1 : Math.Min(gear, gearCount);
            string digit = gear <= 0 ? "gR" : "g" + box.ToString(CultureInfo.InvariantCulture);
            float x = left + (GearBox0 + (box - 1) * GearPitch) * n;
            float y = top + GearMid * n;
            foreach (string part in new[] { "frame", digit })
            {
                int[] b = Boxes[part];
                Atlas("gears", part, x, y, (b[2] - b[0]) * k, (b[3] - b[1]) * k, AtlasWidth, AtlasHeight, alpha);
            }
        }

        void DrawRev(float cx, float cy, float r, float n, int alpha)
        {
            float k = n / 4f;
            foreach ((string part, float x, float y) in new[] { ("rev", RevX, RevY), (lit ? "lit" : "lamp", LampX, LampY) })
            {
                int[] b = Boxes[part];
                Atlas("rev", part, cx + x * r, cy + y * r, (b[2] - b[0]) * k, (b[3] - b[1]) * k, AtlasWidth, AtlasHeight, alpha);
            }
        }

        void Atlas(string texture, string part, float x, float y, float w, float h, float texW, float texH, int alpha)
        {
            int[] b = Boxes[part];
            Sprite(texture, x, y, w, h, 0f, alpha, (b[0] + 0.5f) / texW, (b[1] + 0.5f) / texH, (b[2] - 0.5f) / texW,
                (b[3] - 0.5f) / texH);
        }

        /// <summary>w × h centered on (x, y), turned clockwise by angle degrees.</summary>
        void Sprite(string texture, float x, float y, float w, float h, float angle, int alpha,
            float u1 = 0f, float v1 = 0f, float u2 = 1f, float v2 = 1f)
        {
            Function.Call(Hash.DRAW_SPRITE_ARX_WITH_UV, Dict, texture, x / width, y / ScreenHeight, w / width, h / ScreenHeight,
                u1, v1, u2, v2, angle, 255, 255, 255, alpha, 0);
        }

        static float Approach(float value, float target, float step)
        {
            return value < target ? Math.Min(target, value + step) : Math.Max(target, value - step);
        }
    }
}
