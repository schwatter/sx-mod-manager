<p align="center">
  <img src="ports/images/sx-mod-manager-marquee.png" alt="SX Mod Manager" width="600">
</p>

**SX Mod Manager** ist ein Mod-Manager für Switch-Emulatoren unter [Batocera](https://batocera.org).
Er läuft als Eintrag in der **Ports**-Liste und wird komplett mit dem Controller bedient:
Spiel wählen, Mods anhaken, fertig.

<p align="center">
  <img src="docs/games.png" width="49%"> <img src="docs/mods.png" width="49%">
</p>

## Funktionen

- **Erkennt deine Spiele automatisch.** Die Title-ID wird aus der Spieldatei gelesen (NSP, XCI, NSZ, XCZ), kryptische Dateinamen sind also egal. Namen und Bilder kommen aus deinen gescrapten EmulationStation-Daten, sonst aus titledb.
- **Zeigt die Spielversion** (z. B. 1.6.0) inklusive installiertem Update, damit du passende Mods wählen kannst.
- **Rund 1000 Mods für über 240 Spiele** aus bekannten GitHub-Sammlungen, also 60 FPS, Auflösung, Ultrawide, Grafik-Fixes und mehr.
- **Installieren und Entfernen per Knopfdruck**, wahlweise für Ryujinx, Eden/Citron oder beide.
- **Mod-Pakete werden aufgeteilt**, damit du z. B. nicht 60 FPS und 120 FPS gleichzeitig erwischst.
- **Tote Download-Links** werden automatisch über die Wayback Machine geladen.
- **Einstellungen mit Ordner-Browser:** Mod-Ordner je Emulator und den Spiele-Ordner wählst du mit dem Controller.

## Installation

Per SSH auf Batocera einloggen (Benutzer `root`, Passwort `linux`) und Folgendes ausführen:

```bash
curl -fsSL https://raw.githubusercontent.com/schwatter/sx-mod-manager/main/install.sh | bash
```

Danach erscheint **SX Mod Manager** in EmulationStation unter **Ports**. Falls nicht, aktualisierst du die Listen über *Start → Spieleinstellungen → Spielelisten aktualisieren*.

**Aktualisieren:** denselben Befehl noch einmal ausführen. Einstellungen und installierte Mods bleiben erhalten.

**Deinstallieren:**

```bash
curl -fsSL https://raw.githubusercontent.com/schwatter/sx-mod-manager/main/install.sh | bash -s -- --uninstall
```

Bereits installierte Mods in den Emulator-Ordnern bleiben dabei unangetastet.

### Voraussetzungen

- Batocera mit Switch-Emulation (Ryujinx und/oder Eden/Citron)
- `prod.keys` in `/userdata/bios/switch/`, die du für die Emulatoren ohnehin brauchst. Damit liest der Manager Title-ID und Version aus den Spieldateien.
- Internetverbindung

## Bedienung

| Taste | Funktion |
|---|---|
| Steuerkreuz / Stick | Navigieren |
| **A** | Auswählen, Mod installieren/entfernen |
| **B** | Zurück |
| **L / R** | Seitenweise blättern |
| **Start** | Speichern (Einstellungen), Beenden (Hauptmenü) |
| **Select + Start** | Sofort beenden |

Auf der Bildschirmtastatur löscht X ein Zeichen, Y setzt ein Leerzeichen, **B** bricht ab und Start bestätigt.

<p align="center"><img src="docs/settings.png" width="60%"></p>

## Ordner

| Was | Wo |
|---|---|
| App | `/userdata/system/sx-mod-manager/` |
| Starter | `/userdata/roms/ports/SX-Mod-Manager.sh` |
| Einstellungen | `/userdata/system/sx-mod-manager/config.json` |
| Log | `/userdata/system/logs/sx-mod-manager.log` |
| Mods Ryujinx (Standard) | `/userdata/saves/switch/ryujinx/mods/contents/<TitleID>/` |
| Mods Eden/Citron (Standard) | `/userdata/saves/switch/eden_citron/mods/<TitleID>/` |

## Mod-Quellen

Alle Mods stammen von ihren Autoren. Der Manager lädt sie nur herunter und legt sie in die richtigen Ordner. Vielen Dank an:

- [StevensND/switch-port-mods](https://github.com/StevensND/switch-port-mods)
- [StevensND/ue4-emuswitch-60fps](https://github.com/StevensND/ue4-emuswitch-60fps)
- [Kenji-NX/switch-pchtxt-mods](https://github.com/Kenji-NX/switch-pchtxt-mods)
- [Fl4sh9174/Switch-Ultrawide-Mods](https://github.com/Fl4sh9174/Switch-Ultrawide-Mods)
- [theboy181/switch-ptchtxt-mods](https://github.com/theboy181/switch-ptchtxt-mods)
- [Wollnashorn/switch-mods](https://github.com/Wollnashorn/switch-mods)
- [yuzu-mirror/yuzu-mod-archive](https://github.com/yuzu-mirror/yuzu-mod-archive)
- Spielnamen und Icons: [blawar/titledb](https://github.com/blawar/titledb)

Die Mod-Listen werden einen Tag lang zwischengespeichert. GitHub erlaubt ohne Anmeldung 60 Abfragen pro Stunde, ein Start braucht davon 6.

## Fehlersuche

Ports haben kein sichtbares Terminal, deshalb steht alles im Log:

```bash
cat /userdata/system/logs/sx-mod-manager.log
```

- **Spiel wird nicht erkannt:** `prod.keys` fehlt oder die Datei ist beschädigt. Das Log nennt die betroffenen Dateien.
- **Version fehlt:** Bei `.nsz`/`.xcz` (komprimiert) und bei Updates, die im Emulator („Install to NAND“) installiert sind, kann die Version nicht gelesen werden.
- **Mod wirkt nicht:** Prüfe, ob die Mod-Version zu deiner Spielversion passt. Sie steht oben in der Mod-Liste.

## Hinweis

Dieses Projekt enthält keine Spiele, Schlüssel oder Firmware und hilft nicht bei deren Beschaffung.
Es steht in keiner Verbindung zu Nintendo oder dem Batocera-Projekt.

## Lizenz

[MIT](LICENSE)
