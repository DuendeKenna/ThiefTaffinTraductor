import React, { useEffect, useState } from 'react';
import { BookMarked, Plus, Search, Trash2 } from 'lucide-react';
import { api } from '../api';
import type { CorpusHit, GlossaryTerm } from '../types';

interface Props {
  initialTermEn?: string;
  onGlossaryUpdated?: () => void;
  notify: (msg: string, kind?: 'success' | 'info' | 'error') => void;
}

export const LoreCorpusWorkspace: React.FC<Props> = ({
  initialTermEn = '',
  onGlossaryUpdated,
  notify,
}) => {
  const [terms, setTerms] = useState<GlossaryTerm[]>([]);
  const [glossarySearch, setGlossarySearch] = useState('');

  // Form to add/edit glossary term
  const [editingId, setEditingId] = useState<number | null>(null);
  const [termEn, setTermEn] = useState(initialTermEn);
  const [termEs, setTermEs] = useState('');
  const [cat, setCat] = useState('lore');
  const [status, setStatus] = useState<'locked' | 'review_default' | 'learned'>('locked');
  const [alts, setAlts] = useState('');
  const [notes, setNotes] = useState('');

  // Base-game Corpus search (8280 entries from T1 & T2)
  const [corpusQuery, setCorpusQuery] = useState('Martillitas');
  const [corpusGame, setCorpusGame] = useState('');
  const [corpusHits, setCorpusHits] = useState<CorpusHit[]>([]);

  const loadGlossary = async () => {
    const res = await api.listGlossary(glossarySearch);
    setTerms(res.terms);
  };

  const runCorpusSearch = async () => {
    const res = await api.searchCorpus(corpusQuery, corpusGame);
    setCorpusHits(res.results);
  };

  useEffect(() => {
    loadGlossary();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [glossarySearch]);

  useEffect(() => {
    runCorpusSearch();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [corpusGame]);

  useEffect(() => {
    if (initialTermEn) setTermEn(initialTermEn);
  }, [initialTermEn]);

  const handleSaveTerm = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!termEn.trim() || !termEs.trim()) return;
    try {
      const res = await api.upsertGlossary({
        id: editingId ?? undefined,
        term_en: termEn.trim(),
        term_es: termEs.trim(),
        category: cat,
        status,
        alternatives: alts
          .split(',')
          .map((x) => x.trim())
          .filter(Boolean),
        notes,
      });
      notify(
        `Término "${termEn.trim()}" → "${termEs.trim()}" guardado` +
          (res.updated_segments > 0
            ? ` y reflejado automáticamente en ${res.updated_segments} textos de la Mesa de Edición.`
            : ' en el Glosario del Lore.'),
        'success'
      );
      setEditingId(null);
      setTermEn('');
      setTermEs('');
      setAlts('');
      setNotes('');
      await loadGlossary();
      onGlossaryUpdated?.();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  };

  const editExisting = (t: GlossaryTerm) => {
    setEditingId(t.id);
    setTermEn(t.term_en);
    setTermEs(t.term_es);
    setCat(t.category);
    setStatus(t.status);
    setAlts(t.alternatives.join(', '));
    setNotes(t.notes);
  };

  return (
    <div className="grid grid-cols-12 h-[calc(100vh-64px)]">
      {/* LEFT: Editable Lore Glossary (tafer, tafo, factions, items) */}
      <div className="col-span-6 border-r border-slate-800 bg-[#0e111a] overflow-y-auto p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-sm font-bold text-amber-300 flex items-center gap-2">
              <BookMarked className="w-4 h-4" /> Glosario Vivo del Lore &amp; Jerga (T1 / T2 / ES-AR)
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Se inyecta automáticamente en Gemini. Podés fijar traducciones (ej. <code>taffer → tafer</code>) o
              pedir que ciertos términos se marquen siempre <strong>"A VER"</strong>.
            </p>
          </div>
        </div>

        {/* Add/Update Term Form */}
        <form onSubmit={handleSaveTerm} className="bg-[#141926] border border-slate-800 rounded-lg p-3.5 space-y-2.5">
          <div className="grid grid-cols-2 gap-2">
            <input
              value={termEn}
              onChange={(e) => setTermEn(e.target.value)}
              placeholder="Término en inglés (ej. taffer, bluecoats)"
              className="bg-[#0b0d13] border border-slate-700 rounded px-2.5 py-1.5 text-xs text-slate-100"
            />
            <input
              value={termEs}
              onChange={(e) => setTermEs(e.target.value)}
              placeholder="Traducción preferida (ej. tafer)"
              className="bg-[#0b0d13] border border-slate-700 rounded px-2.5 py-1.5 text-xs text-emerald-200"
            />
          </div>
          <div className="grid grid-cols-3 gap-2">
            <select
              value={cat}
              onChange={(e) => setCat(e.target.value)}
              className="bg-[#0b0d13] border border-slate-700 rounded px-2 py-1.5 text-xs text-slate-200"
            >
              <option value="slang">Slang / Jerga</option>
              <option value="faction">Facción</option>
              <option value="deity">Deidad / Religión</option>
              <option value="place">Lugar</option>
              <option value="character">Personaje</option>
              <option value="creature">Criatura</option>
              <option value="item">Objeto / Arma</option>
              <option value="lore">Lore general</option>
            </select>
            <select
              value={status}
              onChange={(e) => setStatus(e.target.value as any)}
              className="bg-[#0b0d13] border border-slate-700 rounded px-2 py-1.5 text-xs text-slate-200"
            >
              <option value="locked">Canónico Fijo</option>
              <option value="review_default">Marcar siempre A VER</option>
              <option value="learned">Aprendido</option>
            </select>
            <input
              value={alts}
              onChange={(e) => setAlts(e.target.value)}
              placeholder="Alternativas (sep. por coma)"
              className="bg-[#0b0d13] border border-slate-700 rounded px-2.5 py-1.5 text-xs text-slate-200"
            />
          </div>
          <div className="flex gap-2">
            <input
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Notas de contexto / lore para el traductor..."
              className="flex-1 bg-[#0b0d13] border border-slate-700 rounded px-2.5 py-1.5 text-xs text-slate-300"
            />
            <button
              type="submit"
              className="inline-flex items-center gap-1 px-3.5 py-1.5 rounded bg-amber-500 hover:bg-amber-400 text-slate-950 font-semibold text-xs cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" /> Guardar
            </button>
          </div>
        </form>

        <input
          value={glossarySearch}
          onChange={(e) => setGlossarySearch(e.target.value)}
          placeholder="Filtrar glosario..."
          className="w-full bg-[#0b0d13] border border-slate-800 rounded px-3 py-1.5 text-xs"
        />

        <div className="space-y-2">
          {terms.map((t) => (
            <div
              key={t.id}
              onClick={() => editExisting(t)}
              className="bg-[#121622] hover:bg-[#161b2a] border border-slate-800/90 rounded-md p-3 flex items-start justify-between gap-2 cursor-pointer"
            >
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-mono font-bold text-slate-100">{t.term_en}</span>
                  <span className="text-xs text-slate-500">→</span>
                  <span className="text-xs font-semibold text-emerald-300">{t.term_es}</span>
                  <span
                    className={`text-[10px] px-1.5 py-0.5 rounded ${
                      t.status === 'review_default'
                        ? 'bg-amber-500/20 text-amber-300'
                        : 'bg-slate-800 text-slate-400'
                    }`}
                  >
                    {t.status === 'review_default' ? 'Marca A VER' : t.category}
                  </span>
                </div>
                {t.notes && <p className="text-[11px] text-slate-400 mt-1">{t.notes}</p>}
              </div>
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  api.deleteGlossary(t.id).then(loadGlossary);
                }}
                className="text-slate-500 hover:text-rose-400 p-1 cursor-pointer"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* RIGHT: Parallel Base-Game Corpus Search (MXPack-Thief T1 + T2) */}
      <div className="col-span-6 bg-[#0b0d13] overflow-y-auto p-5 space-y-4">
        <div>
          <h2 className="text-sm font-bold text-sky-300">
            Corpus Paralelo Original de Thief 1 &amp; Thief 2 (C:\MXP.dev\MXPack-Thief)
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Consultá al instante las <strong>8.280 entradas originales EN ↔ ES</strong> (libros, objetos, objetivos y
            subtítulos) de ambos juegos para mantener coherencia total con la saga.
          </p>
        </div>

        <div className="flex gap-2">
          <div className="relative flex-1">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={corpusQuery}
              onChange={(e) => setCorpusQuery(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && runCorpusSearch()}
              placeholder="Buscar en T1/T2 (ej. Builder, Trickster, Soulforge, Karras, Basso, Burrick)..."
              className="w-full bg-[#121622] border border-slate-700 rounded pl-8 pr-3 py-1.5 text-xs text-slate-100 outline-none"
            />
          </div>
          <select
            value={corpusGame}
            onChange={(e) => setCorpusGame(e.target.value)}
            className="bg-[#121622] border border-slate-700 rounded px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="">T1 + T2</option>
            <option value="T1">Thief 1 / Gold</option>
            <option value="T2">Thief 2</option>
          </select>
          <button
            onClick={runCorpusSearch}
            className="px-3.5 py-1.5 rounded bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-xs cursor-pointer"
          >
            Buscar
          </button>
        </div>

        <div className="space-y-2.5">
          {corpusHits.map((h) => (
            <div key={h.id} className="bg-[#121622] border border-slate-800 rounded-md p-3.5 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-mono text-amber-300/90">
                  [{h.game}] {h.category} • {h.file_key} ({h.entry_key})
                </span>
              </div>
              {h.text_en && (
                <p className="text-xs text-slate-300 whitespace-pre-wrap leading-relaxed border-l-2 border-slate-700 pl-2.5">
                  {h.text_en}
                </p>
              )}
              <p className="text-xs text-emerald-300 whitespace-pre-wrap leading-relaxed border-l-2 border-emerald-500/50 pl-2.5">
                {h.text_es}
              </p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
