import type {
  AngelLoaderI18nEntry,
  AngelLoaderI18nState,
  AppUpdateInfo,
  BaseGameEntry,
  BootstrapResponse,
  CorpusHit,
  CorrectionItem,
  DiscoveredFM,
  GlossaryTerm,
  LanguageOption,
  MediaAsset,
  MediaCue,
  ModelsCatalogState,
  ProjectSummary,
  ReplacementRule,
  ReviewFlag,
  Segment,
  TranslationModsState,
  ValidationIssue,
} from './types';

async function requestJson<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(options?.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    let detail = `Error HTTP ${res.status}`;
    try {
      const body = await res.json();
      detail = body.detail || body.error || detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  bootstrap: () => requestJson<BootstrapResponse>('/api/bootstrap'),

  saveSettings: (payload: Record<string, string>) =>
    requestJson<{ ok: boolean; has_api_key: boolean; gemini_model: string; mxpack_path: string }>(
      '/api/settings',
      { method: 'POST', body: JSON.stringify(payload) }
    ),

  testGemini: (apiKey: string, model: string) =>
    requestJson<{ ok: boolean; model?: string; reply?: string; error?: string }>(
      '/api/settings/test-gemini',
      { method: 'POST', body: JSON.stringify({ api_key: apiKey, model }) }
    ),

  listModels: () => requestJson<ModelsCatalogState>('/api/models'),

  downloadModel: (modelId: string) =>
    requestJson<{ ok: boolean; started?: boolean; already_running?: boolean }>(
      `/api/models/${encodeURIComponent(modelId)}/download`,
      { method: 'POST' }
    ),

  deleteModel: (modelId: string) =>
    requestJson<{ ok: boolean }>(`/api/models/${encodeURIComponent(modelId)}`, {
      method: 'DELETE',
    }),

  discoverFMs: () =>
    requestJson<{ angelloader_found?: boolean; base_games: BaseGameEntry[]; fms: DiscoveredFM[] }>(
      '/api/fms/discover'
    ),

  importBaseGame: (game: 'T1' | 'T2') =>
    requestJson<{ ok: boolean; project: ProjectSummary }>(
      `/api/projects/import-base-game?game=${encodeURIComponent(game)}`,
      { method: 'POST' }
    ),

  importFM: (fmPath: string, archivePath: string, game: string) =>
    requestJson<{ ok: boolean; project: ProjectSummary }>('/api/projects/import', {
      method: 'POST',
      body: JSON.stringify({ fm_path: fmPath, archive_path: archivePath, game }),
    }),

  getProject: (projectId: number) => requestJson<ProjectSummary>(`/api/projects/${projectId}`),

  listSegments: (
    projectId: number,
    params: {
      category?: string;
      status?: string;
      only_needs_review?: boolean;
      hide_base_matches?: boolean;
      search?: string;
      file_rel_path?: string;
    }
  ) => {
    const q = new URLSearchParams();
    if (params.category) q.set('category', params.category);
    if (params.status) q.set('status', params.status);
    if (params.only_needs_review) q.set('only_needs_review', 'true');
    if (params.hide_base_matches) q.set('hide_base_matches', 'true');
    if (params.search) q.set('search', params.search);
    if (params.file_rel_path) q.set('file_rel_path', params.file_rel_path);
    return requestJson<{ segments: Segment[] }>(`/api/projects/${projectId}/segments?${q.toString()}`);
  },

  updateSegment: (
    segmentId: number,
    payload: {
      target_es: string;
      status: string;
      needs_review: boolean;
      review_flags?: ReviewFlag[];
      translator_note?: string;
      register_hint?: string;
      record_learning?: boolean;
      propagate_template?: boolean;
    }
  ) =>
    requestJson<{
      ok: boolean;
      segment: Segment;
      learned_correction: boolean;
      propagated_siblings: number;
    }>(`/api/segments/${segmentId}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  toggleReview: (
    segmentId: number,
    payload: {
      needs_review: boolean;
      flagged_term_en?: string;
      flagged_term_es?: string;
      reason?: string;
    }
  ) =>
    requestJson<{ ok: boolean; needs_review: boolean; status: string; review_flags: ReviewFlag[] }>(
      `/api/segments/${segmentId}/toggle-review`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),

  propagateTerm: (
    projectId: number,
    payload: {
      find_es?: string;
      replace_es: string;
      term_en_for_glossary?: string;
      save_to_glossary?: boolean;
    }
  ) =>
    requestJson<{ ok: boolean; updated_segments: number; flagged_segments?: number; matched_en_segments?: number }>(
      `/api/projects/${projectId}/propagate-term`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),

  resolveLocal: (projectId: number, category = '') =>
    requestJson<{
      ok: boolean;
      resolved_count: number;
      flagged_review: number;
      propagated_templates: number;
      project: ProjectSummary;
    }>(`/api/projects/${projectId}/resolve-local?category=${encodeURIComponent(category)}`, {
      method: 'POST',
    }),

  auditArgento: (projectId: number, category = '') =>
    requestJson<{
      ok: boolean;
      scanned_count: number;
      flagged_segments: number;
      total_flags: number;
      resolved_previous: number;
      project: ProjectSummary;
    }>(`/api/projects/${projectId}/audit-argento?category=${encodeURIComponent(category)}`, {
      method: 'POST',
    }),

  translateBatch: (
    projectId: number,
    payload: {
      segment_ids?: number[];
      category?: string;
      only_pending?: boolean;
      max_segments?: number;
    }
  ) =>
    requestJson<{
      ok: boolean;
      local_resolved?: number;
      translated_count: number;
      propagated_templates: number;
      needs_review_count: number;
      model_used: string;
      project: ProjectSummary;
    }>(`/api/projects/${projectId}/translate`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getLogs: () => requestJson<{ log_path: string; content: string }>('/api/logs'),
  clearLogs: () => requestJson<{ ok: boolean }>('/api/logs', { method: 'DELETE' }),

  listMedia: (projectId: number, includeBarks = false) =>
    requestJson<{ media: MediaAsset[]; bark_bank_count: number }>(
      `/api/projects/${projectId}/media?include_barks=${includeBarks}`
    ),

  rescanMedia: (projectId: number) =>
    requestJson<{ ok: boolean }>(`/api/projects/${projectId}/media/rescan`, { method: 'POST' }),

  getMediaCacheStats: () =>
    requestJson<{ file_count: number; total_bytes: number; cache_dir: string }>('/api/media-cache/stats'),

  clearMediaCache: () =>
    requestJson<{ ok: boolean; deleted_files: number; freed_bytes: number }>('/api/media-cache', {
      method: 'DELETE',
    }),

  transcribeMedia: (projectId: number, mediaId: number) =>
    requestJson<{ ok: boolean; media: MediaAsset }>(
      `/api/projects/${projectId}/media/${mediaId}/transcribe`,
      { method: 'POST' }
    ),

  translateMediaCues: (projectId: number, mediaId: number, cues?: MediaCue[]) =>
    requestJson<{ ok: boolean; cues: MediaCue[]; model_used: string }>(
      `/api/projects/${projectId}/media/${mediaId}/translate-cues`,
      {
        method: 'POST',
        body: JSON.stringify({ cues }),
      }
    ),

  saveMediaCues: (
    projectId: number,
    mediaId: number,
    payload: { speaker_hint: string; cues: MediaCue[]; status: string }
  ) =>
    requestJson<{ ok: boolean }>(`/api/projects/${projectId}/media/${mediaId}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  listGlossary: (search = '') =>
    requestJson<{ terms: GlossaryTerm[] }>(`/api/glossary?search=${encodeURIComponent(search)}`),

  upsertGlossary: (term: Partial<GlossaryTerm> & { term_en: string; term_es: string }) =>
    requestJson<{ ok: boolean; updated_segments: number }>('/api/glossary', {
      method: 'POST',
      body: JSON.stringify(term),
    }),

  deleteGlossary: (id: number) =>
    requestJson<{ ok: boolean }>(`/api/glossary/${id}`, { method: 'DELETE' }),

  listReplacements: () => requestJson<{ rules: ReplacementRule[] }>('/api/replacements'),

  upsertReplacement: (payload: {
    id?: number;
    find_text: string;
    replace_text: string;
    match_whole_word?: boolean;
    case_sensitive?: boolean;
    preserve_case?: boolean;
    is_regex?: boolean;
    scope_category?: string;
    enabled?: boolean;
    notes?: string;
  }) =>
    requestJson<{ ok: boolean; rules: ReplacementRule[] }>('/api/replacements', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  deleteReplacement: (id: number) =>
    requestJson<{ ok: boolean; rules: ReplacementRule[] }>(`/api/replacements/${id}`, {
      method: 'DELETE',
    }),

  applyReplacementsToProject: (projectId: number) =>
    requestJson<{
      ok: boolean;
      updated_segments: number;
      updated_media: number;
      project: ProjectSummary;
    }>(`/api/projects/${projectId}/apply-replacements`, { method: 'POST' }),

  searchCorpus: (q: string, game = '', category = '') =>
    requestJson<{ results: CorpusHit[] }>(
      `/api/corpus/search?q=${encodeURIComponent(q)}&game=${game}&category=${category}&limit=40`
    ),

  getStyleMemory: () =>
    requestJson<{ style_guide_markdown: string; corrections: CorrectionItem[] }>('/api/style-memory'),

  saveStyleGuide: (markdown: string) =>
    requestJson<{ ok: boolean; style_guide_markdown: string }>('/api/style-memory/guide', {
      method: 'PUT',
      body: JSON.stringify({ markdown }),
    }),

  distillStyle: () =>
    requestJson<{
      ok: boolean;
      message?: string;
      summary?: string;
      new_rules?: string[];
      added_glossary_terms?: number;
      style_guide_markdown?: string;
    }>('/api/style-memory/distill', { method: 'POST' }),

  validateProject: (projectId: number) =>
    requestJson<{
      ok: boolean;
      errors: ValidationIssue[];
      warnings: ValidationIssue[];
      needs_review_count: number;
      untranslated_active: number;
    }>(`/api/projects/${projectId}/validate`),

  exportProject: (
    projectId: number,
    overlayActivePaths: boolean,
    packageFormat: 'none' | '7z' | 'zip'
  ) =>
    requestJson<{
      ok: boolean;
      fm_path: string;
      written_count: number;
      written_files: string[];
      zip_package_path: string;
      project: ProjectSummary;
    }>(`/api/projects/${projectId}/export`, {
      method: 'POST',
      body: JSON.stringify({
        overlay_active_paths: overlayActivePaths,
        build_zip_package: packageFormat === 'zip',
        package_format: packageFormat,
      }),
    }),

  exportProjectAsMod: (projectId: number, variantName: string, activateNow: boolean) =>
    requestJson<{
      ok: boolean;
      mod_id: string;
      mod_path: string;
      written_count: number;
      activated: boolean;
      mods_state: TranslationModsState;
    }>(`/api/projects/${projectId}/export-mod`, {
      method: 'POST',
      body: JSON.stringify({ variant_name: variantName, activate_now: activateNow }),
    }),

  listMods: (game: 'T1' | 'T2') =>
    requestJson<TranslationModsState>(`/api/mods?game=${encodeURIComponent(game)}`),

  activateMods: (payload: {
    game: 'T1' | 'T2';
    base_mod?: string;
    fm_mod?: string;
    default_mode?: string;
  }) =>
    requestJson<TranslationModsState>('/api/mods/activate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  rollbackProject: (projectId: number) =>
    requestJson<{ ok: boolean; restored_files: number; project: ProjectSummary }>(
      `/api/projects/${projectId}/rollback`,
      { method: 'POST' }
    ),

  listProjectFiles: (projectId: number) =>
    requestJson<{
      folders: { label: string; path: string; exists: boolean }[];
      exported_zips: { name: string; path: string; size_bytes: number; exists: boolean }[];
      exported_fm_files: { rel_path: string; path: string; size_bytes: number; exists: boolean }[];
      opened_files: { category: string; rel_path: string; path: string; exists: boolean; size_bytes: number }[];
    }>(`/api/projects/${projectId}/files`),

  openLocalPath: (path: string, mode: 'reveal' | 'open' = 'reveal') =>
    requestJson<{ ok: boolean; path: string }>('/api/files/open', {
      method: 'POST',
      body: JSON.stringify({ path, mode }),
    }),

  listLanguageCatalog: () =>
    requestJson<{ catalog: LanguageOption[] }>('/api/languages/catalog'),

  addLanguage: (code: string) =>
    requestJson<{ languages: LanguageOption[] }>('/api/languages/add', {
      method: 'POST',
      body: JSON.stringify({ code }),
    }),

  removeLanguage: (code: string) =>
    requestJson<{ languages: LanguageOption[] }>(`/api/languages/${encodeURIComponent(code)}`, {
      method: 'DELETE',
    }),

  listFmInfo: (projectId: number) =>
    requestJson<{
      is_fm: boolean;
      fm_dir: string;
      files: {
        rel_path: string;
        source_en: string;
        target_es: string;
        saved_path: string;
        saved_rel_path?: string;
        has_spanish: boolean;
      }[];
    }>(`/api/projects/${projectId}/fm-info`),

  saveFmInfo: (projectId: number, relPath: string, contentEs: string) =>
    requestJson<{ ok: boolean; saved_path: string; rel_path: string; saved_rel_path?: string }>(
      `/api/projects/${projectId}/fm-info`,
      {
        method: 'PUT',
        body: JSON.stringify({ rel_path: relPath, content_es: contentEs }),
      }
    ),

  translateFmInfoSelection: (projectId: number, text: string) =>
    requestJson<{ translated: string; model_used: string }>(
      `/api/projects/${projectId}/fm-info/translate-selection`,
      {
        method: 'POST',
        body: JSON.stringify({ text }),
      }
    ),

  getAngelLoaderI18n: () =>
    requestJson<AngelLoaderI18nState>('/api/angelloader/i18n'),

  downloadAngelLoaderRepo: () =>
    requestJson<AngelLoaderI18nState>('/api/angelloader/i18n/download-repo', {
      method: 'POST',
    }),

  saveAngelLoaderI18n: (
    entries: AngelLoaderI18nEntry[],
    target: 'user' | 'repo' | 'export' = 'user'
  ) =>
    requestJson<{
      ok: boolean;
      saved_path?: string;
      target?: string;
      ini_text?: string;
      filename?: string;
    }>('/api/angelloader/i18n/save', {
      method: 'PUT',
      body: JSON.stringify({ entries, target }),
    }),

  translateAngelLoaderMissing: (entries: AngelLoaderI18nEntry[]) =>
    requestJson<{
      translated: { section: string; key: string; text_es: string }[];
      model_used: string;
    }>('/api/angelloader/i18n/translate-missing', {
      method: 'POST',
      body: JSON.stringify({ entries }),
    }),

  checkAppUpdate: () => requestJson<AppUpdateInfo>('/api/app/update-check'),

  installAppUpdate: () =>
    requestJson<{
      ok: boolean;
      restarting: boolean;
      latest_version?: string;
      message: string;
    }>('/api/app/update-install', { method: 'POST' }),
};
