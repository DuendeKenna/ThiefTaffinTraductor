import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  CopyCheck,
  Eye,
  Flag,
  Layers,
  Loader2,
  Search,
  Sparkles,
  Wand2,
} from 'lucide-react';
import { api } from '../api';
import type { CorpusHit, GlossaryTerm, ReplacementRule, ReviewFlag, Segment } from '../types';
import {
  applyReplacementRulesClient,
  tokenizeWithReplacementRules,
} from '../utils/replacements';

interface Props {
  projectId: number;
  registers: Record<string, { label: string; guidance: string }>;
  replacementRules: ReplacementRule[];
  glossaryTerms?: GlossaryTerm[];
  stats?: { pending: number; done: number } | null;
  hasApiKey: boolean;
  translationEngine?: 'gemini' | 'nllb' | 'gguf';
  onProjectMutated: () => void;
  onGlossaryMutated?: () => void;
  onOpenSettings: () => void;
  onQuickAddGlossary: (termEn: string, termEs?: string) => void;
  onOpenReplaceForWord: (findText: string) => void;
  onEditReplacementRule: (rule: ReplacementRule) => void;
  onReplacementRulesChanged: (rules: ReplacementRule[]) => void;
  notify: (msg: string, kind?: 'success' | 'info' | 'error') => void;
}

const CATEGORIES = [
  { id: '', label: 'Todo' },
  { id: 'goals', label: 'Objetivos' },
  { id: 'books', label: 'Libros y Notas' },
  { id: 'objects', label: 'Objetos / Inv.' },
  { id: 'titles', label: 'Títulos' },
  { id: 'fm_info', label: 'Notas FM' },
];

