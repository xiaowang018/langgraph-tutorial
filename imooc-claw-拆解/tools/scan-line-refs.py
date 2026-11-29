#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""ImoocClaw 行号引用核查（case 全文 + README 全文，单一入口）

运行（仓库根目录）：
    python tools/scan-line-refs.py

退出码：0 = 无确认错误；1 = 有确认错误。

判定规则（总纲 + 项目主管裁定）：
1. 符号引用 `符号(a-b)`：a 必须是该符号的声明行，b ≤ 文件总行数，符号必须真实存在。
2. 复合符号区间 `a/b/c(116-131)`：斜杠分隔的每个符号，其声明行都必须落在 [start, end] 内，
   不能只看最后一个符号。
3. 文件限定 `file.ts:a-b` / 裸 `(a-b)`：范围不越界；起始行应是块起始行（源码注释行豁免）。
4. 行内就近路径：同一行里路径与符号分开写时（`readConfig.ts：readConfigByAgentName(11-46)`），
   符号归属它前面最近的那个路径；同一行更早出现的 `index.ts` 不得污染上下文。
5. 可疑项（无法自动定性）单独列出，不阻断；确认错误才阻断。
6. 歧义简名（WARN，不阻断）：按「章内唯一性」判定——简名在本章「拆解对象」声明集合里
   恰好对应 1 个文件才允许简写；0 个或 ≥2 个必须改完整点分名（`index.ts` 例外）。
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def find_breakdown(start):
    """自适应脚本位置：仓库根 tools/ 或 拆解/tools/ 都能找到拆解目录"""
    p = start
    for _ in range(5):
        if os.path.isfile(os.path.join(p, '00-总纲.md')) or os.path.isdir(os.path.join(p, 'source')):
            return p
        cand = os.path.join(p, 'imooc-claw-拆解')
        if os.path.isfile(os.path.join(cand, '00-总纲.md')):
            return cand
        p = os.path.dirname(p)
    return None


REM = find_breakdown(HERE)
if not REM:
    print('找不到 imooc-claw-拆解/（需包含 00-总纲.md 与 source/）', file=sys.stderr)
    sys.exit(2)
ROOT = os.path.dirname(REM)                      # 仓库根
SRC = os.path.join(REM, 'source')

CHAPTERS = ['01-仓库骨架与配置中心', '02-agent-core-入口', '03-模型接入层', '04-记忆持久化',
            '05-流式编排协议', '06-CRUD四件套', '07-Skills体系', '08-工具与沙箱',
            '09-附件与多模态', '10-前端对话页', '11-前端配置页', '12-跑通与验收']

FILES = []
for _d, _dirs, _fs in os.walk(SRC):
    _dirs[:] = [x for x in _dirs if x != 'node_modules']
    for _f in _fs:
        FILES.append(os.path.relpath(os.path.join(_d, _f), SRC).replace(os.sep, '/'))
FILESET = set(FILES)

_lc, _src, _decl_cache = {}, {}, {}

TOKEN = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_./-]*\.(?:tsx|ts|jsx|js|mjs|json|yaml|yml)')
EXPL = re.compile(r'([A-Za-z0-9_][A-Za-z0-9_./-]*\.(?:tsx|ts|jsx|js|mjs))[` ]*:\s*(\d+)(?:\s*-\s*(\d+))?')
SYM_RANGE = re.compile(r'\b((?:[A-Za-z_$][A-Za-z0-9_$]*/)*[A-Za-z_$][A-Za-z0-9_$]*)\s*\((\d+)\s*-\s*(\d+)\)')
BARE = re.compile(r'`:(\d+)(?:\s*-\s*(\d+))?`')
BARE_RANGE = re.compile(r'\((\d+)\s*-\s*(\d+)\)')
FUNC = re.compile(r'\b([A-Za-z_$][A-Za-z0-9_$]*)\s*\((\d+)\s*-\s*(\d+)\)')

DECL_PATS = [
    r'^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)',
    r'^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=',
    r'^\s*(?:export\s+)?class\s+([A-Za-z_$][\w$]*)',
    r'^\s+(?:(?:private|public|protected|static|readonly|async)\s+)*([A-Za-z_$][\w$]*)\s*\(',
]

