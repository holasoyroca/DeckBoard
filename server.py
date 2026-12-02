#!/usr/bin/env python3
import os
import sys
import re
import json
import glob
import shutil
import socket
import threading
import mimetypes
import subprocess
from urllib.parse import urlparse, parse_qs
from http.server import HTTPServer, BaseHTTPRequestHandler

# Define base paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(BASE_DIR, "web")
VERSION = "1.2.0"

# Global variables for caching shader scan results
SHADER_CACHE = None
IS_SCANNING = False
FLATPAK_UPDATE_STATUS = "idle"
FLATPAK_UPDATE_LOG = ""
PREV_IDLE = 0
PREV_TOTAL = 0

CONSOLE_NAMES = {
    "3do": "3DO Interactive Multiplayer",
    "amiga": "Commodore Amiga",
    "arcade": "Arcade Games",
    "atari2600": "Atari 2600",
    "atari5200": "Atari 5200",
    "atari7800": "Atari 7800",
    "atari800": "Atari 800",
    "atarijaguar": "Atari Jaguar",
    "colecovision": "ColecoVision",
    "commodore64": "Commodore 64",
    "dreamcast": "Sega Dreamcast",
    "gamegear": "Sega Game Gear",
    "gba": "Game Boy Advance",
    "gbc": "Game Boy Color",
    "gb": "Game Boy",
    "gc": "Nintendo GameCube",
    "gamecube": "Nintendo GameCube",
    "genesis": "Sega Genesis / Mega Drive",
    "megadrive": "Sega Mega Drive",
    "mastersystem": "Sega Master System",
    "n64": "Nintendo 64",
    "nds": "Nintendo DS",
    "nes": "Nintendo Entertainment System",
    "snes": "Super Nintendo (SNES)",
    "pcengine": "PC Engine / TurboGrafx-16",
    "psx": "PlayStation 1",
    "ps1": "PlayStation 1",
    "ps2": "PlayStation 2",
    "ps3": "PlayStation 3",
    "psp": "PlayStation Portable",
    "psvita": "PlayStation Vita",
    "saturn": "Sega Saturn",
    "scummvm": "ScummVM Games",
    "sega32x": "Sega 32X",
    "segacd": "Sega CD / Mega CD",
    "switch": "Nintendo Switch",
    "wii": "Nintendo Wii",
    "wiiu": "Nintendo Wii U",
    "xbox": "Original Xbox",
    "bios": "System BIOS Files",
    "n3ds": "Nintendo 3DS",
    "3ds": "Nintendo 3DS",
    "ps4": "PlayStation 4",
    "model2": "Sega Model 2",
    "xbox360": "Xbox 360",
    "cloud": "Apps en la nube (EmuDeck)",
    "emulators": "Lanzadores de emuladores",
    "desktop": "Accesos de escritorio",
    "steam": "Accesos de Steam"
}

def get_local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('10.254.254.254', 1))
        ip = s.getsockname()[0]
    except Exception:
        ip = '127.0.0.1'
    finally:
        s.close()
    return ip

