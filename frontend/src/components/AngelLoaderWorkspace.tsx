import React, { useEffect, useMemo, useState } from 'react';
import {
  CheckCircle2,
  CloudDownload,
  Download,
  GitCommit,
  Languages,
  Loader2,
  RefreshCw,
  Search,
  Sparkles,
} from 'lucide-react';
import { api } from '../api';
import type { AngelLoaderI18nEntry, AngelLoaderI18nState } from '../types';

interface Props {
  hasApiKey: boolean;
  translationEngine?: 'gemini' | 'nllb' | 'gguf';
  onOpenSettings: () => void;
  notify: (msg: string, kind?: 'success' | 'info' | 'error') => void;
}

export const AngelLoaderWorkspace: React.FC<Props> = ({
  hasApiKey,
  translationEngine = 'gemini',
  onOpenSettings,
  notify,
}) => {
  const [state, setState] = useState<AngelLoaderI18nState | null>(null);
  const [entries, setEntries] = useState<AngelLoaderI18nEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [translating, setTranslating] = useState(false);
  const [dirty, setDirty] = useState(false);

  const [statusFilter, setStatusFilter] = useState<'all' | 'pending_changes' | 'ok'>('all');
  const [sectionFilter, setSectionFilter] = useState('');
  const [search, setSearch] = useState('');

  const loadState = async () => {
    setLoading(true);
    try {
      const res = await api.getAngelLoaderI18n();
      setState(res);
      setEntries(res.entries || []);
      setDirty(false);
    } catch (err: any) {
      notify(err.message || 'Error al cargar idiomas de AngelLoader', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadState();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const pendingEntries = useMemo(
    () => entries.filter((e) => e.status === 'missing' || e.status === 'changed'),
    [entries]
  );

  const filteredEntries = useMemo(() => {
    const q = search.trim().toLowerCase();
    return entries.filter((e) => {
      if (statusFilter === 'pending_changes' && e.status === 'ok') return false;
      if (statusFilter === 'ok' && e.status !== 'ok') return false;
      if (sectionFilter && e.section !== sectionFilter) return false;
      if (q) {
        return (
          e.key.toLowerCase().includes(q) ||
          e.section.toLowerCase().includes(q) ||
          e.text_en.toLowerCase().includes(q) ||
          e.text_es.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [entries, statusFilter, sectionFilter, search]);

  const handleEntryChange = (section: string, key: string, newVal: string) => {
    setEntries((prev) =>
      prev.map((e) =>
        e.section === section && e.key === key ? { ...e, text_es: newVal } : e
      )
    );
    setDirty(true);
  };

  const handleDownloadFromRepo = async () => {
    setDownloading(true);
    try {
      const res = await api.downloadAngelLoaderRepo();
      setState(res);
      setEntries(res.entries || []);
      setDirty(false);
      notify(
        res.download_source === 'github'
          ? 'Traducción descargada desde GitHub y aplicada en Data\\Languages\\Spanish.ini.'
          : 'Sin conexión a GitHub — se aplicó la versión incluida dentro de TTT.exe.',
        'success'
      );
    } catch (err: any) {
      notify(err.message || 'No se pudo descargar la traducción del repositorio', 'error');
    } finally {
      setDownloading(false);
    }
  };

  const handleTranslateMissing = async () => {
    if (pendingEntries.length === 0) {
      notify('No hay líneas nuevas ni modificadas pendientes de traducir.', 'info');
      return;
    }
    if (translationEngine === 'gemini' && !hasApiKey) {
      onOpenSettings();
      return;
    }
    setTranslating(true);
    try {
      const res = await api.translateAngelLoaderMissing(pendingEntries);
      const map = new Map<string, string>();
      for (const t of res.translated || []) {
        map.set(`${t.section}::${t.key}`, t.text_es);
      }
      setEntries((prev) =>
        prev.map((e) => {
          const hit = map.get(`${e.section}::${e.key}`);
          return hit !== undefined ? { ...e, text_es: hit, status: 'ok' } : e;
        })
      );
      setDirty(true);
      notify(
        `Traducidas ${res.translated.length} líneas con ${res.model_used || 'IA'}. Revisá y tocá "Guardar en AngelLoader".`,
        'success'
      );
    } catch (err: any) {
      notify(err.message || 'Error al traducir líneas faltantes', 'error');
    } finally {
      setTranslating(false);
    }
  };

  const handleSave = async (target: 'user' | 'repo') => {
    setSaving(true);
    try {
      const res = await api.saveAngelLoaderI18n(entries, target);
      notify(
        target === 'repo'
          ? `Guardado en el repo TTT (${res.saved_path}) y sincronizado en tu AngelLoader.`
          : `Guardado en tu AngelLoader: ${res.saved_path}`,
        'success'
      );
      await loadState();
    } catch (err: any) {
      notify(err.message || 'Error al guardar Spanish.ini', 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleExportIni = async () => {
    try {
      const res = await api.saveAngelLoaderI18n(entries, 'export');
      if (!res.ini_text) return;
      const blob = new Blob([res.ini_text], { type: 'text/plain;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = res.filename || 'Spanish.ini';
      a.click();
      URL.revokeObjectURL(url);
      notify('Archivo Spanish.ini exportado para compartir o subir al repo.', 'success');
    } catch (err: any) {
      notify(err.message || 'Error al exportar Spanish.ini', 'error');
    }
  };

  if (loading && !state) {
    return (
      <div className="p-8 text-center text-xs text-slate-400">
        Analizando archivos de idioma de AngelLoader...
      </div>
    );
  }

  if (state && !state.angelloader_found) {
    return (
      <div className="p-8 max-w-xl mx-auto text-center space-y-3">
        <p className="text-sm text-amber-300 font-semibold">
          No se encontró la carpeta de AngelLoader
        </p>
        <p className="text-xs text-slate-400">
          Configurá la ruta de AngelLoader en <strong>Config</strong> para descargar, editar o actualizar{' '}
          <code>Data\Languages\Spanish.ini</code>.
        </p>
        <button
          onClick={onOpenSettings}
          className="px-4 py-2 rounded bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-xs cursor-pointer"
        >
          Abrir Config
        </button>
      </div>
    );
  }

  return (
    <div className="h-[calc(100vh-4rem)] flex flex-col bg-[#0e111a]">
      {/* Top Toolbar */}
      <div className="bg-[#121622] border-b border-slate-800 px-4 py-3 flex items-center justify-between gap-3 flex-wrap">
        <div className="space-y-0.5 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <Languages className="w-4 h-4 text-amber-300" />
            <h2 className="text-sm font-bold text-slate-100">
              Traducción de AngelLoader (Spanish.ini)
            </h2>
            {state && (
              <div className="flex items-center gap-1.5 text-[11px]">
                <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                  Total: <strong>{state.counts.total}</strong>
                </span>
                <span className="px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                  OK: <strong>{state.counts.translated}</strong>
                </span>
                {state.counts.missing > 0 && (
                  <span className="px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/40">
                    Nuevas sin traducir: <strong>{state.counts.missing}</strong>
                  </span>
                )}
                {state.counts.changed > 0 && (
                  <span className="px-2 py-0.5 rounded bg-rose-500/20 text-rose-300 border border-rose-500/40">
                    Modificadas en EN: <strong>{state.counts.changed}</strong>
                  </span>
                )}
              </div>
            )}
          </div>
          {state && (
            <div className="text-[11px] text-slate-500 font-mono truncate">
              Instalación: {state.spanish_path}
              {!state.spanish_exists && ' (aún no instalado — tocá "Descargar del repo")'}
            </div>
          )}
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <button
            onClick={loadState}
            disabled={loading}
            title="Re-escanear English.ini vs Spanish.ini"
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md text-xs bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>

          <button
            onClick={handleDownloadFromRepo}
            disabled={downloading}
            title="Descarga la última versión de Spanish.ini desde el repositorio oficial de TTT en GitHub y la instala en tu AngelLoader"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold bg-sky-500/20 hover:bg-sky-500/30 text-sky-300 border border-sky-500/40 cursor-pointer disabled:opacity-50"
          >
            {downloading ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <CloudDownload className="w-3.5 h-3.5" />
            )}
            Descargar del repo
          </button>

          <button
            onClick={handleTranslateMissing}
            disabled={translating || pendingEntries.length === 0}
            title="Traduce automáticamente solo las líneas nuevas o modificadas en una nueva versión de AngelLoader"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold bg-amber-500/20 hover:bg-amber-500/30 text-amber-300 border border-amber-500/40 cursor-pointer disabled:opacity-40"
          >
            {translating ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Sparkles className="w-3.5 h-3.5" />
            )}
            Traducir faltantes ({pendingEntries.length})
          </button>

          <button
            onClick={handleExportIni}
            title="Descarga una copia de Spanish.ini para compartir o enviar cambios"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" />
            Exportar .ini
          </button>

          <button
            onClick={() => handleSave('user')}
            disabled={saving}
            className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md text-xs font-bold cursor-pointer disabled:opacity-50 ${
              dirty
                ? 'bg-emerald-500 hover:bg-emerald-400 text-slate-950'
                : 'bg-emerald-600/80 hover:bg-emerald-500 text-slate-950'
            }`}
          >
            <CheckCircle2 className="w-3.5 h-3.5" />
            {saving ? 'Guardando...' : 'Guardar en AngelLoader'}
          </button>

          {state?.is_maintainer_repo && (
            <button
              onClick={() => handleSave('repo')}
              disabled={saving}
              title="Guarda Spanish.ini + English.ref.ini dentro de la carpeta angelloader/ del repositorio git"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold bg-violet-500/25 hover:bg-violet-500/35 text-violet-200 border border-violet-400/50 cursor-pointer disabled:opacity-50"
            >
              <GitCommit className="w-3.5 h-3.5" />
              Guardar al repo TTT
            </button>
          )}
        </div>
      </div>

      {/* Filter Bar */}
      <div className="bg-[#10141f] border-b border-slate-800 px-4 py-2 flex items-center gap-2.5 flex-wrap text-xs">
        <div className="flex items-center gap-1">
          {(
            [
              { id: 'all', label: `Todas (${entries.length})` },
              {
                id: 'pending_changes',
                label: `Nuevas / Modificadas (${pendingEntries.length})`,
              },
              { id: 'ok', label: 'Traducidas' },
            ] as const
          ).map((f) => (
            <button
              key={f.id}
              onClick={() => setStatusFilter(f.id)}
              className={`px-2.5 py-1 rounded border cursor-pointer ${
                statusFilter === f.id
                  ? 'bg-amber-500/20 text-amber-300 border-amber-500/40 font-semibold'
                  : 'bg-slate-800/60 text-slate-300 border-transparent hover:bg-slate-800'
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>

        <select
          value={sectionFilter}
          onChange={(e) => setSectionFilter(e.target.value)}
          className="bg-[#0b0d13] border border-slate-700 rounded px-2.5 py-1 text-slate-200"
        >
          <option value="">Todas las secciones</option>
          {(state?.sections || []).map((sec) => (
            <option key={sec} value={sec}>
              [{sec}]
            </option>
          ))}
        </select>

        <div className="relative flex-1 min-w-[220px] max-w-md ml-auto">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Buscar clave, texto en inglés o español..."
            className="w-full bg-[#0b0d13] border border-slate-700 rounded pl-8 pr-3 py-1 text-slate-100 outline-none focus:border-amber-500/60"
          />
        </div>
      </div>

      {/* Table of Keys */}
      <div className="flex-1 overflow-y-auto p-4">
        <div className="space-y-2 max-w-6xl mx-auto">
          {filteredEntries.map((e) => (
            <div
              key={`${e.section}::${e.key}`}
              className={`rounded-lg border p-3 grid grid-cols-1 lg:grid-cols-12 gap-2.5 items-center ${
                e.status === 'changed'
                  ? 'bg-rose-950/15 border-rose-500/40'
                  : e.status === 'missing'
                  ? 'bg-amber-950/15 border-amber-500/40'
                  : 'bg-[#121622] border-slate-800/80'
              }`}
            >
              <div className="lg:col-span-3 min-w-0">
                <div className="flex items-center gap-1.5 flex-wrap">
                  <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">
                    [{e.section}]
                  </span>
                  {e.status === 'missing' && (
                    <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-amber-500/25 text-amber-300">
                      NUEVA
                    </span>
                  )}
                  {e.status === 'changed' && (
                    <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-rose-500/25 text-rose-300">
                      EN CAMBIÓ
                    </span>
                  )}
                </div>
                <div className="text-xs font-mono text-amber-200/90 mt-1 truncate" title={e.key}>
                  {e.key}
                </div>
              </div>

              <div className="lg:col-span-4 text-xs text-slate-300 bg-[#0b0d13] border border-slate-800 rounded px-2.5 py-1.5 font-mono whitespace-pre-wrap break-words">
                {e.text_en}
                {e.status === 'changed' && e.ref_en !== e.text_en && (
                  <div className="mt-1 pt-1 border-t border-slate-800 text-[10px] text-rose-300">
                    Antes: {e.ref_en}
                  </div>
                )}
              </div>

              <div className="lg:col-span-5">
                <input
                  value={e.text_es}
                  onChange={(ev) => handleEntryChange(e.section, e.key, ev.target.value)}
                  placeholder="Traducción al español (conservá espacios al principio/final si los hay)..."
                  className="w-full bg-[#090b10] border border-slate-700 focus:border-amber-500 rounded px-2.5 py-1.5 text-xs text-slate-100 outline-none"
                />
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
