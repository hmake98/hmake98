"""Build the hmake98 profile: README.md and every SVG in assets/, from public GitHub data.

README.md is generated, so edit the text in this file and run:

    python3 -m venv .venv && .venv/bin/pip install --require-hashes -r scripts/requirements.txt
    GH_TOKEN=$(gh auth token) .venv/bin/python scripts/build_profile.py

A token is required because GitHub only lists star dates to signed-in callers.
Nothing is written unless every request succeeds.
"""

import base64
import functools
import html
import io
import json
import math
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
FONT_DIR = Path(__file__).resolve().parent / 'fonts'
USER, ORG_NAME = 'hmake98', 'BackendWorks'
NOW = datetime.now(timezone.utc)
ASOF = f'{NOW.day} {NOW:%b %Y}'

# ---------- text ----------
ROLES = ['Senior fullstack engineer', 'Forward deployed engineer', 'Senior backend engineer']
TOOLS = [
    ('Services', ['Node.js', 'NestJS', 'GraphQL', 'gRPC', 'Temporal']),
    ('Data & messaging', ['PostgreSQL', 'MongoDB', 'Redis', 'RabbitMQ']),
    ('Infrastructure', ['AWS', 'Docker', 'Kubernetes']),
]
PERSONAL_PROJECTS = [
    ('fastify-typescript', 'Fastify and TypeScript starter with Prisma.', 'TypeScript'),
    ('nestjs-starter', 'NestJS starter with JWT auth, Prisma, Redis, BullMQ and Swagger.', 'TypeScript'),
    ('rmq-board', 'RabbitMQ dashboard for monitoring queues, inspecting messages and publishing.', 'JavaScript'),
    ('snapflow-desktop', 'Local-first desktop app for bug reports: capture, annotate, file the issue.', 'TypeScript'),
]
ORG_PROJECTS = [
    ('nestjs-microservices', 'NestJS microservices monorepo with gRPC, a Kong API gateway and shared Prisma packages.', 'NestJS'),
    ('auth-service', 'NestJS authentication service: JWT login, token refresh, gRPC token validation.', 'TypeScript'),
    ('post-service', 'NestJS posts service: REST CRUD with gRPC-based auth.', 'TypeScript'),
]
CONTACT = [
    ('Website', 'hmake.dev', 'https://hmake.dev'),
    ('LinkedIn', 'in/hmake98', 'https://linkedin.com/in/hmake98'),
    ('Instagram', '@heinharsh', 'https://instagram.com/heinharsh'),
    ('Email', 'harsh.make1998@gmail.com', 'mailto:harsh.make1998@gmail.com'),
]


# ---------- public GitHub data ----------
def api(path, accept='application/vnd.github+json'):
    """Yield every item from a paginated list, or the single object."""
    url = f'https://api.github.com{path}'
    while url:
        request = Request(url, headers={
            'Accept': accept, 'Authorization': f'Bearer {os.environ["GH_TOKEN"]}', 'X-GitHub-Api-Version': '2022-11-28'})
        with urlopen(request, timeout=30) as response:
            body = json.load(response)
            links = response.headers.get('Link', '').split(',')
        yield from body if isinstance(body, list) else [body]
        url = next((link.split('>', 1)[0].strip()[1:] for link in links if 'rel="next"' in link), None)


def public_repos(path):
    repos = [r for r in api(path) if r['visibility'] == 'public' and not r['fork']]
    if not repos:
        raise SystemExit(f'no public repositories returned by {path}')
    return {r['name']: r for r in repos}


