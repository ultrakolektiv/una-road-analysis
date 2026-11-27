"""Preglednost: zrake po osovinama vozne trake (sa ofsetom od osovine puta, na OBJE strane osovine).

Tri proračuna / crteža:
  1. 'Vp'          – potrebna Lz = f(Vp (V85), nagib u smjeru vožnje), 'Skraćena zaustavna preglednost' (Crtež 52, fT50 %, Smjernice BiH);
  2. 'zahtijevana' – zraka zadane dužine L_zahtijevano (unosi korisnik), isti proračun omotača;
  3. 'očekivana'   – raspoloživa preglednost: korisnik za svaki element trase (pravac, prijelaznica, kružni luk) unosi ofset prepreke
                     od krajnje ivice kolovoza; prepreka je linija na toj udaljenosti, a rezultat je najduža zraka koju prepreka (i niveleta) dopušta.
Zraka = tetiva od oka vozača (osovina vozne trake) do tačke ispred, mjereno duž osovine trake; oko h_oka, predmet h_prepreke iznad nivelete.
Ofset osovine trake zadaje se u smjeru vožnje: ofset_desno (traka desno od osovine) i ofset_lijevo (traka lijevo od osovine).
Trake/ivice se zadaju u smjeru rastuće stacionaže: trake_desno / trake_lijevo = širine traka od osovine prema van.
"""
from .i18n import _T, _TF, TrDict, tr_obj, cell as _cell
import math
import numpy as np

S_TAB = [-12, -10, -8, -6, -4, -2, 0, 2, 4, 6, 8, 10, 12]
V_TAB = [40, 50, 60, 70, 80, 90, 100, 110, 120, 130, 140]
# Očitano iz dijagrama (Crtež 52: Skraćena zaustavna preglednost, fT50 %) – digitalizacija slike, odstupanje ≈ 0,1 m
LZ_TAB = {
    40: [30.2, 29.7, 29.1, 28.6, 28.2, 27.7, 27.3, 27.0, 26.7, 26.4, 26.2, 26.0, 25.9],
    50: [42.2, 41.4, 40.6, 39.9, 39.2, 38.5, 37.9, 37.3, 36.8, 36.3, 35.8, 35.4, 35.0],
    60: [55.8, 54.6, 53.4, 52.4, 51.3, 50.4, 49.5, 48.6, 47.8, 47.1, 46.4, 45.8, 45.2],
    70: [74.0, 72.0, 70.1, 68.4, 66.7, 65.2, 63.8, 62.4, 61.3, 60.2, 59.2, 58.4, 57.7],
    80: [89.7, 87.3, 85.1, 83.0, 81.0, 79.2, 77.5, 75.9, 74.5, 73.1, 71.9, 70.8, 69.9],
    90: [108.9, 105.8, 102.9, 100.2, 97.6, 95.2, 93.1, 91.0, 89.2, 87.5, 86.0, 84.7, 83.5],
    100: [133.6, 129.5, 125.7, 122.1, 118.7, 115.5, 112.6, 109.9, 107.5, 105.3, 103.3, 101.6, 100.0],
    110: [156.7, 151.8, 147.2, 142.8, 138.8, 135.0, 131.4, 128.2, 125.2, 122.6, 120.2, 118.1, 116.3],
    120: [182.9, 177.1, 171.5, 166.4, 161.5, 156.9, 152.7, 148.7, 145.1, 141.8, 138.9, 136.2, 133.9],
    130: [209.2, 202.3, 195.8, 189.7, 184.0, 178.7, 173.8, 169.2, 165.1, 161.3, 157.9, 154.9, 152.3],
    140: [241.8, 233.5, 225.7, 218.3, 211.5, 205.1, 199.2, 193.7, 188.8, 184.3, 180.3, 176.8, 173.7],
}
_LZ = np.array([LZ_TAB[v] for v in V_TAB])


def lz(V, g):
    """Skraćena zaustavna preglednost [m] za brzinu V [km/h] i nagib g [%] u smjeru vožnje (+ uzbrdo)."""
    g = min(12.0, max(-12.0, g))
    col = np.array([np.interp(g, S_TAB, _LZ[i]) for i in range(len(V_TAB))])
    return float(np.interp(V, V_TAB, col))          # van raspona 40–140 km/h: najbliža granica


# Pravilnik RS (Sl. glasnik RS 50/2011), Prilog 2, tabela 4-01: zaustavna preglednost Pz u funkciji računske brzine (nagib 0 %, R = ∞)
PZ_RS_V = [40, 50, 60, 70, 80, 90, 100, 110, 120, 130]
PZ_RS = [40, 55, 70, 90, 115, 145, 180, 215, 255, 300]


def lzn(V, g, par):
    """Potrebna (zaustavna) preglednost prema usvojenoj normi projekta: MNE/BiH – Crtež 52 (skraćena zaustavna, zavisi od nagiba);
    ostale norme – vlastita formula / tabela (una.norme)."""
    nm = par.get("_norma")
    if nm is not None and nm.kod != "MNE": return nm.Pz(V, g)
    return lz(V, g)


DEFAULTS = dict(norma="BiH", ofset=1.75, h_oka=None, h_prepreke="auto", h2_varijanta="nize", korak_proracun=5.0, korak_crtez=20.0, mjerilo=1000, scenarij=1,
                L_zahtijevano=None, dodatak_L=0.0, Lmax=500.0, ivice=True, ivica_debljina=0.3,
                visina_ograde=None, visina_betonske=None, visina_ograde_most=None)          # visina čelične odbojne ograde na otvorenoj trasi [m]; None = ograda zaklanja cijelom visinom (kao ranije)
SIDES = {"desno": "D", "lijevo": "L", "D": "D", "L": "L"}
VRSTE_KOD = {"ograda": 1, "betonska": 2, "most": 3, "tunel": 4}                     # vrsta prepreke (kod u lancu A['obrk'])
SIDE_NAME = TrDict({"D": "desna traka (desno od osovine kolovoza)", "L": "lijeva traka (lijevo od osovine kolovoza)"})
TIP_ZNAK = TrDict({"PRAVAC": "pravac", "KRUZNI_LUK": "kružni luk", "PRIJELAZNICA": "prijelaznica"})


# ------------------------------------------------------------------ geometrija osovine (gušća integracija)
_DENSE = {}


def dense_plan(ax, ds=1.0):
    """Gusta polilinija osovine: stacionaža, Y (istok), X (sjever), azimut nu [rad]."""
    if id(ax) in _DENSE: return _DENSE[id(ax)]
    el = ax.elems; Y, X = el[0]["Y0"], el[0]["X0"]; nu = math.radians(el[0]["nu0"])
    S = [el[0]["s0"]]; YY = [Y]; XX = [X]; NU = [nu]
    for e in el:
        k0 = 0.0 if math.isinf(e["R0"]) else 1 / e["R0"]; k1 = 0.0 if math.isinf(e["R1"]) else 1 / e["R1"]
        n = max(2, int(math.ceil(e["L"] / ds))); d = e["L"] / n
        for j in range(n):
            kk = k0 + (k1 - k0) * (j + 0.5) / n; mid = nu + 0.5 * kk * d
            X += d * math.cos(mid); Y += d * math.sin(mid); nu += kk * d
            S.append(e["s0"] + (j + 1) * d); YY.append(Y); XX.append(X); NU.append(nu)
    out = tuple(np.array(a) for a in (S, YY, XX, NU)); _DENSE[id(ax)] = out; return out


