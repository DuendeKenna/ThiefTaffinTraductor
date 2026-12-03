import React, { useEffect, useState } from 'react';
import { BookMarked, Check, Plus, Search, Trash2 } from 'lucide-react';
import { api } from '../api';
import type { GlossaryTerm } from '../types';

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

  // Form to add/edit glossary term (always visible on the right panel)
  const [editingId, setEditingId] = useState<number | null>(null);
  const [termEn, setTermEn] = useState(initialTermEn);
  const [termEs, setTermEs] = useState('');
  const [cat, setCat] = useState('lore');
  const [status, setStatus] = useState<'locked' | 'review_default' | 'learned'>('locked');
  const [alts, setAlts] = useState('');
  const [notes, setNotes] = useState('');

  const loadGlossary = async () => {
    const res = await api.listGlossary(glossarySearch);
    setTerms(res.terms);
  };

  useEffect(() => {
    loadGlossary();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [glossarySearch]);

  useEffect(() => {
    if (initialTermEn) {
      setEditingId(null);
      setTermEn(initialTermEn);
    }
  }, [initialTermEn]);

  const resetForm = () => {
    setEditingId(null);
    setTermEn('');
    setTermEs('');
    setCat('lore');
    setStatus('locked');
    setAlts('');
    setNotes('');
  };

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
      resetForm();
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
      {/* LEFT: Scrollable Lore Glossary Terms List */}
      <div className="col-span-7 border-r border-slate-800 bg-[#0e111a] flex flex-col overflow-hidden">
        <div className="p-5 pb-3 space-y-3 border-b border-slate-800/80 shrink-0">
          <div>
            <h2 className="text-sm font-bold text-amber-300 flex items-center gap-2">
              <BookMarked className="w-4 h-4" /> Glosario Vivo del Lore &amp; Jerga (T1 / T2)
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Se inyecta automáticamente en Gemini. Hacé clic en cualquier término para editarlo a la derecha, fijar
              traducciones (ej. <code>taffer → tafer</code>) o marcarlos siempre <strong>"A VER"</strong>.
            </p>
          </div>

          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={glossarySearch}
              onChange={(e) => setGlossarySearch(e.target.value)}
              placeholder="Filtrar glosario por idioma original, traducción o notas..."
              className="w-full bg-[#0b0d13] border border-slate-800 rounded-md pl-8 pr-3 py-1.5 text-xs text-slate-100 outline-none focus:border-amber-500/60"
            />
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-5 pt-3 space-y-2">
          {terms.length === 0 ? (
            <div className="text-xs text-slate-500 text-center py-10">
              No se encontraron términos que coincidan con el filtro.
            </div>
          ) : (
            terms.map((t) => {
              const isSelected = editingId === t.id;
              return (
                <div
                  key={t.id}
                  onClick={() => editExisting(t)}
                  className={`rounded-md p-3 border flex items-start justify-between gap-2 cursor-pointer transition ${
                    isSelected
                      ? 'bg-amber-500/12 border-amber-400/60'
                      : 'bg-[#121622] hover:bg-[#161b2a] border-slate-800/90'
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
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
                      api.deleteGlossary(t.id).then(() => {
                        if (editingId === t.id) resetForm();
                        loadGlossary();
                        onGlossaryUpdated?.();
                      });
                    }}
                    className="text-slate-500 hover:text-rose-400 p-1 cursor-pointer shrink-0"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              );
            })
          )}
        </div>
      </div>

      {/* RIGHT: Always-Visible Add / Edit Glossary Form */}
      <div className="col-span-5 bg-[#0b0d13] overflow-y-auto p-5">
        <form
          onSubmit={handleSaveTerm}
          className="bg-[#131824] border border-slate-800 rounded-xl p-5 space-y-3.5 sticky top-0 shadow-lg"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold uppercase tracking-wider text-amber-300">
              {editingId ? `Editando término #${editingId}` : 'Nuevo término del Lore'}
            </h3>
            {editingId && (
              <button
                type="button"
                onClick={resetForm}
                className="text-xs text-slate-400 hover:text-slate-200 cursor-pointer"
              >
                + Crear nuevo
              </button>
            )}
          </div>

          <div className="space-y-3 text-xs">
            <div>
              <label className="block text-slate-300 font-medium mb-1">Término en Idioma Original</label>
              <input
                value={termEn}
                onChange={(e) => setTermEn(e.target.value)}
                placeholder="Ej: taffer, bluecoats, Hammerites..."
                className="w-full bg-[#090b10] border border-slate-700 focus:border-amber-400 rounded px-3 py-2 text-slate-100 outline-none"
              />
            </div>

            <div>
              <label className="block text-slate-300 font-medium mb-1">Traducción preferida (ES)</label>
              <input
                value={termEs}
                onChange={(e) => setTermEs(e.target.value)}
                placeholder="Ej: tafer, vigis, Martillitas..."
                className="w-full bg-[#090b10] border border-slate-700 focus:border-emerald-400 rounded px-3 py-2 text-emerald-200 outline-none"
              />
            </div>

            <div className="grid grid-cols-2 gap-2.5">
              <div>
                <label className="block text-slate-400 mb-1">Categoría</label>
                <select
                  value={cat}
                  onChange={(e) => setCat(e.target.value)}
                  className="w-full bg-[#090b10] border border-slate-700 rounded px-2.5 py-2 text-slate-200 outline-none"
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
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Comportamiento</label>
                <select
                  value={status}
                  onChange={(e) => setStatus(e.target.value as any)}
                  className="w-full bg-[#090b10] border border-slate-700 rounded px-2.5 py-2 text-slate-200 outline-none"
                >
                  <option value="locked">Canónico Fijo</option>
                  <option value="review_default">Marcar siempre A VER</option>
                  <option value="learned">Aprendido</option>
                </select>
              </div>
            </div>

            <div>
              <label className="block text-slate-300 font-medium mb-1">Alternativas sugeridas (separadas por coma)</label>
              <input
                value={alts}
                onChange={(e) => setAlts(e.target.value)}
                placeholder="Ej: gil, salame, tonto"
                className="w-full bg-[#090b10] border border-slate-700 rounded px-3 py-2 text-slate-200 outline-none"
              />
            </div>

            <div>
              <label className="block text-slate-300 font-medium mb-1">Notas de contexto / lore</label>
              <textarea
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                rows={3}
                placeholder="Contexto de uso en La Ciudad o aclaraciones para Gemini y el traductor..."
                className="w-full bg-[#090b10] border border-slate-700 rounded px-3 py-2 text-slate-300 outline-none"
              />
            </div>
          </div>

          <button
            type="submit"
            className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-md bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-xs cursor-pointer"
          >
            {editingId ? <Check className="w-4 h-4" /> : <Plus className="w-4 h-4" />}
            {editingId ? 'Guardar cambios en el término' : 'Agregar al Glosario del Lore'}
          </button>
        </form>
      </div>
    </div>
  );
};
