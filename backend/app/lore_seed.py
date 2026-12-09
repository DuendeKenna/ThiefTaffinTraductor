"""
Seed Knowledge Base for Thief: The Dark Project (T1/Gold) & Thief II: The Metal Age (T2):
1. Canonical Lore Glossary (combining official/Clan DLAN Spanish lore from MXPack-Thief
   with Argentine/Rioplatense adaptations & user-specified neologisms like taffer -> tafer).
2. Faction & Character Voice Registers (crucial for cohesive tone across books/goals/dialogues).
3. Living Argentine Style Guide (`DEFAULT_STYLE_GUIDE_ES_AR`), refined continuously as the user edits.
"""

from __future__ import annotations

DEFAULT_GLOSSARY: list[dict] = [
    # --- Slang & Neologismos clave del universo Thief ---
    {
        "term_en": "taffer",
        "term_es": "tafer",
        "category": "slang",
        "status": "locked",
        "alternatives": ["tafer", "tafador"],
        "notes": "Neologismo icónico de La Ciudad (sustantivo/insulto: '¡Ese tafer!', '¡Tafer!'). Plural: 'tafers' o 'taferes'.",
    },
    {
        "term_en": "taffin",
        "term_es": "tafo",
        "category": "slang",
        "status": "locked",
        "alternatives": ["tafo", "tafeando", "maldito tafo"],
        "notes": "Variante adjetiva/participio ('taffin''). Como adjetivo/intensificador usar 'tafo' (ej. 'ese tafo guardia'); si es acción verbal ('quit taffin' around') adaptar o marcar A VER.",
    },
    {
        "term_en": "taffing",
        "term_es": "tafo",
        "category": "slang",
        "status": "locked",
        "alternatives": ["tafo", "tafeando"],
        "notes": "Equivalente a 'taffin'' con g final.",
    },
    {
        "term_en": "bluecoats",
        "term_es": "casacas azules",
        "category": "slang",
        "status": "review_default",
        "alternatives": ["casacas azules", "guardias de casaca azul", "la guardia"],
        "notes": "Jerga callejera de los ladrones para referirse a la Guardia de la Ciudad (City Watch). Marcar A VER en primera aparición si el tono pide alternativa más criolla.",
    },
    {
        "term_en": "ham-heads",
        "term_es": "cabezas de martillo",
        "category": "slang",
        "status": "review_default",
        "alternatives": ["cabezas de martillo", "martilludos", "testas de martillo"],
        "notes": "Apodo despectivo callejero/pagano para los Martillitas ('Hammerites'). Conviene revisar en contexto (A VER).",
    },
    {
        "term_en": "City Watch",
        "term_es": "Guardia de la Ciudad",
        "category": "faction",
        "status": "locked",
        "alternatives": ["Guardia de la Ciudad", "la Guardia"],
        "notes": "Fuerza policial de La Ciudad dirigida en T2 por el Alguacil (Sheriff) Gorman Truart.",
    },
    {
        "term_en": "Sheriff",
        "term_es": "Alguacil",
        "category": "faction",
        "status": "locked",
        "alternatives": ["Alguacil", "Comisario"],
        "notes": "En la traducción clásica de Thief 2 (Gorman Truart) se traduce como 'Alguacil Truart'.",
    },
    # --- Facciones y Deidades ---
    {
        "term_en": "The City",
        "term_es": "La Ciudad",
        "category": "place",
        "status": "locked",
        "alternatives": ["La Ciudad"],
        "notes": "Siempre con mayúscula cuando refiere a la metrópolis sin nombre donde transcurre Thief.",
    },
    {
        "term_en": "Hammerites",
        "term_es": "Martillitas",
        "category": "faction",
        "status": "locked",
        "alternatives": ["Martillitas", "los Martillos"],
        "notes": "Nombre formal/común: 'los Martillitas' ('Orden del Martillo' para 'Order of the Hammer / Hammerite Order'). Garrett a veces les dice coloquialmente 'los Martillos'.",
    },
    {
        "term_en": "Hammerite Order",
        "term_es": "Orden del Martillo",
        "category": "faction",
        "status": "locked",
        "alternatives": ["Orden del Martillo", "Orden Martillita"],
        "notes": "Nombre institucional de la iglesia del Constructor.",
    },
    {
        "term_en": "Master Builder",
        "term_es": "Maestro Constructor",
        "category": "deity",
        "status": "locked",
        "alternatives": ["Maestro Constructor", "Maestro Arquitecto"],
        "notes": "Deidad de Martillitas y Mecanistas. Nota: el parche clásico alternaba 'Constructor' y 'Arquitecto'; estandarizamos 'Constructor / Maestro Constructor' para mantener el vínculo con construir/forjar.",
    },
    {
        "term_en": "The Builder",
        "term_es": "El Constructor",
        "category": "deity",
        "status": "locked",
        "alternatives": ["El Constructor", "El Arquitecto"],
        "notes": "Deidad adorada por la Orden del Martillo y los Mecanistas.",
    },
    {
        "term_en": "Mechanists",
        "term_es": "Mecanistas",
        "category": "faction",
        "status": "locked",
        "alternatives": ["Mecanistas"],
        "notes": "Facción escindida de los Martillitas fundada por el Padre Karras en Thief 2.",
    },
    {
        "term_en": "Father Karras",
        "term_es": "Padre Karras",
        "category": "character",
        "status": "locked",
        "alternatives": ["Padre Karras"],
        "notes": "Profeta y fundador de los Mecanistas.",
    },
    {
        "term_en": "Soulforge",
        "term_es": "Forja del Alma",
        "category": "place",
        "status": "locked",
        "alternatives": ["Forja del Alma", "Catedral de la Forja del Alma"],
        "notes": "Gran catedral-fábrica de Karras al final de Thief 2 ('Soulforge Cathedral').",
    },
    {
        "term_en": "Pagans",
        "term_es": "Paganos",
        "category": "faction",
        "status": "locked",
        "alternatives": ["Paganos"],
        "notes": "Adoradores de la naturaleza salvaje y el Embaucador.",
    },
    {
        "term_en": "The Trickster",
        "term_es": "El Embaucador",
        "category": "deity",
        "status": "locked",
        "alternatives": ["El Embaucador"],
        "notes": "Deidad del caos natural adorada por los Paganos (Constantine en T1).",
    },
    {
        "term_en": "Woodsie Lord",
        "term_es": "Señor del Bosque",
        "category": "deity",
        "status": "locked",
        "alternatives": ["Señor del Bosque"],
        "notes": "Nombre pagano reverencial para el Embaucador.",
    },
    {
        "term_en": "Keepers",
        "term_es": "Guardianes",
        "category": "faction",
        "status": "locked",
        "alternatives": ["Guardianes", "Custodios"],
        "notes": "Orden secreta del equilibrio que entrenó a Garrett.",
    },
    {
        "term_en": "Hand Brotherhood",
        "term_es": "Hermandad de la Mano",
        "category": "faction",
        "status": "locked",
        "alternatives": ["Hermandad de la Mano"],
        "notes": "Orden de magos elementales (T1/Gold: Mage Towers).",
    },
    {
        "term_en": "Aetherial Realm",
        "term_es": "Reino Etéreo",
        "category": "lore",
        "status": "locked",
        "alternatives": ["Reino Etéreo", "Plano Etéreo"],
        "notes": "Plano espiritual mencionado en textos nigrománticos y de la Hermandad de la Mano.",
    },
    # --- Criaturas y Objetos Canónicos ---
    {
        "term_en": "Burrick",
        "term_es": "Burrick",
        "category": "creature",
        "status": "locked",
        "alternatives": ["Burrick"],
        "notes": "Criatura reptiliana subterránea que exhala gas; se mantiene 'Burrick' igual que en T1/T2 español.",
    },
    {
        "term_en": "Haunt",
        "term_es": "Aparición",
        "category": "creature",
        "status": "locked",
        "alternatives": ["Aparición", "Espectro"],
        "notes": "No-muerto esquelético armado de Martillitas caídos.",
    },
    {
        "term_en": "Frogbeast",
        "term_es": "Bestia-rana",
        "category": "creature",
        "status": "locked",
        "alternatives": ["Bestia-rana"],
        "notes": "Criatura anfibia explosiva de los Paganos (T2).",
    },
    {
        "term_en": "Worker Bot",
        "term_es": "Autómata obrero",
        "category": "creature",
        "status": "review_default",
        "alternatives": ["Autómata obrero", "Robot trabajador", "Siervo mecánico"],
        "notes": "Máquina mecanista no armada de mantenimiento.",
    },
    {
        "term_en": "Blackjack",
        "term_es": "Porra",
        "category": "item",
        "status": "locked",
        "alternatives": ["Porra", "Cachiporra"],
        "notes": "Arma de noqueo clásica de Garrett ('Porra' en T1/T2 español).",
    },
    {
        "term_en": "Broadhead Arrow",
        "term_es": "Flecha de punta ancha",
        "category": "item",
        "status": "locked",
        "alternatives": ["Flecha de punta ancha"],
        "notes": "Flecha estándar de combate.",
    },
    {
        "term_en": "Water Arrow",
        "term_es": "Flecha de agua",
        "category": "item",
        "status": "locked",
        "alternatives": ["Flecha de agua"],
        "notes": "Apaga antorchas y limpia sangre.",
    },
    {
        "term_en": "Moss Arrow",
        "term_es": "Flecha de musgo",
        "category": "item",
        "status": "locked",
        "alternatives": ["Flecha de musgo"],
        "notes": "Amortigua pasos sobre pisos ruidosos.",
    },
    {
        "term_en": "Rope Arrow",
        "term_es": "Flecha de cuerda",
        "category": "item",
        "status": "locked",
        "alternatives": ["Flecha de cuerda", "Flecha con soga"],
        "notes": "Se clava en madera y despliega una cuerda.",
    },
    {
        "term_en": "Vine Arrow",
        "term_es": "Flecha de enredadera",
        "category": "item",
        "status": "locked",
        "alternatives": ["Flecha de enredadera", "Flecha de liana"],
        "notes": "Variante pagana de T2 que prende también en rejillas metálicas.",
    },
    {
        "term_en": "Noisemaker Arrow",
        "term_es": "Flecha ruidosa",
        "category": "item",
        "status": "locked",
        "alternatives": ["Flecha ruidosa", "Flecha de distracción"],
        "notes": "Produce ruido mecánico para distraer guardias.",
    },
    {
        "term_en": "Scouting Orb",
        "term_es": "Orbe de reconocimiento",
        "category": "item",
        "status": "locked",
        "alternatives": ["Orbe de reconocimiento", "Orbe explorador"],
        "notes": "Cámara arrojadiza conectada al ojo mecánico de Garrett en T2.",
    },
    {
        "term_en": "Flash Bomb",
        "term_es": "Bomba cegadora",
        "category": "item",
        "status": "locked",
        "alternatives": ["Bomba cegadora", "Bomba de destello"],
        "notes": "Ciega temporalmente a enemigos y daña no-muertos.",
    },
]


