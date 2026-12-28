# The HeapOS USB stick: a live HeapOS desktop with "Install HeapOS" open on it, like the live images of
# Fedora or Ubuntu. If the desktop cannot start on a computer, the installer comes up alone in a
# minimal screen (kiosk.sh), and Ctrl+Alt+F2 always gives a console with `heap-install`.
{ config, pkgs, lib, modulesPath, self, disko, ... }:
let
  appId = "org.heapos.Installer"; # the window's id, so the dock shows the right icon
  app = ((import ../lib/pyapp.nix { inherit pkgs; }) {
    name = "heap-installer";
    src = ../apps/installer;
    desktopName = "Install HeapOS";
    comment = "Put HeapOS on this computer";
    inherit appId;
    icon = "heap-installer";
    extraInputs = with pkgs; [ adwaita-icon-theme librsvg ];
    runtimeDeps = with pkgs; [ networkmanager curl pciutils systemd ];
  }).overrideAttrs (old: {
    installPhase = old.installPhase + ''
      install -Dm644 ${./icon.svg} $out/share/icons/hicolor/scalable/apps/heap-installer.svg
    '';
  });
  # nix, nixos-install, nixos-enter and nixos-generate-config come from the live system
  engine = pkgs.writeShellScriptBin "heap-install" ''
    export PATH=${lib.makeBinPath (with pkgs; [ coreutils util-linux gnused jq git curl gawk gptfdisk parted dosfstools btrfs-progs e2fsprogs ntfs3g cryptsetup kbd ckbcomp networkmanager ])}:/run/wrappers/bin:/run/current-system/sw/bin:$PATH
    ${builtins.readFile ../scripts/install.sh}
  '';
  # install from another computer: heap-remote on gives the stick a one-time password for SSH
  remote = pkgs.writeShellScriptBin "heap-remote" ''
    export PATH=${lib.makeBinPath (with pkgs; [ coreutils gnused gawk iproute2 shadow ])}:/run/wrappers/bin:/run/current-system/sw/bin:$PATH
    ${builtins.readFile ../scripts/remote.sh}
  '';
  kiosk = pkgs.writeShellScript "heap-kiosk" ''
    export PATH=${lib.makeBinPath [ pkgs.coreutils pkgs.cage ]}:$PATH
    # draw in software, so it also works where the desktop could not start
    export WLR_RENDERER=pixman WLR_NO_HARDWARE_CURSORS=1 GSK_RENDERER=cairo GTK_A11Y=none
    ${builtins.readFile ./kiosk.sh}
  '';
  session = pkgs.writeShellScript "heap-live-session" ''
    started=$SECONDS
    uwsm start -e -D Hyprland hyprland-uwsm.desktop
    # a desktop that ends almost at once never came up: show the installer on its own
    if (( SECONDS - started < 90 )); then exec ${kiosk} ${app}/bin/heap-installer; fi
  '';
in {
  imports = [
    "${modulesPath}/installer/cd-dvd/installation-cd-base.nix"
    ../modules/options.nix
    ../modules/region.nix
    ../modules/drivers.nix
    ../modules/desktop.nix
  ];
  # a live system lives in memory: nothing to install apps into, and no first-boot guide
  disabledModules = [ ../modules/store.nix ../modules/welcome.nix ];

  nix.settings.experimental-features = [ "nix-command" "flakes" ];
  nixpkgs.config.allowUnfree = true;

  heap.user = "nixos"; # passwordless sudo and the networkmanager group, from the NixOS image
  heap.autoLogin = true;
  # the keys in ./authorized_keys may log in over SSH, here and on the installed system
  users.users.nixos.openssh.authorizedKeys.keys =
    builtins.filter (lib.hasPrefix "ssh-") (lib.splitString "\n" (builtins.readFile ./authorized_keys));
  services.greetd.settings.initial_session.command = lib.mkForce "${session}";

  # what an installed system is built from: no tests, no machine-specific extras
  environment.etc."heap".source = builtins.path {
    name = "heap-source";
    path = self;
    filter = path: _type: !(builtins.elem (baseNameOf path) [ "tests" "extras" "__pycache__" ".git" "local" ]);
  };
  environment.etc."heap-live".text = "live\n";

  # just enough to try the desktop; the installed system gets the full set of apps
  programs.firefox = { enable = true; package = pkgs.firefox-devedition; };
  environment.systemPackages = [
    pkgs.git
    pkgs.jq
    pkgs.nautilus
    pkgs.ptyxis
    pkgs.gnome-text-editor
    disko.packages.${pkgs.stdenv.hostPlatform.system}.disko
    app
    engine
    remote
  ];

  system.nixos.distroName = "HeapOS";
  networking.hostName = "heap-installer"; # reachable as heap-installer.local
  # the stick's own keys work at once; passwords are allowed but the account has none until heap-remote on
  services.openssh.settings = { PasswordAuthentication = lib.mkForce true; PermitEmptyPasswords = lib.mkForce false; PermitRootLogin = lib.mkForce "no"; };
  services.avahi.settings.publish = { "disable-publishing" = false; "publish-addresses" = true; };
  networking.networkmanager.enable = true;
  # (leave networking.wireless alone: NetworkManager turns it on to get wpa_supplicant, and without
  # that there is no Wi-Fi at all)
  zramSwap.enable = true; # evaluating the system happens in memory

  # never sleep halfway through an installation
  services.logind.settings.Login = { HandleLidSwitch = "ignore"; HandleLidSwitchExternalPower = "ignore"; };
  systemd.sleep.settings.Sleep = { AllowSuspend = "no"; AllowHibernation = "no"; AllowHybridSleep = "no"; AllowSuspendThenHibernate = "no"; };

  image.baseName = lib.mkForce "heap-live-${config.system.nixos.release}-${pkgs.stdenv.hostPlatform.uname.processor}";
  # scripts/install.sh refuses to erase a drive carrying this label
  isoImage.volumeID = lib.mkForce "HEAP_INSTALL";
  # much quicker to build than the default, and quicker to run from a stick
  isoImage.squashfsCompression = "zstd -Xcompression-level 6";
  # the stick's boot menu wears HeapOS's skin: the wallpaper, a rounded selection
  isoImage.grubTheme = import ../lib/grub-theme.nix { inherit pkgs; wallpaper = ../assets/wallpapers/grand-canyon-evening.jpg; logo = ../apps/installer/logo.svg; };

  services.getty.helpLine = lib.mkForce ''

    Text installer: type heap-install    Wi-Fi: nmtui
  '';
}