# ------------------------------------------------------------------ poprečni profil, ofseti, prepreke
def _lanes(v, default):
    if v is None or v == "": return list(default)
    if isinstance(v, str): v = [t for t in v.replace(";", ",").replace(" ", ",").split(",") if t]
    if isinstance(v, (int, float)): v = [v]
    out = [float(str(t).replace(",", ".")) for t in v]
    return out if out else list(default)


def case_prof(c, par):
    """Poprečni profil slučaja (u smjeru stacionaže). gR/gL = udaljenost osovine puta do UNUTRAŠNJE ivice kolovoza desno/lijevo (pola razdjelnog pojasa kod centralne osovine);
    eR/eL = udaljenost KRAJNJE (vanjske) ivice kolovoza = g + zbir širina traka. dDR/dDL = udaljenost osovine vozne trake od osovine puta desno/lijevo u SMJERU VOŽNJE
    (podrazumijevano sredina kolovoza tog smjera: g + zbir traka / 2)."""
    sp = c.sec.get(c.role) or {}
    def num(*keys):
        for k in keys:
            v = sp.get(k)
            if v is None: v = c.sec.get(k)
            if v not in (None, ""): return abs(float(str(v).replace(",", ".")))
        return None
    base = [2 * float(par["ofset"])]
    tR = _lanes(sp.get("trake_desno"), base); tL = _lanes(sp.get("trake_lijevo"), base)
    gp = num("razdjelni_pola") or 0.0
    gR = num("unutra_desno"); gL = num("unutra_lijevo")
    gR = gp if gR is None else gR; gL = gp if gL is None else gL
    # osovina kolovoza vozača: centralna osovina → sredina kolovoza smjera (desno: g+suma/2; lijevo isto sa lijeve strane); ostale osovine su same osovina kolovoza
    if c.role == "centralna": hC = (gR + sum(tR) / 2) if c.sg == 1 else (gL + sum(tL) / 2)
    else: hC = 0.0
    lane0 = (tR[0] if c.sg == 1 else tL[0]) / 2
    o_ = num("ofset"); dr = num("ofset_desno"); dl = num("ofset_lijevo")
    dr = (lane0 if o_ is None else o_) if dr is None else dr; dl = (lane0 if o_ is None else o_) if dl is None else dl
    # osovina oka vozača = osovina kolovoza ± ofset (u smjeru vožnje): desna traka hC + dr, lijeva traka hC - dl
    return dict(tR=tR, tL=tL, gR=gR, gL=gL, eR=gR + sum(tR), eL=gL + sum(tL), hC=hC, dDR=dr, dDL=dl, pD=hC + dr, pL=hC - dl)


def element_rows(c):
    """Elementi horizontale osovine u rasponu slučaja: (br, vrsta, s0, s1, R0, R1)."""
    out = []
    for e in c.axis.elems:
        s0, s1 = e["s0"], e["s0"] + e["L"]
        if s1 < c.SA - 1e-6 or s0 > c.SB + 1e-6 or e["L"] < 0.5: continue
        out.append(dict(no=e["no"], typ=e["typ"], s0=s0, s1=s1, R0=e["R0"], R1=e["R1"], k=(0.0 if math.isinf(e["R0"]) else 1 / e["R0"]) + (0.0 if math.isinf(e["R1"]) else 1 / e["R1"])))
    return out


def _match(en, c, e=None):
    if en.get("sekcija") not in (None, "", c.sec["no"]): return False
    if en.get('osovina') not in (None, "", c.role): return False
    return True


def obstacle_offsets(c, par, s, median=False, heights=False):
    """Ofset prepreke od krajnje ivice kolovoza za stacionaže s: (oR, oL) – desna/lijeva strana u smjeru STACIONAŽE; NaN = nema prepreke.
    Redoslijed prioriteta: zadano po vrsti elementa < unos po elementu (br.) < unos po rasponu stacionaža."""
    s = np.asarray(s, float); oR = np.full(len(s), np.nan); oL = np.full(len(s), np.nan); oM = np.full(len(s), np.nan); oM2 = np.full(len(s), np.nan)   # oM (desni kolovoz) / oM2 (lijevi kolovoz): ograda u razdjelnom pojasu (centralna osovina), ofset od unutrašnje ivice kolovoza
    hR = np.full(len(s), np.nan); hL = np.full(len(s), np.nan); hM = np.full(len(s), np.nan); hM2 = np.full(len(s), np.nan)   # visina prepreke [m] (NaN = zaklanja cijelom visinom: zid, obloga, kosina, parapet)
    if heights: ret = (lambda: dict(o=(oR, oL, oM, oM2), h=(hR, hL, hM, hM2), k=(kR, kL, kM, kM2)))
    else: ret = (lambda: (oR, oL, oM, oM2)) if median else (lambda: (oR, oL))
    pre = par.get("prepreke") or []; dflt = par.get("prepreke_zadano") or {}; tipovi = par.get("tipovi_prepreka") or {}; ztip = par.get("zadani_tip") or ""
    def _hp(k):
        v = par.get(k); return float(v) if v not in (None, "") else np.nan
    hog = _hp("visina_ograde"); HV = {"ograda": hog, "betonska": _hp("visina_betonske"), "most": _hp("visina_ograde_most")}
    kR = np.zeros(len(s), int); kL = np.zeros(len(s), int); kM = np.zeros(len(s), int); kM2 = np.zeros(len(s), int)    # vrsta prepreke (VRSTE_PREPREKE)
    def hv(en):                                            # visina: eksplicitno 'visina', ili po vrsti (čelična ograda / betonska ograda / ograda na mostu); tunel i ostalo = cijela visina
        if en.get("visina") not in (None, ""): return float(en["visina"])
        return HV.get(en.get("vrsta"), np.nan)
    def kv(en): return VRSTE_KOD.get(en.get("vrsta") or "", 0)
    if not pre and not dflt and not ztip: return ret()
    def val(en):
        if en.get("tip") not in (None, ""):
            v = tipovi.get(en["tip"]); return None if v in (None, "") else (v if isinstance(v, dict) else float(v))
        return None if en.get("ofset") in (None, "") else float(en["ofset"])
    def sides(v):                                          # ofset po strani; 'vani' = vanjska ivica, 'razdjelni' = strana razdjelnog pojasa (u smjeru STACIONAŽE)
        vani = v.get("vani"); raz = v.get("razdjelni", vani)
        if c.role == "desna": return (vani, raz)
        if c.role == "lijeva": return (raz, vani)
        return (vani, vani)
    els = element_rows(c)
    def put(mask, off, side, k, h=np.nan, kd=0):
        if isinstance(off, dict):
            r, l = sides(off)
            if r is not None: oR[mask] = float(r); hR[mask] = h; kR[mask] = kd
            if l is not None: oL[mask] = float(l); hL[mask] = h; kL[mask] = kd
            return
        if side in ("razdjelni", "razdjelni_desno", "razdjelni_lijevo"):
            if side != "razdjelni_lijevo": oM[mask] = off; hM[mask] = h; kM[mask] = kd
            if side != "razdjelni_desno": oM2[mask] = off; hM2[mask] = h; kM2[mask] = kd
            return
        if side in ("desno", "D", "desna"): oR[mask] = off; hR[mask] = h; kR[mask] = kd
        elif side in ("lijevo", "L", "lijeva"): oL[mask] = off; hL[mask] = h; kL[mask] = kd
        else:                                            # 'unutra' / 'vani' prema zakrivljenosti (k>0: desna krivina, unutra = desno)
            if abs(k) < 1e-12: return
            inside_right = k > 0
            if side in ("vani", "izvana"): inside_right = not inside_right
            (oR if inside_right else oL)[mask] = off; (hR if inside_right else hL)[mask] = h; (kR if inside_right else kL)[mask] = kd
    for e in els:
        m = (s >= e["s0"] - 1e-9) & (s <= e["s1"] + 1e-9)
        if not m.any(): continue
        key = {"PRAVAC": "pravac", "KRUZNI_LUK": "kruzni", "PRIJELAZNICA": 'prijelaznica'}[e["typ"]]
        if dflt.get(key) not in (None, ""): put(m, float(dflt[key]), "unutra", e["k"])
        if ztip and e["typ"] != "PRAVAC" and tipovi.get(ztip) not in (None, ""): put(m, tipovi[ztip] if isinstance(tipovi[ztip], dict) else float(tipovi[ztip]), "unutra", e["k"], hog if par.get("zadani_tip_ograda", True) else np.nan, 1 if par.get("zadani_tip_ograda", True) else 0)
        for en in pre:
            if not _match(en, c): continue
            if en.get("element") not in (None, "") and int(en["element"]) == e["no"] and val(en) is not None:
                put(m, val(en), en.get("strana", "unutra"), e["k"], hv(en), kv(en))
    for en in pre:                                        # rasponi stacionaža
        if not _match(en, c) or en.get("od") in (None, "") or val(en) is None: continue
        for e in els:
            m = (s >= max(e["s0"], float(en["od"])) - 1e-9) & (s <= min(e["s1"], float(en["do"])) + 1e-9)
            if m.any(): put(m, val(en), en.get("strana", "unutra"), e["k"], hv(en), kv(en))
    return ret()