BLOCK_START = re.compile(
    r'^\s*(?:export\s+)?(?:async\s+)?function\s+\w+|'
    r'^\s*(?:export\s+)?(?:const|let|var)\s+\w+\s*(?::[^=]+)?=|'
    r'^\s*(?:export\s+)?(?:class|interface|type)\s+\w+|'
    r'^\s*(?:for await |for \(|for\s|if \(|if\s|while |switch |try\s*\{|try\s*$|finally\s*\{|'
    r'}\s*(?:catch|else|finally)|return |case |default:|throw |await |'
    r'private |public |protected |static |async |'
    r'[A-Za-z_$][\w$]*\s*\([^)]*\)\s*[:{]|this\.[A-Za-z_$]+\(|res\.write|agent\.|console\.|process\.)')


def nlines(rel):
    if rel not in _lc:
        _lc[rel] = len(open(os.path.join(SRC, rel), encoding='utf-8', errors='replace').read().splitlines())
    return _lc[rel]


def srclines(rel):
    if rel not in _src:
        _src[rel] = open(os.path.join(SRC, rel), encoding='utf-8', errors='replace').read().splitlines()
    return _src[rel]


def resolve(tok):
    t = tok.replace('\\', '/').strip('`').lstrip('./')
    if t.startswith('source/'):
        t = t[len('source/'):]
    if t in FILESET:
        return [t]
    if '/' in t:
        hits = [f for f in FILES if f.endswith('/' + t)]
        if hits:
            return hits
    base = t.split('/')[-1]
    return [f for f in FILES if f.split('/')[-1] == base or f.split('/')[-1].endswith('.' + base)]


_DECL_INDEX = None


def decl_index():
    """一次扫描全部源码，建立 符号 -> [(文件, 声明行)] 索引"""
    global _DECL_INDEX
    if _DECL_INDEX is not None:
        return _DECL_INDEX
    idx = {}
    for rel in FILES:
        if not rel.endswith(('.ts', '.tsx', '.js', '.mjs')):
            continue
        for i, ln in enumerate(srclines(rel), 1):
            for pat in DECL_PATS:
                m = re.match(pat, ln)
                if m:
                    idx.setdefault(m.group(1), []).append((rel, i))
                    break
    _DECL_INDEX = idx
    return idx


def decls(name):
    return decl_index().get(name, [])


def symbol_exists(name):
    return name in decl_index()


def basename_match(f, name):
    b = f.split('/')[-1]
    return b == name or b.endswith('.' + name)


DIR_TOK = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_./{},-]*/')


def expand_braces(tok):
    m = re.search(r'\{([^}]*)\}', tok)
    if not m:
        return [tok]
    out = []
    for part in m.group(1).split(','):
        out += expand_braces(tok[:m.start()] + part + tok[m.end():])
    return out


def declared_set(readme_text):
    """解析本章「拆解对象」声明里的源码文件集合：
    - 声明目录（含 {a,b,c} 展开）→ 该目录下全部源码文件
    - 声明文件 → 文件本身
    - 裸名 → 按同段最近一个目录/文件所在目录解析
    """
    lines = readme_text.splitlines()
    for i, line in enumerate(lines):
        if '拆解对象' not in line:
            continue
        para = [line]
        for j in range(i + 1, min(i + 5, len(lines))):
            if not lines[j].strip() or lines[j].startswith('#'):
                break
            para.append(lines[j])
        text = ' '.join(para)
        aset, cur_dir = set(), None
        for m in DIR_TOK.finditer(text):
            tok = m.group(0)
            if tok.startswith('source/'):
                tok = tok[len('source/'):]
            for variant in expand_braces(tok):
                v = variant.rstrip('/')
                if not v:
                    continue
                if not os.path.splitext(v)[1]:          # 目录
                    aset.update(f for f in FILES if f.startswith(v + '/'))
                    cur_dir = v
                else:                                    # 带扩展名但被斜杠前缀匹配到
                    fs = resolve(v)
                    aset.update(fs)
                    if len(fs) == 1:
                        cur_dir = os.path.dirname(fs[0])
        for tok in TOKEN.findall(text):
            if '/' in tok:
                fs = resolve(tok)
                aset.update(fs)
                if len(fs) == 1:
                    cur_dir = os.path.dirname(fs[0])
            else:
                cand = (cur_dir + '/' + tok) if cur_dir else None
                if cand and cand in FILESET:
                    aset.add(cand)
                else:
                    aset.update(resolve(tok))
        if not aset:
            aset = set(FILES)
        return aset
    return set(FILES)


