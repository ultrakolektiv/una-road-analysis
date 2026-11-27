"""Proračun profila brzine (V85) prema srpskim smjernicama + teška vozila."""
from .i18n import _T, _TF, TrDict, tr_obj
import math, copy
import numpy as np
from .parse import Axis, make_axis

def ft_diag(m, CdA, rho=1.225, g=9.81, frl0=0.01, frl_v=44.73):
    """Kriva sile vuče Ft(v) merodavnog teretnog vozila iz slike 3-10 Priloga 2: u ravnoteži je Ft jednaka zbiru otpora,
    a ravnotežne brzine na usponima 2…7 % su 68, 55, 43, 33, 24 i 15 km/h."""
    pts = []
    for gr, vk in ((2, 68), (3, 55), (4, 43), (5, 33), (6, 24), (7, 15)):
        v = vk / 3.6; W = m * g
        pts.append([float(vk), round(frl0 * (1 + v / frl_v) * W + 0.5 * rho * CdA * v * v + W * gr / 100, 0)])
    return sorted(pts)


def ft_of(veh, v, W):
    """Sila vuče [N] pri brzini v [m/s]: kriva iz dijagrama (ako je zadana), inače konstantna snaga η·P/v; ograničeno prianjanjem μ·W."""
    k = veh.get("Ft_kriva")
    if k:
        vk = v * 3.6; X = [p[0] for p in k]; Y = [p[1] for p in k]
        if vk <= X[0]: F = Y[0]
        elif vk >= X[-1]: F = Y[-1] * X[-1] / max(vk, 1e-9)       # iznad posljednje tačke – konstantna snaga
        else: F = float(np.interp(vk, X, Y))
        return min(F, veh["mu"] * W)
    return min(veh["eta"] * veh["P"] * 1000 / max(v, 3.0), veh["mu"] * W)


DEFAULTS = dict(
    projekat="Glavni projekat – dionica", Vr=100.0, dodatak_maxVr=20.0, korak=5.0, a=0.8, d=0.8,
    ulazna_brzina=None, g=9.81, rho=1.225, b=0.24, prazan_hod=2.0, frl0=0.01, frl_v=44.73,
    Vr_tab=[40, 50, 60, 70, 80, 90, 100, 110, 120, 130],
    Rmin_tab=[43.4, 75.7, 118.1, 175.4, 252.0, 335.7, 437.4, 560.5, 667.0, 782.8],   # slika 3-07: minR = Vri² / (127·(fR + ipk,max)), ipk,max = 7 %, fR iz tabele 3-05
    fT=[0.44, 0.41, 0.38, 0.36, 0.34, 0.32, 0.30, 0.29, 0.28, 0.27],
    fR=[0.22, 0.19, 0.17, 0.15, 0.13, 0.12, 0.11, 0.10, 0.10, 0.10],
    iN_tab=[-10, -8, -7, -5, 4, 4.1, 6, 8, 10],          # slika 3-08 (očitano s grafikona, tačnost ≈ ±5 km/h)
    ViN_tab=[70, 90, 100, 130, 130, 120, 100, 75, 50],
    maxVr_tab=None, obrazac_puta=True, rubne_brzine=None,
    max_nagib=5.0,
    vozila=[dict(naziv="merodavno teretno vozilo prema Pravilniku (slika 3-10 Priloga 2)", kratko="Tegljač (Pravilnik)", m=40000, P=None, CdA=5.2, eta=0.90, vlim=80, gam=1.06, mu=0.5, Ft_kriva=ft_diag(40000, 5.2)),
            dict(naziv="teško teretno vozilo – tegljač s poluprikolicom (savremeno vozilo)", kratko="Tegljač (savremeni)", m=40000, P=350, CdA=5.2, eta=0.90, vlim=80, gam=1.06, mu=0.5),
            dict(naziv="autovoz (vučno vozilo s prikolicom)", kratko="Autovoz", m=36000, P=320, CdA=7.0, eta=0.90, vlim=80, gam=1.06, mu=0.5),
            dict(naziv="putničko vozilo (srednja klasa)", kratko="Putničko vozilo", m=1500, P=90, CdA=0.66, eta=0.90, vlim=None, gam=1.10, mu=0.6, b=0.28, prazan_hod=0.8)],
)

