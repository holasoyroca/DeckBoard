# DeckBoard 🎮✨
### El panel de control y gestor web definitivo para tu Steam Deck

**DeckBoard** es un panel de control y gestor web ultraligero diseñado específicamente para la **Steam Deck**. Está programado en **Python 3 puro** (solo librerías estándar), así que **no requiere desactivar el modo de solo lectura de SteamOS**, no necesita `sudo` y no hay que instalar Node.js ni paquetes `pip`.

Desde el navegador de tu móvil o PC puedes ver el estado de la consola, gestionar tu biblioteca de emulación (EmuDeck + ES-DE), hacer copias de tus partidas, validar BIOS y liberar espacio de Steam.

> **Filosofía: nunca se borra un juego.** Todo lo que "quitas" desde DeckBoard se mueve a una carpeta de respaldo y se apunta en un registro, para que siempre puedas deshacerlo.

---

## 📱 Interfaz

* **Pensada para el móvil:** en pantallas estrechas el menú se convierte en un panel lateral que se abre con el botón ☰ (se cierra tocando fuera o con `Esc`) y todo el contenido pasa a una sola columna.
* **Menú agrupado:** Sistema · Emulación · Steam · Ayuda.
* **Enlaces directos a cada pestaña:** la URL recuerda dónde estás (`http://<IP>:8000/#roms`, `#bios`, `#control`...), así que recargar o guardar en favoritos te lleva a la misma sección.
* **Gestor de ROMs limpio:** solo muestra las consolas que tienen juegos (casilla "Mostrar consolas vacías" para ver el resto), deja al final las carpetas de utilidades de EmuDeck y abre directamente la primera consola.

## ✨ Funciones (por pestaña)

| Pestaña | Qué hace |
|---|---|
| **Estadísticas** | CPU, temperaturas de CPU/GPU, ventilador (sensores `steamdeck_hwmon`), RAM, almacenamiento (SSD y MicroSD) y salud de la batería. |
| **ROMs** | Lista los juegos por consola tal como los muestra ES-DE y permite subir juegos por Wi-Fi (arrastrar y soltar) o quitarlos (se mueven al respaldo). |
| **Auditor** | Busca problemas que impiden arrancar un juego y repara automáticamente los que son seguros de reparar. |
| **Partidas** | Descarga y restaura copias de las partidas guardadas por emulador o de todos a la vez. |
| **Tarjetas de memoria** | Gestiona archivo a archivo las partidas de DuckStation, RetroArch, PCSX2, Dolphin (GC) y PPSSPP. |
| **BIOS** | Comprueba las BIOS necesarias, indica cuál tiene configurada cada emulador, sube BIOS por Wi-Fi y corrige mayúsculas/minúsculas. |
| **Shaders / Compatdata** | Encuentra cachés de shaders y prefijos de Proton de juegos de Steam ya desinstalados y los limpia. |
| **Juegos de Steam** | Analizador de espacio (juego + shaders + prefijo de Proton) por disco, con limpieza selectiva y desinstalación completa. |
| **Control** | Apagar, reiniciar o suspender la consola; cambiar a Modo Juego o Escritorio; volumen, brillo, SSH y `flatpak update`. |
| **Rutas** | Muestra dónde está cada carpeta de EmuDeck/ES-DE y el progreso de la copia de juegos desde la MicroSD, si hay alguna en marcha. |

---

## 📁 Cómo encuentra tus carpetas de emulación

DeckBoard no da por hecho que todo esté en `~/Emulation`. Lee la configuración real, en este orden:

1. **EmuDeck** – `~/.config/EmuDeck/settings.sh` (`emulationPath`, `romsPath`, `biosPath`, `savesPath`, `storagePath`, `ESDEscrapData`).
2. **ES-DE** – `~/ES-DE/settings/es_settings.xml` (`ROMDirectory`, `MediaDirectory`). La carpeta de ROMs es siempre la que usa ES-DE.
3. `~/Emulation/...` (enlace simbólico estándar).
4. Como último recurso, `Emulation/` en una tarjeta MicroSD (`/run/media/deck/*`).

La pestaña **Rutas** enseña el resultado. Si cambias la carpeta de EmuDeck, DeckBoard la sigue sin tocar el código.

| Carpeta | Contenido |
|---|---|
| `roms/<consola>/` | Juegos (lo que ve ES-DE). |
| `bios/` | BIOS y claves. Varias subcarpetas son enlaces de EmuDeck (`ryujinx/keys`, `yuzu/keys`...). |
| `saves/<emulador>/` | Partidas. Casi todas son enlaces simbólicos a las carpetas de datos de cada emulador. |
| `storage/` | Datos auxiliares. Las actualizaciones y DLC de Switch están en `storage/switch_actualizaciones_dlc/` y se instalan desde Ryujinx. |
| `tools/downloaded_media/` | Carátulas, vídeos y logos de ES-DE. |
| `_respaldo_no_borrar/` | Duplicados, juegos rotos y todo lo que quites desde DeckBoard, más `REGISTRO_MOVIMIENTOS.txt`. |