def case_frame(c, par, s):
    """Tačke osovine puta i desne normale (stacionaža rastuća) za stacionaže s."""
    S, Y, X, NU = dense_plan(c.axis)
    y0 = np.interp(s, S, Y); x0 = np.interp(s, S, X)
    cx = np.interp(s, S, np.cos(NU)); cy = np.interp(s, S, np.sin(NU)); nn = np.hypot(cx, cy); cx /= nn; cy /= nn
    return x0, y0, -cy, cx            # desna normala (X sjever, Y istok) = (-sin nu, cos nu)


def build_chain(ch, P, par, scen=1, side="D"):
    """Lanac slučajeva u smjeru vožnje → čvorovi (korak 1 m) po osovini vozne trake na strani side ('D' desno / 'L' lijevo od osovine)."""
    cols = {k: [] for k in ("x", "y", "s", "ci", "z", "v", "g", "vr", "reg")}
    ob = {k: [] for k in ("rx", "ry", "lx", "ly", "rh", "lh", "rz", "lz", "rk", "lk", "rm", "lm")}   # prepreke u smjeru vožnje (desno/lijevo od vozača), CAD koordinate; visina ograde i kota podnožja
    T = par.get("_teren")
    for ci, c in enumerate(ch):
        pr = case_prof(c, par)
        d = pr["pD"] if side == "D" else pr["pL"]              # udaljenost osovine oka od osovine puta, + desno u smjeru vožnje
        a, b = c.SA, c.SB; n = max(2, int(round((b - a) / 1.0)) + 1)
        s = np.linspace(a, b, n)
        if c.sg == -1: s = s[::-1]
        x0, y0, nx, ny = case_frame(c, par, s)
        xl = x0 + c.sg * d * nx; yl = y0 + c.sg * d * ny
        cols["x"] += list(yl); cols["y"] += list(xl)            # CAD: x = istok (Y), y = sjever (X)
        cols["s"] += list(s); cols["ci"] += [ci] * len(s)
        OO = obstacle_offsets(c, par, s, median=True, heights=True)    # smjer stacionaže
        oR, oL, oMd, oMl = OO["o"]; hR, hL, hMd, hMl = OO["h"]; kR, kL, kMd, kMl = OO["k"]
        oM = oMd if c.sg == 1 else oMl; hM = hMd if c.sg == 1 else hMl; kM = kMd if c.sg == 1 else kMl
        zc = np.interp(s, c.S, c.Z)
        zl = zc.copy()                                           # kota kolovoza na putanji oka (u traci, ne na osovini): iz 3D modela – uračunat poprečni nagib
        if T is not None:
            zq = T.z(yl, xl); zl = np.where(np.isfinite(zq) & (np.abs(zq - zc) < 2.0), zq, zc)
        cols.setdefault("zl", []).extend(list(zl))
        for nm, o, h, kd, sign in (("R", oR, hR, kR, +1), ("L", oL, hL, kL, -1)):       # položaj prepreke u smjeru stacionaže: desno +(eR+o), lijevo -(eL+o)
            lat = sign * ((pr["eR"] if sign > 0 else pr["eL"]) + o); med = np.zeros(len(s), int)
            if c.role == "centralna" and np.isfinite(oM).any() and (sign < 0) == (c.sg == 1):    # strana vozača prema razdjelnom pojasu: ograda je u razdjelnom pojasu
                o = oM; h = hM; kd = kM; lat = (pr["gR"] - oM) if c.sg == 1 else -(pr["gL"] - oM); med = np.ones(len(s), int)
            elif c.role in ("desna", "lijeva") and ((sign < 0) == (c.role == "desna")): med = np.ones(len(s), int)   # razdvojeni kolovoz: strana prema drugom kolovozu
            px = np.where(np.isnan(o), np.nan, y0 + lat * ny); py = np.where(np.isnan(o), np.nan, x0 + lat * nx)
            zb = zl.copy()                                       # kota podnožja ograde iz 3D modela (TIN); bez modela = kota kolovoza na putanji oka
            if T is not None and np.isfinite(h).any():
                zt_ = T.z(np.nan_to_num(px), np.nan_to_num(py)); zb = np.where(np.isfinite(zt_) & (np.abs(zt_ - zl) < 3.0), zt_, zl)
            kk = ("r" if (nm == "R") == (c.sg == 1) else "l")
            ob[kk + "x"] += list(px); ob[kk + "y"] += list(py); ob[kk + "h"] += list(h); ob[kk + "z"] += list(zb); ob[kk + "k"] += list(kd); ob[kk + "m"] += list(med)
        cols.setdefault("zt", []).extend(list(zc))
        if cols["z"]: zc = zc + (cols["z"][-1] - zc[0])
        cols["z"] += list(zc)
        V = c.V
        cols["vr"] += list(np.interp(s, c.S, c.VRS))        # računska brzina Vr (zone) na tački
        cols["v"] += list(np.interp(s, c.S, V)); cols["g"] += list(c.sg * np.interp(s, c.S, c.G))
        cols["reg"] += list(np.interp(s, c.S, getattr(c, "reg", np.zeros(c.N, bool)).astype(float)))      # >0: brzina snižena znakom / rubnim uslovom
    A = {k: np.array(v) for k, v in cols.items()}
    for k, v in ob.items(): A["ob" + k] = np.array(v)
    xa = A["x"].copy(); ya = A["y"].copy(); ci = A["ci"]
    for k in np.where(np.diff(ci) != 0)[0]:
        dx = xa[k] - xa[k + 1]; dy = ya[k] - ya[k + 1]
        xa[k + 1:] += dx; ya[k + 1:] += dy
    A["xa"] = xa; A["ya"] = ya
    sx = xa - A["x"]; sy = ya - A["y"]
    A["obrxa"] = A["obrx"] + sx; A["obrya"] = A["obry"] + sy; A["oblxa"] = A["oblx"] + sx; A["oblya"] = A["obly"] + sy
    A["has_ob"] = bool(np.isfinite(A["obrx"]).any() or np.isfinite(A["oblx"]).any() or par.get("_teren") is not None)
    dq = np.hypot(np.diff(xa), np.diff(ya)); dq = np.maximum(dq, 0.01); A["q"] = np.concatenate([[0.0], np.cumsum(dq)])
    tx = np.gradient(xa); ty = np.gradient(ya); tn = np.hypot(tx, ty) + 1e-12
    A["tx"] = tx / tn; A["ty"] = ty / tn          # tangenta puta vožnje; desna normala = (ty, -tx)
    return A