TIPOVI = TrDict({"razdvojene": "dvije odvojene osovine (desna i lijeva)", "centralna": "centralna osovina (oba smjera)",
          "jedna_naprijed": "jedna osovina – smjer stacionaže", "jedna_nazad": "jedna osovina – suprotno smjeru stacionaže"})


class Params:
    def __init__(self, cfg):
        c = copy.deepcopy(DEFAULTS); c.update({k: v for k, v in cfg.items() if k in DEFAULTS and v is not None})
        self.__dict__.update(c)
        from . import norme
        self.norma = norme.get(cfg, dodatak=self.dodatak_maxVr, maxVr_tab=self.maxVr_tab, obrazac_puta=self.obrazac_puta, a=self.a, d=self.d,
                               tabele={k: getattr(self, k) for k in ("Vr_tab", "Rmin_tab", "fT", "fR", "iN_tab", "ViN_tab")})
        if self.norma.kod != "MNE":                                         # druge norme: tabela V–R iz odnosa norme (proračun i Excel interpoliraju istu tabelu)
            self.Vr_tab, self.Rmin_tab = self.norma.tabela_VR()
            n_ = len(self.Vr_tab)
            self.fR = [round(max(v * v / (127 * r) - self.norma.q_max / 100, 0.0), 4) for v, r in zip(self.Vr_tab, self.Rmin_tab)]
            self.fT = [round(max((v * v / (254 * max(self.norma.Pz(v, 0) - v * 2 / 3.6, 1))), 0.0), 4) for v in self.Vr_tab]
            self.iN_tab, self.ViN_tab = [-30.0, 30.0], [999.0, 999.0]                     # nagib ne utiče na brzinu (osim ako norma kaže drugačije)
            self.dodatak_maxVr, self.maxVr_tab, self.obrazac_puta = self.norma.dodatak, None, False
        self.maxVr = self.norma.v_cap(self.Vr)                              # MNE: Vr + dodatak, ograničeno tabelom 3-04 Priloga 2
        self.a_nom, self.d_nom = self.a, self.d
        if self.norma.kinematika: self.a, self.d = self.norma.a, self.norma.d    # MNE, slika 3-09: L = 0,1·Vsr·ΔV ⇒ a = d = 0,7716 m/s²
        else: self.a = self.d = 1e6                                         # norma bez kinematskog profila: brzina se mijenja skokom na granici elementa
        for v in self.vozila:
            if v.get("Ft_kriva") and v.get("P") in (None, "", 0):
                v["P"] = round(max(F * vk / 3.6 for vk, F in v["Ft_kriva"]) / (v["eta"] * 1000), 0)      # najveća snaga na krivoj (informativno)
        self.vozila = [dict(v, naziv=_T(v["naziv"]), kratko=_T(v["kratko"]), vlim=(self.maxVr if v.get("vlim") in (None, "", 0) else v["vlim"]),
                            b=(self.b if v.get("b") in (None, "") else v["b"]), prazan_hod=(self.prazan_hod if v.get("prazan_hod") in (None, "") else v["prazan_hod"])) for v in self.vozila]
        if self.ulazna_brzina is None: self.ulazna_brzina = self.maxVr
        self.rub = {}                                                       # rubni uslovi brzine na početku/kraju lanca po smjeru (npr. naplatno mjesto)
        for k, v in (self.rubne_brzine or {}).items():
            sg = smjer_sg(k)
            if sg is None or not isinstance(v, dict): raise ValueError(_TF("Rubne brzine: nepoznat smjer '{0}' (naprijed / nazad).", k))
            for w in ("pocetak", "kraj"):
                x = v.get(w)
                if x not in (None, ""):
                    x = float(x)
                    if x <= 0: raise ValueError(_TF("Rubne brzine: brzina mora biti veća od 0 ({0}, {1}).", k, w))
                    self.rub[(sg, w)] = x

    def rub_v(self, sg, w):
        return self.rub.get((sg, w))

    def vpR(self, R):
        return min(self.maxVr, self.norma.vp_R(R))

    def vpR_raw(self, R):
        return float(np.interp(R, self.Rmin_tab, self.Vr_tab))

    def vpG(self, g):
        return float(np.interp(g, self.iN_tab, self.ViN_tab))

    def fRv(self, V):
        return float(np.interp(V, self.Vr_tab, self.fR))

    def maxVr_at(self, vr):
        return self.norma.v_cap(vr)

    def RminVr(self):
        return self.norma.Rmin(self.Vr)


