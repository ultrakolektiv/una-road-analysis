"""Profili normi (projektne smjernice po zemljama) za vangradske puteve.

Svaka norma daje sve normativne veličine koje koriste proračun brzine (vozno-dinamička analiza), preglednost (optička analiza)
i provjere elemenata trase:
  - kategorije puteva i raspon brzina, osnovnu (projektnu / referentnu) brzinu kategorije,
  - projektnu brzinu iz radijusa vp_R(R) i iz podužnog nagiba vp_G(g), gornju granicu v_cap(Vr),
  - kinematiku profila (ubrzanje / usporenje između elemenata) ili konstantnu brzinu dionice,
  - zaustavnu preglednost Pz(V, nagib), visinu oka i predmeta, položaj oka u traci,
  - Rmin, poprečni nagib q(R), prelaznice (A min), vertikalne radijuse, najveći podužni nagib, kriterije konzistentnosti.

Uz svaku normu stoje izvori i oznaka 'provjereno' po grupi vrijednosti: True = vrijednost preuzeta iz originalnog teksta propisa
(ili zvanične publikacije koja ga doslovno prenosi); False = sekundarni izvor ili tumačenje – treba je potvrditi u originalu.
Korisnik u projektu bira normu ('norma') i kategoriju puta ('kategorija'); vrijednosti se mogu nadjačati blokom 'norma_parametri'.
"""
import math
import numpy as np


def _ip(x, X, Y):
    return float(np.interp(x, X, Y))


def _solve_v(R, f_of_v, q, vlo=20.0, vhi=160.0):
    """Brzina V [km/h] iz ravnoteže u krivini R = V² / (127·(q + f(V))) (q u decimalnom obliku); bisekcija."""
    if R <= 0: return vhi
    g = lambda V: V * V / (127.0 * R) - (q + f_of_v(V))
    if g(vhi) <= 0: return vhi
    if g(vlo) > 0: return vlo
    for _ in range(60):
        m = 0.5 * (vlo + vhi)
        if g(m) > 0: vhi = m
        else: vlo = m
    return 0.5 * (vlo + vhi)


GRUPE = ("brzina", "Pz", "visine", "Rmin", "q", "A", "Rv", "i_max", "konz")
GRUPE_NAZIV = dict(brzina="projektna brzina", Pz="zaustavna preglednost", visine="visina oka i predmeta", Rmin="najmanji radijus",
                   q="poprečni nagib", A="prelaznice", Rv="vertikalni radijusi", i_max="najveći podužni nagib", konz="konzistentnost")


class Norma:
    kod = "?"
    naziv = ""
    kratko = ""
    zemlja = ""
    izvori = []
    kategorije = {}
    kategorija_def = None
    kinematika = False                   # True: profil s ubrzanjem/usporenjem između elemenata (a, d); False: brzina se mijenja na granici elementa
    a = d = 0.8
    dodatak = 0.0                        # v_cap(Vr) = Vr + dodatak
    h_oka = 1.0
    h_predmet = 0.0
    dodatak_L = 0.0
    oko = ("sredina", None)              # položaj oka u traci: ('sredina', None) = sredina vozne trake; ('od_lijeve_ivice', 1.5) = 1,5 m od lijeve ivice trake
    provjereno = {}
    napomene = []
    pojam_brzine = "projektna brzina"    # kako norma zove mjerodavnu brzinu
    q_min = 2.5
    q_max = 7.0

    def __init__(self, kat=None, over=None, **kw):
        self.kat = kat if kat in self.kategorije else self.kategorija_def
        self.over = dict(over or {})
        for k, v in self.over.items():                                   # nadjačavanje skalarnih vrijednosti iz projekta
            if hasattr(self, k) and not callable(getattr(self, k)) and v not in (None, ""): setattr(self, k, v)

    @property
    def K(self):
        return self.kategorije.get(self.kat) or {}

    def Vr_def(self):
        """Osnovna brzina kategorije (predlog za polje Vr u projektu)."""
        return float(self.K.get("V", 100))

    # ---------------------------------------------------------------- brzina
    def v_cap(self, Vr):
        return Vr + self.dodatak

    def vp_R(self, R):
        raise NotImplementedError

    def vp_G(self, g):
        return 1e9

    # ---------------------------------------------------------------- preglednost
    def Pz(self, V, g):
        raise NotImplementedError

    def h_pred(self, V, vis=False):
        return self.h_predmet

    # ---------------------------------------------------------------- elementi trase
    def R_of_V(self, V):
        """Radijus pri kojem je vp_R(R) = V (inverzija odnosa brzina–radijus; za tabelu u proračunu i Excelu)."""
        lo, hi = 5.0, 50000.0
        for _ in range(70):
            m = math.sqrt(lo * hi)
            if self.vp_R(m) >= V: hi = m
            else: lo = m
        return hi

    def tabela_VR(self, V0=30, V1=150, dv=2.5):
        """Gusta tabela (V, R) iz odnosa vp_R – koristi je proračun profila i Excel (linearna interpolacija kao kod tabele Priloga 2)."""
        Vs = [v for v in np.arange(V0, V1 + 1e-9, dv)]
        Rs = [self.R_of_V(v) for v in Vs]
        out = [(float(v), float(r)) for v, r in zip(Vs, Rs)]
        res = []
        for v, r in out:                                                 # strogo rastući R; bez tačaka na granici pretrage (norma tamo ne definiše odnos)
            if r <= 5.001 or r >= 49999 or (res and r <= res[-1][1] + 1e-6): continue
            res.append((round(v, 3), round(r, 3)))
        return [v for v, _ in res], [r for _, r in res]

    def Rmin(self, V):
        lo, hi = 5.0, 20000.0
        for _ in range(60):
            m = math.sqrt(lo * hi)
            if self.vp_R(m) >= V: hi = m
            else: lo = m
        return hi

    def q_potr(self, R, V):
        return None

    def A_min(self, R, V, B=3.5, dq=None):
        return None

    def A_max(self, R, V):
        return None

    def Rv_konv(self, V):
        return None

    def Rv_konk(self, V):
        return None

    def i_max(self, V):
        return None

    def konzistentnost(self, elems):
        return []

    # ---------------------------------------------------------------- opisi
    def opis(self):
        return dict(kod=self.kod, naziv=self.naziv, kratko=self.kratko, zemlja=self.zemlja, kategorija=self.kat,
                    kat_naziv=self.K.get("naziv", ""), izvori=list(self.izvori), provjereno=dict(self.provjereno), napomene=list(self.napomene))

    def neprovjereno(self):
        return [GRUPE_NAZIV[g] for g in GRUPE if self.provjereno.get(g) is False]