H2_V = [40, 50, 60, 70, 80, 90, 100, 110, 120, 130, 140]
H2_NIZE = [0.00, 0.00, 0.05, 0.05, 0.05, 0.05, 0.05, 0.10, 0.15, 0.15, 0.15]     # Tabela 29 (BiH Smjernice) – minimalna visina vidljivog dijela prepreke h2
H2_VISE = [0.00, 0.05, 0.05, 0.05, 0.05, 0.05, 0.10, 0.10, 0.15, 0.15, 0.15]     # varijanta za 50 i 100 km/h (druga kolona iz tabele)


def h2_of(V, vis=False):
    """h2 [m] iz Tabele 29: stepenasto, vrijednost za najveću tabličnu brzinu ≤ V (povoljnije po sigurnost – manji predmet)."""
    t = H2_VISE if vis else H2_NIZE; j = max(0, int(np.searchsorted(H2_V, V + 1e-9, side="right")) - 1)
    return t[j]


def hpr_at(A, par, a):
    if not par.get("h_auto"): return par["h_pr"]
    nm = par.get("_norma")
    if nm is not None and nm.kod != "MNE": return nm.h_pred(float(A["v"][a]))
    return h2_of(float(A["v"][a]), par.get("h2_vise", False))


def _vert(A, par, a, b):
    """Raspoloživa vertikalna preglednost [m] od čvora a do čvora b (oko h_oka, predmet h_pr)."""
    q = A["q"]; z = A["z"]; ze = z[a] + par["h_oka"]; j = np.arange(a + 1, b + 1); Dv = q[b] - q[a]
    if len(j):
        d = np.maximum(q[j] - q[a], 1e-6)
        road = (z[j] - ze) / d; cm = np.maximum.accumulate(road); prev = np.concatenate([[-1e9], cm[:-1]])
        vis = (z[j] + hpr_at(A, par, a) - ze) / d >= prev - 1e-12
        bad = np.where(~vis)[0]
        if len(bad): Dv = float(d[bad[0] - 1]) if bad[0] > 0 else 0.0
    return min(Dv, q[b] - q[a])


def L_vp(A, par, a): return lzn(A["v"][a], A["g"][a], par) + par["dodatak_L"]      # + dodatak (npr. 7 m za puteve A kategorije – unosi korisnik)
def L_fix(A, par, a): return float(par["L_zahtijevano"])
def L_vr(A, par, a): return lzn(float(A["vr"][a]) if "vr" in A else par["Vr"], A["g"][a], par) + par["dodatak_L"]      # preglednost za računsku brzinu Vr (nagib iz nivelete)
def L_zaht(A, par, a): return L_fix(A, par, a) if par["L_zahtijevano"] else L_vp(A, par, a)      # zahtijevana preglednost Pzp = preglednost na osnovu projektne brzine Vp i nagiba


def analyse(A, par, Lfun=L_vp):
    """Zrake, vertikalna provjera i omotač za sve čvorove sa korakom korak_proracun (dužina zrake = Lfun)."""
    n = len(A["q"]); st = max(1, int(round(par["korak_proracun"]))); idx = list(range(0, n, st))
    q = A["q"]; x = A["xa"]; y = A["ya"]
    mR = np.zeros(n); mL = np.zeros(n); rows = []
    for a in idx:
        L = Lfun(A, par, a)
        b = int(np.searchsorted(q, q[a] + L)); trunc = False
        if b >= n: b = n - 1; trunc = (q[b] - q[a]) < L - 1e-6
        Lx = q[b] - q[a]; Dv = _vert(A, par, a, b) if b > a else Lx
        if b > a + 1:
            ux, uy = x[b] - x[a], y[b] - y[a]; un = math.hypot(ux, uy) + 1e-12
            k = np.arange(a + 1, b); cr = (ux * (y[k] - y[a]) - uy * (x[k] - x[a])) / un        # >0: čvor lijevo od tetive → tetiva desno od puta
            mR[k] = np.maximum(mR[k], np.where(cr > 0, cr, 0.0)); mL[k] = np.maximum(mL[k], np.where(cr < 0, -cr, 0.0))
        rows.append(dict(i=a, s=float(A["s"][a]), q=float(q[a]), V=float(A["v"][a]), vr=(float(A["vr"][a]) if "vr" in A else None), g=float(A["g"][a]), Lz=L, Lx=float(Lx), Dv=float(min(Dv, Lx)), trunc=trunc,
                         ok=(min(Dv, Lx) >= Lx - 1e-6), b=b))
    return dict(rows=rows, mR=mR, mL=mL)


def _first_blocked(A, a, cand, par=None):
    """Prvi (po redu) kandidat b čija tetiva a→b presijeca prepreku; None ako nijedan. Ograda zadane visine (A['obrh'], čelična odbojna ograda)
    zaklanja samo ako vizura oko (h_oka) → predmet (h_pr) na tom mjestu prolazi ispod vrha ograde (kota podnožja + visina)."""
    if len(cand) == 0: return None
    x = A["xa"]; y = A["ya"]; ux = x[cand] - x[a]; uy = y[cand] - y[a]
    ks = np.arange(a + 1, cand[-1]); 
    if len(ks) == 0: return None
    mk = ks[None, :] < cand[:, None]; blk = np.zeros(len(cand), bool)
    zl = None
    if par is not None and "zt" in A and (np.isfinite(A.get("obrh", np.array([np.nan]))).any() or np.isfinite(A.get("oblh", np.array([np.nan]))).any()):
        q = A["q"]; zt = A.get("zl", A["zt"]); ze = zt[a] + par["h_oka"]; zc = zt[cand] + hpr_at(A, par, a)
        f = (q[ks][None, :] - q[a]) / np.maximum(q[cand] - q[a], 1e-6)[:, None]; zl = ze + (zc - ze)[:, None] * f      # visina vizure nad čvorom prepreke
    for ox, oy, oh, oz, sgn in ((A["obrxa"], A["obrya"], A.get("obrh"), A.get("obrz"), +1), (A["oblxa"], A["oblya"], A.get("oblh"), A.get("oblz"), -1)):
        px = ox[ks]; py = oy[ks]; fin = np.isfinite(px)
        if not fin.any(): continue
        cr = ux[:, None] * (np.where(fin, py, 0) - y[a]) - uy[:, None] * (np.where(fin, px, 0) - x[a])      # >0: prepreka lijevo od tetive
        hit = (sgn * cr > 0) & mk & fin[None, :]                       # desna prepreka lijevo od tetive (ili lijeva desno) = tetiva je presjekla prepreku u tlocrtu
        if zl is not None and oh is not None:
            top = np.where(np.isfinite(oh[ks]), oz[ks] + oh[ks], np.inf)
            hit &= zl < top[None, :]                                    # vizura iznad vrha ograde: ograda ne zaklanja
        blk |= hit.any(1)
    w = np.where(blk)[0]
    return int(cand[w[0]]) if len(w) else None