class Case:
    pass


def smjer_sg(x):
    """Smjer zone / rubnog uslova: None ili 'oba' → 0; 'naprijed' (+1, smjer stacionaže); 'nazad' (−1). Nepoznato → None."""
    if x in (None, "", 0, "0", "oba", "both"): return 0
    t = str(x).strip().lower()
    if t in ("naprijed", "+", "+1", "1", "→", "f", "forward", "smjer stacionaže"): return 1
    if t in ("nazad", "-", "-1", "←", "b", "backward", "suprotno"): return -1
    return None


def build_cases(cfg, P, log=print):
    """Iz konfiguracije pravi osovine, sekcije i slučajeve (smjerove vožnje)."""
    axes = {}; sections = []
    def axis(spec, name):
        key = (spec["h"], spec["v"], spec["x"])
        if key not in axes:
            axes[key] = make_axis(name, *key, cs_col=spec.get("cs_col")); log(axes[key].info())
        return axes[key]
    cases = []
    for si, sec in enumerate(sorted(cfg["sekcije"], key=lambda s: s["od"]), 1):
        sec = dict(sec); sec["no"] = si; tip = sec["tip"]; sections.append(sec)
        sa, sb = float(sec["od"]), float(sec["do"])
        if tip == "razdvojene":
            specs = [("D", +1, "desna", _TF('desna osovina (D{0})', si), _T('desni kolovoz')), ("L", -1, "lijeva", _TF('lijeva osovina (L{0})', si), _T('lijevi kolovoz'))]
        elif tip == "centralna":
            specs = [("F", +1, "centralna", _TF('centralna osovina (sekcija {0})', si), _T("centralna →")), ("B", -1, "centralna", _TF('centralna osovina (sekcija {0})', si), _T("centralna ←"))]
        elif tip == "jedna_naprijed":
            specs = [("F", +1, 'osovina', _TF('osovina (sekcija {0})', si), _T('osovina →'))]
        elif tip == "jedna_nazad":
            specs = [("B", -1, 'osovina', _TF('osovina (sekcija {0})', si), _T('osovina ←'))]
        else:
            raise ValueError(_TF("Nepoznat tip sekcije: {0}", tip))
        for tag, sg, role, aname, short in specs:
            c = Case(); c.sec = sec; c.no = si; c.tag = tag; c.sg = sg; c.role = role
            c.key = f"{tag}{si}"; c.axis = axis(sec[role], aname)
            c.short = f"{short} [{sa:.0f}–{sb:.0f}]"; c.shortname = short
            c.SA, c.SB = sa, sb
            c.zvr = []; c.zvr_g = []                                         # zone računske brzine Vr po stacionaži (OD; DO; Vr); _g bez zona ograničenja brzine (znak)
            for z in sec.get("zone_Vr", []):
                zo, zd, zv = float(z["od"]), float(z["do"]), float(z["v"]); zs = smjer_sg(z.get("smjer"))
                if not (zd > zo and zv > 0) or zs is None: raise ValueError(_TF("Zona računske brzine: neispravan red (OD {0}; DO {1}; Vr {2}; smjer {3}).", zo, zd, zv, z.get("smjer", "")))
                if zs in (0, sg):
                    c.zvr.append((zo, zd, zv))
                    if not z.get("ogranicenje"): c.zvr_g.append((zo, zd, zv))   # zona projektne (računske) brzine; 'ogranicenje' = samo saobraćajni znak
            c.label = f"{_T('Desni kolovoz') if tag=='D' and tip=='razdvojene' else _T('Lijevi kolovoz') if tag=='L' and tip=='razdvojene' else _T('Centralna osovina') if tip=='centralna' else _T('Osovina')}, " + \
                      _TF("{0}, st. {1:.0f} – {2:.0f}", _T('smjer stacionaže') if sg==1 else _T('suprotno smjeru stacionaže'), sa, sb)
            cases.append(c)
    number_curves(cases, cfg)
    return sections, cases, list(axes.values())


