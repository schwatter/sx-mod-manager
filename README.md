<p align="center">
  <img src="ports/images/sx-mod-manager-marquee.png" alt="SX Mod Manager" width="600">
</p>

**SX Mod Manager** is a mod manager for Switch emulators on [Batocera](https://batocera.org).
It shows up in the **Ports** list and is fully controller-driven: pick a game, tick the mods you want, done.

<p align="center">
  <img src="docs/games.png" width="49%"> <img src="docs/mods.png" width="49%">
</p>

## Features

- **Detects your games automatically.** The title ID is read from the game file itself (NSP, XCI, NSZ, XCZ), so cryptic file names don't matter. Names and artwork come from your scraped EmulationStation data, with titledb as a fallback.
- **Shows the installed game version** (e.g. 1.6.0, including updates), so you can pick mods that match.
- **About 1,000 mods for 240+ games** from well-known GitHub collections: 60 FPS, resolution, ultrawide, graphics fixes and more.
- **One-button install and removal** for Ryujinx, Eden/Citron or both.
- **Mod packs are split into single entries**, so you don't end up with 60 FPS and 120 FPS at the same time.
- **Dead download links** are fetched from the Wayback Machine automatically.
- **Settings with a folder browser:** choose the mod folder for each emulator and your games folder with the controller.

> The user interface is currently in German.

## Installation

Log in to Batocera via SSH (user `root`, password `linux`) and run:

```bash
curl -fsSL https://raw.githubusercontent.com/schwatter/sx-mod-manager/main/install.sh | bash
```

**SX Mod Manager** then appears in EmulationStation under **Ports**. If it doesn't, refresh the lists via *Start → Game Settings → Update Gamelists*.

**Update:** run the same command again. Your settings and installed mods are kept.

**Uninstall:**

```bash
curl -fsSL https://raw.githubusercontent.com/schwatter/sx-mod-manager/main/install.sh | bash -s -- --uninstall
```

Mods already installed in the emulator folders are left untouched.

### Requirements

- Batocera with Switch emulation (Ryujinx and/or Eden/Citron)
- `prod.keys` in `/userdata/bios/switch/`. The emulators need it anyway, and SX Mod Manager uses it to read the title ID and version from your game files.
- An internet connection

## Controls

| Button | Action |
|---|---|
| D-pad / stick | Navigate |
| **A** | Select, install/remove a mod |
| **B** | Back |
| **L / R** | Page up / down |
| **Start** | Save (settings), quit (main menu) |
| **Select + Start** | Quit immediately |

On-screen keyboard: X deletes a character, Y inserts a space, **B** cancels and Start confirms.

<p align="center"><img src="docs/settings.png" width="60%"></p>

## Folders

| What | Where |
|---|---|
| App | `/userdata/system/sx-mod-manager/` |
| Launcher | `/userdata/roms/ports/SX-Mod-Manager.sh` |
| Settings | `/userdata/system/sx-mod-manager/config.json` |
| Log | `/userdata/system/logs/sx-mod-manager.log` |
| Ryujinx mods (default) | `/userdata/saves/switch/ryujinx/mods/contents/<TitleID>/` |
| Eden/Citron mods (default) | `/userdata/saves/switch/eden_citron/mods/<TitleID>/` |

## Mod sources

All mods are made by their respective authors. SX Mod Manager only downloads them and puts them in the right place. Many thanks to:

- [StevensND/switch-port-mods](https://github.com/StevensND/switch-port-mods)
- [StevensND/ue4-emuswitch-60fps](https://github.com/StevensND/ue4-emuswitch-60fps)
- [Kenji-NX/switch-pchtxt-mods](https://github.com/Kenji-NX/switch-pchtxt-mods)
- [Fl4sh9174/Switch-Ultrawide-Mods](https://github.com/Fl4sh9174/Switch-Ultrawide-Mods)
- [theboy181/switch-ptchtxt-mods](https://github.com/theboy181/switch-ptchtxt-mods)
- [Wollnashorn/switch-mods](https://github.com/Wollnashorn/switch-mods)
- [yuzu-mirror/yuzu-mod-archive](https://github.com/yuzu-mirror/yuzu-mod-archive)
- Game names and icons: [blawar/titledb](https://github.com/blawar/titledb)

Mod lists are cached for one day. Without a login, GitHub allows 60 API requests per hour, and each start uses 6 of them.

## Troubleshooting

Ports have no visible terminal, so everything goes to the log:

```bash
cat /userdata/system/logs/sx-mod-manager.log
```

- **Game not detected:** `prod.keys` is missing or the file is damaged. The log lists the affected files.
- **No version shown:** versions can't be read from compressed files (`.nsz`/`.xcz`) or from updates installed inside the emulator ("Install to NAND").
- **Mod has no effect:** check that the mod's version matches your game version, which is shown at the top of the mod list.

## Disclaimer

This project contains no games, keys or firmware and does not help you obtain them.
It is not affiliated with Nintendo or the Batocera project.

## License

[MIT](LICENSE)