FACTION_REGISTERS: dict[str, dict[str, str]] = {
    "garrett": {
        "label": "Garrett (Monólogos, Objetivos y Diario)",
        "guidance": (
            "Voz cínica, seca, irónica y callejera con impronta argentina/rioplatense sobria y natural. "
            "Cuando se habla a sí mismo o al jugador en objetivos ('Get 2700 loot', 'Since you're out here...'), "
            "usá voseo rioplatense fluido ('aprovechá', 'llevate', 'fijate', 'encontrá', 'no mates a nadie', 'acá'). "
            "Evitá tanto el español peninsular ('coger', 'aquí', 'habéis', 'chaval', 'coste') como el lunfardo moderno "
            "anacrónico ('chabón', 'bondi', 'flashear') que rompería la atmósfera steampunk-medieval oscura."
        ),
    },
    "thief_street": {
        "label": "Bajos Fondos, Ladrones, Sirvientes y Tabernas",
        "guidance": (
            "Español argentino coloquial de época/callejero: voseo natural ('vos', 'tenés', 'andá', 'cuidate'), "
            "expresiones vivas ('ni un cobre', 'un buen golpe', 'dormir la mona', 'no es mala gente'), "
            "manteniendo 'tafer' para 'taffer' y 'tafo' para 'taffin''."
        ),
    },
    "hammerite_liturgical": {
        "label": "Martillitas y Escrituras Sagradas (Inglés Arcaico: thou/thy/thee/-eth)",
        "guidance": (
            "¡ATENCIÓN AL LORE! Cuando un texto martillita o escritura sagrada mecanista usa inglés arcaico bíblico "
            "('thy', 'thee', 'thou', 'hath', 'shall', '-eth'), NO uses voseo callejero argentino: usá registro "
            "litúrgico solemne y arcaico ('Alzad vuestras manos al cielo...', 'la Orden derribará...', '¡Salve, Karras!'), "
            "preservando el contraste sagrado frente al habla cotidiana de La Ciudad."
        ),
    },
    "mechanist_formal": {
        "label": "Mecanistas (Informes Técnicos, Ingenieros y Novicios)",
        "guidance": (
            "Tono burocrático-eclesiástico e industrial: frío, metódico y devoto ('Hermano Mayor', 'Hermana Telfa', "
            "'Amado Padre Karras'). Entre superiores y novicios usar trato formal ('usted' / 'ustedes', jamás 'vosotros' "
            "salvo en rezos litúrgicos antiguos), léxico técnico preciso ('refrigerante', 'regulador de energía', 'cámara de cultivo')."
        ),
    },
    "pagan": {
        "label": "Paganos y Hechiceros Silvestres",
        "guidance": (
            "Si es un pagano rústico ('woodsie', 'mansie', plurales retorcidos), recrear cadencia silvestre y extraña "
            "y marcar las deformaciones inventadas como 'A VER'. Si es una hechicera pagana instruida o aliada urbana "
            "(como Veleda Wildthorn), usar tono incisivo, pragmático y natural con modismos rioplatenses sutiles."
        ),
    },
    "noble_mage": {
        "label": "Nobleza, Eruditos y Hermandad de la Mano",
        "guidance": (
            "Español culto, elegante y literario con naturalidad rioplatense (plural siempre 'ustedes', nunca 'vosotros'; "
            "vocabulario rico para tratados de alquimia, nigromancia y cartas aristocráticas)."
        ),
    },
    "ui_system": {
        "label": "Interfaz, Carteles, Placas e Inventario",
        "guidance": (
            "Conciso, claro e inmediato para lectura rápida en HUD o placas en pared. "
            "Respetar los nombres canónicos del inventario de Thief 1/2 y usar 'Costo:' en lugar de 'Coste:'."
        ),
    },
}