def number_curves(cases, cfg):
    """Redni broj krivine na dionici (e["kno"]): kružni lukovi u analiziranim rasponima, poredani po stacionaži;
    lukovi lijeve/desne/centralne osovine koji se preklapaju po stacionaži (ista krivina) dobijaju isti broj."""
    if cfg.get("numeracija_krivina", "dionica") != "dionica": return
    arcs = []; seen = set()
    for c in cases:
        for e in c.axis.elems:
            if e["typ"] == "KRUZNI_LUK" and e["s1"] > c.SA and e["s0"] < c.SB and e["L"] > 0.5 and id(e) not in seen:
                seen.add(id(e)); arcs.append(e)
    arcs.sort(key=lambda e: (e["s0"], e["s1"])); n = 0; end = -1e18
    for e in arcs:
        if e["s0"] >= end - 1e-6: n += 1; end = e["s1"]
        else: end = max(end, e["s1"])
        e["kno"] = n


def grid(SA, SB, step):
    S = list(np.arange(SA, SB - 1e-9, step))
    if abs(S[-1] - SB) > 1e-9: S.append(SB)
    return np.array(S)


def prepare(c, P):
    ax = c.axis; S = grid(c.SA, c.SB, P.korak); c.S = S; c.N = len(S); c.DSA = np.diff(S)
    if S[0] < ax.s_min - 1e-6 or S[-1] > ax.s_max + 1e-6:
        raise ValueError(_TF('Raspon {0}–{1} ({2}) izlazi iz osovine {3} (st. {4:.1f}–{5:.1f})', c.SA, c.SB, c.label, ax.name, ax.s_min, ax.s_max))
    c.IDX = np.array([ax.elem_index(s) for s in S])
    zg = [ax.vert(s) for s in S]; c.Z = np.array([a for a, b in zg]); c.G = np.array([b for a, b in zg])
    c.RR = np.array([abs(ax.elems[i]["R0"]) if ax.elems[i]["typ"] == "KRUZNI_LUK" else 0.0 for i in c.IDX])
    c.ENO = np.array([ax.elems[i]["no"] for i in c.IDX])
    c.VRS = np.array([vr_at(c, s, P) for s in S])                                  # računska brzina Vr na svakoj tački (zone ili osnovna)
    c.VMX = np.array([P.maxVr_at(v) for v in c.VRS])                              # max Vr = Vr + dodatak (ograničeno tabelom 3-04)
    c.VPR = np.array([min(c.VMX[k], P.vpR_raw(c.RR[k])) if c.RR[k] > 0 else c.VMX[k] for k in range(len(S))])
    c.VPG = np.array([P.vpG(c.sg * g) for g in c.G])
    c.CL = np.array([ax.cross(s) for s in S])
    c.L = c.SB - c.SA
    # uzastopni elementi → jedinice (krivine / pravci)
    units = []
    for e in ax.elems:
        if not (e["s1"] > c.SA and e["s0"] < c.SB and e["L"] > 0.5): continue
        if e["typ"] == "PRAVAC":
            units.append(dict(kind="P", s0=e["s0"], s1=e["s1"], R=math.inf, has_arc=False)); continue
        u = units[-1] if units and units[-1]["kind"] == "K" else None
        newu = u is None or (e["typ"] == "KRUZNI_LUK" and u["has_arc"]) or (e["typ"] == "PRIJELAZNICA" and math.isinf(e["R0"]) and u["has_arc"])
        if newu:
            u = dict(kind="K", s0=e["s0"], s1=e["s1"], R=math.inf, has_arc=False); units.append(u)
        else:
            u["s1"] = e["s1"]
        if e["typ"] == "KRUZNI_LUK":
            u["has_arc"] = True; u["R"] = abs(e["R0"]); u["dir"] = "desna" if e["R0"] > 0 else "lijeva"
    c.units = units


