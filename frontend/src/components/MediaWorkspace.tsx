import React, { useEffect, useRef, useState } from 'react';
import { Film, Flag, Mic, Play, Plus, Save, Sparkles, Trash2, Volume2 } from 'lucide-react';
import { api } from '../api';
import type { MediaAsset, MediaCue } from '../types';

interface Props {
  projectId: number;
  hasApiKey: boolean;
  onOpenSettings: () => void;
  notify: (msg: string, kind?: 'success' | 'info' | 'error') => void;
}

export const MediaWorkspace: React.FC<Props> = ({
  projectId,
  hasApiKey,
  onOpenSettings,
  notify,
}) => {
  const [mediaList, setMediaList] = useState<MediaAsset[]>([]);
  const [barkCount, setBarkCount] = useState(0);
  const [includeBarks, setIncludeBarks] = useState(false);
  const [selected, setSelected] = useState<MediaAsset | null>(null);
  const [cues, setCues] = useState<MediaCue[]>([]);
  const [speaker, setSpeaker] = useState('');
  const [transcribing, setTranscribing] = useState(false);

  const videoRef = useRef<HTMLVideoElement>(null);
  const audioRef = useRef<HTMLAudioElement>(null);

  const loadMedia = async () => {
    try {
      const res = await api.listMedia(projectId, includeBarks);
      setMediaList(res.media);
      setBarkCount(res.bark_bank_count);
      if (res.media.length > 0 && !selected) {
        selectAsset(res.media[0]);
      } else if (selected) {
        const fresh = res.media.find((m) => m.id === selected.id);
        if (fresh) selectAsset(fresh);
      }
    } catch (err: any) {
      notify(err.message, 'error');
    }
  };

  useEffect(() => {
    setSelected(null);
    loadMedia();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, includeBarks]);

  const selectAsset = (m: MediaAsset) => {
    setSelected(m);
    setCues(m.cues || []);
    setSpeaker(m.speaker_hint || '');
  };

  const handleTranscribeWithGemini = async () => {
    if (!selected) return;
    if (!hasApiKey) {
      onOpenSettings();
      return;
    }
    setTranscribing(true);
    try {
      const res = await api.transcribeMedia(projectId, selected.id);
      selectAsset(res.media);
      setMediaList((prev) => prev.map((m) => (m.id === res.media.id ? res.media : m)));
      notify(
        `Audio transcripto y traducido (${res.media.cues.length} subtítulos generados para NewDark .SUB).`,
        'success'
      );
    } catch (err: any) {
      notify(err.message || 'Error al transcribir audio con Gemini', 'error');
    } finally {
      setTranscribing(false);
    }
  };

  const handleSaveCues = async () => {
    if (!selected) return;
    const hasReview = cues.some((c) => c.needs_review);
    try {
      await api.saveMediaCues(projectId, selected.id, {
        speaker_hint: speaker,
        cues,
        status: hasReview ? 'needs_review' : 'approved',
      });
      notify('Subtítulos guardados. Se compilarán en subtitles/spanish/fm_generated_es.sub al exportar.', 'success');
      loadMedia();
    } catch (err: any) {
      notify(err.message, 'error');
    }
  };

  const seekToMs = (ms: number) => {
    const sec = Math.max(0, ms / 1000);
    if (selected?.asset_kind === 'movie' && videoRef.current) {
      videoRef.current.currentTime = sec;
      videoRef.current.play();
    } else if (audioRef.current) {
      audioRef.current.currentTime = sec;
      audioRef.current.play();
    }
  };

  const updateCue = (idx: number, patch: Partial<MediaCue>) => {
    setCues((prev) => prev.map((c, i) => (i === idx ? { ...c, ...patch } : c)));
  };

  const addCue = () => {
    const lastEnd = cues.length > 0 ? cues[cues.length - 1].time_ms + cues[cues.length - 1].length_ms : 0;
    setCues([
      ...cues,
      { time_ms: lastEnd, length_ms: 3000, text_en: '', text_es: '', needs_review: false, note: '' },
    ]);
  };

  return (
    <div className="grid grid-cols-12 h-[calc(100vh-64px)]">
      {/* Left list of movies & custom voices */}
      <div className="col-span-4 border-r border-slate-800 bg-[#0e111a] overflow-y-auto flex flex-col">
        <div className="p-3.5 border-b border-slate-800 flex items-center justify-between gap-2">
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-amber-300">
              Cinemáticas y Voces de la Misión
            </h3>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Genera subtítulos <code className="font-mono">SUB1 (.sub)</code> nativos para NewDark
            </p>
          </div>
          {barkCount > 0 && (
            <label className="text-[11px] text-slate-300 flex items-center gap-1.5 bg-slate-800/70 px-2 py-1 rounded cursor-pointer">
              <input
                type="checkbox"
                checked={includeBarks}
                onChange={(e) => setIncludeBarks(e.target.checked)}
                className="accent-amber-500"
              />
              +Barks ({barkCount})
            </label>
          )}
        </div>

        <div className="divide-y divide-slate-800/60 flex-1">
          {mediaList.map((m) => (
            <button
              key={m.id}
              onClick={() => selectAsset(m)}
              className={`w-full text-left px-3.5 py-3 flex items-start justify-between gap-2 cursor-pointer ${
                selected?.id === m.id ? 'bg-amber-500/12 border-l-2 border-l-amber-400' : 'hover:bg-slate-800/40'
              }`}
            >
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  {m.asset_kind === 'movie' ? (
                    <Film className="w-3.5 h-3.5 text-purple-400 shrink-0" />
                  ) : (
                    <Volume2 className="w-3.5 h-3.5 text-sky-400 shrink-0" />
                  )}
                  <span className="text-xs font-mono text-slate-200 truncate">{m.rel_path}</span>
                </div>
                <p className="text-[11px] text-slate-400 mt-0.5">
                  ID NewDark: <code className="text-amber-300/80">{m.sound_id}</code> • {m.speaker_hint}
                </p>
              </div>
              <span
                className={`text-[10px] px-2 py-0.5 rounded shrink-0 ${
                  m.transcribed
                    ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                    : 'bg-slate-800 text-slate-400'
                }`}
              >
                {m.transcribed ? `${m.cues.length} subs` : 'Sin subtitular'}
              </span>
            </button>
          ))}
        </div>
      </div>

      {/* Right player + Gemini Multimodal Subtitle Editor */}
      <div className="col-span-8 bg-[#0b0d13] overflow-y-auto p-5">
        {!selected ? (
          <div className="text-sm text-slate-500 text-center mt-20">
            Seleccioná un video de briefing o diálogo de voz a la izquierda.
          </div>
        ) : (
          <div className="max-w-4xl mx-auto space-y-4">
            <div className="bg-[#131824] border border-slate-800 rounded-lg p-4 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-slate-100 font-mono">{selected.rel_path}</h3>
                <div className="flex items-center gap-2 mt-1.5">
                  <span className="text-xs text-slate-400">Hablante (Descr):</span>
                  <input
                    value={speaker}
                    onChange={(e) => setSpeaker(e.target.value)}
                    className="bg-[#0b0d13] border border-slate-700 rounded px-2.5 py-1 text-xs text-slate-200"
                  />
                </div>
              </div>

              <div className="flex items-center gap-2">
                <button
                  onClick={handleTranscribeWithGemini}
                  disabled={transcribing}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-semibold bg-gradient-to-r from-amber-500 to-amber-600 text-slate-950 cursor-pointer disabled:opacity-50"
                >
                  <Sparkles className="w-4 h-4" />
                  {transcribing
                    ? 'Escuchando y traduciendo con Gemini...'
                    : 'Transcribir y Traducir Audio con Gemini'}
                </button>
                <button
                  onClick={handleSaveCues}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-semibold bg-emerald-500 text-slate-950 cursor-pointer"
                >
                  <Save className="w-4 h-4" />
                  Guardar Subtítulos
                </button>
              </div>
            </div>

            {/* Inline Video or Audio Player */}
            <div className="bg-[#121622] border border-slate-800 rounded-lg p-4">
              {selected.asset_kind === 'movie' ? (
                <video
                  key={selected.id}
                  ref={videoRef}
                  controls
                  src={`/api/projects/${projectId}/media/${selected.id}/stream`}
                  className="w-full max-h-[300px] rounded bg-black"
                />
              ) : (
                <audio
                  key={selected.id}
                  ref={audioRef}
                  controls
                  src={`/api/projects/${projectId}/media/${selected.id}/stream`}
                  className="w-full"
                />
              )}
            </div>

            {/* Cues Timeline Table */}
            <div className="bg-[#121622] border border-slate-800 rounded-lg p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                  Líneas de Subtítulo ({cues.length})
                </h4>
                <button
                  onClick={addCue}
                  className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-amber-300 cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" /> Agregar línea manual
                </button>
              </div>

              {cues.length === 0 ? (
                <div className="text-xs text-slate-400 py-8 text-center">
                  Hacé clic en <strong>"Transcribir y Traducir Audio con Gemini"</strong> para escuchar el archivo,
                  detectar tiempos en milisegundos y traducir al español argentino automáticamente, o agregá líneas a mano.
                </div>
              ) : (
                <div className="space-y-3">
                  {cues.map((c, idx) => (
                    <div
                      key={idx}
                      className={`p-3 rounded-md border space-y-2 ${
                        c.needs_review
                          ? 'bg-amber-950/15 border-amber-500/40'
                          : 'bg-[#0b0e16] border-slate-800'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <button
                            onClick={() => seekToMs(c.time_ms)}
                            title="Escuchar desde este instante"
                            className="inline-flex items-center gap-1 px-2 py-1 rounded bg-sky-500/20 text-sky-300 text-xs cursor-pointer"
                          >
                            <Play className="w-3 h-3" /> {(c.time_ms / 1000).toFixed(1)}s
                          </button>
                          <label className="text-[11px] text-slate-400">Inicio (ms):</label>
                          <input
                            type="number"
                            value={c.time_ms}
                            onChange={(e) => updateCue(idx, { time_ms: Number(e.target.value) })}
                            className="w-20 bg-slate-900 border border-slate-700 rounded px-2 py-0.5 text-xs font-mono"
                          />
                          <label className="text-[11px] text-slate-400">Duración (ms):</label>
                          <input
                            type="number"
                            value={c.length_ms}
                            onChange={(e) => updateCue(idx, { length_ms: Number(e.target.value) })}
                            className="w-20 bg-slate-900 border border-slate-700 rounded px-2 py-0.5 text-xs font-mono"
                          />
                        </div>

                        <div className="flex items-center gap-2">
                          <button
                            onClick={() => updateCue(idx, { needs_review: !c.needs_review })}
                            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] cursor-pointer ${
                              c.needs_review
                                ? 'bg-amber-500 text-slate-950 font-semibold'
                                : 'bg-slate-800 text-slate-400'
                            }`}
                          >
                            <Flag className="w-3 h-3" /> A VER
                          </button>
                          <button
                            onClick={() => setCues(cues.filter((_, i) => i !== idx))}
                            className="text-slate-500 hover:text-rose-400 cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                        <textarea
                          value={c.text_en}
                          onChange={(e) => updateCue(idx, { text_en: e.target.value })}
                          rows={2}
                          placeholder="Transcripción inglés..."
                          className="bg-slate-900/80 border border-slate-800 rounded p-2 text-xs text-slate-300"
                        />
                        <textarea
                          value={c.text_es}
                          onChange={(e) => updateCue(idx, { text_es: e.target.value })}
                          rows={2}
                          placeholder="Subtítulo en español argentino..."
                          className="bg-slate-900 border border-slate-700 focus:border-amber-500 rounded p-2 text-xs text-emerald-200 outline-none"
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
