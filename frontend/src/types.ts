export interface ReviewFlag {
  term_en: string;
  term_es: string;
  alternatives: string[];
  reason: string;
  resolved?: boolean;
}

export interface ValidationIssue {
  level: 'error' | 'warning';
  code: string;
  message: string;
  segment_id?: number;
  file_rel_path?: string;
  entry_key?: string;
}

export interface SegmentVariant {
  id: number;
  segment_id?: number;
  model_label: string;
  target_es: string;
  created_at: string;
}

export interface Segment {
  id: number;
  project_id: number;
  category: 'goals' | 'titles' | 'books' | 'objects' | 'subtitles' | 'scripts';
  file_rel_path: string;
  entry_index: number;
  entry_key: string;
  source_en: string;
  reference_es?: string;
  ai_draft_es: string;
  target_es: string;
  status: 'pending' | 'base_match' | 'ai_draft' | 'needs_review' | 'approved';
  needs_review: number;
  review_flags: ReviewFlag[];
  translator_note: string;
  register_hint: string;
  template_group: string;
  template_numbers: string[];
  is_active_mission: number;
  updated_at: string;
  issues: ValidationIssue[];
  variants?: SegmentVariant[];
}

export interface CategoryStat {
  total: number;
  pending: number;
  needs_review: number;
  done: number;
}

export interface ProjectSummary {
  id: number;
  slug: string;
  title: string;
  game: 'T1' | 'T2';
  project_kind?: 'fm' | 'base_game';
  fm_path: string;
  archive_path: string;
  active_miss_num: number;
  readme_excerpt: string;
  mission_synopsis_es: string;
  has_backup: boolean;
  stats: {
    total: number;
    active_total: number;
    pending: number;
    base_match: number;
    ai_draft: number;
    needs_review: number;
    approved: number;
    by_category: Record<string, CategoryStat>;
  };
  media_counts: Record<string, { total: number; transcribed: number }>;
}

export interface BaseGameEntry {
  game: 'T1' | 'T2';
  slug: string;
  title: string;
  path: string;
  imported_project_id: number | null;
  has_backup: boolean;
}

export interface DiscoveredFM {
  game: 'T1' | 'T2';
  game_label: string;
  source_bucket: string;
  name: string;
  author?: string;
  installed_dir?: string;
  kind: 'directory' | 'archive';
  path: string;
  archive_path: string;
  imported_project_id: number | null;
  has_backup: boolean;
}

export interface MediaCue {
  time_ms: number;
  length_ms: number;
  text_en: string;
  text_es: string;
  needs_review: boolean;
  note: string;
}

export interface MediaAsset {
  id: number;
  project_id: number;
  asset_kind: 'movie' | 'player_voice' | 'custom_convo' | 'bark_bank';
  rel_path: string;
  sound_id: string;
  speaker_hint: string;
  duration_ms: number;
  transcribed: number;
  cues: MediaCue[];
  status: string;
  updated_at: string;
}

export interface GlossaryTerm {
  id: number;
  term_en: string;
  term_es: string;
  category: string;
  status: 'locked' | 'review_default' | 'learned';
  alternatives: string[];
  notes: string;
}

export interface ReplacementRule {
  id: number;
  find_text: string;
  replace_text: string;
  match_whole_word: number;
  case_sensitive: number;
  preserve_case: number;
  is_regex: number;
  scope_category: string;
  enabled: number;
  notes: string;
  updated_at?: string;
}

export interface CorpusHit {
  id: number;
  game: string;
  category: string;
  file_key: string;
  entry_key: string;
  text_en: string;
  text_es: string;
}

export interface CorrectionItem {
  id: number;
  category: string;
  register: string;
  source_en: string;
  ai_draft_es: string;
  human_final_es: string;
  note: string;
  created_at: string;
}

export interface TranslationModItem {
  id: string;
  kind: 'base_game' | 'fm';
  label: string;
  variant: string;
  project_title: string;
  updated_at: string;
  path: string;
  active: boolean;
}

export interface TranslationModsState {
  game: 'T1' | 'T2';
  game_dir: string;
  default_mode: string;
  active_base_mod: string;
  active_fm_mod: string;
  base_mods: TranslationModItem[];
  fm_mods: TranslationModItem[];
}

export interface LanguageOption {
  code: string;
  nllb_code: string;
  label: string;
  prompt: string;
  is_default?: boolean;
  added?: boolean;
}

export interface ModelDownloadProgress {
  status: 'downloading' | 'done' | 'error';
  percent: number;
  downloaded_bytes: number;
  total_bytes: number;
  current_file: string;
  error: string;
}

export interface LocalModelEntry {
  id: string;
  engine: 'nllb' | 'gguf';
  name: string;
  size_label: string;
  description: string;
  installed: boolean;
  disk_bytes: number;
  active: boolean;
  download?: ModelDownloadProgress | null;
}

export interface ModelsCatalogState {
  models_dir: string;
  llama_runtime_installed: boolean;
  translation_engine: 'gemini' | 'nllb' | 'gguf';
  local_model_id: string;
  source_lang: string;
  target_lang: string;
  languages: LanguageOption[];
  models: LocalModelEntry[];
}

export interface BootstrapResponse {
  settings: {
    mxpack_path: string;
    angelloader_dir?: string;
    thief1_dir?: string;
    thief2_dir?: string;
    t1_fms_dir?: string;
    t2_fms_dir?: string;
    gemini_model: string;
    translation_engine?: 'gemini' | 'nllb' | 'gguf';
    local_model_id?: string;
    source_lang?: string;
    target_lang?: string;
    overlay_active_paths: string;
    export_subfolder_name?: string;
    export_custom_path?: string;
    has_api_key: boolean;
    gemini_api_key_preview: string;
  };
  projects: ProjectSummary[];
  registers: Record<string, { label: string; guidance: string }>;
  counts: {
    corpus: number;
    glossary: number;
    memory: number;
  };
}

export interface AngelLoaderI18nEntry {
  section: string;
  key: string;
  text_en: string;
  ref_en: string;
  text_es: string;
  status: 'ok' | 'missing' | 'changed';
}

export interface AngelLoaderI18nState {
  angelloader_found: boolean;
  angelloader_dir: string;
  english_path: string;
  spanish_path: string;
  spanish_exists: boolean;
  is_maintainer_repo: boolean;
  download_source?: 'github' | 'bundled';
  counts: {
    total: number;
    translated: number;
    missing: number;
    changed: number;
    obsolete: number;
  };
  sections: string[];
  entries: AngelLoaderI18nEntry[];
}

export interface AppUpdateInfo {
  current_version: string;
  latest_version: string;
  update_available: boolean;
  release_url: string;
  release_name: string;
  release_notes: string;
  asset_name: string;
  asset_url: string;
  asset_size: number;
  is_frozen: boolean;
  repo_url: string;
  error: string;
}
