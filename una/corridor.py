"""Uvoz koridora iz Civil 3D-a (LandXML 1.2) i priprema podataka za vožnju kroz koridor.

Čita strujno (datoteka može imati stotine MB): osovine (CoordGeom), nivelete (ProfAlign), poprečne presjeke koridora (CrossSect → DesignCrossSectSurf)
i teren (Surface/TIN). Izlaz je kompaktna struktura za una/data/koridor.html (vidi build_scene).

Konvencije LandXML-a: koordinate 'sjever istok', azimut u stepenima od sjevera u smjeru kazaljke, ofset presjeka + = desno u smjeru stacionaže,
visine presjeka su relativne u odnosu na niveletu osovine."""
import math, os, pickle, hashlib, tempfile
import xml.etree.ElementTree as ET
import numpy as np


class _NN:
    """Najbliža tačka (brute force, bez scipy)."""
    def __init__(self, xy): self.xy = np.asarray(xy, float)

    def query(self, q):
        q = np.asarray(q, float)
        if q.ndim == 1:
            d = np.hypot(self.xy[:, 0] - q[0], self.xy[:, 1] - q[1]); j = int(np.argmin(d)); return float(d[j]), j
        dm = np.empty(len(q)); jm = np.empty(len(q), int)
        for a in range(0, len(q), 4000):
            c = q[a:a + 4000]; d = np.hypot(c[:, None, 0] - self.xy[None, :, 0], c[:, None, 1] - self.xy[None, :, 1]); jm[a:a + 4000] = d.argmin(1); dm[a:a + 4000] = d.min(1)
        return dm, jm
from .i18n import _T, _TF

NS = "{http://www.landxml.org/schema/LandXML-1.2}"


def _tag(el): return el.tag.rsplit("}", 1)[-1]


def _f(s, d=0.0):
    try: return float(s)
    except (TypeError, ValueError): return d


# ----------------------------------------------------------------------------------------------- osovina
class Align:
    """Osovina iz LandXML-a: plan (integracija elemenata) i niveleta (PVI + parabole)."""

    def __init__(self, name, sta0, elems):
        self.name = name; self.sta0 = sta0; self.elems = elems
        self._build(); self.pvi = []

    def _build(self):
        S, N, E, NU = [], [], [], []; sta = self.sta0; nu = None
        for e in self.elems:
            n0, e0 = e["start"]; L = e["length"]
            if e["type"] == "Line":
                if "end" in e: nu = math.atan2(e["end"][1] - n0 + 0.0 * e0, 0.0) if False else math.atan2(e["end"][1] - e0, e["end"][0] - n0)
                else: nu = math.radians(e["dir"])
                k0 = k1 = 0.0
            elif e["type"] == "Curve":
                sg = 1.0 if e["rot"] == "cw" else -1.0; k0 = k1 = sg / e["radius"]
                if nu is None: nu = math.radians(e["dirStart"])
            else:
                sg = 1.0 if e["rot"] == "cw" else -1.0
                k0 = 0.0 if e["rs"] == math.inf else sg / e["rs"]; k1 = 0.0 if e["re"] == math.inf else sg / e["re"]
                if nu is None: nu = math.radians(e["dirStart"])
            n = max(2, int(math.ceil(L / 0.5))); d = L / n; X, Y = n0, e0
            S.append(sta); N.append(X); E.append(Y); NU.append(nu)
            for j in range(n):
                kk = k0 + (k1 - k0) * (j + 0.5) / n; mid = nu + 0.5 * kk * d
                X += d * math.cos(mid); Y += d * math.sin(mid); nu += kk * d
                S.append(sta + (j + 1) * d); N.append(X); E.append(Y); NU.append(nu)
            # sljedeći element počinje od vlastite Start tačke (bez driftanja); azimut se prenosi
            sta += L
        self.S = np.array(S); self.N = np.array(N); self.E = np.array(E); self.NU = np.array(NU)
        self.s_end = sta

    def pos(self, s):
        s = np.asarray(s, float)
        return np.interp(s, self.S, self.N), np.interp(s, self.S, self.E)

    def heading(self, s):
        s = np.asarray(s, float); h = np.unwrap(self.NU)
        return np.interp(s, self.S, h)

    def curvature(self, s):
        s = np.asarray(s, float); h = np.unwrap(self.NU)
        ds = np.diff(self.S); m = ds > 1e-9
        k = np.diff(h)[m] / ds[m]; mid = (self.S[:-1] + self.S[1:])[m] / 2
        return np.interp(s, mid, k)                                              # + = desno (azimut raste)

    def z(self, s):
        """Nivelete: PVI (s, z) i ParaCurve (s_pvi, z_pvi, L)."""
        s = np.atleast_1d(np.asarray(s, float)); P = self.pvi
        if not P: return np.zeros_like(s)
        ps = np.array([p[0] for p in P]); pz = np.array([p[1] for p in P]); pl = np.array([p[2] for p in P])
        g = np.diff(pz) / np.diff(ps)
        out = np.interp(s, ps, pz)                                               # pravci između PVI
        for i in range(1, len(P) - 1):
            L = pl[i]
            if L <= 0: continue
            gi, go = g[i - 1], g[i]; b = ps[i] - L / 2; m = (s >= b) & (s <= ps[i] + L / 2)
            x = s[m] - b; out[m] = pz[i] - gi * L / 2 + gi * x + (go - gi) * x * x / (2 * L)
        return out


def _parse_align(el):
    elems = []; cg = next((c for c in el if _tag(c) == "CoordGeom"), None)
    if cg is None: return None
    for g in cg:
        t = _tag(g)
        if t not in ("Line", "Curve", "Spiral"): continue
        st = next((c for c in g if _tag(c) == "Start"), None)
        if st is None: continue
        p = st.text.split(); d = dict(type=t, length=_f(g.get("length")), start=(float(p[0]), float(p[1])))
        en = next((c for c in g if _tag(c) == "End"), None)
        if en is not None: q = en.text.split(); d["end"] = (float(q[0]), float(q[1]))
        if t == "Line": d["dir"] = _f(g.get("dir"))
        elif t == "Curve": d.update(rot=g.get("rot", "cw"), radius=_f(g.get("radius"), 1e9), dirStart=_f(g.get("dirStart")))
        else:
            rs, re_ = g.get("radiusStart", "INF"), g.get("radiusEnd", "INF")
            d.update(rot=g.get("rot", "cw"), rs=math.inf if rs == "INF" else _f(rs), re=math.inf if re_ == "INF" else _f(re_), dirStart=_f(g.get("dirStart")))
        elems.append(d)
    return elems


def _parse_profile(pr):
    out = []
    for pa in pr:
        if _tag(pa) != "ProfAlign": continue
        for k in pa:
            t = _tag(k); a = (k.text or "").split()
            if t in ("PVI", "ParaCurve") and len(a) >= 2: out.append((float(a[0]), float(a[1]), _f(k.get("length")) if t == "ParaCurve" else 0.0))
        break
    return out


# ----------------------------------------------------------------------------------------------- čitanje datoteke
def kor_range(cfg):
    """Opseg stacionaža koridora: zadani 'od'/'do' ako su upisani, inače cijela trasa (od najmanjeg 'od' do najvećeg 'do' u sekcijama)."""
    kc = cfg.get("koridor") or {}
    def num(v):
        try: return float(str(v).replace(",", "."))
        except (TypeError, ValueError): return None
    a, b = num(kc.get("od")), num(kc.get("do"))
    secs = [s for s in cfg.get("sekcije", []) if s.get("od") not in (None, "") and s.get("do") not in (None, "")]
    if a is None: a = min((float(s["od"]) for s in secs), default=0.0)
    if b is None: b = max((float(s["do"]) for s in secs), default=a + 1500.0)
    return a, b


# Prepoznavanje elemenata presjeka po nazivu. Ključevi pravila (cfg["koridor"]["nazivi"]) -> interni naziv.
NAZIV_KLJUC = {"kolovoz": "Pave1", "most": "Ploca_mosta", "vijenac": "Vijenac", "tunel": "Sekundarna_obloga", "humus": "Humus_skarpa", "ivicnjak": "Curb"}
NAZIV_ZADANO = {"Ploca_mosta": ("deck", "bridge_deck", "bridgedeck", "slab", "bridge_slab"), "Vijenac": ("parapet", "barrier", "bridge_barrier", "njb", "new_jersey"),
                "Sekundarna_obloga": ("lining", "tunnel_lining", "inner_lining", "secondary_lining"), "Pave1": ("pave", "pavement", "asphalt", "wearing", "wearing_course", "carriageway"),
                "Humus_skarpa": ("topsoil", "humus", "top_soil"), "Curb": ("kerb", "curb", "kerb_stone")}


def naziv_pravila(cfg_naz):
    """Pravila iz konfiguracije: {'most': 'Deck, Slab', 'tunel': ['Lining']} -> {interni_naziv: [dijelovi naziva (mala slova)]}."""
    r = {}
    for k, v in (cfg_naz or {}).items():
        t = NAZIV_KLJUC.get(str(k).strip().lower())
        if not t: continue
        L = v if isinstance(v, (list, tuple)) else str(v or "").split(",")
        L = [str(x).strip().lower() for x in L if str(x).strip()]
        if L: r[t] = L
    return r


def canon_name(name, rules):
    """Vraća interni naziv elementa (kao u Civil 3D koridoru iz primjera) ili izvorni naziv ako nijedno pravilo ne pogađa."""
    if not name: return name
    n = name.strip().lower()
    if name in NAZIV_ZADANO or name in ("Top", "Bankina", "Sloj1", "Sloj1_vrh", "Humus_dno", "Ivicnjak", "Ivicnjak_sa_procjepom", "Gutter", "Rigol"): return name
    for t, L in (rules or {}).items():
        if any(x in n for x in L): return t
    for t, L in NAZIV_ZADANO.items():
        if n in L: return t
    return name


