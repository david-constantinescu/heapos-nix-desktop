# The first-boot guide (desktop). Hyprland starts it with --if-first-run.
{ pkgs, ... }:
let
  pyApp = import ../lib/pyapp.nix { inherit pkgs; };
in {
  environment.systemPackages = [
    ((pyApp {
      name = "heap-welcome";
      src = ../apps/welcome;
      desktopName = "Welcome guide";
      comment = "Set up HeapOS and learn your way around";
      categories = [ "System" ];
      appId = "org.heapos.Welcome";
      icon = "heap-welcome";
    }).overrideAttrs (old: {
      installPhase = old.installPhase + ''
        install -Dm644 ${../apps/welcome/icon.svg} $out/share/icons/hicolor/scalable/apps/heap-welcome.svg
      '';
    }))
  ];
}