# ============================================================================ Crna Gora / BiH / Srbija (dosadašnji model)
_MNE_V = [40, 50, 60, 70, 80, 90, 100, 110, 120, 130]
_MNE_R = [43.4, 75.7, 118.1, 175.4, 252.0, 335.7, 437.4, 560.5, 667.0, 782.8]
_MNE_FT = [0.44, 0.41, 0.38, 0.36, 0.34, 0.32, 0.30, 0.29, 0.28, 0.27]
_MNE_FR = [0.22, 0.19, 0.17, 0.15, 0.13, 0.12, 0.11, 0.10, 0.10, 0.10]
_MNE_IN = [-10, -8, -7, -5, 4, 4.1, 6, 8, 10]
_MNE_VIN = [70, 90, 100, 130, 130, 120, 100, 75, 50]


class MNE(Norma):
    kod = "MNE"
    naziv = "Pravilnik o uslovima koje sa aspekta bezbjednosti saobraćaja moraju da ispunjavaju putni objekti (Prilog 2) i Smjernice za projektovanje puteva"
    kratko = "Pravilnik / Smjernice (MNE, BiH, SRB)"
    zemlja = "Crna Gora / BiH / Srbija"
    izvori = ["Pravilnik o uslovima koje sa aspekta bezbjednosti saobraćaja moraju da ispunjavaju putni objekti – Prilog 2 (slike 3-07, 3-08, 3-09, 3-10; tabele 3-04, 3-05, 4-01)",
              "Smjernice za projektovanje, građenje, održavanje i upravljanje cestama (BiH), Crtež 52, Tabela 29"]
    kategorije = {"A": dict(naziv="autoput / brza cesta", V=100), "B": dict(naziv="vangradski put", V=80)}
    kategorija_def = "A"
    kinematika = True
    a = d = 1 / (0.1 * 3.6 ** 2)         # slika 3-09: L = 0,1·Vsr·ΔV ⇒ a = d = 0,7716 m/s²
    dodatak = 20.0
    h_oka = 1.0
    provjereno = dict(brzina=True, Pz=True, visine=True, Rmin=True, q=True)
    pojam_brzine = "projektna brzina Vp (V85)"
    Vr_tab, Rmin_tab, fT, fR, iN_tab, ViN_tab = _MNE_V, _MNE_R, _MNE_FT, _MNE_FR, _MNE_IN, _MNE_VIN

    def __init__(self, kat=None, over=None, dodatak=20.0, maxVr_tab=None, obrazac_puta=True, a=0.8, d=0.8, tabele=None, **kw):
        super().__init__(kat, over)
        self.dodatak, self.maxVr_tab = dodatak, maxVr_tab
        if not obrazac_puta: self.a, self.d = a, d
        for k, v in (tabele or {}).items():                         # tabele iz projekta (korisnik ih može mijenjati u GUI-ju)
            if v: setattr(self, k, list(v))

    def v_cap(self, Vr):
        m = Vr + self.dodatak
        if self.maxVr_tab not in (None, "", 0): m = min(m, float(self.maxVr_tab))
        return m

    def vp_R(self, R):
        return _ip(R, self.Rmin_tab, self.Vr_tab)

    def vp_G(self, g):
        return _ip(g, self.iN_tab, self.ViN_tab)

    def Pz(self, V, g):
        from .preglednost import lz
        return lz(V, g)

    def h_pred(self, V, vis=False):
        from .preglednost import h2_of
        return h2_of(V, vis)

    def Rmin(self, V):
        return _ip(V, self.Vr_tab, self.Rmin_tab)

    def fR_v(self, V):
        return _ip(V, self.Vr_tab, self.fR)

    def q_potr(self, R, V):
        return min(7.0, max(2.5, 7 * (self.Rmin(V) / R) ** 0.74))