def load_landxml(path, s_from, s_to, log=print, margin=60.0, nazivi=None):
    """Jedan prolaz kroz datoteku. Vraća dict: aligns{name: Align}, sect{name: [(sta, [(ime, strana, [(ofs, z, kod),…]),…]),…]}, tin (Nx3 sjever/istok/z), faces (Mx3)."""
    key = hashlib.md5(f"v3|{os.path.abspath(path)}|{os.path.getsize(path)}|{os.path.getmtime(path)}|{s_from}|{s_to}|{sorted(naziv_pravila(nazivi).items())}".encode()).hexdigest()
    cache = os.path.join(tempfile.gettempdir(), f"una_koridor_{key}.pkl")
    if os.path.isfile(cache):
        try:
            R = pickle.load(open(cache, "rb")); log(_T("Koridor: učitano iz privremene memorije (cache).")); return R
        except Exception: pass
    log(_TF("Koridor: čitam {0} ({1:.0f} MB) – može potrajati nekoliko minuta …", os.path.basename(path), os.path.getsize(path) / 1e6))
    aligns = {}; sect = {}; al_name = None; stack = []; pts = []; ids = {}; faces = []; pcount = 0
    rules = naziv_pravila(nazivi); vidjeni = {}
    for ev, el in ET.iterparse(path, events=("start", "end")):
        t = _tag(el)
        if ev == "start":
            stack.append(t)
            if t == "Alignment": al_name = el.get("name"); aligns[al_name] = dict(sta0=_f(el.get("staStart")), elems=None, pvi=[])
            continue
        stack.pop()
        if t == "CoordGeom":
            aligns[al_name]["elems"] = _parse_align_cg(el)
        elif t == "Profile" and al_name in aligns:
            if not aligns[al_name]["pvi"]: aligns[al_name]["pvi"] = _parse_profile(el)
            el.clear()
        elif t == "CrossSect":
            sta = _f(el.get("sta"))
            if s_from - margin <= sta <= s_to + margin:
                secs = []
                for ch in el:
                    if _tag(ch) != "DesignCrossSectSurf": continue
                    pp = []
                    for g in ch:
                        a = (g.text or "").split()
                        if len(a) >= 2: pp.append((float(a[0]), float(a[1]), g.get("code")))
                    cn = canon_name(ch.get("name"), rules); vidjeni[ch.get("name")] = cn
                    secs.append((cn, ch.get("side"), pp))
                sect.setdefault(al_name, []).append((sta, secs))
            el.clear()
        elif t == "P" and stack[-1] == "Pnts":
            a = el.text.split(); ids[el.get("id")] = len(pts); pts.append((float(a[0]), float(a[1]), float(a[2]))); el.clear()
        elif t == "F" and stack[-1] == "Faces":
            if el.get("i") != "1" and el.text:
                a = el.text.split()
                if len(a) == 3: faces.append((a[0], a[1], a[2]))
            el.clear()
    prep = sorted(f"{a} → {b}" if a != b else a for a, b in vidjeni.items() if a)
    if prep: log(_TF("Koridor: nazivi elemenata presjeka: {0}", "; ".join(prep)))
    if vidjeni and not any(b in ("Ploca_mosta", "Vijenac", "Sekundarna_obloga") for b in vidjeni.values()):
        log(_T("Koridor: nijedan element nije prepoznat kao most ili tunel (ako ih ima, zadajte nazive u koridor → nazivi)."))
    for k, v in aligns.items():
        if not v["elems"]: raise ValueError(_TF("Koridor: osovina '{0}' nema geometriju (CoordGeom).", k))
    A = {}
    for k, v in aligns.items():
        a = Align(k, v["sta0"], v["elems"]); a.pvi = v["pvi"]; A[k] = a
    tin = np.array(pts, float) if pts else np.zeros((0, 3))
    fc = np.array([[ids[x] for x in f] for f in faces if all(x in ids for x in f)], int) if faces else np.zeros((0, 3), int)
    # zadrži samo teren oko koridora
    if len(tin) and sect:
        xs = np.concatenate([A[k].pos([s_from, (s_from + s_to) / 2, s_to])[0] for k in A]); ys = np.concatenate([A[k].pos([s_from, (s_from + s_to) / 2, s_to])[1] for k in A])
        # TIN pokriva i mnogo veće područje; filtriraj po koridoru (guste tačke osovine)
        ss = np.linspace(s_from, s_to, max(200, int((s_to - s_from) / 25))); cx = np.concatenate([A[k].pos(ss)[0] for k in A]); cy = np.concatenate([A[k].pos(ss)[1] for k in A])
        keep = np.zeros(len(tin), bool)
        d, _ = _NN(np.c_[cx, cy]).query(tin[:, :2]); keep = d < 320.0
        remap = -np.ones(len(tin), int); remap[keep] = np.arange(keep.sum())
        fm = keep[fc].all(axis=1) if len(fc) else np.zeros(0, bool)
        tin = tin[keep]; fc = remap[fc[fm]] if len(fc) else fc
    for k in sect: sect[k].sort(key=lambda r: r[0])
    R = dict(aligns=A, sect=sect, tin=tin, faces=fc)
    try: pickle.dump(R, open(cache, "wb"))
    except Exception: pass
    log(_TF("Koridor: {0} osovina, {1} presjeka u rasponu, teren {2} tačaka.", len(A), sum(len(v) for v in sect.values()), len(tin)))
    return R


def _parse_align_cg(cg):
    class _W:                       # omotač da _parse_align radi nad CoordGeom elementom
        def __iter__(self): return iter([cg])
    return _parse_align(_W())


# ----------------------------------------------------------------------------------------------- oblik presjeka
ENV_LAYERS = ("Top", "Bankina", "Humus_skarpa", "Curb", "Ivicnjak", "Ivicnjak_sa_procjepom", "Gutter", "Rigol", "Sloj1", "Sloj1_vrh")


def _segments(secs, names):
    out = []
    for nm, side, pp in secs:
        if nm in names:
            for a, b in zip(pp, pp[1:]): out.append((a[0], a[1], b[0], b[1]))
    return out


def _dp(pts, tol):
    if len(pts) < 3: return pts
    a = np.array(pts); keep = np.zeros(len(a), bool); keep[0] = keep[-1] = True; st = [(0, len(a) - 1)]
    while st:
        i, j = st.pop()
        if j <= i + 1: continue
        p0, p1 = a[i], a[j]; d = p1 - p0; n = math.hypot(*d) or 1e-9
        dist = np.abs(d[0] * (a[i + 1:j, 1] - p0[1]) - d[1] * (a[i + 1:j, 0] - p0[0])) / n
        k = int(np.argmax(dist))
        if dist[k] > tol: keep[i + 1 + k] = True; st += [(i, i + 1 + k), (i + 1 + k, j)]
    return [tuple(map(float, r)) for r in a[keep]]


def _envelope(segs, step=0.05):
    if not segs: return []
    S = np.array(segs); lo = min(S[:, 0].min(), S[:, 2].min()); hi = max(S[:, 0].max(), S[:, 2].max())
    g = np.arange(lo, hi + step, step); z = np.full(len(g), -np.inf)
    for x1, z1, x2, z2 in S:
        a, b = (x1, x2) if x1 <= x2 else (x2, x1); m = (g >= a - 1e-9) & (g <= b + 1e-9)
        if not m.any(): continue
        if abs(x2 - x1) < 1e-6: z[m] = np.maximum(z[m], max(z1, z2))
        else: z[m] = np.maximum(z[m], z1 + (z2 - z1) * (g[m] - x1) / (x2 - x1))
    ok = np.isfinite(z)
    if not ok.any(): return []
    z = np.interp(g, g[ok], z[ok])
    return _dp(list(zip(g, z)), 0.012)


def _ring(secs, cz=2.4):
    pts = [(p[0], p[1]) for nm, sd, pp in secs if nm == "Sekundarna_obloga" for p in pp if p[1] > 0.3]
    if not pts: return []
    bins = {}
    for x, z in pts:
        a = math.degrees(math.atan2(z - cz, x)); r = math.hypot(x, z - cz); b = int(round(a / 5.0))
        if b not in bins or r < bins[b][0]: bins[b] = (r, x, z)
    ks = sorted(bins); ring = []
    for b in range(1, 36):
        if b in bins: ring.append((bins[b][1], bins[b][2]))
        else:
            a = math.radians(b * 5.0); lo = [k for k in ks if k < b]; hi = [k for k in ks if k > b]
            if lo and hi:
                r = (bins[lo[-1]][0] + bins[hi[0]][0]) / 2; ring.append((r * math.cos(a), cz + r * math.sin(a)))
    return ring[::-1]            # od desnog zida preko tjemena do lijevog zida? (kut opada: ide od lijevo prema desno -> obrnuto)


def _ab_x(ss, z):
    """Presjeci konture AB konstrukcije (cut & cover) s horizontalom z."""
    xs = []
    for n, _, pp in ss:
        if n != "AB_konstrukcija": continue
        for p1, p2 in zip(pp, pp[1:]):
            if (p1[1] - z) * (p2[1] - z) <= 0 and p1[1] != p2[1]:
                xs.append(p1[0] + (p2[0] - p1[0]) * (z - p1[1]) / (p2[1] - p1[1]))
    return xs


def _vij_x(ss, z):
    """Presjeci konture vijenca s horizontalom z (ili najviše što vijenac seže)."""
    pp_ = [pp for n, _, pp in ss if n == "Vijenac"]
    if not pp_: return []
    xs = []; zt = max(p[1] for pp in pp_ for p in pp); zr = min(z, zt - 0.03)
    for pp in pp_:
        for p1, p2 in zip(pp, pp[1:]):
            if (p1[1] - zr) * (p2[1] - zr) <= 0 and p1[1] != p2[1]:
                xs.append(p1[0] + (p2[0] - p1[0]) * (zr - p1[1]) / (p2[1] - p1[1]))
    return xs


def _ring_cc(secs, e):
    """Unutrašnja kontura cut & cover okvira (lijevi zid → strop → desni zid) i srednji zid; ([], None) ako nema."""
    xr = [x for x in _ab_x(secs, 1.5) if x > e - 0.3]; xl = [x for x in _ab_x(secs, 1.5) if x < -(e - 0.3)]
    if not xr or not xl: return [], None
    xr = min(xr); xl = max(xl)
    def roof(x):
        zs = []
        for n, _, pp in secs:
            if n != "AB_konstrukcija": continue
            for p1, p2 in zip(pp, pp[1:]):
                if (p1[0] - x) * (p2[0] - x) <= 0 and p1[0] != p2[0]:
                    z = p1[1] + (p2[1] - p1[1]) * (x - p1[0]) / (p2[0] - p1[0])
                    if z > 2.5: zs.append(z)
        return min(zs) if zs else None
    xs = [xl + (xr - xl) * k / 14 for k in range(1, 14)]; rz = [(x, roof(x)) for x in xs]; rz = [(x, z) for x, z in rz if z is not None]
    if len(rz) < 3: return [], None
    zl = min(z for _, z in rz[:2]); zr = min(z for _, z in rz[-2:])
    ring = [(xl, 0.35), (xl, zl - 0.05)] + rz + [(xr, zr - 0.05), (xr, 0.35)]
    mid = [x for x in _ab_x(secs, 1.5) if abs(x) < 2.0]
    return [(round(x, 3), round(z, 3)) for x, z in ring], ((min(mid), max(mid), min(z for _, z in rz)) if len(mid) >= 2 else None)


