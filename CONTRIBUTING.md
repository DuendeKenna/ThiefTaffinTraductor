# Contribuir a ThiefTaffinTraductor (Keeper's Desk)

¡Gracias por tu interés en mejorar **ThiefTaffinTraductor**! Este proyecto nació para facilitar traducciones de calidad, fieles al lore y editables para *Thief 1/Gold* y *Thief 2* (NewDark) en español (especialmente rioplatense/argentino, pero extensible a cualquier variante o idioma).

## Formas de contribuir

1. **Glosario del Lore y Registros de Facciones** (`backend/app/lore_seed.py`):
   - Sumar términos recurrentes de Fan Missions, nombres canónicos de facciones, ítems o lugares de La Ciudad.
   - Proponer nuevos perfiles de estilo / dialecto (ej. español neutro, español de España, inglés→portugués, etc.).
2. **Diccionario Local Offline** (`backend/app/local_dict.py`):
   - Ampliar patrones composicionales (`Key to ...`, `... Banner`, placas, flechas, botín) para reducir aún más el consumo de API.
3. **Compatibilidad Dark Engine / NewDark** (`backend/app/codec.py`, `backend/app/parsers.py`, `backend/app/mod_manager.py`):
   - Tablas de fuentes `.FON` alternativas para otros idiomas o packs de fuentes.
   - Mejoras en el parser de `.STR`, `.SUB` (`SUB1`) y scripts Squirrel `.nut`.
4. **Interfaz Web** (`frontend/src/`):
   - Mejoras de UX, atajos de teclado, accesibilidad y soporte responsive.

## Flujo de desarrollo local

```bash
# 1. Clonar tu fork
git clone https://github.com/DuendeKenna/ThiefTaffinTraductor-.git
cd ThiefTaffinTraductor

# 2. Backend (Python 3.10+)
python -m venv backend/.venv
# Windows: backend\.venv\Scripts\activate
# Linux/macOS: source backend/.venv/bin/activate
pip install -r backend/requirements.txt

# 3. Frontend (Node.js 18+)
cd frontend
npm install
npm run dev   # o npm run build para compilar estáticos
```

Para correr el backend en modo recarga automática:
```bash
PYTHONPATH=backend uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

## Buenas prácticas antes de abrir un Pull Request

- Verificá que `cd frontend && npx tsc --noEmit && npm run build` termine sin errores.
- **Nunca incluyas** `data/*.sqlite3`, `data/errors.log`, `.env` ni claves de API en tus commits.
- Describí brevemente qué problema resuelve tu cambio y en qué Fan Mission o juego (T1/T2) lo probaste.