# ============================================================================ Italija – DM 5/11/2001
_IT_FT_V = [40, 60, 70, 80, 90, 100, 120, 140]
_IT_FT = [0.21, 0.17, 0.147, 0.13, 0.118, 0.11, 0.10, 0.09]      # § 5.2.4, strade extraurbane (A, B, C, F); 70 i 90 km/h iz tabele Rmin (B: 0,147; A: 0,118)
_IT_FL_A_V = [80, 100, 120, 140]; _IT_FL_A = [0.44, 0.40, 0.36, 0.34]                      # § 5.1.2, autostrade
_IT_FL_V = [25, 40, 60, 80, 100, 120]; _IT_FL = [0.45, 0.43, 0.35, 0.30, 0.25, 0.21]       # § 5.1.2, altre strade


class IT(Norma):
    kod = "IT"
    naziv = "D.M. 5 novembre 2001 n. 6792 – Norme funzionali e geometriche per la costruzione delle strade"
    kratko = "DM 5/11/2001 (Italija)"
    zemlja = "Italija"
    izvori = ["D.M. Infrastrutture e Trasporti 5/11/2001 n. 6792, G.U. n. 3 del 4/1/2002 – §§ 3.4, 5.1.2, 5.2.2–5.2.5, 5.3, 5.4"]
    kategorije = {"A": dict(naziv="A – autostrada (extraurbana)", Vmin=90, V=140, imax=5.0, fl="A"),
                  "B": dict(naziv="B – strada extraurbana principale", Vmin=70, V=120, imax=6.0),
                  "C": dict(naziv="C – strada extraurbana secondaria", Vmin=60, V=100, imax=7.0),
                  "F": dict(naziv="F – strada locale extraurbana", Vmin=40, V=100, imax=10.0)}
    kategorija_def = "A"
    kinematika = True
    a = d = 0.8                                  # § 5.4: accelerazione / decelerazione 0,8 m/s²
    h_oka, h_predmet = 1.10, 0.10                # § 5.1.2 / 5.3.3
    q_max = 7.0
    pojam_brzine = "velocità di progetto Vp"
    provjereno = dict(brzina=True, Pz=True, visine=True, Rmin=True, q=False, A=True, Rv=True, i_max=True, konz=True)
    napomene = ["Poprečni nagib između R* i R2,5 (abak, sl. 5.2.4.a) aproksimiran je linearno po zakrivljenosti 1/R; R2,5 potvrditi na abaku.",
                "Aerodinamički otpor u zaustavnoj dužini: ρ = 1,15 kg/m³, Cx = 0,35, S = 2,1 m², m = 1250 kg (§ 5.1.2).",
                "Podužni nagib ne utiče na projektnu brzinu (§ 5.4)."]

    def Vr_def(self):
        return float(self.K.get("V", 140))

    def ft(self, V):
        return _ip(V, _IT_FT_V, _IT_FT)

    def vp_R(self, R):
        return _solve_v(R, self.ft, self.q_max / 100)

    def Rstar(self):
        V = self.K.get("V", 140); return V * V / (127 * (self.q_max / 100 + self.ft(V)))

    def R25(self):
        if "R25" in self.over: return float(self.over["R25"])
        V = self.K.get("V", 140); return V * V / (127 * (0.025 + 0.57 * self.ft(V)))     # orijentaciono (abak 5.2.4.a)

    def fl(self, V):
        return _ip(V, _IT_FL_A_V, _IT_FL_A) if self.K.get("fl") == "A" else _ip(V, _IT_FL_V, _IT_FL)

    def Pz(self, V, g):
        tau = 2.8 - 0.01 * V; rho, Cx, S, m = 1.15, 0.35, 2.1, 1250.0
        D1 = V / 3.6 * tau; n = 60; D2 = 0.0; Vs = np.linspace(V, 0.0, n + 1)
        for v0, v1 in zip(Vs[:-1], Vs[1:]):
            vm = 0.5 * (v0 + v1); u = vm / 3.6
            dec = 9.81 * (self.fl(vm) + g / 100.0) + 0.5 * rho * Cx * S * u * u / m
            D2 += u * ((v0 - v1) / 3.6) / max(dec, 0.5)
        return D1 + D2

    def Rmin(self, V):
        return V * V / (127 * (self.q_max / 100 + self.ft(V)))

    def q_potr(self, R, V):
        Rs, R2 = self.Rstar(), self.R25()
        if R <= Rs: return self.q_max
        if R >= R2: return 2.5
        t = (1 / Rs - 1 / R) / (1 / Rs - 1 / R2)
        return self.q_max + (2.5 - self.q_max) * t

    def A_min(self, R, V, B=3.5, dq=None):
        dq = (self.q_potr(R, V) + 2.5) if dq is None else dq            # rotacija iz −2,5 % (pravac) do q
        a1 = 0.021 * V * V                                               # kriterij 1 (contraccolpo)
        dimax = 18.0 * B / V                                             # kriterij 2: Δi_max = 18·Bi/V [%]
        a2 = math.sqrt(R / dimax * 100 * B * dq / 100)
        return max(a1, a2, R / 3.0)                                      # kriterij 3: A ≥ R/3

    def A_max(self, R, V):
        return R

    def Rv_konv(self, V):
        D = self.Pz(V, 0.0); h1, h2 = self.h_oka, self.h_predmet
        return D * D / (2 * (h1 + h2 + 2 * math.sqrt(h1 * h2)))

    def Rv_konk(self, V):
        D = self.Pz(V, 0.0); h, th = 0.5, math.radians(1.0)
        return D * D / (2 * (h + D * math.sin(th)))

    def i_max(self, V):
        return self.K.get("imax")

    def konzistentnost(self, elems):
        Vmax = self.K.get("V", 140); lim1 = 10 if Vmax >= 100 else 5; out = []
        prev = None
        for i, e in enumerate(elems):
            if e["kind"] != "K": continue
            if prev is None:
                d = Vmax - e["V"]
                if d > 1e-6: out.append(dict(i=i, opis=f"pravac (Vp,max = {Vmax:.0f}) → krivina R = {e['R']:.0f} m: ΔVp = {d:.1f} km/h (≤ {lim1})", ok=d <= lim1 + 1e-6))
            else:
                d = abs(prev["V"] - e["V"])
                out.append(dict(i=i, opis=f"krivina R = {prev['R']:.0f} m → R = {e['R']:.0f} m: ΔVp = {d:.1f} km/h (≤ 20)", ok=d <= 20 + 1e-6))
            prev = e
        return out


