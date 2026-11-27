import React, { useEffect, useState } from 'react';
import { BrainCircuit, Save, Sparkles } from 'lucide-react';
import { api } from '../api';
import type { CorrectionItem } from '../types';

interface Props {
  hasApiKey: boolean;
  onOpenSettings: () => void;
  notify: (msg: string, kind?: 'success' | 'info' | 'error') => void;
}

export const StyleMemoryWorkspace: React.FC<Props> = ({ hasApiKey, onOpenSettings, notify }) => {
  const [markdown, setMarkdown] = useState('');
  const [corrections, setCorrections] = useState<CorrectionItem[]>([]);
  const [distilling, setDistilling] = useState(false);
  const [lastSummary, setLastSummary] = useState('');

  const loadData = async () => {
    try {
      const res = await api.getStyleMemory();
      setMarkdown(res.style_guide_markdown);
      setCorrections(res.corrections);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  };

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSaveGuide = async () => {
    try {
      await api.saveStyleGuide(markdown);
      notify('Guía Viva de Estilo Argentino guardada. Se aplicará en todas las próximas traducciones.', 'success');
    } catch (err: any) {
      notify(err.message, 'error');
    }
  };

  const handleDistill = async () => {
    if (!hasApiKey) {
      onOpenSettings();
      return;
    }
    setDistilling(true);
    try {
      const res = await api.distillStyle();
      if (!res.ok) {
        notify(res.message || 'Sin correcciones nuevas para destilar.', 'info');
      } else {
        if (res.style_guide_markdown) setMarkdown(res.style_guide_markdown);
        setLastSummary(res.summary || '');
        notify(
          `¡Aprendizaje destilado! Se sumaron ${res.new_rules?.length || 0} reglas nuevas a la Guía y ${
            res.added_glossary_terms || 0
          } términos al Glosario.`,
          'success'
        );
      }
    } catch (err: any) {
      notify(err.message, 'error');
    } finally {
      setDistilling(false);
    }
  };

  return (
    <div className="grid grid-cols-12 h-[calc(100vh-64px)]">
      {/* LEFT: Editable Living Markdown Style Guide */}
      <div className="col-span-7 border-r border-slate-800 bg-[#0e111a] p-5 flex flex-col gap-3 overflow-y-auto">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-amber-300 flex items-center gap-2">
              <BrainCircuit className="w-4 h-4" /> Guía Viva de Interpretación y Estilo Argentino (ES-AR)
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Documenta cómo adaptamos cada facción, el voseo rioplatense y el lore. Gemini lee este documento en cada
              traducción.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handleDistill}
              disabled={distilling}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-gradient-to-r from-amber-500 to-amber-600 text-slate-950 font-semibold text-xs cursor-pointer disabled:opacity-50"
            >
              <Sparkles className="w-3.5 h-3.5" />
              {distilling ? 'Analizando tus arreglos...' : 'Aprender de mis correcciones (IA)'}
            </button>
            <button
              onClick={handleSaveGuide}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-emerald-500 text-slate-950 font-semibold text-xs cursor-pointer"
            >
              <Save className="w-3.5 h-3.5" /> Guardar Guía
            </button>
          </div>
        </div>

        {lastSummary && (
          <div className="bg-amber-500/10 border border-amber-500/30 rounded-md p-3 text-xs text-amber-200">
            <strong>Síntesis aprendida por Gemini:</strong> {lastSummary}
          </div>
        )}

        <textarea
          value={markdown}
          onChange={(e) => setMarkdown(e.target.value)}
          className="flex-1 min-h-[420px] bg-[#090b10] border border-slate-800 focus:border-amber-500/60 rounded-lg p-4 text-xs font-mono text-slate-200 leading-relaxed outline-none resize-none"
        />
      </div>

      {/* RIGHT: Logged Human Corrections (Few-shot Memory) */}
      <div className="col-span-5 bg-[#0b0d13] p-5 overflow-y-auto space-y-3">
        <div>
          <h3 className="text-sm font-bold text-emerald-300">
            Memoria de Arreglos Manuales ({corrections.length})
          </h3>
          <p className="text-xs text-slate-400 mt-0.5">
            Cada vez que retocás un borrador y aprobás un texto en la Mesa de Edición, el ajuste queda registrado acá
            como ejemplo directo para afinar futuras misiones.
          </p>
        </div>

        {corrections.length === 0 ? (
          <div className="bg-[#121622] border border-slate-800 rounded-lg p-6 text-xs text-slate-400 text-center">
            Todavía no registraste arreglos manuales sobre borradores previos. Editá cualquier traducción en la Mesa de
            Edición y presioná <strong>Aprobar (Ctrl+Enter)</strong> para que el sistema empiece a aprender tu mano.
          </div>
        ) : (
          <div className="space-y-2.5">
            {corrections.map((c) => (
              <div key={c.id} className="bg-[#121622] border border-slate-800 rounded-md p-3 space-y-1.5 text-xs">
                <div className="flex items-center justify-between text-[10px] font-mono text-slate-400">
                  <span>[{c.register}] • {c.category}</span>
                  <span>{c.created_at.slice(0, 10)}</span>
                </div>
                <p className="text-slate-400 line-clamp-2">
                  <strong>EN:</strong> {c.source_en}
                </p>
                <p className="text-rose-300/80 line-through line-clamp-2">
                  <strong>Previo:</strong> {c.ai_draft_es}
                </p>
                <p className="text-emerald-300 line-clamp-3">
                  <strong>Tu ajuste:</strong> {c.human_final_es}
                </p>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