---

## 🎮 Gestor de ROMs

* **Lista como ES-DE:** las carpetas de Switch `Juego.xci/` cuentan como un juego, un juego dentro de su propia subcarpeta (p. ej. `psx/Medievil/`) también, y un `.cue` agrupa sus pistas `.bin` (se muestra "+N pistas"). No se cuentan como juegos `media`, `metadata.txt`, `systeminfo.txt` ni los `.part`.
* **Subida segura:** el archivo se escribe como `.part` y solo se renombra cuando termina, así ES-DE nunca ve un juego a medias. Si la conexión se corta, el archivo incompleto se descarta. **Nunca sobrescribe** un juego que ya exista.
* **Quitar ≠ borrar:** el juego se mueve a `_respaldo_no_borrar/eliminados_desde_deckboard/<consola>/`, con su `.cue` y todas sus pistas, y queda anotado en el registro. Para recuperarlo, muévelo de vuelta a `roms/<consola>/`.
* **Protecciones:** DeckBoard se niega a mover una carpeta de consola entera, `roms/`, la raíz de Emulación o cualquier carpeta que contenga la biblioteca, y rechaza rutas con `..`.

## 🩺 Auditor de compatibilidad

Cada problema aparece marcado como **reparable** (DeckBoard lo arregla con un clic) o **manual** (tienes que revisarlo tú).

| Detecta | Tipo |
|---|---|
| `.bin` de una sola pista sin `.cue`. Las pistas de audio `(Track 2)`... y los `.bin` que ya usa otro `.cue` se ignoran. | reparable |
| Doble extensión (`.iso.iso`) o espacio antes de la extensión. Al renombrar se renombran también las carátulas de ES-DE. | reparable |
| `.cue` que apunta a archivos que no existen (juego incompleto). | manual |
| `.ecm` sin descomprimir. | manual |
| El mismo juego en varios formatos (saldría repetido en ES-DE). | manual |
| Carpeta de Switch sin el `.xci`/`.nsp`, o con un volcado truncado (menos de 100 MB). | manual |
| ROM de 3DS cifrada que Citra/Azahar no pueden abrir. Se comprueba el ExeFS real: los volcados "Decrypted" con el flag de cifrado activado sí funcionan. | manual |
| Archivos comprimidos en consolas de disco y `.part` abandonados. | manual |

`fix_psx_cues.py` aplica la misma regla de `.cue` desde la terminal. Por defecto solo muestra lo que haría; con `--apply` crea los archivos:
```bash
python3 fix_psx_cues.py           # simulación
python3 fix_psx_cues.py --apply   # crea los .cue que faltan
```

## 💾 Partidas guardadas

* EmuDeck guarda casi todas las partidas detrás de **enlaces simbólicos** (`saves/retroarch/saves → ~/.var/app/org.libretro.RetroArch/...`). DeckBoard los sigue, así que las copias contienen los datos reales.
* No se mete en el ZIP ningún archivo de más de 256 MB (no hay partidas así de grandes) ni la propia biblioteca (`saves/es-de/gamelists` apunta a la carpeta que la contiene).
* **Restaurar** crea primero una copia real de seguridad (`<emulador>_backup_<fecha>` o `saves_global_backup_<fecha>`) y luego **extrae encima sin borrar nada**. Así no se rompen los enlaces de EmuDeck ni se pierde lo que comparten esas carpetas (por ejemplo `ryujinx/system` contiene `prod.keys`).

## 🧬 BIOS

* Lee la BIOS que tiene configurada cada emulador (**DuckStation**: `SearchDirectory` y `PathPAL/NTSCU/NTSCJ`; **PCSX2**: `[Folders] Bios` y `[Filenames] BIOS`) y la muestra como **EN USO**, con su nombre exacto. Así el corrector de mayúsculas nunca renombra un archivo que el emulador necesita tal cual (por ejemplo `SCPH1001.BIN`).
* Switch: comprueba las claves en `bios/ryujinx/keys` (Ryujinx) y `bios/yuzu/keys` (Yuzu).

---

## 🚀 Inicio rápido (manual)

1. Abre la terminal de tu Steam Deck (Konsole).
2. Inicia el servidor:
    ```bash
    /home/deck/git_proyects/DeckBoard/start.sh
    ```
3. La terminal mostrará la IP. Desde tu móvil o PC abre:
    ```
    http://<IP-DE-TU-STEAMDECK>:8000
    ```
    *(Desde la propia Steam Deck: `http://localhost:8000`)*.
4. `Ctrl+C` para apagar el servidor.

**Otro puerto:** `DECKBOARD_PORT=8080 ./start.sh`