# ============================================================================ Španija – Norma 3.1-IC (2016)
_ES_V = [40, 50, 60, 70, 80, 90, 100, 110, 120, 130, 140]
_ES_FL = [0.432, 0.411, 0.390, 0.369, 0.348, 0.334, 0.320, 0.306, 0.291, 0.277, 0.263]     # Tabla 3.1
_ES_FT = [0.180, 0.166, 0.151, 0.137, 0.122, 0.113, 0.104, 0.096, 0.087, 0.078, 0.069]     # Tabla 4.3
_ES_KV = {140: (22000, 10300), 130: (16000, 8600), 120: (11000, 7100), 110: (7600, 5900), 100: (5200, 4800), 90: (3500, 3800),
          80: (2300, 3000), 70: (1400, 2300), 60: (800, 1650), 50: (450, 1160), 40: (250, 760)}       # Tabla 5.3, parada (convexo, cóncavo)


def _es_kat():
    k = {}
    for v in (140, 130, 120, 110, 100, 90, 80):
        k[f"A-{v}"] = dict(naziv=f"A-{v} – autopista / autovía", V=v, tip="A", grupo=1 if v >= 130 else 2,
                           imax=4.0 if v >= 100 else 5.0)
    for v in (100, 90, 80, 70, 60, 50, 40):
        k[f"C-{v}"] = dict(naziv=f"C-{v} – carretera convencional / multicarril", V=v, tip="C", grupo=2 if v >= 100 else 3,
                           imax={100: 4.0, 90: 5.0, 80: 5.0, 70: 6.0, 60: 6.0, 50: 7.0, 40: 7.0}[v])
    return k


