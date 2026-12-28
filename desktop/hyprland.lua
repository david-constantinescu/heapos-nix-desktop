-- HeapOS desktop: floating windows that open maximized, accent colour, light effects.
-- Your own additions go in ~/.config/heap/hyprland.lua (loaded last).
local home = os.getenv("HOME") or ""

local function read(path, fallback)
  local f = io.open(path)
  if not f then return fallback end
  local line = f:read("l")
  f:close()
  if line == nil or line == "" then return fallback end
  return line
end

-- written by heap-theme: return { natural_mouse = false, natural_touchpad = true, ... }
local ok, colors = pcall(dofile, home .. "/.config/heap/hypr-colors.lua")
if not ok or type(colors) ~= "table" then colors = {} end

-- written by Settings (apps/settings/options.py): the user's own choices, as a plain table
local ok2, options = pcall(dofile, home .. "/.config/heap/hypr-options.lua")
if not ok2 or type(options) ~= "table" then options = {} end

hl.monitor({ output = "", mode = "preferred", position = "auto", scale = "auto" })

hl.env("XCURSOR_THEME", options.cursor_theme or "Adwaita")
hl.env("XCURSOR_SIZE", tostring(options.cursor_size or 18))

-- the USB stick: the installer opens by itself, nothing locks, no first-boot guide
local live = io.open("/etc/heap-live", "r")
if live then live:close() end

hl.on("hyprland.start", function()
  for _, c in ipairs({
    "heap-theme apply --startup",
    "mako",
    "swayosd-server",
    "nm-applet --indicator",
    "udiskie --no-tray -c /etc/xdg/udiskie/config.yml",
    "wl-paste --watch cliphist store",
    "heap-apps --daemon",
  }) do
    hl.exec_cmd("uwsm app -- " .. c)
  end
  hl.exec_cmd("systemctl --user start heap-polkit.service heap-dock.service")
  hl.exec_cmd("xdg-user-dirs-update")
  if live then
    hl.exec_cmd("uwsm app -- heap-installer")
  else
    local idle = home .. "/.config/heap/hypridle.conf"
    local f = io.open(idle)
    if f then f:close() else idle = "/etc/xdg/hypr/hypridle.conf" end
    hl.exec_cmd("uwsm app -- hypridle -c " .. idle)
    hl.exec_cmd("uwsm app -- heap-welcome --if-first-run")
    hl.exec_cmd("uwsm app -- heap-webapp --refresh") -- not on the stick: NixOS's has no web apps
  end
end)

hl.config({
  general = {
    gaps_in = options.gaps_in or 4, gaps_out = options.gaps_out or 8, border_size = 1,
    -- a plain hairline; the window in use is told apart by its deeper shadow, as on a Mac
    col = { active_border = "rgba(5a5a5fff)", inactive_border = "rgba(3a3a3eff)" },
  },
  decoration = {
    rounding = options.rounding or 10, blur = { enabled = options.blur == true, size = 3, passes = 1 },
    shadow = { enabled = options.shadows == true, range = 14, render_power = 3, color = "rgba(00000099)", color_inactive = "rgba(00000044)" },
  },
  animations = { enabled = options.animations ~= false },
  input = {
    kb_layout = read("/etc/heap-keyboard", "us"), follow_mouse = 2, -- a window gets the keyboard when clicked, not when pointed at
    sensitivity = options.pointer_speed or 0, repeat_rate = options.repeat_rate or 25, repeat_delay = options.repeat_delay or 600,
    numlock_by_default = options.numlock == true,
    natural_scroll = colors.natural_mouse == true,                -- a mouse scrolls the usual way
    touchpad = {                                                     -- a trackpad as on a Mac
      natural_scroll = colors.natural_touchpad ~= false,
      tap_to_click = options.tap_to_click ~= false,
      disable_while_typing = options.disable_while_typing ~= false,
      clickfinger_behavior = options.two_finger_right_click ~= false,
      scroll_factor = options.scroll_speed or 1.0,
    },
  },
  cursor = { no_warps = true }, -- the pointer stays where it is when another window is switched to
  ecosystem = { no_update_news = true, no_donation_nag = true }, -- no text splashes at the bottom of the screen
  misc = { disable_splash_rendering = true, disable_hyprland_logo = true, force_default_wallpaper = 0, focus_on_activate = true },
})

