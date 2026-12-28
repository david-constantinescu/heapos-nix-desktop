{ config, pkgs, lib, ... }:
let
  user = config.heap.user;
  power = pkgs.writeShellApplication {
    name = "heap-power";
    runtimeInputs = [ pkgs.fuzzel pkgs.systemd ];
    text = ''
      entries=(Lock "Log out" Restart "Shut down")
      [ -e /etc/heap-live ] && entries=("Log out" Restart "Shut down") # no password to unlock with
      choice=$(printf '%s\n' "''${entries[@]}" | fuzzel --dmenu --prompt 'Power  ' --lines "''${#entries[@]}") || exit 0
      case "$choice" in
        Lock) hyprlock -c /etc/xdg/hypr/hyprlock.conf ;;
        "Log out") uwsm stop ;;
        Restart) systemctl reboot ;;
        "Shut down") systemctl poweroff ;;
      esac
    '';
  };
  screenshot = pkgs.writeShellApplication {
    name = "heap-screenshot";
    runtimeInputs = [ pkgs.grim pkgs.slurp pkgs.wl-clipboard pkgs.libnotify pkgs.coreutils ];
    text = ''
      mkdir -p "$HOME/Pictures/Screenshots"
      file="$HOME/Pictures/Screenshots/$(date +%Y-%m-%d_%H-%M-%S).png"
      if [ "''${1:-}" = area ]; then grim -g "$(slurp)" "$file"; else grim "$file"; fi
      wl-copy < "$file"
      notify-send "Screenshot saved" "$file"
    '';
  };
  clipboard = pkgs.writeShellApplication {
    name = "heap-clipboard";
    runtimeInputs = [ pkgs.cliphist pkgs.fuzzel pkgs.wl-clipboard ];
    text = "cliphist list | fuzzel --dmenu --prompt 'Clipboard  ' | cliphist decode | wl-copy";
  };
  # nwg-drawer lists what a search finds alphabetically; patched so the closest name comes first
  drawer = pkgs.nwg-drawer.overrideAttrs (old: { patches = (old.patches or [ ]) ++ [ ./nwg-drawer-rank.patch ]; });
  # the grid of all apps (Super on its own), kept in memory so it opens at once
  apps = pkgs.writeShellApplication {
    name = "heap-apps";
    runtimeInputs = [ drawer pkgs.procps pkgs.coreutils ];
    text = ''
      # the copy in memory lists the apps it started with: start it again once they have changed
      state="''${XDG_RUNTIME_DIR:-/tmp}/heap-apps.seen"
      now=$({ for d in "$HOME/.local/share" "$HOME/.local/share/flatpak/exports/share" /var/lib/flatpak/exports/share \
                "$HOME/.nix-profile/share" "/etc/profiles/per-user/$(id -un)/share" /run/current-system/sw/share; do
              readlink -f "$d/applications"; ls -lL --time-style=+%s "$d/applications" 2>/dev/null
            done; true; } | cksum)
      running() { pgrep -x 'nwg-drawer|.nwg-drawer-wra' >/dev/null; }
      if [ "''${1:-}" != --daemon ] && running; then
        [ "$now" = "$(cat "$state" 2>/dev/null)" ] && exec nwg-drawer -open
        pkill -x 'nwg-drawer|.nwg-drawer-wra' || true
        for _ in 1 2 3 4 5 6 7 8 9 10; do running || break; sleep 0.1; done
      fi
      echo "$now" > "$state"
      flags=(-r -ovl -nocats -nofs -c 6 -is 64 -spacing 18 -wm uwsm -fm nautilus -term ptyxis -s drawer.css)
      [ "''${1:-}" = --daemon ] && exec nwg-drawer "''${flags[@]}"
      nwg-drawer "''${flags[@]}" &
      sleep 1
      exec nwg-drawer -open
    '';
  };
  # Super on its own: the grid of apps, or closes what is open
  super = pkgs.writeShellApplication {
    name = "heap-super";
    runtimeInputs = [ apps drawer pkgs.glib pkgs.gnugrep pkgs.hyprland ];
    text = builtins.readFile ../scripts/super.sh;
  };
  # the bar at the top, its control center and the app switcher
  dock = (import ../lib/pyapp.nix { inherit pkgs; }) {
    name = "heap-dock";
    src = ../apps/dock;
    extraInputs = [ pkgs.gtk4-layer-shell ];
    pythonDeps = p: [ p.pycairo ];
    runtimeDeps = [ pkgs.pulseaudio ]; # pactl, to hear about volume changes
    wrapperArgs = [ "--set HEAP_LAYER_SHELL ${pkgs.gtk4-layer-shell}/lib/libgtk4-layer-shell.so.0" ];
  };
  # app icons in the style of GNOME and Ubuntu: Yaru, plus its pictures under the names our apps ask for
  icons = pkgs.runCommand "heap-icons" { } ''
    theme=$out/share/icons/HeapOS
    mkdir -p $theme/apps
    printf '%s\n' '[Icon Theme]' 'Name=HeapOS' 'Inherits=Yaru,Adwaita,hicolor' \
      'Directories=apps' '[apps]' 'Size=128' 'MinSize=16' 'MaxSize=512' 'Type=Scalable' 'Context=Applications' \
      > $theme/index.theme
    # give app $1 the first of the other names that Yaru has; without one it keeps its own icon
    alias_icon() {
      name=$1; shift
      for other in "$@"; do
        found=$(find -L ${pkgs.yaru-theme}/share/icons/Yaru* -path '*apps*' -name "$other.svg" -print -quit || true)
        if [ -n "$found" ]; then cp -L "$found" "$theme/apps/$name.svg"; return 0; fi
        # some pictures (the image viewer's) exist only as PNG
        found=$(find -L ${pkgs.yaru-theme}/share/icons/Yaru* -path '*256x256/apps*' -name "$other.png" -print -quit || true)
        if [ -n "$found" ]; then cp -L "$found" "$theme/apps/$name.png"; return 0; fi
      done
    }
    alias_icon heap-store org.gnome.Software softwarecenter
    alias_icon org.heapos.Settings preferences-system org.gnome.Settings
    alias_icon firefox-devedition firefox-developer-edition firefox-nightly firefox
    alias_icon org.gnome.Ptyxis org.gnome.Terminal utilities-terminal
    alias_icon org.heapos.Preview org.gnome.eog org.gnome.Loupe image-viewer
    alias_icon vscode visual-studio-code com.visualstudio.code code
    alias_icon org.gnome.World.Iotas notes org.gnome.Notes
    alias_icon com.github.johnfactotum.Foliate books org.gnome.Books
  '';