class ES(Norma):
    kod = "ES"
    naziv = "Norma 3.1-IC Trazado, de la Instrucción de Carreteras (Orden FOM/273/2016)"
    kratko = "3.1-IC 2016 (Španija)"
    zemlja = "Španija"
    izvori = ["Orden FOM/273/2016, BOE núm. 55, 4/3/2016 – Norma 3.1-IC Trazado: § 3.2 (Tabla 3.1), § 4.3 (Tablas 4.3–4.5), § 4.4.3, § 4.5–4.6, § 5.2 (Tablas 5.1–5.3)"]
    kategorije = _es_kat()
    kategorija_def = "A-120"
    kinematika = False
    h_oka, h_predmet = 1.10, 0.50                # § 3.2: punto de vista 1,10 m; obstáculo 50 cm
    oko = ("od_lijeve_ivice", 1.50)              # 1,50 m od lijeve ivice svake trake
    q_max = 8.0
    pojam_brzine = "velocidad de proyecto Vp / velocidad específica Ve"
    provjereno = dict(brzina=True, Pz=True, visine=True, Rmin=True, q=True, A=True, Rv=True, i_max=True, konz=False)
    napomene = ["Brzina dionice je Vp klase puta; na krivini s R < Rmin(Vp) mjerodavna je specifična brzina Ve (V² = 127·R·(ft + p/100), p iz Tabele 4.5).",
                "Oko vozača 1,10 m, 1,50 m od lijeve ivice trake; prepreka 0,50 m (§ 3.2).",
                "Tabla 4.7 (odnos uzastopnih radijusa) i model V85 za konzistentnost nisu uneseni."]

    def __init__(self, kat=None, over=None, **kw):
        super().__init__(kat, over, **kw)
        self.q_max = 8.0 if self.K.get("grupo", 2) <= 2 else 7.0

    def ft(self, V):
        return _ip(V, _ES_V, _ES_FT)

    def p_R(self, R):
        """Peralte [%] iz Tabele 4.5 po grupi."""
        g = self.K.get("grupo", 2)
        if g == 1:
            if R <= 1050: return 8.0
            if R <= 5000: return 8 - 7.96 * (1 - 1050 / R) ** 1.2
            return 2.0 if R < 7500 else 2.0
        if g == 2:
            if R <= 700: return 8.0
            if R <= 5000: return 8 - 7.3 * (1 - 700 / R) ** 1.3
            return 2.0
        if R <= 350: return 7.0
        if R <= 2500: return 7 - 6.65 * (1 - 350 / R) ** 1.9
        return 2.0

    def vp_R(self, R):
        return _solve_v(R, self.ft, self.p_R(R) / 100)

    _RMIN = {1: {140: 1050, 130: 850}, 2: {120: 700, 110: 550, 100: 450, 90: 350, 80: 250},
             3: {90: 350, 80: 265, 70: 190, 60: 130, 50: 85, 40: 50}}            # Tabla 4.4

    def Rmin(self, V):
        t = self._RMIN.get(self.K.get("grupo", 2)) or {}
        if V in t: return float(t[V])
        return super().Rmin(V)

    def Pz(self, V, g):
        return V * 2.0 / 3.6 + V * V / (254 * (_ip(V, _ES_V, _ES_FL) + g / 100.0))

    def q_potr(self, R, V):
        return self.p_R(R)

    def A_min(self, R, V, B=3.5, dq=None):
        Ve = min(V, self.vp_R(R)); p = self.p_R(R)
        J = 0.5 if Ve < 80 else 0.4
        L1 = Ve / (46.656 * J) * (Ve * Ve / R - 1.27 * p)               # § 4.4.3.2, variación de aceleración centrífuga
        dip = 0.86 - 0.004 * self.K.get("V", Ve)                       # ∇ip – gradijent promjene poprečnog nagiba (§ 4.4.3.2)
        nl, k = (2, 0.75) if self.K.get("tip") == "A" else (1, 1.0)    # broj traka koje se rotiraju i faktor k
        L2 = (max(p - 2.0, 0.0) if dq is None else dq) / max(dip, 0.1) * (B * nl) * k     # druga faza: 2 % → p na dužini prelaznice
        L3 = R / 9.0 if R >= 972 else math.sqrt(24 * R * 0.5)            # percepción visual: Δθ ≥ 1/18 rad ili retranqueo ≥ 0,5 m
        L = max(L1, L2, L3, 0.0)
        return math.sqrt(R * L)

    def Rv_konv(self, V):
        return _ip(V, sorted(_ES_KV), [_ES_KV[v][0] for v in sorted(_ES_KV)])

    def Rv_konk(self, V):
        return _ip(V, sorted(_ES_KV), [_ES_KV[v][1] for v in sorted(_ES_KV)])

    def i_max(self, V):
        return self.K.get("imax")


# ============================================================================ Holandija – ROA / NOA (Rijkswaterstaat), CROW
_NL_V = [50, 80, 100, 120]
_NL_PRT = [1.5, 2.0, 2.25, 2.5]                  # reactietijd [s] (ROA / NOA)
_NL_FLG = [0.48, 0.41, 0.36, 0.32]               # langswrijving
_NL_RV_V = [50, 80, 100, 120]
_NL_RV_BOL = [300, 1800, 4700, 11000]            # bolle boog – stopzicht
_NL_RV_HOL = [200, 500, 850, 1200]               # holle boog – comfort (a ≤ 1 m/s²)
_NL_A = [60, 115, 205, 270]                      # min. clothoïdeparameter (comfort)
_NL_R5 = {120: 747, 110: 584, 100: 452, 90: 344, 80: 256, 60: 129, 50: 85, 30: 28}           # min. boogstraal bij 5 % verkanting


class NL(Norma):
    kod = "NL"
    naziv = "Richtlijn Ontwerp Autosnelwegen (ROA, Rijkswaterstaat) / CROW Handboek wegontwerp"
    kratko = "ROA / CROW (Holandija)"
    zemlja = "Holandija"
    izvori = ["Rijkswaterstaat – Richtlijn Ontwerp Autosnelwegen (ROA 2019) / Nieuwe Ontwerprichtlijn Autosnelwegen (NOA)",
              "TU Delft, CTB1420 Wegontwerp, deel 3: Geometrisch wegontwerp (tabele 2.5, 2.6, 3.1, 3.3, 3.4, 3.7, 3.8) – prenosi ROA/NOA i CROW"]
    kategorije = {"AS": dict(naziv="autosnelweg (nationale stroomweg)", V=120, imax=3.0),
                  "RS": dict(naziv="regionale stroomweg (autoweg)", V=100, imax=4.0),
                  "GOW": dict(naziv="gebiedsontsluitingsweg", V=80, imax=5.0),
                  "ETW": dict(naziv="erftoegangsweg (buiten bebouwde kom)", V=60, imax=7.0)}
    kategorija_def = "AS"
    kinematika = False
    h_oka, h_predmet = 1.10, 0.50                # stopzicht: ooghoogte 1,10 m, objecthoogte 0,50 m (achterlicht)
    q_max = 5.0
    pojam_brzine = "ontwerpsnelheid"
    provjereno = dict(brzina=True, Pz=True, visine=True, Rmin=True, q=True, A=True, Rv=True, i_max=False, konz=False)
    napomene = ["Brzina dionice je ontwerpsnelheid kategorije (autosnelweg 120 km/h); krivina s R < Rmin daje nižu brzinu iz iste tabele.",
                "Vrijednosti preuzete iz TU Delft materijala koji prenosi ROA/NOA; najveće nagibe potvrditi u ROA 2019."]

    def f(self, V):
        Vs = sorted(_NL_R5); return _ip(V, Vs, [v * v / (127 * _NL_R5[v]) - 0.05 for v in Vs])

    def vp_R(self, R):
        return _solve_v(R, self.f, self.q_max / 100, vlo=30, vhi=130)

    def Pz(self, V, g):
        return _ip(V, _NL_V, _NL_PRT) * V / 3.6 + V * V / (254 * (_ip(V, _NL_V, _NL_FLG) + g / 100.0))

    def q_potr(self, R, V):
        f = self.f(V); q = V * V / (127 * R) - f
        return min(self.q_max, max(2.5, q * 100))

    def A_min(self, R, V, B=3.5, dq=None):
        return max(_ip(V, _NL_V, _NL_A), R / 3.0)

    def A_max(self, R, V):
        return R

    def Rv_konv(self, V):
        return _ip(V, _NL_RV_V, _NL_RV_BOL)

    def Rv_konk(self, V):
        return _ip(V, _NL_RV_V, _NL_RV_HOL)

    def i_max(self, V):
        return self.K.get("imax")


