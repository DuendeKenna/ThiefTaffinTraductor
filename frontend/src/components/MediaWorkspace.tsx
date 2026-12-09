import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  Film,
  Flag,
  Pause,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  RotateCw,
  Save,
  Search,
  Sparkles,
  Trash2,
  Volume2,
} from 'lucide-react';
import { api } from '../api';
import type { MediaAsset, MediaCue } from '../types';

interface Props {
  projectId: number;
  hasApiKey: boolean;
  translationEngine?: 'gemini' | 'nllb' | 'gguf';
  onOpenSettings: () => void;
  notify: (msg: string, kind?: 'success' | 'info' | 'error') => void;
}

function formatTimecode(ms: number): string {
  const safe = Math.max(0, ms);
  const totalSec = Math.floor(safe / 1000);
  const min = Math.floor(totalSec / 60);
  const sec = totalSec % 60;
  const tenths = Math.floor((safe % 1000) / 100);
  return `${String(min).padStart(2, '0')}:${String(sec).padStart(2, '0')}.${tenths}`;
}

export const MediaWorkspace: React.FC<Props> = ({
  projectId,
  hasApiKey,
  translationEngine = 'gemini',
  onOpenSettings,
  notify,
}) => {
  const engineLabel =
    translationEngine === 'nllb'
      ? 'NLLB-200 Local'
      : translationEngine === 'gguf'
      ? 'LLM Local (GGUF)'
      : 'Gemini';

  const [mediaList, setMediaList] = useState<MediaAsset[]>([]);
  const [barkCount, setBarkCount] = useState(0);
  const [includeBarks, setIncludeBarks] = useState(false);
  const [kindFilter, setKindFilter] = useState<'all' | 'movie' | 'audio'>('all');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(false);

  const [selected, setSelected] = useState<MediaAsset | null>(null);
  const [cues, setCues] = useState<MediaCue[]>([]);
  const [speaker, setSpeaker] = useState('');
  const [transcribing, setTranscribing] = useState(false);
  const [translatingCues, setTranslatingCues] = useState(false);
  const [currentMs, setCurrentMs] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [playbackRate, setPlaybackRate] = useState(1);
  const [streamError, setStreamError] = useState('');
  const [cacheStats, setCacheStats] = useState<{ file_count: number; total_bytes: number; cache_dir: string } | null>(
    null
  );

  const videoRef = useRef<HTMLVideoElement>(null);
  const audioRef = useRef<HTMLAudioElement>(null);

  const refreshCacheStats = () => {
    api.getMediaCacheStats().then(setCacheStats).catch(() => {});
  };

  const loadMedia = async (preserveSelectedId?: number) => {
    setLoading(true);
    try {
      const res = await api.listMedia(projectId, includeBarks);
      setMediaList(res.media);
      setBarkCount(res.bark_bank_count);
      const targetId = preserveSelectedId ?? selected?.id;
      if (targetId) {
        const fresh = res.media.find((m) => m.id === targetId);
        if (fresh) {
          selectAsset(fresh);
          return;
        }
      }
      if (res.media.length > 0) {
        selectAsset(res.media[0]);
      } else {
        setSelected(null);
      }
    } catch (err: any) {
      notify(err.message, 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setSelected(null);
    loadMedia();
    refreshCacheStats();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, includeBarks]);

  const selectAsset = (m: MediaAsset) => {
    setSelected(m);
    setCues(m.cues || []);
    setSpeaker(m.speaker_hint || '');
    setCurrentMs(0);
    setIsPlaying(false);
    setStreamError('');
    setTimeout(refreshCacheStats, 1200);
  };

  const handleClearCache = async () => {
    try {
      const res = await api.clearMediaCache();
      refreshCacheStats();
      const mb = (res.freed_bytes / (1024 * 1024)).toFixed(1);
      notify(
        `Caché de videos vaciada (${res.deleted_files} archivos / ${mb} MB liberados). Los .avi originales están intactos.`,
        'success'
      );
    } catch (err: any) {
      notify(err.message, 'error');
    }
  };

  const activePlayer = (): HTMLMediaElement | null =>
    selected?.asset_kind === 'movie' ? videoRef.current : audioRef.current;

  const handleRescan = async () => {
    try {
      await api.rescanMedia(projectId);
      await loadMedia(selected?.id);
      notify('Carpeta Movies/ y snd/ re-escaneada.', 'success');
    } catch (err: any) {
      notify(err.message, 'error');
    }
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

  const handleTranslateCues = async () => {
    if (!selected) return;
    if (translationEngine === 'gemini' && !hasApiKey) {
      onOpenSettings();
      return;
    }
    if (cues.length === 0) {
      notify('Todavía no hay líneas de subtítulo para traducir.', 'info');
      return;
    }
    setTranslatingCues(true);
    try {
      const res = await api.translateMediaCues(projectId, selected.id, cues);
      setCues(res.cues);
      setMediaList((prev) =>
        prev.map((m) => (m.id === selected.id ? { ...m, cues: res.cues, transcribed: 1 } : m))
      );
      notify(`Subtítulos traducidos con ${res.model_used || engineLabel}.`, 'success');
    } catch (err: any) {
      notify(err.message || `Error al traducir subtítulos con ${engineLabel}`, 'error');
    } finally {
      setTranslatingCues(false);
    }
  };

  const handleSaveCues = async () => {
    if (!selected) return;
    const sorted = [...cues].sort((a, b) => a.time_ms - b.time_ms);
    setCues(sorted);
    const hasReview = sorted.some((c) => c.needs_review);
    try {
      await api.saveMediaCues(projectId, selected.id, {
        speaker_hint: speaker,
        cues: sorted,
        status: hasReview ? 'needs_review' : 'approved',
      });
      notify('Subtítulos guardados en la base del proyecto.', 'success');
      await loadMedia(selected.id);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  };

  const seekToMs = (ms: number, autoPlay = true) => {
    const player = activePlayer();
    if (!player) return;
    const targetSec = Math.max(0, ms / 1000);
    player.currentTime = targetSec;
    setCurrentMs(Math.round(targetSec * 1000));
    if (autoPlay) {
      player.play().catch(() => {});
    }
  };

  const togglePlay = () => {
    const player = activePlayer();
    if (!player) return;
    if (player.paused) {
      player.play().catch(() => {});
    } else {
      player.pause();
    }
  };

  const skipDeltaMs = (deltaMs: number) => {
    const player = activePlayer();
    if (!player) return;
    const nextMs = Math.max(0, Math.round(player.currentTime * 1000) + deltaMs);
    seekToMs(nextMs, !player.paused);
  };

  const changeRate = (rate: number) => {
    setPlaybackRate(rate);
    const player = activePlayer();
    if (player) player.playbackRate = rate;
  };

  const updateCue = (idx: number, patch: Partial<MediaCue>) => {
    setCues((prev) => prev.map((c, i) => (i === idx ? { ...c, ...patch } : c)));
  };

  const addCueAtNow = () => {
    const startMs = currentMs > 0
      ? currentMs
      : cues.length > 0
      ? cues[cues.length - 1].time_ms + cues[cues.length - 1].length_ms
      : 0;
    const next = [
      ...cues,
      { time_ms: startMs, length_ms: 3000, text_en: '', text_es: '', needs_review: false, note: '' },
    ].sort((a, b) => a.time_ms - b.time_ms);
    setCues(next);
  };

  const filteredMedia = useMemo(() => {
    return mediaList.filter((m) => {
      if (kindFilter === 'movie' && m.asset_kind !== 'movie') return false;
      if (kindFilter === 'audio' && m.asset_kind === 'movie') return false;
      if (search.trim()) {
        const q = search.toLowerCase();
        return (
          m.rel_path.toLowerCase().includes(q) ||
          m.sound_id.toLowerCase().includes(q) ||
          m.speaker_hint.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [mediaList, kindFilter, search]);

  const activeCueIndex = useMemo(
    () => cues.findIndex((c) => currentMs >= c.time_ms && currentMs <= c.time_ms + c.length_ms),
    [cues, currentMs]
  );

  const activeCue = activeCueIndex >= 0 ? cues[activeCueIndex] : null;

  return (
    <div className="grid grid-cols-12 h-[calc(100vh-64px)] overflow-hidden">
      {/* COLUMN 1: Media List */}
      <div className="col-span-3 border-r border-slate-800 bg-[#0e111a] flex flex-col overflow-hidden">
        <div className="p-3 border-b border-slate-800 space-y-2.5 shrink-0">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="text-xs font-bold uppercase tracking-wider text-amber-300">
                Cinemáticas &amp; Voces
              </h3>
              <p className="text-[11px] text-slate-400">
                {mediaList.length} archivos • <code className="font-mono">SUB1 (.sub)</code>
              </p>
            </div>
            <button
              onClick={handleRescan}
              title="Re-escanear carpetas Movies/ y snd/"
              className="p-1.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
          </div>

          <div className="flex items-center gap-1 bg-[#0b0d13] p-1 rounded border border-slate-800 text-[11px]">
            {(['all', 'movie', 'audio'] as const).map((k) => (
              <button
                key={k}
                onClick={() => setKindFilter(k)}
                className={`flex-1 py-1 rounded font-medium cursor-pointer ${
                  kindFilter === k ? 'bg-amber-500/20 text-amber-300' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {k === 'all' ? 'Todos' : k === 'movie' ? 'Videos' : 'Voces'}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-2">
            <div className="relative flex-1">
              <Search className="w-3 h-3 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Buscar video o audio..."
                className="w-full bg-[#0b0d13] border border-slate-800 rounded pl-7 pr-2 py-1 text-xs text-slate-200 outline-none"
              />
            </div>
            {barkCount > 0 && (
              <label className="text-[10px] text-slate-300 flex items-center gap-1 bg-slate-800/70 px-2 py-1 rounded cursor-pointer shrink-0">
                <input
                  type="checkbox"
                  checked={includeBarks}
                  onChange={(e) => setIncludeBarks(e.target.checked)}
                  className="accent-amber-500"
                />
                +Barks
              </label>
            )}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto divide-y divide-slate-800/60">
          {filteredMedia.length === 0 ? (
            <div className="text-xs text-slate-500 text-center p-6">
              No se encontraron archivos multimedia en este proyecto.
            </div>
          ) : (
            filteredMedia.map((m) => (
              <button
                key={m.id}
                onClick={() => selectAsset(m)}
                className={`w-full text-left px-3 py-2.5 flex items-center justify-between gap-2 cursor-pointer ${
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
                  <p className="text-[10px] text-slate-500 truncate mt-0.5">
                    {m.sound_id} • {m.speaker_hint}
                  </p>
                </div>
                <span
                  className={`text-[10px] px-1.5 py-0.5 rounded shrink-0 ${
                    m.cues.length > 0
                      ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                      : 'bg-slate-800 text-slate-400'
                  }`}
                >
                  {m.cues.length > 0 ? `${m.cues.length} subs` : '0 subs'}
                </span>
              </button>
            ))
          )}
        </div>

        {/* Footer: Temporary MP4 Cache Cleaner */}
        <div className="px-3 py-2 border-t border-slate-800 bg-[#0b0d13] flex items-center justify-between gap-2 text-[11px] shrink-0">
          <div className="min-w-0">
            <span className="text-slate-400">Caché MP4: </span>
            <strong className="text-slate-200 font-mono">
              {cacheStats ? `${(cacheStats.total_bytes / (1024 * 1024)).toFixed(1)} MB` : '0.0 MB'}
            </strong>
            <span className="text-slate-500 ml-1">({cacheStats?.file_count ?? 0})</span>
          </div>
          <button
            onClick={handleClearCache}
            disabled={!cacheStats || cacheStats.file_count === 0}
            title="Elimina los .mp4 temporales de data/media_cache (no toca los .avi originales)"
            className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-800 hover:bg-rose-500/20 text-slate-300 hover:text-rose-300 border border-slate-700 cursor-pointer disabled:opacity-40 shrink-0"
          >
            <Trash2 className="w-3 h-3" /> Vaciar caché
          </button>
        </div>
      </div>

      {/* COLUMN 2: Side-by-Side Video/Audio Player + Live Subtitle Preview + Controls */}
      <div className="col-span-4 border-r border-slate-800 bg-[#0b0d13] p-4 flex flex-col gap-3 overflow-y-auto">
        {!selected ? (
          <div className="text-sm text-slate-500 text-center mt-24">
            Seleccioná un video o archivo de voz a la izquierda.
          </div>
        ) : (
          <>
            <div className="bg-[#121622] border border-slate-800 rounded-lg p-3 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-mono font-bold text-amber-300 truncate">{selected.rel_path}</span>
                <span className="text-[10px] font-mono text-slate-400 shrink-0">{selected.sound_id}</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="text-[11px] text-slate-400 shrink-0">Hablante:</span>
                <input
                  value={speaker}
                  onChange={(e) => setSpeaker(e.target.value)}
                  className="flex-1 bg-[#090b10] border border-slate-700 rounded px-2 py-1 text-xs text-slate-200 outline-none"
                />
              </div>
            </div>

            {/* Video / Audio Player with Live Subtitle Overlay */}
            <div className="bg-black border border-slate-800 rounded-lg overflow-hidden relative">
              {selected.asset_kind === 'movie' ? (
                <div className="relative">
                  <video
                    key={selected.id}
                    ref={videoRef}
                    controls
                    src={`/api/projects/${projectId}/media/${selected.id}/stream`}
                    onTimeUpdate={(e) => setCurrentMs(Math.round(e.currentTarget.currentTime * 1000))}
                    onPlay={() => setIsPlaying(true)}
                    onPause={() => setIsPlaying(false)}
                    onLoadedMetadata={(e) => {
                      e.currentTarget.playbackRate = playbackRate;
                    }}
                    onError={() =>
                      setStreamError(
                        'No se pudo reproducir el stream de video. Revisá los Logs para ver el detalle de ffmpeg.'
                      )
                    }
                    className="w-full max-h-[320px] bg-black"
                  />
                  {activeCue && (activeCue.text_es || activeCue.text_en) && (
                    <div className="pointer-events-none absolute left-3 right-3 bottom-11 flex justify-center">
                      <div className="bg-black/80 backdrop-blur-sm border border-amber-500/30 rounded px-3 py-1.5 text-center max-w-full shadow-lg">
                        <p className="text-xs sm:text-sm font-medium text-amber-100 whitespace-pre-wrap">
                          {activeCue.text_es || activeCue.text_en}
                        </p>
                      </div>
                    </div>
                  )}
                </div>
              ) : (
                <div className="p-4 bg-[#121622] space-y-3">
                  <audio
                    key={selected.id}
                    ref={audioRef}
                    controls
                    src={`/api/projects/${projectId}/media/${selected.id}/stream`}
                    onTimeUpdate={(e) => setCurrentMs(Math.round(e.currentTarget.currentTime * 1000))}
                    onPlay={() => setIsPlaying(true)}
                    onPause={() => setIsPlaying(false)}
                    onError={() => setStreamError('No se pudo cargar el audio.')}
                    className="w-full"
                  />
                  <div className="min-h-[48px] rounded bg-black/70 border border-slate-800 px-3 py-2 flex items-center justify-center text-center">
                    <span className="text-xs text-amber-200">
                      {activeCue ? activeCue.text_es || activeCue.text_en : 'Sin subtítulo en este instante...'}
                    </span>
                  </div>
                </div>
              )}

              {streamError && (
                <div className="p-2.5 bg-rose-950/70 border-t border-rose-500/40 text-xs text-rose-200 flex items-center gap-2">
                  <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
                  <span>{streamError}</span>
                </div>
              )}
            </div>

            {/* Transport + Live Insert Controls */}
            <div className="bg-[#121622] border border-slate-800 rounded-lg p-3 space-y-2.5">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() => skipDeltaMs(-2000)}
                    title="Retroceder 2s"
                    className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 cursor-pointer inline-flex items-center gap-1"
                  >
                    <RotateCcw className="w-3 h-3" /> 2s
                  </button>
                  <button
                    onClick={togglePlay}
                    className="px-3 py-1 rounded bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-xs cursor-pointer inline-flex items-center gap-1"
                  >
                    {isPlaying ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                    {isPlaying ? 'Pausar' : 'Play'}
                  </button>
                  <button
                    onClick={() => skipDeltaMs(2000)}
                    title="Adelantar 2s"
                    className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 cursor-pointer inline-flex items-center gap-1"
                  >
                    2s <RotateCw className="w-3 h-3" />
                  </button>
                </div>

                <div className="flex items-center gap-1.5">
                  <span className="text-xs font-mono text-amber-300 bg-[#090b10] border border-slate-700 rounded px-2 py-1">
                    {formatTimecode(currentMs)}
                  </span>
                  <button
                    onClick={() => changeRate(playbackRate === 1 ? 0.75 : 1)}
                    title="Velocidad de reproducción"
                    className={`px-2 py-1 rounded text-[11px] font-mono cursor-pointer border ${
                      playbackRate !== 1
                        ? 'bg-sky-500/20 text-sky-300 border-sky-500/40'
                        : 'bg-slate-800 text-slate-300 border-slate-700'
                    }`}
                  >
                    {playbackRate}x
                  </button>
                </div>
              </div>

              <button
                onClick={addCueAtNow}
                className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-md text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-amber-300 border border-slate-700 cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" /> Insertar subtítulo en {formatTimecode(currentMs)}
              </button>
            </div>

            {/* AI & Save Actions */}
            <div className="grid grid-cols-1 gap-2">
              {cues.length > 0 && (
                <button
                  onClick={handleTranslateCues}
                  disabled={translatingCues || transcribing}
                  title={`Traduce las líneas existentes de subtítulos usando el motor activo en Config (${engineLabel})`}
                  className="w-full inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-semibold bg-gradient-to-r from-amber-500 to-amber-600 hover:from-amber-400 hover:to-amber-500 text-slate-950 cursor-pointer disabled:opacity-50"
                >
                  <Sparkles className="w-4 h-4" />
                  {translatingCues
                    ? `Traduciendo subtítulos con ${engineLabel}...`
                    : `Traducir subtítulos con ${engineLabel}`}
                </button>
              )}
              <button
                onClick={handleTranscribeWithGemini}
                disabled={transcribing || translatingCues}
                title={
                  translationEngine === 'gemini'
                    ? 'Escucha el audio/video y genera transcripción con tiempos y traducción al español.'
                    : `La transcripción de audio crudo requiere Gemini multimodal (los modelos locales como ${engineLabel} solo traducen texto).`
                }
                className={`w-full inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-semibold cursor-pointer disabled:opacity-50 ${
                  cues.length > 0
                    ? 'bg-slate-800 hover:bg-slate-700 text-amber-300 border border-slate-700'
                    : 'bg-gradient-to-r from-amber-500 to-amber-600 hover:from-amber-400 hover:to-amber-500 text-slate-950'
                }`}
              >
                <Sparkles className="w-4 h-4" />
                {transcribing
                  ? 'Transcribiendo y traduciendo...'
                  : translationEngine === 'gemini'
                  ? 'Transcribir y Traducir Audio con Gemini'
                  : 'Transcribir Audio (requiere Gemini multimodal)'}
              </button>
              <button
                onClick={handleSaveCues}
                className="w-full inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-bold bg-emerald-500 hover:bg-emerald-400 text-slate-950 cursor-pointer"
              >
                <Save className="w-4 h-4" /> Guardar Subtítulos ({cues.length})
              </button>
            </div>
          </>
        )}
      </div>

      {/* COLUMN 3: Side-by-Side Subtitle Cues Editor */}
      <div className="col-span-5 bg-[#0e111a] flex flex-col overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between shrink-0">
          <div>
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Editor de Subtítulos ({cues.length})
            </h4>
            <p className="text-[11px] text-slate-400">
              Hacé clic en el tiempo para saltar en el video, o usá <strong>Inicio / Fin = ahora</strong> para sincronizar.
            </p>
          </div>
          {selected && (
            <button
              onClick={addCueAtNow}
              className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-amber-300 cursor-pointer shrink-0"
            >
              <Plus className="w-3.5 h-3.5" /> Nueva línea
            </button>
          )}
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-2.5">
          {!selected ? null : cues.length === 0 ? (
            <div className="text-xs text-slate-400 py-14 text-center max-w-sm mx-auto space-y-2">
              <p>Este archivo todavía no tiene líneas de subtítulo.</p>
              <p className="text-slate-500">
                Podés usar{' '}
                <strong>
                  {translationEngine === 'gemini'
                    ? 'Transcribir y Traducir Audio con Gemini'
                    : 'Transcribir Audio (requiere Gemini multimodal)'}
                </strong>{' '}
                a la izquierda, o darle Play al video e ir tocando <strong>Insertar subtítulo</strong> (y luego traducir
                las líneas con <strong>{engineLabel}</strong>).
              </p>
            </div>
          ) : (
            cues.map((c, idx) => {
              const isActive = idx === activeCueIndex;
              const endMs = c.time_ms + c.length_ms;
              return (
                <div
                  key={idx}
                  className={`p-3 rounded-lg border space-y-2 transition ${
                    isActive
                      ? 'bg-amber-500/12 border-amber-400 shadow-md'
                      : c.needs_review
                      ? 'bg-amber-950/15 border-amber-500/40'
                      : 'bg-[#121622] border-slate-800'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <button
                        onClick={() => seekToMs(c.time_ms)}
                        title="Saltar y reproducir desde este subtítulo"
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-sky-500/20 hover:bg-sky-500/30 text-sky-300 text-xs font-mono cursor-pointer"
                      >
                        <Play className="w-3 h-3" /> {formatTimecode(c.time_ms)} → {formatTimecode(endMs)}
                      </button>
                      <button
                        onClick={() => updateCue(idx, { time_ms: currentMs })}
                        title="Fijar inicio al tiempo actual del video"
                        className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[10px] text-slate-300 cursor-pointer"
                      >
                        Inicio=ahora
                      </button>
                      <button
                        onClick={() =>
                          updateCue(idx, {
                            length_ms: Math.max(400, currentMs - c.time_ms),
                          })
                        }
                        title="Ajustar duración hasta el tiempo actual del video"
                        className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-[10px] text-slate-300 cursor-pointer"
                      >
                        Fin=ahora
                      </button>
                    </div>

                    <div className="flex items-center gap-1.5">
                      <button
                        onClick={() => updateCue(idx, { needs_review: !c.needs_review })}
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] cursor-pointer ${
                          c.needs_review
                            ? 'bg-amber-500 text-slate-950 font-semibold'
                            : 'bg-slate-800 text-slate-400'
                        }`}
                      >
                        <Flag className="w-2.5 h-2.5" /> A VER
                      </button>
                      <button
                        onClick={() => setCues(cues.filter((_, i) => i !== idx))}
                        className="text-slate-500 hover:text-rose-400 p-0.5 cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>

                  {/* Fine ms timing row */}
                  <div className="flex items-center gap-2 text-[11px] text-slate-400">
                    <span>Inicio (ms):</span>
                    <input
                      type="number"
                      step={100}
                      value={c.time_ms}
                      onChange={(e) => updateCue(idx, { time_ms: Math.max(0, Number(e.target.value)) })}
                      className="w-20 bg-[#090b10] border border-slate-700 rounded px-1.5 py-0.5 text-xs font-mono text-slate-200"
                    />
                    <span>Duración (ms):</span>
                    <input
                      type="number"
                      step={100}
                      value={c.length_ms}
                      onChange={(e) => updateCue(idx, { length_ms: Math.max(200, Number(e.target.value)) })}
                      className="w-20 bg-[#090b10] border border-slate-700 rounded px-1.5 py-0.5 text-xs font-mono text-slate-200"
                    />
                  </div>

                  <textarea
                    value={c.text_es}
                    onChange={(e) => updateCue(idx, { text_es: e.target.value })}
                    rows={2}
                    placeholder="Subtítulo en español..."
                    className="w-full bg-[#090b10] border border-slate-700 focus:border-amber-400 rounded p-2 text-xs text-emerald-200 outline-none leading-relaxed"
                  />

                  <input
                    value={c.text_en}
                    onChange={(e) => updateCue(idx, { text_en: e.target.value })}
                    placeholder="Texto en Idioma Original (opcional)..."
                    className="w-full bg-[#090b10]/70 border border-slate-800 rounded px-2 py-1 text-[11px] text-slate-400 outline-none"
                  />
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
};