def block_end_of(src, start):
    s = src[start - 1].strip()
    if re.match(r'^(?:export\s+)?(?:const|let|var)\s', s) and '{' not in s:
        return start  # 单行常量
    indent = len(src[start - 1]) - len(src[start - 1].lstrip())
    for i in range(start + 1, len(src) + 1):
        ln = src[i - 1]
        if len(ln) - len(ln.lstrip()) == indent and ln.strip().startswith('}'):
            return i
    depth, seen = 0, False
    for i in range(start, len(src) + 1):
        clean = re.sub(r'//.*$', '', src[i - 1])
        clean = re.sub(r"'[^']*'|\"[^\"]*\"|`[^`]*`", '', clean)
        for ch in clean:
            if ch == '{':
                depth += 1
                seen = True
            elif ch == '}':
                depth -= 1
                if seen and depth == 0:
                    return i
    return len(src)


def is_block_start(line):
    return bool(BLOCK_START.match(line))


def is_src_comment(line):
    s = line.strip()
    return s.startswith('//') or s.startswith('/*') or s.startswith('*')


def score_file(rel, line, a, b):
    """短名消歧：窗口命中为主，全文命中做次级信号"""
    words = re.findall(r'[A-Za-z_$][A-Za-z0-9_$]{3,}', line)
    src = srclines(rel)
    lo, hi = max(1, a - 3), min(len(src), b + 3)
    window = '\n'.join(src[lo - 1:hi])
    whole = '\n'.join(src)
    return sum(window.count(w) for w in words) * 10 + sum(whole.count(w) for w in words)


def is_structural_start(line):
    """块起点，但排除 console./this./res.write 这类调用语句"""
    s = line.strip()
    if re.match(r'^(?:console\.|res\.write|this\.|agent\.|process\.|await\s)', s):
        return False
    return is_block_start(line)


def find_block_start(src, a):
    base = len(src[a - 1]) - len(src[a - 1].lstrip())
    for j in range(a - 1, max(0, a - 60), -1):
        ln = src[j - 1]
        ind = len(ln) - len(ln.lstrip())
        if is_structural_start(ln) and ind < base:
            return j
    return None


def nearest_path_on_line(line, pos):
    """行内就近路径：取符号前面最近的路径 token"""
    best = None
    for m in TOKEN.finditer(line[:pos]):
        best = m.group(0)
    return best


def pick_file(tok, fs, ctx, hist):
    if ctx and ctx in fs:
        return ctx
    for h in reversed(hist):
        if h in fs:
            return h
    return fs[0] if fs else None


