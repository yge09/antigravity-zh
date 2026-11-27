"""Harvest candidate English UI strings from the Antigravity hub bundle (main.js).

Usage: python3 extract_strings.py <main.js> <out.json>

Two sources:
  1. React children: string literals passed as children to createElement(...)
  2. Values of UI-ish object keys (label/title/placeholder/tooltip/...)
"""
import re, json, sys, collections

UI_KEYS = {'label', 'title', 'description', 'placeholder', 'tooltip', 'tooltipText', 'text', 'header',
           'heading', 'subtitle', 'emptyText', 'emptyMessage', 'buttonText', 'confirmLabel', 'cancelLabel',
           'confirmText', 'cancelText', 'helperText', 'hint', 'caption', 'ariaLabel', 'aria-label',
           'actionLabel', 'primaryLabel', 'secondaryLabel', 'submitLabel', 'inputPlaceholder', 'shortLabel',
           'menuLabel', 'sectionTitle', 'subtext', 'subLabel', 'message', 'emptyState', 'emptyTitle',
           'emptyDescription', 'confirmButtonText', 'dialogTitle', 'labelText', 'tooltipContent'}

NOISE = re.compile(r'(?:\b(?:flex|px-\d|py-\d|text-(?:xs|sm|base|lg)|bg-|rounded|border-|gap-\d|items-|justify-|'
                   r'hover:|overflow-|opacity-|select-none|shrink-0|pointer-events|animate-)'
                   r'|color (?:of|for)\b|\bforeground color\b|\bbackground color\b|list/tree|\bLayout Algorithm\b'
                   r'|must be|is not (?:a|allowed)|cannot |could not |Expected |Invalid |failed to |IndexedDB|prototype'
                   r'|%[sdo]\b)', re.I)


def plausible(s):
    if len(s) < 2 or len(s) > 400: return False
    if '\\u' in s or '\\x' in s: return False
    if re.search(r'[{}<>$=;@#|`^~\[\]\\]', s): return False
    if re.match(r'^(https?:|/|\.|data:|#|\()', s): return False
    if not re.search(r'[A-Za-z]{2}', s): return False
    if re.fullmatch(r'[A-Z0-9_]+', s): return False
    if re.fullmatch(r'[a-z][a-zA-Z0-9]*', s): return False
    if re.fullmatch(r'[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]*)+', s): return False
    if ' ' not in s.strip() and not re.match(r'^[A-Z][a-z]+[.!?…]?$', s.strip()): return False
    if '_' in s: return False
    if NOISE.search(s): return False
    if s.strip() != s and len(s.strip()) < 2: return False
    if re.match(r'^[a-z]', s.strip()) and len(s.split()) < 2: return False
    return True


def read_string(src, i):
    """src[i] is a quote. Return (end_index_exclusive, raw_content)."""
    q = src[i]; j = i + 1; n = len(src)
    while j < n:
        c = src[j]
        if c == '\\': j += 2; continue
        if c == q: return j + 1, src[i + 1:j]
        if q != '`' and c == '\n': return j, src[i + 1:j]
        j += 1
    return n, src[i + 1:]


def unescape(s):
    try:
        return json.loads('"' + s.replace('\n', '\\n') + '"')
    except Exception:
        return s


def split_args(src, i):
    """src[i] == '(' . Return list of (start, end) for top-level args and end index."""
    depth = 0; j = i; n = len(src); args = []; start = i + 1
    while j < n:
        c = src[j]
        if c in '"\'`':
            j, _ = read_string(src, j); continue
        if c in '([{':
            depth += 1
        elif c in ')]}':
            depth -= 1
            if depth == 0:
                args.append((start, j)); return args, j + 1
        elif c == ',' and depth == 1:
            args.append((start, j)); start = j + 1
        j += 1
        if j - i > 200000: break
    return args, j


def child_literals(seg):
    """String literals inside a child argument that are rendered as text."""
    seg_s = seg.strip()
    m = re.fullmatch(r'"((?:[^"\\]|\\.)*)"', seg_s)
    if m:
        yield m.group(1); return
    # ternaries / logical fallbacks: a?"X":"Y", a||"X", a&&"X"
    for m in re.finditer(r'(\?|\|\||&&|"\s*:|\)\s*:)\s*"((?:[^"\\\n]|\\.)*)"', seg):
        yield m.group(2)


def main():
    src = open(sys.argv[1], encoding='utf-8', errors='replace').read()
    counts = collections.Counter(); ctx = collections.defaultdict(set)

    for m in re.finditer(r'createElement\(', src):
        args, _ = split_args(src, m.end() - 1)
        for a, b in args[2:]:
            seg = src[a:b]
            if 'createElement(' in seg and len(seg) > 2000:
                continue
            for lit in child_literals(seg):
                v = unescape(lit)
                if plausible(v.strip()) or (v.strip() and re.match(r'^[A-Z][a-z]+$', v.strip())):
                    v = v.strip()
                    counts[v] += 1; ctx[v].add('child')

    lit = r'"((?:[^"\\\n]|\\.){1,400})"'
    for m in re.finditer(r'(?:[{,]\s*)("?[A-Za-z\-]+"?)\s*:\s*' + lit, src):
        k = m.group(1).strip('"'); v = unescape(m.group(2)).strip()
        if k in UI_KEYS and (plausible(v) or re.match(r'^[A-Z][a-z]+$', v)):
            counts[v] += 1; ctx[v].add(k)
    # ternaries in prop values: label:a?"X":"Y"
    for m in re.finditer(r'(?:[{,]\s*)("?[A-Za-z\-]+"?)\s*:\s*[A-Za-z0-9_.$!()]+\s*\?\s*' + lit + r'\s*:\s*' + lit, src):
        k = m.group(1).strip('"')
        if k in UI_KEYS:
            for v in (m.group(2), m.group(3)):
                v = unescape(v).strip()
                if plausible(v) or re.match(r'^[A-Z][a-z]+$', v):
                    counts[v] += 1; ctx[v].add(k)

    items = sorted(counts, key=lambda s: (-counts[s], s))
    json.dump([{'en': s, 'ctx': sorted(ctx[s]), 'n': counts[s]} for s in items],
              open(sys.argv[2], 'w'), ensure_ascii=False, indent=1)
    print(len(items), 'strings')


if __name__ == '__main__':
    main()