# ============================================================================ Švedska – VGU (Trafikverket)
_SE_V = [40, 60, 70, 80, 90, 100, 110, 120]
_SE_R55 = [75, 180, 235, 320, 430, 555, 705, 985]                 # min. radie (nybyggnad), skevning 5,5 % (60 i 40 km/h: 4,0 %)
_SE_R40 = [75, 180, 255, 350, 470, 610, 785, 1105]
_SE_R25 = [80, 190, 275, 385, 520, 685, 900, 1265]
_SE_RK_V = [70, 90, 110]; _SE_RK = [3000, 7000, 16000]; _SE_RS = [2500, 4500, 6500]          # krön / svacka, standard 'God'


class SE(Norma):
    kod = "SE"
    naziv = "VGU – Vägars och gators utformning (Trafikverket)"
    kratko = "VGU (Švedska)"
    zemlja = "Švedska"
    izvori = ["Trafikverket – VGU, Krav: Vägars och gators utformning (referenshastighet VR, stoppsikt, horisontal- och vertikalradier)",
              "Transportstyrelsen / Movea (2017): Säkerhetskritiska parametrar vid vägutformning – tabele 2.4, 3.1–3.4 (prenose važeće vrijednosti VGU)"]
    kategorije = {f"VR{v}": dict(naziv=f"referenshastighet VR = {v} km/h", V=v) for v in (120, 110, 100, 90, 80, 70, 60)}
    kategorija_def = "VR110"
    kinematika = False
    h_oka, h_predmet = 1.10, 0.20
    q_max = 5.5
    pojam_brzine = "referenshastighet VR"
    provjereno = dict(brzina=False, Pz=False, visine=False, Rmin=False, q=False, A=False, Rv=False, i_max=False, konz=False)
    napomene = ["Zaustavna preglednost: reakcija 2 s, kočenje s f = 0,31 – vrijednost izvedena iz tabele stoppsikt za standard 'God' (VR 70/90/110, nagib −3/0/+3 %).",
                "Radijusi iz tabele za novogradnju (skevning 5,5 / 4,0 / 2,5 %); vertikalni radijusi za standard 'God'.",
                "Sve vrijednosti iz sekundarnog izvora – potvrditi u VGU (Trafikverket) i tabelama za izabrani standard."]

    def vp_R(self, R):
        return _ip(R, _SE_R55, _SE_V)

    def Pz(self, V, g):
        return V * 2.0 / 3.6 + V * V / (254 * (0.31 + g / 100.0))

    def Rmin(self, V):
        return _ip(V, _SE_V, _SE_R55)

    def q_potr(self, R, V):
        if R >= _ip(V, _SE_V, _SE_R25): return 2.5
        if R >= _ip(V, _SE_V, _SE_R40): return 4.0
        return 5.5

    def Rv_konv(self, V):
        return _ip(V, _SE_RK_V, _SE_RK)

    def Rv_konk(self, V):
        return _ip(V, _SE_RK_V, _SE_RS)