def scan_case(path):
    lines = open(path, encoding='utf-8').read().splitlines()
    refs, ctx, hist = [], None, []
    for i, line in enumerate(lines, 1):
        s = line.strip()
        if not (s.startswith('//') or s.startswith('*') or s.startswith('/*')):
            continue
        if re.search(r'20\d\d-\d\d-\d\d', line):
            continue
        line_files = []
        for tm in TOKEN.finditer(line):
            fs = resolve(tm.group(0))
            line_files.append((tm.start(), tm.group(0), fs))
            if '/' in tm.group(0) and fs:
                ctx = fs[0]
                hist.append(ctx)
        spans = []
        for m in EXPL.finditer(line):
            spans.append(m.span())
            tok, a = m.group(1), int(m.group(2))
            b = int(m.group(3)) if m.group(3) else a
            fs = resolve(tok)
            if not fs:
                refs.append(dict(line=i, raw=m.group(0), kind='file-range', file=None, a=a, b=b, text=line))
                continue
            if len(fs) > 1:
                fs = sorted(fs, key=lambda f: score_file(f, line, a, b), reverse=True)
            target = pick_file(tok, fs, ctx, hist)
            refs.append(dict(line=i, raw=m.group(0), kind='file-range', file=target, a=a, b=b, text=line))
        for m in SYM_RANGE.finditer(line):
            if any(x[0] <= m.start() < x[1] for x in spans):
                continue
            spans.append(m.span())
            raw, a, b = m.group(1), int(m.group(2)), int(m.group(3))
            syms = [x for x in raw.split('/') if x]
            near = nearest_path_on_line(line, m.start())
            cand_files = resolve(near) if near else []
            ds = decls(syms[-1])
            ds_files = {f for f, _ in ds}
            hist_hit = next((h for h in reversed(hist) if h in ds_files), None)
            if cand_files and any(f in ds_files for f in cand_files):
                target = [f for f in cand_files if f in ds_files][0]
            elif hist_hit:
                target = hist_hit
            elif len(ds_files) == 1:
                target = next(iter(ds_files))
            elif ds:
                target = ds[0][0]
            else:
                target = ctx
            refs.append(dict(line=i, raw=m.group(0), kind='sym-range', syms=syms, file=target,
                             a=a, b=b, text=line))
        for m in BARE_RANGE.finditer(line):
            if any(x[0] <= m.start() < x[1] for x in spans):
                continue
            a, b = int(m.group(1)), int(m.group(2))
            if a > 3000 or b > 3000:
                continue
            same = [(pos, tok, fs) for pos, tok, fs in line_files if pos < m.start()]
            cand = same[-1][2] if same else ([ctx] if ctx else [h for h in reversed(hist)])
            if not cand:
                target = None
            elif len(cand) == 1:
                target = cand[0]
            else:
                target = sorted(cand, key=lambda f: score_file(f, line, a, b), reverse=True)[0]
            refs.append(dict(line=i, raw=m.group(0), kind='block-range', file=target, a=a, b=b, text=line))
    for r in refs:
        r['cl'] = lines
        r['li'] = r['line']
    return refs


def suggest_for(ref, f):
    src = srclines(f)
    a, b = ref['a'], ref['b']
    n = len(src)
    if a > n:
        return None
    # 注释行本身不是代码块
    if is_src_comment(src[a - 1]):
        return None
    # 注释下面紧跟的方法声明（如 // FileSaver.ts:33-76 下一行是 load()）
    keywords = {'if', 'for', 'while', 'switch', 'catch', 'return', 'function', 'console',
                'require', 'describe', 'it', 'expect', 'map', 'filter', 'forEach'}
    for k in range(ref['li'], min(len(ref['cl']) - 1, ref['li'] + 2)):
        m2 = re.match(r'^\s*(?:async\s+)?([A-Za-z_$][\w$]*)\s*\(', ref['cl'][k])
        if not m2 or m2.group(1) in keywords:
            continue
        ds = decls(m2.group(1))
        if any(df == f for df, _ in ds):
            d = next(l for df, l in ds if df == f)
            return (f'{d}-{block_end_of(src, d)}', f'注释下方是 {m2.group(1)}() 的复刻')
    # 同行文本提到的符号
    for m in FUNC.finditer(ref['text']):
        ds = decls(m.group(1))
        if any(df == f for df, _ in ds):
            d = next(l for df, l in ds if df == f)
            return (f'{d}-{block_end_of(src, d)}', f'文本提到 {m.group(1)}')
    # 起始行是 `}` 等收尾行：按描述词到文件里找对应行
    if src[a - 1].strip() in ('}', '};', ')', ');'):
        words = re.findall(r'[A-Za-z_$][A-Za-z0-9_$]{3,}', ref['text'])
        best, score = None, 0
        for i, ln in enumerate(src, 1):
            sc = sum(1 for w in words if w in ln)
            if sc > score:
                best, score = i, sc
        if best:
            sbest = src[best - 1].strip()
            if re.match(r'^(?:export\s+)?(?:async\s+)?(?:function|class)\s', sbest):
                return (f'{best}-{block_end_of(src, best)}', f'描述词命中最接近 {f}:{best}')
            return (f'{max(1, best - 1)}-{min(n, best + 1)}', f'描述词命中最接近 {f}:{best}')
    s = find_block_start(src, a)
    if s:
        return (f'{s}-{block_end_of(src, s)}', f'起始行不是块起始行，最近块起点 {s}')
    return None


