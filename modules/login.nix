# What shows from power-on to the desktop: a GRUB skin (the installer stick's boot menu), verbose boot text,
# and the login screen (apps/greeter), which looks like a Mac's. regreet stays installed and takes over if the
# HeapOS login screen ever fails to start, so there is always a way in.
{ config, lib, pkgs, ... }:
let
  wallpaper = ../assets/wallpapers/grand-canyon-evening.jpg;

  # the login screen's wallpaper: the desktop's, blurred and dimmed, as behind a Mac's login window
  loginBackground = pkgs.runCommand "heap-login-background.jpg" { nativeBuildInputs = [ pkgs.imagemagick ]; } ''
    magick ${wallpaper} -resize 1920x1080^ -gravity center -extent 1920x1080 -blur 0x26 -modulate 68,115 \
      -quality 88 $out
  '';

  greeter = (import ../lib/pyapp.nix { inherit pkgs; }) {
    name = "heap-greeter";
    src = ../apps/greeter;
    wrapperArgs = [ "--set" "HEAP_GREETER_BG" "${loginBackground}" ];
  };

  session = pkgs.writeShellScript "heap-greeter-session" ''
    ${greeter}/bin/heap-greeter || exec ${pkgs.regreet}/bin/regreet
  '';

in
{
  # text while it starts, as on a Mac held at Command+V: kernel and service messages, no splash
  boot.plymouth.enable = lib.mkForce false;
  boot.consoleLogLevel = 6;
  boot.kernelParams = [ "systemd.show_status=true" ];

  services.greetd.settings.default_session.command =
    lib.mkForce "${pkgs.coreutils}/bin/env XCURSOR_THEME=Adwaita XCURSOR_PATH=/run/current-system/sw/share/icons ${pkgs.dbus}/bin/dbus-run-session ${pkgs.cage}/bin/cage -s -mlast -- ${session}";

  environment.systemPackages = [ greeter ];
}