in {
  imports = [ ./peripherals.nix ./nvidia.nix ./launcher.nix ./login.nix ./numlock.nix ./store.nix ./theme.nix ./welcome.nix ./adblock.nix ./web.nix ];

  # The app grid and search, as tidy as a Mac's: tools that Settings or the dock already reach are
  # left out (gvim is not even installed), and two apps go by the names the dock gives them.
  environment.extraSetup = ''
    entry() { # id: make this computer's copy of a desktop entry writable; fails if there is none
      f=$out/share/applications/$1.desktop
      [ -e "$f" ] || return 1
      cp --remove-destination "$(readlink -f "$f")" "$f"
      chmod u+w "$f"
    }
    for id in vim gvim uuctl hp-uiscan hplip nixos-manual nm-connection-editor nwg-displays \
              blueman-manager blueman-adapters org.pulseaudio.pavucontrol gtk3-demo gtk3-icon-browser \
              gtk3-widget-factory cups appimage-run htop; do
      if entry $id; then sed -i -e '/^NoDisplay=/d' -e 's/^\[Desktop Entry\]$/&\nNoDisplay=true/' "$f"; fi
    done
    # short lower-case app names, the same in the bar, the app grid and search
    ${pkgs.python3}/bin/python3 ${../apps/dock}/names.py $out/share/applications
  '';

  programs.hyprland = { enable = true; withUWSM = true; };
  programs.hyprlock.enable = true;
  # hyprlock switches this on by itself; hyprland.lua starts hypridle instead, and not on the USB stick
  services.hypridle.enable = lib.mkForce false;
  programs.dconf.enable = true;
  # Alt+Left and Alt+Right in a terminal jump from space to space (Ctrl goes by word)
  programs.bash.interactiveShellInit = ''
    bind '"\e[1;3D": vi-backward-bigword'
    bind '"\e[1;3C": vi-forward-bigword'
  '';
  # no close, minimise or maximise buttons in apps that draw their own window frame
  programs.dconf.profiles.user.databases = [
    { settings."org/gnome/desktop/wm/preferences".button-layout = ":"; }
    { settings."org/gnome/desktop/interface" = { icon-theme = "HeapOS"; clock-format = "12h"; cursor-size = lib.gvariant.mkInt32 18; }; }
    { settings."org/gtk/settings/file-chooser".clock-format = "12h"; }
    { settings."org/gtk/gtk4/settings/file-chooser".clock-format = "12h"; }
    { settings."org/gnome/Ptyxis/Shortcuts".close-tab = "<ctrl><shift>w|<ctrl>w"; }   # both close a tab: Ctrl+W as everywhere else, and the terminal's own
  ];

  # Apple keyboards: F1 to F12 are ordinary keys, Fn gives brightness, volume and the rest.
  # (Other laptops choose this in their firmware setup, usually called "Fn lock".)
  boot.extraModprobeConfig = "options hid_apple fnmode=2";
  # the same on Lenovo laptops, which have the switch in the system: their "Fn lock" on
  systemd.tmpfiles.rules = [ "w /sys/bus/platform/devices/VPC2004:*/fn_lock - - - - 1" ];
  # Fn + F is full screen: the compositor never sees Fn, so keyd turns the pair into Super + F
  services.keyd = {
    enable = true;
    keyboards.default = {
      ids = [ "*" ];
      settings = { main.fn = "layer(fnkey)"; fnkey.f = "M-f"; };
    };
  };
  # keep "no trackpad while typing" working through keyd's virtual keyboard
  environment.etc."libinput/local-overrides.quirks".text = ''
    [keyd keyboard]
    MatchUdevType=keyboard
    MatchName=keyd virtual keyboard
    AttrKeyboardIntegration=internal
  '';
  hardware.graphics.enable = true;
  services.power-profiles-daemon.enable = lib.mkDefault true; # Low Power Mode in the control center
  # GTK would draw with Vulkan, which is incomplete on Intel chips of the 2012 generation
  environment.sessionVariables.GSK_RENDERER = lib.mkDefault "gl";
  # No title bars either from toolkits that draw their own (GTK's are hidden by heap-theme's stylesheet).
  environment.sessionVariables.QT_WAYLAND_DISABLE_WINDOWDECORATION = "1";
  environment.sessionVariables.SDL_VIDEO_WAYLAND_ALLOW_LIBDECOR = "0";
  services.pipewire = { enable = true; alsa.enable = true; pulse.enable = true; };
  security.rtkit.enable = true;
  services.blueman.enable = true;
  services.udisks2.enable = true;
  services.upower.enable = true;
  services.gnome.gnome-keyring.enable = true;
  services.gnome.evolution-data-server.enable = true; # calendar, contacts, reminders
  services.gvfs.enable = true;
  services.gnome.sushi.enable = true; # Space in Files previews the selected file
  # the panel laid out like Quick Look: close and full screen on the left, "Open with …" on the right
  nixpkgs.overlays = [ (_final: prev: {
    sushi = prev.sushi.overrideAttrs (old: { patches = (old.patches or [ ]) ++ [ ./sushi-quicklook.patch ]; }
      # ARM images are built under emulation, where g-ir-scanner's Python does not load setuptools
      # and so has no distutils: hand it over on PYTHONPATH (ARM only, so x86 builds stay as they are)
      // prev.lib.optionalAttrs prev.stdenv.hostPlatform.isAarch64 (
        let
          site = "${prev.python3.pkgs.setuptools}/${prev.python3.sitePackages}";
          distutils = prev.runCommand "distutils-shim" { } "mkdir $out; ln -s ${site}/setuptools/_distutils $out/distutils";
        in { env = (old.env or { }) // { PYTHONPATH = "${distutils}:${site}:${site}/setuptools/_vendor"; }; }));
  }) ];
  services.printing.enable = true;

  # login screen; machines with heap.autoLogin go straight to the desktop once
  services.displayManager.regreet = {
    enable = true;
    theme = { name = "adw-gtk3-dark"; package = pkgs.adw-gtk3; };
    settings.GTK.application_prefer_dark_theme = true;
    settings.widget.clock.format = "%a %b %-d  %-I:%M %p";
  };
  services.greetd.settings.initial_session = lib.mkIf config.heap.autoLogin {
    command = "uwsm start -e -D Hyprland hyprland-uwsm.desktop";
    inherit user;
  };

  # restarted if it ever crashes: without it there is no bar and no app switching
  systemd.user.services.heap-dock = {
    description = "HeapOS dock";
    partOf = [ "graphical-session.target" ];
    after = [ "graphical-session.target" ];
    path = [ "/run/current-system/sw" ];
    serviceConfig = {
      ExecStart = "${dock}/bin/heap-dock";
      Restart = "on-failure";
      RestartSec = 1;
    };
  };

  # the password window. hyprpolkitagent crashes while drawing on machines without new enough graphics
  systemd.user.services.heap-polkit = {
    description = "HeapOS password window";
    partOf = [ "graphical-session.target" ];
    after = [ "graphical-session.target" ];
    environment.GTK_THEME = "adw-gtk3-dark";
    serviceConfig = {
      ExecStart = "${pkgs.polkit_gnome}/libexec/polkit-gnome-authentication-agent-1";
      Restart = "on-failure";
    };
  };

  # USB drives open by themselves; a HeapOS USB stick left in the port has nothing to open
  environment.etc."xdg/udiskie/config.yml".text = ''
    device_config:
      - id_label: HEAP_INSTALL
        ignore: true
      - id_label: EFIBOOT
        ignore: true
  '';

  environment.etc."xdg/mako/config".source = ../desktop/mako.conf;
  environment.etc."xdg/hypr/hyprland.lua".source = ../desktop/hyprland.lua;
  environment.etc."xdg/hypr/hypridle.conf".source = ../desktop/hypridle.conf;
  environment.etc."xdg/hypr/hyprlock.conf".source = ../desktop/hyprlock.conf;
  # a starter file for personal desktop settings, copied once and never overwritten
  environment.etc."xdg/heap/hyprland-user.lua".source = ../desktop/hyprland-user.lua;
  # Flathub apps read the same GTK stylesheet (written only if there is no override file yet)
  systemd.tmpfiles.settings."20-heap-flatpak"."/var/lib/flatpak/overrides/global".C = {
    mode = "0644";
    argument = "${pkgs.writeText "flatpak-overrides" "[Context]\nfilesystems=xdg-config/gtk-3.0:ro;xdg-config/gtk-4.0:ro;\n"}";
  };
  # Not a tmpfiles C rule: that copied the /etc link itself, leaving a read-only file in the home
  systemd.user.services.heap-user-config = {
    description = "Starter file for personal desktop settings";
    wantedBy = [ "default.target" ];
    serviceConfig.Type = "oneshot";
    script = ''
      file="$HOME/.config/heap/hyprland.lua"
      # computers set up before 0.3 have a link into the read-only store: replace it (not your own links)
      if [ -L "$file" ]; then
        case "$(readlink -f "$file")" in /nix/store/*-hyprland-user.lua) rm "$file" ;; esac
      fi
      if [ ! -e "$file" ] && [ ! -L "$file" ]; then
        install -D -m 0644 /etc/xdg/heap/hyprland-user.lua "$file"
      fi
    '';
  };
  environment.systemPackages = [
    ((import ../lib/pyapp.nix { inherit pkgs; } {
      name = "heap-preview";
      src = ../apps/preview;
      extraInputs = [ pkgs.poppler_gi ];
      pythonDeps = p: [ p.pypdf p.pycairo ];
    }).overrideAttrs (old: {
      installPhase = old.installPhase + ''
        install -Dm644 ${../apps/preview/org.heapos.Preview.desktop} $out/share/applications/org.heapos.Preview.desktop
      '';
    }))
  ] ++ [ power screenshot clipboard apps super dock icons pkgs.yaru-theme ] ++ (with pkgs; [
    drawer gtk3 fuzzel mako swaybg swayosd hypridle
    brightnessctl playerctl hyprsunset hyprpicker wf-recorder networkmanagerapplet pavucontrol udiskie cliphist wl-clipboard
    libnotify xdg-user-dirs adw-gtk3 adwaita-icon-theme apple-cursor nixos-icons glib gsettings-desktop-schemas
  ]);
  fonts.packages = with pkgs; [ inter noto-fonts noto-fonts-color-emoji nerd-fonts.jetbrains-mono ];
}