def judge_case(ref):
    f = ref.get('file')
    if not f:
        return ('无文件上下文', '—', '无法定位目标文件')
    n = nlines(f)
    a, b = ref['a'], ref['b']
    src = srclines(f)
    if b > n or a > n:
        return (ref['raw'], f'{a}-{n}' if a <= n else '—', f'{f} 共 {n} 行')
    if ref['kind'] == 'sym-range':
        syms = ref['syms']
        for sym in syms:
            if not symbol_exists(sym):
                return (ref['raw'], '—', f'符号 {sym} 在 source/ 中不存在（错名）')
            ds = [l for df, l in decls(sym) if df == f]
            if not ds:
                return (ref['raw'], '—', f'{f} 中找不到 {sym} 的声明')
            d = ds[0]
            if d < a or d > b:
                return (ref['raw'], f'扩展区间覆盖 {d}（或改符号）', f'{sym} 声明在 {f}:{d}，不在 [{a},{b}]')
        if len(syms) == 1:
            d = [l for df, l in decls(syms[0]) if df == f][0]
            if a != d:
                be = block_end_of(src, d)
                return (ref['raw'], f'{d}-{be}', f'{syms[0]} 声明在 {f}:{d}')
        return None
    if is_src_comment(src[a - 1]):
        return None
    if a == b:
        return None  # 单行引用只要求行号存在，不要求是块起始行
    # 文本点名了符号，且符号声明落在区间内、起点不早于声明 3 行 → 视为整块引用
    for m in re.finditer(r'\b([A-Za-z_$][A-Za-z0-9_$]{3,})\b', ref['text']):
        ds = [l for df, l in decls(m.group(1)) if df == f]
        if ds and a <= ds[0] <= b and a >= ds[0] - 3:
            return None
    if is_block_start(src[a - 1]):
        return None
    sug = suggest_for(ref, f)
    if sug:
        return (ref['raw'], sug[0], f'{f}:{a} 不是块起始行；{sug[1]}')
    return ('待人工', '—', f'{f}:{a} 不是块起始行，且无法自动定位')


def scan_readme(path):
    lines = open(path, encoding='utf-8').read().splitlines()
    text = '\n'.join(lines)
    pref = set()
    for tok in TOKEN.findall(text):
        if '/' in tok:
            pref.update(resolve(tok))
    doc_all = set()
    for tok in TOKEN.findall(text):
        doc_all.update(resolve(tok))
    # 按 ## 分节聚合候选文件
    secs, cur, in_fence = [], 0, False
    for i, l in enumerate(lines):
        if l.strip().startswith('```'):
            in_fence = not in_fence
            continue
        if not in_fence and re.match(r'^##\s', l) and i > 0:
            secs.append((cur, i))
            cur = i
    secs.append((cur, len(lines)))
    sec_cands = []
    for s, e in secs:
        c = set()
        sub = '\n'.join(lines[s:e])
        for tm in TOKEN.finditer(sub):
            c.update(resolve(tm.group(0)))
        sec_cands.append((s, e, c))

    def cands_at(i):
        for s, e, c in sec_cands:
            if s <= i < e:
                return c
        return set()

    refs, in_fence = [], False
    for i, line in enumerate(lines, 1):
        if line.strip().startswith('```'):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if re.match(r'^#{1,6}\s', line):
            continue
        for m in EXPL.finditer(line):
            tok, a = m.group(1), int(m.group(2))
            b = int(m.group(3)) if m.group(3) else a
            fs = resolve(tok)
            sub = [f for f in fs if f in pref]
            if sub:
                fs = sub
            if len(fs) > 1:
                fs = sorted(fs, key=lambda f: score_file(f, line, a, b), reverse=True)
            refs.append(dict(line=i, raw=m.group(0), kind='file-range', file=(fs[0] if fs else None),
                             a=a, b=b, text=line))
        for m in BARE.finditer(line):
            a = int(m.group(1))
            b = int(m.group(2)) if m.group(2) else a
            cands = set(cands_at(i - 1))
            for tm in TOKEN.finditer(line):
                cands.update(resolve(tm.group(0)))
            valid = [f for f in cands if a <= nlines(f) and b <= nlines(f)]
            if not valid:
                sym_c = set()
                for ident in set(re.findall(r'[A-Za-z_$][A-Za-z0-9_$]{3,}', line)):
                    sym_c.update(f for f, _ in decls(ident))
                valid = [f for f in sym_c if a <= nlines(f) and b <= nlines(f)]
            if not valid:
                valid = [f for f in doc_all if a <= nlines(f) and b <= nlines(f)]
            refs.append(dict(line=i, raw=m.group(0), kind='bare', file=(valid[0] if valid else None),
                             a=a, b=b, text=line))
    return refs