def _terr_first_blocked(A, par, a, cand):
    """Prvi kandidat b čiju vizuru (oko h_oka → predmet h_pr) presijeca teren/kosina usjeka iz 3D modela (TIN). Uzorci nad kolovozom se ne
    gledaju (to je vertikalna preglednost nivelete)."""
    T = par.get("_teren")
    if T is None or len(cand) == 0: return None
    x = A["x"]; y = A["y"]; zt = A.get("zl", A["zt"]); q = A["q"]; ze = zt[a] + par["h_oka"]; hp = hpr_at(A, par, a)      # oko i predmet na stvarnoj koti kolovoza u traci
    L = q[cand] - q[a]; ns = int(max(2, np.ceil(L.max() / 2.0)))
    t = np.linspace(0, 1, ns + 1)[1:-1]
    px = x[a] + (x[cand] - x[a])[:, None] * t[None, :]; py = y[a] + (y[cand] - y[a])[:, None] * t[None, :]
    pz = ze + ((zt[cand] + hp) - ze)[:, None] * t[None, :]
    kk = np.clip(np.searchsorted(q, q[a] + L[:, None] * t[None, :]), 0, len(q) - 1)      # čvor trase pored uzorka
    dl = np.hypot(px - x[kk], py - y[kk]); dist = L[:, None] * t[None, :]
    zz = T.z(px, py)
    hit = np.isfinite(zz) & (zz > pz + 0.10) & (dl > float(par.get("teren_kolovoz", 6.0))) & (dist > 3.0) & (dist < L[:, None] - 3.0)
    w = np.where(hit.any(1))[0]
    return int(cand[w[0]]) if len(w) else None


def expected(A, par, Lfun=L_vp):
    """Očekivana (raspoloživa) preglednost: najduža zraka od oka vozača koju prepreka (ofset od ivice kolovoza) i niveleta dopuštaju."""
    n = len(A["q"]); st = max(1, int(round(par["korak_proracun"]))); q = A["q"]; rows = []
    Lmax = float(par["Lmax"])
    for a in range(0, n, st):
        Lr = Lfun(A, par, a); bmax = min(n - 1, int(np.searchsorted(q, q[a] + max(Lmax, Lr))))
        end = bmax == n - 1 and q[n - 1] - q[a] < max(Lmax, Lr) - 1e-6
        blocked = None
        if A["has_ob"] and bmax > a + 1:
            coarse = np.arange(a + 2, bmax + 1, 4); cb = _first_blocked(A, a, coarse, par)
            if cb is not None:
                fine = np.arange(max(a + 2, cb - 3), cb + 1); blocked = _first_blocked(A, a, fine, par) or cb
        tblk = None
        if par.get("_teren") is not None and bmax > a + 1:
            coarse = np.arange(a + 2, bmax + 1, 4); cb = _terr_first_blocked(A, par, a, coarse)
            if cb is not None:
                fine = np.arange(max(a + 2, cb - 3), cb + 1); tblk = _terr_first_blocked(A, par, a, fine) or cb
        if tblk is not None and (blocked is None or tblk < blocked): blocked = tblk; by_t = True
        else: by_t = False
        bh = bmax if blocked is None else max(a, blocked - 1)
        Dh = float(q[bh] - q[a])
        Dv = _vert(A, par, a, bmax) if bmax > a else 0.0           # vertikalna preglednost se računa nezavisno od prepreka (do najveće tražene dužine)
        D = min(Dh, Dv); b = int(np.searchsorted(q, q[a] + D)); b = min(b, bh)
        kc = None; ksd = 0                                 # dodirna tačka zrake i linije prepreke (čvor prepreke najbliži tetivi), strana (+1 desno / −1 lijevo)
        if A["has_ob"] and b > a + 1 and not by_t:
            ux, uy = A["xa"][b] - A["xa"][a], A["ya"][b] - A["ya"][a]; un = math.hypot(ux, uy) + 1e-12; ks = np.arange(a + 1, b); best = 1e18
            for ox, oy, sgn in ((A["obrxa"], A["obrya"], +1), (A["oblxa"], A["oblya"], -1)):
                px = ox[ks]; py = oy[ks]; fin = np.isfinite(px)
                if not fin.any(): continue
                cl = -sgn * (ux * (py - A["ya"][a]) - uy * (px - A["xa"][a])) / un           # udaljenost prepreke od tetive (>0: tetiva slobodna)
                cl = np.where(fin, cl, 1e18); j = int(np.argmin(cl))
                if cl[j] < best: best = float(cl[j]); kc = int(ks[j]); ksd = sgn
            if best > 1.5: kc = None                        # prepreka daleko od tetive – nije dodirna tačka
        lim = (_T("teren (usjek)") if by_t else "prepreka") if (blocked is not None and Dh <= Dv + 1e-9) else ("niveleta" if Dv < Dh - 1e-9 else (_T('kraj trase') if end else "Lmax"))
        short_end = (lim == _T('kraj trase')) and D < Lr - 1e-6
        okH = (Dh >= Lr - 1e-6) or (end and blocked is None); okV = (Dv >= Lr - 1e-6) or (end and Dv >= float(q[bmax] - q[a]) - 1e-6)
        rows.append(dict(i=a, s=float(A["s"][a]), q=float(q[a]), V=float(A["v"][a]), g=float(A["g"][a]), Lz=Lr, Dh=Dh, Dv=float(Dv), D=float(D), b=b, lim=lim, reg=bool(A["reg"][a] > 0.5) if "reg" in A else False,
                         trunc=short_end, ok=(D >= Lr - 1e-6) or short_end, kc=kc, ksd=ksd if kc is not None else 0, okH=bool(okH), okV=bool(okV)))
    return dict(rows=rows)


UZROCI = ("ograda uz ivicu", "ograda u razdjelnom pojasu", "betonska ograda", "most (vijenac / ograda)", "tunel / cut & cover", "kosina usjeka", "niveleta", "ostalo")


def uzrok(A, r):
    """Uzrok nedovoljne preglednosti u redu r (iz expected): vrsta prepreke na dodirnoj tački, kosina usjeka (TIN) ili niveleta."""
    lim = str(r.get("lim", ""))
    if r.get("okH", True) and not r.get("okV", True): return "niveleta"
    if lim == "niveleta": return "niveleta"
    if lim not in ("prepreka",): return "kosina usjeka" if "teren" in lim or "usjek" in lim else "ostalo"
    kc = r.get("kc"); sd = r.get("ksd", 0)
    if kc is None or not sd: return "ostalo"
    pre = "obr" if sd > 0 else "obl"; k = int(A.get(pre + "k", np.zeros(len(A["q"]), int))[kc]); m = int(A.get(pre + "m", np.zeros(len(A["q"]), int))[kc])
    if k == 4: return "tunel / cut & cover"
    if k == 3: return "most (vijenac / ograda)"
    if k == 2: return "betonska ograda"
    return "ograda u razdjelnom pojasu" if m else "ograda uz ivicu"


def v_dozv(D, g, par, V0):
    """Najveća brzina [km/h] (korak 5 km/h, najviše V0) za koju je zaustavna preglednost Pzp(V, nagib) ≤ raspoloživa D."""
    V = 5 * math.floor(V0 / 5.0)
    while V > 20 and lzn(V, g, par) + par["dodatak_L"] > D + 1e-6: V -= 5
    return V


