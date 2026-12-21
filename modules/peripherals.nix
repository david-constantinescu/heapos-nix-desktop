# Printers, scanners, controllers and graphics extras (desktop only)
{ config, pkgs, lib, ... }: {
  # some printer makers only ship drivers for PCs, so those are left out elsewhere
  services.printing.drivers = lib.filter (lib.meta.availableOn pkgs.stdenv.hostPlatform) (with pkgs; [
    gutenprint gutenprintBin hplip brlaser splix
    epson-escpr epson-escpr2 foomatic-db foomatic-db-ppds
  ] ++ lib.optional pkgs.stdenv.hostPlatform.isx86 pkgs.cnijfilter2);  # Canon's driver does not build on ARM
  services.avahi = { enable = true; nssmdns4 = true; };  # find network printers
  hardware.sane = { enable = true; extraBackends = [ pkgs.sane-airscan pkgs.hplip ]; };
  users.users.${config.heap.user}.extraGroups = [ "scanner" "lp" ];
  hardware.graphics.extraPackages = lib.optionals pkgs.stdenv.hostPlatform.isx86 (with pkgs; [ intel-media-driver intel-vaapi-driver ]);
  hardware.xpadneo.enable = true;          # Xbox controllers
  hardware.logitech.wireless.enable = true;
}