def judge_readme(ref):
    f = ref.get('file')
    if not f:
        return (ref['raw'], '—', '无法定位目标文件（无上下文/无候选）')
    n = nlines(f)
    if ref['a'] > n or ref['b'] > n:
        return (ref['raw'], f'{ref["a"]}-{n}' if ref['a'] <= n else '—', f'{f} 共 {n} 行')
    return None


BARE_NAME = re.compile(r'(?<![\w/.-])([A-Za-z0-9_][A-Za-z0-9_.-]*\.(?:tsx|ts|jsx|js|mjs))\b')


def decl_line_range(text):
    """「拆解对象」声明段的行号区间（这些行本身是声明，不参与违规扫描）"""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if '拆解对象' not in line:
            continue
        end = i
        for j in range(i + 1, min(i + 5, len(lines))):
            if not lines[j].strip() or lines[j].startswith('#'):
                break
            end = j
        return set(range(i, end + 1))
    return set()


def suggest_full_name(tok, text, chapter, chapter_sets):
    """猜「应为」：优先文内“第 N 章”指向的章集合，其次前端 webui，最后全局唯一"""
    gcs = resolve(tok)
    m = re.search(r'第\s*(\d{1,2})\s*章', text)
    if m:
        no = m.group(1).zfill(2)
        tch = next((c for c in CHAPTERS if c.startswith(no + '-')), None)
        if tch and tch in chapter_sets:
            cs = [f for f in chapter_sets[tch] if basename_match(f, tok)]
            if len(cs) == 1:
                return cs[0]
    if '前端' in text:
        ui = [f for f in gcs if f.startswith('apps/webui/')]
        if len(ui) == 1:
            return ui[0]
    if len(gcs) == 1:
        return gcs[0]
    return '—（需人工确认）'


def bare_name_warnings():
    """章内唯一性检查：返回 (必须改清单, 允许数)"""
    chapter_sets, chapter_text = {}, {}
    for ch in CHAPTERS:
        p = os.path.join(REM, ch, 'README.md')
        if os.path.exists(p):
            t = open(p, encoding='utf-8').read()
            chapter_text[ch] = t
            chapter_sets[ch] = declared_set(t)
    must, allowed = [], 0

    def check_line(ch, where, text):
        nonlocal allowed
        for m in BARE_NAME.finditer(text):
            tok = m.group(1)
            if tok == 'index.ts':
                continue
            gcs = resolve(tok)
            if not gcs:
                continue  # 不是源码文件名（如 doc 里提到的 case/.mjs）
            if len(gcs) == 1:
                allowed += 1  # 全局唯一：本身就不可能指错
                continue
            cm = re.search(r'第\s*(\d{1,2})\s*章', text)
            target_ch = None
            if cm:
                no = cm.group(1).zfill(2)
                tch = next((c for c in CHAPTERS if c.startswith(no + '-')), None)
                if tch and tch != ch:
                    target_ch = tch
            if target_ch:
                cs = [f for f in chapter_sets.get(target_ch, set()) if basename_match(f, tok)]
                should = cs[0] if len(cs) == 1 else '—（需人工确认）'
                must.append((where, tok, should,
                             f'跨章引用（第 {target_ch[:2]} 章）：该章集合候选 {len(cs)} 个'))
                continue
            cs = [f for f in chapter_sets.get(ch, set()) if basename_match(f, tok)]
            if len(cs) == 1:
                allowed += 1
            else:
                should = suggest_full_name(tok, text, ch, chapter_sets)
                must.append((where, tok, should,
                             f'章内声明集合候选 {len(cs)} 个，全局候选 {len(gcs)} 个'))

    for ch in CHAPTERS:
        p = os.path.join(REM, ch, 'README.md')
        if not os.path.exists(p):
            continue
        skip = decl_line_range(chapter_text[ch])
        in_fence = False
        for i, line in enumerate(chapter_text[ch].splitlines()):
            if line.strip().startswith('```'):
                in_fence = not in_fence
                continue
            if in_fence or i in skip:
                continue
            check_line(ch, f'{ch}/README.md:{i + 1}', line)
        cd = os.path.join(REM, ch, 'case')
        if os.path.isdir(cd):
            for fn in sorted(os.listdir(cd)):
                if not fn.endswith('.mjs'):
                    continue
                for i, line in enumerate(open(os.path.join(cd, fn), encoding='utf-8').read().splitlines(), 1):
                    s = line.strip()
                    if not (s.startswith('//') or s.startswith('*') or s.startswith('/*')):
                        continue
                    check_line(ch, f'{ch}/case/{fn}:{i}', line)
    return must, allowed


