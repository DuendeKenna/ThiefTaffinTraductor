import React, { useEffect, useState } from 'react';
import {
  ArrowUpCircle,
  BookMarked,
  BrainCircuit,
  Download,
  Edit3,
  ExternalLink,
  Film,
  Flag,
  FolderOpen,
  Languages,
  Loader2,
  RefreshCw,
  Replace,
  ScrollText,
  Settings,
  X,
} from 'lucide-react';
import { api } from './api';
import { AngelLoaderWorkspace } from './components/AngelLoaderWorkspace';
import { EditorWorkspace } from './components/EditorWorkspace';
import { LoreCorpusWorkspace } from './components/LoreCorpusWorkspace';
import { MediaWorkspace } from './components/MediaWorkspace';
import { ExportModal, FilesModal, LogsModal, SettingsModal } from './components/Modals';
import { ReplaceWorkspace } from './components/ReplaceWorkspace';
import { StyleMemoryWorkspace } from './components/StyleMemoryWorkspace';
import type { AppUpdateInfo, BaseGameEntry, BootstrapResponse, DiscoveredFM, GlossaryTerm, ProjectSummary, ReplacementRule } from './types';

type TabId = 'editor' | 'replace' | 'media' | 'lore' | 'style' | 'angelloader';

export const App: React.FC = () => {
  const [boot, setBoot] = useState<BootstrapResponse | null>(null);
  const [activeProject, setActiveProject] = useState<ProjectSummary | null>(null);
  const [activeTab, setActiveTab] = useState<TabId>('editor');

  // Modals & project discovery
  const [baseGames, setBaseGames] = useState<BaseGameEntry[]>([]);
  const [discoveredFms, setDiscoveredFms] = useState<DiscoveredFM[]>([]);
  const [angelloaderFound, setAngelloaderFound] = useState(true);
  const [switchingProject, setSwitchingProject] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [showExport, setShowExport] = useState(false);
  const [showFiles, setShowFiles] = useState(false);
  const [showLogs, setShowLogs] = useState(false);
  const [quickGlossaryTermEn, setQuickGlossaryTermEn] = useState('');
  const [updateInfo, setUpdateInfo] = useState<AppUpdateInfo | null>(null);
  const [showUpdateModal, setShowUpdateModal] = useState(false);
  const [checkingUpdate, setCheckingUpdate] = useState(false);
  const [installingUpdate, setInstallingUpdate] = useState(false);

  // Replacement dictionary & Glossary state shared across tabs
  const [replacementRules, setReplacementRules] = useState<ReplacementRule[]>([]);
  const [glossaryTerms, setGlossaryTerms] = useState<GlossaryTerm[]>([]);
  const [editingReplaceRule, setEditingReplaceRule] = useState<ReplacementRule | null>(null);
  const [pendingReplaceFind, setPendingReplaceFind] = useState('');

  // Toast notification
  const [toast, setToast] = useState<{ msg: string; kind: 'success' | 'info' | 'error' } | null>(null);

  const notify = (msg: string, kind: 'success' | 'info' | 'error' = 'info') => {
    setToast({ msg, kind });
    setTimeout(() => {
      setToast((cur) => (cur?.msg === msg ? null : cur));
    }, 4200);
  };

  const loadBootstrap = async () => {
    try {
      const [data, repRes, discRes, glosRes] = await Promise.all([
        api.bootstrap(),
        api.listReplacements(),
        api.discoverFMs(),
        api.listGlossary(),
      ]);
      setBoot(data);
      setReplacementRules(repRes.rules);
      setGlossaryTerms(glosRes.terms || []);
      const fmsList = discRes.fms || [];
      const alFound = discRes.angelloader_found ?? true;
      setBaseGames(discRes.base_games || []);
      setDiscoveredFms(fmsList);
      setAngelloaderFound(alFound);
      if (data.projects.length > 0) {
        const validProjects = alFound
          ? data.projects.filter(
              (p) => p.project_kind === 'base_game' || fmsList.some((f) => f.path === p.fm_path)
            )
          : data.projects;
        const fallback = validProjects[0] || null;
        setActiveProject((prev) => {
          if (!prev) return fallback;
          return validProjects.find((p) => p.id === prev.id) || fallback;
        });
      }
    } catch (err: any) {
      notify(err.message || 'Error conectando con el servidor local', 'error');
    }
  };

  const handleSelectProjectKey = async (val: string) => {
    if (!boot || !val) return;
    if (val === 'action:locate-angelloader') {
      setShowSettings(true);
      return;
    }
    if (val.startsWith('proj:')) {
      const pid = Number(val.slice(5));
      const found = boot.projects.find((p) => p.id === pid);
      if (found) setActiveProject(found);
      return;
    }
    if (val.startsWith('base:')) {
      const game = val.slice(5) as 'T1' | 'T2';
      const bg = baseGames.find((b) => b.game === game);
      if (bg?.imported_project_id) {
        const found = boot.projects.find((p) => p.id === bg.imported_project_id);
        if (found) {
          setActiveProject(found);
          return;
        }
      }
      setSwitchingProject(true);
      try {
        const res = await api.importBaseGame(game);
        setActiveProject(res.project);
        await loadBootstrap();
        notify(`"${res.project.title}" cargado.`, 'success');
      } catch (err: any) {
        notify(err.message, 'error');
      } finally {
        setSwitchingProject(false);
      }
      return;
    }
    if (val.startsWith('fm:')) {
      const fmPath = val.slice(3);
      const fm = discoveredFms.find((f) => f.path === fmPath);
      if (!fm) return;
      if (fm.imported_project_id) {
        const found = boot.projects.find((p) => p.id === fm.imported_project_id);
        if (found) {
          setActiveProject(found);
          return;
        }
      }
      setSwitchingProject(true);
      try {
        const res = await api.importFM(fm.path, fm.archive_path, fm.game);
        setActiveProject(res.project);
        await loadBootstrap();
        notify(`Misión "${res.project.title}" cargada e indexada.`, 'success');
      } catch (err: any) {
        notify(err.message, 'error');
      } finally {
        setSwitchingProject(false);
      }
    }
  };

  const handleReloadActiveProject = async () => {
    if (!activeProject) return;
    setSwitchingProject(true);
    try {
      const res =
        activeProject.project_kind === 'base_game'
          ? await api.importBaseGame(activeProject.game)
          : await api.importFM(activeProject.fm_path, activeProject.archive_path, activeProject.game);
      setActiveProject(res.project);
      await loadBootstrap();
      notify(`"${res.project.title}" re-escaneado desde disco.`, 'success');
    } catch (err: any) {
      notify(err.message, 'error');
    } finally {
      setSwitchingProject(false);
    }
  };

  const checkUpdates = async (silent = false) => {
    setCheckingUpdate(true);
    try {
      const info = await api.checkAppUpdate();
      setUpdateInfo(info);
      if (info.update_available && !silent) {
        notify(`¡Nueva versión disponible: v${info.latest_version}!`, 'info');
      } else if (!info.update_available && !silent) {
        notify(
          info.error ? info.error : `Estás usando la última versión (v${info.current_version}).`,
          info.error ? 'error' : 'success'
        );
      }
    } catch (err: any) {
      if (!silent) notify(err.message || 'No se pudo comprobar actualizaciones', 'error');
    } finally {
      setCheckingUpdate(false);
    }
  };

  const handleInstallUpdate = async () => {
    setInstallingUpdate(true);
    try {
      const res = await api.installAppUpdate();
      notify(res.message, 'success');
      if (res.restarting) {
        setTimeout(() => {
          window.location.reload();
        }, 4500);
      } else {
        setInstallingUpdate(false);
      }
    } catch (err: any) {
      setInstallingUpdate(false);
      notify(err.message || 'Error al instalar la actualización', 'error');
    }
  };

  useEffect(() => {
    loadBootstrap();
    checkUpdates(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const refreshActiveProject = async () => {
    if (!activeProject) return;
    const fresh = await api.getProject(activeProject.id);
    setActiveProject(fresh);
    setBoot((prev) =>
      prev
        ? {
            ...prev,
            projects: prev.projects.map((p) => (p.id === fresh.id ? fresh : p)),
          }
        : prev
    );
  };

  const handleQuickAddGlossary = (termEn: string) => {
    setQuickGlossaryTermEn(termEn);
    setActiveTab('lore');
  };

  if (!boot) {
    return (
      <div className="min-h-screen bg-[#0b0d12] flex items-center justify-center text-sm text-amber-300">
        Iniciando Keeper&apos;s Desk — Indexando corpus de Thief 1 &amp; Thief 2...
      </div>
    );
  }

  const stats = activeProject?.stats;

  return (
    <div className="min-h-screen bg-[#0b0d12] text-slate-100 flex flex-col">
      {/* Top Studio Header */}
      <header className="h-16 bg-[#10141f] border-b border-slate-800 px-4 flex items-center justify-between gap-4 shrink-0">
        {/* Brand + Active Project Selector */}
        <div className="flex items-center gap-3 min-w-0">
          <div className="w-9 h-9 rounded-lg bg-gradient-to-br from-amber-500/30 to-amber-700/20 border border-amber-500/40 flex items-center justify-center shrink-0">
            <ScrollText className="w-5 h-5 text-amber-300" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <select
                disabled={switchingProject}
                value={
                  activeProject
                    ? activeProject.project_kind === 'base_game'
                      ? `base:${activeProject.game}`
                      : discoveredFms.some((f) => f.path === activeProject.fm_path)
                      ? `fm:${activeProject.fm_path}`
                      : `proj:${activeProject.id}`
                    : ''
                }
                onChange={(e) => handleSelectProjectKey(e.target.value)}
                className="bg-[#0b0d13] border border-slate-700/80 rounded px-2.5 py-1 text-sm font-semibold text-slate-100 outline-none max-w-[320px] truncate cursor-pointer"
              >
                {!activeProject && (
                  <option value="" className="bg-[#131824] text-slate-400">
                    Seleccioná juego o Fan Mission...
                  </option>
                )}
                {!angelloaderFound && (
                  <option value="action:locate-angelloader" className="bg-[#131824] text-amber-300 font-semibold">
                    📁 Ubicar AngelLoader...
                  </option>
                )}
                {baseGames.length > 0 && (
                  <optgroup label="Juegos Originales" className="bg-[#131824] text-emerald-300">
                    {baseGames.map((bg) => (
                      <option key={bg.slug} value={`base:${bg.game}`} className="bg-[#131824] text-slate-100">
                        [{bg.game}] {bg.title}
                      </option>
                    ))}
                  </optgroup>
                )}
                {discoveredFms.length > 0 && (
                  <optgroup label="Fan Missions (AngelLoader)" className="bg-[#131824] text-amber-300">
                    {discoveredFms.map((fm) => (
                      <option key={fm.path} value={`fm:${fm.path}`} className="bg-[#131824] text-slate-100">
                        [{fm.game}] {fm.name}
                      </option>
                    ))}
                  </optgroup>
                )}
                {!angelloaderFound &&
                  boot.projects
                    .filter(
                      (p) =>
                        p.project_kind !== 'base_game' && !discoveredFms.some((f) => f.path === p.fm_path)
                    )
                    .map((p) => (
                      <option key={p.id} value={`proj:${p.id}`} className="bg-[#131824] text-slate-100">
                        [{p.game}] {p.title}
                      </option>
                    ))}
              </select>

              {activeProject && (
                <button
                  onClick={handleReloadActiveProject}
                  disabled={switchingProject}
                  title="Recargar / re-escanear archivos desde disco"
                  className="p-1 rounded bg-slate-800 hover:bg-slate-700 text-amber-300 border border-slate-700 cursor-pointer disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${switchingProject ? 'animate-spin' : ''}`} />
                </button>
              )}
            </div>
          </div>
        </div>

        {/* Center Workspace Navigation Tabs */}
        <nav className="flex items-center gap-1 bg-[#0b0d13] p-1 rounded-lg border border-slate-800">
          <button
            onClick={() => setActiveTab('editor')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition cursor-pointer ${
              activeTab === 'editor'
                ? 'bg-amber-500/20 text-amber-300 border border-amber-500/35'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Edit3 className="w-3.5 h-3.5" />
            Mesa de Edición
            {stats && stats.needs_review > 0 && (
              <span className="ml-1 px-1.5 py-0.2 rounded-full text-[10px] bg-amber-500 text-slate-950 font-bold">
                {stats.needs_review}
              </span>
            )}
          </button>

          <button
            onClick={() => {
              setEditingReplaceRule(null);
              setPendingReplaceFind('');
              setActiveTab('replace');
            }}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition cursor-pointer ${
              activeTab === 'replace'
                ? 'bg-teal-500/20 text-teal-300 border border-teal-500/35'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Replace className="w-3.5 h-3.5" />
            Reemplazar ({replacementRules.filter((r) => r.enabled).length})
          </button>

          <button
            onClick={() => setActiveTab('media')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition cursor-pointer ${
              activeTab === 'media'
                ? 'bg-amber-500/20 text-amber-300 border border-amber-500/35'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Film className="w-3.5 h-3.5" />
            Diálogos &amp; Video
          </button>

          <button
            onClick={() => setActiveTab('lore')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition cursor-pointer ${
              activeTab === 'lore'
                ? 'bg-amber-500/20 text-amber-300 border border-amber-500/35'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <BookMarked className="w-3.5 h-3.5" />
            Glosario Lore ({boot.counts.glossary})
          </button>

          <button
            onClick={() => setActiveTab('style')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition cursor-pointer ${
              activeTab === 'style'
                ? 'bg-amber-500/20 text-amber-300 border border-amber-500/35'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <BrainCircuit className="w-3.5 h-3.5" />
            Estilo Argentino
          </button>

          <button
            onClick={() => setActiveTab('angelloader')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition cursor-pointer ${
              activeTab === 'angelloader'
                ? 'bg-sky-500/20 text-sky-300 border border-sky-500/35'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Languages className="w-3.5 h-3.5" />
            AngelLoader ES
          </button>
        </nav>

        {/* Right Progress + Export + API Settings */}
        <div className="flex items-center gap-2.5 shrink-0">
          {stats && (
            <div className="hidden xl:flex items-center gap-2 text-[11px] bg-[#0b0d13] border border-slate-800 px-3 py-1.5 rounded-md">
              <span className="text-slate-400">Pendientes: <strong className="text-slate-200">{stats.pending}</strong></span>
              <span className="text-slate-600">•</span>
              <span className="text-amber-300 flex items-center gap-1">
                <Flag className="w-3 h-3" /> A VER: <strong>{stats.needs_review}</strong>
              </span>
              <span className="text-slate-600">•</span>
              <span className="text-emerald-300">Listos: <strong>{stats.approved + stats.ai_draft}</strong></span>
            </div>
          )}

          {activeProject && (
            <>
              <button
                onClick={() => setShowFiles(true)}
                title="Ver y abrir archivos abiertos y exportados en Windows"
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-medium bg-slate-800/80 hover:bg-slate-700 text-amber-300 border border-slate-700 cursor-pointer"
              >
                <FolderOpen className="w-3.5 h-3.5" />
                Archivos
              </button>
              <button
                onClick={() => setShowExport(true)}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md text-xs font-bold bg-emerald-500 hover:bg-emerald-400 text-slate-950 cursor-pointer"
              >
                <Download className="w-3.5 h-3.5" />
                Exportar al Juego
              </button>
            </>
          )}

          {updateInfo?.update_available && (
            <button
              onClick={() => setShowUpdateModal(true)}
              title={`Nueva versión v${updateInfo.latest_version} disponible en GitHub`}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-bold bg-amber-500 hover:bg-amber-400 text-slate-950 animate-pulse cursor-pointer"
            >
              <ArrowUpCircle className="w-3.5 h-3.5" />
              Actualizar v{updateInfo.latest_version}
            </button>
          )}

          <button
            onClick={() => {
              setShowUpdateModal(true);
              checkUpdates(true);
            }}
            title="Ver versión actual y buscar actualizaciones en GitHub"
            className="px-2 py-1.5 rounded-md text-[11px] font-mono bg-slate-800/80 hover:bg-slate-700 text-slate-300 border border-slate-700 cursor-pointer"
          >
            v{updateInfo?.current_version || '0.1.0-alpha.1'}
          </button>

          <a
            href={updateInfo?.repo_url || 'https://github.com/DuendeKenna/ThiefTaffinTraductor'}
            target="_blank"
            rel="noreferrer"
            title="Abrir repositorio del proyecto en GitHub"
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md text-xs font-medium bg-slate-800/80 hover:bg-slate-700 text-sky-300 border border-slate-700"
          >
            GitHub
            <ExternalLink className="w-3 h-3" />
          </a>

          <button
            onClick={() => setShowLogs(true)}
            title="Ver archivo data/errors.log"
            className="px-2.5 py-1.5 rounded-md text-xs font-medium bg-slate-800/80 hover:bg-slate-700 text-slate-300 border border-slate-700 cursor-pointer"
          >
            Logs
          </button>

          <button
            onClick={() => setShowSettings(true)}
            title={
              (boot.settings.translation_engine || 'gemini') !== 'gemini'
                ? 'Configuración (Motor Local / Carpetas)'
                : boot.settings.has_api_key
                ? 'Configuración y API Gemini OK'
                : 'Configurar API Key o Motor Local'
            }
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium border cursor-pointer ${
              (boot.settings.translation_engine || 'gemini') !== 'gemini' || boot.settings.has_api_key
                ? 'bg-slate-800/80 hover:bg-slate-700 text-slate-200 border-slate-700'
                : 'bg-rose-500/20 text-rose-200 border-rose-500/40 animate-pulse'
            }`}
          >
            <Settings className="w-3.5 h-3.5 text-amber-300" />
            Config
          </button>
        </div>
      </header>

      {/* Active Workspace Body */}
      <main className="flex-1 min-h-0">
        {activeTab === 'editor' && activeProject && (
          <EditorWorkspace
            projectId={activeProject.id}
            registers={boot.registers}
            replacementRules={replacementRules}
            glossaryTerms={glossaryTerms}
            hasApiKey={boot.settings.has_api_key}
            translationEngine={boot.settings.translation_engine || 'gemini'}
            onProjectMutated={refreshActiveProject}
            onGlossaryMutated={() => api.listGlossary().then((r) => setGlossaryTerms(r.terms || [])).catch(() => {})}
            onOpenSettings={() => setShowSettings(true)}
            onQuickAddGlossary={handleQuickAddGlossary}
            onOpenReplaceForWord={(word) => {
              setEditingReplaceRule(null);
              setPendingReplaceFind(word);
              setActiveTab('replace');
            }}
            onEditReplacementRule={(rule) => {
              setPendingReplaceFind('');
              setEditingReplaceRule(rule);
              setActiveTab('replace');
            }}
            onReplacementRulesChanged={setReplacementRules}
            notify={notify}
          />
        )}
        {activeTab === 'replace' && (
          <ReplaceWorkspace
            projectId={activeProject?.id ?? null}
            rules={replacementRules}
            initialEditRule={editingReplaceRule}
            initialFindText={pendingReplaceFind}
            onRulesChanged={setReplacementRules}
            onProjectMutated={refreshActiveProject}
            notify={notify}
          />
        )}
        {activeTab === 'media' && activeProject && (
          <MediaWorkspace
            projectId={activeProject.id}
            hasApiKey={boot.settings.has_api_key}
            translationEngine={boot.settings.translation_engine}
            onOpenSettings={() => setShowSettings(true)}
            notify={notify}
          />
        )}
        {activeTab === 'lore' && (
          <LoreCorpusWorkspace
            initialTermEn={quickGlossaryTermEn}
            onGlossaryUpdated={() => {
              refreshActiveProject();
              api.listGlossary().then((r) => setGlossaryTerms(r.terms || [])).catch(() => {});
            }}
            notify={notify}
          />
        )}
        {activeTab === 'style' && (
          <StyleMemoryWorkspace
            hasApiKey={boot.settings.has_api_key}
            onOpenSettings={() => setShowSettings(true)}
            notify={notify}
          />
        )}
        {activeTab === 'angelloader' && (
          <AngelLoaderWorkspace
            hasApiKey={boot.settings.has_api_key}
            translationEngine={boot.settings.translation_engine || 'gemini'}
            onOpenSettings={() => setShowSettings(true)}
            notify={notify}
          />
        )}
      </main>

      {/* Modals */}
      <SettingsModal
        open={showSettings}
        onClose={() => setShowSettings(false)}
        initialMxpackPath={boot.settings.mxpack_path}
        initialAngelloaderDir={boot.settings.angelloader_dir || ''}
        initialThief1Dir={boot.settings.thief1_dir || ''}
        initialThief2Dir={boot.settings.thief2_dir || ''}
        initialModel={boot.settings.gemini_model}
        initialEngine={boot.settings.translation_engine || 'gemini'}
        initialLocalModelId={boot.settings.local_model_id || 'nllb-600m'}
        initialSourceLang={boot.settings.source_lang || 'eng_Latn'}
        initialTargetLang={boot.settings.target_lang || 'spa_Latn_AR'}
        keyPreview={boot.settings.gemini_api_key_preview}
        onSaved={loadBootstrap}
        notify={notify}
      />

      {activeProject && (
        <>
          <ExportModal
            open={showExport}
            onClose={() => setShowExport(false)}
            project={activeProject}
            onMutated={(proj) => setActiveProject(proj)}
            notify={notify}
          />
          <FilesModal
            open={showFiles}
            onClose={() => setShowFiles(false)}
            project={activeProject}
            notify={notify}
          />
        </>
      )}

      <LogsModal open={showLogs} onClose={() => setShowLogs(false)} />

      {/* App Update Modal */}
      {showUpdateModal && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="bg-[#131824] border border-slate-700 rounded-xl max-w-lg w-full p-5 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-amber-300 flex items-center gap-2">
                <ArrowUpCircle className="w-4 h-4" /> Actualizaciones de ThiefTaffinTraductor (GitHub)
              </h3>
              <button
                onClick={() => setShowUpdateModal(false)}
                className="text-slate-400 hover:text-slate-200 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="bg-[#0b0d13] border border-slate-800 rounded-lg p-3 space-y-1.5 text-xs">
              <div className="flex justify-between">
                <span className="text-slate-400">Versión instalada:</span>
                <code className="text-slate-200">v{updateInfo?.current_version || '0.1.0-alpha.1'}</code>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Última en GitHub:</span>
                <code className={updateInfo?.update_available ? 'text-emerald-300 font-bold' : 'text-slate-200'}>
                  v{updateInfo?.latest_version || updateInfo?.current_version || '0.1.0-alpha.1'}
                </code>
              </div>
              {updateInfo?.error && (
                <p className="text-rose-300 pt-1">{updateInfo.error}</p>
              )}
              {!updateInfo?.error && !updateInfo?.update_available && (
                <p className="text-emerald-300 pt-1">
                  Tenés la última versión publicada disponible.
                </p>
              )}
              {updateInfo?.update_available && (
                <p className="text-amber-300 pt-1 font-medium">
                  Hay una nueva versión disponible ({updateInfo.release_name || `v${updateInfo.latest_version}`}).
                </p>
              )}
            </div>

            {updateInfo?.release_notes && (
              <div className="bg-[#0b0d13] border border-slate-800 rounded-lg p-3 max-h-48 overflow-y-auto text-xs text-slate-300 whitespace-pre-wrap font-mono">
                {updateInfo.release_notes}
              </div>
            )}

            <div className="flex items-center justify-between gap-2 flex-wrap pt-1">
              <div className="flex items-center gap-2">
                <button
                  onClick={() => checkUpdates(false)}
                  disabled={checkingUpdate || installingUpdate}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs cursor-pointer disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${checkingUpdate ? 'animate-spin' : ''}`} />
                  Buscar ahora
                </button>
                <a
                  href={updateInfo?.release_url || 'https://github.com/DuendeKenna/ThiefTaffinTraductor/releases'}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 text-sky-300 border border-slate-700 text-xs"
                >
                  Ver en GitHub <ExternalLink className="w-3 h-3" />
                </a>
              </div>

              {updateInfo?.update_available && (
                <button
                  onClick={handleInstallUpdate}
                  disabled={installingUpdate}
                  className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs cursor-pointer disabled:opacity-50"
                >
                  {installingUpdate ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" /> Actualizando y reiniciando...
                    </>
                  ) : (
                    <>
                      <ArrowUpCircle className="w-3.5 h-3.5" /> Actualizar ahora
                    </>
                  )}
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Toast Banner */}
      {toast && (
        <div
          className={`fixed bottom-4 right-4 z-50 px-4 py-2.5 rounded-lg shadow-xl border text-xs font-medium transition ${
            toast.kind === 'error'
              ? 'bg-rose-950 border-rose-500/50 text-rose-200'
              : toast.kind === 'success'
              ? 'bg-emerald-950 border-emerald-500/50 text-emerald-200'
              : 'bg-slate-900 border-amber-500/40 text-amber-200'
          }`}
        >
          {toast.msg}
        </div>
      )}
    </div>
  );
};

export default App;