def mjere(R, par):
    """Za svaku dionicu Pr < Pzp (očekivana preglednost, trag R): uzrok, radijus, potrebno pomjeranje prepreke ΔHSO = (Pzp² − Pr²)/(8R),
    potreban radijus R·(Pzp/Pr)² (prepreka ostaje), najveća brzina za koju je Pr ≥ Pzp. Plus sažetak dužina po uzroku."""
    A = R["A"]; ch = R.get("chain") or []; st = float(par["korak_proracun"])
    rows = sorted([r for r in R["avail"]["rows"] if not r["trunc"]] if "avail" in R else [r for r in R["rows"] if not r["trunc"]], key=lambda r: r["s"])
    sumL = {u: 0.0 for u in UZROCI}; tot = len(rows) * st; bad = 0
    for r in rows:
        if not r["ok"]: sumL[uzrok(A, r)] += st; bad += 1
    out = []
    for iv in intervals(rows, bad=True, dkey="D"):
        rr = [r for r in rows if iv["s0"] - 1e-6 <= r["s"] <= iv["s1"] + 1e-6 and not r["ok"]]
        if not rr: continue
        w = max(rr, key=lambda r: r["Lz"] - r["D"]); a = int(w["i"]); c = ch[int(A["ci"][a])] if ch else None
        Rr = None
        if c is not None:
            s0, s1 = sorted((w["s"], w["s"] + c.sg * w["Lz"]))
            Rs = [min(e["R0"], e["R1"]) for e in element_rows(c) if e["typ"] != "PRAVAC" and e["s1"] >= s0 and e["s0"] <= s1]
            Rs = [x for x in Rs if np.isfinite(x) and x > 0]
            Rr = min(Rs) if Rs else None
        uz = {}
        for r in rr: uz[uzrok(A, r)] = uz.get(uzrok(A, r), 0) + 1
        u = max(uz, key=uz.get); horiz = u not in ("niveleta",)
        dH = (w["Lz"] ** 2 - w["D"] ** 2) / (8 * Rr) if (Rr and horiz) else None
        Rq = Rr * (w["Lz"] / max(w["D"], 1.0)) ** 2 if (Rr and horiz) else None
        Vd = min(v_dozv(r["D"], r["g"], par, r["V"]) for r in rr)
        out.append(dict(s0=iv["s0"], s1=iv["s1"], L=len(rr) * st, Pr=w["D"], Pzp=w["Lz"], V=w["V"], uzrok=u, R=Rr, dHSO=dH, Rpotr=Rq, Vdoz=Vd))
    return dict(rows=out, duz=tot, duz_ok=tot - bad * st, po_uzroku=sumL)


def dminmax(rr):
    v = [r['D'] for r in rr if not r['trunc']] or [r['D'] for r in rr]
    return f"{min(v):.0f}–{max(v):.0f} m"


def intervals(rows, key="ok", bad=False, dkey="Dv"):
    """Spaja uzastopne stanice u raspone (po stacionaži)."""
    out = []; cur = None
    for r in rows:
        flag = (not r[key]) if bad else r[key]
        if flag:
            if cur is None: cur = dict(s0=r["s"], s1=r["s"], q0=r["q"], dmin=r[dkey], need=r["Lz"], V=r["V"])
            cur["s1"] = r["s"]; cur["dmin"] = min(cur["dmin"], r[dkey]); cur["need"] = max(cur["need"], r["Lz"])
        elif cur is not None: out.append(cur); cur = None
    if cur is not None: out.append(cur)
    return out


def make_par(cfg):
    par = dict(DEFAULTS)
    pc = cfg.get("preglednost") or {}
    par.update({k: v for k, v in pc.items() if k in DEFAULTS or k in ("grupa", "norma", "prepreke", "prepreke_zadano", "strane", "tipovi_prepreka", "zadani_tip", "ograda_otvorena")})
    on = (cfg.get("optika") or {}).get("norma") or pc.get("norma") or "BiH"; par["norma"] = "RS" if str(on).upper().startswith("RS") else "BiH"
    from . import norme as _nm
    par["_norma"] = _nm.get(cfg)
    if par["_norma"].kod != "MNE": par["h_oka"] = par["_norma"].h_oka            # druga norma: visina oka po normi (nadjačava se blokom 'norma_parametri')
    if par.get("h_oka") in (None, "", "auto"): par["h_oka"] = 1.10 if par["norma"] == "RS" else 1.0        # Pravilnik RS: h_oka = 1,10 m, nepokretna smetnja 0,10 m
    if par["norma"] == "RS" and str(par.get("h_prepreke")).strip().lower() in ("", "none", "auto", "tabela"): par["h_prepreke"] = 0.10
    par["h_auto"] = str(par.get("h_prepreke")).strip().lower() in ("", "none", "auto", "tabela", "0", "0.0")
    par["h2_vise"] = str(par.get("h2_varijanta", "nize")).lower().startswith("vi")
    if par["h_auto"]: par["h_prepreke"] = 0.10
    for k in ("dodatak_L", "ofset", "h_oka", "h_prepreke", "korak_proracun", "korak_crtez", "Lmax", "ivica_debljina"):
        par[k] = float(str(par[k]).replace(",", "."))
    par["L_zahtijevano"] = None            # zahtijevana preglednost je uvijek Vp preglednost (iz Vp i nagiba); fiksna dužina se više ne koristi
    st = par.get("strane") or ["desno", "lijevo"]
    par["strane"] = [SIDES[s] for s in (st if isinstance(st, (list, tuple)) else [st]) if s in SIDES]
    par["prepreke"] = [e for e in (par.get("prepreke") or []) if isinstance(e, dict)]
    par["prepreke_zadano"] = {k: v for k, v in (par.get("prepreke_zadano") or {}).items() if v not in (None, "")}
    par["h_pr"] = par["h_prepreke"]; par["ivice"] = bool(par["ivice"])
    par["tipovi_prepreka"] = {str(k): v for k, v in (par.get("tipovi_prepreka") or {}).items() if v not in (None, "")}
    par["zadani_tip"] = par.get("zadani_tip") or ""
    par["ima_prepreke"] = bool(par["prepreke"] or par["prepreke_zadano"] or (par["zadani_tip"] and par["zadani_tip"] in par["tipovi_prepreka"]))
    return par