def section_geom(secs, rail_off=0.78, add_rails=True, central=False):
    """Presjek u stacionažnom okviru (ofset + = desno u smjeru stacionaže, visina relativna na niveletu osovine)."""
    names = {n or "-" for n, _, _ in secs}
    bridge = "Ploca_mosta" in names or "Vijenac" in names; tunnel = "Sekundarna_obloga" in names or "AB_konstrukcija" in names
    kind = "tunel" if tunnel else ("most" if bridge else "otvorena")
    ref = [p[0] for n, _, pp in secs if n in ("Pave1", "Sloj1", "Sloj1_vrh") for p in pp]
    eL, eR = (min(ref), max(ref)) if ref else (-3.85, 3.85)
    e = max(2.5, min(abs(eL), eR, 3.85))
    pv = [[-e, e]]; gap = None
    if central and eL < -5.0 and eR > 5.0:                       # centralna osovina: dva kolovoza sa razdjelnim pojasom (na mostu betonska ograda u sredini)
        px = [abs(p[0]) for n, _, pp in secs if n in ("Pave1", "Sloj1", "Sloj1_vrh") for p in pp]
        if px and min(px) > 0.3: g = min(px)
        else:
            bo = [abs(p[0]) for n, _, pp in secs if n == "Betonska_ograda" for p in pp]
            g = min(bo) if bo else 0.5
        e = min(abs(eL), eR); pv = [[eL, -g], [g, eR]]; gap = (-g, g)
    top = _envelope(_segments(secs, ENV_LAYERS))
    G = dict(kind=kind, e=e, eL=eL, eR=eR, top=top, pv=pv, gap=gap, gr=int(("Humus_skarpa" in names) or ("Humus_dno" in names)), rails=[], box=[], ring=[])
    bk = [p[0] for n, _, pp in secs if n == "Bankina" for p in pp]
    G["shR"] = max(bk) if bk and max(bk) > 0 else e
    G["shL"] = min(bk) if bk and min(bk) < 0 else -e
    gt = [p[0] for n, _, pp in secs if n in ("Gutter", "Rigol") for p in pp]
    if gt:
        if min(gt) < 0: G["shL"] = min(G["shL"], min(gt))
        if max(gt) > 0: G["shR"] = max(G["shR"], max(gt))
    if kind == "most":
        for sd in (-1, 1):
            pts = [(p[0], p[1]) for n, _, pp in secs if n == "Vijenac" for p in pp if p[0] * sd > e + 0.05]
            if len(pts) >= 3:
                xs = [abs(x) for x, _ in pts]; bx0 = [ST["parapet"], sd * min(xs), sd * max(xs), max(z for _, z in pts)]
                zt_ = max(z for _, z in pts)                                  # vrh vijenca; na širokim mostovima s nagibom naniže može biti ispod kote osovine
                sg_ = [(a[0] * sd, a[1], b[0] * sd, b[1]) for n, _, pp in secs if n == "Vijenac" for a, b in zip(pp, pp[1:]) if a[0] * sd > e - 0.02 and b[0] * sd > e - 0.02 and max(a[1], b[1]) > zt_ - 1.1]
                env = _envelope(sg_, 0.03) if sg_ else []
                if len(env) >= 3: bx0.append([(round(x - env[0][0], 3), round(z, 3)) for x, z in env])      # stvarni profil ograde (od unutrašnjeg podnožja prema van)
                G["box"].append(bx0)
        if central and gap:                                          # betonska ograda u sredini mosta (jedna konstrukcija)
            bo = [(p[0], p[1]) for n, _, pp in secs if n == "Betonska_ograda" for p in pp]
            if len(bo) < 3:                                          # dvije konstrukcije: vijenci (BSO) uz razdjelni pojas
                for sd in (-1, 1):
                    pts = [(p[0], p[1]) for n, _, pp in secs if n == "Vijenac" for p in pp if 0 < p[0] * sd < gap[1] + 0.05]
                    if len(pts) < 3: continue
                    zt_ = max(z for _, z in pts)
                    sgv = [(a[0], a[1], b[0], b[1]) for n, _, pp in secs if n == "Vijenac" for a, b in zip(pp, pp[1:])
                           if 0 < a[0] * sd < gap[1] + 0.05 and 0 < b[0] * sd < gap[1] + 0.05 and max(a[1], b[1]) > zt_ - 1.1]
                    env = _envelope(sgv, 0.02) if sgv else []
                    xs = [x for x, _ in pts]
                    G["box"].append([ST["medblok"], min(xs), max(xs), zt_] + ([[(round(x, 3), round(z, 3)) for x, z in env]] if len(env) >= 3 else []))
            if len(bo) >= 3:
                sgm = [(x1, z1, x2, z2) for n, _, pp in secs if n == "Betonska_ograda" for (x1, z1, *_), (x2, z2, *_) in zip(pp, pp[1:])]
                envm = _envelope(sgm, 0.02)
                G["box"].append([ST["medblok"], min(x for x, _ in bo), max(x for x, _ in bo), max(z for _, z in bo)] + ([[(round(x, 3), round(z, 3)) for x, z in envm]] if len(envm) >= 3 else []))
    elif kind == "tunel":
        G["ring"] = [(round(x, 3), round(z, 3)) for x, z in _ring(secs)]
        if not G["ring"] and "AB_konstrukcija" in names:
            G["ring"], mw = _ring_cc(secs, max(abs(eL), eR))
            if mw: G["box"].append([ST["medblok"], mw[0], mw[1], mw[2]])
        for sd in (-1, 1):
            pts = [(p[0], p[1]) for n, _, pp in secs if n == "Ploca_staze" for p in pp if p[0] * sd > 0]
            if len(pts) >= 3:
                xs = [abs(x) for x, _ in pts]; G["box"].append([ST["walk"], sd * min(xs), sd * max(xs), max(z for _, z in pts)])
    elif add_rails:
        for sd in (-1, 1): G["rails"].append(sd * (e + rail_off))
    return G


def _zi(top, o):
    if not top: return 0.0
    xs = [p[0] for p in top]; zs = [p[1] for p in top]; return float(np.interp(o, xs, zs))


# stilovi (indeksi se koriste u JavaScript-u)
ST = dict(medblok=10, road=0, ground=1, curb=2, parapet=3, lining=4, walk=5, rail=6, median=7, terrain=8, deck=9)


# ----------------------------------------------------------------------------------------------- scena za HTML
def _dtm_interp(R):
    import matplotlib.tri as mtri
    t = R["tin"]
    if len(t) < 10: return None
    tri = mtri.Triangulation(t[:, 1], t[:, 0], R["faces"])        # x = istok, y = sjever
    return mtri.LinearTriInterpolator(tri, t[:, 2])


def _elem_at(al, s):
    st = al.sta0
    for e in al.elems:
        if s < st + e["length"] + 1e-6: return {"Line": 0, "Spiral": 1, "Curve": 2}[e["type"]]
        st += e["length"]
    return 0


def _interp_s(A, arr, sta, order=None):
    sA = A["s"]; o = np.argsort(sA, kind="stable") if order is None else order
    return float(np.interp(sta, sA[o], np.asarray(arr)[o]))


def _taper_jumps(keep, ratio=8.0):
    """Nagli skokovi širine asfalta u koridoru (npr. proširenje mosta modelirano u jednom presjeku) se u pregledniku crtaju kao prelaz
    1:ratio: presjeci unutar prelaza se izostavljaju, pa se kolovoz, vijenci i oznake glatko interpoliraju između krajeva prelaza."""
    if not ratio or len(keep) < 3: return keep
    def ext(ss):
        ref = [p[0] for n, _, pp in ss if n in ("Pave1", "Sloj1", "Sloj1_vrh") for p in pp]
        nm = {n for n, _, _ in ss}
        k = "tunel" if ("Sekundarna_obloga" in nm or "AB_konstrukcija" in nm) else ("most" if ("Ploca_mosta" in nm or "Vijenac" in nm) else "otvorena")
        return (min(ref), max(ref), k) if ref else None
    X = [ext(ss) for _, ss in keep]; S = [st for st, _ in keep]
    out = [0]                                                         # pojedinačni "zalutali" presjeci (npr. granica regije u Civil 3D) se izostavljaju
    for i in range(1, len(keep) - 1):
        a, b, c = X[out[-1]], X[i], X[i + 1]
        if a and b and c and b[2] == a[2] == c[2]:
            f = (S[i] - S[out[-1]]) / max(S[i + 1] - S[out[-1]], 1e-6)
            dv = max(abs(b[k] - (a[k] + (c[k] - a[k]) * f)) for k in (0, 1)); dn = max(abs(c[k] - a[k]) for k in (0, 1))
            if dv > 0.8 and dv > dn: continue
        out.append(i)
    out.append(len(keep) - 1)
    keep = [keep[i] for i in out]; X = [X[i] for i in out]; S = [S[i] for i in out]; drop = set()
    for i in range(len(keep) - 1):
        if X[i] is None or X[i + 1] is None or S[i + 1] - S[i] > 6.0: continue
        d = max(abs(X[i + 1][0] - X[i][0]), abs(X[i + 1][1] - X[i][1]))
        if d < 0.8 or d < 1.0 * max(S[i + 1] - S[i], 0.1): continue          # samo skok (strmije od 1:1), ne postepeno proširenje (npr. plato naplate)
        L = min(60.0, max(15.0, ratio * d)); a, b = S[i] - L / 2, S[i + 1] + L / 2
        ia = max(j for j in range(i + 1) if S[j] <= a) if S[0] <= a else 0
        ib = min(j for j in range(i + 1, len(S)) if S[j] >= b) if S[-1] >= b else len(S) - 1
        if X[ia] is None or X[ib] is None or X[ia][2] != X[ib][2] or any(X[j] is not None and X[j][2] != X[ia][2] for j in range(ia, ib + 1)): continue
        drop.update(range(ia + 1, ib))
    return [k for j, k in enumerate(keep) if j not in drop]


