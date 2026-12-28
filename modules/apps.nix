{ config, pkgs, lib, ... }:
let
  file = ../local/removed.json;
  removed = if builtins.pathExists file then builtins.fromJSON (builtins.readFile file) else [ ];
  listed = name: builtins.fromJSON (builtins.readFile (./. + "/${name}.json"));
  shipped = listed "preinstalled" ++ lib.optionals config.heap.extras (listed "extras");
  kept = lib.subtractLists removed shipped;
in {
  programs.firefox = { enable = lib.elem "firefox-devedition" kept; package = pkgs.firefox-devedition; };
  xdg.mime.defaultApplications = {
    "text/html" = "firefox-devedition.desktop";
    "x-scheme-handler/http" = "firefox-devedition.desktop";
    "x-scheme-handler/https" = "firefox-devedition.desktop";
    "application/pdf" = [ "org.heapos.Preview.desktop" "org.gnome.Papers.desktop" "firefox-devedition.desktop" ];
  } // lib.genAttrs (map (kind: "image/" + kind) [ "png" "jpeg" "gif" "webp" "svg+xml" "bmp" "tiff" "heif" "avif" ])
    (_: [ "org.heapos.Preview.desktop" ]); # as on a Mac, pictures and PDFs open in Preview
  # What HeapOS comes with: preinstalled.json, and extras.json when the installer's "Everyday apps" box was ticked.
  # Any of them can be uninstalled in the Store; local/removed.json remembers which.
  environment.systemPackages = map (name: pkgs.${name}) (lib.filter (name: name != "firefox-devedition") kept)
    ++ lib.optionals (lib.elem "file-roller" kept) (with pkgs; [ _7zz unar zip unzip zstd ]); # more kinds of archive
  # what the Store may uninstall
  environment.etc."heapos/preinstalled.json".text = builtins.toJSON shipped;
}