def main():
    case_defects, case_susp = [], []
    case_docs = case_refs = 0
    for ch in CHAPTERS:
        cd = os.path.join(REM, ch, 'case')
        if not os.path.isdir(cd):
            continue
        for fn in sorted(os.listdir(cd)):
            if not fn.endswith('.mjs'):
                continue
            case_docs += 1
            refs = scan_case(os.path.join(cd, fn))
            case_refs += len(refs)
            for r in refs:
                v = judge_case(r)
                if not v:
                    continue
                where = f'{ch}/case/{fn}:{r["line"]}'
                item = (where, v[0], v[1], v[2])
                if v[0] == '待人工':
                    case_susp.append(item)
                else:
                    case_defects.append(item)

    readme_docs = readme_refs = 0
    readme_defects, readme_susp = [], []
    docs = [('README.md', os.path.join(REM, 'README.md'))]
    for ch in CHAPTERS:
        docs.append((ch + '/README.md', os.path.join(REM, ch, 'README.md')))
    for name, p in docs:
        if not os.path.exists(p):
            readme_susp.append((name, '文件不存在', '—', 'README 缺失'))
            continue
        readme_docs += 1
        refs = scan_readme(p)
        readme_refs += len(refs)
        for r in refs:
            v = judge_readme(r)
            if not v:
                continue
            where = f'{name}:{r["line"]}'
            item = (where, v[0], v[1], v[2])
            (readme_susp if v[0] == '待人工' else readme_defects).append(item)

    amb_must, amb_allowed = bare_name_warnings()
    print('ImoocClaw 行号引用核查')
    print(f'根目录: {ROOT}')
    print(f'case  : {case_docs} 文件 / {case_refs} 处引用 / 确认错误 {len(case_defects)} / 可疑 {len(case_susp)}')
    print(f'README: {readme_docs} 文档 / {readme_refs} 处引用 / 确认错误 {len(readme_defects)} / 可疑 {len(readme_susp)}')
    print(f'简名  : 必须改 {len(amb_must)} 处 / 章内唯一允许 {amb_allowed} 处')
    total = len(case_defects) + len(readme_defects)
    print('结果: ' + ('PASS' if total == 0 else 'FAIL'))

    if total:
        print('\n确认错误（文件:行 → 现状 → 应为）')
        for where, cur, should, why in (case_defects + readme_defects):
            print(f'  {where} | {cur} | {should} | {why}')
    if case_susp or readme_susp:
        print('\n可疑（需人工定性，不阻断）')
        for where, cur, should, why in (case_susp + readme_susp):
            print(f'  {where} | {cur} | {should} | {why}')
    if amb_must:
        print('\n歧义简名（WARN，不阻断；按章内唯一性判定）')
        for where, tok, should, why in amb_must:
            print(f'  {where} | {tok} | 应为 {should} | {why}')
    return 0 if total == 0 else 1


if __name__ == '__main__':
    sys.exit(main())