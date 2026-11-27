import React, { useEffect, useState } from 'react';
import { Check, Plus, Replace, Search, Trash2, Zap } from 'lucide-react';
import { api } from '../api';
import type { ReplacementRule } from '../types';
import { applyReplacementRulesClient } from '../utils/replacements';

interface Props {
  projectId: number | null;
  rules: ReplacementRule[];
  initialEditRule: ReplacementRule | null;
  initialFindText: string;
  onRulesChanged: (rules: ReplacementRule[]) => void;
  onProjectMutated: () => void;
  notify: (msg: string, kind?: 'success' | 'info' | 'error') => void;
}

export const ReplaceWorkspace: React.FC<Props> = ({
  projectId,
  rules,
  initialEditRule,
  initialFindText,
  onRulesChanged,
  onProjectMutated,
  notify,
}) => {
  const [editingId, setEditingId] = useState<number | null>(null);
  const [findText, setFindText] = useState('');
  const [replaceText, setReplaceText] = useState('');
  const [matchWholeWord, setMatchWholeWord] = useState(true);
  const [caseSensitive, setCaseSensitive] = useState(false);
  const [preserveCase, setPreserveCase] = useState(true);
  const [isRegex, setIsRegex] = useState(false);
  const [scopeCategory, setScopeCategory] = useState('');
  const [enabled, setEnabled] = useState(true);
  const [notes, setNotes] = useState('');
  const [search, setSearch] = useState('');
  const [applyingAll, setApplyingAll] = useState(false);
  const [sandboxCategory, setSandboxCategory] = useState('goals');
  const [sandboxText, setSandboxText] = useState(
    'Ya que andás por acá, llevate lo que puedas. Conseguí 2700 de botín.\nEl coste de esta poción es 125.'
  );

  // When arriving from clicking a highlighted dictionary word in EditorWorkspace
  useEffect(() => {
    if (initialEditRule) {
      loadIntoForm(initialEditRule);
    } else if (initialFindText) {
      setEditingId(null);
      setFindText(initialFindText);
      setReplaceText('');
      setMatchWholeWord(true);
      setCaseSensitive(false);
      setPreserveCase(true);
      setIsRegex(false);
      setScopeCategory('');
      setEnabled(true);
      setNotes('Agregado desde selección en Mesa de Edición');
    }
  }, [initialEditRule, initialFindText]);

  const loadIntoForm = (r: ReplacementRule) => {
    setEditingId(r.id);
    setFindText(r.find_text);
    setReplaceText(r.replace_text);
    setMatchWholeWord(Boolean(r.match_whole_word));
    setCaseSensitive(Boolean(r.case_sensitive));
    setPreserveCase(Boolean(r.preserve_case));
    setIsRegex(Boolean(r.is_regex));
    setScopeCategory(r.scope_category || '');
    setEnabled(Boolean(r.enabled));
    setNotes(r.notes || '');
  };

  const resetForm = () => {
    setEditingId(null);
    setFindText('');
    setReplaceText('');
    setMatchWholeWord(true);
    setCaseSensitive(false);
    setPreserveCase(true);
    setIsRegex(false);
    setScopeCategory('');
    setEnabled(true);
    setNotes('');
  };

  const handleSaveRule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!findText.trim()) return;
    try {
      const res = await api.upsertReplacement({
        id: editingId ?? undefined,
        find_text: findText.trim(),
        replace_text: replaceText,
        match_whole_word: matchWholeWord,
        case_sensitive: caseSensitive,
        preserve_case: preserveCase,
        is_regex: isRegex,
        scope_category: scopeCategory,
        enabled,
        notes,
      });
      onRulesChanged(res.rules);
      notify(
        `Regla "${findText.trim()}" → "${replaceText}" guardada. Se aplica al mostrar, guardar y exportar.`,
        'success'
      );
      resetForm();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  };

  const handleToggleEnabled = async (r: ReplacementRule) => {
    try {
      const res = await api.upsertReplacement({
        id: r.id,
        find_text: r.find_text,
        replace_text: r.replace_text,
        match_whole_word: Boolean(r.match_whole_word),
        case_sensitive: Boolean(r.case_sensitive),
        preserve_case: Boolean(r.preserve_case),
        is_regex: Boolean(r.is_regex),
        scope_category: r.scope_category || '',
        enabled: !r.enabled,
        notes: r.notes,
      });
      onRulesChanged(res.rules);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  };

  const handleDelete = async (id: number) => {
    try {
      const res = await api.deleteReplacement(id);
      onRulesChanged(res.rules);
      if (editingId === id) resetForm();
      notify('Regla eliminada del diccionario de reemplazos.', 'info');
    } catch (err: any) {
      notify(err.message, 'error');
    }
  };

  const handleApplyAllNow = async () => {
    if (!projectId) return;
    setApplyingAll(true);
    try {
      const res = await api.applyReplacementsToProject(projectId);
      onProjectMutated();
      notify(
        `Tuning aplicado a toda la misión: ${res.updated_segments} textos y ${res.updated_media} audios actualizados.`,
        'success'
      );
    } catch (err: any) {
      notify(err.message, 'error');
    } finally {
      setApplyingAll(false);
    }
  };

  const filteredRules = rules.filter((r) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return (
      r.find_text.toLowerCase().includes(q) ||
      r.replace_text.toLowerCase().includes(q) ||
      (r.notes || '').toLowerCase().includes(q)
    );
  });

  const sandboxOutput = applyReplacementRulesClient(sandboxText, rules, sandboxCategory);

  return (
    <div className="grid grid-cols-12 h-[calc(100vh-64px)]">
      {/* LEFT: Rules List + Bulk Apply */}
      <div className="col-span-7 border-r border-slate-800 bg-[#0e111a] overflow-y-auto p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-teal-300 flex items-center gap-2">
              <Replace className="w-4 h-4" /> Diccionario de Reemplazo Final (Tuning)
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Todas las reglas activas se aplican automáticamente al <strong>mostrar</strong>,{' '}
              <strong>guardar</strong>, <strong>traducir</strong> y <strong>exportar al juego</strong>. Además, en la
              Mesa de Edición estas palabras se destacan y podés hacer clic en ellas para editarlas acá.
            </p>
          </div>

          {projectId && (
            <button
              onClick={handleApplyAllNow}
              disabled={applyingAll}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-bold bg-teal-500 hover:bg-teal-400 text-slate-950 cursor-pointer disabled:opacity-50 shrink-0"
            >
              <Zap className="w-3.5 h-3.5" />
              {applyingAll ? 'Aplicando...' : 'Aplicar ahora a toda la misión'}
            </button>
          )}
        </div>

        <div className="relative">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filtrar reglas de reemplazo..."
            className="w-full bg-[#0b0d13] border border-slate-800 rounded-md pl-8 pr-3 py-1.5 text-xs text-slate-100 outline-none"
          />
        </div>

        <div className="space-y-2">
          {filteredRules.length === 0 ? (
            <div className="text-xs text-slate-500 text-center py-8">
              No hay reglas que coincidan con la búsqueda.
            </div>
          ) : (
            filteredRules.map((r) => {
              const isSelected = editingId === r.id;
              return (
                <div
                  key={r.id}
                  onClick={() => loadIntoForm(r)}
                  className={`rounded-lg p-3 border flex items-start justify-between gap-3 cursor-pointer transition ${
                    isSelected
                      ? 'bg-teal-950/30 border-teal-400/60'
                      : r.enabled
                      ? 'bg-[#121622] hover:bg-[#171d2c] border-slate-800'
                      : 'bg-[#10131c] border-slate-800/60 opacity-60'
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      {r.is_regex ? (
                        <span className="text-[10px] font-bold uppercase px-1.5 py-0.5 rounded bg-purple-500/20 text-purple-300 border border-purple-500/40">
                          Regla Especial
                        </span>
                      ) : null}
                      {r.scope_category && (
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                          Solo: {r.scope_category}
                        </span>
                      )}
                      <span className="text-xs font-mono font-semibold text-rose-300 bg-rose-500/10 px-2 py-0.5 rounded border border-rose-500/20 max-w-[260px] truncate">
                        {r.find_text}
                      </span>
                      <span className="text-slate-500 text-xs">→</span>
                      <span className="text-xs font-mono font-semibold text-teal-200 bg-teal-500/15 px-2 py-0.5 rounded border border-teal-500/30">
                        {r.replace_text || '(borrar)'}
                      </span>
                    </div>
                    {r.notes && <p className="text-[11px] text-slate-400 mt-1.5">{r.notes}</p>}
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        handleToggleEnabled(r);
                      }}
                      className={`px-2 py-1 rounded text-[11px] font-semibold cursor-pointer ${
                        r.enabled
                          ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30'
                          : 'bg-slate-800 text-slate-400'
                      }`}
                    >
                      {r.enabled ? 'Activa' : 'Pausada'}
                    </button>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        handleDelete(r.id);
                      }}
                      className="text-slate-500 hover:text-rose-400 p-1 cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>

      {/* RIGHT: Create / Edit Form + Live Sandbox Tester */}
      <div className="col-span-5 bg-[#0b0d13] overflow-y-auto p-5 space-y-5">
        <form
          onSubmit={handleSaveRule}
          className="bg-[#121622] border border-slate-800 rounded-xl p-4 space-y-3"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold uppercase tracking-wider text-teal-300">
              {editingId ? `Editando regla #${editingId}` : 'Nueva regla de reemplazo'}
            </h3>
            {editingId && (
              <button
                type="button"
                onClick={resetForm}
                className="text-xs text-slate-400 hover:text-slate-200 cursor-pointer"
              >
                + Crear nueva
              </button>
            )}
          </div>

          <div className="space-y-2.5 text-xs">
            <div>
              <label className="block text-slate-300 font-medium mb-1">Palabra o frase a reemplazar</label>
              <input
                value={findText}
                onChange={(e) => setFindText(e.target.value)}
                placeholder="Ej: coste, comprobar, porra, martillo..."
                className="w-full bg-[#090b10] border border-slate-700 focus:border-teal-400 rounded px-3 py-2 text-slate-100 outline-none"
              />
            </div>

            <div>
              <label className="block text-slate-300 font-medium mb-1">Reemplazar por (tuning final)</label>
              <input
                value={replaceText}
                onChange={(e) => setReplaceText(e.target.value)}
                placeholder="Ej: costo, revisar, cachiporra..."
                className="w-full bg-[#090b10] border border-slate-700 focus:border-teal-400 rounded px-3 py-2 text-teal-200 outline-none"
              />
            </div>

            <div className="grid grid-cols-2 gap-2 pt-1">
              <div>
                <label className="block text-slate-400 mb-1">Alcance (categoría)</label>
                <select
                  value={scopeCategory}
                  onChange={(e) => setScopeCategory(e.target.value)}
                  className="w-full bg-[#090b10] border border-slate-700 rounded px-2.5 py-1.5 text-slate-200 outline-none"
                >
                  <option value="">Toda la misión</option>
                  <option value="goals">Solo Objetivos (goals)</option>
                  <option value="books">Solo Libros y Notas</option>
                  <option value="objects">Solo Objetos / Inv.</option>
                  <option value="subtitles">Solo Subtítulos</option>
                </select>
              </div>
              <div className="flex items-end pb-1.5">
                <label className="inline-flex items-center gap-1.5 text-purple-300 font-medium cursor-pointer">
                  <input
                    type="checkbox"
                    checked={isRegex}
                    onChange={(e) => setIsRegex(e.target.checked)}
                    className="accent-purple-400"
                  />
                  Regla Especial (Patrón con $1)
                </label>
              </div>
            </div>

            {isRegex && (
              <p className="text-[11px] text-purple-300/80 bg-purple-950/30 border border-purple-500/30 rounded px-2.5 py-1.5">
                Modo Patrón (Regex): usá <code className="font-mono">(\d[\d.,]*)</code> para capturar números y{' '}
                <code className="font-mono">$1</code> en el reemplazo (ej. <code>Lucrá $1</code>).
              </p>
            )}

            <div className="flex flex-wrap gap-4 pt-1">
              <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={matchWholeWord}
                  onChange={(e) => setMatchWholeWord(e.target.checked)}
                  className="accent-teal-400"
                />
                Palabra completa
              </label>
              <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={preserveCase}
                  onChange={(e) => setPreserveCase(e.target.checked)}
                  className="accent-teal-400"
                />
                Conservar mayúscula inicial
              </label>
              <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={caseSensitive}
                  onChange={(e) => setCaseSensitive(e.target.checked)}
                  className="accent-teal-400"
                />
                Sensible a mayúsculas
              </label>
              <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={enabled}
                  onChange={(e) => setEnabled(e.target.checked)}
                  className="accent-emerald-400"
                />
                Regla activa
              </label>
            </div>

            <div>
              <label className="block text-slate-300 font-medium mb-1">Nota (opcional)</label>
              <input
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Motivo del ajuste..."
                className="w-full bg-[#090b10] border border-slate-700 rounded px-3 py-1.5 text-slate-300 outline-none"
              />
            </div>
          </div>

          <button
            type="submit"
            className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-md bg-teal-500 hover:bg-teal-400 text-slate-950 font-bold text-xs cursor-pointer"
          >
            {editingId ? <Check className="w-4 h-4" /> : <Plus className="w-4 h-4" />}
            {editingId ? 'Guardar cambios en la regla' : 'Agregar al Diccionario de Reemplazos'}
          </button>
        </form>

        {/* Live Tuning Sandbox */}
        <div className="bg-[#121622] border border-slate-800 rounded-xl p-4 space-y-2.5">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400">
              Probador en vivo del diccionario
            </h4>
            <select
              value={sandboxCategory}
              onChange={(e) => setSandboxCategory(e.target.value)}
              className="bg-[#090b10] border border-slate-700 rounded px-2 py-1 text-[11px] text-slate-300"
            >
              <option value="goals">Simular: Objetivos (goals)</option>
              <option value="books">Simular: Libros</option>
              <option value="objects">Simular: Objetos</option>
            </select>
          </div>
          <textarea
            value={sandboxText}
            onChange={(e) => setSandboxText(e.target.value)}
            rows={3}
            className="w-full bg-[#090b10] border border-slate-800 rounded p-2.5 text-xs text-slate-300 outline-none"
          />
          <div className="bg-[#090b10] border border-teal-500/30 rounded p-3 text-xs text-teal-200 whitespace-pre-wrap">
            {sandboxOutput}
          </div>
        </div>
      </div>
    </div>
  );
};