-- Window animations as on macOS: a window grows in from just under its size while it fades in, and shrinks
-- slightly as it leaves; the search panel and menus fade in a hair faster; spaces slide.
-- "animation_speed" (Settings > Windows and Animations) scales every duration: 0.5 is twice as fast.
local pace = tonumber(options.animation_speed) or 0.5
local function ms(n) return n * pace end
hl.curve("mac",       { type = "bezier", points = { { 0.25, 0.1 },  { 0.25, 1 } } })       -- ease, the macOS default
hl.curve("macOut",    { type = "bezier", points = { { 0.16, 1 },    { 0.3, 1 } } })        -- opening: quick start, soft landing
hl.curve("macIn",     { type = "bezier", points = { { 0.4, 0 },     { 0.68, 0.06 } } })    -- closing: gathers speed
hl.curve("macSpring", { type = "bezier", points = { { 0.34, 1.2 },  { 0.64, 1 } } })       -- the slightest overshoot
hl.animation({ leaf = "windowsIn",   enabled = true, speed = ms(3.4), bezier = "macSpring", style = "popin 88%" })
hl.animation({ leaf = "windowsOut",  enabled = true, speed = ms(2.4), bezier = "macIn",     style = "popin 92%" })
hl.animation({ leaf = "windowsMove", enabled = true, speed = ms(3.2), bezier = "macOut" })
hl.animation({ leaf = "fadeIn",      enabled = true, speed = ms(3.0), bezier = "macOut" })
hl.animation({ leaf = "fadeOut",     enabled = true, speed = ms(2.2), bezier = "macIn" })
hl.animation({ leaf = "fadeSwitch",  enabled = true, speed = ms(2.4), bezier = "mac" })
hl.animation({ leaf = "fadeShadow",  enabled = true, speed = ms(2.4), bezier = "mac" })
hl.animation({ leaf = "border",      enabled = true, speed = ms(2.4), bezier = "mac" })
hl.animation({ leaf = "layersIn",    enabled = true, speed = ms(1.8), bezier = "macOut", style = "popin 94%" })
hl.animation({ leaf = "layersOut",   enabled = true, speed = ms(1.4), bezier = "macIn",  style = "popin 96%" })
hl.animation({ leaf = "fadeLayersIn",  enabled = true, speed = ms(1.6), bezier = "macOut" })
hl.animation({ leaf = "fadeLayersOut", enabled = true, speed = ms(1.2), bezier = "macIn" })
hl.animation({ leaf = "workspaces",  enabled = true, speed = ms(3.6), bezier = "macOut", style = "slide" })

hl.window_rule({ name = "float-all", match = { class = ".*" }, float = true })
-- an app asking to be maximized gets Hyprland's border drawn around it, a strip under the dock: not heeded
hl.window_rule({ name = "no-app-maximize", match = { class = ".*" }, suppress_event = "maximize" })
-- new windows fill the screen under the dock; all stay that size however many are open
if options.open_full ~= false then
  hl.window_rule({
    name = "open-full", -- not the password window, nor the preview Space opens in Files
    match = { class = "negative:(polkit-(gnome|mate)-authentication-agent-1|org\\.gnome\\.NautilusPreviewer)", modal = false },
    size = "monitor_w monitor_h-32", move = "0 32",
  })
end
-- the preview is large from the start, as Quick Look is: a window here keeps the size it first appears with
hl.window_rule({ name = "preview-window", match = { class = "org\\.gnome\\.NautilusPreviewer" },
  size = "monitor_w*0.8 monitor_h*0.85", center = true })
hl.window_rule({ name = "password-window", match = { class = "polkit-(gnome|mate)-authentication-agent-1" }, center = true })

