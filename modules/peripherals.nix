# Printers, scanners, controllers and graphics extras (desktop only)
{ config, pkgs, ... }: {
  services.printing.drivers = with pkgs; [
    gutenprint gutenprintBin hplip brlaser splix
    epson-escpr epson-escpr2 cnijfilter2 foomatic-db foomatic-db-ppds
  ];
  services.avahi = { enable = true; nssmdns4 = true; };  # find network printers
  hardware.sane = { enable = true; extraBackends = [ pkgs.sane-airscan pkgs.hplip ]; };
  users.users.${config.heap.user}.extraGroups = [ "scanner" "lp" ];
  hardware.graphics.extraPackages = with pkgs; [ intel-media-driver intel-vaapi-driver ];
  hardware.xpadneo.enable = true;          # Xbox controllers
  hardware.logitech.wireless.enable = true;
}