def load():
    """Read all figures into module globals. Personal and organisation totals stay separate."""
    global STARS, FORKS, NREPO, OSTARS, OFORKS, OREPO, OC, YEARS, LANGP, PROJ, OPROJ
    own = public_repos(f'/users/{USER}/repos?type=owner&per_page=100')
    org = public_repos(f'/orgs/{ORG_NAME}/repos?type=public&per_page=100')
    total = lambda repos, key: sum(r[key] for r in repos.values())
    STARS, FORKS, NREPO = total(own, 'stargazers_count'), total(own, 'forks_count'), len(own)
    OSTARS, OFORKS, OREPO = total(org, 'stargazers_count'), total(org, 'forks_count'), len(org)
    PROJ = [(own[name], text, tag) for name, text, tag in PERSONAL_PROJECTS]
    OPROJ = [(org[name], text, tag) for name, text, tag in ORG_PROJECTS]
    starred = [name for name, repo in own.items() if repo['stargazers_count']]
    with ThreadPoolExecutor(8) as pool:
        commits = pool.map(lambda p: list(api(f'/repos/{ORG_NAME}/{p[0]}/contributors?per_page=100')), ORG_PROJECTS)
        stars = pool.map(lambda name: list(api(f'/repos/{USER}/{name}/stargazers?per_page=100', 'application/vnd.github.star+json')), starred)
        languages = pool.map(lambda name: next(api(f'/repos/{USER}/{name}/languages')), own)
        OC = {p[0]: next((c['contributions'] for c in people if c.get('login') == USER), 0) for p, people in zip(ORG_PROJECTS, commits)}
        counts, sizes = {}, {}
        for item in (item for page in stars for item in page):
            year = int(item['starred_at'][:4])
            counts[year] = counts.get(year, 0) + 1
        for repo_sizes in languages:
            for language, size in repo_sizes.items():
                sizes[language] = sizes.get(language, 0) + size
    YEARS = {year: counts.get(year, 0) for year in range(max(min(counts), NOW.year - 5), NOW.year + 1)}
    everything, top = sum(sizes.values()), sorted(sizes.items(), key=lambda item: -item[1])[:4]
    LANGP = [(name, size / everything * 100) for name, size in top]
    LANGP.append(('Other', 100 - sum(share for _, share in LANGP)))


def new_since(repo):
    """'new, Dec 2026' for a repository under 90 days old with no stars yet, else None."""
    created = datetime.fromisoformat(repo['created_at'].replace('Z', '+00:00'))
    return f'new, {created:%b %Y}' if not repo['stargazers_count'] and NOW - created < timedelta(days=90) else None


# ---------- SVG helpers ----------
def font_path(weight):
    return FONT_DIR / f'jetbrains-mono-{weight}-normal.woff2'


@functools.lru_cache(None)
def glyphs(weight):
    return set(TTFont(font_path(weight)).getBestCmap())


def tw(text, font, weight, size, ls=0):
    """Text width. JetBrains Mono is monospaced at 0.6 em."""
    missing = [c for c in text if ord(c) not in glyphs(weight)]
    if missing:
        raise SystemExit(f'no glyph for {missing} in {text!r}')
    return len(text) * (size * .6 + ls)


@functools.lru_cache(None)
def b64(font, weight, chars):
    """The font cut down to the characters one SVG uses, because README images cannot load a shared font."""
    options = subset.Options()
    options.flavor, options.hinting, options.layout_features, options.name_IDs = 'woff2', False, [], []
    font_file = subset.load_font(str(font_path(weight)), options)
    cutter = subset.Subsetter(options)
    cutter.populate(text=chars)
    cutter.subset(font_file)
    out = io.BytesIO()
    subset.save_font(font_file, out, options)
    return base64.b64encode(out.getvalue()).decode()


def wrap(text, font, weight, size, width):
    lines, current = [], ''
    for word in text.split():
        candidate = f'{current} {word}'.strip()
        if current and tw(candidate, font, weight, size) > width:
            lines.append(current)
            current = word
        else:
            current = candidate
    return lines + [current]