def run(P, cases, fw, bw, cfg, log=print):
    """Vraća (par, out): out = dict(vp={trag: R}, zaht={..} ili None, ocek={..} ili None); trag = 'F_D', 'F_L', 'B_D', 'B_L'."""
    par = make_par(cfg); par["Vr"] = float(P.Vr); par["_norma"] = P.norma; out = dict(vp={}, zaht=None, ocek=None, vr={})
    out["zaht"] = {} if par["L_zahtijevano"] else None; out["_fixL"] = bool(par["L_zahtijevano"])
    tp = (cfg.get("preglednost") or {}).get("teren")
    if tp:
        from .teren import Teren
        par["_teren"] = Teren(tp, cell=float((cfg.get("preglednost") or {}).get("teren_celija", 1.0)), log=log)
        par["ima_prepreke"] = True
    if par["ima_prepreke"]: out["ocek"] = {}
    for tag, ch in (("F", fw), ("B", bw)):
        if not ch: continue
        for sd in par["strane"]:
            A = build_chain(ch, P, par, par["scenarij"], sd); key = f"{tag}_{sd}"
            def meta(R):
                R["A"] = A; R["chain"] = ch; R["tag"] = tag; R["side"] = sd; R["key"] = key; return R
            R = meta(analyse(A, par, L_vp)); R["deficits"] = intervals(R["rows"], bad=True); out["vp"][key] = R
            R["avail"] = expected(A, par, L_vp); R["defH"] = intervals(R["avail"]["rows"], key="okH", bad=True, dkey="Dh"); R["defV"] = intervals(R["avail"]["rows"], key="okV", bad=True, dkey="Dv")
            nm = _TF('smjer {0}, traka {1}', _T('stacionaže') if tag == 'F' else _T('suprotno stacionaži'), SIDE_NAME[sd])
            log(_TF('Preglednost Vp, {0}: Lz {1:.0f}–{2:.0f} m, slobodan prostor desno {3:.2f} m / lijevo {4:.2f} m, vertikalno nedovoljno na {5}, horizontalno (prepreke) na {6} mjesta', nm, min(r['Lz'] for r in R['rows']), max(r['Lz'] for r in R['rows']), R['mR'].max(), R['mL'].max(), len(R['defV']), len(R['defH']) if A['has_ob'] else '-'))
            Rv = meta(analyse(A, par, L_vr)); Rv["deficits"] = intervals(Rv["rows"], bad=True); out["vr"][key] = Rv
            Rv["avail"] = expected(A, par, L_vr); Rv["defH"] = intervals(Rv["avail"]["rows"], key="okH", bad=True, dkey="Dh"); Rv["defV"] = intervals(Rv["avail"]["rows"], key="okV", bad=True, dkey="Dv")
            log(_TF('Preglednost za Vr = {0:g} km/h, {1}: Pz {2:.0f}–{3:.0f} m, vertikalno nedovoljno na {4}, horizontalno (prepreke) na {5} mjesta', P.Vr, nm, min(r['Lz'] for r in Rv['rows']), max(r['Lz'] for r in Rv['rows']), len(Rv['defV']), len(Rv['defH']) if A['has_ob'] else '-'))
            if out["zaht"] is not None:
                Z = meta(analyse(A, par, L_zaht)); Z["deficits"] = intervals(Z["rows"], bad=True); out["zaht"][key] = Z
                Z["avail"] = expected(A, par, L_zaht); Z["defH"] = intervals(Z["avail"]["rows"], key="okH", bad=True, dkey="Dh"); Z["defV"] = intervals(Z["avail"]["rows"], key="okV", bad=True, dkey="Dv")
                log(_TF('Zahtijevana preglednost {0}, {1}: slobodan prostor desno {2:.2f} m / lijevo {3:.2f} m, vertikalno nedovoljno na {4}, horizontalno (prepreke) na {5} mjesta', ('L=%.0f m' % par['L_zahtijevano']) if par['L_zahtijevano'] else 'Pzp=f(Vp, nagib)', nm, Z['mR'].max(), Z['mL'].max(), len(Z['defV']), len(Z['defH']) if A['has_ob'] else '-'))
            if out["ocek"] is not None:
                Lf = L_zaht
                E = meta(expected(A, par, Lf)); E["deficits"] = intervals(E["rows"], bad=True, dkey="D"); out["ocek"][key] = E
                E["defH"] = intervals(E["rows"], key="okH", bad=True, dkey="Dh"); E["defV"] = intervals(E["rows"], key="okV", bad=True, dkey="Dv")
                rr = E["rows"]; log(_TF('Očekivana preglednost, {0}: raspoloživo {1}, nedovoljno na {2} mjesta', nm, dminmax(rr), len(E['deficits'])))
    return par, out


def element_table(cases, par):
    """Tabela elemenata trase po osovini/sekciji sa primijenjenim ofsetom prepreke (za izvještaj i GUI)."""
    rows = []; seen = set()
    for c in cases:
        key = (id(c.axis), c.SA, c.SB, c.role, c.sec["no"])
        if key in seen: continue
        seen.add(key)
        for e in element_rows(c):
            s = np.array([(max(e["s0"], c.SA) + min(e["s1"], c.SB)) / 2]); oR, oL = obstacle_offsets(c, par, s)
            rows.append(dict(sek=c.sec["no"], osovina=c.role, no=e["no"], typ=TIP_ZNAK[e["typ"]], s0=e["s0"], s1=e["s1"], R=e["R0"] if e["typ"] == "KRUZNI_LUK" else (e["R1"] if math.isinf(e["R0"]) else e["R0"]),
                             oR=float(oR[0]), oL=float(oL[0])))
    return rows


def openpyxl_col(c):
    from openpyxl.utils import get_column_letter
    return get_column_letter(c)