local m = "SUPER"
local function dock(action) return "gapplication action org.heapos.Dock " .. action end
local function run(keys, cmd, opts) hl.bind(keys, hl.dsp.exec_cmd(cmd), opts) end
run(m .. " + SPACE", "heap-launcher")
run(m .. " + A", "heap-launcher")
run(m .. " + T", "uwsm app -- ptyxis")
run(m .. " + E", "uwsm app -- nautilus")
run(m .. " + S", "uwsm app -- heap-store")
run(m .. " + comma", "uwsm app -- heap-settings")
-- the USB stick has no password, so locking it would leave no way back in
if not live then
  run(m .. " + L", "hyprlock -c /etc/xdg/hypr/hyprlock.conf")
end
run(m .. " + Escape", "heap-power")
run(m .. " + SHIFT + V", "heap-clipboard")
run("Print", "heap-screenshot")
run(m .. " + SHIFT + S", "heap-screenshot area")
run(m .. " + Q", dock("quit-app")) -- as Cmd+Q: the whole app
run("CTRL + Q", dock("quit-app")) -- the same, for every app
-- Ctrl+W is left to the apps: they close their tab or window with it (the terminal is set to in its settings)
hl.bind(m .. " + W", hl.dsp.window.close()) -- as Cmd+W: this window
run(m .. " + B", 'gtk-launch "$(xdg-settings get default-web-browser)"') -- the default browser
-- Super+1..9: that app on the dock; pressed again, its next window
for i = 1, 9 do
  run(m .. " + " .. i, dock("open-number " .. i))
end
hl.bind(m .. " + F", hl.dsp.window.fullscreen())
hl.bind(m .. " + V", hl.dsp.window.float({ action = "toggle" }))
-- switching apps as on a Mac: hold Alt or Super, press Tab, let go. ` cycles one app's windows
for _, mod in ipairs({ "ALT", m }) do
  run(mod .. " + TAB", dock("switch-next"), { repeating = true })
  run(mod .. " + SHIFT + TAB", dock("switch-prev"), { repeating = true })
  run(mod .. " + grave", dock("switch-windows"))
end
hl.bind("ALT + F4", hl.dsp.window.close())
-- Super tapped on its own: every app
-- (pressed again, it closes whatever it opened: the app grid, the control center, a menu)
run(m .. " + SUPER_L", "heap-super", { release = true })
hl.bind(m .. " + mouse:272", hl.dsp.window.drag(), { mouse = true })
-- Super and drag on the bar (no window is under the pointer there) moves an app's name along it
local moving = false
hl.bind(m .. " + mouse:272", function()
    local at, screen = hl.get_cursor_pos(), hl.get_monitor_at_cursor()
    if at and screen and at.y - screen.y < 32 then
        moving = true
        hl.exec_cmd(dock("grab-app"))
    end
end)
hl.bind("mouse:272", function()
    if moving then
        moving = false
        hl.exec_cmd(dock("drop-app"))
    end
end, { release = true, ignore_mods = true, non_consuming = true })
hl.bind(m .. " + mouse:273", hl.dsp.window.resize(), { mouse = true })
run("XF86AudioRaiseVolume", "swayosd-client --output-volume raise", { locked = true, repeating = true })
run("XF86AudioLowerVolume", "swayosd-client --output-volume lower", { locked = true, repeating = true })
run("XF86AudioMute", "swayosd-client --output-volume mute-toggle", { locked = true })
run("XF86MonBrightnessUp", "swayosd-client --brightness raise", { locked = true, repeating = true })
run("XF86MonBrightnessDown", "swayosd-client --brightness lower --min-brightness 0", { locked = true, repeating = true })
run("XF86KbdBrightnessUp", "brightnessctl -d '*kbd_backlight' set 10%+", { locked = true, repeating = true })
run("XF86KbdBrightnessDown", "brightnessctl -d '*kbd_backlight' set 10%-", { locked = true, repeating = true })
run("XF86LaunchA", "heap-apps") -- F3 on a Mac keyboard
run("XF86LaunchB", "heap-apps") -- F4
run("XF86Eject", "eject -T", { locked = true })
run("XF86AudioPlay", "playerctl play-pause", { locked = true })
run("XF86AudioNext", "playerctl next", { locked = true })
run("XF86AudioPrev", "playerctl previous", { locked = true })

pcall(dofile, home .. "/.config/heap/hyprland.lua")