class Svg:
    def __init__(s, w, h, title=''):
        s.w, s.h, s.title, s.o, s.fonts, s.css, s.defs = w, h, title, [], {}, [], []
    def raw(s, x): s.o.append(x); return s
    def rect(s, x, y, w, h, fill='none', rx=0, stroke=None, sw=1, extra=''):
        st = f'fill:{v(fill)}' + (f';stroke:{v(stroke)};stroke-width:{sw}' if stroke else '')
        return s.raw(f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}"' + (f' rx="{n(rx)}"' if rx else '') + f' style="{st}" {extra}/>')
    def path(s, d, stroke=None, sw=1, fill='none', extra='', cap='round'):
        st = f'fill:{v(fill)}' + (f';stroke:{v(stroke)};stroke-width:{sw};stroke-linecap:{cap};stroke-linejoin:round' if stroke else '')
        return s.raw(f'<path d="{d}" style="{st}" {extra}/>')
    def circ(s, x, y, r, fill='none', stroke=None, sw=1, extra=''):
        st = f'fill:{v(fill)}' + (f';stroke:{v(stroke)};stroke-width:{sw}' if stroke else '')
        return s.raw(f'<circle cx="{n(x)}" cy="{n(y)}" r="{n(r)}" style="{st}" {extra}/>')
    def text(s, x, y, t, f, size, fill='ink', w=400, a='start', ls=0, extra=''):
        width = tw(t, f, w, size, ls)
        s.fonts.setdefault((f, w), set()).update(t)
        anchor = '' if a == 'start' else f' text-anchor="{a}"'
        s.raw(f'<text x="{n(x)}" y="{n(y)}" class="{f}{w}" font-size="{size}"{anchor}' + (f' letter-spacing="{ls}"' if ls else '') + f' style="fill:{v(fill)}" xml:space="preserve" {extra}>{html.escape(t, quote=False)}</text>')
        return width
    def para(s, x, y, t, f, size, width, lh, fill='ink', w=400):
        for l in wrap(t, f, w, size, width): s.text(x, y, l, f, size, fill, w); y += lh
        return y
    def render(s, themes, mode):
        """mode: light | dark | auto (auto follows prefers-color-scheme; used for the phone file)."""
        def vars_(m): return ':root{' + ''.join(f'--{k}:{c};' for k, c in themes[m].items()) + '}'
        css = vars_('light') + '@media (prefers-color-scheme:dark){' + vars_('dark') + '}' if mode == 'auto' else vars_(mode)
        for (f, w), ch in sorted(s.fonts.items()):
            css += f"@font-face{{font-family:{f}{w};src:url(data:font/woff2;base64,{b64(f, w, ''.join(sorted(ch)))}) format('woff2')}}"
            fb = 'ui-monospace,Menlo,Consolas,monospace'
            css += f'.{f}{w}{{font-family:{f}{w},{fb}}}'
        if s.css: css += '@media (prefers-reduced-motion:no-preference){' + ''.join(s.css) + '}'
        return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{n(s.w)}" height="{n(s.h)}" viewBox="0 0 {n(s.w)} {n(s.h)}" preserveAspectRatio="none" role="img">'
                f'<title>{html.escape(s.title)}</title><style>{css}</style>' + (f'<defs>{"".join(s.defs)}</defs>' if s.defs else '') + ''.join(s.o) + '</svg>')
def n(x): return f'{x:.2f}'.rstrip('0').rstrip('.') if isinstance(x, float) else str(x)
def v(c): return c if c in ('none',) or c.startswith('#') or c.startswith('url') else f'var(--{c})'


def star(x, y, r):
    p = [(x + (r if i % 2 == 0 else r * .42) * math.sin(i * math.pi / 5), y - (r if i % 2 == 0 else r * .42) * math.cos(i * math.pi / 5)) for i in range(10)]
    return 'M' + 'L'.join(f'{a:.1f} {b:.1f}' for a, b in p) + 'Z'
def fork(s, x, y, c, k=1):
    s.path(f'M{x} {y-4*k}v{2*k}q0 {2*k} {2*k} {2*k}h{4*k}q{2*k} 0 {2*k} {-2*k}v{-2*k}M{x+4*k} {y}v{4*k}', c, 1.4 * k)
    for a, b in ((0, -5.5), (8, -5.5), (4, 5.5)): s.circ(x + a * k, y + b * k, 1.7 * k, 'none', c, 1.3 * k)