def _blend_geom(Ga, Gb, f):
    """Presjek između dva presjeka iste vrste (prelaz širine): ivice, profil gornje površine i ograde linearno po f (0 → Ga, 1 → Gb)."""
    L = lambda a, b: a + (b - a) * f
    G = dict(Ga if f < 0.5 else Gb)
    for k in ("e", "eL", "eR", "shL", "shR"): G[k] = L(Ga[k], Gb[k])
    if len(Ga["pv"]) == len(Gb["pv"]): G["pv"] = [[L(a[0], b[0]), L(a[1], b[1])] for a, b in zip(Ga["pv"], Gb["pv"])]
    if Ga.get("gap") and Gb.get("gap"): G["gap"] = (L(Ga["gap"][0], Gb["gap"][0]), L(Ga["gap"][1], Gb["gap"][1]))
    def side(top, sd):
        pts = sorted([(abs(x), z) for x, z in top if x * sd >= 0]); return pts if len(pts) >= 2 and pts[-1][0] > 0.1 else None
    tp = []
    for sd in (-1, 1):
        a, b = side(Ga["top"], sd), side(Gb["top"], sd)
        if not a or not b: tp += [p for p in (Ga["top"] if f < 0.5 else Gb["top"]) if p[0] * sd >= 0]; continue
        ea_ = Ga["eR"] if sd > 0 else abs(Ga["eL"]); eb_ = Gb["eR"] if sd > 0 else abs(Gb["eL"])
        c = max(0.0, min(ea_, eb_) - 0.5); ma, mb = a[-1][0], b[-1][0]
        if ma <= c + 0.05 or mb <= c + 0.05: c = 0.0
        Tf = lambda x, m: x if x <= c else c + (x - c) / (m - c)               # dio do zajedničke ivice ostaje na mjestu, razvlači se samo dio koji se širi
        ua = [Tf(x, ma) for x, _ in a]; ub = [Tf(x, mb) for x, _ in b]; U = sorted(set([round(u, 4) for u in ua + ub]))
        za = np.interp(U, ua, [z for _, z in a]); zb = np.interp(U, ub, [z for _, z in b]); M = L(ma, mb)
        tp += [(sd * (u if u <= c else c + (u - c) * (M - c)), float(L(p, q))) for u, p, q in zip(U, za, zb)]
    G["top"] = sorted(set(tp))
    if len(Ga["box"]) == len(Gb["box"]) and all(x[0] == y[0] for x, y in zip(Ga["box"], Gb["box"])):
        bx = []
        for x, y in zip(Ga["box"], Gb["box"]):
            r = [x[0], L(x[1], y[1]), L(x[2], y[2]), L(x[3], y[3])]
            pa, pb = (x[4] if len(x) > 4 else None), (y[4] if len(y) > 4 else None)
            if pa and pb and len(pa) == len(pb): r.append([(L(p[0], q[0]), L(p[1], q[1])) for p, q in zip(pa, pb)])
            elif pa or pb: r.append(pa if (f < 0.5 and pa) or not pb else pb)
            bx.append(r)
        G["box"] = bx
    return G