def write_xlsx(path, P, par, out, cases=None):
    """Tabele rezultata (vrijednosti, ne formule)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook(); ws = wb.active; ws.title = _T('Sažetak')
    B = Font(name="Arial", bold=True); F = Font(name="Arial"); fill = PatternFill("solid", fgColor="D9E2F3")
    def w(ws, r, c, v, f=F, fmt=None):
        x = ws.cell(r, c, _cell(v)); x.font = f
        if fmt: x.number_format = fmt
        return x
    nm = lambda R: _TF('{0}, traka {1}', _T('smjer rastuće stacionaže') if R['tag'] == 'F' else _T('suprotno smjeru stacionaže'), SIDE_NAME[R['side']])
    w(ws, 1, 1, _TF('PREGLEDNOST – {0}', P.projekat), B)
    w(ws, 2, 1, _T("Napomena: IZRAČUNATE VRIJEDNOSTI (nisu formule). Lz iz dijagrama 'Skraćena zaustavna preglednost (fT50 %)', očitanog iz slike (odstupanje ≈ 0,1 m)."))
    r = 4; w(ws, r, 1, "Parametri", B); r += 1
    for k, v in ((_T('Oko vozača iznad nivelete [m]'), par["h_oka"]), ("Predmet iznad nivelete [m]", _T('po Tabeli 29 (h2 = f(Vp))') if par["h_auto"] else par["h_prepreke"]), (_T('Podrazumijevana širina trake/2 – ofset [m]'), par["ofset"]),
                 (_T('Korak proračuna zraka [m]'), par["korak_proracun"]), (_T('Dodatak na zaustavnu dužinu Lz [m] (unosi korisnik)'), par["dodatak_L"]), (_T('Zahtijevana dužina zrake L [m] (unosi korisnik)'), par["L_zahtijevano"] or "nije zadana"), (_T('Najveća tražena dužina zrake (očekivana) [m]'), par["Lmax"]),
                 (_T('Strane osovine'), ", ".join(SIDE_NAME[s] for s in par["strane"])),
                 (_T('Zadani tip prepreke (sve krivine)'), par["zadani_tip"] or "-")) + tuple((_TF("Tip prepreke '{0}': ofset od ivice kolovoza [m]", k), v) for k, v in par["tipovi_prepreka"].items()):
        if isinstance(v, dict): v = f"vani {v.get('vani')} / razdjelni {v.get('razdjelni')}"
        w(ws, r, 1, k); w(ws, r, 2, v); r += 1
    r += 1
    if cases:
        w(ws, r, 1, _T('Poprečni profil i ofsete po slučaju (ofset u smjeru vožnje; ivice u smjeru stacionaže)'), B); r += 1
        for c in cases:
            pr = case_prof(c, par)
            w(ws, r, 1, _TF('{0}  {1}:  trake desno {2} (ivica {3:.2f} m), lijevo {4} (ivica {5:.2f} m);  osovina kolovoza {6:.2f} m od osovine puta; ofset oka desno {7:.2f} m, lijevo {8:.2f} m', c.key, c.short, pr['tR'], pr['eR'], pr['tL'], pr['eL'], pr['hC'], pr['dDR'], pr['dDL']) + (f"; razdjelni pojas: pola {pr['gR']:.2f} / {pr['gL']:.2f} m" if pr['gR'] or pr['gL'] else "")); r += 1
        r += 1
    def block(title, dd, expd=False):
        nonlocal r
        w(ws, r, 1, title, B); r += 1
        for R in dd.values():
            rows = R["rows"]; w(ws, r, 1, nm(R), B); r += 1
            if expd:
                items = ((_T('Potrebna dužina min / max [m]'), f"{min(x['Lz'] for x in rows):.0f} / {max(x['Lz'] for x in rows):.0f}"), (_T('Raspoloživa preglednost min / max [m] (bez zraka koje izlaze van trase)'), dminmax(rows).replace("–", " / ").replace(" m", "")),
                         (_T('Mjesta sa nedovoljnom preglednošću'), len(R["deficits"])))
            else:
                items = (("Lz min / max [m]", f"{min(x['Lz'] for x in rows):.0f} / {max(x['Lz'] for x in rows):.0f}"), (_T('Najveći potreban slobodni prostor desno od osovine trake [m]'), round(float(R['mR'].max()), 2)),
                         (_T('Najveći potreban slobodni prostor lijevo od osovine trake [m]'), round(float(R['mL'].max()), 2)), (_T('Mjesta sa nedovoljnom vertikalnom preglednošću'), len(R["deficits"])))
            for k, v in items: w(ws, r, 1, k); w(ws, r, 2, v); r += 1
            hasob = R["A"]["has_ob"]
            for lab, key in ((_T('HORIZONTALNA preglednost (prepreke)'), "defH"), (_T('VERTIKALNA preglednost (niveleta)'), "defV")):
                if key == "defH" and not hasob: w(ws, r, 1, _T('Horizontalna preglednost (prepreke): prepreke nisu zadane')); r += 1; continue
                w(ws, r, 1, _TF('{0}: nedovoljno na {1} mjesta', lab, len(R[key])) + (_T(' – zadovoljava na cijeloj dužini') if not R[key] else ""), B); r += 1
                for b in R[key]:
                    w(ws, r, 1, _TF('   st. {0:.0f} – {1:.0f}: raspoloživo min {2:.0f} m < potrebno {3:.0f} m (Vp {4:.0f} km/h)', b['s0'], b['s1'], b['dmin'], b['need'], b['V'])); r += 1
            if not expd:
                w(ws, r, 1, "Lokalni maksimumi potrebnog slobodnog prostora (≥ 1,0 m, razmak ≥ 150 m)", B); r += 1
                for c, h in enumerate([_T('Stacionaža [m]'), "Strana", _T('m od osovine trake [m]')], 1): w(ws, r, c, h, B).fill = fill
                r += 1; A = R["A"]
                for side, mm in (("desno", R["mR"]), ("lijevo", R["mL"])):
                    taken = []
                    for k in np.argsort(-mm):
                        if mm[k] < 1.0: break
                        if all(abs(A["q"][k] - A["q"][t]) > 150 for t in taken):
                            taken.append(k); w(ws, r, 1, round(float(A["s"][k]), 1)); w(ws, r, 2, side); w(ws, r, 3, round(float(mm[k]), 2)); r += 1
            r += 1
    block(_T('1. PREGLEDNOST NA OSNOVU Vp (V85)'), out["vp"])
    if out.get("zaht"): block(_T('2. ZAHTIJEVANA PREGLEDNOST, ') + (f"L = {par['L_zahtijevano']:.0f} m" if par["L_zahtijevano"] else _T('Pzp = f(Vp, nagib)')), out["zaht"])
    if out.get("ocek"): block(_T('3. OČEKIVANA (RASPOLOŽIVA) PREGLEDNOST – prepreke prema unesenim ofsetima od ivice kolovoza'), out["ocek"], True)
    ws.column_dimensions["A"].width = 100; ws.column_dimensions["B"].width = 18; ws.column_dimensions["C"].width = 24
    def sheet(name, R, kind):
        t = wb.create_sheet(name[:31]); A = R["A"]
        if kind == "e":
            hd = [_T('Stacionaža [m]'), "Put trake q [m]", "Vp [km/h]", _T('Nagib [%]'), "Potrebno [m]", _T('Raspoloživo – horizontalno [m]'), _T('Raspoloživo – vertikalno [m]'), _T('Raspoloživa preglednost [m]'), _T('Ograničava'), "Zadovoljava", "Horizontalno zadovoljava", "Vertikalno zadovoljava"]
        else:
            hd = [_T('Stacionaža [m]'), "Put trake q [m]", "Vp [km/h]", _T('Nagib u smjeru vožnje [%]'), "Potrebno L [m]", _T('Dužina zrake [m]'), _T('Vertikalna raspoloživa [m]'), "Vertikalno", "Slobodni prostor desno [m]", "Slobodni prostor lijevo [m]", _T('Zraka završava van trase'),
                  _T('Horizontalno raspoloživo – prepreke [m]'), _T('Vertikalno raspoloživo – niveleta [m]'), _T('Raspoloživo ukupno [m]'), _T('Ograničava'), "Horizontalno zadovoljava", "Vertikalno zadovoljava"]
        for c, h in enumerate(hd, 1):
            x = w(t, 1, c, h, B); x.fill = fill; x.alignment = Alignment(wrap_text=True, horizontal="center")
        t.row_dimensions[1].height = 45
        for i, x in enumerate(R["rows"], 2):
            if kind == "e": vals = [x["s"], x["q"], x["V"], x["g"], x["Lz"], x["Dh"], x["Dv"], x["D"], x["lim"], "da" if x["ok"] else "NE", "da" if x["okH"] else "NE", "da" if x["okV"] else "NE"]; nf = (1, 2, 4, 5, 6, 7, 8)
            else:
                vals = [x["s"], x["q"], x["V"], x["g"], x["Lz"], x["Lx"], x["Dv"], "da" if x["ok"] else "NE", float(R["mR"][x["i"]]), float(R["mL"][x["i"]]), "da" if x["trunc"] else ""]; nf = (1, 2, 4, 5, 6, 7, 9, 10, 12, 13, 14)
                av = R["avail"]["rows"][i - 2] if R.get("avail") else None
                if av: vals += [av["Dh"] if R["A"]["has_ob"] else None, av["Dv"], av["D"], av["lim"], ("da" if av["okH"] else "NE") if R["A"]["has_ob"] else "-", "da" if av["okV"] else "NE"]
            for c, v in enumerate(vals, 1): w(t, i, c, v, F, "0.00" if c in nf else ("0.0" if c == 3 else None))
        for c in range(1, 18): t.column_dimensions[openpyxl_col(c)].width = 16
        t.freeze_panes = "A2"
    for key, R in out["vp"].items(): sheet(f"Vp_{key}", R, "z")
    for key, R in (out.get("zaht") or {}).items(): sheet(f"Zahtijevana_{key}", R, "z")
    for key, R in (out.get("ocek") or {}).items(): sheet(f"Ocekivana_{key}", R, "e")
    if cases and par["ima_prepreke"]:
        t = wb.create_sheet("Elementi_prepreke")
        for c, h in enumerate(["Sekcija", _T('Osovina'), "Element br.", "Vrsta", _T('Od [m]'), _T('Do [m]'), "R [m]", _T('Ofset prepreke od ivice – desno [m]'), _T('Ofset prepreke od ivice – lijevo [m]')], 1):
            x = w(t, 1, c, h, B); x.fill = fill; x.alignment = Alignment(wrap_text=True, horizontal="center")
        t.row_dimensions[1].height = 45
        for i, e in enumerate(element_table(cases, par), 2):
            for c, v in enumerate([e["sek"], e['osovina'], e["no"], e["typ"], e["s0"], e["s1"], None if math.isinf(e["R"]) else e["R"], None if math.isnan(e["oR"]) else e["oR"], None if math.isnan(e["oL"]) else e["oL"]], 1): w(t, i, c, v)
        for c in range(1, 10): t.column_dimensions[chr(64 + c)].width = 16
    wb.save(path)