# ---------- the theme ----------
THEME = {
 'light': dict(bg='#fcf8f3', bar='#f3ebe2', ink='#2b2320', dim='#75675e', line='#dccfc3', acc='#b3471f', soft='#f6e7dc', ok='#3b7440', key='#6a4fa3', b1='#b3471f', b2='#d98a63', b3='#6a4fa3', b4='#3b7440', b5='#b5a79b'),
 'dark': dict(bg='#171311', bar='#211b18', ink='#f3e9e1', dim='#a39389', line='#3d332d', acc='#f08a5d', soft='#2b211c', ok='#93c58a', key='#bda9ee', b1='#f08a5d', b2='#a85c3c', b3='#bda9ee', b4='#93c58a', b5='#5d5049')}
F = 'jb'
PIX = {'H': ['1...1', '1...1', '1...1', '11111', '1...1', '1...1', '1...1'], 'A': ['.111.', '1...1', '1...1', '11111', '1...1', '1...1', '1...1'],
       'R': ['1111.', '1...1', '1...1', '1111.', '1.1..', '1..1.', '1...1'], 'S': ['.1111', '1....', '1....', '.111.', '....1', '....1', '1111.']}


def build(m):
    W = 320 if m else 846; X = 16 if m else 30; fs = 12 if m else 15; lh = 19 if m else 25; cw = fs * .6; iw = W - 2 * X; ind = 18 if m else 27
    out = []
    def panel(h, title, first=False, last=False, w=W, left=True, right=True):
        s = Svg(w, h, title); r = 12
        if first: d = f'M.5 {h}V{r}Q.5 .5 {r} .5H{w-r}Q{w-.5} .5 {w-.5} {r}V{h}'
        elif last: d = f'M.5 0V{h-r}Q.5 {h-.5} {r} {h-.5}H{w-r}Q{w-.5} {h-.5} {w-.5} {h-r}V0'
        else: d = None
        if d: s.path(d, 'line', 1, 'bg', cap='butt')
        else:
            s.rect(0, 0, w, h, 'bg')
            if left: s.path(f'M.5 0V{h}', 'line', 1, cap='butt')
            if right: s.path(f'M{w-.5} 0V{h}', 'line', 1, cap='butt')
        return s
    def prompt(s, y, cmd, arg=''):
        h = fs + (14 if m else 18)
        s.rect(X - 8, y, W - 2 * X + 16, h, 'soft', 5)
        cy = y + h / 2; k = fs * .28
        s.path(f'M{X+2} {n(cy-k)}l{n(k)} {n(k)}l{n(-k)} {n(k)}', 'acc', 2.2)
        x = X + ind; x += s.text(x, cy + fs * .35, cmd, F, fs, 'ink', 700)
        if arg: s.text(x + cw, cy + fs * .35, arg, F, fs, 'dim')
        return y + h
    def dot(s, y, c='ok'): s.circ(X + 4, y - fs * .34, fs * .27, c)
    def elbow(s, x, y): s.path(f'M{n(x)} {n(y-fs*.95)}V{n(y-fs*.32)}H{n(x+cw*1.3)}', 'dim', 1.3)

    # 1 header
    H = 292 if m else 326
    s = panel(H, 'Harsh Makwana. ' + ', '.join(ROLES) + '. Ahmedabad, India. 6+ years building distributed systems.', first=True)
    bh = 30 if m else 38
    s.path(f'M1 {bh}V12Q1 1 12 1H{W-12}Q{W-1} 1 {W-1} 12V{bh}Z', None, fill='bar'); s.path(f'M1 {bh}H{W-1}', 'line', cap='butt')
    for i, c in enumerate(('acc', 'b2', 'b5')): s.circ(X + 2 + i * (13 if m else 16), bh / 2, 3.6 if m else 4.5, c)
    s.text(W / 2, bh / 2 + 4, 'hmake98: session', F, 11 if m else 13, 'dim', a='middle')
    px = 8 if m else 13; gx, gy = X, bh + (26 if m else 38); x = gx; i = 0
    for ch in 'HARSH':
        for r_, row in enumerate(PIX[ch]):
            for c_, b in enumerate(row):
                if b == '1':
                    s.rect(x + c_ * px + 2.5, gy + r_ * px + 2.5, px - 1, px - 1, 'b2')
                    s.rect(x + c_ * px, gy + r_ * px, px - 1, px - 1, 'acc')
        x += px * (6 if not m else 5.8)
    # sprout: an original pixel plant, since the terrace garden is his other hobby
    q = 4 if m else 13; sx, sy = (W - X - 9 * q, 0) if m else (W - X - 11 * q, gy - 8)
    leaf = ['..44.....', '.444..44.', '..444444.', '....44...', '....4....', '....4....', '.2222222.', '..11111..', '..11111..', '..11111..']
    s.css.append('@keyframes sway{0%%,100%%{transform:translateX(0)}50%%{transform:translateX(%spx)}}.sway{animation:sway 3s steps(2,jump-none) infinite}' % q)
    if not m:
        for r_, row in enumerate(leaf):
            g = ''.join(f'<rect x="{sx+c*q}" y="{sy+r_*q}" width="{q}" height="{q}" style="fill:var(--b{b})"/>' for c, b in enumerate(row) if b != '.')
            s.raw(f'<g class="sway">{g}</g>' if r_ < 3 else g)
    y = gy + 7 * px + (30 if m else 42)
    roles = [('' if i else 'role', t) for i, t in enumerate(ROLES)]
    facts = [('focus', 'Distributed systems and cloud' if not m else 'Distributed systems, cloud'), ('uptime', '6+ years'), ('cwd', 'Ahmedabad, India')]
    if m:
        s.text(X, y, 'Harsh Makwana', F, 17, 'ink', 700); y += 24
        for k, t in roles + facts: s.text(X, y, k, F, fs, 'dim'); s.text(X + 8 * cw, y, t, F, fs, 'ink'); y += lh
        for r_, row in enumerate(leaf):
            for c, b in enumerate(row):
                if b != '.': s.rect(W - X - 38 + c * 4, gy + 14 + r_ * 4, 4, 4, 'b' + b)
    else:
        s.text(X, y, 'Harsh Makwana', F, 22, 'ink', 700); y += 32
        for xx, rows in ((X, roles), (X + 460, facts)):
            for i, (k, t) in enumerate(rows): s.text(xx, y + i * 26, k, F, fs, 'dim'); s.text(xx + 8 * cw, y + i * 26, t, F, fs, 'ink')
    out.append(('header', s, 100, 'https://hmake.dev'))

    # 2 about as a worked task list
    items = [('ok', 'Design backend services and event-driven systems'), ('ok', 'Build workflows with Temporal, gRPC and NestJS'), ('ok', 'Run on-demand infrastructure on AWS'),
             ('ok', 'Build real-time audio and video pipelines'), ('now', 'Learning LLM tooling: LangChain, RAG'), ('off', 'After hours: Claude agentic workflows, gardening, travel, local food')]
    s = panel(1000, 'What I do: ' + '; '.join(t for _, t in items))
    y = prompt(s, 10, 'what do you work on?') + lh * 1.25
    dot(s, y); y = s.para(X + ind, y, 'I build distributed systems, event-driven services and cloud infrastructure.', F, fs, iw - ind, lh, 'ink')
    y += lh * .2
    for j, (st, t) in enumerate(items):
        bx = X + ind + (0 if m else 2 * cw); b = fs * .78; by = y - fs * .74
        if j == 0 and not m: elbow(s, X + ind, y)
        if st == 'ok': s.rect(bx, by, b, b, 'none', 2, 'ok', 1.4); s.path(f'M{n(bx+b*.22)} {n(by+b*.52)}l{n(b*.2)} {n(b*.22)}l{n(b*.36)} {n(-b*.44)}', 'ok', 1.7)
        elif st == 'now': s.rect(bx, by, b, b, 'acc', 2, extra='class="blink"')
        else: s.rect(bx, by, b, b, 'none', 2, 'dim', 1.4)
        y = s.para(bx + 2.4 * cw, y, t, F, fs, W - X - bx - 2.4 * cw, lh, 'acc' if st == 'now' else 'ink' if st == 'ok' else 'dim', 700 if st == 'now' else 400)
    s.css.append('@keyframes bl{50%{opacity:.25}}.blink{animation:bl 1.6s ease-in-out infinite}')
    s.h = int(y + 2); out.append(('about', refit(s, panel, W), 100, None))

    # 3 tools
    s = panel(1000, 'Tools. ' + ' '.join(f'{g}: {", ".join(t)}.' for g, t in TOOLS))
    y = prompt(s, 10, '/tools', '' if m else 'what I reach for') + lh * 1.25
    for gi, (g, ts) in enumerate(TOOLS):
        dot(s, y, ('b1', 'b3', 'b4')[gi]); s.text(X + ind, y, g, F, fs, 'ink', 700); y += lh * (1.15 if m else 1.2)
        elbow(s, X + ind, y); x = x0 = X + ind + 2.4 * cw
        for t in ts:
            w = tw(t, F, 400, fs) + (14 if m else 20)
            if x + w > W - X: x = x0; y += lh * (1.35 if m else 1.4)
            s.rect(x, y - fs * 1.12, w, fs * 1.65, 'none', 4, ('b1', 'b3', 'b4')[gi], 1.1); s.text(x + w / 2, y, t, F, fs, 'ink', a='middle'); x += w + (6 if m else 9)
        y += lh * 1.5
    s.h = int(y - lh * .4); out.append(('tools', refit(s, panel, W), 100, None))

    # 4 stats
    s = panel(1000, f'Stats as of {ASOF}. Personal: {NREPO} public repositories, {STARS} stars, {FORKS} forks. BackendWorks organisation: {OREPO} repositories, {OSTARS} stars, {OFORKS} forks.')
    y = prompt(s, 10, '/stats', '' if m else 'public data only') + (20 if m else 26)
    def bignum(x, y, val, lab, c='acc'):
        s.text(x, y, val, F, 26 if m else 36, c, 700); s.text(x, y + (17 if m else 23), lab, F, 11 if m else 13, 'dim')
    def group(x, y, w, title, sub, vals, c):
        h = 92 if m else 122
        s.rect(x, y, w, h, 'none', 6, 'line'); s.text(x + 12, y + (19 if m else 25), title, F, fs, 'ink', 700)
        s.text(x + w - 12, y + (19 if m else 25), sub, F, 10.5 if m else 12, 'dim', a='end')
        for i, (a, b) in enumerate(vals): bignum(x + 12 + i * (w - 16) / 3, y + (55 if m else 72), a, b, c)
        return y + h
    pv = [(str(STARS), 'stars'), (str(FORKS), 'forks'), (str(NREPO), 'repos')]; ov = [(str(OSTARS), 'stars'), (str(OFORKS), 'forks'), (str(OREPO), 'repos')]
    if m: y = group(X, y, iw, 'hmake98', 'personal', pv, 'acc') + 8; y = group(X, y, iw, 'BackendWorks', 'organisation', ov, 'key') + 26
    else: group(X, y, 385, 'hmake98', 'personal', pv, 'acc'); y = group(X + 401, y, 385, 'BackendWorks', 'organisation', ov, 'key') + 40
    s.text(X, y, 'stars gained per year', F, fs, 'ink', 700); s.text(W - X, y, 'personal repos', F, 10.5 if m else 12, 'dim', a='end'); y += lh * 1.1
    mx = max(YEARS.values()) or 1; cell = 6 if m else 9; ncell = int((iw - 13 * cw) // cell)
    for yr, val in sorted(YEARS.items()):
        s.text(X, y, str(yr), F, fs, 'dim'); k = max(1, round(val / mx * ncell)) if val else 0
        for c in range(ncell): s.rect(X + 6 * cw + c * cell, y - fs * .72, cell - 1.5, fs * .82, 'acc' if c < k else 'soft')
        s.text(W - X, y, str(val), F, fs, 'ink', 700, a='end'); y += lh * .92
    y += lh * .8
    s.text(X, y, 'languages', F, fs, 'ink', 700); s.text(W - X, y, 'by code size, personal repos' if not m else 'by code size', F, 10.5 if m else 12, 'dim', a='end'); y += lh * .5
    x = X; cols = ('b1', 'b3', 'b4', 'b2', 'b5')
    for (k, p), c in zip(LANGP, cols): w = iw * p / 100; s.rect(x, y, max(w - 2, 1), 12, c); x += w
    y += 12 + lh; x = X
    for (k, p), c in zip(LANGP, cols):
        lab = f'{k} {p:.1f}%'; w = 15 + tw(lab, F, 400, fs - 1.5) + (12 if m else 20)
        if x + w - 12 > W - X: x = X; y += lh * .95
        s.rect(x, y - fs * .62, 9, 9, c, 2); s.text(x + 15, y, lab, F, fs - 1.5, 'ink'); x += w
    s.h = int(y + lh * .9); out.append(('stats', refit(s, panel, W), 100, 'https://github.com/hmake98?tab=repositories'))

    # 5 projects: every row is its own link
    def head(key, title, cmd, arg, sub, c):
        s = panel(1000, title); y = prompt(s, 10, cmd, arg) if cmd else 6
        y += lh * 1.25; dot(s, y, c); x = X + ind; s.text(x, y, sub[0], F, fs, 'ink', 700); s.text(W - X, y, sub[1], F, 10.5 if m else 12, 'dim', a='end')
        s.h = int(y + lh * .5); return (key, refit(s, panel, W), 100, sub[2])
    def row(r, d, t, org=False):
        nm = r['name']; st, fk = r['stargazers_count'], r['forks_count']; c = 'key' if org else 'acc'
        s = panel(1000, f'{r["full_name"]}: {d} {st} stars, {fk} forks.' + (f' {OC[nm]} commits by hmake98.' if org else ''))
        y = lh * .85; x = X + ind; elbow(s, x, y); x += 2.4 * cw
        s.text(x, y, nm, F, fs, c, 700); s.path(f'M{n(x)} {n(y+4)}H{n(x+tw(nm,F,700,fs))}', c, 1)
        mx_ = W - X; new = new_since(r)
        if new and not m: s.text(mx_, y, new, F, fs - 2, 'ok', 700, a='end')
        elif not m:
            mw = tw(str(fk), F, 400, fs); s.text(mx_, y, str(fk), F, fs, 'dim', a='end'); fork(s, mx_ - 38 - 8, y - 5, 'dim', .95)
            s.text(mx_ - 72, y, str(st), F, fs, 'ink', 700, a='end'); s.path(star(mx_ - 72 - 38, y - 5, 6.5), fill=c)
        if not m:
            y += lh * .92; tail = f'{t}, {OC[nm]} commits by hmake98' if org else t
            y = s.para(x, y, d, F, fs - 1, W - X - x, lh * .88, 'ink'); s.text(x, y, tail, F, fs - 2, 'dim'); y += lh * .5
        else:
            y += lh * .95; y = s.para(x, y, d, F, fs - .5, W - X - x, lh * .88, 'ink')
            if new: s.text(x, y, new, F, 11, 'ok', 700); s.h = int(y + lh * .5 + 2); return s
            s.path(star(x + 5, y - 4, 5.5), fill=c); w = s.text(x + 15, y, str(st), F, fs - .5, 'ink', 700); xx = x + 15 + w + 14
            fork(s, xx, y - 4, 'dim', .8); w = s.text(xx + 13, y, str(fk), F, fs - .5, 'dim'); xx += 13 + w + 14
            s.text(xx, y, f'{OC[nm]} commits by me' if org else t, F, 11, 'dim'); y += lh * .5
        s.h = int(y + 2); return s
    out.append(head('projects', 'Personal projects', '/projects', '' if m else 'open source', ('hmake98', 'personal', 'https://github.com/hmake98?tab=repositories'), 'acc'))
    for r, d, t in PROJ: s = row(r, d, t); out.append((r['name'], refit(s, panel, W), 100, r['html_url']))
    out.append(head('backendworks', f'BackendWorks organisation, {OREPO} public repositories', None, None, ('BackendWorks', f'organisation, {OREPO} repos', 'https://github.com/BackendWorks'), 'key'))
    for r, d, t in OPROJ: s = row(r, d, t, True); out.append(('org-' + r['name'], refit(s, panel, W), 100, r['html_url']))

    # 6 contact, 2x2 links, then the input box that closes the window
    s = panel(1000, 'Contact'); y = prompt(s, 10, '/contact'); s.h = int(y + 8); out.append(('contact', refit(s, panel, W), 100, None))
    for i, (k, lab, href) in enumerate(CONTACT):
        w = W // 2; h = 50 if m else 58; s = panel(h, f'{k}: {lab}', w=w, left=i % 2 == 0, right=i % 2 == 1)
        a = X if i % 2 == 0 else 4; bw = w - X - 4
        s.rect(a, 4, bw, h - 8, 'none', 6, 'line')
        if m and k == 'Email': s.text(a + 9, 21, 'harsh.make1998', F, 11, 'ink'); s.text(a + 9, 37, '@gmail.com', F, 11, 'ink')
        elif m: s.text(a + 9, 21, k, F, 11, 'acc', 700); s.text(a + 9, 37, lab, F, min(11, (bw - 14) / (.6 * len(lab))), 'ink')
        else: s.text(a + 16, h / 2 + 5, k, F, fs, 'acc', 700); s.text(a + 16 + 11 * cw, h / 2 + 5, lab, F, fs - 1, 'ink')
        out.append(('c-' + k.lower(), s, 50, href))
    H = 92 if m else 104; s = panel(H, 'End of session', last=True); bh = 34 if m else 42
    s.rect(X - 8, 14, iw + 16, bh, 'none', 8, 'acc', 1.3); cy = 14 + bh / 2; k = fs * .28
    s.path(f'M{X+4} {n(cy-k)}l{n(k)} {n(k)}l{n(-k)} {n(k)}', 'acc', 2.2)
    msg = "let's build something" if m else "let's build something that holds up in production"
    w = s.text(X + ind, cy + fs * .35, msg, F, fs, 'dim'); s.rect(X + ind + w + 4, cy - fs * .6, cw, fs * 1.2, 'acc', extra='class="cur"')
    s.css.append('@keyframes c{50%{opacity:0}}.cur{animation:c 1.1s steps(1) infinite}')
    s.text(X, H - 18, 'main', F, 11 if m else 13, 'ok', 700); s.text(W - X, H - 18, f'stats refreshed {ASOF}', F, 11 if m else 13, 'dim', a='end')
    out.append(('footer', s, 100, None)); return out
def refit(s, panel, W):
    """Rebuild the window background once the content height is known."""
    b = panel(s.h, s.title); s.o = b.o + s.o[len(b.o):]; return s


# ---------- output ----------
def main():
    load()
    desktop, phone = build(False), build(True)
    files, links = {}, []
    for (key, wide, width, href), (_, narrow, _, _) in zip(desktop, phone, strict=True):
        files[f'{key}-light.svg'] = wide.render(THEME, 'light')
        files[f'{key}-dark.svg'] = wide.render(THEME, 'dark')
        files[f'{key}-phone.svg'] = narrow.render(THEME, 'auto')
        # Keep this source order. For viewers who force dark mode, GitHub rewrites any source that mentions
        # prefers-color-scheme and drops its width condition, so a combined query would send phone art to desktops.
        picture = (f'<picture><source media="(max-width: 600px)" srcset="assets/{key}-phone.svg">'
                   f'<source media="(prefers-color-scheme: dark)" srcset="assets/{key}-dark.svg">'
                   f'<img src="assets/{key}-light.svg" width="{width}%" align="top" alt="{html.escape(wide.title)}"></picture>')
        links.append(f'<a href="{href}">{picture}</a>' if href else picture)
    assets = ROOT / 'assets'
    assets.mkdir(exist_ok=True)
    for old in assets.glob('*.svg'):
        if old.name not in files:
            old.unlink()
    for name, svg in files.items():
        (assets / name).write_text(svg, encoding='utf-8')
    # The images must touch, so the README keeps them on one line with no spaces between them.
    (ROOT / 'README.md').write_text('<!-- Generated by scripts/build_profile.py. Edit that file, not this one. -->\n<p>' + ''.join(links) + '</p>\n', encoding='utf-8')
    print(f'{len(files)} SVGs. Personal: {STARS} stars, {FORKS} forks, {NREPO} repos. {ORG_NAME}: {OSTARS} stars, {OFORKS} forks, {OREPO} repos.')


if __name__ == '__main__':
    main()
