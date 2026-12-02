#!/usr/bin/env python3
"""
DeckBoard - Ajustes de emulacion que EmuDeck puede deshacer.

Comprueba una serie de ajustes y SOLO corrige los que se hayan perdido
(por ejemplo, despues de "resetear" un emulador desde EmuDeck o de una actualizacion).
Se puede ejecutar tantas veces como se quiera: si todo esta bien, no toca nada.

- Antes de modificar un fichero guarda una copia en
  <Emulation>/_respaldo_no_borrar/deckboard_ajustes/<fecha>/
- Apunta cada cambio en <Emulation>/_respaldo_no_borrar/REGISTRO_MOVIMIENTOS.txt
- No toca la configuracion de un emulador que este abierto en ese momento.

Uso:
  python3 aplicar_ajustes.py             # aplica lo que falte
  python3 aplicar_ajustes.py --simular   # solo informa, no cambia nada
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
SIMULAR = "--simular" in sys.argv
TS = time.strftime("%Y%m%d_%H%M%S")
cambios = []


# ---------------------------------------------------------------- utilidades
def emulation_root():
    """Carpeta Emulation real segun EmuDeck (settings.sh), o ~/Emulation."""
    try:
        txt = open(f"{HOME}/.config/EmuDeck/settings.sh", encoding="utf-8").read()
        m = re.search(r'^emulationPath=(.*)$', txt, re.M)
        if m:
            p = m.group(1).replace('"', "").replace("'", "").strip()
            if os.path.isdir(p):
                return p
    except OSError:
        pass
    return f"{HOME}/Emulation"


EMU = emulation_root()
RESPALDO = f"{EMU}/_respaldo_no_borrar"


def abierto(patron):
    """True si hay un proceso cuyo comando coincide con el patron (regex)."""
    if os.environ.get("DECKBOARD_AJUSTES_FORZAR") == "1":   # solo para pruebas
        return False
    try:
        out = subprocess.run(["ps", "-eo", "args="], capture_output=True, text=True).stdout
    except OSError:
        return False
    return any(re.search(patron, l) for l in out.splitlines() if "aplicar_ajustes" not in l)


def leer(path):
    with open(path, encoding="utf-8", errors="surrogateescape") as f:
        return f.read()


def escribir(path, nuevo, motivo):
    """Guarda copia del original, escribe el nuevo contenido y lo registra."""
    if SIMULAR:
        cambios.append(f"[simulacro] {motivo}: {path}")
        return
    dest = os.path.join(RESPALDO, "deckboard_ajustes", TS, path.lstrip("/"))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(path):
        shutil.copy2(path, dest)
    with open(path, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write(nuevo)
    cambios.append(f"{motivo}: {path}")


def nombre_mando_steam():
    """Nombre que Steam da al mando virtual (depende del idioma de Steam)."""
    f = f"{HOME}/.local/share/Steam/config/virtualgamepadinfo.txt"
    try:
        m = re.search(r"^name=(.+)$", leer(f), re.M)
        if m:
            return m.group(1).strip()
    except OSError:
        pass
    return None


# ------------------------------------------------------- Dolphin: mandos
# En Modo Juego, Dolphin (flatpak) no recibe pulsaciones por SDL del mando virtual
# de Steam, pero si por evdev. Se pasa el jugador 1 a evdev con la misma asignacion.
DOLPHIN = f"{HOME}/.var/app/org.DolphinEmu.dolphin-emu/config/dolphin-emu"
EVDEV = "evdev/0/Microsoft X-Box 360 pad 0"
SDL_DECK = re.compile(r"^Device = SDL/0/.*(Steam[ \xa0]Deck|Steam Virtual Gamepad).*$")
SDL_A_EVDEV = {
    "Button S": "Button 0", "Button E": "Button 1", "Button W": "Button 2", "Button N": "Button 3",
    "Shoulder L": "Button 4", "Shoulder R": "Button 5", "Back": "Button 6", "Start": "Button 7",
    "Guide": "Button 8", "Thumb L": "Button 9", "Thumb R": "Button 10",
    "Trigger L": "Axis 2+", "Trigger R": "Axis 5+",
    "Pad N": "Axis 7-", "Pad S": "Axis 7+", "Pad W": "Axis 6-", "Pad E": "Axis 6+",
    "Left X-": "Axis 0-", "Left X+": "Axis 0+", "Left Y-": "Axis 1-", "Left Y+": "Axis 1+",
    "Right X-": "Axis 3-", "Right X+": "Axis 3+", "Right Y-": "Axis 4-", "Right Y+": "Axis 4+",
}


def _expr_sdl_a_evdev(v):
    def entre_comillas(m):
        t = m.group(1)
        if ":" in t:                       # ya apunta a otro dispositivo
            return m.group(0)
        return "`" + SDL_A_EVDEV[t] + "`" if t in SDL_A_EVDEV else m.group(0)
    v = re.sub(r"`([^`]*)`", entre_comillas, v)
    partes = re.split(r"(`[^`]*`)", v)
    for i, p in enumerate(partes):
        if not p.startswith("`"):
            partes[i] = re.sub(r"(?<![A-Za-z0-9 ])\b(Back|Start|Guide)\b(?![A-Za-z0-9])",
                               lambda m: "`" + SDL_A_EVDEV[m.group(1)] + "`", p)
    return "".join(partes)


def dolphin_mandos():
    ficheros = [f"{DOLPHIN}/WiimoteNew.ini", f"{DOLPHIN}/GCPadNew.ini", f"{DOLPHIN}/Hotkeys.ini"]
    ficheros += glob.glob(f"{DOLPHIN}/Profiles/*/*.ini")
    for path in ficheros:
        if not os.path.isfile(path):
            continue
        lineas = leer(path).split("\n")
        salida, activo, cambiado = [], False, False
        for l in lineas:
            if l.startswith("["):
                activo = False
            if SDL_DECK.match(l):
                activo, cambiado = True, True
                salida.append("Device = " + EVDEV)
                continue
            if activo and " = " in l and not l.startswith(("IR/Calibration", "IMU")):
                k, v = l.split(" = ", 1)
                l = k + " = " + _expr_sdl_a_evdev(v)
            salida.append(l)
        if cambiado:
            escribir(path, "\n".join(salida), "Dolphin: mando del jugador 1 de SDL a evdev")


# ------------------------------------------- Dolphin: widescreen por juego
# Juegos de Wii con 16:9 nativo: el "widescreen hack" no aporta nada y puede dar fallos.
WII_16_9 = {
    "RMAP01": "Mario Power Tennis (Wii)", "SMNE01": "New Super Mario Bros. Wii",
    "SMNP01": "New Super Mario Bros. Wii", "KMNP03": "New Super Mario Bros. Wii (mod)",
    "RMGP01": "Super Mario Galaxy", "RMGE01": "Super Mario Galaxy",
    "SOUE01": "Zelda Skyward Sword", "SOUP01": "Zelda Skyward Sword",
    "RSBP01": "Super Smash Bros. Brawl", "RSBE01": "Super Smash Bros. Brawl",
    "SF8P01": "Donkey Kong Country Returns", "SF8E01": "Donkey Kong Country Returns",
}


def dolphin_widescreen():
    gs = f"{DOLPHIN}/GameSettings"
    if not os.path.isdir(DOLPHIN):
        return
    for gid, nombre in WII_16_9.items():
        path = f"{gs}/{gid}.ini"
        s = leer(path) if os.path.exists(path) else f"# {nombre}\n"
        claves = {"wideScreenHack": "False", "AspectRatio": "0"}
        if "[Video_Settings]" in s:
            cabeza, resto = s.split("[Video_Settings]", 1)
            m = re.search(r"\n\[", resto)
            cuerpo, cola = (resto[:m.start()], resto[m.start():]) if m else (resto, "")
            for k, v in claves.items():
                if re.search(rf"^{k}\s*=", cuerpo, re.M):
                    cuerpo = re.sub(rf"^{k}\s*=.*$", f"{k} = {v}", cuerpo, flags=re.M)
                else:
                    cuerpo = cuerpo.rstrip("\n") + f"\n{k} = {v}\n"
            nuevo = cabeza + "[Video_Settings]" + cuerpo + cola
        else:
            nuevo = s.rstrip("\n") + "\n\n[Video_Settings]\n" + "".join(f"{k} = {v}\n" for k, v in claves.items())
        if nuevo != s:
            os.makedirs(gs, exist_ok=True)
            escribir(path, nuevo, f"Dolphin: sin widescreen hack en {nombre}")


# ------------------------------------------------- RMG (N64) y mGBA (GBA)
def rmg_nombre_mando(nombre):
    path = f"{HOME}/.var/app/com.github.Rosalie241.RMG/config/RMG/mupen64plus.cfg"
    if not nombre or not os.path.isfile(path):
        return
    s = leer(path)
    # Steam usa un espacio de no separacion (\xa0) en "Steam Deck"; se acepta cualquiera de los dos
    nuevo = re.sub(r'^DeviceName = "(Steam[ \xa0]Deck Controller|Mando de Steam[ \xa0]Deck)"$',
                   f'DeviceName = "{nombre}"', s, flags=re.M)
    if nuevo != s:
        escribir(path, nuevo, f"RMG: mando renombrado a '{nombre}'")


def mgba_perfil(nombre):
    path = f"{HOME}/.config/mgba/config.ini"
    if not nombre or nombre == "Steam Deck Controller" or not os.path.isfile(path):
        return
    s = leer(path)
    if f"[gba.input-profile.{nombre}]" in s:
        return
    m = re.search(r"^\[gba\.input-profile\.Steam Deck Controller\]\n(.*?)(?=^\[|\Z)", s, re.S | re.M)
    if m:
        nuevo = s.rstrip("\n") + f"\n\n[gba.input-profile.{nombre}]\n" + m.group(1).rstrip("\n") + "\n"
        escribir(path, nuevo, f"mGBA: perfil de mando para '{nombre}'")


# --------------------------------------------------------- DuckStation (PS1)
def duckstation_bios_pal():
    path = f"{HOME}/.local/share/duckstation/settings.ini"
    if not os.path.isfile(path):
        return
    bios = f"{EMU}/bios/psx"
    pal = next((f for f in ("scph5502.bin", "SCPH5502.BIN", "scph5552.bin") if os.path.isfile(f"{bios}/{f}")), None)
    if not pal:
        return
    s = leer(path)
    nuevo = re.sub(r"^PathPAL = SCPH1001\.BIN$", f"PathPAL = {pal}", s, flags=re.M, count=1)
    nuevo = re.sub(r"^SearchDirectory = .*/bios/psx$", f"SearchDirectory = {bios}", nuevo, flags=re.M, count=1)
    if nuevo != s:
        escribir(path, nuevo, "DuckStation: BIOS PAL para juegos europeos")


# ---------------------------------------------------------- Ryujinx (Switch)
def ryujinx():
    path = f"{HOME}/.config/Ryujinx/Config.json"
    if not os.path.isfile(path):
        return
    s = leer(path)
    try:
        c = json.loads(s)
    except ValueError:
        return
    dlc = f"{EMU}/storage/switch_actualizaciones_dlc"
    deseado = {
        "enable_fs_integrity_checks": False,
        "logging_enable_guest": False,
        "logging_enable_stub": False,
        "logging_enable_info": False,
        "show_console": False,
    }
    cambio = False
    for k, v in deseado.items():
        if k in c and c[k] != v:
            c[k] = v
            cambio = True
    if os.path.isdir(dlc) and "autoload_dirs" in c and dlc not in (c["autoload_dirs"] or []):
        c["autoload_dirs"] = (c["autoload_dirs"] or []) + [dlc]
        cambio = True
    if cambio:
        escribir(path, json.dumps(c, indent=2), "Ryujinx: carpeta de actualizaciones/DLC y ajustes de rendimiento")


# ------------------------------------------------------------- Eden (Switch)
def eden():
    path = f"{HOME}/.config/eden/qt-config.ini"
    if not os.path.isfile(path):
        return
    s = leer(path)
    nuevo = s
    for k, v in (("use_docked_mode", "0"), ("use_asynchronous_shaders", "true")):
        nuevo = re.sub(rf"^{k}=.*$", f"{k}={v}", nuevo, flags=re.M)
        nuevo = nuevo.replace(k + "\\default=true", k + "\\default=false")
    roms = f"{EMU}/roms/switch"
    if os.path.isdir(roms) and f"\\path={roms}" not in nuevo:
        m = re.search(r"^Paths\\gamedirs\\size=(\d+)$", nuevo, re.M)
        if m:
            n = int(m.group(1)) + 1
            nuevo = nuevo.replace(m.group(0), f"Paths\\gamedirs\\size={n}")
            nuevo = nuevo.rstrip("\n") + (
                f"\nPaths\\gamedirs\\{n}\\deep_scan=true\nPaths\\gamedirs\\{n}\\deep_scan\\default=false"
                f"\nPaths\\gamedirs\\{n}\\expanded=true\nPaths\\gamedirs\\{n}\\expanded\\default=false"
                f"\nPaths\\gamedirs\\{n}\\path={roms}\n")
    if nuevo != s:
        escribir(path, nuevo, "Eden: modo portatil, shaders asincronos y carpeta de juegos")


# --------------------------------------------------- ES-DE: 3DS con Azahar
def esde_3ds_azahar():
    path = f"{HOME}/ES-DE/gamelists/n3ds/gamelist.xml"
    if not glob.glob(f"{HOME}/Applications/azahar*.AppImage") or not os.path.isfile(path):
        return
    s = leer(path)
    nuevo = s.replace("<label>Citra (Standalone)</label>", "<label>Azahar (Standalone)</label>")
    if nuevo != s:
        escribir(path, nuevo, "ES-DE: 3DS con Azahar")


# ---------------------------------------------------------------- principal
def main():
    nombre = nombre_mando_steam()
    tareas = [
        (r"dolphin-emu", [dolphin_mandos, dolphin_widescreen]),
        (r"RMG|Rosalie241", [lambda: rmg_nombre_mando(nombre)]),
        (r"mGBA", [lambda: mgba_perfil(nombre)]),
        (r"duckstation|DuckStation", [duckstation_bios_pal]),
        (r"publish/Ryujinx", [ryujinx]),
        (r"Eden-Linux|/eden\b", [eden]),
        (r"es-de|ES-DE\.AppImage", [esde_3ds_azahar]),
    ]
    omitidos = []
    for patron, funcs in tareas:
        if abierto(patron):
            omitidos.append(patron)
            continue
        for f in funcs:
            try:
                f()
            except Exception as e:  # un fallo en un emulador no debe parar el resto
                cambios.append(f"ERROR en {getattr(f, '__name__', 'tarea')}: {e}")
    if cambios and not SIMULAR:
        os.makedirs(RESPALDO, exist_ok=True)
        with open(f"{RESPALDO}/REGISTRO_MOVIMIENTOS.txt", "a", encoding="utf-8") as r:
            for c in cambios:
                r.write(f"{time.strftime('%F %T')} [DeckBoard ajustes] {c}\n")
    print("\n".join(cambios) if cambios else "Todo en orden: no hacia falta cambiar nada.")
    if omitidos:
        print("Omitido porque estaba abierto:", ", ".join(omitidos))


if __name__ == "__main__":
    main()
