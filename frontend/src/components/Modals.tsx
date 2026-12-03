import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  CheckCircle2,
  Download,
  FolderOpen,
  KeyRound,
  Loader2,
  Plus,
  RotateCcw,
  Search,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../api';
import type {
  BaseGameEntry,
  DiscoveredFM,
  LanguageOption,
  ModelsCatalogState,
  ProjectSummary,
  ValidationIssue,
} from '../types';

/* ==================== 1. Settings & Gemini API Modal ==================== */

export const SettingsModal: React.FC<{
  open: boolean;
  onClose: () => void;
  initialMxpackPath: string;
  initialAngelloaderDir: string;
  initialThief1Dir: string;
  initialThief2Dir: string;
  initialModel: string;
  initialEngine?: 'gemini' | 'nllb' | 'gguf';
  initialLocalModelId?: string;
  initialSourceLang?: string;
  initialTargetLang?: string;
  keyPreview: string;
  onSaved: () => void;
  notify: (msg: string, kind?: 'success' | 'info' | 'error') => void;
}> = ({
  open,
  onClose,
  initialMxpackPath,
  initialAngelloaderDir,
  initialThief1Dir,
  initialThief2Dir,
  initialModel,
  initialEngine = 'gemini',
  initialLocalModelId = 'nllb-600m',
  initialSourceLang = 'eng_Latn',
  initialTargetLang = 'spa_Latn_AR',
  keyPreview,
  onSaved,
  notify,
}) => {
  const [apiKey, setApiKey] = useState('');
  const [model, setModel] = useState(initialModel || 'gemini-2.5-flash');
  const [engine, setEngine] = useState<'gemini' | 'nllb' | 'gguf'>(initialEngine);
  const [localModelId, setLocalModelId] = useState(initialLocalModelId);
  const [sourceLang, setSourceLang] = useState(initialSourceLang);
  const [targetLang, setTargetLang] = useState(initialTargetLang);
  const [modelsState, setModelsState] = useState<ModelsCatalogState | null>(null);
  const [langPickerTarget, setLangPickerTarget] = useState<null | 'source' | 'target' | 'any'>(null);
  const [langCatalog, setLangCatalog] = useState<LanguageOption[]>([]);
  const [langSearch, setLangSearch] = useState('');
  const [mxpackPath, setMxpackPath] = useState(initialMxpackPath);
  const [angelloaderDir, setAngelloaderDir] = useState(initialAngelloaderDir || '');
  const [thief1Dir, setThief1Dir] = useState(initialThief1Dir || '');
  const [thief2Dir, setThief2Dir] = useState(initialThief2Dir || '');
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<string | null>(null);
  const [cacheStats, setCacheStats] = useState<{ file_count: number; total_bytes: number; cache_dir: string } | null>(
    null
  );

  const refreshModels = () => {
    api.listModels().then(setModelsState).catch(() => {});
  };

  useEffect(() => {
    setModel(initialModel || 'gemini-2.5-flash');
    setEngine(initialEngine || 'gemini');
    setLocalModelId(initialLocalModelId || 'nllb-600m');
    setSourceLang(initialSourceLang || 'eng_Latn');
    setTargetLang(initialTargetLang || 'spa_Latn_AR');
    setMxpackPath(initialMxpackPath);
    setAngelloaderDir(initialAngelloaderDir || '');
    setThief1Dir(initialThief1Dir || '');
    setThief2Dir(initialThief2Dir || '');
    if (open) {
      api.getMediaCacheStats().then(setCacheStats).catch(() => {});
      refreshModels();
      setLangPickerTarget(null);
      setLangSearch('');
    }
  }, [
    initialModel,
    initialEngine,
    initialLocalModelId,
    initialSourceLang,
    initialTargetLang,
    initialMxpackPath,
    initialAngelloaderDir,
    initialThief1Dir,
    initialThief2Dir,
    open,
  ]);

  const anyDownloading = Boolean(
    modelsState?.models.some((m) => m.download?.status === 'downloading')
  );

  useEffect(() => {
    if (!open || !anyDownloading) return;
    const t = setInterval(refreshModels, 1000);
    return () => clearInterval(t);
  }, [open, anyDownloading]);

  // Keep localModelId synced to a valid model of the selected engine if user switches between nllb/gguf
  useEffect(() => {
    if (engine === 'gemini' || !modelsState) return;
    const matching = modelsState.models.filter((m) => m.engine === engine);
    if (matching.length > 0 && !matching.some((m) => m.id === localModelId)) {
      const firstInstalled = matching.find((m) => m.installed);
      setLocalModelId((firstInstalled || matching[0]).id);
    }
  }, [engine, modelsState, localModelId]);

  if (!open) return null;

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await api.testGemini(apiKey, model);
      if (res.ok) {
        setTestResult(`✅ Conexión exitosa con ${res.model}: "${res.reply}"`);
      } else {
        setTestResult(`❌ Error: ${res.error}`);
      }
    } catch (err: any) {
      setTestResult(`❌ Error: ${err.message}`);
    } finally {
      setTesting(false);
    }
  };

  const handleSave = async () => {
    const payload: Record<string, string> = {
      translation_engine: engine,
      local_model_id: localModelId,
      source_lang: sourceLang,
      target_lang: targetLang,
      gemini_model: model,
      mxpack_path: mxpackPath.trim(),
      angelloader_dir: angelloaderDir.trim(),
      thief1_dir: thief1Dir.trim(),
      thief2_dir: thief2Dir.trim(),
    };
    if (apiKey.trim()) payload.gemini_api_key = apiKey.trim();
    await api.saveSettings(payload);
    notify('Configuración guardada en la base de datos SQLite local.', 'success');
    onSaved();
    onClose();
  };

  const handleDownloadModel = async (modelId: string) => {
    try {
      await api.downloadModel(modelId);
      setLocalModelId(modelId);
      refreshModels();
      notify('Descarga iniciada en segundo plano.', 'info');
    } catch (err: any) {
      notify(err.message || 'No se pudo iniciar la descarga', 'error');
    }
  };

  const handleDeleteModel = async (modelId: string) => {
    try {
      await api.deleteModel(modelId);
      refreshModels();
      notify('Modelo local eliminado de disco.', 'success');
    } catch (err: any) {
      notify(err.message || 'No se pudo borrar el modelo', 'error');
    }
  };

  const openLanguagePicker = async (forSide: 'source' | 'target' | 'any') => {
    setLangPickerTarget(forSide);
    setLangSearch('');
    if (langCatalog.length === 0) {
      try {
        const res = await api.listLanguageCatalog();
        setLangCatalog(res.catalog || []);
      } catch {
        // ignore
      }
    }
  };

  const handleAddLanguage = async (lang: LanguageOption) => {
    try {
      const res = await api.addLanguage(lang.code);
      setModelsState((prev) => (prev ? { ...prev, languages: res.languages } : prev));
      setLangCatalog((prev) =>
        prev.map((item) => (item.code === lang.code ? { ...item, added: true } : item))
      );
      if (langPickerTarget === 'source') setSourceLang(lang.code);
      else if (langPickerTarget === 'target') setTargetLang(lang.code);
      setLangPickerTarget(null);
      notify(`Idioma "${lang.label}" agregado a la lista.`, 'success');
    } catch (err: any) {
      notify(err.message || 'No se pudo agregar el idioma', 'error');
    }
  };

  const handleRemoveLanguage = async (code: string) => {
    try {
      const res = await api.removeLanguage(code);
      setModelsState((prev) => (prev ? { ...prev, languages: res.languages } : prev));
      setLangCatalog((prev) =>
        prev.map((item) => (item.code === code ? { ...item, added: false } : item))
      );
      if (sourceLang === code) setSourceLang('eng_Latn');
      if (targetLang === code) setTargetLang('spa_Latn_AR');
      notify('Idioma quitado de la lista.', 'info');
    } catch (err: any) {
      notify(err.message || 'No se pudo quitar el idioma', 'error');
    }
  };

  const normalizeSearch = (txt: string) =>
    txt
      .toLowerCase()
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '');

  const filteredCatalog = langCatalog.filter((item) => {
    if (!langSearch.trim()) return true;
    const q = normalizeSearch(langSearch.trim());
    return (
      normalizeSearch(item.label).includes(q) ||
      normalizeSearch(item.prompt).includes(q) ||
      normalizeSearch(item.code).includes(q)
    );
  });

  const langOptions = modelsState?.languages?.length
    ? modelsState.languages
    : [
        { code: 'eng_Latn', nllb_code: 'eng_Latn', label: 'Inglés (English)', prompt: 'Inglés' },
        {
          code: 'spa_Latn_AR',
          nllb_code: 'spa_Latn',
          label: 'Español Argentino (Voseo ES-AR)',
          prompt: 'Español Argentino',
        },
      ];

  const filteredLocalModels = modelsState?.models.filter((m) => m.engine === engine) || [];

  return (
    <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
      <div className="bg-[#131824] border border-slate-700 rounded-xl max-w-2xl w-full max-h-[90vh] overflow-y-auto p-5 space-y-4 shadow-2xl">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold text-amber-300 flex items-center gap-2">
            <KeyRound className="w-4 h-4" /> Configuración — Motor de Traducción, Modelos Locales &amp; Carpetas
          </h3>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-200 cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="space-y-3 text-xs">
          {/* Translation Engine + Language Pair */}
          <div className="bg-[#0b0d13] border border-slate-800 rounded-lg p-3 space-y-2.5">
            <div>
              <label className="block text-amber-300 font-semibold mb-1">Motor de Traducción</label>
              <select
                value={engine}
                onChange={(e) => setEngine(e.target.value as 'gemini' | 'nllb' | 'gguf')}
                className="w-full bg-[#131824] border border-slate-700 rounded px-3 py-2 text-slate-100"
              >
                <option value="gemini">Gemini API (Nube — máxima calidad literaria, requiere API Key)</option>
                <option value="nllb">Traductor Local NLLB-200 (Gratis, 100% offline, rápido en CPU)</option>
                <option value="gguf">LLM Local GGUF — llama.cpp (Gratis, 100% offline, voseo + lore)</option>
              </select>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5 items-end">
              <div className="md:col-span-5">
                <label className="block text-slate-300 font-medium mb-1">Idioma Origen</label>
                <select
                  value={sourceLang}
                  onChange={(e) => {
                    if (e.target.value === '__add__') openLanguagePicker('source');
                    else setSourceLang(e.target.value);
                  }}
                  className="w-full bg-[#131824] border border-slate-700 rounded px-3 py-2 text-slate-100"
                >
                  {langOptions.map((l) => (
                    <option key={l.code} value={l.code}>
                      {l.label}
                    </option>
                  ))}
                  <option value="__add__">+ Buscar otro idioma (+200)...</option>
                </select>
              </div>
              <div className="md:col-span-6">
                <label className="block text-slate-300 font-medium mb-1">Idioma Destino</label>
                <select
                  value={targetLang}
                  onChange={(e) => {
                    if (e.target.value === '__add__') openLanguagePicker('target');
                    else setTargetLang(e.target.value);
                  }}
                  className="w-full bg-[#131824] border border-slate-700 rounded px-3 py-2 text-slate-100"
                >
                  {langOptions.map((l) => (
                    <option key={l.code} value={l.code}>
                      {l.label}
                    </option>
                  ))}
                  <option value="__add__">+ Buscar otro idioma (+200)...</option>
                </select>
              </div>
              <div className="md:col-span-1 flex justify-end">
                <button
                  type="button"
                  onClick={() =>
                    langPickerTarget ? setLangPickerTarget(null) : openLanguagePicker('any')
                  }
                  title="Buscar y agregar otro idioma (+200 de NLLB-200)"
                  className={`w-full md:w-9 h-[34px] rounded border flex items-center justify-center cursor-pointer transition ${
                    langPickerTarget
                      ? 'bg-amber-500 text-slate-950 border-amber-400'
                      : 'bg-slate-800 hover:bg-slate-700 text-amber-300 border-slate-700'
                  }`}
                >
                  <Plus className="w-4 h-4" />
                </button>
              </div>
            </div>

            {langPickerTarget && (
              <div className="mt-2 bg-[#131824] border border-amber-500/40 rounded-lg p-2.5 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold text-amber-300 flex items-center gap-1.5">
                    <Search className="w-3.5 h-3.5" />
                    Agregar idioma a la lista ({langCatalog.length || 200}+ idiomas Flores-200)
                  </span>
                  <button
                    type="button"
                    onClick={() => setLangPickerTarget(null)}
                    className="text-slate-400 hover:text-slate-200 cursor-pointer"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
                <input
                  type="text"
                  autoFocus
                  value={langSearch}
                  onChange={(e) => setLangSearch(e.target.value)}
                  placeholder="Buscar por nombre o código (ej: japonés, checo, español españa, jpn_Jpan)..."
                  className="w-full bg-[#0b0d13] border border-slate-700 rounded px-2.5 py-1.5 text-slate-100 text-xs"
                />
                <div className="max-h-44 overflow-y-auto divide-y divide-slate-800/70 border border-slate-800 rounded bg-[#0b0d13]">
                  {filteredCatalog.length === 0 ? (
                    <div className="p-3 text-center text-slate-500 text-[11px]">
                      No se encontraron idiomas para &quot;{langSearch}&quot;.
                    </div>
                  ) : (
                    filteredCatalog.slice(0, 60).map((item) => {
                      const isAdded =
                        item.added || langOptions.some((opt) => opt.code === item.code);
                      const isDefault = langOptions.find((opt) => opt.code === item.code)?.is_default;
                      return (
                        <div
                          key={item.code}
                          className="flex items-center justify-between gap-2 px-2.5 py-1.5 hover:bg-slate-800/50"
                        >
                          <div className="min-w-0">
                            <span className="text-slate-100 font-medium">{item.label}</span>
                            <span className="ml-2 text-[10px] font-mono text-slate-500">
                              {item.code}
                            </span>
                          </div>
                          <div className="flex items-center gap-1.5 shrink-0">
                            {isAdded ? (
                              <>
                                <button
                                  type="button"
                                  onClick={() => {
                                    if (langPickerTarget === 'source') setSourceLang(item.code);
                                    else if (langPickerTarget === 'target') setTargetLang(item.code);
                                    setLangPickerTarget(null);
                                  }}
                                  className="px-2 py-0.5 rounded text-[10px] font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 cursor-pointer"
                                >
                                  Agregado ✓
                                </button>
                                {!isDefault && (
                                  <button
                                    type="button"
                                    onClick={() => handleRemoveLanguage(item.code)}
                                    title="Quitar de la lista"
                                    className="px-1.5 py-0.5 rounded text-[10px] bg-slate-800 hover:bg-rose-500/20 text-slate-400 hover:text-rose-300 cursor-pointer"
                                  >
                                    Quitar
                                  </button>
                                )}
                              </>
                            ) : (
                              <button
                                type="button"
                                onClick={() => handleAddLanguage(item)}
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold bg-amber-500/20 hover:bg-amber-500/30 text-amber-300 border border-amber-500/40 cursor-pointer"
                              >
                                <Plus className="w-3 h-3" /> Agregar
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
                {filteredCatalog.length > 60 && (
                  <div className="text-[10px] text-slate-500 text-right">
                    Mostrando primeros 60 de {filteredCatalog.length} resultados — escribí para filtrar.
                  </div>
                )}
              </div>
            )}
          </div>

          {engine === 'gemini' ? (
            <>
              <div>
                <label className="block text-slate-300 font-medium mb-1">
                  Gemini API Key {keyPreview ? `(Actual: ${keyPreview})` : '(No configurada aún)'}
                </label>
                <input
                  type="password"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder={
                    keyPreview ? 'Dejar vacío para mantener la clave actual, o pegar una nueva...' : 'AIzaSy...'
                  }
                  className="w-full bg-[#0b0d13] border border-slate-700 rounded px-3 py-2 text-slate-100 font-mono"
                />
              </div>

              <div>
                <label className="block text-slate-300 font-medium mb-1">Modelo Gemini</label>
                <select
                  value={model}
                  onChange={(e) => setModel(e.target.value)}
                  className="w-full bg-[#0b0d13] border border-slate-700 rounded px-3 py-2 text-slate-100"
                >
                  <option value="gemini-2.5-flash">gemini-2.5-flash (Equilibrado, preciso y multimodal audio)</option>
                  <option value="gemini-3.8-flash">gemini-3.8-flash (Más reciente y veloz, excelente respaldo)</option>
                  <option value="gemini-2.5-flash-lite">gemini-2.5-flash-lite (Ultra rápido, baja latencia)</option>
                  <option value="gemini-2.5-pro">gemini-2.5-pro (Máxima profundidad literaria para libros complejos)</option>
                </select>
              </div>
            </>
          ) : (
            <div className="bg-[#0b0d13] border border-slate-800 rounded-lg p-3 space-y-2.5">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div>
                  <div className="text-xs font-semibold text-amber-300">
                    Gestor de Modelos Locales ({engine === 'nllb' ? 'Meta NLLB-200 / CTranslate2' : 'LLM GGUF / llama.cpp'})
                  </div>
                  <div className="text-[10px] text-slate-500 font-mono truncate max-w-[420px]">
                    Carpeta: {modelsState?.models_dir || 'data/models'}
                  </div>
                </div>
                {engine === 'gguf' && (
                  <span
                    className={`px-2 py-0.5 rounded text-[10px] font-medium border ${
                      modelsState?.llama_runtime_installed
                        ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                        : 'bg-slate-800 text-slate-300 border-slate-700'
                    }`}
                  >
                    {modelsState?.llama_runtime_installed
                      ? 'llama-server listo'
                      : 'llama-server se descarga al descargar/traducir'}
                  </span>
                )}
              </div>

              <div className="space-y-2">
                {filteredLocalModels.map((m) => {
                  const dl = m.download;
                  const isDownloading = dl?.status === 'downloading';
                  const isSelected = localModelId === m.id;
                  const diskMb = m.disk_bytes > 0 ? `${(m.disk_bytes / (1024 * 1024)).toFixed(0)} MB en disco` : m.size_label;

                  return (
                    <div
                      key={m.id}
                      className={`rounded-lg border p-2.5 transition ${
                        isSelected
                          ? 'bg-amber-500/10 border-amber-500/45'
                          : 'bg-[#131824] border-slate-800'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="font-semibold text-slate-100">{m.name}</span>
                            <span className="text-[10px] font-mono text-slate-400">{diskMb}</span>
                            {m.installed ? (
                              <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                                Instalado
                              </span>
                            ) : isDownloading ? (
                              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-semibold bg-sky-500/15 text-sky-300 border border-sky-500/30">
                                <Loader2 className="w-3 h-3 animate-spin" /> Descargando...
                              </span>
                            ) : (
                              <span className="px-1.5 py-0.5 rounded text-[10px] bg-slate-800 text-slate-400">
                                No descargado
                              </span>
                            )}
                          </div>
                          <p className="text-[11px] text-slate-400 mt-1">{m.description}</p>
                        </div>

                        <div className="flex items-center gap-1.5 shrink-0">
                          {m.installed ? (
                            <>
                              <button
                                type="button"
                                onClick={() => setLocalModelId(m.id)}
                                className={`px-2.5 py-1 rounded text-[11px] font-semibold cursor-pointer border ${
                                  isSelected
                                    ? 'bg-amber-500 text-slate-950 border-amber-400'
                                    : 'bg-slate-800 hover:bg-slate-700 text-slate-200 border-slate-700'
                                }`}
                              >
                                {isSelected ? 'Activo ✓' : 'Usar'}
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDeleteModel(m.id)}
                                title="Eliminar archivos de este modelo del disco"
                                className="p-1.5 rounded bg-slate-800 hover:bg-rose-500/20 text-slate-300 hover:text-rose-300 border border-slate-700 cursor-pointer"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              disabled={isDownloading}
                              onClick={() => handleDownloadModel(m.id)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-[11px] font-semibold bg-sky-500/20 hover:bg-sky-500/30 text-sky-300 border border-sky-500/40 cursor-pointer disabled:opacity-50"
                            >
                              {isDownloading ? (
                                <>
                                  <Loader2 className="w-3 h-3 animate-spin" /> {dl?.percent ?? 0}%
                                </>
                              ) : (
                                <>
                                  <Download className="w-3 h-3" /> Descargar
                                </>
                              )}
                            </button>
                          )}
                        </div>
                      </div>

                      {isDownloading && dl && (
                        <div className="mt-2 space-y-1">
                          <div className="flex justify-between text-[10px] text-sky-300 font-mono">
                            <span className="truncate max-w-[300px]">{dl.current_file || 'Preparando...'}</span>
                            <span>
                              {dl.percent}% ({(dl.downloaded_bytes / (1024 * 1024)).toFixed(1)}
                              {dl.total_bytes > 0 ? ` / ${(dl.total_bytes / (1024 * 1024)).toFixed(1)}` : ''} MB)
                            </span>
                          </div>
                          <div className="h-1.5 w-full bg-slate-800 rounded-full overflow-hidden">
                            <div
                              className="h-full bg-gradient-to-r from-sky-500 to-amber-400 transition-all duration-300"
                              style={{ width: `${Math.min(100, Math.max(2, dl.percent))}%` }}
                            />
                          </div>
                        </div>
                      )}

                      {dl?.status === 'error' && dl.error && (
                        <div className="mt-2 text-[11px] text-rose-300 bg-rose-950/50 border border-rose-500/30 rounded px-2 py-1">
                          Error: {dl.error}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          <div className="pt-2 border-t border-slate-800 space-y-2.5">
            <div className="text-[11px] font-semibold text-amber-300/90">
              Carpetas de Juegos Base y Fan Missions
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              <div>
                <label className="block text-slate-300 font-medium mb-1">Carpeta de Thief 1 / Gold</label>
                <input
                  value={thief1Dir}
                  onChange={(e) => setThief1Dir(e.target.value)}
                  placeholder="Ej: C:\Games\Thief Gold (vacío = usar pack)"
                  className="w-full bg-[#0b0d13] border border-slate-700 rounded px-3 py-2 text-slate-200 font-mono"
                />
              </div>
              <div>
                <label className="block text-slate-300 font-medium mb-1">Carpeta de Thief 2</label>
                <input
                  value={thief2Dir}
                  onChange={(e) => setThief2Dir(e.target.value)}
                  placeholder="Ej: C:\Games\Thief 2 (vacío = AngelLoader)"
                  className="w-full bg-[#0b0d13] border border-slate-700 rounded px-3 py-2 text-slate-200 font-mono"
                />
              </div>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              <div>
                <label className="block text-slate-300 font-medium mb-1">Carpeta de AngelLoader</label>
                <input
                  value={angelloaderDir}
                  onChange={(e) => setAngelloaderDir(e.target.value)}
                  placeholder="Ej: C:\Games\AngelLoader (lee Config.ini y FMData.ini)"
                  className="w-full bg-[#0b0d13] border border-slate-700 rounded px-3 py-2 text-slate-200 font-mono"
                />
              </div>
              <div>
                <label className="block text-slate-300 font-medium mb-1">
                  Carpeta raíz de pack unificado (opcional)
                </label>
                <input
                  value={mxpackPath}
                  onChange={(e) => setMxpackPath(e.target.value)}
                  placeholder="Opcional: ej. C:\MXP.dev\MXPack-Thief"
                  className="w-full bg-[#0b0d13] border border-slate-700 rounded px-3 py-2 text-slate-200 font-mono"
                />
              </div>
            </div>
            <p className="text-[10px] text-slate-500">
              Detecta automáticamente las Fan Missions <strong>instaladas (descomprimidas)</strong> desde{' '}
              <code>AngelLoader\Data\Config.ini</code> y <code>FMData.ini</code>.
            </p>
          </div>

          <div className="flex items-center justify-between gap-2 bg-[#0b0d13] border border-slate-800 rounded px-3 py-2">
            <div className="min-w-0">
              <span className="text-slate-300 font-medium">Caché temporal de videos MP4: </span>
              <span className="text-amber-300 font-mono">
                {cacheStats ? `${(cacheStats.total_bytes / (1024 * 1024)).toFixed(1)} MB (${cacheStats.file_count} archivos)` : '0.0 MB'}
              </span>
              <p className="text-[10px] text-slate-500 truncate">
                {cacheStats?.cache_dir || 'data/media_cache'} (los .avi originales nunca se modifican)
              </p>
            </div>
            <button
              type="button"
              disabled={!cacheStats || cacheStats.file_count === 0}
              onClick={async () => {
                const res = await api.clearMediaCache();
                api.getMediaCacheStats().then(setCacheStats).catch(() => {});
                notify(
                  `Caché de videos vaciada (${res.deleted_files} archivos, ${(res.freed_bytes / (1024 * 1024)).toFixed(1)} MB liberados).`,
                  'success'
                );
              }}
              className="px-2.5 py-1.5 rounded bg-slate-800 hover:bg-rose-500/20 text-slate-200 hover:text-rose-300 border border-slate-700 text-[11px] cursor-pointer disabled:opacity-40 shrink-0"
            >
              Vaciar caché
            </button>
          </div>

          {testResult && (
            <div className="p-2.5 rounded bg-[#0b0d13] border border-slate-700 text-slate-200">{testResult}</div>
          )}
        </div>

        <div className="flex items-center justify-between pt-2">
          <div>
            {engine === 'gemini' && (
              <button
                onClick={handleTest}
                disabled={testing}
                className="px-3.5 py-2 rounded bg-slate-800 hover:bg-slate-700 text-xs text-sky-300 font-medium cursor-pointer"
              >
                {testing ? 'Probando...' : 'Probar conexión Gemini'}
              </button>
            )}
          </div>
          <div className="flex gap-2">
            <button
              onClick={onClose}
              className="px-3.5 py-2 rounded bg-slate-800 text-xs text-slate-300 cursor-pointer"
            >
              Cancelar
            </button>
            <button
              onClick={handleSave}
              className="px-4 py-2 rounded bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-xs cursor-pointer"
            >
              Guardar Configuración
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

/* ==================== 2. Fan Mission Browser Modal ==================== */

export const FMBrowserModal: React.FC<{
  open: boolean;
  onClose: () => void;
  onImported: (proj: ProjectSummary) => void;
  notify: (msg: string, kind?: 'success' | 'info' | 'error') => void;
}> = ({ open, onClose, onImported, notify }) => {
  const [baseGames, setBaseGames] = useState<BaseGameEntry[]>([]);
  const [fms, setFms] = useState<DiscoveredFM[]>([]);
  const [loading, setLoading] = useState(false);
  const [importingKey, setImportingKey] = useState('');
  const [customPath, setCustomPath] = useState('');
  const [customGame, setCustomGame] = useState<'T1' | 'T2'>('T2');

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    api
      .discoverFMs()
      .then((r) => {
        setBaseGames(r.base_games || []);
        setFms(r.fms || []);
      })
      .catch((e) => notify(e.message, 'error'))
      .finally(() => setLoading(false));
  }, [open, notify]);

  if (!open) return null;

  const handleImportBaseGame = async (bg: BaseGameEntry) => {
    setImportingKey(bg.slug);
    try {
      const res = await api.importBaseGame(bg.game);
      notify(`"${res.project.title}" cargado con inglés original + referencia en español existente.`, 'success');
      onImported(res.project);
      onClose();
    } catch (err: any) {
      notify(err.message, 'error');
    } finally {
      setImportingKey('');
    }
  };

  const handleImport = async (fm: DiscoveredFM) => {
    const key = fm.path || fm.archive_path;
    setImportingKey(key);
    try {
      const res = await api.importFM(fm.path, fm.archive_path, fm.game);
      notify(`Misión "${res.project.title}" cargada e indexada.`, 'success');
      onImported(res.project);
      onClose();
    } catch (err: any) {
      notify(err.message, 'error');
    } finally {
      setImportingKey('');
    }
  };

  const handleCustomImport = async () => {
    if (!customPath.trim()) return;
    setImportingKey('custom');
    try {
      const isArch = /\.(zip|7z|crf)$/i.test(customPath.trim());
      const res = await api.importFM(isArch ? '' : customPath.trim(), isArch ? customPath.trim() : '', customGame);
      notify(`Misión "${res.project.title}" importada.`, 'success');
      onImported(res.project);
      onClose();
    } catch (err: any) {
      notify(err.message, 'error');
    } finally {
      setImportingKey('');
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
      <div className="bg-[#131824] border border-slate-700 rounded-xl max-w-3xl w-full max-h-[82vh] flex flex-col shadow-2xl">
        <div className="p-4 border-b border-slate-800 flex items-center justify-between">
          <h3 className="text-sm font-bold text-amber-300 flex items-center gap-2">
            <FolderOpen className="w-4 h-4" /> Explorador de Fan Missions en MXPack-Thief (Thief 1 &amp; Thief 2)
          </h3>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-200 cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-4 border-b border-slate-800 bg-[#0e121b] flex gap-2">
          <select
            value={customGame}
            onChange={(e) => setCustomGame(e.target.value as 'T1' | 'T2')}
            className="bg-[#0b0d13] border border-slate-700 rounded px-2.5 py-1.5 text-xs"
          >
            <option value="T1">Thief 1</option>
            <option value="T2">Thief 2</option>
          </select>
          <input
            value={customPath}
            onChange={(e) => setCustomPath(e.target.value)}
            placeholder="O pegá cualquier ruta de carpeta o archivo .zip / .7z de una Fan Mission..."
            className="flex-1 bg-[#0b0d13] border border-slate-700 rounded px-3 py-1.5 text-xs font-mono"
          />
          <button
            onClick={handleCustomImport}
            disabled={Boolean(importingKey)}
            className="px-3.5 py-1.5 rounded bg-amber-500 text-slate-950 font-semibold text-xs cursor-pointer"
          >
            Cargar Ruta
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {/* Original Base Games Section */}
          {baseGames.length > 0 && (
            <div className="space-y-2">
              <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-300">
                Juegos Originales (Campaña Base — compara Inglés original vs Español instalado + Backups seguros)
              </div>
              {baseGames.map((bg) => (
                <div
                  key={bg.slug}
                  className="bg-emerald-950/20 border border-emerald-500/35 rounded-lg px-4 py-3 flex items-center justify-between gap-3"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300">
                        {bg.game} BASE
                      </span>
                      <span className="text-xs font-bold text-slate-100 truncate">{bg.title}</span>
                    </div>
                    <p className="text-[11px] font-mono text-slate-400 truncate mt-0.5">{bg.path}</p>
                  </div>
                  <button
                    onClick={() => handleImportBaseGame(bg)}
                    disabled={Boolean(importingKey)}
                    className="px-3.5 py-1.5 rounded bg-emerald-500/20 hover:bg-emerald-500 text-emerald-200 hover:text-slate-950 border border-emerald-500/40 text-xs font-semibold transition shrink-0 cursor-pointer"
                  >
                    {importingKey === bg.slug
                      ? 'Indexando campaña...'
                      : bg.imported_project_id
                      ? 'Abrir / Re-escanear'
                      : 'Traducir Juego Original'}
                  </button>
                </div>
              ))}
            </div>
          )}

          <div className="space-y-2">
            <div className="text-[11px] font-bold uppercase tracking-wider text-amber-300">
              Fan Missions instaladas en AngelLoader (descomprimidas — si traen spanish/ también carga la referencia)
            </div>
            {loading ? (
              <div className="text-center text-xs text-slate-400 py-8">Escaneando FMs instaladas de AngelLoader...</div>
            ) : (
              fms.map((fm, idx) => {
                const key = fm.path || fm.archive_path;
                return (
                  <div
                    key={idx}
                    className="bg-[#0e121b] border border-slate-800 rounded-lg px-4 py-3 flex items-center justify-between gap-3"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span
                          className={`text-[10px] font-bold px-1.5 py-0.5 rounded ${
                            fm.game === 'T1'
                              ? 'bg-purple-500/20 text-purple-300'
                              : 'bg-sky-500/20 text-sky-300'
                          }`}
                        >
                          {fm.game}
                        </span>
                        <span className="text-xs font-semibold text-slate-100 truncate">{fm.name}</span>
                        {fm.author && <span className="text-[11px] text-slate-400">por {fm.author}</span>}
                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400">
                          {fm.source_bucket}
                        </span>
                      </div>
                      <p className="text-[11px] font-mono text-slate-500 truncate mt-0.5">{key}</p>
                    </div>
                    <button
                      onClick={() => handleImport(fm)}
                      disabled={Boolean(importingKey)}
                      className="px-3.5 py-1.5 rounded bg-amber-500/20 hover:bg-amber-500 text-amber-200 hover:text-slate-950 border border-amber-500/40 text-xs font-semibold transition shrink-0 cursor-pointer"
                    >
                      {importingKey === key
                        ? 'Indexando...'
                        : fm.imported_project_id
                        ? 'Abrir / Re-escanear'
                        : 'Importar FM'}
                    </button>
                  </div>
                );
              })
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

/* ==================== 3. Export, Validation & Rollback Modal ==================== */

export const ExportModal: React.FC<{
  open: boolean;
  onClose: () => void;
  project: ProjectSummary;
  onMutated: (proj: ProjectSummary) => void;
  notify: (msg: string, kind?: 'success' | 'info' | 'error') => void;
}> = ({ open, onClose, project, onMutated, notify }) => {
  const [validation, setValidation] = useState<{
    ok: boolean;
    errors: ValidationIssue[];
    warnings: ValidationIssue[];
    needs_review_count: number;
    untranslated_active: number;
  } | null>(null);
  const [overlayPaths, setOverlayPaths] = useState(true);
  const [packageFormat, setPackageFormat] = useState<'none' | '7z' | 'zip'>('7z');
  const [modVariant, setModVariant] = useState('Argento');
  const [activateModNow, setActivateModNow] = useState(true);
  const [modExportResult, setModExportResult] = useState<{ mod_id: string; mod_path: string; written_count: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [exportResult, setExportResult] = useState<{
    written_count: number;
    zip_package_path: string;
  } | null>(null);

  useEffect(() => {
    if (!open) return;
    setExportResult(null);
    api.validateProject(project.id).then(setValidation);
  }, [open, project.id]);

  if (!open) return null;

  const handleExport = async () => {
    setBusy(true);
    try {
      const res = await api.exportProject(project.id, overlayPaths, packageFormat);
      setExportResult({
        written_count: res.written_count,
        zip_package_path: res.zip_package_path,
      });
      onMutated(res.project);
      notify(
        `¡Traducción compilada en formato Thief-MXP-ES (${res.written_count} archivos` +
          (packageFormat !== 'none' ? ` + paquete .${packageFormat}` : '') +
          ')!',
        'success'
      );
    } catch (err: any) {
      notify(err.message, 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleExportAsMod = async () => {
    setBusy(true);
    setModExportResult(null);
    try {
      const res = await api.exportProjectAsMod(project.id, modVariant || 'Argento', activateModNow);
      setModExportResult({
        mod_id: res.mod_id,
        mod_path: res.mod_path,
        written_count: res.written_count,
      });
      notify(
        `Mod "${res.mod_id}" creado (${res.written_count} archivos)` +
          (res.activated ? ' y activado en cam_mod.ini (sincronizado con Config Thiefs.exe)!' : '!'),
        'success'
      );
    } catch (err: any) {
      notify(err.message, 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleRollback = async () => {
    setBusy(true);
    try {
      const res = await api.rollbackProject(project.id);
      onMutated(res.project);
      notify(`Misión restaurada al inglés original (${res.restored_files} archivos restaurados).`, 'info');
      onClose();
    } catch (err: any) {
      notify(err.message, 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
      <div className="bg-[#131824] border border-slate-700 rounded-xl max-w-2xl w-full max-h-[85vh] flex flex-col shadow-2xl">
        <div className="p-4 border-b border-slate-800 flex items-center justify-between">
          <h3 className="text-sm font-bold text-emerald-300 flex items-center gap-2">
            <ShieldCheck className="w-4 h-4" /> Compilar y Aplicar Traducción Dark Engine ({project.game})
          </h3>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-200 cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 overflow-y-auto space-y-4 text-xs">
          {/* Validation Summary */}
          {validation && (
            <div className="grid grid-cols-3 gap-2.5">
              <div className="bg-[#0b0d13] border border-slate-800 rounded-lg p-3">
                <span className="text-slate-400 block">Errores de Códigos/Puzzles</span>
                <span className={`text-lg font-bold ${validation.errors.length ? 'text-rose-400' : 'text-emerald-400'}`}>
                  {validation.errors.length}
                </span>
              </div>
              <div className="bg-[#0b0d13] border border-slate-800 rounded-lg p-3">
                <span className="text-slate-400 block">Marcados "A VER" pendientes</span>
                <span className="text-lg font-bold text-amber-300">{validation.needs_review_count}</span>
              </div>
              <div className="bg-[#0b0d13] border border-slate-800 rounded-lg p-3">
                <span className="text-slate-400 block">Sin traducir (quedan en EN)</span>
                <span className="text-lg font-bold text-slate-200">{validation.untranslated_active}</span>
              </div>
            </div>
          )}

          {validation && validation.errors.length > 0 && (
            <div className="bg-rose-950/30 border border-rose-500/40 rounded-lg p-3 space-y-1.5">
              <div className="font-bold text-rose-300 flex items-center gap-1.5">
                <AlertTriangle className="w-4 h-4" /> Alertas de números o códigos de puzzle:
              </div>
              {validation.errors.slice(0, 6).map((e, i) => (
                <p key={i} className="text-rose-200">
                  • <code>{e.file_rel_path} [{e.entry_key}]</code>: {e.message}
                </p>
              ))}
            </div>
          )}

          {/* Codec & Path Options */}
          <div className="bg-[#0e121b] border border-slate-800 rounded-lg p-3.5 space-y-2.5">
            <p className="text-slate-300 leading-relaxed">
              <strong>Codificación Binaria Verificada:</strong> Todos los archivos <code>.STR</code> y <code>.SUB</code>{' '}
              se compilan con el mapa exacto de fuentes <code>.FON</code> de tu instalación <code>MXPack-Thief</code>{' '}
              (<code>ñ=0xA5</code>, <code>Ñ=0xA4</code>, acentos CP850, <code>¿=0xBF</code> en HUD/subtítulos y limpieza
              automática en pergaminos para evitar caracteres rotos).
            </p>

            <label className="flex items-start gap-2 pt-1 cursor-pointer">
              <input
                type="checkbox"
                checked={overlayPaths}
                onChange={(e) => setOverlayPaths(e.target.checked)}
                className="accent-emerald-500 mt-0.5"
              />
              <span className="text-slate-200">
                <strong>Compatibilidad total T1 + T2 (Recomendado):</strong> Escribir tanto en subcarpetas{' '}
                <code>spanish/</code> como en las rutas activas de la misión guardando respaldo intacto en{' '}
                <code>_backup_original_en/</code> (garantiza que funcione aunque <code>install.cfg</code> diga{' '}
                <code>language english</code>).
              </span>
            </label>

            <div className="pt-2 border-t border-slate-800 space-y-2">
              <div className="flex items-center gap-1.5 font-semibold text-slate-200">
                <Archive className="w-3.5 h-3.5 text-amber-300" />
                Paquete comprimido <code>[ES-AR]</code> para AngelLoader (en carpeta de salida):
              </div>
              <div className="grid grid-cols-3 gap-2">
                <button
                  type="button"
                  onClick={() => setPackageFormat('7z')}
                  className={`p-2 rounded border text-left transition cursor-pointer ${
                    packageFormat === '7z'
                      ? 'bg-amber-500/20 border-amber-400 text-amber-200'
                      : 'bg-[#0b0d13] border-slate-800 text-slate-400 hover:text-slate-200'
                  }`}
                >
                  <div className="font-bold">.7z (LZMA2)</div>
                  <div className="text-[10px] opacity-80">Máxima compresión (peso igual al original)</div>
                </button>
                <button
                  type="button"
                  onClick={() => setPackageFormat('zip')}
                  className={`p-2 rounded border text-left transition cursor-pointer ${
                    packageFormat === 'zip'
                      ? 'bg-sky-500/20 border-sky-400 text-sky-200'
                      : 'bg-[#0b0d13] border-slate-800 text-slate-400 hover:text-slate-200'
                  }`}
                >
                  <div className="font-bold">.zip (Rápido)</div>
                  <div className="text-[10px] opacity-80">Compresión rápida, más pesado</div>
                </button>
                <button
                  type="button"
                  onClick={() => setPackageFormat('none')}
                  className={`p-2 rounded border text-left transition cursor-pointer ${
                    packageFormat === 'none'
                      ? 'bg-slate-700/50 border-slate-500 text-slate-100'
                      : 'bg-[#0b0d13] border-slate-800 text-slate-400 hover:text-slate-200'
                  }`}
                >
                  <div className="font-bold">Sin archivo</div>
                  <div className="text-[10px] opacity-80">Solo aplicar en carpeta FM</div>
                </button>
              </div>
            </div>
          </div>

          {/* Non-destructive NewDark Mod Export (synced with Config Thiefs.exe & AngelLoader!) */}
          <div className="bg-amber-950/20 border border-amber-500/35 rounded-lg p-3.5 space-y-2.5">
            <div className="font-bold text-amber-300">
              Exportar como Mod de Traducción (Recomendado — cero archivos originales modificados)
            </div>
            <p className="text-[11px] text-slate-300">
              Crea una carpeta en <code>MODS\</code> (<code>Tradu_&lt;Variante&gt;</code> para juego original en{' '}
              <code>mod_path</code>, o <code>TraduFM_&lt;FM&gt;_&lt;Variante&gt;</code> en <code>uber_mod_path</code>{' '}
              para AngelLoader). Podés alternar entre <strong>Argento</strong>, <strong>Neutro</strong> y{' '}
              <strong>Original</strong> en 1 clic desde acá o desde <strong>Config Thiefs.exe</strong>.
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <input
                value={modVariant}
                onChange={(e) => setModVariant(e.target.value)}
                placeholder="Variante (ej. Argento, Neutro)"
                className="bg-[#0b0d13] border border-amber-500/40 rounded px-2.5 py-1.5 text-xs text-amber-200 w-44 outline-none"
              />
              <label className="inline-flex items-center gap-1.5 text-xs text-slate-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={activateModNow}
                  onChange={(e) => setActivateModNow(e.target.checked)}
                  className="accent-amber-400"
                />
                Activar ahora en cam_mod.ini
              </label>
              <button
                type="button"
                onClick={handleExportAsMod}
                disabled={busy}
                className="ml-auto px-3.5 py-1.5 rounded bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-xs cursor-pointer disabled:opacity-50"
              >
                {busy ? 'Generando Mod...' : 'Exportar como Mod'}
              </button>
            </div>
            {modExportResult && (
              <div className="bg-emerald-950/30 border border-emerald-500/40 rounded p-2 text-[11px] text-emerald-200 font-mono">
                ✅ Mod listo: {modExportResult.mod_id} ({modExportResult.written_count} archivos) → {modExportResult.mod_path}
              </div>
            )}
          </div>

          {exportResult && (
            <div className="bg-emerald-950/30 border border-emerald-500/40 rounded-lg p-3.5 text-emerald-200 space-y-1">
              <p className="font-bold flex items-center gap-1.5">
                <CheckCircle2 className="w-4 h-4 text-emerald-400" /> ¡Exportación completada! ({exportResult.written_count}{' '}
                archivos escritos en la misión).
              </p>
              {exportResult.zip_package_path && (
                <p className="font-mono text-[11px]">Paquete AngelLoader: {exportResult.zip_package_path}</p>
              )}
            </div>
          )}
        </div>

        <div className="p-4 border-t border-slate-800 flex items-center justify-between">
          <div>
            {project.has_backup && (
              <button
                onClick={handleRollback}
                disabled={busy}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 border border-rose-500/30 text-xs font-medium cursor-pointer"
              >
                <RotateCcw className="w-3.5 h-3.5" /> Restaurar Inglés Original (Rollback)
              </button>
            )}
          </div>
          <div className="flex gap-2">
            <button
              onClick={onClose}
              className="px-3.5 py-2 rounded bg-slate-800 text-xs text-slate-300 cursor-pointer"
            >
              Cerrar
            </button>
            <button
              onClick={handleExport}
              disabled={busy}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs cursor-pointer disabled:opacity-50"
            >
              <Download className="w-4 h-4" />
              {busy ? 'Compilando...' : 'Aplicar Traducción a la Misión'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

/* ==================== 4. Error Log Viewer Modal ==================== */

export const LogsModal: React.FC<{
  open: boolean;
  onClose: () => void;
}> = ({ open, onClose }) => {
  const [logPath, setLogPath] = useState('');
  const [content, setContent] = useState('');

  const loadLogs = () => {
    api.getLogs().then((r) => {
      setLogPath(r.log_path);
      setContent(r.content);
    });
  };

  useEffect(() => {
    if (open) loadLogs();
  }, [open]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
      <div className="bg-[#131824] border border-slate-700 rounded-xl max-w-3xl w-full max-h-[82vh] flex flex-col shadow-2xl">
        <div className="p-4 border-b border-slate-800 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-bold text-rose-300">Log Persistente de Errores (errors.log)</h3>
            <p className="text-[11px] font-mono text-slate-400">{logPath}</p>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-200 cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>

        <pre className="flex-1 overflow-auto p-4 bg-[#090b10] text-[11px] font-mono text-slate-200 whitespace-pre-wrap">
          {content || 'Sin errores registrados todavía.'}
        </pre>

        <div className="p-3 border-t border-slate-800 flex items-center justify-between">
          <button
            onClick={() => api.clearLogs().then(loadLogs)}
            className="px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-300 cursor-pointer"
          >
            Limpiar log
          </button>
          <div className="flex gap-2">
            <button
              onClick={loadLogs}
              className="px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 text-xs text-sky-300 cursor-pointer"
            >
              Actualizar
            </button>
            <button
              onClick={onClose}
              className="px-3.5 py-1.5 rounded bg-amber-500 text-slate-950 font-semibold text-xs cursor-pointer"
            >
              Cerrar
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

/* ==================== 5. Opened & Exported Files Viewer Modal ==================== */

export const FilesModal: React.FC<{
  open: boolean;
  onClose: () => void;
  project: ProjectSummary;
  notify: (msg: string, kind?: 'success' | 'info' | 'error') => void;
}> = ({ open, onClose, project, notify }) => {
  const [data, setData] = useState<{
    folders: { label: string; path: string; exists: boolean }[];
    exported_zips: { name: string; path: string; size_bytes: number; exists: boolean }[];
    exported_fm_files: { rel_path: string; path: string; size_bytes: number; exists: boolean }[];
    opened_files: { category: string; rel_path: string; path: string; exists: boolean; size_bytes: number }[];
  } | null>(null);
  const [subTab, setSubTab] = useState<'exported' | 'opened'>('exported');
  const [filter, setFilter] = useState('');

  const loadFiles = () => {
    api
      .listProjectFiles(project.id)
      .then(setData)
      .catch((e) => notify(e.message, 'error'));
  };

  useEffect(() => {
    if (open) loadFiles();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, project.id]);

  if (!open) return null;

  const openPath = async (p: string, mode: 'reveal' | 'open') => {
    try {
      await api.openLocalPath(p, mode);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  };

  const fmtSize = (b: number) => (b >= 1024 * 1024 ? `${(b / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);

  return (
    <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
      <div className="bg-[#131824] border border-slate-700 rounded-xl max-w-4xl w-full max-h-[85vh] flex flex-col shadow-2xl">
        <div className="p-4 border-b border-slate-800 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-bold text-amber-300 flex items-center gap-2">
              <FolderOpen className="w-4 h-4" /> Archivos Abiertos y Exportados ({project.title})
            </h3>
            <p className="text-[11px] text-slate-400">
              Verificá qué archivos existen en disco y abrilos directo en Windows o en el Explorador.
            </p>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-200 cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-4 space-y-3 overflow-y-auto flex-1 text-xs">
          {/* Quick Folders */}
          {data && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
              {data.folders.map((f, idx) => (
                <div
                  key={idx}
                  className="bg-[#0e121b] border border-slate-800 rounded-lg p-3 flex flex-col justify-between gap-2"
                >
                  <div>
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-semibold text-slate-200">{f.label}</span>
                      <span
                        className={`text-[10px] px-1.5 py-0.5 rounded ${
                          f.exists ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-800 text-slate-500'
                        }`}
                      >
                        {f.exists ? 'Existe' : 'No creada'}
                      </span>
                    </div>
                    <p className="text-[10px] font-mono text-slate-500 break-all mt-1">{f.path}</p>
                  </div>
                  <button
                    disabled={!f.exists}
                    onClick={() => openPath(f.path, 'reveal')}
                    className="w-full py-1.5 rounded bg-slate-800 hover:bg-slate-700 text-amber-300 font-medium disabled:opacity-40 cursor-pointer"
                  >
                    Abrir carpeta
                  </button>
                </div>
              ))}
            </div>
          )}

          {/* Exported ZIP Packages */}
          {data && data.exported_zips.length > 0 && (
            <div className="bg-emerald-950/20 border border-emerald-500/30 rounded-lg p-3 space-y-2">
              <h4 className="font-bold text-emerald-300 flex items-center gap-1.5">
                <Archive className="w-3.5 h-3.5" /> Paquetes .7z / .ZIP [ES-AR] Exportados ({data.exported_zips.length})
              </h4>
              {data.exported_zips.map((z, i) => (
                <div key={i} className="flex items-center justify-between gap-2 bg-[#0b0e16] px-3 py-2 rounded">
                  <div className="min-w-0">
                    <span className="font-mono text-emerald-200 block truncate">{z.name}</span>
                    <span className="text-[10px] text-slate-500">{fmtSize(z.size_bytes)}</span>
                  </div>
                  <div className="flex gap-1.5 shrink-0">
                    <button
                      onClick={() => openPath(z.path, 'reveal')}
                      className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
                    >
                      Mostrar en carpeta
                    </button>
                    <button
                      onClick={() => openPath(z.path, 'open')}
                      className="px-2.5 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-300 cursor-pointer"
                    >
                      Abrir ZIP
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Tabs: Exported ES files vs Opened Source files */}
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <div className="flex gap-1.5">
              <button
                onClick={() => setSubTab('exported')}
                className={`px-3 py-1.5 rounded font-semibold cursor-pointer ${
                  subTab === 'exported'
                    ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                    : 'bg-slate-800 text-slate-400'
                }`}
              >
                Exportados en la FM ({data?.exported_fm_files.length ?? 0})
              </button>
              <button
                onClick={() => setSubTab('opened')}
                className={`px-3 py-1.5 rounded font-semibold cursor-pointer ${
                  subTab === 'opened'
                    ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                    : 'bg-slate-800 text-slate-400'
                }`}
              >
                Archivos Abiertos de la FM ({data?.opened_files.length ?? 0})
              </button>
            </div>
            <input
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder="Filtrar por nombre..."
              className="bg-[#0b0d13] border border-slate-700 rounded px-2.5 py-1 text-xs w-56 outline-none"
            />
          </div>

          <div className="bg-[#0b0e16] border border-slate-800 rounded-lg divide-y divide-slate-800/70 max-h-[260px] overflow-y-auto">
            {subTab === 'exported' ? (
              data && data.exported_fm_files.length > 0 ? (
                data.exported_fm_files
                  .filter((f) => !filter.trim() || f.rel_path.toLowerCase().includes(filter.toLowerCase()))
                  .map((f, idx) => (
                    <div key={idx} className="px-3 py-2 flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <span className="font-mono text-emerald-300 truncate block">{f.rel_path}</span>
                        <span className="text-[10px] text-slate-500">{fmtSize(f.size_bytes)}</span>
                      </div>
                      <div className="flex gap-1.5 shrink-0">
                        <button
                          onClick={() => openPath(f.path, 'open')}
                          className="px-2.5 py-1 rounded bg-sky-500/20 hover:bg-sky-500/30 text-sky-300 cursor-pointer"
                        >
                          Abrir
                        </button>
                        <button
                          onClick={() => openPath(f.path, 'reveal')}
                          className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
                        >
                          Carpeta
                        </button>
                      </div>
                    </div>
                  ))
              ) : (
                <div className="p-6 text-center text-slate-500">
                  Todavía no hay archivos exportados en las subcarpetas <code>spanish/</code> de esta misión. Usá{' '}
                  <strong>Exportar al Juego</strong> cuando quieras generarlos.
                </div>
              )
            ) : (
              data?.opened_files
                .filter((f) => !filter.trim() || f.rel_path.toLowerCase().includes(filter.toLowerCase()))
                .map((f, idx) => (
                  <div key={idx} className="px-3 py-2 flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <span className="font-mono text-slate-200 truncate block">{f.rel_path}</span>
                      <span className="text-[10px] text-slate-500">
                        {f.category} • {f.exists ? fmtSize(f.size_bytes) : 'No encontrado en disco'}
                      </span>
                    </div>
                    <div className="flex gap-1.5 shrink-0">
                      <button
                        disabled={!f.exists}
                        onClick={() => openPath(f.path, 'open')}
                        className="px-2.5 py-1 rounded bg-sky-500/20 hover:bg-sky-500/30 text-sky-300 disabled:opacity-40 cursor-pointer"
                      >
                        Abrir
                      </button>
                      <button
                        disabled={!f.exists}
                        onClick={() => openPath(f.path, 'reveal')}
                        className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 disabled:opacity-40 cursor-pointer"
                      >
                        Carpeta
                      </button>
                    </div>
                  </div>
                ))
            )}
          </div>
        </div>

        <div className="p-3 border-t border-slate-800 flex items-center justify-between">
          <button
            onClick={loadFiles}
            className="px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 text-xs text-sky-300 cursor-pointer"
          >
            Re-verificar en disco
          </button>
          <button
            onClick={onClose}
            className="px-4 py-1.5 rounded bg-amber-500 text-slate-950 font-semibold text-xs cursor-pointer"
          >
            Cerrar
          </button>
        </div>
      </div>
    </div>
  );
};

/* ==================== 6. Removed ModsModal (replaced by auto-sync) ==================== */
