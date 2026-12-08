# Changelog

## v0.1.0-alpha.2 (2026-12-08)

- chore: add publicar_version.bat interactive release helper (`9751d33`)
- feat: add GitHub link, automatic update notifier, self-updater, and stand-by notice for PRs (`b5540f7`)
- chore: update repository URLs to ThiefTaffinTraductor (`b15b1c6`)
- docs: update README for Alpha status & latest features, add semi-auto VERSION bumper (`9cf5aa0`)
- feat: auto-register spanish and SelectedLang=spanish in AngelLoader FMData.ini on FM sync (`bd40e16`)
- fix: tune llama-server Vulkan offload (16 layers) + auto CPU fallback & error reporting for Gemma 3 (`bd9e226`)
- feat: simplify Propagate to 2 fields (Idioma Original + Reemplazo), smart mission-wide Lore flagging, and rename InglÃ©s labels to Idioma Original (`11a1486`)
- fix: normalize line endings in _read_text_safe to prevent doubled CRLF in Notas FM (`dfbb2b7`)
- feat: fix readme_ES CRLF, bundle AngelLoader Spanish.ini, and add AngelLoader ES diff/editor tab (`e212554`)
- feat: save Notas FM as _ES file in FM root for AngelLoader readme discovery (`aeb8179`)
- feat: exclude TITLES.STR from batch auto-translation, add single-segment translate, multi-model variants history, and live violet Lore glossary matching (`26f2241`)
- fix: Gemini/Llama snippet calls, GGUF timeout tuning, and in-place Notas FM editor with auto-collapse (`e0f91fe`)
- feat: filter uninstalled FMs in AngelLoader, simplify Mesa de Edicion badge, add Notas FM section (`641e619`)
- feat: add +200 Flores-200 language picker (+) to Config (`890d8fc`)
- feat: add offline local translation models (NLLB-200 & GGUF) with Subtitle Edit-style manager (`beb5737`)