def _round_edges(o_, sig=10.0):
    """Zaobljenje ivica asfalta u prikazu: početak/kraj klina dodatne trake (ulivna/izlivna traka), proširenja – Gausovo izravnanje
    ivica po dužini (sigma = sig m) unutar dionica s istim brojem kolovoza; konstantne ivice ostaju iste, prelomi se zaobljavaju."""
    if not sig or sig <= 0: return
    q = np.array(o_["q"], float); n = len(q)
    if n < 5: return
    key = [len(z["pv"]) for z in o_["e"]]; jn = o_["jn"]; i0 = 0
    while i0 < n:
        i1 = i0
        while i1 + 1 < n and key[i1 + 1] == key[i0] and not jn[i1]: i1 += 1
        if i1 - i0 >= 4:
            qq = q[i0:i1 + 1]; g = np.arange(qq[0], qq[-1] + 0.5, 1.0); w = np.arange(-3 * sig, 3 * sig + 1); kk = np.exp(-0.5 * (w / sig) ** 2); kk /= kk.sum()
            for j in range(key[i0]):
                for t in (0, 1):
                    v = np.array([o_["e"][i]["pv"][j][t] for i in range(i0, i1 + 1)]); vg = np.interp(g, qq, v)
                    vp = np.pad(vg, (len(w) // 2, len(w) // 2), mode="edge"); vs = np.convolve(vp, kk, mode="valid")
                    vn = np.interp(qq, g, vs)
                    for m, i in enumerate(range(i0, i1 + 1)):
                        if abs(vn[m] - v[m]) < 1.5: o_["e"][i]["pv"][j][t] = round(float(vn[m]), 3)
            for fk, ix in (("orng", 0), ("orng", 1), ("med", 0), ("med", 2)):          # ivice drugog kolovoza i razdjelnog pojasa (prelaz otvorena trasa – most)
                j0 = i0
                while j0 <= i1:
                    if not o_["e"][j0].get(fk): j0 += 1; continue
                    j1 = j0
                    while j1 + 1 <= i1 and o_["e"][j1 + 1].get(fk): j1 += 1
                    if j1 - j0 >= 4:
                        qq = q[j0:j1 + 1]; v = np.array([float(o_["e"][i][fk][ix]) for i in range(j0, j1 + 1)])
                        g = np.arange(qq[0], qq[-1] + 0.5, 1.0); vg = np.interp(g, qq, v)
                        vs = np.convolve(np.pad(vg, (len(w) // 2, len(w) // 2), mode="edge"), kk, mode="valid"); vn = np.interp(qq, g, vs)
                        for m, i in enumerate(range(j0, j1 + 1)):
                            if abs(vn[m] - v[m]) < 1.5: o_["e"][i][fk][ix] = round(float(vn[m]), 3)
                    j0 = j1 + 1
        i0 = i1 + 1


def build_scene(R, s_from, s_to, out, par, cfg, log=print):
    """Scena vožnje. SVE što se tiče preglednosti (oko, ofset trake, prepreke, zrake, D, Lz, v, g) uzima se direktno iz UNA proračuna (out['vp'] / out['ocek']);
    iz koridora dolaze samo oblik presjeka, teren, most i tunel. 'F' = osovina D* u smjeru stacionaže, 'B' = druga osovina suprotno stacionaži."""
    dtm = _dtm_interp(R); A_ = R["aligns"]; names = [n for n in A_ if n in R["sect"]]
    cens = [n for n in names if "CENTR" in n.upper()]; cen = cens[0] if cens else None; dl = [n for n in names if n not in cens] or names
    nF = next((n for n in dl if n.upper().startswith("D")), dl[0]); nB = next((n for n in dl if n != nF), None)
    plan = [("F", nF, nB, +1)] + ([("B", nB, nF, -1)] if nB else [])
    secs_by = {}
    for nm in names:
        keep = []; last = -1e9
        for sta, ss in R["sect"][nm]:
            if s_from - 1 <= sta <= s_to + 1 and sta - last >= max(1.2, (s_to - s_from) / 2500): keep.append((sta, ss)); last = sta
        keep = _taper_jumps(keep, (cfg.get("koridor") or {}).get("prelaz_nagib", 8.0) if isinstance(cfg.get("koridor"), dict) else 8.0)
        GG = [section_geom(ss, 0.78, False, "CENTR" in nm.upper()) for _, ss in keep]; SS = [r[0] for r in keep]
        st2, G2 = [], []                                              # dugi razmaci (prelazi širine): međupresjeci na osovini, širina se interpolira (ivice prate krivinu, bez tetiva)
        for j in range(len(SS)):
            if j and SS[j] - SS[j - 1] > 4.0 and GG[j]["kind"] == GG[j - 1]["kind"]:
                m_ = int(math.ceil((SS[j] - SS[j - 1]) / 2.0))
                for t_ in range(1, m_):
                    f_ = t_ / m_; st2.append(SS[j - 1] + f_ * (SS[j] - SS[j - 1])); G2.append(_blend_geom(GG[j - 1], GG[j], f_))
            st2.append(SS[j]); G2.append(GG[j])
        sta = np.array(st2); N, E = A_[nm].pos(sta); nu = A_[nm].heading(sta)
        secs_by[nm] = dict(sta=sta, N=N, E=E, nu=nu, z0=A_[nm].z(sta), G=G2, k=A_[nm].curvature(sta))
    trees = {nm: _NN(np.c_[v["E"], v["N"]]) for nm, v in secs_by.items()}
    bz_ = _bez_razdjelnog(cfg.get("koridor") or {})
    h_oka = float(par["h_oka"]); scene = dict(routes={}, h=h_oka, range=[s_from, s_to], projekat=cfg.get("projekat", ""), h_pr=float(par["h_prepreke"]), h_auto=bool(par.get("h_auto")))
    ug_c = 0.0
    for sec_ in cfg.get("sekcije", []):
        sp_ = sec_.get("centralna")
        if isinstance(sp_, dict):
            try: ug_c = float(sp_.get("razdjelni_pola") or sec_.get("razdjelni_pola") or 0)
            except (TypeError, ValueError): pass
    sw = float(secs_by[cen]["sta"][0]) if (cen and len(secs_by[cen]["sta"])) else None            # st. na kojoj se razdvojene osovine nastavljaju centralnom
    for tag, nm, other, sg in plan:
        S = secs_by[nm]; n = len(S["sta"])
        gp = float(cfg.get("koridor", {}).get("prekid", 0.4)) if isinstance(cfg.get("koridor"), dict) else 0.4    # spoj osovina se u pregledniku premošćuje (bez rupe)
        segs = sorted([(float(secs_by[a_]["sta"][0]), a_) for a_ in ([nm] + [c_ for c_ in cens if c_ != nm]) if len(secs_by[a_]["sta"])])
        order = []                                                    # osovine poredane po stacionaži (centralna – razdvojene – centralna …), prekid gp oko spojeva
        for j, (st0, a_) in enumerate(segs):
            lo = st0 + gp if j > 0 else -1e18; hi = segs[j + 1][0] - gp if j + 1 < len(segs) else 1e18
            order += [(a_, int(i)) for i in range(len(secs_by[a_]["sta"])) if lo < secs_by[a_]["sta"][i] < hi]
        if sg < 0: order = order[::-1]
        prep = {}
        for sd in ("D", "L"):
            Rr = out["vp"].get(f"{tag}_{sd}")
            if Rr is None: continue
            A = Rr["A"]; rows = Rr["avail"]["rows"]            # zahtijevana preglednost = Pzp iz Vp i nagiba (L_vp), ne fiksna vrijednost
            prep[sd] = dict(A=A, rows=rows, rs=np.array([r["s"] for r in rows]), o=np.argsort(A["s"], kind="stable"))
        if not prep: raise ValueError(_T("Koridor: nema proračuna preglednosti za ovu osovinu (uključite preglednost)."))
        PD = prep.get("D") or prep["L"]
        q = 0.0; prev = None
        from .i18n import get_lang, set_lang
        _lg = get_lang(); _nm_ = " + ".join(a_ for _, a_ in segs); _nz = {}
        for _l in ("sr", "en"):
            set_lang(_l); _nz[_l] = _TF("{0} – {1}", _nm_, _T("smjer stacionaže") if sg > 0 else _T("suprotno stacionaži"))
        set_lang(_lg)
        o_ = dict(naziv=_nz["en" if _lg == "en" else "sr"], naziv_en=_nz["en"], naziv_bs=_nz["sr"], q=[], s=[], x=[], y=[], z=[], tx=[], ty=[], k=[], el=[], v=[], g=[], D=[], Lz=[], ok=[],
                  kind=[], jn=[], pt=[], hl=[], vr=[], gr=[], F=[], e=[], box=[], ring=[], ln=[], latD=[], latL=[], zeD=[], zeL=[], ob=[], ray=[], lim=[], hp=[])
        z0cs = []; prev_nm = None
        for nm_s, ii in order:
            if prev_nm is not None and nm_s != prev_nm and o_["jn"]: o_["jn"][-1] = 1             # spoj dvije osovine: ne crta se kolovoz preko prekida
            prev_nm = nm_s
            S = secs_by[nm_s]; nm_c = nm_s; oth_a = None if nm_s in cens else other
            sta = float(S["sta"][ii]); x, y = float(S["E"][ii]), float(S["N"][ii])
            if prev is not None: q += math.hypot(x - prev[0], y - prev[1])
            prev = (x, y); nu = float(S["nu"][ii]); G = S["G"][ii]; z0c = float(S["z0"][ii]); z0cs.append(z0c)
            shift = _interp_s(PD["A"], PD["A"]["z"], sta, PD["o"]) - z0c            # UNA niveleta vs Civil niveleta (razlika se prikazuje, slika prati UNA)
            z0 = z0c + shift
            nxs, nys = math.cos(nu), -math.sin(nu); nxd, nyd = sg * nxs, sg * nys    # desna normala (stacionaža / smjer vožnje), (E,N)
            kd = sg * float(S["k"][ii]); lane = -1 if kd < -1 / 9000 else 1
            sdsel = "L" if (lane < 0 and "L" in prep) else ("D" if "D" in prep else "L")
            lat = {}; ze = {}
            for sd, pp in prep.items():
                Ax = _interp_s(pp["A"], pp["A"]["x"], sta, pp["o"]); Ay = _interp_s(pp["A"], pp["A"]["y"], sta, pp["o"])
                lat[sd] = (Ax - x) * nxd + (Ay - y) * nyd; ze[sd] = _interp_s(pp["A"], pp["A"]["z"], sta, pp["o"])
            for sd in ("D", "L"): lat.setdefault(sd, lat[sdsel]); ze.setdefault(sd, ze[sdsel])
            if abs(lat[sdsel]) > 25: raise ValueError(_TF("Koridor: osovina '{0}' na st. {1:.1f} je {2:.0f} m od osovine u UNA projektu – koordinate ili stacionaže se ne poklapaju.", nm, sta, abs(lat[sdsel])))
            # --- profil u stacionažnom okviru
            top = list(G["top"]); oth_top = None; oth_e = None
            oth_rng = None; oth_box = None
            if oth_a and G["kind"] in ("otvorena", "most"):
                d, j = trees[oth_a].query([x, y])
                if d < 60:
                    Go = secs_by[oth_a]["G"][int(j)]
                    if Go["kind"] == G["kind"]:                              # drugi kolovoz (otvorena trasa ili most) – i na mostovima, da se ne vidi samo pola puta
                        t = (secs_by[oth_a]["E"][j] - x) * nxs + (secs_by[oth_a]["N"][j] - y) * nys
                        dz = float(secs_by[oth_a]["z0"][j]) - z0
                        oth_top = [(o + t, zz + dz) for o, zz in Go["top"]]; oth_e = (Go["e"], t); oth_rng = sorted((sg * (Go["eL"] + t), sg * (Go["eR"] + t)))
                        if G["kind"] == "most":                              # vijenac drugog mosta uz razdjelni pojas (dvije odvojene konstrukcije)
                            pb = [b_ for b_ in Go["box"] if b_[0] == ST["parapet"]]
                            if pb:
                                b_ = min(pb, key=lambda r_: min(abs(r_[1] + t), abs(r_[2] + t)))
                                sd_ = 1 if b_[1] > 0 else -1; m_ = min(abs(b_[1]), abs(b_[2]))
                                prof = [(round(sd_ * (m_ + rx) + t, 3), round(rz + dz, 3)) for rx, rz in b_[4]] if len(b_) > 4 and b_[4] else []
                                oth_box = [ST["medblok"], b_[1] + t, b_[2] + t, b_[3] + dz] + ([prof] if len(prof) >= 3 else [])
            drv = lambda tp: sorted([(sg * o, zz) for o, zz in tp])
            P1 = drv(top); P2 = drv(oth_top) if oth_top else None; pts = list(P1); med = None
            if P2:
                if P2[-1][0] < P1[0][0] + 0.2:
                    gap = P1[0][0] - P2[-1][0]
                    if 0.02 < gap < 45: med = (P2[-1][0], P2[-1][1], P1[0][0], P1[0][1])
                    pts = P2 + P1
                else: P2 = None; oth_e = None
            terr_R = []; terr_L = []
            if G["kind"] == "otvorena" and dtm is not None:
                for side, (o_end, z_end), lst in ((1, pts[-1], terr_R), (-1, pts[0], terr_L)):
                    for dd in (3, 6, 10, 15, 21, 28, 36, 46, 58, 72, 90, 110, 135, 165, 200, 250, 310):
                        oo = o_end + side * dd; zt = dtm(x + nxd * oo, y + nyd * oo)
                        if np.ma.is_masked(zt) or zt is None: break
                        lst.append((oo, float(zt) - z0))
            full = list(reversed(terr_L)) + pts + terr_R
            pt = None                                                           # portal tunela: visina terena iznad ulaza (poprečno), za čeoni zid
            hl = None
            if G["kind"] == "tunel" and dtm is not None:                        # brdo iznad tunela iz DTM-a (ne ispod krune svoda)
                rg = G.get("ring") or []
                def _crown(oo):
                    zs = [zz for xx, zz in rg]; xs = [sg * xx for xx, zz in rg]
                    if not xs or oo < min(xs) or oo > max(xs): return None
                    return float(np.interp(oo, *zip(*sorted(zip(xs, zs)))))
                hl = []
                for oo in (-300, -220, -160, -115, -80, -55, -38, -26, -17, -11, -6, 0, 6, 11, 17, 26, 38, 55, 80, 115, 160, 220, 300):
                    zt = dtm(x + nxd * oo, y + nyd * oo)
                    zt = None if (zt is None or np.ma.is_masked(zt) or not np.isfinite(float(zt))) else float(zt) - z0
                    cr = _crown(oo)
                    if zt is not None and cr is not None: zt = max(zt, cr + 1.6)
                    hl.append([oo, zt])
                vv = [r_[1] for r_ in hl if r_[1] is not None]
                if len(vv) < 5: hl = None
                else:
                    for j_ in range(len(hl)):                                    # izvan DTM-a: najbliža poznata visina
                        if hl[j_][1] is None:
                            k_ = min((r_ for r_ in range(len(hl)) if hl[r_][1] is not None), key=lambda r_: abs(r_ - j_)); hl[j_][1] = hl[k_][1]
                    hl = [[o_a, round(z_a, 2)] for o_a, z_a in hl]
            if G["kind"] == "tunel" and dtm is not None:
                ik = [S["G"][j]["kind"] if 0 <= j < len(S["G"]) else "tunel" for j in (ii - 1, ii + 1)]
                if ik[0] != "tunel" or ik[1] != "tunel":
                    pt = []; offs = [-110, -80, -58, -42, -30, -22, -16, -12, -9, -7, -5.5, -4.5, -3.5, -2.5, -1.5, -.5]
                    for oo in offs + [-v for v in reversed(offs)]:
                        zt = dtm(x + nxd * oo, y + nyd * oo)
                        if np.ma.is_masked(zt) or zt is None: pt = None; break
                        pt.append([oo, round(float(zt) - z0, 2)])
            if G.get("gap"):
                pvd = sorted([sorted((sg * a_, sg * b_)) for a_, b_ in G["pv"]]); med = (pvd[0][1], 0.0, pvd[1][0], 0.0)
            else: pvd = [sorted((sg * G["eL"], sg * G["eR"]))]                  # stvarna širina asfalta (dodatne trake, proširenja)
            zones = dict(ug=ug_c if (G.get("gap") and ug_c) else 0, pv=[[round(a_, 3), round(b_, 3)] for a_, b_ in pvd], e=round(G["e"], 3), shL=round(sg * (G["shL"] if sg > 0 else G["shR"]), 3), shR=round(sg * (G["shR"] if sg > 0 else G["shL"]), 3),
                         oe=round(oth_e[0], 3) if (oth_top and oth_e) else 0, ot=round(sg * oth_e[1], 3) if (oth_top and oth_e) else 0, med=[round(v, 3) for v in med] if med else None)
            if G.get("gap") and any(a_ - 1e-6 <= sta <= b_ + 1e-6 for a_, b_ in bz_):          # bez razdjelnog pojasa (plato naplate): jedan kolovoz
                zones["pv"] = [[zones["pv"][0][0], zones["pv"][-1][1]]]; zones["med"] = None; zones["ug"] = 0
            if oth_top and oth_e and oth_rng: zones["orng"] = [round(oth_rng[0], 3), round(oth_rng[1], 3)]
            if oth_top and G["kind"] == "most" and med and not G.get("gap"): zones["mg"] = 1          # između dvije rasponske konstrukcije nema površine
            # --- prepreke iz UNA proračuna (bočni ofset u okviru vožnje)
            ob = []
            for kx, ky in (("obrx", "obry"), ("oblx", "obly")):
                ox = _interp_s(PD["A"], PD["A"][kx], sta, PD["o"]) if np.isfinite(PD["A"][kx]).any() else float("nan")
                oy = _interp_s(PD["A"], PD["A"][ky], sta, PD["o"]) if np.isfinite(PD["A"][ky]).any() else float("nan")
                # np.interp s NaN daje NaN; provjeri najbliži čvor
                j = int(np.argmin(np.abs(PD["A"]["s"] - sta)))
                if not np.isfinite(PD["A"][kx][j]): ob.append(None)
                else: ob.append(round((PD["A"][kx][j] - x) * nxd + (PD["A"][ky][j] - y) * nyd, 3))
            # --- zraka iz UNA (red najbliži stacionaži; čvorovi lanca)
            pp = prep[sdsel]; A = pp["A"]; sxs = A["xa"] - A["x"]; sys_ = A["ya"] - A["y"]; nA = len(A["q"])
            order_r = np.argsort(pp["rs"], kind="stable"); rsS = pp["rs"][order_r]
            jj = int(np.clip(np.searchsorted(rsS, sta), 1, len(rsS) - 1)) if len(rsS) > 1 else 0
            cand = [order_r[jj - 1], order_r[jj]] if len(rsS) > 1 else [order_r[0]]
            def _ray(r):
                a = int(r["i"]); hpr = pg_hpr(A, par, a); Lz_ = float(r["Lz"]); bD = int(min(r.get("b", a), nA - 1)); bL = int(min(nA - 1, np.searchsorted(A["q"], A["q"][a] + Lz_)))
                return a, hpr, [float(A["x"][a]), float(A["y"][a]), float(A["z"][a] + h_oka), float(A["xa"][bD] - sxs[bD]), float(A["ya"][bD] - sys_[bD]), float(A["z"][bD] + hpr),
                                float(A["xa"][bL] - sxs[bL]), float(A["ya"][bL] - sys_[bL]), float(A["z"][bL] + hpr)], float(r["D"]), Lz_
            rr = [pp["rows"][c] for c in cand]; Rs = [_ray(r) for r in rr]
            if len(rr) == 2 and rr[1]["s"] != rr[0]["s"]: f_ = float(np.clip((sta - rr[0]["s"]) / (rr[1]["s"] - rr[0]["s"]), 0, 1))
            else: f_ = 0.0
            lerp = lambda u, v: u + (v - u) * f_
            ray = [round(lerp(u, v), 2) for u, v in zip(Rs[0][2], Rs[-1][2])] + [None]
            D = lerp(Rs[0][3], Rs[-1][3]); Lz = lerp(Rs[0][4], Rs[-1][4]); hpr = Rs[0][1]
            r = rr[0] if f_ < 0.5 else rr[-1]; a = Rs[0][0] if f_ < 0.5 else Rs[-1][0]
            kc = r.get("kc")
            if kc is not None:
                kc = int(kc); cand2 = []
                for kx, ky in (("obrx", "obry"), ("oblx", "obly")):
                    if np.isfinite(A[kx][kc]): cand2.append((math.hypot(A[kx][kc] - A["x"][kc], A[ky][kc] - A["y"][kc]), float(A[kx][kc]), float(A[ky][kc])))
                if cand2: c0 = min(cand2); ray[9] = [round(c0[1], 2), round(c0[2], 2), round(float(A["z"][kc] + hpr), 3)]
            okc = 0 if (r.get("okH", True) and r.get("okV", True)) else (1 if not r.get("okH", True) else 2)
            v_ = float(_interp_s(A, A["v"], sta, pp["o"])); g_ = float(_interp_s(A, A["g"], sta, pp["o"]))
            o_["q"].append(round(q, 2)); o_["s"].append(round(sta, 2)); o_["x"].append(round(x, 3)); o_["y"].append(round(y, 3)); o_["z"].append(round(z0, 3))
            o_["tx"].append(round(sg * math.sin(nu), 5)); o_["ty"].append(round(sg * math.cos(nu), 5)); o_["k"].append(round(kd, 6))
            o_["el"].append(_elem_at(A_[nm_c], sta)); o_["kind"].append(G["kind"]); o_["jn"].append(0); o_["pt"].append(pt); o_["hl"].append(hl); o_["vr"].append(round(_interp_s(PD["A"], PD["A"]["vr"], sta, PD["o"]), 1) if "vr" in PD["A"] else None); o_["gr"].append(G["gr"]); o_["F"].append([[round(a_, 3), round(b_, 3)] for a_, b_ in full]); o_["e"].append(zones)
            bx = []
            for st_, a_, b_, h_, *pf in (G["box"] + ([oth_box] if (oth_box and P2) else [])):
                lo, hi = sorted((sg * a_, sg * b_))
                if st_ == ST["medblok"] and pf: pf = [sorted([(round(sg * x_, 3), z_) for x_, z_ in pf[0]])]      # apsolutni profil u okviru vožnje
                bx.append([st_, round(lo, 3), round(hi, 3), round(h_, 3)] + (list(pf) if pf else []))
            o_["box"].append(bx); o_["ring"].append([[round(sg * a_, 3), round(b_, 3)] for a_, b_ in G["ring"]])
            o_["ln"].append(-1 if sdsel == "L" else 1); o_["latD"].append(round(lat["D"], 3)); o_["latL"].append(round(lat["L"], 3)); o_["zeD"].append(round(ze["D"], 3)); o_["zeL"].append(round(ze["L"], 3))
            o_["ob"].append(ob); o_["ray"].append(ray); o_["lim"].append(str(r.get("lim", ""))); o_["hp"].append(round(hpr, 2))
            o_["v"].append(round(v_, 1)); o_["g"].append(round(g_, 2)); o_["D"].append(round(D, 1)); o_["Lz"].append(round(Lz, 1)); o_["ok"].append(okc)
        zs = np.array(o_["z"]) - np.array(z0cs)
        if len(zs) and abs(zs).max() > 0.01: log(_TF("Koridor: niveleta u UNA proračunu se razlikuje od Civil 3D niveleta za {0:.3f} m (osovina {1}); slika prati UNA.", float(np.median(zs)), nm))
        for kk in (0, 1):                                                    # ograda se crta kao glatka linija (bez "talasanja" od čvorova lanca u krivini)
            v = [(r_[kk] if r_ and len(r_) > kk else None) for r_ in o_["ob"]]; n_ = len(v); i0_ = 0
            while i0_ < n_:
                if v[i0_] is None: i0_ += 1; continue
                i1_ = i0_
                while i1_ + 1 < n_ and v[i1_ + 1] is not None and abs(v[i1_ + 1] - v[i1_]) < 0.35 and not o_["jn"][i1_]: i1_ += 1
                seg = np.array(v[i0_:i1_ + 1], float)
                if len(seg) > 5:
                    w_ = 4; md = np.array([np.median(seg[max(0, j - w_):j + w_ + 1]) for j in range(len(seg))])
                    w2 = 12; sm = np.array([md[max(0, j - w2):j + w2 + 1].mean() for j in range(len(seg))])
                    for j, val in enumerate(sm): o_["ob"][i0_ + j][kk] = round(float(val), 3)
                i0_ = i1_ + 1
        _round_edges(o_, float((cfg.get("koridor") or {}).get("zaobljenje", 10.0)) if isinstance(cfg.get("koridor"), dict) else 10.0)
        scene["routes"][tag] = o_
    log(_TF("Koridor: scena izrađena ({0} presjeka po smjeru).", len(order)))
    return scene


def pg_hpr(A, par, a):
    from . import preglednost as pg
    return pg.hpr_at(A, par, a)


def _naplata(scene, np_):
    """Naplatno mjesto u vožnji (shematski): otoci s kabinama i nadstrešnica preko cijele širine kolovoza na st. 'st'.
    Ako trasa završava kod naplate, kolovoz se produži za 'produzi' m (ravno, u pravcu tangente), a vožnja staje na kraju koridora."""
    if not isinstance(np_, dict) or np_.get("st") in (None, ""): return
    st = float(np_["st"]); ext = float(np_.get("produzi", 40.0)); L = float(np_.get("duzina", 24.0))
    for tag, o_ in scene["routes"].items():
        S = o_["s"]
        if not S: continue
        j = int(np.argmin([abs(v - st) for v in S]))
        if abs(S[j] - st) > 30: continue
        o_["toll"] = dict(s=round(st, 2), L=L, kabine=int(np_.get("kabine", 0) or 0))
        n = len(S)
        if j >= n - 1 - 0 or (n >= 2 and abs(S[-1] - st) < 30 and abs(S[-1] - st) <= abs(S[0] - st)):     # trasa završava kod naplate: produžetak iza kabina
            if ext <= 0: continue
            o_["qmax"] = round(min(o_["q"][-1], o_["q"][j] + abs(st - S[j]) * (1 if (S[-1] - S[j]) * (st - S[j]) >= 0 else -1) + 2.0), 2)   # vožnja staje kod kabine
            tx, ty = o_["tx"][-1], o_["ty"][-1]; sgn = 1.0 if (n < 2 or S[-1] >= S[-2]) else -1.0
            keys = [k for k, v in o_.items() if isinstance(v, list) and len(v) == n]
            step = 2.0; m = int(ext / step)
            for i in range(1, m + 1):
                d = i * step
                for k in keys: o_[k].append(o_[k][n - 1])
                o_["x"][-1] = round(o_["x"][n - 1] + tx * d, 3); o_["y"][-1] = round(o_["y"][n - 1] + ty * d, 3)
                o_["q"][-1] = round(o_["q"][n - 1] + d, 2); o_["s"][-1] = round(S[n - 1] + sgn * d, 2); o_["jn"][-1] = 0; o_["pt"][-1] = None


def write_html(path, R_or_path, P, par, out, cfg, log=print):
    import json
    kc = cfg.get("koridor") or {}
    s_from, s_to = kor_range(cfg)
    if R_or_path is None:                                   # bez LandXML-a: scena iz UNA proračuna i ručno unesenih dionica
        from .corridor_rucno import build_scene_manual
        scene = build_scene_manual(P, par, out, cfg, log=log)
    else:
        R = R_or_path if isinstance(R_or_path, dict) else load_landxml(R_or_path, s_from, s_to, log=log, nazivi=kc.get("nazivi"))
        scene = build_scene(R, s_from, s_to, out, par, cfg, log=log)
    _naplata(scene, kc.get("naplata"))
    from .i18n import get_lang
    scene["lang"] = get_lang(); scene["Vr"] = float(P.Vr)
    tpl = open(os.path.join(os.path.dirname(__file__), "data", "koridor.html"), encoding="utf-8").read()
    js = json.dumps(scene, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    from .branding import logo_alpha_uri
    open(path, "w", encoding="utf-8").write(tpl.replace("/*__DATA__*/null", js).replace("/*__LOGOA__*/", logo_alpha_uri()))
    log(_TF("Vožnja kroz koridor (HTML): {0}", path))
    return path


# ----------------------------------------------------------------------------------------------- usklađivanje proračuna s koridorom
def kinds_by_axis(R, s_from, s_to):
    """Dionice (od, do, vrsta) po osovini iz poprečnih presjeka koridora."""
    res = {}
    for nm, lst in R["sect"].items():
        runs = []; cur = None
        for sta, ss in lst:
            if sta < s_from - 1 or sta > s_to + 1: continue
            names = {n for n, _, _ in ss}
            k = "tunel" if ("Sekundarna_obloga" in names or "AB_konstrukcija" in names) else ("most" if ("Ploca_mosta" in names or "Vijenac" in names) else "otvorena")
            if cur and cur[2] == k: cur[1] = sta
            else:
                cur = [sta, sta, k]; runs.append(cur)
        res[nm] = runs
    return res


def tunnel_wall_offset(R, s_from, s_to, e, z0=1.0):
    """Ofset unutrašnje ivice obloge tunela (kalota) od ivice kolovoza, na visini zrake (≈1 m iznad kolovoza) – medijana po presjecima i stranama. None ako nema tunela."""
    vals = []
    for nm, lst in R["sect"].items():
        for sta, ss in lst[::4]:
            if not (s_from <= sta <= s_to): continue
            if not any(n == "Sekundarna_obloga" for n, _, _ in ss): continue
            for sd in (-1, 1):
                xs = []
                for n, _, pp in ss:
                    if n != "Sekundarna_obloga": continue
                    for p1, p2 in zip(pp, pp[1:]):
                        if (p1[1] - z0) * (p2[1] - z0) <= 0 and p1[1] != p2[1]:
                            x = p1[0] + (p2[0] - p1[0]) * (z0 - p1[1]) / (p2[1] - p1[1])
                            if x * sd > 0: xs.append(abs(x))
                if xs: vals.append(min(xs) - e)
    if not vals: return None
    vals.sort(); return round(max(0.0, vals[len(vals) // 2]), 2)


def _face_x(ss, kind, sd, e, z_ray=1.0):
    """Apsolutni ofset (od osovine) prepreke na strani sd (+1 desno, -1 lijevo u smjeru stacionaže) iz presjeka koridora.
    Most: unutrašnja strana parapeta (vijenac) na visini zrake (ili najviše što parapet seže); tunel: krajnja (vanjska) ivica revizione staze. None ako nema."""
    if kind == "most":
        # vijenac cijelom širinom izvan ivice kolovoza na toj strani; visine su relativne na osovinu, pa se na širokim mostovima
        # (proširenja, ulivne/izlivne trake) s poprečnim nagibom naniže vrh vijenca može naći ispod kote osovine
        vij = [pp for n, _, pp in ss if n == "Vijenac" and pp and min(p[0] * sd for p in pp) > e + 0.02]
        pts = [(p[0], p[1]) for pp in vij for p in pp]
        if len(pts) < 3: return None
        zt = max(z for _, z in pts); zr = min(z_ray, zt - 0.03)
        xs = []
        for pp in vij:
            for p1, p2 in zip(pp, pp[1:]):
                if p1[0] * sd > e and p2[0] * sd > e and (p1[1] - zr) * (p2[1] - zr) <= 0 and p1[1] != p2[1]:
                    xs.append(abs(p1[0] + (p2[0] - p1[0]) * (zr - p1[1]) / (p2[1] - p1[1])))
        if not xs: xs = [abs(x) for x, _ in pts]
        return min(xs)
    if kind == "tunel":
        xs = [abs(p[0]) for n, _, pp in ss if n == "Ploca_staze" for p in pp if p[0] * sd > 0]
        if xs: return max(xs)
        xw = _ab_x(ss, z_ray)                                                   # cut & cover: unutrašnja strana zida AB konstrukcije
        xw = [abs(x) for x in xw if x * sd > e]
        return min(xw) if xw else None
    return None


def _median_face(ss, z_ray=1.0):
    """Poluširina betonske ograde u razdjelnom pojasu (mostovi) na visini zrake – prosjek lijeve i desne strane; None ako nema."""
    segs = [(a, b) for n, _, pp in ss if n == "Betonska_ograda" for a, b in zip(pp, pp[1:])]
    if not segs: return None
    zt = max(max(a[1], b[1]) for a, b in segs); zr = min(z_ray, zt - 0.03); xs = []
    for a, b in segs:
        if (a[1] - zr) * (b[1] - zr) <= 0 and a[1] != b[1]: xs.append(a[0] + (b[0] - a[0]) * (zr - a[1]) / (b[1] - a[1]))
    pos = [x for x in xs if x >= 0]; neg = [-x for x in xs if x < 0]
    if not pos or not neg: return None
    return (max(pos) + max(neg)) / 2


def median_entries(R, s_from, s_to, g_of, off, step=5.0, log=print):
    """Ograda u razdjelnom pojasu centralne osovine: na otvorenoj trasi na 'off' od unutrašnje ivice kolovoza, na mostu iz geometrije betonske ograde."""
    out = []; vals = []
    for nm, lst in R["sect"].items():
        if "CENTR" not in nm.upper(): continue
        g = g_of.get(nm, 1.5); cur = None; last = -1e9; cur2 = {}
        for sta, ss in lst:
            if not (s_from - 1 <= sta <= s_to + 1) or sta - last < step: continue
            last = sta; names = {n for n, _, _ in ss}; vr = None
            if "Ploca_mosta" in names or "Vijenac" in names:
                f = _median_face(ss); o = round(max(0.0, g - f) / 0.05) * 0.05 if f is not None else None; vr = "betonska" if f is not None else None
                if f is None:                                                   # dvije odvojene konstrukcije: vijenci uz razdjelni pojas
                    for sd_, key in ((1, "razdjelni_desno"), (-1, "razdjelni_lijevo")):
                        xs = [abs(x) for x in _vij_x([t for t in ss if t[0] == "Vijenac" and t[2] and 0 < max(p[0] * sd_ for p in t[2]) < g], 1.0)]
                        if not xs: continue
                        o2 = round(max(0.0, g - max(xs)) / 0.05) * 0.05; c2 = cur2.get(key)
                        if c2 and abs(c2["ofset"] - o2) < 0.026 and sta - c2["_l"] < step * 1.6: c2["do"] = round(sta + step * 0.5, 2); c2["_l"] = sta
                        else:
                            c2 = {"osovina": "centralna", "od": round(sta, 2), "do": round(sta + step * 0.5, 2), "ofset": o2, "strana": key, "vrsta": "most", "_kor": True, "_l": sta}; out.append(c2); cur2[key] = c2
                        vals.append(o2)
            elif "AB_konstrukcija" in names:
                mid = [abs(x) for x in _ab_x(ss, 1.0) if abs(x) < g]
                o = round(max(0.0, g - max(mid)) / 0.05) * 0.05 if mid else None; vr = "tunel"
            else: o = off; vr = "ograda"
            if o is None: cur = None; continue
            if cur and abs(cur["ofset"] - o) < 0.026 and sta - cur["_l"] < step * 1.6 and cur.get("vrsta") == vr: cur["do"] = round(sta + step * 0.5, 2); cur["_l"] = sta
            else:
                if cur and sta - cur["_l"] < step * 1.6: cur["do"] = round(sta, 2)
                cur = {"osovina": "centralna", "od": round(sta, 2), "do": round(sta + step * 0.5, 2), "ofset": round(o, 2), "strana": "razdjelni", "_kor": True, "_l": sta}
                if vr: cur["vrsta"] = vr
                out.append(cur)
            vals.append(o)
    for en in out: en.pop("_l")
    if vals: log(_TF("Koridor → proračun: ograda u razdjelnom pojasu: ofset od unutrašnje ivice kolovoza {0:.2f}–{1:.2f} m.", min(vals), max(vals)))
    return out


def face_entries(R, s_from, s_to, e_of, step=5.0, log=print):
    """Prepreke u mostu i tunelu 'kako su nacrtane u koridoru': za svaki presjek i stranu ofset od ivice kolovoza (UNA ivica = e). Vraća unose za 'prepreke' (ofset, strana, od–do)."""
    out = []; stat = {"most": [], "tunel": []}
    for nm, lst in R["sect"].items():
        role = "centralna" if "CENTR" in nm.upper() else ("desna" if nm.upper().startswith("D") else "lijeva"); e = e_of.get(nm, 3.85) if isinstance(e_of, dict) else e_of
        for sd, st_ in ((1, "desno"), (-1, "lijevo")):
            cur = None; last = -1e9
            for sta, ss in lst:
                if not (s_from - 1 <= sta <= s_to + 1) or sta - last < step: continue
                names = {n for n, _, _ in ss}
                kind = "tunel" if ("Sekundarna_obloga" in names or "AB_konstrukcija" in names) else ("most" if ("Ploca_mosta" in names or "Vijenac" in names) else "otvorena")
                x = _face_x(ss, kind, sd, e) if kind != "otvorena" else None
                last = sta
                if x is None:
                    cur = None; continue
                off = round(max(0.0, x - e) / 0.05) * 0.05; stat[kind].append(off)
                if cur and cur["tip"] == kind and abs(cur["ofset"] - off) < 0.026 and sta - cur["_l"] < step * 1.6:
                    cur["do"] = round(sta + step * 0.5, 2); cur["_l"] = sta
                else:
                    if cur and sta - cur["_l"] < step * 1.6: cur["do"] = round(sta, 2)          # bez rupe između susjednih dionica
                    cur = {"osovina": role, "od": round(sta, 2), "do": round(sta + step * 0.5, 2), "ofset": round(off, 2), "strana": st_, "tip": kind, "_kor": True, "_l": sta}; out.append(cur)
    for en in out: en["vrsta"] = en.pop("tip"); en.pop("_l")                      # vrijednost je eksplicitni ofset; vrsta: most / tunel
    for k, v in stat.items():
        if v: log(_TF("Koridor → proračun: {0}: prepreka iz presjeka koridora, ofset od ivice kolovoza {1:.2f}–{2:.2f} m.", k, min(v), max(v)))
    return out


def open_entries(R, s_from, s_to, e_of, g_of, off_rig, off_ivc, step=5.0, log=print):
    """Ograda na otvorenoj trasi prema elementu uz ivicu kolovoza u presjeku koridora: rigol → ograda off_rig od ivice asfalta,
    ivičnjak → off_ivc. Vanjske strane: unosi 'desno'/'lijevo' (ofset od UNA ivice kolovoza e, uključuje proširenja);
    razdjelni pojas centralne osovine: 'razdjelni_desno'/'razdjelni_lijevo' (ofset od unutrašnje ivice kolovoza)."""
    out = []; stat = {"Rigol": 0, "Ivicnjak": 0}
    for nm, lst in R["sect"].items():
        central = "CENTR" in nm.upper(); role = "centralna" if central else ("desna" if nm.upper().startswith("D") else "lijeva")
        e = e_of.get(nm, 3.85); g = g_of.get(nm, 0.0) if central else 0.0
        cur = {}; last = -1e9
        for sta, ss in lst:
            if not (s_from - 1 <= sta <= s_to + 1) or sta - last < step: continue
            names = {n for n, _, _ in ss}
            if "Sekundarna_obloga" in names or "AB_konstrukcija" in names or "Ploca_mosta" in names or "Vijenac" in names: cur = {}; last = sta; continue
            last = sta; found = {}
            for n, _, pp in ss:
                kind = "Rigol" if n == "Rigol" else ("Ivicnjak" if n in ("Ivicnjak", "Ivicnjak_sa_procjepom") else None)
                if not kind or not pp: continue
                xs = [p[0] for p in pp]; xm = (min(xs) + max(xs)) / 2
                if central and abs(xm) < g + 0.6:                                    # razdjelni pojas
                    key = "razdjelni_desno" if xm > 0 else "razdjelni_lijevo"; inner = max(abs(x) for x in xs)   # ivica asfalta = vanjska ivica elementa prema kolovozu
                    off = (off_rig if kind == "Rigol" else off_ivc) - max(0.0, g - inner)
                else:
                    key = "desno" if xm > 0 else "lijevo"; inner = min(abs(x) for x in xs)
                    off = inner + (off_rig if kind == "Rigol" else off_ivc) - e
                found[key] = (round(max(0.0, off) / 0.01) * 0.01, kind)
            for key in ("desno", "lijevo", "razdjelni_desno", "razdjelni_lijevo"):
                if key not in found: cur.pop(key, None); continue
                o, kind = found[key]; stat[kind] += 1; c_ = cur.get(key)
                if c_ and abs(c_["ofset"] - o) < 0.026 and sta - c_["_l"] < step * 1.6: c_["do"] = round(sta + step * 0.5, 2); c_["_l"] = sta
                else:
                    if c_ and sta - c_["_l"] < step * 1.6: c_["do"] = round(sta, 2)
                    c_ = {"osovina": role, "od": round(sta, 2), "do": round(sta + step * 0.5, 2), "ofset": round(o, 2), "strana": key, "vrsta": "ograda", "_kor": True, "_l": sta}
                    out.append(c_); cur[key] = c_
    for en in out: en.pop("_l", None)
    log(_TF("Koridor → proračun: ograda na otvorenoj trasi prema rigolu ({0:.2f} m) / ivičnjaku ({1:.2f} m) iz presjeka koridora: {2} / {3} presjeka.", off_rig, off_ivc, stat["Rigol"], stat["Ivicnjak"]))
    return out


def _bez_razdjelnog(kc):
    out = []
    for r in (kc.get("bez_razdjelnog") or []) if isinstance(kc, dict) else []:
        try: a_, b_ = float(r[0]), float(r[1])
        except (TypeError, ValueError, IndexError):
            try: a_, b_ = float(r["od"]), float(r["do"])
            except Exception: continue
        if b_ > a_: out.append((a_, b_))
    return out


def _vozna_traka(secs, g, e):
    """Širina vozne trake iz prelomnih tačaka gornjeg sloja kolovoza (razdjelne linije), bez ivične/zaustavne trake; None ako se ne može odrediti."""
    xs = sorted({round(abs(p[0]), 2) for n, _, pp in secs if n in ("Pave1", "Sloj1", "Sloj1_vrh", "Top") for p in pp if g - 0.01 <= abs(p[0]) <= e + 0.01})
    d = [round(b - a, 2) for a, b in zip(xs, xs[1:]) if 2.75 <= b - a <= 4.0]
    return max(set(d), key=d.count) if d else None


def harmonize(cfg, R, log=print):
    """Proračun preglednosti prati koridor: širina trake iz koridora, prepreka na otvorenoj trasi na zadanom ofsetu od ivice kolovoza (zadano 0,78 m),
    vrsta prepreke (most / tunel) po stacionaži iz koridora. Mijenja cfg (poziva se prije proračuna)."""
    kc = cfg.get("koridor") or {}
    if not kc.get("uskladi", True): return
    s_from, s_to = kor_range(cfg); off = float(kc.get("ograda_ofset", 0.78))
    geo = {}                                                        # po osovini: ivica kolovoza e, razdjelni pojas (pola) g, širina trake w, broj traka po smjeru n
    for nm, lst in R["sect"].items():
        es = []; gs = []; ws = []
        for sta, ss in lst[::10]:
            if s_from <= sta <= s_to:
                G = section_geom(ss, off, False, "CENTR" in nm.upper())
                if G["kind"] == "otvorena":
                    es.append(round(G["e"], 2)); gs.append(G["gap"][1] if G.get("gap") else 0.0)
                    wv_ = _vozna_traka(ss, gs[-1], max(abs(G["eL"]), G["eR"]))
                    if wv_: ws.append(wv_)
        if es:
            e_ = max(set(es), key=es.count); g_ = float(np.median(gs)); n_ = max(1, int(round((e_ - g_) / 3.85))) if g_ > 0 else 1
            wv = kc.get("sirina_vozne_trake") or (max(set(ws), key=ws.count) if ws else None)
            geo[nm] = dict(e=e_, g=g_, n=n_, w=(e_ - g_) / n_ if g_ > 0 else e_, central="CENTR" in nm.upper(), wv=float(wv) if wv else None)
    if not geo: return
    for sec in cfg.get("sekcije", []):
        if float(sec["do"]) < s_from or float(sec["od"]) > s_to: continue
        for r in ("desna", "lijeva", "centralna", "osovina"):
            sp = sec.get(r)
            if not isinstance(sp, dict): continue
            ref = sp.get("h", "")
            from .lx_axis import split_ref
            sr = split_ref(ref); nm = sr[1] if sr else None
            gg = geo.get(nm) if nm in geo else (next((v for v in geo.values() if v["central"]), None) if r == "centralna" else next((v for k, v in geo.items() if not v["central"]), None))
            if not gg: continue
            old = (sp.get("trake_desno"), sp.get("trake_lijevo"))
            if gg["central"]:
                w = round(gg["w"], 3); sp["trake_desno"] = [w] * gg["n"]; sp["trake_lijevo"] = [w] * gg["n"]; sp["razdjelni_pola"] = round(gg["g"], 3)
                log(_TF("Koridor → proračun: sekcija {0} ({1}): trake {2} → {3} × {4:.2f} m, pola razdjelnog pojasa {5:.2f} m.", sec.get("od"), r, old[0], gg["n"], w, gg["g"]))
            else:
                sp["trake_desno"] = [round(gg["e"], 3)]; sp["trake_lijevo"] = [round(gg["e"], 3)]
                log(_TF("Koridor → proračun: sekcija {0} ({1}): širina trake {2} → {3:.2f} m.", sec.get("od"), r, old[0], gg["e"]))
            if gg.get("wv"):                                         # oko vozača na sredini VOZNE trake (bez ivične / zaustavne trake)
                sp["ofset"] = round(gg["wv"] / 2, 3)
                from . import norme as _nm
                try: ok_ = _nm.get(cfg).oko
                except ValueError: ok_ = ("sredina", None)
                if ok_[0] == "od_lijeve_ivice":                      # npr. 3.1-IC: oko 1,50 m od lijeve ivice SVAKE trake
                    sp["ofset_desno"] = round(float(ok_[1]), 3); sp["ofset_lijevo"] = round(gg["wv"] - float(ok_[1]), 3)
                else:
                    sp.pop("ofset_desno", None); sp.pop("ofset_lijevo", None)
                log(_TF("Koridor → proračun: sekcija {0} ({1}): vozna traka {2:.2f} m – oko vozača {3:.3f} m od razdjelne linije (sredina vozne trake).", sec.get("od"), r, gg["wv"], gg["wv"] / 2))
    e = max((v["e"] for v in geo.values() if not v["central"]), default=3.85)
    pc = cfg.setdefault("preglednost", {"ukljuci": True})
    tip = dict(pc.get("tipovi_prepreka") or {})
    cfg.pop("npp", None)
    tip["otvorena trasa"] = off; pc["zadani_tip"] = "otvorena trasa"
    log(_TF("Koridor → proračun: prepreka na otvorenoj trasi {0:.2f} m od ivice kolovoza.", off))
    pc["tipovi_prepreka"] = tip
    pre = [en for en in (pc.get("prepreke") or []) if not (isinstance(en, dict) and en.get("_kor"))]
    pre += face_entries(R, s_from, s_to, {k: v["e"] for k, v in geo.items()}, log=log)
    o_rig, o_ivc = kc.get("ograda_rigol"), kc.get("ograda_ivicnjak")
    if o_rig is not None or o_ivc is not None:
        o_rig = float(o_rig if o_rig is not None else off); o_ivc = float(o_ivc if o_ivc is not None else off)
        pre += open_entries(R, s_from, s_to, {k: v["e"] for k, v in geo.items()}, {k: v["g"] for k, v in geo.items()}, o_rig, o_ivc, log=log)
        pre += median_entries(R, s_from, s_to, {k: v["g"] for k, v in geo.items()}, None, log=log)
    else:
        pre += median_entries(R, s_from, s_to, {k: v["g"] for k, v in geo.items()}, off, log=log)
    bz = _bez_razdjelnog(kc)
    if bz:                                                            # bez razdjelnog pojasa (npr. plato naplate): nema ograde u sredini
        out_ = []
        for en in pre:
            if not (en.get("_kor") and str(en.get("strana", "")).startswith("razdjelni")): out_.append(en); continue
            parts = [(float(en["od"]), float(en["do"]))]
            for a_, b_ in bz: parts = [pp for p0, p1 in parts for pp in ((p0, min(p1, a_)), (max(p0, b_), p1)) if pp[1] - pp[0] > 0.01]
            for p0, p1 in parts: out_.append(dict(en, od=round(p0, 2), do=round(p1, 2)))
        pre = out_
        log(_TF("Koridor → proračun: bez razdjelnog pojasa (i ograde u sredini) na st. {0}.", ", ".join(f"{a_:.2f}–{b_:.2f}" for a_, b_ in bz)))
    if kc.get("ograda_visina") not in (None, ""):
        pc["visina_ograde"] = float(kc["ograda_visina"])
        log(_TF("Koridor → proračun: čelična ograda na otvorenoj trasi visine {0:.2f} m – zaklanja samo ako vizura prolazi ispod njenog vrha.", pc["visina_ograde"]))
    pc["prepreke"] = pre
    log(_TF("Koridor → proračun: dionice mosta/tunela preuzete iz koridora ({0}).", len([e_ for e_ in pre if e_.get("_kor")])))
