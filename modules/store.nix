# HeapOS Store: the app, and the list it needs to tell included apps from added ones.
{ config, pkgs, lib, ... }:
let
  pyapp = import ../lib/pyapp.nix { inherit pkgs; };
  id = "org.heapos.Store";
  store = (pyapp {
    name = "heap-store";
    src = ../apps/store;
    runtimeDeps = [ pkgs.flatpak ]; # pkexec must stay the setuid one from /run/wrappers
    desktopName = "Store";
    appId = "org.heapos.Store";
    comment = "Install, remove and update apps";
    icon = "heap-store";
    categories = [ "System" "PackageManager" ];
  }).overrideAttrs (_: {
    postInstall = ''
      install -Dm644 data/heap-store.svg $out/share/icons/hicolor/scalable/apps/heap-store.svg
    '';
  });

  # websites in windows of their own (Apple's iCloud apps)
  webapp = pyapp {
    name = "heap-webapp";
    src = ../apps/webapp;
    extraInputs = [ pkgs.webkitgtk_6_0 pkgs.glib-networking ];
    runtimeDeps = [ pkgs.imagemagick ]; # rounds the icons it fetches
  };

  catalog = (builtins.fromJSON (builtins.readFile ../apps/store/catalog.json)).apps;
  added = builtins.fromJSON (builtins.readFile ../packages.json);
  pathOf = lib.splitString ".";
  exists = attr: lib.hasAttrByPath (pathOf attr) pkgs;
  nameOf = package:
    let result = builtins.tryEval (lib.getName package); in
    if result.success then result.value else null;

  installed = map (package: { inherit package; name = nameOf package; }) config.environment.systemPackages;
  installedNames = map (p: p.name) installed;
  addedNames = map (attr: nameOf (lib.getAttrFromPath (pathOf attr) pkgs)) (builtins.filter exists added);
  count = x: builtins.foldl' (n: y: if y == x then n + 1 else n) 0;

  # An app is "included" when it is on the system for another reason than packages.json.
  # Compared by name: modules may install a customised build (chromium, firefox).
  included = builtins.listToAttrs (lib.concatMap
    (app:
      let name = if app.nix != null && exists app.nix then nameOf (lib.getAttrFromPath (pathOf app.nix) pkgs) else null;
      in lib.optional (name != null && count name installedNames > count name addedNames) {
        name = app.id;
        value = "${(lib.findFirst (p: p.name == name) null installed).package}";
      })
    catalog);
in {
  environment.systemPackages = [ store webapp ];
  environment.etc."xdg/heap/store.json".text = builtins.toJSON {
    inherit included;
    added = builtins.listToAttrs (map
      (attr: { name = attr; value = "${lib.getAttrFromPath (pathOf attr) pkgs}"; })
      (builtins.filter exists added));
  };
}
