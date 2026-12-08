# ThiefTaffinTraductor (`TTT`)

[![Status: Alpha](https://img.shields.io/badge/Estado-Desarrollo%20Alpha-orange.svg)](#estado-del-proyecto)
[![Version](https://img.shields.io/badge/Versi%C3%B3n-0.1.0--alpha.2-amber.svg)](VERSION)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/OS-Windows%20%7C%20Linux%20%7C%20macOS-blue.svg)](#cómo-ejecutarlo-según-tu-sistema-operativo)
[![Releases](https://img.shields.io/github/v/release/DuendeKenna/ThiefTaffinTraductor?include_prereleases&label=Descargas)](https://github.com/DuendeKenna/ThiefTaffinTraductor/releases)

> **Estado del proyecto:** `TTT` se encuentra actualmente en **desarrollo Alpha** (`v0.1.0-alpha.2`). Es completamente funcional para traducir Fan Missions y campañas base, pero la interfaz, los flujos y los formatos pueden seguir evolucionando entre versiones.

**ThiefTaffinTraductor (`TTT`)** es un estudio open-source, local, portable y multiplataforma para traducir **Fan Missions (FMs)** y **campañas originales** de *Thief: The Dark Project / Gold* (T1) y *Thief II: The Metal Age* (T2 / NewDark) a cualquier idioma.

> **English summary:** *ThiefTaffinTraductor (`TTT`)* is an open-source, cross-platform translation studio (currently in **Alpha**) for Thief 1/Gold & Thief 2 (NewDark) Fan Missions and original campaigns. It supports cloud AI (**Gemini API**) and 100% free offline models (**Meta NLLB-200** + local **GGUF LLMs** via `llama.cpp`), native AngelLoader integration, multi-model version history per segment, live Lore Glossary suggestions, side-by-side `.avi`/`.sub` subtitling, and non-destructive localized exports.

---

## Prestaciones principales

- **3 Motores de Traducción (Nube + 100 % Gratis y Offline)**:
  - **Google Gemini API**: máxima calidad literaria con lotes secuenciales y barra de progreso.
  - **Meta NLLB-200 (`ctranslate2` int8 en CPU)**: gratis, 100 % offline, veloz sin GPU dedicada y compatible con **+200 idiomas** (selector curado + buscador **`+`** de Flores-200).
  - **LLMs locales GGUF (`llama.cpp` con Vulkan/CPU)**: modelos **Qwen 2.5 3B** y **Gemma 3 4B** descargables desde un **Gestor de Modelos** estilo *Subtitle Edit* dentro de `Config`.
  - **Diccionario Local (sin IA)**: resuelve ítems triviales, llaves, flechas, placas y coincidencias del juego base sin gastar cuota ni CPU.
- **Historial persistente multi-modelo**: cada traducción (Gemini, NLLB, GGUF o Manual) queda guardada en tu base local SQLite para comparar y alternar versiones por segmento en 1 clic sin volver a generar. Incluye botón **`Traducir solo este texto`** además de archivo completo o lotes (excluyendo `TITLES.STR` del lote automático).
- **Integración nativa con AngelLoader**:
  - Detecta automáticamente las FMs instaladas desde `AngelLoader\Data\Config.ini` y `FMData.ini`.
  - Guarda las traducciones de forma **no destructiva** dentro de las subcarpetas del idioma en la propia FM (`books/spanish`, `strings/spanish`, `intrface/miss*/spanish`, `subtitles/spanish`) y actualiza automáticamente `FMData.ini` para habilitar el idioma en AngelLoader sin pisar los archivos originales.
- **Sección `Notas FM` (Readmes)**: permite seleccionar solo la descripción de la misión en `readme.txt` / `fm.ini`, traducir esa parte, insertarla en el archivo completo editable y guardarla como `readme_ES.txt` en la raíz de la FM (detectado por AngelLoader sin pisar el original).
- **Glosario vivo del Lore, Reglas de Reemplazo y Flujo `"A VER"`**:
  - Sugerencias en vivo del **Glosario Lore** destacadas en violeta dentro del editor y de `Alternativas sugeridas`.
  - **Propagar término** en toda la misión desde 2 campos (*Idioma Original* → *Reemplazo*) con marcado automático de segmentos a revisar.
  - **Guía de Estilo** viva y editable, más diccionario de reemplazos con soporte Regex y atajos de teclado (`Ctrl+S`, `Ctrl+Enter`, `Alt+M`, `Alt+R`, `Alt+↑/↓`).
- **Diálogos y Video (`Movies/*.avi`, `snd/**`)**: reproductor integrado en el navegador con caché temporal vaciable desde `Config` y editor de subtítulos lado a lado en formato `SUB1` (`.sub`) nativo de NewDark.
- **Codificación binaria Dark Engine (`.FON`)**: editás en UTF-8 limpio y al exportar se codifica exactamente según las fuentes bitmap de Thief para evitar caracteres rotos en pergaminos, HUD y subtítulos.
- **Pestaña `AngelLoader ES`**: incluye nuestra traducción completa de la interfaz de AngelLoader al español (`angelloader/Spanish.ini`), descarga en 1 clic desde GitHub, detección automática de textos nuevos o modificados cuando actualizás AngelLoader y editor directo.

---

## Cómo ejecutarlo según tu Sistema Operativo

### Opción A — Binario Standalone (Recomendada, sin instalar Python ni Node.js)

Descargá el ejecutable para tu sistema desde **[Releases](https://github.com/DuendeKenna/ThiefTaffinTraductor/releases)** (o compilalo con `python build_binary.py`):

- **Windows**: doble clic en **`TTT.exe`**
- **Linux / macOS**:
  ```bash
  chmod +x TTT
  ./TTT
  ```
  > *Nota macOS:* si Gatekeeper bloquea el binario sin firmar la primera vez, hacé clic derecho → **Abrir**, o ejecutá `xattr -d com.apple.quarantine ./TTT`.

El binario es **100 % portable**: crea su carpeta `data/` al lado del ejecutable y abre `http://127.0.0.1:8000` en tu navegador. Para usar otro puerto, definí `KEEPERS_DESK_PORT=8080`.

### Opción B — Desde el código fuente (Windows / Linux / macOS)

Requisitos: **Python 3.10+** y **Node.js 18+** (solo para compilar `frontend/dist` la primera vez).

```bash
git clone https://github.com/DuendeKenna/ThiefTaffinTraductor.git
cd ThiefTaffinTraductor
```

Iniciá según tu sistema:
- **Windows**: doble clic en **`iniciar_estudio.bat`** (o `python launch.py`)
- **Linux**: `chmod +x iniciar_estudio.sh && ./iniciar_estudio.sh`
- **macOS**: doble clic en **`iniciar_estudio.command`** (o `python3 launch.py`)

### Opción C — Compilar tu propio binario

```bash
cd frontend && npm install && npm run build && cd ..
pip install -r backend/requirements.txt pyinstaller
python build_binary.py
# Salida: dist/TTT.exe (Windows) o dist/TTT (Linux/macOS)
```

---

## Cómo usarlo paso a paso

1. **Configuración inicial (`Config`)**:
   - Indicá la carpeta de **AngelLoader** (y opcionalmente las carpetas de *Thief 1* / *Thief 2* si querés traducir también las campañas base).
   - Elegí el **Motor de Traducción** (Gemini API con tu clave, o NLLB-200 / GGUF gratis offline descargando el modelo desde el gestor) y el par **Idioma Origen → Idioma Destino** (podés sumar cualquiera de los +200 idiomas con el botón **`+`**).
2. **Elegir misión o juego base**:
   - Seleccioná cualquier Fan Mission instalada en AngelLoader (o un juego original) desde el menú desplegable superior izquierdo.
3. **Traducir y revisar**:
   - Usá **`Diccionario Local`** para resolver ítems simples al instante y luego **`Traducir pendientes`** (en lotes con progreso), **`Traducir archivo completo`** o **`Traducir solo este texto`** para probar y comparar modelos usando las píldoras de **`Versiones guardadas`**.
   - Revisá las marcas **`A VER`**, aplicá chips violetas del **Glosario Lore** y usá **`Notas FM`** para traducir la descripción del readme.
4. **Probar en el juego**:
   - Cada cambio guardado se sincroniza automáticamente en la carpeta del idioma dentro de la FM (y registra el idioma en AngelLoader). Abrí AngelLoader y jugá la misión en tu idioma sin haber tocado los archivos originales.

---

## Versionado semi-automático (para mantenedores)

La versión actual vive en [VERSION](VERSION). Para publicar una nueva versión alpha/beta/estable:

```bash
python scripts/bump_version.py alpha   # 0.1.0-alpha.1 -> 0.1.0-alpha.2
# o: python scripts/bump_version.py beta | patch | minor
git push origin main --tags
```

El script actualiza `VERSION`, agrega los commits recientes a `CHANGELOG.md`, crea el commit y el tag `vX.Y.Z-...`. Al hacer `git push --tags`, GitHub Actions ([release.yml](.github/workflows/release.yml)) compila y publica automáticamente los binarios para Windows, Linux y macOS.

---

## Privacidad y Seguridad

- Tu **API Key de Gemini**, tu base SQLite (`data/thief_translator.sqlite3`), los modelos descargados (`data/models/`) y los logs (`data/errors.log`) se guardan **exclusivamente en tu PC** y están excluidos en [`.gitignore`](.gitignore).

## Contribuciones y Pull Requests

> **Estado: en stand by.** Mientras el proyecto siga en desarrollo Alpha activo, las contribuciones externas y los Pull Requests están **en pausa** (no se están revisando ni integrando PRs por el momento). Si querés adaptar el código para tu uso personal, sos libre de hacer un *fork* bajo la licencia MIT.

## Créditos

- **Ícono de la aplicación (`assets/ttt.ico`)**: obra de [TheDoctor45](https://www.deviantart.com/thedoctor45) en DeviantArt.

## Licencia

Distribuido bajo licencia **MIT**. Consultá [LICENSE](LICENSE) para más detalles.