# ============================================================================ Njemačka – RAA 2008 (autoputevi) / RAL 2012 (vangradski putevi)
class DE(Norma):
    kod = "DE"
    naziv = "RAA 2008 – Richtlinien für die Anlage von Autobahnen / RAL 2012 – Richtlinien für die Anlage von Landstraßen (FGSV)"
    kratko = "RAA 2008 / RAL 2012 (Njemačka)"
    zemlja = "Njemačka"
    izvori = ["FGSV: Richtlinien für die Anlage von Autobahnen (RAA), Ausgabe 2008 – Entwurfsklassen, Grenzwerte der Entwurfselemente",
              "FGSV: Richtlinien für die Anlage von Landstraßen (RAL), Ausgabe 2012 – Entwurfsklassen, Radienbereiche",
              "Erläuterungsberichte (Planfeststellung): Regierung der Oberpfalz (A 3, Regensburg), Hessen Mobil (A 45) – Haltesichtweite 250 m za 130 km/h, Aug- i Zielpunkthöhe 1,00 m"]
    kategorije = {"EKA1A": dict(naziv="EKA 1 A – Fernautobahn", V=130, Rmin=900, A=300, imax=4.0, HK=13000, HW=8800),
                  "EKA1B": dict(naziv="EKA 1 B – Überregionalautobahn", V=120, Rmin=720, A=240, imax=4.5, HK=10000, HW=5700),
                  "EKA2": dict(naziv="EKA 2 – Autobahnähnliche Straße", V=100, Rmin=470, A=160, imax=4.5, HK=8000, HW=4000),
                  "EKA3": dict(naziv="EKA 3 – Stadtautobahn", V=80, Rmin=280, A=90, imax=6.0, HK=5000, HW=3000),
                  "EKL1": dict(naziv="EKL 1 – Landstraße", V=110, Rmin=500, A=None, imax=4.5, HK=8000, HW=4000),
                  "EKL2": dict(naziv="EKL 2 – Landstraße", V=100, Rmin=400, A=None, imax=5.5, HK=6000, HW=3500),
                  "EKL3": dict(naziv="EKL 3 – Landstraße", V=90, Rmin=300, A=None, imax=6.5, HK=5000, HW=3000),
                  "EKL4": dict(naziv="EKL 4 – Landstraße", V=70, Rmin=200, A=None, imax=8.0, HK=3000, HW=2000)}
    kategorija_def = "EKA1A"
    kinematika = False
    h_oka = 1.00
    q_max = 6.0
    pojam_brzine = "Geschwindigkeit der Entwurfsklasse"
    provjereno = dict(brzina=False, Pz=False, visine=True, Rmin=False, q=False, A=False, Rv=False, i_max=False, konz=False)
    napomene = ["Autoput: zaustavna preglednost za brzinu klase (EKA 1 A: 130 km/h → 250 m), reakcija 2 s, usporenje 3,7 m/s² (+ g·s); oko i cilj na 1,00 m (kraj kolone).",
                "Vrijednosti klasa (Rmin, A, nagibi, radijusi zaobljenja) iz sekundarnih izvora – potvrditi u RAA 2008 / RAL 2012."]

    def h_pred(self, V, vis=False):
        return 1.0 if self.kat.startswith("EKA") else 0.0

    def vp_R(self, R):
        tab = sorted({(k["Rmin"], k["V"]) for k in self.kategorije.values() if (k["naziv"][:3] == self.K["naziv"][:3])})
        return _ip(R, [r for r, _ in tab], [v for _, v in tab])

    def Pz(self, V, g):
        return V * 2.0 / 3.6 + (V / 3.6) ** 2 / (2 * max(3.7 + 9.81 * g / 100.0, 1.0))

    def Rmin(self, V):
        tab = sorted({(k["V"], k["Rmin"]) for k in self.kategorije.values() if (k["naziv"][:3] == self.K["naziv"][:3])})
        return _ip(V, [v for v, _ in tab], [r for _, r in tab])

    def A_min(self, R, V, B=3.5, dq=None):
        a = self.K.get("A"); return max(a or 0.0, R / 3.0)

    def A_max(self, R, V):
        return R

    def Rv_konv(self, V):
        return self.K.get("HK")

    def Rv_konk(self, V):
        return self.K.get("HW")

    def i_max(self, V):
        return self.K.get("imax")


# ============================================================================ Švajcarska – VSS SN 640 080b / 640 090b / 640 100 / 640 110 / 640 120
class CH(MNE):
    kod = "CH"
    naziv = "VSS SN 640 080b (Geschwindigkeit als Projektierungselement), SN 640 090b (Sichtweiten), SN 640 100 (Linienführung), SN 640 120 (Querneigung)"
    kratko = "VSS SN 640 080b / 090b (Švajcarska)"
    zemlja = "Švajcarska"
    izvori = ["VSS SN 640 080b, SN 640 090b, SN 640 100a, SN 640 110, SN 640 120 (Schweizerischer Verband der Strassen- und Verkehrsfachleute)",
              "Verwaltungsgericht des Kantons Bern, 100.2015.306 (2016) – VP prema SN 640 080b, § 5",
              "Projektbasis Kanton Zug (Steinhauserstrasse) – VP 50: Rmin 75 m, SA 50 m, Kuppe 2100 m, Wanne 1200 m"]
    kategorije = {"HLS": dict(naziv="Hochleistungsstrasse (Autobahn / Autostrasse)", V=120),
                  "HVS": dict(naziv="Hauptverkehrsstrasse ausserorts", V=100),
                  "VS": dict(naziv="Verbindungsstrasse ausserorts", V=80)}
    kategorija_def = "HLS"
    kinematika = True
    dodatak = 0.0
    h_oka = 1.0
    pojam_brzine = "Projektierungsgeschwindigkeit VP"
    provjereno = dict(brzina=False, Pz=False, visine=True, Rmin=False, q=False, A=False, Rv=False, i_max=False, konz=False)
    napomene = ["VP iz radijusa: VP = √(127·R·(f + q)) – ista tabela VP–R kao u Prilogu 2 (koji je izveden iz švajcarskog modela); potvrditi u SN 640 080b.",
                "Anhaltesichtweite: reakcija 2 s, kočenje s fT(V) iz iste tabele; oko 1,0 m, predmet 0,15 m (SN 640 090b).",
                "Vrijednosti nisu provjerene u originalu normi VSS (norme se plaćaju)."]

    def __init__(self, kat=None, over=None, **kw):
        Norma.__init__(self, kat, over)
        self.maxVr_tab = None

    def v_cap(self, Vr):
        return Vr

    def h_pred(self, V, vis=False):
        return 0.15

    def Pz(self, V, g):
        return V * 2.0 / 3.6 + V * V / (254 * (_ip(V, _MNE_V, _MNE_FT) + g / 100.0))

    def A_min(self, R, V, B=3.5, dq=None):
        return R / 3.0

    def A_max(self, R, V):
        return R

    def Rv_konv(self, V):
        D = self.Pz(V, 0.0); return D * D / (2 * (math.sqrt(self.h_oka) + math.sqrt(0.15)) ** 2)


