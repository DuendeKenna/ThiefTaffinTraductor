# ThiefTaffinTraductor — Keeper's Desk

[![License: MIT](https://img.shields.io/badge/License-MIT-amber.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/OS-Windows%20%7C%20Linux%20%7C%20macOS-blue.svg)](#cómo-ejecutarlo-según-tu-sistema-operativo)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](backend/requirements.txt)
[![Releases](https://img.shields.io/github/v/release/DuendeKenna/ThiefTaffinTraductor-?label=Descargas)](https://github.com/DuendeKenna/ThiefTaffinTraductor-/releases)

**Estudio open-source, local, portable y multiplataforma** para traducir **Fan Missions (FMs)** y las **campañas originales** de *Thief: The Dark Project / Gold* (T1) y *Thief II: The Metal Age* (T2 / NewDark).

Combina **Google Gemini API**, un **Diccionario Local sin IA**, **Corpus paralelo T1 & T2**, **Glosario vivo del Lore**, **Reglas de Reemplazo y Patrones Regex**, **flujo ágil de revisión `"A VER"`**, **subtitulado multimodal de audio/video (`SUB1`)** y **exportación no destructiva como Mod compatible con AngelLoader**.

> **English summary:** *ThiefTaffinTraductor (Keeper's Desk)* is an open-source, cross-platform translation studio for Thief 1/Gold & Thief 2 (NewDark) Fan Missions and original campaigns. It handles exact Dark Engine `.FON` binary encoding, lossless `.STR` / `.SUB` / Squirrel `.nut` parsing, cohesive Gemini-assisted batch translation, faction-aware style guides, audio/video `.avi` subtitling, and non-destructive NewDark mod / `.7z` packaging for AngelLoader.

---

## Características principales

- **Codificación binaria Dark Engine (`Thief-MXP-ES`)**: editás en UTF-8 limpio y al exportar se codifica exactamente según las fuentes bitmap `.FON` de Thief (`ñ=0xA5`, `Ñ=0xA4`, acentos CP850, `¿=0xBF` en HUD/subtítulos y limpieza automática en pergaminos para evitar caracteres rotos).
- **Fan Missions + Campañas Originales**: importa FMs desde carpeta, `.7z` o `.zip`, o trabaja sobre los juegos base (*Thief 1* y *Thief 2*) preservando siempre backups originales y cargando traducciones previas en español como referencia paralela.
- **Corpus paralelo T1 & T2**: indexa automáticamente los `.CRF` originales en inglés junto a las traducciones existentes en tu instalación para resolver al instante ítems heredados del juego base y comparar traducciones.
- **Diccionario Local + Traducción Cohesiva con Gemini**: resuelve ítems simples, llaves, flechas y placas offline sin gastar cuota de IA, y reserva Gemini para libros completos (manteniendo continuidad entre `Page_0`, `Page_1`...), objetivos y diálogos respetando registros por facción (Garrett, Martillitas, Mecanistas, Paganos, Nobleza, Guardias, Guardianes).
- **Flujo `"A VER"` y Memoria de Estilo**: detecta términos del lore y neologismos (`taffer → tafer`, `taffin → tafo`, etc.) con sugerencias en 1 clic, atajos de teclado (`Ctrl+Enter`, `Alt+M`, `Alt+R`, `Alt+↑/↓`) y destila tus correcciones manuales en una **Guía Viva de Estilo** editable (`data/guia_estilo_argentina.md`).
- **Diálogos y Cinemáticas (`Movies/*.avi`, `snd/**`)**: reproductor integrado en el navegador + transcripción y subtitulado multimodal con Gemini hacia formato `SUB1` (`.sub`) nativo de NewDark.
- **Mods de Traducción no destructivos + AngelLoader**: exporta como Mod en `MODS\Tradu_<Variante>\` (`mod_path` para campañas base) o `MODS\TraduFM_<FM>_<Variante>\` (`uber_mod_path` para FMs en AngelLoader), permitiendo alternar fácilmente entre variantes (ej. *Español Neutro* vs *Español Argentino*) o empaquetar en `.7z` (LZMA2) / `.zip`.

---

## Cómo ejecutarlo según tu Sistema Operativo

### Opción A — Binario Standalone (Recomendada, sin instalar Python ni Node.js)

Descargá el ejecutable de tu sistema operativo desde la pestaña **[Releases](https://github.com/DuendeKenna/ThiefTaffinTraductor-/releases)** (o compilalo localmente con `python build_binary.py`):

- **Windows**: doble clic en **`TTT.exe`**
- **Linux**:
  ```bash
  chmod +x TTT
  ./TTT
  ```
- **macOS**:
  ```bash
  chmod +x TTT
  ./TTT
  ```
  > *Nota macOS:* si Gatekeeper bloquea el binario sin firmar la primera vez, hacé clic derecho → **Abrir**, o ejecutá `xattr -d com.apple.quarantine ./TTT`.

El binario es **100 % portable**: crea su carpeta `data/` al lado del ejecutable y abre automáticamente `http://127.0.0.1:8000` en tu navegador. Si querés usar otro puerto, definí la variable de entorno `KEEPERS_DESK_PORT=8080`.

---

### Opción B — Desde el código fuente (Windows / Linux / macOS)

Requisitos:
- **Python 3.10+**
- **Node.js 18+** (solo necesario la primera vez para compilar la interfaz React en `frontend/dist`)
- *Opcionales recomendados:* `7z` (`p7zip-full` en Linux / `p7zip` en macOS) para `.7z` y `ffmpeg` para reproducir cinemáticas `.avi` en el navegador. *(En Windows con AngelLoader, `7z.exe` se detecta automáticamente.)*

```bash
git clone https://github.com/DuendeKenna/ThiefTaffinTraductor-.git
cd ThiefTaffinTraductor
```

Luego iniciá con el lanzador de tu sistema:
- **Windows**: doble clic en **`iniciar_estudio.bat`** (o `python launch.py`)
- **Linux**:
  ```bash
  chmod +x iniciar_estudio.sh
  ./iniciar_estudio.sh
  ```
  *(Opcionales en Debian/Ubuntu: `sudo apt install p7zip-full ffmpeg`)*
- **macOS**: doble clic en **`iniciar_estudio.command`** (o `python3 launch.py`)
  *(Opcionales con Homebrew: `brew install p7zip ffmpeg`)*

En la primera ejecución, `launch.py` compila automáticamente el frontend (`frontend/dist`), crea `backend/.venv` e instala `backend/requirements.txt`.

---

### Opción C — Compilar tu propio binario ejecutable

```bash
# 1. Compilar interfaz web (React + TypeScript + Vite)
cd frontend
npm install
npm run build
cd ..

# 2. Compilar binario standalone para tu sistema operativo
pip install -r backend/requirements.txt pyinstaller
python build_binary.py
# Salida: dist/TTT.exe (Windows) o dist/TTT (Linux/macOS)
```

Al crear y subir un tag de versión (`git tag v1.0.0 && git push --tags`), GitHub Actions ([.github/workflows/release.yml](.github/workflows/release.yml)) compila y publica automáticamente los binarios para **Windows, Linux y macOS**.

---

## Primeros pasos dentro de la app

1. Abrí **`Configurar API Key`** (arriba a la derecha), pegá tu clave de **Google Gemini API** y configurá la ruta a tu instalación de Thief 1 / Thief 2.
2. Usá **`Cambiar / Importar FM`** para cargar una Fan Mission (carpeta, `.7z` o `.zip`) o las **Campañas Originales** de Thief 1 / Thief 2.
3. Traducí primero lo trivial con el **Diccionario Local** y luego los libros/objetivos en lote con **Gemini**.
4. Revisá los términos marcados en **`A VER`**, afiná tus reglas en **`Reemplazar`** y exportá como **Mod de Traducción** o paquete **`.7z`**.

---

## Privacidad y Seguridad

- Tu **API Key de Gemini**, tu base de proyectos y los logs se guardan **exclusivamente en local** dentro de `data/thief_translator.sqlite3` y `data/errors.log`.
- Todos esos archivos están excluidos en [`.gitignore`](.gitignore) para que nunca se filtren credenciales ni datos personales al repositorio.

---

## Contribuir

¡Toda ayuda de la comunidad de Thief es bienvenida! Leé [CONTRIBUTING.md](CONTRIBUTING.md) para ver cómo sumar perfiles de idioma/dialecto, mejorar el glosario del lore, ampliar el diccionario local o enviar Pull Requests.

## Créditos

- **Ícono de la aplicación (`assets/ttt.ico`)**: obra de [TheDoctor45](https://www.deviantart.com/thedoctor45) en DeviantArt.

## Licencia

Distribuido bajo licencia **MIT**. Consultá [LICENSE](LICENSE) para más detalles.
