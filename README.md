# HeapOS: NixOS desktop

A macOS-like Linux desktop on NixOS, built on Hyprland: one bar at the top, search that takes a sentence, and system updates you can undo.

**[Website](https://os.soft-hoarders.com)** · **[Download](https://os.soft-hoarders.com/download)** · **[Documentation](https://os.soft-hoarders.com/docs)**

![HeapOS search answering a request to make the screen darker](https://os.soft-hoarders.com/img/search.png)

HeapOS has been installed in full on real hardware, but not on every kind of computer. The installer can erase a disk, use its free space beside another system, or replace one partition. Back up first: installing beside another system is new and has had less testing.

To build the installer yourself: `nix build .#nixosConfigurations.installer.config.system.build.isoImage`

HeapOS also comes as desktop and server editions on NixOS, Fedora and Debian, plus Lite for old computers. All the source is in [david-constantinescu/heap](https://github.com/david-constantinescu/heap).


## Licence

HeapOS is free software under the [GNU General Public License v3.0](LICENSE). Third-party software, drivers and pictures that come with it keep their own licences.