# ============================================================================ Češka – ČSN 73 6101 Projektování silnic a dálnic
_CZ_V = [50, 60, 70, 80, 100, 120]
_CZ_KONV = [1000, 1500, 2500, 3000, 6000, 11000]             # nejmenší dovolený vypuklý – pro zastavení
_CZ_KONK = [700, 1000, 1500, 2100, 3400, 5000]                # nejmenší dovolený vydutý


class CZ(Norma):
    kod = "CZ"
    naziv = "ČSN 73 6101 Projektování silnic a dálnic"
    kratko = "ČSN 73 6101 (Češka)"
    zemlja = "Češka"
    izvori = ["ČSN 73 6101 Projektování silnic a dálnic",
              "VUT Brno, FAST: Aplikace ČSN 73 6101 – tabele najmanjih poluprečnika (R = 0,3·Vn²/p), prijelaznica, vertikalnih poluprečnika"]
    kategorije = {"D120": dict(naziv="dálnice / rychlostní silnice, Vn = 120 km/h", V=120, pmax=6.0),
                  "D100": dict(naziv="dálnice / rychlostní silnice, Vn = 100 km/h", V=100, pmax=6.0),
                  "S80": dict(naziv="silnice, Vn = 80 km/h", V=80, pmax=6.0),
                  "S70": dict(naziv="silnice, Vn = 70 km/h", V=70, pmax=6.0),
                  "S60": dict(naziv="silnice, Vn = 60 km/h", V=60, pmax=7.0),
                  "S50": dict(naziv="silnice, Vn = 50 km/h", V=50, pmax=7.0)}
    kategorija_def = "D120"
    kinematika = False
    h_oka, h_predmet = 1.0, 0.10
    pojam_brzine = "návrhová rychlost Vn"
    provjereno = dict(brzina=True, Pz=False, visine=False, Rmin=True, q=True, A=False, Rv=True, i_max=False, konz=False)
    napomene = ["Najmanji poluprečnik R = 0,3·Vn²/p (p dostředný sklon u %), najveći p = 6 % (7 % za Vn ≤ 60 km/h).",
                "Zaustavna preglednost, visine oka i prepreke i najmanji parametar prijelaznice nisu nađeni u dostupnim izvorima – pretpostavljeno: reakcija 2 s, fT kao Prilog 2, oko 1,0 m, prepreka 0,10 m; potvrditi u ČSN 73 6101."]

    def __init__(self, kat=None, over=None, **kw):
        super().__init__(kat, over, **kw)
        self.q_max = self.K.get("pmax", 6.0)

    def vp_R(self, R):
        return math.sqrt(R * self.q_max / 0.3)

    def Rmin(self, V):
        return 0.3 * V * V / self.q_max

    def q_potr(self, R, V):
        return min(self.q_max, max(2.5, 0.3 * V * V / R))

    def Pz(self, V, g):
        return V * 2.0 / 3.6 + V * V / (254 * (_ip(V, _MNE_V, _MNE_FT) + g / 100.0))

    def Rv_konv(self, V):
        return _ip(V, _CZ_V, _CZ_KONV)

    def Rv_konk(self, V):
        return _ip(V, _CZ_V, _CZ_KONK)


NORME = {"MNE": MNE, "IT": IT, "ES": ES, "CH": CH, "DE": DE, "NL": NL, "SE": SE, "CZ": CZ}
NAZIVI = {k: v.kratko for k, v in NORME.items()}


def get(cfg_or_kod=None, **kw):
    """Profil norme iz konfiguracije projekta ('norma', 'kategorija', 'norma_parametri') ili po kodu."""
    if isinstance(cfg_or_kod, dict):
        cfg = cfg_or_kod; kod = str(cfg.get("norma") or "MNE").upper()
        kw.setdefault("kat", cfg.get("kategorija")); kw.setdefault("over", cfg.get("norma_parametri"))
    else:
        kod = str(cfg_or_kod or "MNE").upper()
    if kod in ("BIH", "RS", "SRB", "MNE", "CG"): kod = "MNE"
    if kod not in NORME: raise ValueError(f"Nepoznata norma '{kod}' (dostupno: {', '.join(NORME)}).")
    return NORME[kod](**kw)