def get_installed_games():
    """Scan all standard Steam directories (SSD and SD cards) to map AppID to Game Name."""
    games = {}
    paths = [
        os.path.expanduser("~/.steam/steam/steamapps"),
        os.path.expanduser("~/.local/share/Steam/steamapps")
    ]
    sd_mounts = glob.glob("/run/media/deck/*")
    for sd in sd_mounts:
        sd_steamapps = os.path.join(sd, "steamapps")
        if os.path.exists(sd_steamapps):
            paths.append(sd_steamapps)
            
    for base_path in paths:
        if not os.path.exists(base_path):
            continue
        manifests = glob.glob(os.path.join(base_path, "appmanifest_*.acf"))
        for manifest in manifests:
            try:
                with open(manifest, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
                    appid_match = re.search(r'"appid"\s+"(\d+)"', content)
                    name_match = re.search(r'"name"\s+"([^"]+)"', content)
                    if appid_match and name_match:
                        games[appid_match.group(1)] = name_match.group(1)
            except Exception as e:
                print(f"Error parsing manifest {manifest}: {e}", file=sys.stderr)
    return games

def get_dir_size(path):
    """Recursively calculate the size of a directory in bytes."""
    total = 0
    try:
        with os.scandir(path) as it:
            for entry in it:
                if entry.is_file(follow_symlinks=False):
                    total += entry.stat(follow_symlinks=False).st_size
                elif entry.is_dir(follow_symlinks=False):
                    total += get_dir_size(entry.path)
    except Exception:
        pass
    return total

def scan_shaders_thread():
    """Runs in a background thread to calculate shadercache and compatdata sizes."""
    global SHADER_CACHE, IS_SCANNING
    IS_SCANNING = True
    try:
        installed_games = get_installed_games()
        paths = [
            os.path.expanduser("~/.steam/steam/steamapps"),
            os.path.expanduser("~/.local/share/Steam/steamapps")
        ]
        sd_mounts = glob.glob("/run/media/deck/*")
        for sd in sd_mounts:
            sd_steamapps = os.path.join(sd, "steamapps")
            if os.path.exists(sd_steamapps):
                paths.append(sd_steamapps)
        
        results = []
        seen_dirs = set()
        
        for base_path in paths:
            for folder in ["shadercache", "compatdata"]:
                folder_path = os.path.join(base_path, folder)
                if not os.path.exists(folder_path):
                    continue
                try:
                    with os.scandir(folder_path) as it:
                        for entry in it:
                            if entry.is_dir() and entry.name.isdigit():
                                appid = entry.name
                                key = (folder_path, folder, appid)
                                if key in seen_dirs:
                                    continue
                                seen_dirs.add(key)
                                
                                size = get_dir_size(entry.path)
                                if size < 1024:
                                    continue
                                    
                                is_orphan = appid not in installed_games
                                system_appids = ["0", "228980", "1382070", "1420100", "1826330", "1891320", "2124800", "2821190"]
                                if appid in system_appids:
                                    is_orphan = False
                                    game_name = f"Steam / Proton System Files (AppID: {appid})"
                                else:
                                    game_name = installed_games.get(appid, "Unknown Game / Non-Steam Game")
                                
                                results.append({
                                    "path": entry.path,
                                    "folder": folder,
                                    "appid": appid,
                                    "game_name": game_name,
                                    "size": size,
                                    "is_orphan": is_orphan
                                })
                except Exception as e:
                    print(f"Error scanning {folder_path}: {e}", file=sys.stderr)
        
        results.sort(key=lambda x: (not x["is_orphan"], -x["size"]))
        SHADER_CACHE = results
    except Exception as e:
        print(f"Error in scan thread: {e}", file=sys.stderr)
    finally:
        IS_SCANNING = False

# ---------------------------------------------------------------------------
# Emulation path discovery
# ---------------------------------------------------------------------------
# The source of truth is EmuDeck's own settings file (romsPath, biosPath, ...),
# then ES-DE's settings (ROMDirectory / MediaDirectory), then the standard
# ~/Emulation folder. MicroSD folders are only a last-resort legacy fallback:
# the active library lives on the internal SSD.
EMUDECK_SETTINGS = os.path.expanduser("~/.config/EmuDeck/settings.sh")
ESDE_SETTINGS = os.path.expanduser("~/ES-DE/settings/es_settings.xml")
BACKUP_FOLDER_NAME = "_respaldo_no_borrar"

def _read_emudeck_settings():
    """Parse simple KEY=value assignments from EmuDeck's settings.sh (never executed)."""
    values = {}
    try:
        with open(EMUDECK_SETTINGS, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                m = re.match(r'^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$', line.strip())
                if m:
                    raw = m.group(2).split(" #")[0].strip()
                    val = raw.replace('"', '').replace("'", "")
                    val = val.replace("$HOME", os.path.expanduser("~")).replace("${HOME}", os.path.expanduser("~"))
                    values[m.group(1)] = val
    except Exception:
        pass
    return values

def _read_esde_setting(name):
    try:
        with open(ESDE_SETTINGS, "r", encoding="utf-8", errors="ignore") as f:
            m = re.search(r'<string name="%s" value="([^"]*)"' % re.escape(name), f.read())
            if m and m.group(1):
                return os.path.expanduser(m.group(1).replace("%HOME%", "~"))
    except Exception:
        pass
    return None

def _first_existing_dir(candidates):
    for path in candidates:
        if path and os.path.isdir(path):
            return path
    return None

def _sd_candidates(*folders):
    paths = []
    for sd in glob.glob("/run/media/deck/*"):
        for folder in folders:
            paths.append(os.path.join(sd, folder))
    return paths

def find_emulation_root():
    """Root EmuDeck folder (contains roms/, bios/, saves/, storage/, tools/)."""
    cfg = _read_emudeck_settings()
    return _first_existing_dir([
        cfg.get("emulationPath"),
        os.path.expanduser("~/Emulation"),
    ] + _sd_candidates("Emulation"))

def _emudeck_subdir(key, sub, legacy):
    cfg = _read_emudeck_settings()
    root = find_emulation_root()
    return _first_existing_dir([
        cfg.get(key),
        os.path.join(root, sub) if root else None,
        os.path.expanduser("~/Emulation/" + sub),
        os.path.expanduser("~/" + sub),
    ] + _sd_candidates("Emulation/" + sub, legacy))

def find_roms_root():
    """Discover where the EmuDeck/ROMs folder is located (the one ES-DE actually reads)."""
    esde = _read_esde_setting("ROMDirectory")
    if esde and os.path.isdir(esde):
        return esde
    return _emudeck_subdir("romsPath", "roms", "roms")

def find_saves_root():
    """Discover where the EmuDeck/saves folder is located on the system."""
    return _emudeck_subdir("savesPath", "saves", "saves")

def find_storage_root():
    return _emudeck_subdir("storagePath", "storage", "storage")

def find_media_root():
    """ES-DE downloaded media (covers, videos...)."""
    esde = _read_esde_setting("MediaDirectory")
    if esde and os.path.isdir(esde):
        return esde
    cfg = _read_emudeck_settings()
    return _first_existing_dir([cfg.get("ESDEscrapData"),
                                os.path.expanduser("~/ES-DE/downloaded_media")])

def find_backup_root(create=False):
    """Folder where games are moved instead of being deleted (nothing is ever erased)."""
    root = find_emulation_root()
    if not root:
        return None
    path = os.path.join(root, BACKUP_FOLDER_NAME)
    if create:
        os.makedirs(path, exist_ok=True)
    return path

def is_path_inside(path, root):
    """Lexical containment check (does NOT resolve symlinks).
    EmuDeck links many save/BIOS folders to emulator data dirs (e.g. saves/retroarch/saves ->
    ~/.var/app/...), so a realpath() comparison would wrongly reject them."""
    if not path or not root:
        return False
    p = os.path.normpath(os.path.abspath(path))
    r = os.path.normpath(os.path.abspath(root))
    return p == r or p.startswith(r + os.sep)

def walk_following_links(top):
    """os.walk that follows EmuDeck's symlinked folders, but never loops and never
    descends into the Emulation root itself (saves/es-de/gamelists links to a parent
    of the whole library, which would mean zipping hundreds of GB)."""
    emu_root = find_emulation_root()
    blocked = os.path.realpath(emu_root) if emu_root else None
    seen = set()
    for root, dirs, files in os.walk(top, followlinks=True):
        real = os.path.realpath(root)
        if real in seen or (blocked and real == blocked):
            dirs[:] = []
            continue
        seen.add(real)
        dirs[:] = [d for d in dirs
                   if "_backup_" not in d
                   and not (blocked and os.path.realpath(os.path.join(root, d)) == blocked)]
        yield root, dirs, files

MAX_SAVE_FILE_SIZE = 256 * 1024 * 1024

def is_save_sized(path):
    """Save data is small; anything bigger is a game/firmware that ended up in a saves
    folder (e.g. ~/ES-DE/gamelists/switch) and must not be zipped into RAM."""
    try:
        return os.path.getsize(path) <= MAX_SAVE_FILE_SIZE
    except Exception:
        return False

def copy_tree_following_links(src, dst):
    """Real copy of a saves folder (follows symlinks so the backup holds actual data)."""
    for root, dirs, files in walk_following_links(src):
        rel = os.path.relpath(root, src)
        target_dir = os.path.join(dst, rel) if rel != "." else dst
        os.makedirs(target_dir, exist_ok=True)
        for name in files:
            s = os.path.join(root, name)
            if (os.path.islink(s) and not os.path.exists(s)) or not is_save_sized(s):
                continue
            try:
                shutil.copy2(s, os.path.join(target_dir, name))
            except Exception as e:
                print(f"Backup copy error {s}: {e}", file=sys.stderr)

def file_or_dir_size(path):
    if os.path.isdir(path):
        return get_dir_size(path)
    try:
        return os.path.getsize(path)
    except Exception:
        return 0

# ---------------------------------------------------------------------------
# ROM listing helpers (ES-DE aware)
# ---------------------------------------------------------------------------
# Files EmuDeck/ES-DE keep inside system folders that are not games.
ROM_NON_GAME_NAMES = {"media", "metadata.txt", "systeminfo.txt", "gamelist.xml",
                      "metadata.pegasus.txt", "readme.txt"}
# ES-DE treats a directory whose name ends with a game extension as a single game
# (e.g. Switch "Mario Kart 8 Deluxe.xci/").
DIR_AS_GAME_EXTS = (".xci", ".nsp", ".nsz", ".xcz", ".ps3", ".m3u", ".wux", ".wud", ".iso")
# A plain subfolder is a game when it holds a disc descriptor.
DISC_DESCRIPTOR_EXTS = (".cue", ".ccd", ".m3u", ".gdi", ".chd", ".iso", ".cso", ".rvz", ".pbp", ".mds")

def game_companion_files(path):
    """Files that belong to the same game as `path` (tracks of a .cue, .img/.sub of a .ccd, ...)."""
    folder, base = os.path.dirname(path), os.path.basename(path)
    low = base.lower()
    parts = []
    if low.endswith((".cue", ".gdi", ".m3u")):
        if low.endswith(".cue"):
            refs = _cue_references(path)
        else:
            refs = []
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        tok = line.strip().split()
                        if not tok or line.strip().startswith("#"):
                            continue
                        cand = [x.strip('"') for x in tok if "." in x]
                        if low.endswith(".m3u"):
                            cand = [line.strip()]
                        refs.extend(cand)
            except Exception:
                pass
        for r in refs:
            p = os.path.join(folder, r)
            if os.path.isfile(p) and os.path.dirname(os.path.abspath(p)) == os.path.abspath(folder):
                parts.append(os.path.basename(p))
    elif low.endswith(".ccd"):
        stem = os.path.splitext(base)[0]
        for ext in (".img", ".sub", ".IMG", ".SUB"):
            if os.path.isfile(os.path.join(folder, stem + ext)):
                parts.append(stem + ext)
    return sorted(set(parts) - {base})

def list_system_games(system_dir):
    """Return the games of a system folder the way ES-DE shows them.
    Tracks referenced by a .cue/.ccd are grouped under that descriptor."""
    games = []
    owned = {}
    try:
        for f in os.listdir(system_dir):
            if f.lower().endswith((".cue", ".ccd", ".gdi", ".m3u")):
                for part in game_companion_files(os.path.join(system_dir, f)):
                    owned[part] = f
    except Exception:
        pass
    try:
        with os.scandir(system_dir) as it:
            for entry in it:
                name = entry.name
                low = name.lower()
                if name.startswith(".") or low in ROM_NON_GAME_NAMES or low.endswith(".part"):
                    continue
                if name in owned:
                    continue
                try:
                    if entry.is_file():
                        st = entry.stat()
                        parts = game_companion_files(entry.path)
                        size = st.st_size + sum(os.path.getsize(os.path.join(system_dir, p)) for p in parts)
                        games.append({"name": name, "size": size, "mtime": int(st.st_mtime),
                                      "is_dir": False, "parts": parts})
                    elif entry.is_dir() and not entry.is_symlink():
                        is_game = low.endswith(DIR_AS_GAME_EXTS)
                        if not is_game:
                            is_game = any(f.lower().endswith(DISC_DESCRIPTOR_EXTS) for f in os.listdir(entry.path))
                        if is_game:
                            st = entry.stat()
                            games.append({"name": name, "size": get_dir_size(entry.path),
                                          "mtime": int(st.st_mtime), "is_dir": True})
                except Exception:
                    continue
    except Exception:
        pass
    games.sort(key=lambda x: x["name"].lower())
    return games

def count_system_games(system_dir):
    """Cheap game count (no directory sizes) using the same rules as list_system_games."""
    count = 0
    try:
        names = os.listdir(system_dir)
    except Exception:
        return 0
    owned = set()
    for f in names:
        if f.lower().endswith((".cue", ".ccd", ".gdi", ".m3u")):
            owned.update(game_companion_files(os.path.join(system_dir, f)))
    for name in names:
        low = name.lower()
        if name.startswith(".") or low in ROM_NON_GAME_NAMES or low.endswith(".part") or name in owned:
            continue
        p = os.path.join(system_dir, name)
        try:
            if os.path.isfile(p):
                count += 1
            elif os.path.isdir(p) and not os.path.islink(p):
                if low.endswith(DIR_AS_GAME_EXTS) or any(
                        f.lower().endswith(DISC_DESCRIPTOR_EXTS) for f in os.listdir(p)):
                    count += 1
        except Exception:
            continue
    return count

def move_to_backup(src_path, category):
    """Move a file/folder into the backup folder instead of deleting it. Returns new path."""
    # Safety net: never move a library root, a console folder or anything containing them.
    src_real = os.path.realpath(src_path)
    roms_root = find_roms_root()
    protected = [find_emulation_root(), roms_root, find_bios_root(), find_saves_root(),
                 find_storage_root(), find_media_root(), os.path.expanduser("~")]
    for p in protected:
        if p:
            pr = os.path.realpath(p)
            if src_real == pr or pr.startswith(src_real + os.sep):
                raise Exception("Operación bloqueada: no se puede mover una carpeta raíz de la biblioteca")
    if roms_root and os.path.dirname(src_real) == os.path.realpath(roms_root):
        raise Exception("Operación bloqueada: no se puede mover la carpeta completa de una consola")
    if ".." in category.split(os.sep):
        raise Exception("Categoría de respaldo no válida")
    backup_root = find_backup_root(create=True)
    if not backup_root:
        raise Exception("No se encontró la carpeta de Emulación para crear el respaldo")
    dest_dir = os.path.join(backup_root, category)
    os.makedirs(dest_dir, exist_ok=True)
    base = os.path.basename(src_path.rstrip("/"))
    dest = os.path.join(dest_dir, base)
    if os.path.exists(dest):
        import time
        dest = os.path.join(dest_dir, f"{time.strftime('%Y%m%d_%H%M%S')}_{base}")
    shutil.move(src_path, dest)
    try:
        with open(os.path.join(backup_root, "REGISTRO_MOVIMIENTOS.txt"), "a", encoding="utf-8") as log:
            import time
            log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} [DeckBoard] '{src_path}' -> '{dest}'\n")
    except Exception:
        pass
    return dest

def rename_media(system, old_stem, new_stem):
    """Keep ES-DE artwork in sync when a ROM is renamed."""
    media_root = find_media_root()
    if not media_root:
        return
    for f in glob.glob(os.path.join(glob.escape(os.path.join(media_root, system)), "*", glob.escape(old_stem) + ".*")):
        ext = os.path.splitext(f)[1]
        target = os.path.join(os.path.dirname(f), new_stem + ext)
        if not os.path.exists(target):
            try:
                os.rename(f, target)
            except Exception:
                pass

def get_sd_copy_status():
    """Progress of the background SD -> SSD game copy (copia-sd-emulacion service), if any."""
    root = find_emulation_root()
    if not root:
        return None
    log = os.path.join(root, "tools", "copia_sd", "progreso.log")
    lst = os.path.join(root, "tools", "copia_sd", "lista.tsv")
    if not os.path.exists(lst):
        return None
    total = done = 0
    try:
        with open(lst, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) == 2:
                    total += 1
                    if os.path.exists(parts[1]):
                        done += 1
    except Exception:
        pass
    last = ""
    try:
        with open(log, encoding="utf-8") as f:
            lines = f.read().strip().splitlines()
            last = lines[-1] if lines else ""
    except Exception:
        pass
    active = subprocess.run(["systemctl", "--user", "is-active", "copia-sd-emulacion"],
                            capture_output=True, text=True).stdout.strip() == "active"
    return {"total": total, "done": done, "last": last, "active": active}

def get_hwmon_paths():
    """Dynamically scan hwmon interfaces to find temperature and fan speed sources."""
    hwmon_paths = {"cpu_temp": None, "fan": None, "gpu_temp": None}
    for path in glob.glob("/sys/class/hwmon/hwmon*"):
        try:
            name_path = os.path.join(path, "name")
            if os.path.exists(name_path):
                with open(name_path, "r") as f:
                    name = f.read().strip()
                if name == "steamdeck_hwmon":
                    if os.path.exists(os.path.join(path, "temp1_input")):
                        hwmon_paths["cpu_temp"] = os.path.join(path, "temp1_input")
                    if os.path.exists(os.path.join(path, "fan1_input")):
                        hwmon_paths["fan"] = os.path.join(path, "fan1_input")
                elif name == "amdgpu":
                    if os.path.exists(os.path.join(path, "temp1_input")):
                        hwmon_paths["gpu_temp"] = os.path.join(path, "temp1_input")
        except Exception:
            pass
    return hwmon_paths

def get_cpu_usage():
    global PREV_IDLE, PREV_TOTAL
    try:
        with open('/proc/stat', 'r') as f:
            line = f.readline()
        parts = line.split()
        idle = float(parts[4]) + float(parts[5])
        non_idle = float(parts[1]) + float(parts[2]) + float(parts[3]) + float(parts[6]) + float(parts[7]) + float(parts[8])
        total = idle + non_idle
        
        diff_idle = idle - PREV_IDLE
        diff_total = total - PREV_TOTAL
        
        PREV_IDLE = idle
        PREV_TOTAL = total
        
        if diff_total == 0:
            return 0.0
        return round((1.0 - (diff_idle / diff_total)) * 100, 1)
    except Exception:
        return 0.0

def get_ram_usage():
    try:
        meminfo = {}
        with open('/proc/meminfo', 'r') as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2:
                    meminfo[parts[0].replace(':', '')] = int(parts[1])
        total = meminfo.get('MemTotal', 0)
        available = meminfo.get('MemAvailable', 0)
        used = total - available
        percent = round((used / total) * 100, 1) if total > 0 else 0
        return {
            "total": total * 1024,
            "used": used * 1024,
            "percent": percent
        }
    except Exception:
        return {"total": 0, "used": 0, "percent": 0}

def get_system_stats():
    internal = shutil.disk_usage("/home")
    sd_usage = None
    
    sd_mounts = glob.glob("/run/media/deck/*")
    if sd_mounts:
        sd_root = sd_mounts[0]
        try:
            sd_data = shutil.disk_usage(sd_root)
            sd_usage = {
                "total": sd_data.total,
                "used": sd_data.used,
                "free": sd_data.free,
                "percent": round((sd_data.used / sd_data.total) * 100, 1)
            }
        except Exception:
            pass
            
    hw_paths = get_hwmon_paths()
    cpu_temp = 0.0
    gpu_temp = 0.0
    fan_speed = 0
    
    try:
        if hw_paths["cpu_temp"]:
            with open(hw_paths["cpu_temp"], "r") as f:
                cpu_temp = round(float(f.read().strip()) / 1000.0, 1)
        if hw_paths["gpu_temp"]:
            with open(hw_paths["gpu_temp"], "r") as f:
                gpu_temp = round(float(f.read().strip()) / 1000.0, 1)
        if hw_paths["fan"]:
            with open(hw_paths["fan"], "r") as f:
                fan_speed = int(f.read().strip())
    except Exception:
        pass
        
    bat_percent = 0
    bat_status = "Unknown"
    bat_health = 100.0
    try:
        if os.path.exists("/sys/class/power_supply/BAT1"):
            with open("/sys/class/power_supply/BAT1/capacity", "r") as f:
                bat_percent = int(f.read().strip())
            with open("/sys/class/power_supply/BAT1/status", "r") as f:
                bat_status = f.read().strip()
            with open("/sys/class/power_supply/BAT1/charge_full", "r") as f:
                full = int(f.read().strip())
            with open("/sys/class/power_supply/BAT1/charge_full_design", "r") as f:
                design = int(f.read().strip())
            bat_health = round((full / design) * 100.0, 1)
    except Exception:
        pass
        
    ssh_active = False
    try:
        res = subprocess.run(["systemctl", "is-active", "sshd"], capture_output=True, text=True)
        ssh_active = res.stdout.strip() == "active"
    except Exception:
        pass
        
    return {
        "cpu_usage": get_cpu_usage(),
        "cpu_temp": cpu_temp,
        "gpu_temp": gpu_temp,
        "fan_speed": fan_speed,
        "ram": get_ram_usage(),
        "battery": {
            "percent": bat_percent,
            "status": bat_status,
            "health": bat_health
        },
        "storage": {
            "internal": {
                "total": internal.total,
                "used": internal.used,
                "free": internal.free,
                "percent": round((internal.used / internal.total) * 100, 1)
            },
            "sd": sd_usage
        },
        "ssh": {
            "active": ssh_active,
            "ip": get_local_ip()
        }
    }

def get_volume():
    try:
        res = subprocess.run(["amixer", "sget", "Master"], capture_output=True, text=True)
        out = res.stdout
        vol_match = re.search(r"\[(\d+)%\]", out)
        vol = int(vol_match.group(1)) if vol_match else 50
        muted = "[off]" in out or "[on]" not in out
        return vol, muted
    except Exception:
        return 50, False

def get_brightness():
    try:
        if not os.path.exists("/sys/class/backlight/amdgpu_bl0/brightness"):
            return 100
        with open("/sys/class/backlight/amdgpu_bl0/brightness", "r") as f:
            curr = int(f.read().strip())
        with open("/sys/class/backlight/amdgpu_bl0/max_brightness", "r") as f:
            max_val = int(f.read().strip())
        return int((curr / max_val) * 100)
    except Exception:
        return 100

def set_brightness(pct):
    try:
        if not os.path.exists("/sys/class/backlight/amdgpu_bl0/brightness"):
            return False
        pct = max(1, min(100, pct))
        with open("/sys/class/backlight/amdgpu_bl0/max_brightness", "r") as f:
            max_val = int(f.read().strip())
        val = int((pct / 100) * max_val)
        with open("/sys/class/backlight/amdgpu_bl0/brightness", "w") as f:
            f.write(str(val))
        return True
    except Exception as e:
        print(f"Error setting brightness: {e}", file=sys.stderr)
        return False

def get_ssh_active():
    try:
        res = subprocess.run(["systemctl", "is-active", "sshd"], capture_output=True, text=True)
        return res.stdout.strip() == "active"
    except Exception:
        return False

def flatpak_update_thread():
    global FLATPAK_UPDATE_STATUS, FLATPAK_UPDATE_LOG
    FLATPAK_UPDATE_STATUS = "updating"
    try:
        res = subprocess.run(["flatpak", "update", "-y"], capture_output=True, text=True)
        if res.returncode == 0:
            FLATPAK_UPDATE_STATUS = "success"
            FLATPAK_UPDATE_LOG = res.stdout
        else:
            FLATPAK_UPDATE_STATUS = "error"
            FLATPAK_UPDATE_LOG = res.stderr
    except Exception as e:
        FLATPAK_UPDATE_STATUS = "error"
        FLATPAK_UPDATE_LOG = str(e)

BIOS_REQUIREMENTS = {
    "playstation": {
        "name": "Sony PlayStation (PS1)",
        "folder": "psx",
        "files": [
            {"filename": "scph5501.bin", "desc": "BIOS recomendada (USA)"},
            {"filename": "scph5502.bin", "desc": "BIOS recomendada (Europa)"},
            {"filename": "scph5500.bin", "desc": "BIOS recomendada (Japón)"},
            {"filename": "scph1001.bin", "desc": "BIOS alternativa (USA)"}
        ]
    },
    "playstation2": {
        "name": "Sony PlayStation 2 (PS2)",
        "folder": "ps2",
        "files": [
            {"filename": "scph39001.bin", "desc": "BIOS recomendada (USA)"},
            {"filename": "scph70004.bin", "desc": "BIOS Europa v2.0 (SCPH-70004)"},
            {"filename": "scph70012.bin", "desc": "BIOS recomendada (Europa)"},
            {"filename": "scph50009.bin", "desc": "BIOS recomendada (Asia)"}
        ]
    },
    "dreamcast": {
        "name": "Sega Dreamcast",
        "folder": "dc",
        "files": [
            {"filename": "dc_boot.bin", "desc": "BIOS de arranque (Obligatorio)"},
            {"filename": "dc_flash.bin", "desc": "Archivo flash de configuración"}
        ]
    },
    "segacd": {
        "name": "Sega CD / Mega CD",
        "folder": "",
        "files": [
            {"filename": "bios_CD_U.bin", "desc": "BIOS Sega CD (USA)"},
            {"filename": "bios_CD_E.bin", "desc": "BIOS Mega CD (Europa)"},
            {"filename": "bios_CD_J.bin", "desc": "BIOS Mega CD (Japón)"}
        ]
    },
    "saturn": {
        "name": "Sega Saturn",
        "folder": "",
        "files": [
            {"filename": "saturn_bios.bin", "desc": "BIOS Sega Saturn (Obligatorio)"}
        ]
    },
    "switch": {
        "name": "Nintendo Switch (Ryujinx)",
        "folder": "ryujinx/keys",
        "files": [
            {"filename": "prod.keys", "desc": "Claves de encriptación de juegos (Obligatorio)"},
            {"filename": "title.keys", "desc": "Claves de títulos (Opcional)"}
        ]
    },
    "switch_eden": {
        "name": "Nintendo Switch (Yuzu)",
        "folder": "yuzu/keys",
        "files": [
            {"filename": "prod.keys", "desc": "Claves de encriptación de juegos (Obligatorio)"},
            {"filename": "title.keys", "desc": "Claves de títulos (Opcional)"}
        ]
    }
}

def find_bios_root():
    return _emudeck_subdir("biosPath", "bios", "bios")

# ---------------------------------------------------------------------------
# ROM compatibility audit
# ---------------------------------------------------------------------------
CD_SYSTEMS = ["psx", "segacd", "saturn", "neogeocd", "3do", "pcenginecd", "ps2"]
DISC_SYSTEMS = ["psx", "ps2", "psp", "gc", "wii", "wiiu", "switch", "n3ds", "ps3", "saturn", "segacd", "dreamcast"]
TRACK_RE = re.compile(r"\(Track 0*([0-9]+)\)", re.IGNORECASE)

def _cue_references(cue_path):
    refs = []
    try:
        with open(cue_path, "r", encoding="utf-8", errors="ignore") as f:
            for m in re.finditer(r'FILE\s+"([^"]+)"', f.read(), re.IGNORECASE):
                refs.append(m.group(1))
    except Exception:
        pass
    return refs

def _bin_needs_cue(bin_path, referenced_lower):
    """A .bin only needs a generated .cue when no existing .cue uses it and it is not
    an extra audio track of a multi-track disc (Track 2, 3...). Creating cues for
    audio tracks produces broken duplicate games in ES-DE."""
    name = os.path.basename(bin_path)
    if name.lower() in referenced_lower:
        return False
    m = TRACK_RE.search(name)
    if m and int(m.group(1)) > 1:
        return False
    return not os.path.exists(bin_path[:-4] + ".cue")

def _is_3ds_encrypted(path):
    """True when the .3ds is really encrypted (Citra/Azahar can't run it without keys).
    Many 'Decrypted' dumps keep the crypto flag set; Citra accepts those as long as the
    ExeFS is plaintext, so that is what we check."""
    import struct
    try:
        with open(path, "rb") as f:
            f.seek(0x100)
            if f.read(4) != b"NCSD":
                return False
            f.seek(0x120)
            off = struct.unpack("<I", f.read(4))[0] * 0x200
            f.seek(off + 0x18F)
            if f.read(1)[0] & 0x04:
                return False
            f.seek(off + 0x1A0)
            exefs = struct.unpack("<I", f.read(4))[0] * 0x200
            if exefs == 0:
                return False
            f.seek(off + exefs)
            return f.read(5) != b".code"
    except Exception:
        return False

def audit_roms(roms_root):
    issues = []
    def add(system, filename, text, fixable=False, kind=""):
        issues.append({"system": system, "filename": filename, "issue": text,
                       "fixable": fixable, "kind": kind})

    # 1. CD-based systems: missing/broken .cue sheets (top level and one subfolder level)
    for sys_name in CD_SYSTEMS:
        sys_path = os.path.join(roms_root, sys_name)
        if not os.path.isdir(sys_path):
            continue
        folders = [sys_path] + [os.path.join(sys_path, d) for d in os.listdir(sys_path)
                                if os.path.isdir(os.path.join(sys_path, d)) and not os.path.islink(os.path.join(sys_path, d))]
        for folder in folders:
            rel_prefix = "" if folder == sys_path else os.path.basename(folder) + "/"
            cues = glob.glob(os.path.join(glob.escape(folder), "*.[cC][uU][eE]"))
            referenced = set()
            for cue in cues:
                refs = _cue_references(cue)
                referenced.update(r.lower() for r in refs)
                missing = [r for r in refs if not os.path.exists(os.path.join(folder, r))]
                if missing:
                    add(sys_name, rel_prefix + os.path.basename(cue),
                        "El .cue apunta a archivos que no existen (" + ", ".join(missing) +
                        "). Juego incompleto: consigue el archivo que falta o muévelo al respaldo.",
                        kind="cue_broken")
            for b in glob.glob(os.path.join(glob.escape(folder), "*.[bB][iI][nN]")):
                if _bin_needs_cue(b, referenced):
                    add(sys_name, rel_prefix + os.path.basename(b),
                        "Falta archivo .cue (Requerido para formato .bin)", fixable=True, kind="missing_cue")
            for e in glob.glob(os.path.join(glob.escape(folder), "*.[eE][cC][mM]")):
                add(sys_name, rel_prefix + os.path.basename(e),
                    "Archivo .ecm (comprimido). Los emuladores no lo leen: hay que descomprimirlo a .bin/.cue.",
                    kind="ecm")

    # 2. Same game in several formats (shows up repeated in ES-DE)
    for sys_name in ["psx", "ps2", "psp", "gc", "wii"]:
        sys_path = os.path.join(roms_root, sys_name)
        if not os.path.isdir(sys_path):
            continue
        stems = {}
        for f in os.listdir(sys_path):
            low = f.lower()
            if low.endswith((".cue", ".chd", ".iso", ".cso", ".rvz", ".wbfs", ".pbp")):
                stems.setdefault(os.path.splitext(f)[0].strip().lower(), []).append(f)
        for files in stems.values():
            if len(files) > 1:
                add(sys_name, " + ".join(sorted(files)),
                    "El mismo juego está en varios formatos y saldrá repetido en ES-DE. Deja uno (mejor .chd/.rvz) y mueve el resto al respaldo.",
                    kind="duplicate")

    # 3. Naming problems and archives in disc-based systems
    for sys_name in DISC_SYSTEMS:
        sys_path = os.path.join(roms_root, sys_name)
        if not os.path.isdir(sys_path):
            continue
        for filename in os.listdir(sys_path):
            filepath = os.path.join(sys_path, filename)
            if not os.path.isfile(filepath):
                continue
            lower_name = filename.lower()
            if lower_name.endswith((".zip", ".7z", ".rar")) and sys_name not in ("n3ds",):
                add(sys_name, filename, "Archivo comprimido. ES-DE no lo abre en esta consola, debes extraerlo.", kind="archive")
            if re.search(r"\.(iso|chd|wbfs|rvz|cso|3ds|nsp|xci)\.\1$", lower_name):
                add(sys_name, filename, "Doble extensión detectada (ej. .iso.iso). Se puede quitar una.", fixable=True, kind="double_ext")
            elif re.search(r"\s+\.[a-z0-9]{2,4}$", lower_name):
                add(sys_name, filename, "Espacio en blanco antes de la extensión. Se puede quitar el espacio.", fixable=True, kind="space_ext")
            if lower_name.endswith(".part"):
                import time
                if time.time() - os.path.getmtime(filepath) > 600:  # not being written right now
                    add(sys_name, filename, "Copia/subida incompleta (.part) abandonada.", kind="partial")

    # 4. Nintendo Switch: ES-DE shows "Game.xci/" folders as one game
    sw = os.path.join(roms_root, "switch")
    if os.path.isdir(sw):
        for name in os.listdir(sw):
            p = os.path.join(sw, name)
            if os.path.isdir(p) and not os.path.islink(p) and name.lower().endswith(DIR_AS_GAME_EXTS):
                roms = [f for f in os.listdir(p) if f.lower().endswith((".xci", ".nsp", ".nsz", ".xcz"))]
                if not roms:
                    add("switch", name, "La carpeta no contiene el juego (solo certificados .bin). Saldrá en ES-DE pero no arrancará.", kind="switch_empty")
                elif all(os.path.getsize(os.path.join(p, f)) < 100 * 1024 * 1024 for f in roms):
                    add("switch", name, "El archivo del juego ocupa menos de 100 MB: volcado truncado/incompleto.", kind="switch_truncated")

    # 5. Nintendo 3DS encrypted dumps
    n3 = os.path.join(roms_root, "n3ds")
    if os.path.isdir(n3):
        for name in os.listdir(n3):
            if name.lower().endswith(".3ds") and _is_3ds_encrypted(os.path.join(n3, name)):
                add("n3ds", name, "ROM cifrada: Citra/Azahar no puede abrirla. Necesitas una versión descifrada.", kind="3ds_encrypted")
    return issues

def _read_ini_values(path, keys):
    out = {}
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            section = ""
            for line in f:
                line = line.strip()
                if line.startswith("["):
                    section = line.strip("[]")
                    continue
                if "=" in line:
                    k, v = [x.strip() for x in line.split("=", 1)]
                    if (section, k) in keys:
                        out[(section, k)] = v
    except Exception:
        pass
    return out

def get_configured_bios():
    """BIOS files the emulators are actually configured to use, keyed by BIOS_REQUIREMENTS id.
    Returns {sys_key: [{"rel": path relative to bios root, "emulator": name}]}."""
    bios_root = find_bios_root()
    result = {}
    if not bios_root:
        return result
    # DuckStation (PS1)
    for ini in [os.path.expanduser("~/.local/share/duckstation/settings.ini"),
                os.path.expanduser("~/.var/app/org.duckstation.DuckStation/config/duckstation/settings.ini")]:
        v = _read_ini_values(ini, {("BIOS", "SearchDirectory"), ("BIOS", "PathPAL"),
                                   ("BIOS", "PathNTSCU"), ("BIOS", "PathNTSCJ")})
        folder = v.get(("BIOS", "SearchDirectory"))
        if not folder:
            continue
        if not os.path.isabs(folder):
            folder = os.path.normpath(os.path.join(os.path.dirname(ini), folder))
        for key in ("PathPAL", "PathNTSCU", "PathNTSCJ"):
            name = v.get(("BIOS", key))
            if name and is_path_inside(os.path.join(folder, name), bios_root):
                rel = os.path.relpath(os.path.join(folder, name), bios_root)
                entries = result.setdefault("playstation", [])
                if rel not in [e["rel"] for e in entries]:
                    entries.append({"rel": rel, "emulator": "DuckStation"})
        break
    # PCSX2 (PS2) - AppImage first, then Flatpak
    for ini in [os.path.expanduser("~/.config/PCSX2/inis/PCSX2.ini"),
                os.path.expanduser("~/.var/app/net.pcsx2.PCSX2/config/PCSX2/inis/PCSX2.ini")]:
        v = _read_ini_values(ini, {("Folders", "Bios"), ("Filenames", "BIOS")})
        folder, name = v.get(("Folders", "Bios")), v.get(("Filenames", "BIOS"))
        if folder and name and is_path_inside(os.path.join(folder, name), bios_root):
            result.setdefault("playstation2", []).append(
                {"rel": os.path.relpath(os.path.join(folder, name), bios_root), "emulator": "PCSX2"})
            break
    return result

class CompanionRequestHandler(BaseHTTPRequestHandler):
    
    def log_message(self, format, *args):
        try:
            if len(args) > 0:
                msg = str(args[0])
                if "GET /api/" in msg or "POST /api/" in msg:
                    print(f"[API] {msg} - {args[1] if len(args) > 1 else ''}", file=sys.stderr)
        except Exception:
            pass

    def handle_api_get(self, path, query_str):
        query = parse_qs(query_str)
        
        if path == "/api/stats":
            stats = get_system_stats()
            stats["version"] = VERSION
            self.send_json(stats)
            
        elif path == "/api/shaders":
            global SHADER_CACHE, IS_SCANNING
            if IS_SCANNING:
                self.send_json({"status": "scanning", "shaders": []})
            elif SHADER_CACHE is None:
                threading.Thread(target=scan_shaders_thread).start()
                self.send_json({"status": "scanning", "shaders": []})
            else:
                self.send_json({"status": "ready", "shaders": SHADER_CACHE})
                
        elif path == "/api/roms/systems":
            roms_root = find_roms_root()
            if not roms_root:
                self.send_json({"error": "No ROM directory found", "systems": []}, status=404)
                return
                
            systems = []
            try:
                with os.scandir(roms_root) as it:
                    for entry in it:
                        if entry.is_dir() and not entry.name.startswith((".", "_")):
                            count = count_system_games(entry.path)

                            systems.append({
                                "id": entry.name,
                                "name": CONSOLE_NAMES.get(entry.name.lower(), entry.name.capitalize()),
                                "count": count
                            })
                systems.sort(key=lambda x: x["name"])
                self.send_json({"roms_root": roms_root, "systems": systems})
            except Exception as e:
                self.send_json({"error": str(e), "systems": []}, status=500)
                
        elif path == "/api/roms/files":
            system = query.get("system", [None])[0]
            if not system:
                self.send_json({"error": "Missing system parameter"}, status=400)
                return
                
            roms_root = find_roms_root()
            if not roms_root:
                self.send_json({"error": "No ROM directory found"}, status=404)
                return
            system = os.path.basename(system.strip("/"))
            system_dir = os.path.join(roms_root, system)

            if system in ("", ".", "..") or not is_path_inside(system_dir, roms_root) or not os.path.isdir(system_dir):
                self.send_json({"error": "Access Denied / Invalid System"}, status=403)
                return

            try:
                self.send_json({"files": list_system_games(system_dir)})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
                
        elif path == "/api/roms/audit":
            roms_root = find_roms_root()
            if not roms_root:
                self.send_json({"error": "No ROMs directory found", "issues": []}, status=404)
                return
            
            issues = audit_roms(roms_root)
            self.send_json({"issues": issues})

        elif path == "/api/system/paths":
            self.send_json({
                "emulation": find_emulation_root() or "No detectado",
                "roms": find_roms_root() or "No detectado",
                "bios": find_bios_root() or "No detectado",
                "saves": find_saves_root() or "No detectado",
                "storage": find_storage_root() or "No detectado",
                "media": find_media_root() or "No detectado",
                "backup": find_backup_root() or "No detectado",
                "steam": os.path.expanduser("~/.local/share/Steam/steamapps"),
                "sd_copy": get_sd_copy_status()
            })

        elif path == "/api/saves/systems":
            saves_root = find_saves_root()
            if not saves_root:
                self.send_json({"error": "No saves directory found", "systems": []}, status=404)
                return
                
            systems = []
            try:
                with os.scandir(saves_root) as it:
                    for entry in it:
                        if entry.is_dir() and not entry.name.startswith(".") and not "_backup_" in entry.name:
                            size = sum(os.path.getsize(os.path.join(r, f))
                                       for r, _, fs in walk_following_links(entry.path) for f in fs
                                       if os.path.exists(os.path.join(r, f)) and is_save_sized(os.path.join(r, f)))
                            systems.append({
                                "id": entry.name,
                                "name": CONSOLE_NAMES.get(entry.name.lower(), entry.name.capitalize()),
                                "size": size
                            })
                systems.sort(key=lambda x: x["name"])
                self.send_json({"saves_root": saves_root, "systems": systems})
            except Exception as e:
                self.send_json({"error": str(e), "systems": []}, status=500)
                
        elif path == "/api/memcards/systems":
            saves_root = find_saves_root() or os.path.expanduser("~/Emulation/saves")
            MEMCARDS_DIRS = [
                {"id": "psx_duck", "name": "PS1 (DuckStation)", "path": os.path.join(saves_root, "duckstation/saves")},
                {"id": "psx_retro", "name": "PS1 (RetroArch)", "path": os.path.join(saves_root, "retroarch/saves")},
                {"id": "ps2_pcsx2", "name": "PS2 (PCSX2)", "path": os.path.join(saves_root, "pcsx2/saves")},
                {"id": "gc_dolphin", "name": "GameCube (Dolphin)", "path": os.path.join(saves_root, "dolphin/GC")},
                {"id": "psp_ppsspp", "name": "PSP (PPSSPP)", "path": os.path.join(saves_root, "ppsspp/saves")}
            ]
            self.send_json({"systems": MEMCARDS_DIRS})

        elif path == "/api/memcards/files":
            system = query.get("system", [None])[0]
            if not system:
                self.send_json({"error": "Missing system parameter"}, status=400)
                return
                
            MEMCARDS_DIRS = {
                "psx_duck": "duckstation/saves",
                "psx_retro": "retroarch/saves",
                "ps2_pcsx2": "pcsx2/saves",
                "gc_dolphin": "dolphin/GC",
                "psp_ppsspp": "ppsspp/saves"
            }
            if system not in MEMCARDS_DIRS:
                self.send_json({"error": "Invalid system"}, status=400)
                return
                
            saves_root = find_saves_root()
            if not saves_root:
                self.send_json({"error": "No saves directory found"}, status=404)
                return
                
            sys_path = os.path.join(saves_root, MEMCARDS_DIRS[system])
            os.makedirs(sys_path, exist_ok=True)
            
            real_system_dir = sys_path  # may be an EmuDeck symlink; containment is checked lexically
            if not is_path_inside(sys_path, saves_root):
                self.send_json({"error": "Access Denied"}, status=403)
                return
                
            files = []
            try:
                with os.scandir(real_system_dir) as it:
                    for entry in it:
                        if not entry.name.startswith("."):
                            stat = entry.stat()
                            files.append({
                                "name": entry.name,
                                "is_dir": entry.is_dir(),
                                "size": stat.st_size if not entry.is_dir() else 0,
                                "mtime": int(stat.st_mtime)
                            })
                files.sort(key=lambda x: (not x["is_dir"], x["name"].lower()))
                self.send_json({"files": files})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
                
        elif path == "/api/saves/download":
            emulator = query.get("emulator", [None])[0]
            if not emulator:
                self.send_json({"error": "Missing emulator parameter"}, status=400)
                return
                
            saves_root = find_saves_root()
            if not saves_root:
                self.send_json({"error": "No saves directory found"}, status=404)
                return
                
            emulator_path = os.path.join(saves_root, os.path.basename(emulator))
            real_emulator_path = emulator_path
            
            if not is_path_inside(emulator_path, saves_root) or not os.path.isdir(emulator_path):
                self.send_json({"error": "Access Denied / Invalid Emulator Folder"}, status=403)
                return
                
            try:
                import io
                import zipfile
                
                memory_file = io.BytesIO()
                with zipfile.ZipFile(memory_file, 'w', zipfile.ZIP_DEFLATED) as zip_file:
                    for root, dirs, files in walk_following_links(real_emulator_path):
                        for file in files:
                            file_path = os.path.join(root, file)
                            arcname = os.path.relpath(file_path, real_emulator_path)
                            try:
                                if (os.path.islink(file_path) and not os.path.exists(file_path)) or not is_save_sized(file_path):
                                    continue
                                zip_file.write(file_path, arcname)
                            except Exception as e:
                                print(f"Error zipping {file_path}: {e}", file=sys.stderr)
                                continue
                            
                memory_file.seek(0)
                zip_data = memory_file.getvalue()
                
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", f"attachment; filename=saves_{emulator}.zip")
                self.send_header("Content-Length", str(len(zip_data)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(zip_data)
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
        elif path == "/api/saves/download_global":
            saves_root = find_saves_root()
            if not saves_root:
                self.send_json({"error": "No saves directory found"}, status=404)
                return
                
            try:
                import io
                import zipfile
                
                memory_file = io.BytesIO()
                with zipfile.ZipFile(memory_file, 'w', zipfile.ZIP_DEFLATED) as global_zip:
                    with os.scandir(saves_root) as it:
                        for entry in it:
                            if entry.is_dir() and not entry.name.startswith(".") and not "_backup_" in entry.name:
                                emulator = entry.name
                                # Create in-memory zip for this emulator
                                emu_buffer = io.BytesIO()
                                with zipfile.ZipFile(emu_buffer, 'w', zipfile.ZIP_DEFLATED) as emu_zip:
                                    for root, dirs, files in walk_following_links(entry.path):
                                        for file in files:
                                            file_path = os.path.join(root, file)
                                            arcname = os.path.relpath(file_path, entry.path)
                                            try:
                                                if (os.path.islink(file_path) and not os.path.exists(file_path)) or not is_save_sized(file_path):
                                                    continue
                                                emu_zip.write(file_path, arcname)
                                            except Exception as e:
                                                print(f"Error zipping {file_path}: {e}", file=sys.stderr)
                                                continue
                                                
                                # Add inner zip to global zip
                                emu_buffer.seek(0)
                                global_zip.writestr(f"{emulator}.zip", emu_buffer.getvalue())
                                
                memory_file.seek(0)
                zip_data = memory_file.getvalue()
                
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", "attachment; filename=saves_global_backup.zip")
                self.send_header("Content-Length", str(len(zip_data)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(zip_data)
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
        elif path == "/api/control/status":
            vol, muted = get_volume()
            self.send_json({
                "volume": vol,
                "muted": muted,
                "brightness": get_brightness(),
                "ssh_active": get_ssh_active(),
                "flatpak_status": FLATPAK_UPDATE_STATUS,
                "flatpak_log": FLATPAK_UPDATE_LOG
            })
        elif path == "/api/bios/status":
            bios_root = find_bios_root()
            if not bios_root:
                self.send_json({"error": "No BIOS directory found", "systems": {}}, status=404)
                return
                
            all_files = {}
            try:
                for root, dirs, files in os.walk(bios_root, followlinks=True):
                    for file in files:
                        full_path = os.path.join(root, file)
                        rel_path = os.path.relpath(full_path, bios_root)
                        all_files[rel_path.lower()] = rel_path
            except Exception as e:
                self.send_json({"error": str(e), "systems": {}}, status=500)
                return
                
            status_data = {}
            configured = get_configured_bios()
            for sys_key, sys_info in BIOS_REQUIREMENTS.items():
                sys_files = []
                # Requirement list = BIOS the emulator is configured to use (exact name, so the
                # case-fixer never renames a file the emulator config points to) + the generic list.
                req_list = []
                in_use_lower = {}
                for c in configured.get(sys_key, []):
                    in_use_lower[c["rel"].lower()] = c
                    req_list.append({"rel": c["rel"], "desc": f"EN USO por {c['emulator']} (configurada en el emulador)"})
                in_use_names = {os.path.basename(k) for k in in_use_lower}
                for req_file in sys_info["files"]:
                    rel = os.path.join(sys_info["folder"], req_file["filename"]) if sys_info["folder"] else req_file["filename"]
                    if rel.lower() not in in_use_lower and req_file["filename"].lower() not in in_use_names:
                        req_list.append({"rel": rel, "desc": req_file["desc"]})
                for req_file in req_list:
                    expected_rel = req_file["rel"]
                    filename = os.path.basename(expected_rel)
                    subfolder = os.path.dirname(expected_rel)
                    expected_rel_lower = expected_rel.lower()
                    
                    status = "missing"
                    actual_filename = ""
                    
                    if expected_rel_lower in all_files:
                        actual_rel = all_files[expected_rel_lower]
                        actual_filename = os.path.basename(actual_rel)
                        if actual_filename == filename:
                            status = "present"
                        else:
                            status = "case_mismatch"
                            
                    sys_files.append({
                        "filename": filename,
                        "desc": req_file["desc"],
                        "status": status,
                        "actual_filename": actual_filename,
                        "target_rel_path": expected_rel
                    })
                
                status_data[sys_key] = {
                    "name": sys_info["name"],
                    "folder": sys_info["folder"],
                    "files": sys_files
                }
                
            self.send_json({
                "bios_root": bios_root,
                "systems": status_data
            })
        elif path == "/api/bios/download_global":
            bios_root = find_bios_root()
            if not bios_root:
                self.send_json({"error": "No BIOS directory found"}, status=404)
                return
                
            try:
                import io
                import zipfile
                
                memory_file = io.BytesIO()
                with zipfile.ZipFile(memory_file, 'w', zipfile.ZIP_DEFLATED) as bios_zip:
                    for root, dirs, files in os.walk(bios_root, followlinks=True):
                        for file in files:
                            file_path = os.path.join(root, file)
                            arcname = os.path.relpath(file_path, bios_root)
                            try:
                                bios_zip.write(file_path, arcname)
                            except Exception as e:
                                print(f"Error zipping BIOS file {file_path}: {e}", file=sys.stderr)
                                continue
                                
                memory_file.seek(0)
                zip_data = memory_file.getvalue()
                
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", "attachment; filename=bios_global_backup.zip")
                self.send_header("Content-Length", str(len(zip_data)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(zip_data)
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
        elif path == "/api/games/space_analyzer":
            try:
                paths = []
                raw_paths = [
                    os.path.expanduser("~/.steam/steam/steamapps"),
                    os.path.expanduser("~/.local/share/Steam/steamapps")
                ]
                sd_mounts = glob.glob("/run/media/deck/*")
                for sd in sd_mounts:
                    sd_steamapps = os.path.join(sd, "steamapps")
                    if os.path.exists(sd_steamapps):
                        raw_paths.append(sd_steamapps)
                        
                seen_paths = set()
                for rp in raw_paths:
                    if os.path.exists(rp):
                        real_p = os.path.realpath(rp)
                        if real_p not in seen_paths:
                            seen_paths.add(real_p)
                            paths.append(real_p)
                        
                results = []
                for base_path in paths:
                    if not os.path.exists(base_path):
                        continue
                        
                    is_sd = base_path.startswith("/run/media/")
                    storage_label = "MicroSD" if is_sd else "SSD Interno"
                    
                    manifests = glob.glob(os.path.join(base_path, "appmanifest_*.acf"))
                    for manifest in manifests:
                        try:
                            with open(manifest, "r", encoding="utf-8", errors="ignore") as f:
                                content = f.read()
                                
                            appid_match = re.search(r'"appid"\s+"(\d+)"', content)
                            name_match = re.search(r'"name"\s+"([^"]+)"', content)
                            installdir_match = re.search(r'"installdir"\s+"([^"]+)"', content)
                            size_match = re.search(r'"SizeOnDisk"\s+"(\d+)"', content)
                            
                            if appid_match and name_match:
                                appid = appid_match.group(1)
                                name = name_match.group(1)
                                installdir = installdir_match.group(1) if installdir_match else name
                                
                                game_size = int(size_match.group(1)) if size_match else 0
                                common_path = os.path.join(base_path, "common", installdir)
                                shader_path = os.path.join(base_path, "shadercache", appid)
                                compat_path = os.path.join(base_path, "compatdata", appid)
                                
                                shader_size = get_dir_size(shader_path) if os.path.exists(shader_path) else 0
                                compat_size = get_dir_size(compat_path) if os.path.exists(compat_path) else 0
                                
                                if game_size == 0 and os.path.exists(common_path):
                                    game_size = get_dir_size(common_path)
                                    
                                results.append({
                                    "appid": appid,
                                    "name": name,
                                    "storage": storage_label,
                                    "game_size": game_size,
                                    "shader_size": shader_size,
                                    "compat_size": compat_size,
                                    "total_size": game_size + shader_size + compat_size,
                                    "shader_path": shader_path,
                                    "compat_path": compat_path
                                })
                        except Exception as e:
                            print(f"Error parsing game spaces {manifest}: {e}", file=sys.stderr)
                            continue
                            
                results.sort(key=lambda x: x["total_size"], reverse=True)
                self.send_json({"games": results})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
        else:
            self.send_error(404, "API Endpoint Not Found")

    def handle_api_post(self, path, query_str):
        query = parse_qs(query_str)
        content_length = int(self.headers.get('Content-Length', 0))
        
        if path == "/api/shaders/scan":
            global IS_SCANNING
            if not IS_SCANNING:
                threading.Thread(target=scan_shaders_thread).start()
            self.send_json({"status": "scanning"})
            
        elif path == "/api/shaders/clean":
            if content_length == 0:
                self.send_json({"error": "Missing post data"}, status=400)
                return
                
            try:
                body = self.rfile.read(content_length).decode('utf-8')
                data = json.loads(body)
                paths_to_clean = data.get("paths", [])
                
                cleaned_count = 0
                errors = []
                
                for p in paths_to_clean:
                    p = os.path.normpath(p)
                    is_valid = False
                    valid_patterns = [
                        r"^/home/deck/\.steam/steam/steamapps/(shadercache|compatdata)/\d+$",
                        r"^/home/deck/\.local/share/Steam/steamapps/(shadercache|compatdata)/\d+$",
                        r"^/run/media/deck/[^/]+/steamapps/(shadercache|compatdata)/\d+$"
                    ]
                    for pattern in valid_patterns:
                        if re.match(pattern, p):
                            is_valid = True
                            break
                            
                    if is_valid and os.path.exists(p) and os.path.isdir(p):
                        try:
                            shutil.rmtree(p)
                            cleaned_count += 1
                        except Exception as e:
                            errors.append(f"Failed to delete {p}: {str(e)}")
                    else:
                        errors.append(f"Skipped invalid path: {p}")
                
                global SHADER_CACHE
                SHADER_CACHE = None
                
                self.send_json({
                    "status": "success" if not errors else "partial_success",
                    "cleaned": cleaned_count,
                    "errors": errors
                })
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
                
        elif path == "/api/memcards/delete":
            if content_length == 0:
                self.send_json({"error": "Missing post data"}, status=400)
                return
                
            try:
                body = self.rfile.read(content_length).decode('utf-8')
                data = json.loads(body)
                system = data.get("system")
                filename = data.get("filename")
                
                if not system or not filename:
                    self.send_json({"error": "Missing parameters"}, status=400)
                    return
                    
                MEMCARDS_DIRS = {
                    "psx_duck": "duckstation/saves",
                    "psx_retro": "retroarch/saves",
                    "ps2_pcsx2": "pcsx2/saves",
                    "gc_dolphin": "dolphin/GC",
                    "psp_ppsspp": "ppsspp/saves"
                }
                if system not in MEMCARDS_DIRS:
                    self.send_json({"error": "Invalid system"}, status=400)
                    return
                    
                saves_root = find_saves_root()
                target_file = os.path.join(saves_root, MEMCARDS_DIRS[system], os.path.basename(filename))
                real_file = target_file
                
                if not is_path_inside(target_file, saves_root) or not os.path.lexists(target_file):
                    self.send_json({"error": "File access denied or not found"}, status=403)
                    return
                    
                if os.path.isdir(real_file):
                    shutil.rmtree(real_file)
                else:
                    os.remove(real_file)
                self.send_json({"status": "success"})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)

        elif path == "/api/roms/upload":
            system = query.get("system", [None])[0]
            filename = query.get("filename", [None])[0]
            
            if not system or not filename:
                self.send_json({"error": "Missing system or filename"}, status=400)
                return
                
            roms_root = find_roms_root()
            if not roms_root:
                self.send_json({"error": "ROM root not found"}, status=404)
                return
                
            system = os.path.basename(system.strip("/"))
            dest_dir = os.path.join(roms_root, system)
            if system in ("", ".", "..") or system.startswith("_") or not is_path_inside(dest_dir, roms_root):
                self.send_json({"error": "Access Denied / Invalid System Directory"}, status=403)
                return

            os.makedirs(dest_dir, exist_ok=True)

            filename = os.path.basename(filename)
            dest_file = os.path.join(dest_dir, filename)
            if os.path.exists(dest_file):
                self.send_json({"error": f"Ya existe un juego llamado '{filename}' en {system}. No se sobrescribe."}, status=409)
                return
            part_file = dest_file + ".part"

            try:
                remaining = content_length
                with open(part_file, "wb") as f:
                    while remaining > 0:
                        chunk_size = min(remaining, 65536)
                        chunk = self.rfile.read(chunk_size)
                        if not chunk:
                            break
                        f.write(chunk)
                        remaining -= len(chunk)
                if remaining > 0:
                    os.remove(part_file)
                    self.send_json({"error": "Subida interrumpida, el archivo incompleto se ha descartado"}, status=400)
                    return
                os.rename(part_file, dest_file)
                self.send_json({"status": "success", "file": filename})
            except Exception as e:
                try:
                    if os.path.exists(part_file):
                        os.remove(part_file)
                except Exception:
                    pass
                self.send_json({"error": str(e)}, status=500)
                
        elif path == "/api/roms/delete":
            if content_length == 0:
                self.send_json({"error": "Missing post data"}, status=400)
                return
                
            try:
                body = self.rfile.read(content_length).decode('utf-8')
                data = json.loads(body)
                system = data.get("system")
                filename = data.get("filename")
                
                if not system or not filename:
                    self.send_json({"error": "Missing parameters"}, status=400)
                    return
                    
                roms_root = find_roms_root()
                system = os.path.basename(system.strip("/"))
                target = os.path.join(roms_root, system, os.path.basename(filename))
                if system in ("", ".", "..") or os.path.basename(filename) in ("", ".", ".."):
                    self.send_json({"error": "Invalid parameters"}, status=400)
                    return

                if (not is_path_inside(target, os.path.join(roms_root, system))
                        or os.path.islink(target) or not os.path.exists(target)):
                    self.send_json({"error": "File access denied or not found"}, status=403)
                    return

                # Games are never erased: they go to the backup folder (undo = move back).
                # A .cue/.ccd takes its tracks with it so no orphan .bin is left behind.
                category = os.path.join("eliminados_desde_deckboard", system)
                companions = game_companion_files(target) if os.path.isfile(target) else []
                moved_to = move_to_backup(target, category)
                for part in companions:
                    part_path = os.path.join(roms_root, system, part)
                    if os.path.isfile(part_path):
                        move_to_backup(part_path, category)
                self.send_json({"status": "success", "moved_to": moved_to})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
                
        elif path == "/api/roms/fix_compatibility":
            if content_length == 0:
                self.send_json({"error": "Missing post data"}, status=400)
                return
                
            try:
                body = self.rfile.read(content_length).decode('utf-8')
                data = json.loads(body)
                items = data.get("items", [])
                
                roms_root = find_roms_root()
                if not roms_root:
                    self.send_json({"error": "No ROMs directory found"}, status=404)
                    return
                
                fixed = 0
                for item in items:
                    system = os.path.basename(item.get("system") or "")
                    filename = item.get("filename") or ""
                    if not system or not filename or not item.get("fixable"):
                        continue

                    # filename may be "Subfolder/game.bin" (one level deep), never more
                    parts = [x for x in filename.split("/") if x not in ("", ".", "..")]
                    if not parts or len(parts) > 2:
                        continue
                    file_path = os.path.join(roms_root, system, *parts)
                    if not (is_path_inside(file_path, os.path.join(roms_root, system)) and os.path.isfile(file_path)):
                        continue
                    folder = os.path.dirname(file_path)
                    base = os.path.basename(file_path)
                    lower_name = base.lower()

                    # 1. Missing .cue for a single-track .bin (re-checked: never for audio tracks)
                    if lower_name.endswith(".bin"):
                        referenced = set()
                        for cue in glob.glob(os.path.join(glob.escape(folder), "*.[cC][uU][eE]")):
                            referenced.update(r.lower() for r in _cue_references(cue))
                        if _bin_needs_cue(file_path, referenced):
                            with open(file_path[:-4] + ".cue", "w", encoding="utf-8") as f:
                                f.write(f'FILE "{base}" BINARY\n')
                                f.write('  TRACK 01 MODE2/2352\n')
                                f.write('    INDEX 01 00:00:00\n')
                            fixed += 1
                        continue

                    # 2. Double extension (.iso.iso) / 3. space before extension
                    new_name = None
                    m = re.search(r"(\.[A-Za-z0-9]{2,4})\1$", base, re.IGNORECASE)
                    if m:
                        new_name = base[:-len(m.group(1))]
                    else:
                        stem, ext = os.path.splitext(base)
                        if stem != stem.rstrip():
                            new_name = stem.rstrip() + ext
                    if new_name:
                        new_path = os.path.join(folder, new_name)
                        if not os.path.exists(new_path):
                            os.rename(file_path, new_path)
                            if len(parts) == 1:
                                rename_media(system, os.path.splitext(base)[0], os.path.splitext(new_name)[0])
                            fixed += 1

                self.send_json({"status": "success", "fixed": fixed})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
                
        elif path == "/api/saves/restore":
            emulator = query.get("emulator", [None])[0]
            if not emulator:
                self.send_json({"error": "Missing emulator parameter"}, status=400)
                return
                
            saves_root = find_saves_root()
            if not saves_root:
                self.send_json({"error": "Saves root not found"}, status=404)
                return
                
            emulator_path = os.path.join(saves_root, os.path.basename(emulator))
            real_emulator_path = emulator_path
            
            if not is_path_inside(emulator_path, saves_root) or not os.path.isdir(emulator_path):
                self.send_json({"error": "Access Denied / Invalid Emulator Folder"}, status=403)
                return
                
            try:
                import io
                import zipfile
                import time
                
                if content_length > 200 * 1024 * 1024:
                    self.send_json({"error": "File size exceeds 200MB limit"}, status=400)
                    return
                    
                zip_data = self.rfile.read(content_length)
                zip_buffer = io.BytesIO(zip_data)
                
                if not zipfile.is_zipfile(zip_buffer):
                    self.send_json({"error": "Uploaded file is not a valid ZIP file"}, status=400)
                    return
                
                timestamp = time.strftime("%Y%m%d_%H%M%S")
                backup_path = f"{real_emulator_path}_backup_{timestamp}"
                
                # Real copy of the data (following EmuDeck symlinks). Nothing is deleted:
                # the ZIP is extracted on top (overwriting), so EmuDeck's symlinks stay intact
                # and linked folders (e.g. ryujinx/system with prod.keys, es-de/gamelists
                # pointing at the whole library) can never be wiped.
                copy_tree_following_links(real_emulator_path, backup_path)
                            
                with zipfile.ZipFile(zip_buffer) as zf:
                    zf.extractall(real_emulator_path)
                    
                self.send_json({
                    "status": "success",
                    "backup_created": os.path.basename(backup_path)
                })
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
        elif path == "/api/saves/restore_global":
            saves_root = find_saves_root()
            if not saves_root:
                self.send_json({"error": "Saves root not found"}, status=404)
                return
                
            try:
                import io
                import zipfile
                import time
                
                if content_length > 500 * 1024 * 1024:
                    self.send_json({"error": "File size exceeds 500MB limit"}, status=400)
                    return
                    
                zip_data = self.rfile.read(content_length)
                zip_buffer = io.BytesIO(zip_data)
                
                if not zipfile.is_zipfile(zip_buffer):
                    self.send_json({"error": "Uploaded file is not a valid ZIP file"}, status=400)
                    return
                
                # Create a global backup
                timestamp = time.strftime("%Y%m%d_%H%M%S")
                parent_dir = os.path.dirname(saves_root)
                global_backup_path = os.path.join(parent_dir, f"saves_global_backup_{timestamp}")
                
                def ignore_backups(directory, contents):
                    ignored = []
                    for name in contents:
                        if "_backup_" in name:
                            ignored.append(name)
                    return ignored
                    
                # Real copy of every emulator's data (follows EmuDeck symlinks, skips the library itself)
                copy_tree_following_links(saves_root, global_backup_path)
                
                # Extract global zip which contains inner <emulator>.zip files
                with zipfile.ZipFile(zip_buffer) as gz:
                    for file_info in gz.infolist():
                        if file_info.filename.endswith(".zip"):
                            emulator = file_info.filename[:-4]
                            if not re.match(r"^[a-zA-Z0-9_\-]+$", emulator):
                                continue
                                
                            emulator_path = os.path.join(saves_root, emulator)
                            os.makedirs(emulator_path, exist_ok=True)
                            
                            # No deletion: extract on top of the current saves (see /api/saves/restore)
                                
                            # Extract inner zip
                            inner_zip_data = gz.read(file_info.filename)
                            inner_zip_buffer = io.BytesIO(inner_zip_data)
                            if zipfile.is_zipfile(inner_zip_buffer):
                                with zipfile.ZipFile(inner_zip_buffer) as iz:
                                    iz.extractall(emulator_path)
                                    
                self.send_json({
                    "status": "success",
                    "backup_created": os.path.basename(global_backup_path)
                })
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
        elif path == "/api/control/power":
            action = query.get("action", [None])[0]
            if not action:
                self.send_json({"error": "Missing action parameter"}, status=400)
                return
                
            try:
                if action == "shutdown":
                    subprocess.Popen(["systemctl", "poweroff"])
                elif action == "reboot":
                    subprocess.Popen(["systemctl", "reboot"])
                elif action == "suspend":
                    subprocess.Popen(["systemctl", "suspend"])
                elif action == "gamemode":
                    subprocess.Popen(["/usr/bin/steamos-session-select", "gaming"])
                else:
                    self.send_json({"error": "Invalid action"}, status=400)
                    return
                self.send_json({"status": "success"})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
                
        elif path == "/api/control/volume":
            try:
                body = self.rfile.read(content_length).decode('utf-8')
                data = json.loads(body)
                
                if "volume" in data:
                    vol = int(data["volume"])
                    subprocess.run(["amixer", "sset", "Master", f"{vol}%"], capture_output=True)
                if "muted" in data:
                    muted = bool(data["muted"])
                    cmd = "mute" if muted else "unmute"
                    subprocess.run(["amixer", "sset", "Master", cmd], capture_output=True)
                    
                vol, muted = get_volume()
                self.send_json({"status": "success", "volume": vol, "muted": muted})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
                
        elif path == "/api/control/brightness":
            try:
                body = self.rfile.read(content_length).decode('utf-8')
                data = json.loads(body)
                pct = int(data.get("brightness", 100))
                set_brightness(pct)
                self.send_json({"status": "success", "brightness": get_brightness()})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
                
        elif path == "/api/control/ssh":
            try:
                body = self.rfile.read(content_length).decode('utf-8')
                data = json.loads(body)
                active = bool(data.get("active", False))
                cmd = "start" if active else "stop"
                subprocess.run(["systemctl", cmd, "sshd"], capture_output=True)
                self.send_json({"status": "success", "ssh_active": get_ssh_active()})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
                
        elif path == "/api/control/flatpak_update":
            global FLATPAK_UPDATE_STATUS
            if FLATPAK_UPDATE_STATUS != "updating":
                threading.Thread(target=flatpak_update_thread).start()
            self.send_json({"status": "success", "flatpak_status": FLATPAK_UPDATE_STATUS})
        elif path == "/api/memcards/upload":
            query = parse_qs(query_str)
            system = query.get("system", [None])[0]
            filename = query.get("filename", [None])[0]
            
            if not system or not filename:
                self.send_json({"error": "Missing parameters"}, status=400)
                return
                
            MEMCARDS_DIRS = {
                "psx_duck": "duckstation/saves",
                "psx_retro": "retroarch/saves",
                "ps2_pcsx2": "pcsx2/saves",
                "gc_dolphin": "dolphin/GC",
                "psp_ppsspp": "ppsspp/saves"
            }
            if system not in MEMCARDS_DIRS:
                self.send_json({"error": "Invalid system"}, status=400)
                return
                
            saves_root = find_saves_root()
            dest_dir = os.path.join(saves_root, MEMCARDS_DIRS[system])
            os.makedirs(dest_dir, exist_ok=True)
            
            real_dest_dir = dest_dir
            
            if not is_path_inside(dest_dir, saves_root):
                self.send_json({"error": "Access Denied"}, status=403)
                return
                
            filename = os.path.basename(filename)
            dest_file = os.path.join(real_dest_dir, filename)
            
            try:
                remaining = content_length
                with open(dest_file, "wb") as f:
                    while remaining > 0:
                        chunk_size = min(remaining, 65536)
                        chunk = self.rfile.read(chunk_size)
                        if not chunk:
                            break
                        f.write(chunk)
                        remaining -= len(chunk)
                
                self.send_json({"status": "success", "filename": filename})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)

        elif path == "/api/bios/upload":
            target_rel_path = query.get("target_rel_path", [None])[0]
            if not target_rel_path:
                self.send_json({"error": "Missing target_rel_path parameter"}, status=400)
                return
                
            bios_root = find_bios_root()
            if not bios_root:
                self.send_json({"error": "BIOS root not found"}, status=404)
                return
                
            dest_file = os.path.join(bios_root, target_rel_path)
            # Use os.path.normpath to validate path containment without resolving symlinks.
            # This is critical because EmuDeck uses symlinks to target flatpak storage (e.g. yuzu/keys -> /home/deck/.local/share/yuzu/keys).
            norm_dest = os.path.normpath(dest_file)
            norm_bios_root = os.path.normpath(bios_root)
            
            # Prevent path traversal
            if not norm_dest.startswith(norm_bios_root):
                self.send_json({"error": "Access Denied / Invalid BIOS Path"}, status=403)
                return
                
            try:
                # Ensure the parent directory exists, handling symlinks robustly (even broken ones)
                parent_dir = os.path.dirname(norm_dest)
                if os.path.islink(parent_dir):
                    real_target_dir = os.path.realpath(parent_dir)
                    os.makedirs(real_target_dir, exist_ok=True)
                else:
                    os.makedirs(parent_dir, exist_ok=True)
                
                remaining = content_length
                with open(norm_dest, "wb") as f:
                    while remaining > 0:
                        chunk_size = min(remaining, 65536)
                        chunk = self.rfile.read(chunk_size)
                        if not chunk:
                            break
                        f.write(chunk)
                        remaining -= len(chunk)
                        
                self.send_json({"status": "success", "file": target_rel_path})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
                
        elif path == "/api/bios/fix_case":
            if content_length == 0:
                self.send_json({"error": "Missing post data"}, status=400)
                return
                
            try:
                body = self.rfile.read(content_length).decode('utf-8')
                data = json.loads(body)
                target_rel_path = data.get("target_rel_path")
                actual_filename = data.get("actual_filename")
                
                if not target_rel_path or not actual_filename:
                    self.send_json({"error": "Missing parameters"}, status=400)
                    return
                    
                bios_root = find_bios_root()
                if not bios_root:
                    self.send_json({"error": "BIOS root not found"}, status=404)
                    return
                    
                subfolder = os.path.dirname(target_rel_path)
                actual_file_path = os.path.join(bios_root, subfolder, actual_filename)
                target_file_path = os.path.join(bios_root, target_rel_path)
                
                # Validate using normpath to support symlinks
                norm_actual = os.path.normpath(actual_file_path)
                norm_target = os.path.normpath(target_file_path)
                norm_bios_root = os.path.normpath(bios_root)
                
                if not norm_actual.startswith(norm_bios_root) or not norm_target.startswith(norm_bios_root):
                    self.send_json({"error": "Access Denied"}, status=403)
                    return
                    
                if not os.path.exists(norm_actual):
                    self.send_json({"error": "Source file not found"}, status=404)
                    return
                    
                os.rename(norm_actual, norm_target)
                self.send_json({"status": "success"})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
        elif path == "/api/bios/restore_global":
            bios_root = find_bios_root()
            if not bios_root:
                self.send_json({"error": "No BIOS directory found"}, status=404)
                return
                
            try:
                import io
                import zipfile
                import shutil
                from datetime import datetime
                
                zip_buffer = io.BytesIO()
                remaining = content_length
                while remaining > 0:
                    chunk_size = min(remaining, 65536)
                    chunk = self.rfile.read(chunk_size)
                    if not chunk:
                        break
                    zip_buffer.write(chunk)
                    remaining -= len(chunk)
                zip_buffer.seek(0)
                
                if not zipfile.is_zipfile(zip_buffer):
                    self.send_json({"error": "Invalid zip file format"}, status=400)
                    return
                    
                # Create backup of current bios folder first
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                parent_dir = os.path.dirname(bios_root)
                global_backup_path = os.path.join(parent_dir, f"bios_global_backup_{timestamp}")
                
                try:
                    shutil.copytree(bios_root, global_backup_path, symlinks=True)
                except Exception as e:
                    print(f"Warning: BIOS backup failed: {e}", file=sys.stderr)
                    
                with zipfile.ZipFile(zip_buffer) as bz:
                    for member in bz.infolist():
                        target_path = os.path.join(bios_root, member.filename)
                        norm_target = os.path.normpath(target_path)
                        norm_bios_root = os.path.normpath(bios_root)
                        
                        if not norm_target.startswith(norm_bios_root):
                            continue
                            
                        parent_dir = os.path.dirname(norm_target)
                        if os.path.islink(parent_dir):
                            real_target_dir = os.path.realpath(parent_dir)
                            os.makedirs(real_target_dir, exist_ok=True)
                        else:
                            os.makedirs(parent_dir, exist_ok=True)
                            
                        if not member.filename.endswith('/'):
                            with bz.open(member) as source, open(norm_target, "wb") as target:
                                shutil.copyfileobj(source, target)
                                
                self.send_json({"status": "success"})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
        elif path == "/api/games/clean_cache":
            if content_length == 0:
                self.send_json({"error": "Missing post data"}, status=400)
                return
                
            try:
                body = self.rfile.read(content_length).decode('utf-8')
                data = json.loads(body)
                appid = data.get("appid")
                clean_shaders = bool(data.get("clean_shaders", False))
                clean_compat = bool(data.get("clean_compatdata", False))
                
                if not appid or not re.match(r"^\d+$", appid):
                    self.send_json({"error": "Invalid AppID"}, status=400)
                    return
                    
                paths = [
                    os.path.expanduser("~/.steam/steam/steamapps"),
                    os.path.expanduser("~/.local/share/Steam/steamapps")
                ]
                sd_mounts = glob.glob("/run/media/deck/*")
                for sd in sd_mounts:
                    sd_steamapps = os.path.join(sd, "steamapps")
                    if os.path.exists(sd_steamapps):
                        paths.append(sd_steamapps)
                        
                deleted_folders = []
                for base_path in paths:
                    if clean_shaders:
                        shader_path = os.path.join(base_path, "shadercache", appid)
                        if os.path.exists(shader_path) and os.path.isdir(shader_path):
                            real_path = os.path.realpath(shader_path)
                            if real_path.endswith(f"/shadercache/{appid}"):
                                shutil.rmtree(real_path)
                                deleted_folders.append("shaders")
                                
                    if clean_compat:
                        compat_path = os.path.join(base_path, "compatdata", appid)
                        if os.path.exists(compat_path) and os.path.isdir(compat_path):
                            real_path = os.path.realpath(compat_path)
                            if real_path.endswith(f"/compatdata/{appid}"):
                                shutil.rmtree(real_path)
                                deleted_folders.append("compatdata")
                                
                self.send_json({"status": "success", "cleaned": deleted_folders})
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
        elif path == "/api/games/uninstall":
            if content_length == 0:
                self.send_json({"error": "Missing post data"}, status=400)
                return
                
            try:
                body = self.rfile.read(content_length).decode('utf-8')
                data = json.loads(body)
                appid = data.get("appid")
                
                if not appid or not re.match(r"^\d+$", appid):
                    self.send_json({"error": "Invalid AppID"}, status=400)
                    return
                    
                paths = []
                raw_paths = [
                    os.path.expanduser("~/.steam/steam/steamapps"),
                    os.path.expanduser("~/.local/share/Steam/steamapps")
                ]
                sd_mounts = glob.glob("/run/media/deck/*")
                for sd in sd_mounts:
                    sd_steamapps = os.path.join(sd, "steamapps")
                    if os.path.exists(sd_steamapps):
                        raw_paths.append(sd_steamapps)
                        
                seen_paths = set()
                for rp in raw_paths:
                    if os.path.exists(rp):
                        real_p = os.path.realpath(rp)
                        if real_p not in seen_paths:
                            seen_paths.add(real_p)
                            paths.append(real_p)
                            
                manifest_found = False
                for base_path in paths:
                    manifest_path = os.path.join(base_path, f"appmanifest_{appid}.acf")
                    if os.path.exists(manifest_path):
                        try:
                            with open(manifest_path, "r", encoding="utf-8", errors="ignore") as f:
                                content = f.read()
                            installdir_match = re.search(r'"installdir"\s+"([^"]+)"', content)
                            installdir = installdir_match.group(1) if installdir_match else None
                            
                            if installdir:
                                common_path = os.path.join(base_path, "common", installdir)
                                if os.path.exists(common_path) and os.path.isdir(common_path):
                                    real_common = os.path.realpath(common_path)
                                    if real_common.endswith(f"/common/{installdir}"):
                                        shutil.rmtree(real_common)
                        except Exception as e:
                            print(f"Error deleting common folder for {appid}: {e}", file=sys.stderr)
                            
                        try:
                            os.remove(manifest_path)
                        except Exception as e:
                            print(f"Error deleting manifest {manifest_path}: {e}", file=sys.stderr)
                            
                        manifest_found = True
                        
                    shader_path = os.path.join(base_path, "shadercache", appid)
                    if os.path.exists(shader_path) and os.path.isdir(shader_path):
                        real_shader = os.path.realpath(shader_path)
                        if real_shader.endswith(f"/shadercache/{appid}"):
                            try:
                                shutil.rmtree(real_shader)
                            except Exception as e:
                                print(f"Error deleting shadercache for {appid}: {e}", file=sys.stderr)
                            
                    compat_path = os.path.join(base_path, "compatdata", appid)
                    if os.path.exists(compat_path) and os.path.isdir(compat_path):
                        real_compat = os.path.realpath(compat_path)
                        if real_compat.endswith(f"/compatdata/{appid}"):
                            try:
                                shutil.rmtree(real_compat)
                            except Exception as e:
                                print(f"Error deleting compatdata for {appid}: {e}", file=sys.stderr)
                            
                if manifest_found:
                    self.send_json({"status": "success"})
                else:
                    self.send_json({"error": "Game manifest not found"}, status=404)
            except Exception as e:
                self.send_json({"error": str(e)}, status=500)
        else:
            self.send_error(404, "API Endpoint Not Found")

    def send_json(self, data, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Access-Control-Allow-Origin", "*")
        response_bytes = json.dumps(data).encode('utf-8')
        self.send_header("Content-Length", str(len(response_bytes)))
        self.end_headers()
        self.wfile.write(response_bytes)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        
        if path.startswith("/api/"):
            self.handle_api_get(path, parsed.query)
        else:
            if path == "/":
                path = "/index.html"
                
            clean_path = os.path.normpath(path).lstrip("/")
            file_path = os.path.join(WEB_DIR, clean_path)
            
            real_file_path = os.path.realpath(file_path)
            real_web_dir = os.path.realpath(WEB_DIR)
            
            if not real_file_path.startswith(real_web_dir) or not os.path.exists(real_file_path) or os.path.isdir(real_file_path):
                self.send_error(404, "File Not Found")
                return
                
            self.send_response(200)
            mime_type, _ = mimetypes.guess_type(real_file_path)
            self.send_header("Content-Type", mime_type or "application/octet-stream")
            self.send_header("Content-Length", str(os.path.getsize(real_file_path)))
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.end_headers()
            
            with open(real_file_path, "rb") as f:
                self.wfile.write(f.read())
                
    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        
        if path.startswith("/api/"):
            self.handle_api_post(path, parsed.query)
        else:
            self.send_error(404, "File Not Found")

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Requested-With")
        self.end_headers()

def main():
    os.makedirs(WEB_DIR, exist_ok=True)
    try:
        port = int(os.environ.get("DECKBOARD_PORT", "8000"))
    except ValueError:
        port = 8000
    server_address = ('', port)
    
    get_cpu_usage()
    
    httpd = HTTPServer(server_address, CompanionRequestHandler)
    
    local_ip = get_local_ip()
    print("=" * 60)
    print("           DECKBOARD v1.2.0 - SERVER STARTED     ")
    print("=" * 60)
    print(f"  Local Access:   http://localhost:{port}")
    print(f"  Network Access: http://{local_ip}:{port}")
    print("-" * 60)
    print("  Use this interface to:")
    print("  1. Transfer ROMs to your Steam Deck via Wi-Fi.")
    print("  2. Monitor temperatures, RAM, and Battery Health.")
    print("  3. Clean up orphaned shader caches / compatdata.")
    print("  4. Backup and restore emulator save games.")
    print("=" * 60)
    print("Press Ctrl+C to stop the server.")
    
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server...")
        httpd.server_close()
        print("Server stopped.")

if __name__ == "__main__":
    main()
