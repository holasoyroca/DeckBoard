#!/usr/bin/env python3
"""Create missing .cue sheets for single-track PS1 .bin dumps.

Uses the same rules as DeckBoard's ROM auditor:
  * the ROM folder is read from EmuDeck / ES-DE settings (internal SSD library),
  * a .bin already referenced by an existing .cue is left alone,
  * extra audio tracks ("(Track 2).bin", ...) never get their own .cue
    (that used to create broken duplicate games in ES-DE).

By default it only shows what it would do. Run with --apply to write the files.
"""
import os
import sys
import glob

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server import find_roms_root, _cue_references, _bin_needs_cue  # noqa: E402


def main():
    apply = "--apply" in sys.argv
    roms_root = find_roms_root()
    if not roms_root:
        print("No se encontró la carpeta de ROMs.")
        return 1
    psx = os.path.join(roms_root, "psx")
    folders = [psx] + [os.path.join(psx, d) for d in os.listdir(psx)
                       if os.path.isdir(os.path.join(psx, d)) and not os.path.islink(os.path.join(psx, d))]
    created = 0
    for folder in folders:
        referenced = set()
        for cue in glob.glob(os.path.join(glob.escape(folder), "*.[cC][uU][eE]")):
            referenced.update(r.lower() for r in _cue_references(cue))
        for bin_path in glob.glob(os.path.join(glob.escape(folder), "*.[bB][iI][nN]")):
            if not _bin_needs_cue(bin_path, referenced):
                continue
            filename = os.path.basename(bin_path)
            cue_path = bin_path[:-4] + ".cue"
            print(("Creando" if apply else "[simulación] Crearía") + f" CUE para: {os.path.relpath(bin_path, psx)}")
            if apply:
                with open(cue_path, "w", encoding="utf-8") as f:
                    f.write(f'FILE "{filename}" BINARY\n')
                    f.write('  TRACK 01 MODE2/2352\n')
                    f.write('    INDEX 01 00:00:00\n')
            created += 1
    if created == 0:
        print("No falta ningún .cue en", psx)
    elif not apply:
        print("\nEjecuta con --apply para crearlos.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