> Si ya tenías DeckBoard abierto antes de actualizar, **reinícialo** para cargar el código nuevo.

---

## 🖥️ Acceso directo en el escritorio (pantalla táctil / Modo Escritorio)

1. En **Dolphin**, ve a `/home/deck/git_proyects/DeckBoard/`.
2. Ejecuta `create_shortcut.sh` (doble clic o `./create_shortcut.sh`).
3. Aparecerá un icono **DeckBoard** en el Escritorio. Tócalo dos veces para arrancar el servidor en una terminal visible; cierra la terminal para apagarlo.

---

## 🤖 Inicio automático con SteamOS (servicio systemd)

1. Crea la carpeta de servicios de usuario:
    ```bash
    mkdir -p ~/.config/systemd/user/
    ```
2. Crea el servicio:
    ```bash
    cat << 'EOF' > ~/.config/systemd/user/deckboard.service
    [Unit]
    Description=DeckBoard Web Dashboard
    After=network.target

    [Service]
    Type=simple
    ExecStart=/usr/bin/python3 /home/deck/git_proyects/DeckBoard/server.py
    Restart=on-failure
    RestartSec=5

    [Install]
    WantedBy=default.target
    EOF
    ```
3. Recarga systemd:
    ```bash
    systemctl --user daemon-reload
    ```
4. Habilítalo e inícialo:
    ```bash
    systemctl --user enable --now deckboard.service
    ```

*   **Estado:** `systemctl --user status deckboard.service`
*   **Detener:** `systemctl --user stop deckboard.service`
*   **Reiniciar tras actualizar:** `systemctl --user restart deckboard.service`

---

## 🛠️ Ajustes de emulación que se reaplican solos

EmuDeck puede deshacer algunos ajustes al actualizar o al "resetear" un emulador. La carpeta `ajustes/` contiene un script que comprueba esos ajustes y **solo corrige los que se hayan perdido**. Si todo está bien, no toca nada.

| Emulador | Qué comprueba |
|---|---|
| **Dolphin** (Wii/GC) | En Modo Juego, Dolphin (flatpak) no recibe pulsaciones por SDL del mando virtual de Steam. El jugador 1 (Wiimote, mando de GameCube, atajos y perfiles) se pasa a `evdev/0/Microsoft X-Box 360 pad 0` con la misma asignación de botones. También quita el *widescreen hack* en los juegos de Wii que ya son 16:9. |
| **RMG** (N64) y **mGBA** (GBA) | Usan el nombre real que Steam da al mando virtual. Ese nombre depende del idioma de Steam ("Mando de Steam Deck" en español) y lleva un espacio de no separación entre "Steam" y "Deck". |
| **DuckStation** (PS1) | Usa la BIOS PAL (`scph5502.bin`) para los juegos europeos, si está en `bios/psx`. |
| **Ryujinx** (Switch) | Carga automáticamente `storage/switch_actualizaciones_dlc` y desactiva la verificación de integridad, los registros de depuración y la consola. |
| **Eden** (Switch) | Modo portátil, shaders asíncronos y `roms/switch` como carpeta de juegos. |
| **ES-DE** | Lanza los juegos de 3DS con Azahar, si está instalado. |

- Antes de modificar un fichero guarda una copia en `_respaldo_no_borrar/deckboard_ajustes/<fecha>/` y apunta el cambio en `REGISTRO_MOVIMIENTOS.txt`.
- No toca la configuración de un emulador que esté abierto.

```bash
# Ver qué cambiaría, sin tocar nada
python3 ~/git_proyects/DeckBoard/ajustes/aplicar_ajustes.py --simular

# Aplicarlo ahora
python3 ~/git_proyects/DeckBoard/ajustes/aplicar_ajustes.py

# Que se aplique solo en cada arranque (servicio de usuario, sin sudo)
~/git_proyects/DeckBoard/ajustes/instalar_servicio.sh

# Quitar el servicio
~/git_proyects/DeckBoard/ajustes/instalar_servicio.sh --quitar
```

---

## ❌ Desinstalación completa

1. Detén y deshabilita el servicio (si lo configuraste):
    ```bash
    systemctl --user disable --now deckboard.service
    ```
2. Elimina el archivo del servicio:
    ```bash
    rm -f ~/.config/systemd/user/deckboard.service
    systemctl --user daemon-reload
    ```
3. Elimina la carpeta del proyecto:
    ```bash
    rm -rf /home/deck/git_proyects/DeckBoard
    ```

Desinstalar DeckBoard no toca tu biblioteca ni la carpeta `_respaldo_no_borrar`.

---

## 👤 Creador
Desarrollado con ❤️ por **holasoyroca**. Puedes descargar y colaborar con el proyecto desde el repositorio oficial en [GitHub](https://github.com/holasoyroca/deckboard).
