# Dark theme in any accent colour, wallpapers (heap-theme) and the Settings app (heap-settings)
{ config, pkgs, lib, ... }:
let
  pyapp = import ../lib/pyapp.nix { inherit pkgs; };
  appId = "org.heapos.Settings";

  # public-domain US national park photographs (assets/wallpapers/CREDITS.md)
  photos = ../assets/wallpapers;

  theme = pyapp {
    name = "heap-theme";
    src = ../apps/theme;
    extraInputs = [ pkgs.gsettings-desktop-schemas (lib.getLib pkgs.dconf) ]; # for `gsettings` to save
    runtimeDeps = [ pkgs.glib pkgs.swaybg ];
    wrapperArgs = [
      "--set" "HEAP_WALLPAPER_DIR" "${photos}"
    ];
  };

  settingsItem = pkgs.makeDesktopItem {
    name = appId; # same as the window's app id, so the dock shows the right icon
    desktopName = "Settings";
    comment = "Change how HeapOS looks and works";
    exec = "heap-settings";
    icon = appId;
    startupWMClass = appId;
    categories = [ "Settings" ];
    keywords = [ "theme" "color" "wallpaper" "wifi" "bluetooth" "sound" "display" "keyboard" "timezone" "update" ];
  };

  settings = (pyapp {
    name = "heap-settings";
    src = ../apps/settings;
    runtimeDeps = [ theme pkgs.pulseaudio ]; # pactl, for the sound page
    wrapperArgs = [
      "--set" "HEAP_XKB_RULES" "${pkgs.xkeyboard-config}/share/X11/xkb/rules/evdev.lst"
      "--set" "HEAP_WALLPAPER_DIR" "${photos}"
    ];
  }).overrideAttrs (_: {
    postInstall = ''
      mkdir -p $out/share/applications $out/share/icons/hicolor/scalable/apps
      cp ${settingsItem}/share/applications/*.desktop $out/share/applications/
      cp ${../apps/settings/icon.svg} $out/share/icons/hicolor/scalable/apps/${appId}.svg
    '';
  });
in {
  # moves to the next photo when Settings says to (checked hourly; "never" changes nothing)
  systemd.user.services.heap-wallpaper = {
    description = "Change the wallpaper when it is due";
    serviceConfig.Type = "oneshot";
    path = [ "/run/current-system/sw" ];
    script = "heap-theme apply";
  };
  systemd.user.timers.heap-wallpaper = {
    wantedBy = [ "graphical-session.target" ];
    partOf = [ "graphical-session.target" ];
    timerConfig = { OnActiveSec = "1h"; OnUnitActiveSec = "1h"; };
  };

  environment.systemPackages = [
    theme
    settings
    pkgs.nwg-displays # Settings, Displays
  ];
}