def vr_at(c, s, P):
    """Računska brzina Vr na stacionaži s: zona (OD; DO; Vr) ili osnovna Vr projekta (preklapanje zona: veća Vr)."""
    v = [z[2] for z in c.zvr if z[0] - 1e-9 <= s <= z[1] + 1e-9]
    return max(v) if v else P.Vr


def target(c, P):
    return np.array([min(c.VPR[i], c.VPG[i]) for i in range(c.N)])


def car_chain(chain, P, free=False):
    """Prolaz ubrzanja naprijed i usporenja nazad kroz cijeli lanac slučajeva (u smjeru vožnje).
    free=True: profil samo iz geometrije (bez zona Vr i rubnih uslova) → c.Vfree, za razdvajanje uticaja ograničenja brzine od uticaja geometrije."""
    trav = []
    for c in chain:
        if free:
            vmx = [P.maxVr_at(max([z[2] for z in c.zvr_g if z[0] - 1e-9 <= s_ <= z[1] + 1e-9] or [P.Vr])) for s_ in c.S]
            T = np.array([min(min(vmx[i], P.vpR_raw(c.RR[i])) if c.RR[i] > 0 else vmx[i], c.VPG[i]) for i in range(c.N)]); c.Tg = T
        else:
            T = target(c, P); c.T = T
        order = np.arange(c.N) if c.sg == 1 else np.arange(c.N - 1, -1, -1)
        ds = np.abs(np.diff(c.S[order]))
        trav.append((c, order, T[order] / 3.6, ds))
    sg0 = chain[0].sg if chain else 1
    J = []; prev = ((None if free else P.rub_v(sg0, "pocetak")) or P.ulazna_brzina) / 3.6
    for c, order, T, ds in trav:
        j = T.copy(); j[0] = min(j[0], prev)
        for i in range(1, len(j)): j[i] = min(j[i], math.sqrt(j[i - 1] ** 2 + 2 * P.a * ds[i - 1]))
        J.append(j); prev = j[-1]
    K = [None] * len(trav); nxt = None if free else P.rub_v(sg0, "kraj"); nxt = nxt / 3.6 if nxt else None
    for q in range(len(trav) - 1, -1, -1):
        c, order, T, ds = trav[q]; j = J[q]; k = j.copy()
        if nxt is not None: k[-1] = min(k[-1], nxt)
        for i in range(len(k) - 2, -1, -1): k[i] = min(k[i], math.sqrt(k[i + 1] ** 2 + 2 * P.d * ds[i]))
        K[q] = k; nxt = k[0]
    for q, (c, order, T, ds) in enumerate(trav):
        v = np.zeros(c.N); v[order] = K[q] * 3.6
        if free: c.Vfree = v; continue
        c.V = v
        a = np.zeros(c.N); a[order] = J[q] * 3.6; c.Vacc = a