DEFAULT_STYLE_GUIDE_ES_AR = """# Guía Viva de Traducción y Estilo: Thief 1 & 2 (Español Argentino / Rioplatense)

## 1. Filosofía General: Cohesión de Lore + Identidad Argentina
Buscamos una traducción **cohesiva, inmersiva y con cadencia argentina (rioplatense)** que se sienta escrita por un gran traductor literario local para el universo oscuro, cínico y steampunk-medieval de *Thief: The Dark Project* y *Thief II: The Metal Age*.

- **PROHIBIDO el español peninsular o neutro involuntario**: Nunca usar *aquí* (usar *acá*), *allí* (usar *allá / ahí*), tuteo (*tú, contigo, para ti, tienes, puedes, quieres, sabes, eres, fíjate, llévate, encuentra, has visto* → usar voseo *vos, con vos, para vos, tenés, podés, querés, sabés, sos, fijate, llevate, encontrá, viste*), *vosotros/as*, *os* (en habla no litúrgica), *coger* (usar *agarrar / tomar / llevarse*), *coste* (usar *costo*), *chaval*, *ordenador*, *patata*, *enfadarse* (usar *enojarse*), *echar de menos* (usar *extrañar*), *date prisa* (usar *apurate*), *comprobar* en exceso (alternar con *revisar / fijarse / chusmear* según registro).
- **PROHIBIDO el lunfardo moderno anacrónico**: Evitar términos del siglo XX/XXI que rompan la fantasía oscura (*chabón, boludo, bondi, celular, guita, flashear, re copado*). Sí usar **voseo clásico y giros rioplatenses atemporales**: *mirá, fijate, llevate, andá, metete, acá, recién, nomás, ni loco, a escondidas, de paso, flor de lío, darse maña*.

## 2. Reglas de Registro según Facción y Hablante
1. **Garrett y Objetivos de Misión (`goals.str`, monólogos `gar*`/`gold*`, briefings)**:
   - Voz seca, sarcástica, calculadora.
   - En objetivos dirigidos al jugador: imperativo con **voseo** (*"Metete en el santuario mecanista y robá la urna..."*, *"Ya que andás por acá, llevate todo lo que puedas. Conseguí 2700 de botín."*).
2. **Ladrones, Guardias, Sirvientes y Pueblo Llano**:
   - Voseo natural en confianza o desprecio; *usted* hacia patrones/nobles (*"No se preocupe, señora..."*).
3. **Martillitas y Liturgia Mecanista (`thou / thy / thee / hath / shall`)**:
   - El inglés antiguo es **deliberado en el lore**. Se traduce con **solemnidad bíblica/arcaica** (*"Alzad vuestras manos al cielo y recibid la bendición de San Cavador"*), manteniendo viva la diferencia entre la lengua muerta de las escrituras y la calle de La Ciudad.
4. **Informes Mecanistas, Cartas Nobles y Tratados Mágicos**:
   - Prosa formal/erudita rioplatense (*ustedeo* en correspondencia jerárquica, plural *ustedes*, vocabulario preciso).

## 3. Slang Inventado y Criterio de Marcado `"A VER"`
- **`taffer` -> `tafer`** | **`taffin'` / `taffing` -> `tafo`** (o verbalizado según contexto).
- **Cuándo marcar un segmento como `"A VER"`**:
  1. Neologismos, insultos compuestos o jergas nuevas de una Fan Mission (ej. *ham-heads*, *bluecoats*, *woodsie*ismos nuevos).
  2. Nombres propios descriptivos de calles, tabernas o artefactos donde cabe decidir si traducir, adaptar o dejar en inglés (ej. *Blackfyre District*, *Tinker Street*, *Bouncing Burrick*).
  3. Acertijos, poemas con rima o pistas de puzzles donde un matiz verbal puede afectar cómo el jugador resuelve el enigma.
  4. Cualquier giro donde convenga ofrecer 2 o 3 alternativas criollas/de lore para elección humana rápida.

## 4. Invariantes Técnicos del Motor Dark Engine
- **Jamás alterar códigos numéricos** (ej. `15274`, montos de botín `2700`, `5.000`).
- **Respetar longitud de páginas (`Page_0`, `Page_1`...)**: las páginas de libros en Thief no hacen scroll vertical.

---
## 5. Reglas Aprendidas de Correcciones Manuales
*(Esta sección se enriquece automáticamente a medida que editás y aprobás traducciones en el estudio).*
"""
