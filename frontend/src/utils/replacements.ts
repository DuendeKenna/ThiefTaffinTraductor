import type { ReplacementRule } from '../types';

function escapeRegex(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function applyCaseLike(sample: string, replacement: string): string {
  if (!sample || !replacement) return replacement;
  if (sample === sample.toUpperCase() && sample.length > 1) {
    return replacement.toUpperCase();
  }
  if (sample[0] === sample[0].toUpperCase() && (sample.length === 1 || sample[1] === sample[1].toLowerCase())) {
    return replacement[0].toUpperCase() + replacement.slice(1);
  }
  if (sample[0] === sample[0].toLowerCase() && replacement[0] === replacement[0].toUpperCase()) {
    return replacement[0].toLowerCase() + replacement.slice(1);
  }
  return replacement;
}

export function applyReplacementRulesClient(
  text: string,
  rules: ReplacementRule[],
  category = ''
): string {
  if (!text || !rules.length) return text;
  let out = text;
  for (const r of rules) {
    if (!r.enabled || !r.find_text.trim()) continue;
    const scope = (r.scope_category || '').trim().toLowerCase();
    if (scope && category && scope !== category.toLowerCase()) continue;

    const flags = r.case_sensitive ? 'gu' : 'giu';
    const preserve = Boolean(r.preserve_case && !r.case_sensitive);

    try {
      if (r.is_regex) {
        const rx = new RegExp(r.find_text.trim(), flags);
        out = out.replace(rx, (...args) => {
          const fullMatch = args[0] as string;
          const groups = args.slice(1, -2) as string[];
          const expanded = r.replace_text.replace(/\$(\d+)/g, (_, idx) => groups[Number(idx) - 1] ?? '');
          return preserve ? applyCaseLike(fullMatch, expanded) : expanded;
        });
      } else {
        if (r.find_text === r.replace_text) continue;
        const esc = escapeRegex(r.find_text.trim());
        const pat = r.match_whole_word ? `(?<![\\p{L}\\p{N}_])${esc}(?![\\p{L}\\p{N}_])` : esc;
        const rx = new RegExp(pat, flags);
        out = out.replace(rx, (m) => (preserve ? applyCaseLike(m, r.replace_text) : r.replace_text));
      }
    } catch {
      // ignore invalid regex while typing
    }
  }
  return out;
}

export interface HighlightToken {
  text: string;
  rule: ReplacementRule | null;
}

/**
 * Tokenize `displayText` (already tuned by active rules) so any occurrence of a dictionary
 * rule's output (both normal rules and special pattern rules like "Lucrá 2700") is highlighted
 * and clickable to edit in the Replace tab.
 */
export function tokenizeWithReplacementRules(
  displayText: string,
  rules: ReplacementRule[],
  category = ''
): HighlightToken[] {
  if (!displayText || !rules.length) return [{ text: displayText, rule: null }];

  const enabledRules = rules.filter((r) => {
    if (!r.enabled) return false;
    const scope = (r.scope_category || '').trim().toLowerCase();
    if (scope && category && scope !== category.toLowerCase()) return false;
    return Boolean(r.replace_text.trim() || r.find_text.trim());
  });
  if (!enabledRules.length) return [{ text: displayText, rule: null }];

  // Build individual matchers (supports regex outputs like "Lucrá $1" -> /Lucrá\s+\d[\d.,]*/giu)
  const matchers: { rx: RegExp; rule: ReplacementRule }[] = [];
  for (const r of enabledRules) {
    try {
      if (r.is_regex && r.replace_text.trim()) {
        const outPat = escapeRegex(r.replace_text.trim()).replace(/\\\$\d+/g, '[\\d.,]+');
        matchers.push({ rx: new RegExp(`(?<![\\p{L}\\p{N}_])(${outPat})(?![\\p{L}\\p{N}_])`, 'giu'), rule: r });
      } else {
        const terms = [r.replace_text.trim(), r.find_text.trim()].filter(Boolean);
        for (const t of terms) {
          matchers.push({
            rx: new RegExp(`(?<![\\p{L}\\p{N}_])(${escapeRegex(t)})(?![\\p{L}\\p{N}_])`, 'giu'),
            rule: r,
          });
        }
      }
    } catch {
      // skip
    }
  }

  // Collect all non-overlapping spans (preferring longer matches)
  const spans: { start: number; end: number; rule: ReplacementRule }[] = [];
  for (const m of matchers) {
    m.rx.lastIndex = 0;
    let res: RegExpExecArray | null;
    while ((res = m.rx.exec(displayText)) !== null) {
      spans.push({ start: res.index, end: res.index + res[0].length, rule: m.rule });
      if (res[0].length === 0) break;
    }
  }
  if (!spans.length) return [{ text: displayText, rule: null }];

  spans.sort((a, b) => a.start - b.start || b.end - b.start - (a.end - a.start));
  const merged: typeof spans = [];
  let cursor = 0;
  for (const sp of spans) {
    if (sp.start >= cursor) {
      merged.push(sp);
      cursor = sp.end;
    }
  }

  const tokens: HighlightToken[] = [];
  let pos = 0;
  for (const sp of merged) {
    if (sp.start > pos) {
      tokens.push({ text: displayText.slice(pos, sp.start), rule: null });
    }
    tokens.push({ text: displayText.slice(sp.start, sp.end), rule: sp.rule });
    pos = sp.end;
  }
  if (pos < displayText.length) {
    tokens.push({ text: displayText.slice(pos), rule: null });
  }
  return tokens;
}