def truck_run(c, veh, P, v0, cap=None):
    m = veh["m"]; W = m * P.g; vl = veh["vlim"] / 3.6
    idx = list(range(c.N)) if c.sg == 1 else list(range(c.N - 1, -1, -1))
    v = v0 if v0 is not None else vl
    vs = [v]; fs = [0.0]; ts = [0.0]; fuel = 0.0; tt = 0.0
    for a, b in zip(idx[:-1], idx[1:]):
        Gm = c.sg * (c.G[a] + c.G[b]) / 200; ds = abs(c.S[b] - c.S[a])
        frl = P.frl0 * (1 + v / P.frl_v); Fr = frl * W + 0.5 * P.rho * veh["CdA"] * v * v + W * Gm
        Ft = ft_of(veh, v, W)
        if v >= vl - 1e-9 and Ft >= Fr: vn = vl; Fu = max(Fr, 0)
        else:
            vn = min(vl, math.sqrt(max(v * v + 2 * (Ft - Fr) / (veh["gam"] * m) * ds, 9.0))); Fu = Ft if Fr > 0 else 0.0
        cb = cap[b] / 3.6 if cap is not None else None                     # teško vozilo ne vozi brže od profila Vp putničkog vozila (zone Vr, naplata)
        if cb is not None and vn > cb:
            vn = cb; Fu = max(Fr, 0) if cb >= v - 1e-9 else 0.0
        vav = (v + vn) / 2; dt = ds / vav
        fl = veh["prazan_hod"] * dt / 3600 if (Fr <= 0 or Fu <= 0) else veh["b"] * (Fu * vav / veh["eta"] / 1000) * dt / 3600
        fuel += fl; tt += dt; v = vn; vs.append(v); fs.append(fuel); ts.append(tt)
    arr = np.zeros(c.N); far = np.zeros(c.N); tar = np.zeros(c.N)
    arr[idx] = np.array(vs) * 3.6; far[idx] = fs; tar[idx] = ts
    return dict(v=arr, fuel=far, time=tar, T=tt, Fu=fuel, v0=v0 if v0 is not None else vl, vend=vs[-1])


def stat(c, V):
    L = c.L; ds = c.DSA
    m = float(np.sum((V[:-1] + V[1:]) / 2 * ds) / L)
    var = float(np.sum((((V[:-1] - m) ** 2 + (V[1:] - m) ** 2) / 2) * ds) / L)
    sd = math.sqrt(var)
    t = float(np.sum(ds * 3.6 * (1 / V[:-1] + 1 / V[1:]) / 2))
    return dict(mean=m, sd=sd, Dh=sd / m * 100, vmin=float(V.min()), vmax=float(V.max()), time=t, L=L)


def combine(items):
    """items: list of (stat dict, L) → statistika za spojene dionice."""
    Lt = sum(x["L"] for x in items); I1 = sum(x["mean"] * x["L"] for x in items)
    I2 = sum((x["sd"] ** 2 + x["mean"] ** 2) * x["L"] for x in items)
    m = I1 / Lt; sd = math.sqrt(max(I2 / Lt - m * m, 0))
    out = dict(mean=m, sd=sd, Dh=sd / m * 100, vmin=min(x["vmin"] for x in items), vmax=max(x["vmax"] for x in items), L=Lt,
               time=sum(x["time"] for x in items))
    if all("fuel" in x for x in items): out["fuel"] = sum(x["fuel"] for x in items)
    return out


def chains(cases):
    fw = sorted([c for c in cases if c.sg == 1], key=lambda c: c.SA)
    bw = sorted([c for c in cases if c.sg == -1], key=lambda c: -c.SB)
    return fw, bw


def run(cfg, log=print):
    P = Params(cfg)
    sections, cases, axes = build_cases(cfg, P, log)
    for c in cases: prepare(c, P)
    fw, bw = chains(cases)
    has_caps = False
    for ch in (fw, bw):
        if ch: car_chain(ch, P); car_chain(ch, P, free=True)
    for c in cases: c.reg = c.V < c.Vfree - 0.5                              # tačke gdje je brzina niža zbog zona Vr / rubnih uslova (ne zbog geometrije)
    for c in cases: c.caps = []; c.stc = stat(c, c.V)
    for ch in (fw, bw):
        v0 = P.rub_v(ch[0].sg, "pocetak") if ch else None
        prev = [None if v0 is None else min(v0, veh["vlim"]) / 3.6 for veh in P.vozila]
        for c in ch:
            c.trk = []
            for k, veh in enumerate(P.vozila):
                r = truck_run(c, veh, P, prev[k], c.V); c.trk.append(r); prev[k] = r["vend"]
            for k in range(len(P.vozila)):
                c.trk[k]["stat"] = stat(c, np.maximum(c.trk[k]["v"], 1))
                c.trk[k]["stat"]["fuel"] = c.trk[k]["Fu"]; c.trk[k]["stat"]["time"] = c.trk[k]["T"]
    return P, sections, cases, axes, fw, bw, has_caps