export const EditorWorkspace: React.FC<Props> = ({
  projectId,
  registers,
  replacementRules,
  glossaryTerms = [],
  stats = null,
  hasApiKey,
  translationEngine = 'gemini',
  onProjectMutated,
  onGlossaryMutated,
  onOpenSettings,
  onQuickAddGlossary,
  onOpenReplaceForWord,
  onEditReplacementRule,
  onReplacementRulesChanged,
  notify,
}) => {
  const engineLabel =
    translationEngine === 'nllb'
      ? 'NLLB-200 Local'
      : translationEngine === 'gguf'
      ? 'LLM Local (GGUF)'
      : 'Gemini';

  const [segments, setSegments] = useState<Segment[]>([]);
  const [loading, setLoading] = useState(false);
  const [translating, setTranslating] = useState(false);
  const [auditingArgento, setAuditingArgento] = useState(false);
  const [translateModal, setTranslateModal] = useState<{
    phase: 'running' | 'success' | 'cancelled' | 'error';
    title: string;
    detail: string;
    batchCurrent?: number;
    batchTotal?: number;
    stats?: { translated: number; local: number; templates: number; review: number; model?: string };
  } | null>(null);
  const cancelTranslateRef = useRef(false);
  const [showTranslateMenu, setShowTranslateMenu] = useState(false);
  const translateMenuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!showTranslateMenu) return;
    const handlePointerDown = (e: MouseEvent) => {
      if (translateMenuRef.current && !translateMenuRef.current.contains(e.target as Node)) {
        setShowTranslateMenu(false);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setShowTranslateMenu(false);
    };
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [showTranslateMenu]);

  // Filters
  const [category, setCategory] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [onlyReview, setOnlyReview] = useState(false);
  const [search, setSearch] = useState('');

  // Selected segment & draft state
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const lastClickedIdRef = useRef<number | null>(null);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [draftEs, setDraftEs] = useState('');
  const [draftRegister, setDraftRegister] = useState('garrett');
  const [draftNote, setDraftNote] = useState('');
  const [draftNeedsReview, setDraftNeedsReview] = useState(false);
  const [draftFlags, setDraftFlags] = useState<ReviewFlag[]>([]);
  const [showParchmentPreview, setShowParchmentPreview] = useState(true);

  // Manual "A VER" quick form & Term Propagation mini-drawer
  const [manualFlagEn, setManualFlagEn] = useState('');
  const [manualFlagReason, setManualFlagReason] = useState('');
  const [showManualFlagBox, setShowManualFlagBox] = useState(false);

  // Quick selection lookup from English source
  const [selectedSourceSnippet, setSelectedSourceSnippet] = useState('');
  const [quickCorpusHits, setQuickCorpusHits] = useState<CorpusHit[] | null>(null);

  // Quick selection from Spanish translation -> convert to Replacement Dictionary rule!
  const [selectedTargetSnippet, setSelectedTargetSnippet] = useState('');
  const [quickReplaceWith, setQuickReplaceWith] = useState('');

  // Propagate modal inline
  const [propFindEs, setPropFindEs] = useState('');
  const [propReplaceEs, setPropReplaceEs] = useState('');
  const [propTermEn, setPropTermEn] = useState('');
  const [showPropagateBox, setShowPropagateBox] = useState(false);

  const searchInputRef = useRef<HTMLInputElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // FM Info / Description / Readme notes state (excluded from "Todo")
  const [fmInfoLoading, setFmInfoLoading] = useState(false);
  const [fmInfoIsFm, setFmInfoIsFm] = useState(true);
  const [fmInfoFiles, setFmInfoFiles] = useState<
    { rel_path: string; source_en: string; target_es: string; saved_path: string; saved_rel_path?: string; has_spanish: boolean }[]
  >([]);
  const [selectedFmRel, setSelectedFmRel] = useState('');
  const [fmInfoDraftEs, setFmInfoDraftEs] = useState('');
  const [fmInfoSelRange, setFmInfoSelRange] = useState<{ start: number; end: number; text: string } | null>(null);
  const [fmInfoOriginalCollapsed, setFmInfoOriginalCollapsed] = useState(false);
  const [fmInfoTranslating, setFmInfoTranslating] = useState(false);
  const [fmInfoSaving, setFmInfoSaving] = useState(false);
  const fmInfoSourceRef = useRef<HTMLTextAreaElement>(null);

  const loadFmInfo = async () => {
    setFmInfoLoading(true);
    try {
      const res = await api.listFmInfo(projectId);
      setFmInfoIsFm(res.is_fm);
      setFmInfoFiles(res.files || []);
      if (res.files && res.files.length > 0) {
        const keep = res.files.find((f) => f.rel_path === selectedFmRel) || res.files[0];
        setSelectedFmRel(keep.rel_path);
        setFmInfoDraftEs(keep.target_es || '');
        setFmInfoSelRange(null);
        setFmInfoOriginalCollapsed(Boolean(keep.has_spanish));
      } else {
        setSelectedFmRel('');
        setFmInfoDraftEs('');
        setFmInfoSelRange(null);
        setFmInfoOriginalCollapsed(false);
      }
    } catch (err: any) {
      notify(err.message || 'Error al cargar notas de la FM', 'error');
    } finally {
      setFmInfoLoading(false);
    }
  };

  const fetchSegments = async (keepSelection = true) => {
    if (category === 'fm_info') return;
    setLoading(true);
    try {
      const res = await api.listSegments(projectId, {
        category,
        status: statusFilter,
        only_needs_review: onlyReview,
        hide_base_matches: false,
        search,
      });
      setSegments(res.segments);
      if (res.segments.length > 0) {
        if (!keepSelection || !res.segments.some((s) => s.id === selectedId)) {
          selectSegmentObj(res.segments[0]);
        } else {
          const fresh = res.segments.find((s) => s.id === selectedId);
          if (fresh) {
            populateDraftFields(fresh);
            const validIds = new Set(res.segments.map((s) => s.id));
            setSelectedIds((prev) => {
              const kept = prev.filter((id) => validIds.has(id));
              return kept.length > 0 ? kept : [fresh.id];
            });
          }
        }
      } else {
        setSelectedId(null);
        setSelectedIds([]);
        lastClickedIdRef.current = null;
      }
    } catch (err: any) {
      notify(err.message || 'Error al cargar segmentos', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (category === 'fm_info') {
      loadFmInfo();
    } else {
      fetchSegments(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, category, statusFilter, onlyReview]);

  // Debounced search
  useEffect(() => {
    const t = setTimeout(() => {
      fetchSegments(true);
    }, 220);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  const populateDraftFields = (seg: Segment) => {
    setSelectedId(seg.id);
    setDraftEs(seg.target_es);
    setDraftRegister(seg.register_hint || 'garrett');
    setDraftNote(seg.translator_note || '');
    setDraftNeedsReview(Boolean(seg.needs_review));
    setDraftFlags(seg.review_flags || []);
    setSelectedSourceSnippet('');
    setSelectedTargetSnippet('');
    setQuickReplaceWith('');
    setQuickCorpusHits(null);
    setShowManualFlagBox(false);
  };

  const selectSegmentObj = (seg: Segment) => {
    populateDraftFields(seg);
    setSelectedIds([seg.id]);
    lastClickedIdRef.current = seg.id;
  };

  const handleSegmentRowClick = (seg: Segment, e: React.MouseEvent) => {
    if (e.shiftKey) {
      window.getSelection()?.removeAllRanges();
      const anchorId = lastClickedIdRef.current ?? selectedId ?? seg.id;
      const anchorIdx = segments.findIndex((s) => s.id === anchorId);
      const targetIdx = segments.findIndex((s) => s.id === seg.id);
      if (anchorIdx >= 0 && targetIdx >= 0) {
        const start = Math.min(anchorIdx, targetIdx);
        const end = Math.max(anchorIdx, targetIdx);
        setSelectedIds(segments.slice(start, end + 1).map((s) => s.id));
      } else {
        setSelectedIds([seg.id]);
      }
      populateDraftFields(seg);
    } else if (e.ctrlKey || e.metaKey) {
      setSelectedIds((prev) => {
        const exists = prev.includes(seg.id);
        const next = exists ? prev.filter((id) => id !== seg.id) : [...prev, seg.id];
        return next.length > 0 ? next : [seg.id];
      });
      populateDraftFields(seg);
      lastClickedIdRef.current = seg.id;
    } else {
      selectSegmentObj(seg);
    }
  };

  const selectedSegment = useMemo(
    () => segments.find((s) => s.id === selectedId) || null,
    [segments, selectedId]
  );

  const selectedSegments = useMemo(() => {
    const idSet = new Set(selectedIds);
    return segments.filter((s) => idSet.has(s.id));
  }, [segments, selectedIds]);

  // Sibling pages/entries of the same file (for multi-page books & paired mission goals!)
  const fileSiblings = useMemo(() => {
    if (!selectedSegment) return [];
    return segments.filter((s) => s.file_rel_path === selectedSegment.file_rel_path);
  }, [segments, selectedSegment]);

  // Live Lore Glossary match against current English source text
  const matchedGlossary = useMemo(() => {
    if (!selectedSegment || !glossaryTerms.length) return [];
    const src = selectedSegment.source_en;
    const hits: GlossaryTerm[] = [];
    for (const g of glossaryTerms) {
      const term = (g.term_en || '').trim();
      if (!term) continue;
      const escaped = term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      const rx = new RegExp(`(?<![A-Za-z0-9])${escaped}(?![A-Za-z0-9])`, 'i');
      if (rx.test(src)) {
        hits.push(g);
      }
    }
    return hits.sort((a, b) => b.term_en.length - a.term_en.length);
  }, [selectedSegment, glossaryTerms]);

  // Live client-side number check
  const missingNumbers = useMemo(() => {
    if (!selectedSegment || !draftEs.trim()) return [];
    const extractNums = (txt: string) => {
      const rx = /(?<![A-Za-z0-9])(\d+(?:[.,]\d+)*)(?=(?:g|gp|st|nd|rd|th|am|pm)?(?![A-Za-z0-9]))/gi;
      const out: string[] = [];
      let m: RegExpExecArray | null;
      while ((m = rx.exec(txt)) !== null) {
        const raw = m[1];
        out.push(/^\d{1,3}(?:[.,]\d{3})+$/.test(raw) ? raw.replace(/[.,]/g, '') : raw);
      }
      return out;
    };
    const srcNums = extractNums(selectedSegment.source_en);
    const dstNums = extractNums(draftEs);
    return srcNums.filter((n) => !dstNums.includes(n));
  }, [selectedSegment, draftEs]);

  const navigateRelative = (delta: number) => {
    if (!selectedSegment || segments.length === 0) return;
    const idx = segments.findIndex((s) => s.id === selectedSegment.id);
    const nextIdx = Math.max(0, Math.min(segments.length - 1, idx + delta));
    if (nextIdx !== idx) {
      selectSegmentObj(segments[nextIdx]);
    }
  };

  const jumpToNextReview = () => {
    if (segments.length === 0) return;
    const curIdx = selectedSegment ? segments.findIndex((s) => s.id === selectedSegment.id) : -1;
    const after = segments.slice(curIdx + 1).find((s) => s.needs_review === 1);
    const wrap = segments.find((s) => s.needs_review === 1);
    const target = after || wrap;
    if (target) {
      selectSegmentObj(target);
    } else {
      notify('No hay segmentos marcados "A VER" en la vista actual.', 'info');
    }
  };

  const handleSave = async (approveAndAdvance: boolean, forceNeedsReview?: boolean) => {
    if (!selectedSegment) return;
    const finalReview = forceNeedsReview !== undefined ? forceNeedsReview : approveAndAdvance ? false : draftNeedsReview;
    const finalStatus = finalReview ? 'needs_review' : 'approved';

    try {
      const res = await api.updateSegment(selectedSegment.id, {
        target_es: draftEs,
        status: finalStatus,
        needs_review: finalReview,
        review_flags: draftFlags,
        translator_note: draftNote,
        register_hint: draftRegister,
        record_learning: true,
        propagate_template: true,
      });

      setSegments((prev) =>
        prev.map((s) => (s.id === res.segment.id ? res.segment : s))
      );
      setDraftNeedsReview(Boolean(res.segment.needs_review));
      setDraftFlags(res.segment.review_flags);

      const extras: string[] = [];
      if (res.learned_correction) extras.push('aprendido en Memoria de Estilo');
      if (res.propagated_siblings > 0) extras.push(`propagado a +${res.propagated_siblings} notas gemelas`);
      notify(
        `Guardado${extras.length ? ` (${extras.join(', ')})` : ''}.`,
        'success'
      );
      onProjectMutated();

      if (res.propagated_siblings > 0) {
        fetchSegments(true);
      }

      if (approveAndAdvance) {
        navigateRelative(1);
      }
    } catch (err: any) {
      notify(err.message || 'Error al guardar segmento', 'error');
    }
  };

  const handleQuickToggleReview = async () => {
    if (!selectedSegment) return;
    const nextVal = !draftNeedsReview;
    setDraftNeedsReview(nextVal);
    try {
      const res = await api.toggleReview(selectedSegment.id, {
        needs_review: nextVal,
        flagged_term_en: selectedSourceSnippet || '',
        reason: nextVal ? 'Marcado manualmente para revisión (A VER)' : '',
      });
      setDraftFlags(res.review_flags);
      setSegments((prev) =>
        prev.map((s) =>
          s.id === selectedSegment.id
            ? { ...s, needs_review: nextVal ? 1 : 0, status: res.status as Segment['status'], review_flags: res.review_flags }
            : s
        )
      );
      onProjectMutated();
      notify(nextVal ? 'Marcado como "A VER"' : 'Marca "A VER" resuelta', 'info');
    } catch (err: any) {
      notify(err.message, 'error');
    }
  };

  const handleAddManualFlag = async () => {
    if (!selectedSegment) return;
    const newFlag: ReviewFlag = {
      term_en: manualFlagEn.trim() || selectedSourceSnippet || 'Fragmento',
      term_es: '',
      alternatives: [],
      reason: manualFlagReason.trim() || 'Revisar adaptación argentina / lore',
      resolved: false,
    };
    const nextFlags = [...draftFlags, newFlag];
    setDraftFlags(nextFlags);
    setDraftNeedsReview(true);
    setManualFlagEn('');
    setManualFlagReason('');
    setShowManualFlagBox(false);
    await api.updateSegment(selectedSegment.id, {
      target_es: draftEs,
      status: 'needs_review',
      needs_review: true,
      review_flags: nextFlags,
      translator_note: draftNote,
      register_hint: draftRegister,
      record_learning: false,
    });
    fetchSegments(true);
    onProjectMutated();
    notify('Marca "A VER" agregada al segmento.', 'info');
  };

  const applyAlternativeChip = (flagIndex: number, chosenAlt: string) => {
    const flag = draftFlags[flagIndex];
    if (!flag) return;
    let updatedDraft = draftEs;
    if (flag.term_es && updatedDraft.toLowerCase().includes(flag.term_es.toLowerCase())) {
      const rx = new RegExp(flag.term_es.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
      updatedDraft = updatedDraft.replace(rx, chosenAlt);
    } else {
      updatedDraft = updatedDraft ? `${updatedDraft} ${chosenAlt}` : chosenAlt;
    }
    setDraftEs(updatedDraft);
    const nextFlags = draftFlags.map((f, idx) =>
      idx === flagIndex ? { ...f, term_es: chosenAlt, resolved: true } : f
    );
    setDraftFlags(nextFlags);
  };

  const handleResolveLocal = async () => {
    try {
      const res = await api.resolveLocal(projectId, category);
      notify(
        `Diccionario Local resolvió ${res.resolved_count} textos simples sin IA` +
          (res.flagged_review ? ` (${res.flagged_review} marcados A VER por precaución)` : '') +
          '.',
        res.resolved_count > 0 ? 'success' : 'info'
      );
      onProjectMutated();
      await fetchSegments(true);
    } catch (err: any) {
      notify(err.message || 'Error en diccionario local', 'error');
    }
  };

  const handleAuditArgento = async () => {
    if (auditingArgento) return;
    setAuditingArgento(true);
    try {
      const res = await api.auditArgento(projectId, category);
      if (res.flagged_segments > 0) {
        setOnlyReview(true);
        notify(
          `Revisor Argento: ${res.flagged_segments} textos marcados "A VER" (${res.total_flags} detalles no argentos detectados en ${res.scanned_count} textos).`,
          'info'
        );
      } else {
        notify(
          `Revisor Argento: ¡Impecable! No se detectaron giros no argentos en los ${res.scanned_count} textos revisados.`,
          'success'
        );
      }
      onProjectMutated();
      await fetchSegments(true);
    } catch (err: any) {
      notify(err.message || 'Error al ejecutar el Revisor Argento', 'error');
    } finally {
      setAuditingArgento(false);
    }
  };

  const handleTranslateCurrentFileOrBatch = async (
    mode: 'single' | 'file' | 'category' | 'all_pending' | 'selection',
    filterScope: 'pending' | 'needs_review' | 'all' = 'pending'
  ) => {
    setShowTranslateMenu(false);
    if (translationEngine === 'gemini' && !hasApiKey) {
      onOpenSettings();
      return;
    }
    setTranslating(true);
    cancelTranslateRef.current = false;
    const catLabel = CATEGORIES.find((c) => c.id === category)?.label || category;
    const scopeLabel =
      mode === 'selection'
        ? `${selectedIds.length} textos seleccionados`
        : mode === 'single' && selectedSegment
        ? `Texto actual: ${selectedSegment.file_rel_path} [${selectedSegment.entry_key}]`
        : mode === 'file' && selectedSegment
        ? `Archivo: ${selectedSegment.file_rel_path}`
        : mode === 'category'
        ? filterScope === 'all'
          ? `Todos los textos de la categoría: ${catLabel}`
          : filterScope === 'needs_review'
          ? `Marcados A VER de la categoría: ${catLabel}`
          : `Pendientes de la categoría: ${catLabel}`
        : filterScope === 'all'
        ? 'Todos los textos del proyecto (sin TITLES.STR)'
        : filterScope === 'needs_review'
        ? 'Textos marcados A VER del proyecto (sin TITLES.STR)'
        : 'Todos los pendientes del proyecto (sin TITLES.STR)';

    try {
      let localResolved = 0;
      let batches: number[][] = [];

      if (mode === 'selection') {
        const BATCH_LIMIT = translationEngine === 'gguf' ? 6 : 24;
        const orderedIds = selectedSegments.map((s) => s.id);
        for (let i = 0; i < orderedIds.length; i += BATCH_LIMIT) {
          batches.push(orderedIds.slice(i, i + BATCH_LIMIT));
        }
      } else if (mode === 'single' && selectedSegment) {
        batches = [[selectedSegment.id]];
      } else if (mode === 'file' && selectedSegment) {
        const ids = fileSiblings.map((s) => s.id);
        batches = [ids.length ? ids : [selectedSegment.id]];
      } else {
        setTranslateModal({
          phase: 'running',
          title: 'Preparando lotes de traducción...',
          detail:
            filterScope === 'all'
              ? `${scopeLabel} — recolectando todos los textos para retraducir...`
              : filterScope === 'needs_review'
              ? `${scopeLabel} — recolectando textos marcados "A VER" para retraducir...`
              : `${scopeLabel} — resolviendo ítems simples con Diccionario Local...`,
        });
        const catParam = mode === 'category' ? category : '';
        if (filterScope === 'pending') {
          const locRes = await api.resolveLocal(projectId, catParam);
          localResolved = locRes.resolved_count || 0;
        }

        const listRes = await api.listSegments(projectId, {
          category: catParam,
          status: filterScope === 'pending' ? 'pending' : '',
          only_needs_review: filterScope === 'needs_review',
          hide_base_matches: false,
        });
        const rawSegs = listRes.segments || [];
        // Keep TITLES.STR pending until manually approved unless explicitly translating Titles/file/single
        const targetSegs =
          mode === 'all_pending'
            ? rawSegs.filter((s) => s.category !== 'titles')
            : rawSegs;

        // Group by file_rel_path so multi-page books stay cohesive (smaller chunks for local GGUF)
        const BATCH_LIMIT = translationEngine === 'gguf' ? 6 : 24;
        const SOFT_BREAK = translationEngine === 'gguf' ? 3 : 12;
        let curBatch: number[] = [];
        let lastFile = '';
        for (const seg of targetSegs) {
          if (
            curBatch.length >= BATCH_LIMIT ||
            (curBatch.length >= SOFT_BREAK && seg.file_rel_path !== lastFile)
          ) {
            batches.push(curBatch);
            curBatch = [];
          }
          curBatch.push(seg.id);
          lastFile = seg.file_rel_path;
        }
        if (curBatch.length > 0) batches.push(curBatch);
      }

      if (batches.length === 0) {
        setTranslateModal({
          phase: 'success',
          title:
            filterScope === 'pending'
              ? `Sin pendientes para ${engineLabel}`
              : `Sin textos para ${engineLabel}`,
          detail:
            localResolved > 0
              ? `El Diccionario Local resolvió ${localResolved} textos simples sin necesidad de gastar IA.`
              : filterScope === 'pending'
              ? `No quedan textos pendientes en ${scopeLabel}.`
              : `No hay textos para traducir en ${scopeLabel}.`,
          stats: { translated: 0, local: localResolved, templates: 0, review: 0 },
        });
        onProjectMutated();
        await fetchSegments(true);
        return;
      }

      let totalTranslated = 0;
      let totalTemplates = 0;
      let totalReview = 0;
      let lastModel = '';

      for (let i = 0; i < batches.length; i++) {
        if (cancelTranslateRef.current) {
          setTranslateModal({
            phase: 'cancelled',
            title: 'Traducción pausada por el usuario',
            detail: `Se completaron ${i} de ${batches.length} lotes. Todo lo traducido hasta acá ya quedó guardado.`,
            batchCurrent: i,
            batchTotal: batches.length,
            stats: {
              translated: totalTranslated,
              local: localResolved,
              templates: totalTemplates,
              review: totalReview,
              model: lastModel || undefined,
            },
          });
          onProjectMutated();
          await fetchSegments(true);
          return;
        }

        const remaining = batches.length - i;
        setTranslateModal({
          phase: 'running',
          title: `Traduciendo con ${engineLabel} — Lote ${i + 1} de ${batches.length}`,
          detail: `${scopeLabel} • Faltan ${remaining} ${remaining === 1 ? 'lote' : 'lotes'} (${batches[i].length} textos en este lote).`,
          batchCurrent: i + 1,
          batchTotal: batches.length,
          stats: {
            translated: totalTranslated,
            local: localResolved,
            templates: totalTemplates,
            review: totalReview,
            model: lastModel || undefined,
          },
        });

        const res = await api.translateBatch(projectId, {
          segment_ids: batches[i],
          only_pending: false,
        });
        totalTranslated += res.translated_count || 0;
        totalTemplates += res.propagated_templates || 0;
        totalReview += res.needs_review_count || 0;
        if (res.model_used) lastModel = res.model_used;
      }

      setTranslateModal({
        phase: 'success',
        title: 'Traducción completada',
        detail: `${scopeLabel} — se procesaron todos los lotes (${batches.length}/${batches.length}) y se guardaron en disco.`,
        batchCurrent: batches.length,
        batchTotal: batches.length,
        stats: {
          translated: totalTranslated,
          local: localResolved,
          templates: totalTemplates,
          review: totalReview,
          model: lastModel || undefined,
        },
      });
      onProjectMutated();
      await fetchSegments(true);
    } catch (err: any) {
      const errMsg = err?.message || 'Error en traducción con Gemini (ver Logs)';
      setTranslateModal((prev) => ({
        phase: 'error',
        title: 'Error durante la traducción',
        detail: errMsg,
        batchCurrent: prev?.batchCurrent,
        batchTotal: prev?.batchTotal,
        stats: prev?.stats,
      }));
      onProjectMutated();
      await fetchSegments(true);
    } finally {
      setTranslating(false);
    }
  };

  const handleSourceMouseUp = () => {
    const sel = window.getSelection()?.toString().trim() || '';
    if (sel.length >= 2 && sel.length <= 60) {
      setSelectedSourceSnippet(sel);
    }
  };

  const handleTargetSelect = () => {
    const el = textareaRef.current;
    if (!el) return;
    const sel = el.value.substring(el.selectionStart, el.selectionEnd).trim();
    if (sel.length >= 2 && sel.length <= 60) {
      setSelectedTargetSnippet(sel);
    }
  };

  const handleQuickSaveReplacement = async () => {
    if (!selectedTargetSnippet.trim()) return;
    try {
      const res = await api.upsertReplacement({
        find_text: selectedTargetSnippet.trim(),
        replace_text: quickReplaceWith.trim(),
        match_whole_word: true,
        preserve_case: true,
        enabled: true,
        notes: 'Agregado rápido desde la traducción',
      });
      onReplacementRulesChanged(res.rules);
      setDraftEs((prev) => applyReplacementRulesClient(prev, res.rules));
      notify(
        `Agregado a Reemplazar: "${selectedTargetSnippet.trim()}" → "${quickReplaceWith.trim()}"`,
        'success'
      );
      setSelectedTargetSnippet('');
      setQuickReplaceWith('');
    } catch (err: any) {
      notify(err.message, 'error');
    }
  };

  const liveTunedPreview = useMemo(
    () => applyReplacementRulesClient(draftEs, replacementRules, selectedSegment?.category || ''),
    [draftEs, replacementRules, selectedSegment?.category]
  );

  const previewTokens = useMemo(() => {
    const fontNormalized =
      selectedSegment?.category === 'books'
        ? liveTunedPreview
            .replace(/[¡¿]/g, '')
            .replace(/Á/g, 'A')
            .replace(/É/g, 'E')
            .replace(/Í/g, 'I')
            .replace(/Ó/g, 'O')
            .replace(/Ú/g, 'U')
        : liveTunedPreview.replace(/¡/g, '');
    return tokenizeWithReplacementRules(fontNormalized, replacementRules, selectedSegment?.category || '');
  }, [liveTunedPreview, replacementRules, selectedSegment?.category]);

  const lookupSnippetInCorpus = async () => {
    if (!selectedSourceSnippet) return;
    try {
      const res = await api.searchCorpus(selectedSourceSnippet);
      setQuickCorpusHits(res.results.slice(0, 6));
    } catch (err: any) {
      notify(err.message, 'error');
    }
  };

  const executePropagate = async () => {
    const origClean = propTermEn.trim();
    const findClean = propFindEs.trim();
    const repClean = propReplaceEs.trim();
    if ((!origClean && !findClean) || !repClean) {
      notify('Completá el término en Idioma Original y el reemplazo.', 'info');
      return;
    }
    try {
      const res = await api.propagateTerm(projectId, {
        find_es: findClean,
        replace_es: repClean,
        term_en_for_glossary: origClean,
        save_to_glossary: Boolean(origClean),
      });
      for (const cand of [findClean, origClean].filter(Boolean)) {
        if (cand.toLowerCase() !== repClean.toLowerCase() && draftEs.toLowerCase().includes(cand.toLowerCase())) {
          const rx = new RegExp(cand.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
          setDraftEs((prev) => prev.replace(rx, repClean));
        }
      }
      const flagged = res.flagged_segments || 0;
      if (res.updated_segments > 0 || flagged > 0) {
        const parts: string[] = [];
        if (res.updated_segments > 0) parts.push(`reemplazado en ${res.updated_segments} textos`);
        if (flagged > 0) parts.push(`${flagged} marcados A VER con sugerencia Lore`);
        notify(`Propagado: ${parts.join(' y ')}.`, 'success');
      } else {
        notify(
          origClean
            ? `Fijado en el Glosario Lore (${origClean} → ${repClean}). No había traducciones previas para actualizar.`
            : `No se encontró "${findClean}" en textos traducidos.`,
          'info'
        );
      }
      setShowPropagateBox(false);
      if (origClean && onGlossaryMutated) onGlossaryMutated();
      onProjectMutated();
      await fetchSegments(true);
    } catch (err: any) {
      notify(err.message, 'error');
    }
  };

  // Global keyboard shortcuts for fast CAT editing
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
        e.preventDefault();
        handleSave(true);
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
        e.preventDefault();
        handleSave(false);
      } else if (e.altKey && e.key.toLowerCase() === 'm') {
        e.preventDefault();
        handleQuickToggleReview();
      } else if (e.altKey && e.key.toLowerCase() === 'r') {
        e.preventDefault();
        jumpToNextReview();
      } else if (e.altKey && e.key === 'ArrowDown') {
        e.preventDefault();
        navigateRelative(1);
      } else if (e.altKey && e.key === 'ArrowUp') {
        e.preventDefault();
        navigateRelative(-1);
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f') {
        e.preventDefault();
        searchInputRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  });

  const statusBadge = (seg: Segment) => {
    if (seg.needs_review) {
      return (
        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-semibold bg-amber-500/20 text-amber-300 border border-amber-500/40">
          <Flag className="w-3 h-3" /> A VER
        </span>
      );
    }
    switch (seg.status) {
      case 'approved':
        return (
          <span className="px-2 py-0.5 rounded text-[11px] font-medium bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
            Aprobado
          </span>
        );
      case 'ai_draft':
        return (
          <span className="px-2 py-0.5 rounded text-[11px] font-medium bg-sky-500/15 text-sky-300 border border-sky-500/30">
            IA
          </span>
        );
      case 'base_match':
        return (
          <span className="px-2 py-0.5 rounded text-[11px] font-medium bg-indigo-500/15 text-indigo-300 border border-indigo-500/30">
            Juego Base
          </span>
        );
      default:
        return (
          <span className="px-2 py-0.5 rounded text-[11px] font-medium bg-slate-700/60 text-slate-400">
            Pendiente
          </span>
        );
    }
  };

  const reviewCountInList = useMemo(
    () => segments.filter((s) => s.needs_review === 1).length,
    [segments]
  );

  return (
    <div className="flex flex-col h-[calc(100vh-64px)]">
      {/* Top Filter & Batch AI Action Bar */}
      <div className="bg-[#121621] border-b border-slate-800/80 px-4 py-2.5 flex flex-wrap items-center justify-between gap-3">
        {/* Category pills */}
        <div className="flex items-center gap-1.5 flex-wrap">
          {CATEGORIES.map((c) => (
            <button
              key={c.id}
              onClick={() => setCategory(c.id)}
              className={`px-3 py-1.5 rounded-md text-xs font-medium transition cursor-pointer ${
                category === c.id
                  ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                  : 'bg-slate-800/60 text-slate-300 hover:bg-slate-800 border border-transparent'
              }`}
            >
              {c.label}
            </button>
          ))}
        </div>

        {/* Search + Status & "A VER" Priority Filter */}
        {category !== 'fm_info' && (
        <div className="flex items-center gap-2 flex-wrap flex-1 justify-end">
          <div className="relative min-w-[230px] max-w-xs flex-1">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              ref={searchInputRef}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Buscar idioma original, traducción, clave o archivo... (Ctrl+F)"
              className="w-full bg-[#0b0d13] border border-slate-700/80 focus:border-amber-500/60 rounded-md pl-8 pr-3 py-1.5 text-xs text-slate-100 outline-none"
            />
          </div>

          <button
            onClick={() => setOnlyReview(!onlyReview)}
            title="Filtrar solo elementos marcados 'A VER' (Alt+R salta al próximo)"
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold border transition cursor-pointer ${
              onlyReview
                ? 'bg-amber-500 text-slate-950 border-amber-400 shadow-sm shadow-amber-500/20'
                : 'bg-amber-500/10 text-amber-300 border-amber-500/35 hover:bg-amber-500/20'
            }`}
          >
            <Flag className="w-3.5 h-3.5" />
            A VER {reviewCountInList > 0 ? `(${reviewCountInList})` : ''}
          </button>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="bg-[#0b0d13] border border-slate-700/80 rounded-md px-2.5 py-1.5 text-xs text-slate-200 outline-none"
          >
            <option value="">Todos los estados</option>
            <option value="pending">Pendientes</option>
            <option value="ai_draft">Borrador IA</option>
            <option value="needs_review">Con revisión A VER</option>
            <option value="with_warnings">Con advertencias</option>
            <option value="approved">Aprobados</option>
            <option value="base_match">Match Juego Base</option>
          </select>

          <button
            onClick={handleResolveLocal}
            title="Traduce al instante ítems simples, llaves, flechas, placas y coincidencias de Glosario/T1/T2 sin gastar IA"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-300 border border-emerald-500/35 cursor-pointer"
          >
            <BookOpen className="w-3.5 h-3.5" />
            Diccionario Local (sin IA)
          </button>

          <button
            type="button"
            onClick={handleAuditArgento}
            disabled={auditingArgento || translating}
            title="Analiza los textos ya traducidos y marca como 'A VER' los que tengan tuteo, español neutro/peninsular ('aquí', 'tienes', 'vosotros', 'coger', etc.) o giros impropios del español argento"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold bg-sky-500/15 hover:bg-sky-500/25 text-sky-300 border border-sky-500/35 disabled:opacity-50 cursor-pointer"
          >
            {auditingArgento ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Eye className="w-3.5 h-3.5" />
            )}
            {auditingArgento ? 'Revisando...' : 'Revisor Argento'}
          </button>

          {stats && (
            <div className="inline-flex items-center gap-2 text-[11px] bg-[#0b0d13] border border-slate-800 px-2.5 py-1.5 rounded-md shrink-0">
              <span className="text-slate-400">
                Pendientes: <strong className="text-slate-200">{stats.pending}</strong>
              </span>
              <span className="text-slate-600">•</span>
              <span className="text-emerald-300">
                Listos: <strong>{stats.done}</strong>
              </span>
            </div>
          )}

          <div className="relative" ref={translateMenuRef}>
            <button
              type="button"
              onClick={() => setShowTranslateMenu((v) => !v)}
              disabled={translating}
              title="Elegir si traducir solo pendientes, solo marcados A VER o retraducir todos los textos"
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md text-xs font-semibold bg-gradient-to-r from-amber-500 to-amber-600 hover:from-amber-400 hover:to-amber-500 text-slate-950 shadow-sm disabled:opacity-50 cursor-pointer"
            >
              <Sparkles className="w-3.5 h-3.5" />
              {translating
                ? `Traduciendo con ${engineLabel}...`
                : category
                ? `Traducir categoría (${engineLabel})`
                : `Traducir con ${engineLabel}`}
              {!translating && <ChevronDown className="w-3.5 h-3.5 opacity-80" />}
            </button>

            {showTranslateMenu && !translating && (
              <div className="absolute right-0 mt-1.5 w-72 z-40 bg-[#131824] border border-slate-700 rounded-lg shadow-2xl py-1 overflow-hidden">
                <button
                  type="button"
                  onClick={() =>
                    handleTranslateCurrentFileOrBatch(category ? 'category' : 'all_pending', 'pending')
                  }
                  className="w-full text-left px-3.5 py-2.5 hover:bg-slate-800/90 transition-colors cursor-pointer border-b border-slate-800/80"
                >
                  <div className="text-xs font-semibold text-amber-300">Solo pendientes</div>
                  <div className="text-[11px] text-slate-400 mt-0.5 leading-snug">
                    Traduce únicamente los textos que todavía están sin traducir.
                  </div>
                </button>
                <button
                  type="button"
                  onClick={() =>
                    handleTranslateCurrentFileOrBatch(category ? 'category' : 'all_pending', 'needs_review')
                  }
                  className="w-full text-left px-3.5 py-2.5 hover:bg-slate-800/90 transition-colors cursor-pointer border-b border-slate-800/80"
                >
                  <div className="text-xs font-semibold text-sky-300">Solo marcados A VER</div>
                  <div className="text-[11px] text-slate-400 mt-0.5 leading-snug">
                    Retraduce los textos marcados para revisión (ideal luego de pasar el Revisor Argento).
                  </div>
                </button>
                <button
                  type="button"
                  onClick={() =>
                    handleTranslateCurrentFileOrBatch(category ? 'category' : 'all_pending', 'all')
                  }
                  className="w-full text-left px-3.5 py-2.5 hover:bg-slate-800/90 transition-colors cursor-pointer"
                >
                  <div className="text-xs font-semibold text-slate-100">Todos (retraducir)</div>
                  <div className="text-[11px] text-slate-400 mt-0.5 leading-snug">
                    Genera una nueva traducción para todos los textos (conserva las anteriores en Versiones guardadas).
                  </div>
                </button>
              </div>
            )}
          </div>
        </div>
        )}
      </div>

      {/* Split Workspace or FM Notes/Description Section */}
      {category === 'fm_info' ? (
        <div className="flex-1 flex flex-col min-h-0 p-4 gap-3 bg-[#0e111a]">
          {fmInfoLoading ? (
            <div className="p-8 text-center text-xs text-slate-400">Cargando descripción y notas de la FM...</div>
          ) : !fmInfoIsFm ? (
            <div className="p-8 text-center text-xs text-slate-400">
              Esta sección aplica a <strong>Fan Missions</strong> (archivos <code>fm.ini</code> o <code>readme.txt</code> en la carpeta de la misión).
            </div>
          ) : fmInfoFiles.length === 0 ? (
            <div className="p-8 text-center text-xs text-slate-400">
              No se encontraron archivos <code>fm.ini</code> ni <code>.txt</code> en la raíz de esta Fan Mission.
            </div>
          ) : (
            (() => {
              const curFile = fmInfoFiles.find((f) => f.rel_path === selectedFmRel) || fmInfoFiles[0];
              const handleSelectFmFile = (rel: string) => {
                const found = fmInfoFiles.find((f) => f.rel_path === rel);
                if (!found) return;
                setSelectedFmRel(found.rel_path);
                setFmInfoDraftEs(found.target_es || '');
                setFmInfoSelRange(null);
                setFmInfoOriginalCollapsed(Boolean(found.has_spanish));
              };
              const handleFmSelectText = () => {
                const el = fmInfoSourceRef.current;
                if (!el) return;
                const start = el.selectionStart;
                const end = el.selectionEnd;
                const sel = el.value.substring(start, end);
                if (sel.trim()) {
                  setFmInfoSelRange({ start, end, text: sel });
                } else {
                  setFmInfoSelRange(null);
                }
              };
              const handleTranslateFmSelection = async (translateAll = false) => {
                if (translationEngine === 'gemini' && !hasApiKey) {
                  onOpenSettings();
                  return;
                }
                const textToTranslate = translateAll
                  ? curFile.source_en
                  : fmInfoSelRange?.text.trim() || '';
                if (!textToTranslate) {
                  notify('Seleccioná primero con el mouse la parte del original que querés traducir.', 'info');
                  return;
                }
                setFmInfoTranslating(true);
                try {
                  const res = await api.translateFmInfoSelection(projectId, textToTranslate);
                  if (translateAll) {
                    setFmInfoDraftEs(res.translated);
                  } else if (fmInfoSelRange) {
                    const selRaw = fmInfoSelRange.text;
                    const leadWs = selRaw.match(/^\s*/)?.[0] || '';
                    const trailWs = selRaw.match(/\s*$/)?.[0] || '';
                    const replacedChunk = `${leadWs}${res.translated.trim()}${trailWs}`;
                    if (fmInfoDraftEs.trim() && fmInfoDraftEs.includes(selRaw)) {
                      setFmInfoDraftEs((prev) => prev.replace(selRaw, replacedChunk));
                    } else {
                      const merged =
                        curFile.source_en.slice(0, fmInfoSelRange.start) +
                        replacedChunk +
                        curFile.source_en.slice(fmInfoSelRange.end);
                      setFmInfoDraftEs(merged);
                    }
                  }
                  setFmInfoSelRange(null);
                  notify(
                    `Traducción generada con ${res.model_used} y copiada al campo editable.`,
                    'success'
                  );
                } catch (err: any) {
                  notify(err.message || 'Error al traducir selección', 'error');
                } finally {
                  setFmInfoTranslating(false);
                }
              };
              const handleSaveFmNotes = async () => {
                setFmInfoSaving(true);
                try {
                  const res = await api.saveFmInfo(projectId, curFile.rel_path, fmInfoDraftEs);
                  setFmInfoFiles((prev) =>
                    prev.map((f) =>
                      f.rel_path === curFile.rel_path
                        ? { ...f, target_es: fmInfoDraftEs, has_spanish: true, saved_path: res.saved_path }
                        : f
                    )
                  );
                  setFmInfoOriginalCollapsed(true);
                  setFmInfoSelRange(null);
                  notify(`Notas guardadas en ${res.saved_path}`, 'success');
                } catch (err: any) {
                  notify(err.message || 'Error al guardar notas', 'error');
                } finally {
                  setFmInfoSaving(false);
                }
              };
              const selCount = fmInfoSelRange?.text.trim().length || 0;
              return (
                <>
                  <div className="flex items-center justify-between gap-3 flex-wrap">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {fmInfoFiles.map((f) => (
                        <button
                          key={f.rel_path}
                          onClick={() => handleSelectFmFile(f.rel_path)}
                          className={`px-3 py-1.5 rounded-md text-xs font-medium border cursor-pointer transition ${
                            curFile.rel_path === f.rel_path
                              ? 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                              : 'bg-slate-800/70 text-slate-300 border-slate-700 hover:bg-slate-800'
                          }`}
                        >
                          {f.rel_path}
                          {f.has_spanish && <span className="ml-1.5 text-emerald-400">✓</span>}
                        </button>
                      ))}
                    </div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <button
                        onClick={() => handleTranslateFmSelection(false)}
                        disabled={fmInfoTranslating || selCount === 0}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold bg-amber-500/20 hover:bg-amber-500/30 text-amber-300 border border-amber-500/40 cursor-pointer disabled:opacity-45"
                      >
                        {fmInfoTranslating ? (
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        ) : (
                          <Sparkles className="w-3.5 h-3.5" />
                        )}
                        {selCount > 0 ? `Traducir selección (${selCount} car.)` : 'Traducir selección'}
                      </button>
                      <button
                        onClick={() => handleTranslateFmSelection(true)}
                        disabled={fmInfoTranslating}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 cursor-pointer disabled:opacity-45"
                      >
                        Traducir todo
                      </button>
                      <button
                        onClick={handleSaveFmNotes}
                        disabled={fmInfoSaving}
                        className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md text-xs font-bold bg-emerald-500 hover:bg-emerald-400 text-slate-950 cursor-pointer disabled:opacity-50"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        {fmInfoSaving ? 'Guardando...' : 'Guardar Notas'}
                      </button>
                    </div>
                  </div>

                  <div
                    className={`flex-1 grid gap-4 min-h-0 ${
                      fmInfoOriginalCollapsed ? 'grid-cols-1' : 'grid-cols-1 lg:grid-cols-2'
                    }`}
                  >
                    {!fmInfoOriginalCollapsed && (
                      <div className="flex flex-col min-h-0 bg-[#0b0d13] border border-slate-800 rounded-lg p-3 gap-2">
                        <div className="flex items-center justify-between gap-2 text-[11px] text-slate-400">
                          <span className="font-semibold text-slate-200 truncate">
                            Original ({curFile.rel_path}) — seleccioná la descripción a traducir
                          </span>
                          {selCount > 0 && (
                            <span className="text-amber-300 font-mono shrink-0">
                              {selCount} car. sel.
                            </span>
                          )}
                        </div>
                        <textarea
                          ref={fmInfoSourceRef}
                          readOnly
                          value={curFile.source_en}
                          onSelect={handleFmSelectText}
                          onMouseUp={handleFmSelectText}
                          onKeyUp={handleFmSelectText}
                          className="flex-1 w-full bg-[#131824] border border-slate-800 rounded p-3 text-xs text-slate-200 font-mono leading-relaxed resize-none outline-none"
                        />
                      </div>
                    )}

                    <div className="flex flex-col min-h-0 bg-[#0b0d13] border border-slate-800 rounded-lg p-3 gap-2">
                      <div className="flex items-center justify-between gap-2 text-[11px] text-slate-400">
                        <span className="font-semibold text-emerald-300">
                          Descripción / Notas en Español (editable)
                        </span>
                        <div className="flex items-center gap-2 shrink-0">
                          <span className="font-mono text-[10px] truncate max-w-[220px]" title={curFile.saved_path}>
                            {curFile.saved_rel_path || curFile.rel_path}
                          </span>
                          <button
                            type="button"
                            onClick={() => setFmInfoOriginalCollapsed((v) => !v)}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-[10px] cursor-pointer"
                          >
                            <Eye className="w-3 h-3" />
                            {fmInfoOriginalCollapsed ? 'Mostrar original EN' : 'Ocultar original EN'}
                          </button>
                        </div>
                      </div>
                      <textarea
                        value={fmInfoDraftEs}
                        onChange={(e) => setFmInfoDraftEs(e.target.value)}
                        placeholder="Seleccioná la parte descriptiva del original a la izquierda y tocá 'Traducir selección' — se copiará todo el archivo acá con esa parte traducida para editar y guardar."
                        className="flex-1 w-full bg-[#131824] border border-slate-700 focus:border-amber-500/60 rounded p-3 text-xs text-slate-100 font-mono leading-relaxed resize-none outline-none"
                      />
                    </div>
                  </div>
                </>
              );
            })()
          )}
        </div>
      ) : (
      <div className="flex-1 grid grid-cols-12 min-h-0">
        {/* LEFT PANE: Scannable Segment List */}
        <div className="col-span-5 lg:col-span-4 border-r border-slate-800/80 bg-[#0e111a] overflow-y-auto">
          {loading ? (
            <div className="p-8 text-center text-xs text-slate-400">Cargando textos de la misión...</div>
          ) : segments.length === 0 ? (
            <div className="p-8 text-center text-xs text-slate-400">
              No hay segmentos que coincidan con el filtro actual.
            </div>
          ) : (
            <div className="divide-y divide-slate-800/60 select-none">
              {segments.map((seg) => {
                const active = seg.id === selectedId;
                const inSelection = selectedIds.includes(seg.id);
                const hasError = seg.issues?.some((i) => i.level === 'error');
                const hasWarning = !hasError && Boolean(seg.issues && seg.issues.length > 0);
                return (
                  <button
                    key={seg.id}
                    onClick={(e) => handleSegmentRowClick(seg, e)}
                    title="Clic para editar • Shift+clic o Ctrl+clic para seleccionar varios"
                    className={`w-full text-left px-3.5 py-3 transition block cursor-pointer ${
                      active
                        ? 'bg-amber-500/15 border-l-2 border-l-amber-400'
                        : inSelection
                        ? 'bg-amber-500/10 border-l-2 border-l-amber-500/70'
                        : 'hover:bg-slate-800/40 border-l-2 border-l-transparent'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <span className="text-[11px] font-mono text-amber-300/90 truncate">
                          {seg.file_rel_path}
                        </span>
                        <span className="text-[10px] font-mono text-slate-500">• {seg.entry_key}</span>
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        {seg.template_group && (
                          <span
                            title="Grupo de plantilla con código numérico variable (se propaga automáticamente)"
                            className="px-1.5 py-0.5 rounded text-[10px] bg-purple-500/20 text-purple-300 border border-purple-500/30"
                          >
                            Plantilla
                          </span>
                        )}
                        {hasError && <AlertTriangle className="w-3.5 h-3.5 text-rose-400" />}
                        {hasWarning && <AlertTriangle className="w-3.5 h-3.5 text-amber-400" />}
                        {statusBadge(seg)}
                      </div>
                    </div>

                    <p className="text-xs text-slate-300 line-clamp-2 leading-relaxed">{seg.source_en}</p>
                    {seg.target_es && (
                      <p className="text-xs text-emerald-300/90 line-clamp-2 mt-1 leading-relaxed">
                        {applyReplacementRulesClient(seg.target_es, replacementRules, seg.category)}
                      </p>
                    )}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* RIGHT PANE: Deep Contextual Editor, Bulk Multi-Select Actions, or Empty State */}
        <div className="col-span-7 lg:col-span-8 bg-[#0b0d13] overflow-y-auto flex flex-col">
          {selectedIds.length > 1 ? (
            <div className="p-5 space-y-4 max-w-5xl w-full mx-auto">
              <div className="flex flex-wrap items-center justify-between gap-3 bg-[#131824] border border-amber-500/35 rounded-lg px-4 py-3">
                <div>
                  <h3 className="text-sm font-bold text-amber-300">
                    Selección múltiple — {selectedSegments.length} textos seleccionados
                  </h3>
                  <p className="text-[11px] text-slate-400 mt-0.5">
                    Mantené <kbd className="px-1 py-0.5 rounded bg-slate-800 text-slate-200">Shift</kbd> para ampliar el
                    rango o <kbd className="px-1 py-0.5 rounded bg-slate-800 text-slate-200">Ctrl</kbd> para sumar/quitar
                    ítems individuales.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    if (selectedSegment) {
                      selectSegmentObj(selectedSegment);
                    } else {
                      setSelectedIds([]);
                    }
                  }}
                  className="px-3 py-1.5 rounded-md text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 cursor-pointer"
                >
                  Limpiar selección
                </button>
              </div>

              {/* Bulk Actions Bar */}
              <div className="flex flex-wrap items-center gap-2.5 bg-[#121622] border border-slate-800 rounded-lg p-3.5">
                {selectedSegments.some((s) => (s.reference_es || '').trim().length > 0) && (
                  <button
                    type="button"
                    disabled={bulkBusy || translating}
                    onClick={async () => {
                      const copyable = selectedSegments.filter((s) => (s.reference_es || '').trim().length > 0);
                      if (copyable.length === 0) return;
                      setBulkBusy(true);
                      try {
                        for (const seg of copyable) {
                          await api.updateSegment(seg.id, {
                            target_es: seg.reference_es || '',
                            register_hint: seg.register_hint || 'garrett',
                            status: 'approved',
                            needs_review: false,
                            review_flags: seg.review_flags || [],
                            translator_note: seg.translator_note || '',
                            propagate_template: false,
                          });
                        }
                        notify(
                          `Se copió la referencia en español a tu traducción en ${copyable.length} textos.`,
                          'success'
                        );
                        onProjectMutated();
                        await fetchSegments(true);
                      } catch (err: any) {
                        notify(err.message || 'Error al copiar traducciones', 'error');
                      } finally {
                        setBulkBusy(false);
                      }
                    }}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-semibold bg-indigo-500/20 hover:bg-indigo-500/35 text-indigo-200 border border-indigo-500/40 disabled:opacity-50 cursor-pointer"
                  >
                    <CopyCheck className="w-3.5 h-3.5" />
                    Copiar a mi traducción (
                    {selectedSegments.filter((s) => (s.reference_es || '').trim().length > 0).length})
                  </button>
                )}

                <button
                  type="button"
                  disabled={bulkBusy || translating}
                  onClick={() => handleTranslateCurrentFileOrBatch('selection')}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-semibold bg-gradient-to-r from-amber-500 to-amber-600 hover:from-amber-400 hover:to-amber-500 text-slate-950 shadow-sm disabled:opacity-50 cursor-pointer"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  Traducir con {engineLabel} ({selectedSegments.length})
                </button>

                <button
                  type="button"
                  disabled={bulkBusy || translating}
                  onClick={async () => {
                    if (selectedSegments.length === 0) return;
                    setBulkBusy(true);
                    try {
                      for (const seg of selectedSegments) {
                        await api.toggleReview(seg.id, { needs_review: true });
                      }
                      notify(`${selectedSegments.length} textos marcados como "A VER".`, 'info');
                      onProjectMutated();
                      await fetchSegments(true);
                    } catch (err: any) {
                      notify(err.message || 'Error al marcar A VER', 'error');
                    } finally {
                      setBulkBusy(false);
                    }
                  }}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-semibold bg-amber-500/15 hover:bg-amber-500/25 text-amber-300 border border-amber-500/40 disabled:opacity-50 cursor-pointer"
                >
                  <Flag className="w-3.5 h-3.5" />
                  Marcar A VER ({selectedSegments.length})
                </button>
              </div>

              {/* Selected Segments Preview List */}
              <div className="bg-[#111520] border border-slate-800 rounded-lg divide-y divide-slate-800/70 max-h-[60vh] overflow-y-auto">
                {selectedSegments.map((seg) => (
                  <div key={seg.id} className="px-4 py-3 space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="text-[11px] font-mono text-amber-300 truncate">{seg.file_rel_path}</span>
                        <span className="text-[10px] font-mono text-slate-500">[{seg.entry_key}]</span>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        {seg.reference_es && seg.reference_es.trim() && (
                          <span className="px-1.5 py-0.5 rounded text-[10px] bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
                            Con ref. ES
                          </span>
                        )}
                        {statusBadge(seg)}
                      </div>
                    </div>
                    <p className="text-xs text-slate-300 line-clamp-2">{seg.source_en}</p>
                    {seg.target_es ? (
                      <p className="text-xs text-emerald-300/90 line-clamp-2">
                        {applyReplacementRulesClient(seg.target_es, replacementRules, seg.category)}
                      </p>
                    ) : seg.reference_es && seg.reference_es.trim() ? (
                      <p className="text-xs text-indigo-300/80 line-clamp-2">Ref: {seg.reference_es}</p>
                    ) : null}
                  </div>
                ))}
              </div>
            </div>
          ) : !selectedSegment ? (
            <div className="flex-1 flex items-center justify-center text-sm text-slate-500">
              Seleccioná un texto a la izquierda para editarlo.
            </div>
          ) : (
            <div className="p-5 space-y-4 max-w-5xl w-full mx-auto">
              {/* Editor Top Header */}
              <div className="flex flex-wrap items-center justify-between gap-3 bg-[#131824] border border-slate-800 rounded-lg px-4 py-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-mono text-amber-400 font-semibold">
                      {selectedSegment.file_rel_path}
                    </span>
                    <span className="text-xs font-mono text-slate-400">[{selectedSegment.entry_key}]</span>
                    {selectedSegment.template_group && (
                      <span className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded bg-purple-500/20 text-purple-300 border border-purple-500/30">
                        <Layers className="w-3 h-3" /> Vinculado a notas gemelas (conserva cada código)
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-2 flex-wrap">
                  <button
                    onClick={() => handleTranslateCurrentFileOrBatch('single')}
                    disabled={translating}
                    title={`Traduce únicamente este segmento actual con ${engineLabel}`}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium bg-amber-500/15 hover:bg-amber-500/25 text-amber-300 border border-amber-500/35 cursor-pointer disabled:opacity-50"
                  >
                    <Sparkles className="w-3.5 h-3.5" />
                    Traducir solo este texto
                  </button>

                  {fileSiblings.length > 1 && (
                    <button
                      onClick={() => handleTranslateCurrentFileOrBatch('file')}
                      disabled={translating}
                      title="Traduce todas las páginas/entradas de este archivo juntas manteniendo cohesión narrativa"
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium bg-sky-500/15 hover:bg-sky-500/25 text-sky-300 border border-sky-500/35 cursor-pointer disabled:opacity-50"
                    >
                      <Wand2 className="w-3.5 h-3.5" />
                      Traducir archivo completo ({fileSiblings.length} págs.)
                    </button>
                  )}

                  <button
                    onClick={handleQuickToggleReview}
                    title="Atajo: Alt+M"
                    className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold border transition cursor-pointer ${
                      draftNeedsReview
                        ? 'bg-amber-500 text-slate-950 border-amber-400'
                        : 'bg-slate-800 text-amber-300 border-amber-500/30 hover:bg-amber-500/15'
                    }`}
                  >
                    <Flag className="w-3.5 h-3.5" />
                    {draftNeedsReview ? 'Marcado A VER (Alt+M)' : 'Marcar A VER (Alt+M)'}
                  </button>

                  <div className="flex items-center border border-slate-700 rounded-md overflow-hidden">
                    <button
                      onClick={() => navigateRelative(-1)}
                      title="Anterior (Alt+↑)"
                      className="p-1.5 bg-slate-800/70 hover:bg-slate-700 text-slate-300 cursor-pointer"
                    >
                      <ChevronUp className="w-4 h-4" />
                    </button>
                    <button
                      onClick={() => navigateRelative(1)}
                      title="Siguiente (Alt+↓)"
                      className="p-1.5 bg-slate-800/70 hover:bg-slate-700 text-slate-300 cursor-pointer"
                    >
                      <ChevronDown className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              </div>

              {/* Multi-page book / paired goal sibling strip */}
              {fileSiblings.length > 1 && (
                <div className="flex items-center gap-1.5 overflow-x-auto pb-1">
                  <span className="text-[11px] text-slate-400 mr-1 shrink-0">En este archivo:</span>
                  {fileSiblings.map((sib) => (
                    <button
                      key={sib.id}
                      onClick={() => selectSegmentObj(sib)}
                      className={`px-2.5 py-1 rounded text-xs font-mono shrink-0 border cursor-pointer ${
                        sib.id === selectedSegment.id
                          ? 'bg-amber-500/20 text-amber-300 border-amber-500/40 font-semibold'
                          : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-slate-200'
                      }`}
                    >
                      {sib.entry_key}
                      {sib.needs_review ? ' 🚩' : sib.target_es ? ' ✓' : ''}
                    </button>
                  ))}
                </div>
              )}

              {/* Source English Box + Selection Quick Tools */}
              <div className="bg-[#121622] border border-slate-800 rounded-lg p-4">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Texto en Idioma Original — seleccioná cualquier palabra para consultar Lore o marcar A VER
                  </span>
                  <span className="text-[11px] text-slate-500">{selectedSegment.source_en.length} caract.</span>
                </div>
                <div
                  onMouseUp={handleSourceMouseUp}
                  className="text-sm text-slate-100 whitespace-pre-wrap leading-relaxed font-serif bg-[#0b0e16] p-3.5 rounded border border-slate-800/90 select-text"
                >
                  {selectedSegment.source_en}
                </div>

                {selectedSourceSnippet && (
                  <div className="mt-2.5 flex flex-wrap items-center gap-2 bg-slate-900/90 border border-slate-700/80 rounded-md px-3 py-2">
                    <span className="text-xs text-amber-300 font-medium">
                      Selección: "{selectedSourceSnippet}"
                    </span>
                    <button
                      onClick={lookupSnippetInCorpus}
                      className="px-2.5 py-1 rounded text-xs bg-indigo-500/20 text-indigo-300 border border-indigo-500/30 hover:bg-indigo-500/30 cursor-pointer"
                    >
                      🔍 Buscar en Corpus T1/T2
                    </button>
                    <button
                      onClick={() => {
                        setManualFlagEn(selectedSourceSnippet);
                        setShowManualFlagBox(true);
                      }}
                      className="px-2.5 py-1 rounded text-xs bg-amber-500/20 text-amber-300 border border-amber-500/30 hover:bg-amber-500/30 cursor-pointer"
                    >
                      🚩 Marcar término "A VER"
                    </button>
                    <button
                      onClick={() => onQuickAddGlossary(selectedSourceSnippet)}
                      className="px-2.5 py-1 rounded text-xs bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 hover:bg-emerald-500/30 cursor-pointer"
                    >
                      📖 Fijar en Glosario
                    </button>
                  </div>
                )}

                {quickCorpusHits && (
                  <div className="mt-2.5 bg-[#0b0e16] border border-indigo-500/30 rounded-md p-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-indigo-300">
                        Cómo se tradujo "{selectedSourceSnippet}" en Thief 1 &amp; 2 originales:
                      </span>
                      <button
                        onClick={() => setQuickCorpusHits(null)}
                        className="text-xs text-slate-400 hover:text-slate-200 cursor-pointer"
                      >
                        Cerrar
                      </button>
                    </div>
                    {quickCorpusHits.length === 0 ? (
                      <p className="text-xs text-slate-400">Sin coincidencias exactas en el juego base.</p>
                    ) : (
                      quickCorpusHits.map((h) => (
                        <div key={h.id} className="text-xs border-t border-slate-800 pt-1.5">
                          <span className="text-[10px] font-mono text-slate-400">
                            [{h.game} • {h.file_key} • {h.entry_key}]
                          </span>
                          {h.text_en && <p className="text-slate-400 line-clamp-2">EN: {h.text_en}</p>}
                          <p className="text-emerald-300 line-clamp-2">ES: {h.text_es}</p>
                        </div>
                      ))
                    )}
                  </div>
                )}
              </div>

              {/* Existing Spanish Reference Box (shown for Base Games T1/T2 or FMs with prior Spanish translation) */}
              {selectedSegment.reference_es && selectedSegment.reference_es.trim() && (
                <div className="bg-indigo-950/20 border border-indigo-500/35 rounded-lg p-3.5 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-indigo-300">
                      Referencia en Español Existente (Juego Original / Tradu previa — usada por Gemini al adaptar)
                    </span>
                    <button
                      onClick={() => setDraftEs(selectedSegment.reference_es || '')}
                      className="px-2.5 py-1 rounded text-[11px] font-semibold bg-indigo-500/20 hover:bg-indigo-500/35 text-indigo-200 border border-indigo-500/40 cursor-pointer"
                    >
                      Copiar a mi traducción
                    </button>
                  </div>
                  <div className="text-xs text-indigo-100/90 whitespace-pre-wrap leading-relaxed bg-[#0b0e16] p-3 rounded border border-indigo-500/20">
                    {selectedSegment.reference_es}
                  </div>
                </div>
              )}

              {/* "A VER" Interactive Review Flags Panel */}
              {(draftFlags.length > 0 || showManualFlagBox) && (
                <div className="bg-amber-950/20 border border-amber-500/40 rounded-lg p-4 space-y-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <Flag className="w-4 h-4 text-amber-400" />
                      <h4 className="text-xs font-bold uppercase tracking-wider text-amber-300">
                        Puntos marcados "A VER" en este texto ({draftFlags.length})
                      </h4>
                    </div>
                    <button
                      onClick={() => setShowManualFlagBox(!showManualFlagBox)}
                      className="text-xs text-amber-300 hover:underline cursor-pointer"
                    >
                      + Agregar nota "A VER"
                    </button>
                  </div>

                  {showManualFlagBox && (
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-2 bg-[#0b0d13] p-3 rounded border border-amber-500/30">
                      <input
                        value={manualFlagEn}
                        onChange={(e) => setManualFlagEn(e.target.value)}
                        placeholder="Término o frase en Idioma Original..."
                        className="bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-xs text-slate-100"
                      />
                      <input
                        value={manualFlagReason}
                        onChange={(e) => setManualFlagReason(e.target.value)}
                        placeholder="Motivo o duda a resolver..."
                        className="bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-xs text-slate-100"
                      />
                      <button
                        onClick={handleAddManualFlag}
                        className="bg-amber-500 text-slate-950 font-semibold rounded px-3 py-1.5 text-xs cursor-pointer"
                      >
                        Guardar marca A VER
                      </button>
                    </div>
                  )}

                  <div className="space-y-2.5">
                    {draftFlags.map((flag, idx) => {
                      const loreMatch = matchedGlossary.find(
                        (g) => g.term_en.toLowerCase() === flag.term_en.trim().toLowerCase()
                      );
                      const hasAnyAlts =
                        Boolean(loreMatch) || (flag.alternatives && flag.alternatives.length > 0);
                      return (
                        <div
                          key={idx}
                          className="bg-[#0e121b] border border-amber-500/25 rounded-md p-3 flex flex-col gap-2"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div>
                              <span className="text-xs font-mono font-semibold text-amber-200">
                                "{flag.term_en}"
                              </span>
                              {flag.term_es && (
                                <span className="text-xs text-emerald-300 ml-2">→ "{flag.term_es}"</span>
                              )}
                              <p className="text-xs text-slate-400 mt-0.5">{flag.reason}</p>
                            </div>
                            <div className="flex items-center gap-1.5 shrink-0">
                              {(flag.term_es || loreMatch) && (
                                <button
                                  onClick={() => {
                                    setPropFindEs(flag.term_es || '');
                                    setPropReplaceEs(loreMatch?.term_es || flag.term_es || '');
                                    setPropTermEn(flag.term_en);
                                    setShowPropagateBox(true);
                                  }}
                                  className="text-[11px] px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
                                >
                                  Propagar / Glosario
                                </button>
                              )}
                            </div>
                          </div>

                          {hasAnyAlts && (
                            <div className="flex items-center gap-1.5 flex-wrap">
                              <span className="text-[11px] text-slate-400">Alternativas sugeridas (clic para aplicar):</span>
                              {loreMatch && (
                                <button
                                  onClick={() => applyAlternativeChip(idx, loreMatch.term_es)}
                                  title={`Término oficial del Glosario Lore (${loreMatch.term_en} → ${loreMatch.term_es})`}
                                  className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-violet-500/25 hover:bg-violet-500/40 text-violet-200 border border-violet-400/50 transition cursor-pointer"
                                >
                                  Lore: {loreMatch.term_es}
                                </button>
                              )}
                              {(flag.alternatives || [])
                                .filter((alt) => !loreMatch || alt.toLowerCase() !== loreMatch.term_es.toLowerCase())
                                .map((alt, aIdx) => (
                                  <button
                                    key={aIdx}
                                    onClick={() => applyAlternativeChip(idx, alt)}
                                    className="px-2.5 py-0.5 rounded-full text-xs bg-amber-500/15 hover:bg-amber-500/30 text-amber-200 border border-amber-500/30 transition cursor-pointer"
                                  >
                                    {alt}
                                  </button>
                                ))}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Live Lore Glossary Suggestions matched from English source */}
              {matchedGlossary.length > 0 && (
                <div className="bg-violet-950/20 border border-violet-500/40 rounded-lg px-3.5 py-2.5 flex items-center gap-2 flex-wrap">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-violet-300 shrink-0">
                    Glosario Lore:
                  </span>
                  {matchedGlossary.map((g) => (
                    <div key={g.id} className="inline-flex items-center rounded-full bg-violet-500/20 border border-violet-400/45 overflow-hidden">
                      <button
                        type="button"
                        onClick={() => {
                          const rxEn = new RegExp(g.term_en.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
                          if (rxEn.test(draftEs)) {
                            setDraftEs((prev) => prev.replace(rxEn, g.term_es));
                          } else {
                            setDraftEs((prev) => (prev ? `${prev} ${g.term_es}` : g.term_es));
                          }
                          notify(`Lore aplicado: "${g.term_es}"`, 'info');
                        }}
                        title={`Clic para insertar o reemplazar "${g.term_en}" por "${g.term_es}" en la traducción`}
                        className="px-2.5 py-0.5 text-xs text-violet-100 hover:bg-violet-500/30 cursor-pointer"
                      >
                        <span className="text-violet-300/80">{g.term_en}</span> →{' '}
                        <strong className="text-violet-100">{g.term_es}</strong>
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setPropTermEn(g.term_en);
                          setPropReplaceEs(g.term_es);
                          setPropFindEs(selectedTargetSnippet || '');
                          setShowPropagateBox(true);
                        }}
                        title="Abrir Propagar término prellenado con este Lore"
                        className="px-2 py-0.5 text-[10px] font-semibold bg-violet-500/30 hover:bg-violet-500/50 text-violet-100 border-l border-violet-400/40 cursor-pointer"
                      >
                        Propagar
                      </button>
                    </div>
                  ))}
                </div>
              )}

              {/* Optional Propagate Term Box */}
              {showPropagateBox && (
                <div className="bg-[#131926] border border-sky-500/40 rounded-lg p-3.5 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-sky-300">
                      Propagar término en toda la misión y fijar en el Glosario
                    </span>
                    <button
                      onClick={() => setShowPropagateBox(false)}
                      className="text-xs text-slate-400 hover:text-slate-200 cursor-pointer"
                    >
                      Cerrar
                    </button>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                    <input
                      value={propTermEn}
                      onChange={(e) => setPropTermEn(e.target.value)}
                      placeholder="Idioma Original (ej: Hoofed Liar)"
                      className="bg-[#0b0d13] border border-slate-700 rounded px-2.5 py-1.5 text-xs"
                    />
                    <input
                      value={propReplaceEs}
                      onChange={(e) => setPropReplaceEs(e.target.value)}
                      placeholder="Reemplazar por (ej: El Chamuyo con Cascos)"
                      className="bg-[#0b0d13] border border-slate-700 rounded px-2.5 py-1.5 text-xs"
                    />
                    <button
                      onClick={executePropagate}
                      className="bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold rounded px-3 py-1.5 text-xs cursor-pointer"
                    >
                      Aplicar en toda la FM
                    </button>
                  </div>
                </div>
              )}

              {/* Target Argentine Spanish Editor */}
              <div className="bg-[#121622] border border-slate-800 rounded-lg p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
                    Traducción Editable (Español Argentino — Lore Thief)
                  </span>
                  <div className="flex items-center gap-3 text-[11px] text-slate-400">
                    <span>
                      {draftEs.length} caract. ({draftEs.split('\n').length} líneas)
                    </span>
                    <button
                      onClick={() => {
                        setManualFlagEn('');
                        setShowManualFlagBox(true);
                      }}
                      className="text-amber-300 hover:underline cursor-pointer"
                    >
                      + Nota A VER
                    </button>
                    <button
                      onClick={() => {
                        if (!showPropagateBox) {
                          if (selectedSourceSnippet) setPropTermEn(selectedSourceSnippet);
                          if (selectedTargetSnippet) setPropReplaceEs(selectedTargetSnippet);
                          setPropFindEs('');
                        }
                        setShowPropagateBox(!showPropagateBox);
                      }}
                      className="text-sky-300 hover:underline cursor-pointer"
                    >
                      Propagar término
                    </button>
                  </div>
                </div>

                {/* Saved Model Translation Variants for instant comparison/rollback */}
                {selectedSegment.variants && selectedSegment.variants.length > 0 && (
                  <div className="flex items-center gap-1.5 flex-wrap bg-[#0b0d13] border border-slate-800 rounded-md px-2.5 py-1.5">
                    <span className="text-[11px] text-slate-400 font-medium shrink-0">
                      Versiones guardadas:
                    </span>
                    {selectedSegment.variants.map((v) => {
                      const isActive = v.target_es.trim() === draftEs.trim();
                      return (
                        <button
                          key={v.id}
                          type="button"
                          onClick={() => setDraftEs(v.target_es)}
                          title={v.target_es}
                          className={`px-2 py-0.5 rounded text-[11px] font-mono border transition cursor-pointer ${
                            isActive
                              ? 'bg-emerald-500/20 text-emerald-200 border-emerald-500/50 font-semibold'
                              : 'bg-slate-800/80 hover:bg-slate-700 text-slate-300 border-slate-700'
                          }`}
                        >
                          {v.model_label}
                        </button>
                      );
                    })}
                  </div>
                )}

                <textarea
                  ref={textareaRef}
                  value={draftEs}
                  onChange={(e) => setDraftEs(e.target.value)}
                  onMouseUp={handleTargetSelect}
                  onKeyUp={handleTargetSelect}
                  rows={Math.max(5, Math.min(14, draftEs.split('\n').length + 2))}
                  placeholder="Escribí o generá con Gemini la traducción al español argentino... (seleccioná cualquier palabra para agregarla al diccionario de Reemplazar)"
                  className="w-full bg-[#090b10] border border-slate-700 focus:border-amber-500 rounded-md p-3.5 text-sm text-slate-100 leading-relaxed outline-none font-sans resize-y"
                />

                {selectedTargetSnippet && (
                  <div className="flex flex-wrap items-center gap-2 bg-teal-950/30 border border-teal-500/40 rounded-md px-3 py-2">
                    <span className="text-xs text-teal-200 font-medium">
                      Palabra seleccionada: <code className="font-mono font-bold">"{selectedTargetSnippet}"</code>
                    </span>
                    <input
                      value={quickReplaceWith}
                      onChange={(e) => setQuickReplaceWith(e.target.value)}
                      onKeyDown={(e) => e.key === 'Enter' && (e.preventDefault(), handleQuickSaveReplacement())}
                      placeholder="Reemplazar siempre por..."
                      className="bg-[#090b10] border border-teal-500/40 rounded px-2.5 py-1 text-xs text-slate-100 outline-none min-w-[160px]"
                    />
                    <button
                      onClick={handleQuickSaveReplacement}
                      className="px-2.5 py-1 rounded text-xs font-semibold bg-teal-500 hover:bg-teal-400 text-slate-950 cursor-pointer"
                    >
                      Guardar en Reemplazar
                    </button>
                    <button
                      onClick={() => onOpenReplaceForWord(selectedTargetSnippet)}
                      className="px-2.5 py-1 rounded text-xs bg-slate-800 hover:bg-slate-700 text-teal-300 border border-teal-500/30 cursor-pointer"
                    >
                      Abrir en pestaña Reemplazar
                    </button>
                    <button
                      onClick={() => setSelectedTargetSnippet('')}
                      className="text-xs text-slate-400 hover:text-slate-200 ml-auto cursor-pointer"
                    >
                      ✕
                    </button>
                  </div>
                )}

                {/* Real-time Gameplay & Font Warnings */}
                {(missingNumbers.length > 0 || (selectedSegment.issues && selectedSegment.issues.length > 0)) && (
                  <div className="space-y-1.5">
                    {missingNumbers.length > 0 && (
                      <div className="flex items-center gap-2 text-xs bg-rose-500/15 border border-rose-500/40 text-rose-200 px-3 py-2 rounded">
                        <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
                        <span>
                          <strong>¡Atención código/número de juego!</strong> En el original figura{' '}
                          <code className="font-mono bg-rose-950 px-1 rounded">{missingNumbers.join(', ')}</code> y no
                          aparece igual en la traducción.
                        </span>
                      </div>
                    )}
                    {selectedSegment.issues
                      ?.filter((i) => i.code !== 'missing_number')
                      .map((iss, idx) => (
                        <div
                          key={idx}
                          className="flex items-center gap-2 text-xs bg-amber-500/10 border border-amber-500/30 text-amber-200 px-3 py-2 rounded"
                        >
                          <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
                          <span>{iss.message}</span>
                        </div>
                      ))}
                  </div>
                )}

                {/* Translator note + Save / Approve Action Row */}
                <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                  <input
                    value={draftNote}
                    onChange={(e) => setDraftNote(e.target.value)}
                    placeholder="Nota del traductor (contexto, razón del giro argentino, etc.)..."
                    className="flex-1 min-w-[220px] bg-[#090b10] border border-slate-800 rounded px-3 py-1.5 text-xs text-slate-300 outline-none"
                  />

                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => handleSave(false, true)}
                      className="px-3 py-2 rounded-md text-xs font-medium bg-amber-500/15 hover:bg-amber-500/25 text-amber-300 border border-amber-500/35 cursor-pointer"
                    >
                      Guardar como "A VER"
                    </button>
                    <button
                      onClick={() => handleSave(false)}
                      title="Atajo: Ctrl+S"
                      className="px-3 py-2 rounded-md text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
                    >
                      Guardar (Ctrl+S)
                    </button>
                    <button
                      onClick={() => handleSave(true, false)}
                      title="Aprueba el segmento, guarda tu ajuste en la Memoria de Estilo y avanza al siguiente (Ctrl+Enter)"
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md text-xs font-bold bg-emerald-500 hover:bg-emerald-400 text-slate-950 shadow-sm cursor-pointer"
                    >
                      <CheckCircle2 className="w-4 h-4" />
                      Aprobar y Siguiente (Ctrl+Enter)
                    </button>
                  </div>
                </div>
              </div>

              {/* Live In-Game Parchment / Font Preview */}
              {draftEs.trim() && (
                <div className="bg-[#121622] border border-slate-800 rounded-lg p-4">
                  <div className="flex items-center justify-between mb-2">
                    <button
                      onClick={() => setShowParchmentPreview(!showParchmentPreview)}
                      className="inline-flex items-center gap-1.5 text-xs font-semibold text-amber-300/90 cursor-pointer"
                    >
                      <Eye className="w-3.5 h-3.5" />
                      Vista Previa In-Game ({selectedSegment.category === 'books' ? 'Pergamino TEXTFONT.FON — sin ¿ ni ¡' : 'HUD / Objetivos FONTAA.FON'})
                    </button>
                    <span className="text-[11px] text-slate-500">Codificación binaria: Thief-MXP-ES (ñ=0xA5)</span>
                  </div>
                  {showParchmentPreview && (
                    <div className="space-y-2">
                      <div
                        className={
                          selectedSegment.category === 'books'
                            ? 'parchment-preview rounded-md p-5 max-w-xl mx-auto whitespace-pre-wrap text-[15px] leading-relaxed'
                            : 'bg-black/85 border border-amber-500/30 rounded-md p-4 text-amber-100 font-serif whitespace-pre-wrap text-sm'
                        }
                      >
                        {previewTokens.map((tok, tIdx) =>
                          tok.rule ? (
                            <button
                              key={tIdx}
                              type="button"
                              onClick={() => onEditReplacementRule(tok.rule!)}
                              title={`Palabra de diccionario de reemplazos ("${tok.rule.find_text}" → "${tok.rule.replace_text}"). Clic para editar en la pestaña Reemplazar.`}
                              className={
                                selectedSegment.category === 'books'
                                  ? 'inline px-1 rounded bg-teal-900/20 text-teal-950 font-semibold border-b-2 border-teal-700 hover:bg-teal-700/30 transition cursor-pointer'
                                  : 'inline px-1 rounded bg-teal-500/25 text-teal-200 font-semibold border-b border-teal-400 hover:bg-teal-500/40 transition cursor-pointer'
                              }
                            >
                              {tok.text}
                            </button>
                          ) : (
                            <React.Fragment key={tIdx}>{tok.text}</React.Fragment>
                          )
                        )}
                      </div>
                      {previewTokens.some((t) => t.rule) && (
                        <p className="text-[11px] text-teal-300/90 text-center">
                          Las palabras destacadas pertenecen al diccionario <strong>Reemplazar</strong> — hacé clic en
                          cualquiera para editar su regla.
                        </p>
                      )}
                    </div>
                  )}
                </div>
              )}

              {/* Keyboard Shortcuts Legend */}
              <div className="flex flex-wrap items-center gap-4 text-[11px] text-slate-500 px-1">
                <span><kbd className="px-1.5 py-0.5 bg-slate-800 rounded text-slate-300">Ctrl+Enter</kbd> Aprobar, aprender y siguiente</span>
                <span><kbd className="px-1.5 py-0.5 bg-slate-800 rounded text-slate-300">Alt+M</kbd> Marcar/Quitar A VER</span>
                <span><kbd className="px-1.5 py-0.5 bg-slate-800 rounded text-slate-300">Alt+R</kbd> Ir al próximo A VER</span>
                <span><kbd className="px-1.5 py-0.5 bg-slate-800 rounded text-slate-300">Alt+↑/↓</kbd> Anterior/Siguiente</span>
              </div>
            </div>
          )}
        </div>
      </div>
      )}

      {/* Blocking Gemini Translation Progress / Result Modal */}
      {translateModal && (
        <div className="fixed inset-0 z-[60] bg-black/75 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-[#131824] border border-slate-700 rounded-xl max-w-md w-full p-5 space-y-4 shadow-2xl">
            <div className="flex items-center gap-3">
              {translateModal.phase === 'running' ? (
                <Loader2 className="w-6 h-6 text-amber-400 animate-spin shrink-0" />
              ) : translateModal.phase === 'success' ? (
                <CheckCircle2 className="w-6 h-6 text-emerald-400 shrink-0" />
              ) : (
                <AlertTriangle className="w-6 h-6 text-rose-400 shrink-0" />
              )}
              <div>
                <h3
                  className={`text-sm font-bold ${
                    translateModal.phase === 'running'
                      ? 'text-amber-300'
                      : translateModal.phase === 'success'
                      ? 'text-emerald-300'
                      : translateModal.phase === 'cancelled'
                      ? 'text-sky-300'
                      : 'text-rose-300'
                  }`}
                >
                  {translateModal.title}
                </h3>
                <p className="text-xs text-slate-300 mt-0.5 whitespace-pre-wrap">{translateModal.detail}</p>
              </div>
            </div>

            {translateModal.batchTotal && translateModal.batchTotal > 0 && (
              <div className="space-y-1.5">
                <div className="flex items-center justify-between text-[11px] text-slate-400">
                  <span>
                    Progreso: {translateModal.batchCurrent ?? 0} / {translateModal.batchTotal} lotes
                  </span>
                  <span className="font-mono text-amber-300">
                    {Math.round(((translateModal.batchCurrent ?? 0) / translateModal.batchTotal) * 100)}%
                  </span>
                </div>
                <div className="w-full h-2 rounded-full bg-slate-800 overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-amber-500 to-emerald-400 transition-all duration-300"
                    style={{
                      width: `${Math.min(
                        100,
                        Math.round(((translateModal.batchCurrent ?? 0) / translateModal.batchTotal) * 100)
                      )}%`,
                    }}
                  />
                </div>
              </div>
            )}

            {translateModal.stats && (
              <div className="bg-[#0b0d13] border border-slate-800 rounded-lg p-3 grid grid-cols-2 gap-2 text-xs">
                <div>
                  <span className="text-slate-400">Traducidos ({engineLabel}): </span>
                  <strong className="text-emerald-300">{translateModal.stats.translated}</strong>
                </div>
                <div>
                  <span className="text-slate-400">Diccionario Local: </span>
                  <strong className="text-sky-300">{translateModal.stats.local}</strong>
                </div>
                <div>
                  <span className="text-slate-400">Plantillas propagadas: </span>
                  <strong className="text-purple-300">{translateModal.stats.templates}</strong>
                </div>
                <div>
                  <span className="text-slate-400">Marcados A VER: </span>
                  <strong className="text-amber-300">{translateModal.stats.review}</strong>
                </div>
                {translateModal.stats.model && (
                  <div className="col-span-2 text-[11px] text-slate-400 pt-1 border-t border-slate-800">
                    Modelo: <code className="text-slate-200">{translateModal.stats.model}</code>
                  </div>
                )}
              </div>
            )}

            {translateModal.phase === 'running' ? (
              <div className="flex justify-end">
                <button
                  onClick={() => {
                    cancelTranslateRef.current = true;
                  }}
                  className="px-3.5 py-1.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 text-xs cursor-pointer"
                >
                  Detener al terminar este lote
                </button>
              </div>
            ) : (
              <div className="flex justify-end">
                <button
                  onClick={() => setTranslateModal(null)}
                  className="px-4 py-1.5 rounded bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-xs cursor-pointer"
                >
                  Cerrar
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
