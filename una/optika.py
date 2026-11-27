"""Optičke analize: zahtijevana, raspoloživa (rezultujuća) i preticajna preglednost, sadržaj grafičkih priloga."""
from .i18n import _T, _TF, TrDict, tr_obj, cell as _cell, dec as _dec
import math, os, re, shutil, tempfile
import numpy as np
from . import preglednost as pg
from .texts import SYM

APP_NAME = "UNA - ROAD ENGINEERING ANALYSIS"
fm = lambda x, n=0: _dec(f"{float(x):.{n}f}")
TRAG = TrDict({"F": "smjer rastuće stacionaže", "B": "smjer opadajuće stacionaže"})

OPT_DEF = dict(ukljuci=False, Pp_faktor=6.0, Pp_po="Vr", Pp_tablica=None, h_predmeta_preticanje=None, min_proc=25.0, grupa="A", tip_puta="auto",
               korak_tabela=50.0, norma="BiH Smjernice (jpcfbih.ba, 4.2.5, Tabela 8) i Pravilnik RS (Sl. glasnik RS 50/2011, Prilog 1, tč. 6.1.3 i Prilog 2)")


PP_BIH = {"50": 330, "60": 380, "70": 450, "80": 520, "90": 600, "100": 680}        # BiH Smjernice, Tabela 30
PP_RS = {"40": 260, "50": 320, "60": 370, "70": 430, "80": 480, "90": 540, "100": 600}   # Pravilnik RS, Prilog 2, tabela 4-02
MIN_RS = 20.0                                                                          # Pravilnik RS, Prilog 2, tabela 4-03 (Vr 40–100 km/h)


def opt_par(cfg):
    o = dict(OPT_DEF); o.update({k: v for k, v in (cfg.get("optika") or {}).items() if k in OPT_DEF})
    if "min_proc" not in (cfg.get("optika") or {}): o["min_proc"] = 25.0 if str(o.get("grupa", "A")).upper() == "A" else 15.0
    t_ = str(o.get("tip_puta", "auto")).lower(); o["tip_puta"] = "razdvojeni" if t_.startswith("razd") else ("dvosmjerni" if t_.startswith("dvo") else "auto")
    if o.get("h_predmeta_preticanje") in ("", 0, "0"): o["h_predmeta_preticanje"] = None
    for k in ("Pp_faktor", "min_proc", "korak_tabela") + (("h_predmeta_preticanje",) if o.get("h_predmeta_preticanje") is not None else ()): o[k] = float(str(o[k]).replace(",", "."))
    if o.get("Pp_tablica"):
        o["Pp_tablica"] = sorted((float(k), float(v)) for k, v in dict(o["Pp_tablica"]).items())
    else: o["Pp_tablica"] = None
    return o


def Pp_of(V, o):
    """Potrebna preticajna preglednost Pp [m] za brzinu V [km/h]: tablica (interpolacija) ili Pp = faktor·V."""
    t = o["Pp_tablica"]
    if t: return float(np.interp(V, [a for a, _ in t], [b for _, b in t]))
    return o["Pp_faktor"] * V


def AV(out, k):
    return (out.get("zaht") or {}).get(k) or out["vp"][k]


def xd_rows(out, k, dv_min=2.0):
    """Zone usporenja u profilu Vp (u smjeru vožnje) i dužina puta usporenja Xd = 0,1·Vsr·ΔV (slika 3-09 Priloga 2).
    Pr (Pzp) ≥ Xd: preglednost na početku usporenja (tačka gdje Vp počinje opadati) mora biti najmanje jednaka putu usporenja."""
    rows = sorted(AV(out, k)["avail"]["rows"], key=lambda r: r["s"])
    if k.startswith("B"): rows = rows[::-1]                      # smjer vožnje suprotan rastućoj stacionaži
    res = []; i = 0; n = len(rows)
    while i < n - 1:
        if rows[i + 1]["V"] < rows[i]["V"] - 1e-6:
            j = i
            while j < n - 1 and rows[j + 1]["V"] < rows[j]["V"] - 1e-6: j += 1
            V1, V2 = rows[i]["V"], rows[j]["V"]
            if V1 - V2 >= dv_min:
                Xd = 0.1 * (V1 + V2) / 2 * (V1 - V2); r0 = rows[i]
                res.append(dict(s0=r0["s"], s1=rows[j]["s"], V1=V1, V2=V2, Xd=Xd, Pzp=r0["Lz"], Pr=r0["D"], trunc=bool(r0.get("trunc")),
                                ok_pzp=r0["Lz"] >= Xd, ok_pr=r0["D"] >= Xd, znak=bool(rows[j].get("reg"))))      # usporenje propisano znakom / naplatom
            i = j
        else: i += 1
    return res


def run_pp(P, par, out, o, log=print):
    """Preticajna preglednost po tragovima: oko 1,0 m, predmet 1,3 m; ostvareni % = dio dužine gdje je raspoloživa preglednost ≥ Pp."""
    par2 = dict(par); par2["Lmax"] = max(Pp_of(max(float(np.max(R["A"].get("vr", [P.Vr]))) for R in out["vp"].values()), o), Pp_of(max(float(np.max(R["A"]["v"])) for R in out["vp"].values()), o)); 
    if o["h_predmeta_preticanje"] is not None: par2["h_prepreke"] = par2["h_pr"] = o["h_predmeta_preticanje"]; par2["h_auto"] = False
    res = {}
    for key, R in out["vp"].items():
        if R["side"] != "L": continue                      # preticanje se vrši iz lijeve (preticajne) trake
        A = R["A"]
        if o["Pp_po"] == "Vp": Lf = lambda A_, p_, a: Pp_of(A_["v"][a], o)
        else:
            Lf = lambda A_, p_, a: Pp_of(float(A_["vr"][a]) if "vr" in A_ else P.Vr, o)       # Pp za računsku brzinu na tački (zone Vr)
        E = pg.expected(A, par2, Lf)
        rows = E["rows"]; use = [r for r in rows if not r["trunc"]] or rows
        okn = sum(1 for r in use if r["ok"]); pr = 100.0 * okn / len(use)
        zones = pg.intervals(rows, key="ok", bad=False, dkey="D")
        st = float(par["korak_proracun"])
        zl = [(z["s1"] - z["s0"] + st) for z in zones]
        E["A"] = A; E["chain"] = R["chain"]; E["tag"] = R["tag"]; E["side"] = R["side"]; E["key"] = key
        E["deficits"] = pg.intervals(rows, bad=True, dkey="D"); E["defH"] = pg.intervals(rows, key="okH", bad=True, dkey="Dh"); E["defV"] = pg.intervals(rows, key="okV", bad=True, dkey="Dv")
        res[key] = dict(E=E, rows=rows, pct=pr, zones=zones, zlen=zl, Pp=Pf(rows), ok=pr >= o["min_proc"], tag=R["tag"], side=R["side"])
        log(_TF('Preticajna preglednost {0}: Pp = {1:.0f} m, ostvareno {2:.1f} % (min. {3:.0f} %)', key, res[key]['Pp'], pr, o['min_proc']))
    return res


def Pf(rows):
    v = [r["Lz"] for r in rows]; return float(max(v)) if v else 0.0


def make_png(P, par, out, pp, o, outdir, name, log=print):
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    files = []
    for key, R in out["vp"].items():
        va = AV(out, key)["avail"]["rows"]; ra = pp[key]["rows"] if key in pp else None
        s1 = np.array([r["s"] for r in va]); o1 = np.argsort(s1); s1 = s1[o1]
        V = np.array([r["V"] for r in va])[o1]; Lz = np.array([r["Lz"] for r in va])[o1]
        tr = np.array([r["trunc"] for r in va])[o1]
        D = np.where(tr, np.nan, np.array([r["D"] for r in va])[o1])
        if ra is not None:
            s2 = np.array([r["s"] for r in ra]); o2 = np.argsort(s2); s2 = s2[o2]
            tr2 = np.array([r["trunc"] for r in ra])[o2]; D2 = np.where(tr2, np.nan, np.array([r["D"] for r in ra])[o2]); Lp = np.array([r["Lz"] for r in ra])[o2]
            ok2 = np.array([r["ok"] for r in ra])[o2]
        nrow = 3 if ra is not None else 2
        fig, axs = plt.subplots(nrow, 1, figsize=(15, 10.5 if nrow == 3 else 7.5), sharex=True, gridspec_kw=dict(height_ratios=[0.8, 1.1, 1.1][:nrow], hspace=0.1))
        a1, a2 = axs[0], axs[1]; a3 = axs[2] if nrow == 3 else None
        a1.plot(s1, V, color="#1f4e9c", lw=1.4, label=_T('projektna brzina Vp')); a1.axhline(P.Vr, color="k", ls="--", lw=0.8, label=f"Vr = {P.Vr:g} km/h")
        a1.set_ylabel("V [km/h]"); a1.legend(loc="lower right", fontsize=8); a1.grid(alpha=.3)
        a2.plot(s1, Lz, color="#2a8a3a", lw=1.2, label=_T('zahtijevana preglednost Pzp = f(Vp, nagib)')); a2.plot(s1, D, color="#c0392b", lw=1.2, label=_T('raspoloživa preglednost Pr'))
        a2.fill_between(s1, D, Lz, where=np.nan_to_num(D, nan=1e9) < Lz, color="#c0392b", alpha=.25, label="nedovoljno (Pr < Pzp)")
        a2.set_ylabel(_T('preglednost [m]')); a2.legend(loc="upper right", fontsize=8); a2.grid(alpha=.3)
        if a3 is not None:
            a3.plot(s2, Lp, color="#7d3c98", lw=1.2, label=f"potrebna preticajna Pp = {Lp.max():.0f} m"); a3.plot(s2, D2, color="#d68910", lw=1.2, label=_T('raspoloživa preglednost za preticanje'))
            a3.fill_between(s2, 0, np.nanmax(D2) if np.isfinite(D2).any() else 1, where=ok2, color="#27ae60", alpha=.18, label=_TF('preticanje moguće ({0:.1f} %, min. {1:.0f} %)', pp[key]['pct'], o['min_proc']))
            a3.set_ylabel(_T('preglednost [m]')); a3.set_xlabel(_T('stacionaža [m]')); a3.legend(loc="upper right", fontsize=8); a3.grid(alpha=.3)
        else: a2.set_xlabel(_T('stacionaža [m]'))
        fig.suptitle(_TF('Dijagram raspoložive preglednosti – {0}, {1}', TRAG[R['tag']], pg.SIDE_NAME[R['side']]), fontsize=11)
        base = os.path.join(outdir, _TF("Optika_dijagram_{0}_{1}", name, key))
        fig.savefig(base + ".png", dpi=130, bbox_inches="tight"); fig.savefig(base + ".pdf", bbox_inches="tight"); plt.close(fig)
        files += [base + ".png", base + ".pdf"]
    return files


def write_xlsx(path, P, par, out, pp, o):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook(); ws = wb.active; ws.title = _T('Sažetak')
    ws.append([_TF('{0} – optičke analize (preticanje)', APP_NAME)]); ws["A1"].font = Font(bold=True)
    ws.append(["Pp = faktor · V" if not o["Pp_tablica"] else "Pp iz tablice", o["Pp_faktor"], "Pp_po", o["Pp_po"], "min % Pp", o["min_proc"], "predmet [m]", o["h_predmeta_preticanje"] if o["h_predmeta_preticanje"] is not None else _T('Tabela 29')])
    ws.append([]); ws.append(["Trag", "Pp [m]", "Ostvareno % Pp", "Minimum %", "Zadovoljava", "Broj zona", _T('Najduža zona [m]')])
    for k, r in pp.items(): ws.append([k, r["Pp"], round(r["pct"], 2), o["min_proc"], "DA" if r["ok"] else "NE", len(r["zones"]), max(r["zlen"]) if r["zlen"] else 0])
    for k, r in pp.items():
        w = wb.create_sheet(f"Pp_{k}"); w.append([_T('Stacionaža s'), "V [km/h]", _T('Nagib [%]'), "Zahtijevana Pzp (Vp) [m]", _T('Raspoloživa Pr [m]'), "Potrebna Pp [m]", _T('Raspoloživa za preticanje [m]'), "Dh", "Dv", _T('Preticanje moguće')])
        va = {x["i"]: x for x in AV(out, k)["avail"]["rows"]}
        for x in r["rows"]:
            v = va.get(x["i"], {})
            w.append([round(x["s"], 2), round(x["V"], 1), round(x["g"], 2), round(v.get("Lz", 0), 1), round(v.get("D", 0), 1), round(x["Lz"], 1), round(x["D"], 1), round(x["Dh"], 1), round(x["Dv"], 1), "DA" if x["ok"] else "NE"])
    wb.save(path)


def attachments(outdir, name, files):
    """Sadržaj grafičkih priloga: popis stvarno napravljenih datoteka."""
    L = []; n = 0
    def add(fn, naziv, mj="R 1:1000"):
        nonlocal n
        if fn and os.path.exists(fn): n += 1; L.append((n, naziv, mj, os.path.splitext(fn)[1][1:].upper(), os.path.basename(fn)))
    for f in files:
        b = os.path.basename(f)
        if b.startswith(_T('Preglednost_Vr_')) and f.endswith(".dxf"): add(f, _T('Situacija – zrake preglednosti za računsku brzinu Vr (horizontalna i vertikalna preglednost)'))
        elif b.startswith(_T('Preglednost_Vp_')) and f.endswith(".dxf"): add(f, _T('Situacija – zrake zahtijevane preglednosti Pzp na osnovu projektne brzine Vp i nagiba, horizontalna i vertikalna preglednost'))
        elif b.startswith(_T('Preglednost_zahtijevana_')) and f.endswith(".dxf"): add(f, _T('Situacija – zrake zahtijevane preglednosti i zone nedovoljne preglednosti'))
        elif b.startswith(_T('Preglednost_ocekivana_')) and f.endswith(".dxf"): add(f, _T('Situacija – očekivana (raspoloživa) preglednost, linija prepreke i dodirne tačke'))
        elif b.startswith(_T('Preglednost_preticanje_')) and f.endswith(".dxf"): add(f, _T('Situacija – preglednost pri preticanju: zrake Pp iz lijeve (preticajne) trake, oba smjera'))
        elif b.startswith(_T('Preglednost_vertikalna_')) and f.endswith(".dxf"): add(f, _T('Vertikalna preglednost u uzdužnom profilu – ') + (_T('smjer stacionaže') if "_F_" in b else _T('suprotno smjeru stacionaže')) + _T(': niveleta, linija oka, linija predmeta i najduža moguća zraka'), "R 1:1000/100")
        elif b.startswith(_T('Preglednost_dijagram_Vr_')) and f.endswith(".dxf"): add(f, _T('Dijagram horizontalne i vertikalne preglednosti za računsku brzinu Vr (svi tragovi)'), _T('po stacionaži'))
        elif b.startswith(_T('Preglednost_dijagram_Vr_')) and f.endswith(".pdf"): add(f, _T('Dijagram horizontalne i vertikalne preglednosti za računsku brzinu Vr, ') + _trag(b), _T('po stacionaži'))
        elif b.startswith(_T('Preglednost_dijagram_')) and f.endswith(".dxf"): add(f, _T('Dijagram brzina – preglednost (svi tragovi)'), _T('po stacionaži'))
        elif b.startswith(_T('Preglednost_dijagram_')) and f.endswith(".pdf"): add(f, _T('Dijagram brzina – preglednost, ') + _trag(b), _T('po stacionaži'))
        elif b.startswith(_T("Optika_dijagram_")) and f.endswith(".pdf"): add(f, _T('Dijagram raspoložive i preticajne preglednosti, ') + _trag(b), _T('po stacionaži'))
    return L


def _trag(b):
    m = re.search(r"_([FB])_([DL])\.", b)
    return f"{TRAG[m.group(1)]}, {pg.SIDE_NAME[m.group(2)]}" if m else ""


def build_md(P, par, out, pp, o, cfg, figs, att, name, template_mode=False):
    md = []; A = md.append; tn = [0]; fn = [0]
    def seg(c):
        if template_mode: md.append(f"ZZSEG{c}\n")
    def tab(t): tn[0] += 1; return _TF('**Tabela {0} – {1}**\n\n', tn[0], t)
    def table(head, rows):
        s = "| " + " | ".join(_cell(h) for h in head) + " |\n| " + " | ".join([":---:"] * len(head)) + " |\n"
        for r in rows: s += "| " + " | ".join(str(_cell(x)) for x in r) + " |\n"
        return s + "\n"
    proj = cfg.get("projekat", _T('Dionica'))
    if not template_mode: A(_TF('---\ntitle: "ELABORAT OPTIČKIH ANALIZA"\nsubtitle: "{0}"\n---\n', proj))
    A("# Uvod\n")
    A(_TF('Optičke analize sprovedene su za usvojeno rješenje trase. Vozač svoje manevre podešava prema sadržaju u vidnom polju, pa je za svaku traku i svaki smjer vožnje numerički modelom trase (plan, niveleta, poprečni profil, prepreke uz kolovoz) određena raspoloživa preglednost. Proračun je urađen programom {0}; ulazna projektna brzina Vp preuzeta je iz vozno-dinamičke analize ( rezultirajući profil projektne brzine).\n', APP_NAME))
    NM = par.get('_norma'); nmne = NM is not None and NM.kod != 'MNE'
    if not nmne:
        A(_TF('Oko vozača je {0} m iznad nivelete, a visina predmeta {1} (za zaustavnu preglednost i preticanje{2}). Zrake preglednosti polaze od ose oka vozača, na rastojanju od ose kolovoza prema usvojenom ofsetu.\n', fm(par['h_oka'],2), _T('h2 prema Tabeli 29 Smjernica (0–0,15 m, zavisi od brzine Vp)') if par['h_auto'] else fm(par['h_prepreke'],2) + ' m', _T('; za preticanje zadato ') + fm(o['h_predmeta_preticanje'],2) + ' m' if o['h_predmeta_preticanje'] is not None else ''))
    else:
        A(_TF('Oko vozača je {0} m iznad kolovoza, a predmet (prepreka) {1} m iznad kolovoza, prema normi {2}. Zrake preglednosti polaze od oka vozača u traci.\n', fm(par['h_oka'], 2), fm(NM.h_pred(100.0), 2), NM.kratko))
    _ofs = next((float(sp["ofset"]) for sec_ in cfg.get("sekcije", []) for sp in sec_.values() if isinstance(sp, dict) and sp.get("ofset") not in (None, "")), None)
    if _ofs and nmne and NM.oko[0] == "od_lijeve_ivice":
        A(_TF('Putanja oka vozača je {0} m od lijeve ivice vozne trake, prema normi {1} (širina vozne trake {2} m, iz poprečnog profila koridora); ivična i zaustavna traka ne pomjeraju putanju oka.\n', fm(NM.oko[1], 2), NM.kratko, fm(2 * _ofs, 2)))
    elif _ofs: A(_TF('Putanja oka vozača je u sredini vozne trake, {0} m od razdjelne linije (širina vozne trake {1} m, iz poprečnog profila koridora); ivična i zaustavna traka ne pomjeraju putanju oka.\n', fm(_ofs, 2), fm(2 * _ofs, 2)))
    A(_T('# Zahtijevana preglednost, Pzp = f(Vp)\n'))
    if not nmne:
        RS = False   # Pzp/Pz uvijek po Crtežu 52 BiH Smjernica
        A(_T('Da bi se ostvarila brzina veća od računske, na svakom mjestu trase mora biti obezbijeđena preglednost koja zavisi od projektne brzine Vp i stvarnog podužnog nagiba (zahtijevana preglednost Pzp). Mora biti ispunjen uslov **Pzp ≥ Pz**, gdje je Pz zaustavna preglednost u funkciji računske brzine deonice. ')
          + (_T('Pzp se određuje u svakom presjeku trase na osnovu projektne brzine Vp, interpolacijom tabele 4-01 Pravilnika (Prilog 2); dijagram Pzp = f(Vp, iN) (slika 4-01) nije ugrađen, pa se uticaj nagiba ne uzima u obzir. ') if RS else _T('Pzp se određuje u svakom presjeku trase na osnovu projektne brzine Vp i podužnog nagiba u smjeru vožnje, očitavanjem iz dijagrama Crtež 52 (skraćena zaustavna preglednost, fT50 %). '))
          + _TF('Dodatak na očitanu vrijednost: {0} m. Pzp se primjenjuje pri projektovanju saobraćajno-tehničke opreme, uređenju putnog pojasa i za provjeru elemenata plana i profila.\n', fm(par['dodatak_L'],0)))
        A(tab(_T('Zahtijevana preglednost Pzp u funkciji projektne brzine Vp i podužnog nagiba')))
        gs = [-8, -4, 0, 4, 8]
        A(table(["Vp [km/h]"] + [f"i = {g:+d} %" for g in gs], [[fm(v)] + [fm(pg.lzn(v, g, par) + par["dodatak_L"]) for g in gs] for v in range(40, int(max(P.Vr, 100)) + 21, 10)]))
        if RS:
            A(tab(_T('Zaustavna preglednost Pz u funkciji računske brzine deonice (Pravilnik, tabela 4-01)')))
            A(table(["Vri [km/h]"] + [str(v) for v in pg.PZ_RS_V], [["Pz [m]"] + [str(v) for v in pg.PZ_RS]]))
        A(_TF('Za računsku brzinu Vr = {0} km/h zaustavna preglednost je Pz = {1} m', fm(P.Vr), fm(pg.lzn(P.Vr, 0, par) + par['dodatak_L'])) + (_T(' (Pravilnik, tabela 4-01).') if RS else _T(' (Crtež 52, nagib 0 %).')) + "\n")
    else:
        from . import norme_report as _nr
        A(tab(_TF('Zahtijevana zaustavna preglednost Pzp prema normi {0} u funkciji brzine Vp i podužnog nagiba', NM.kratko)))
        A(_nr.optika_pz_md(NM, par, fm, table, {}))
    vrs = sorted({round(float(v), 1) for R_ in out["vp"].values() if "vr" in R_["A"] for v in R_["A"]["vr"]} - {round(float(P.Vr), 1)})
    if vrs: A(_T('U zonama računske brzine zahtijevana zaustavna preglednost i preticajna preglednost određuju se za računsku brzinu zone: ') + "; ".join(_TF('Vr = {0} km/h – Pz = {1} m', fm(v), fm(pg.lzn(v, 0, par) + par['dodatak_L'])) for v in vrs) + ".\n")
    A(_T('# Raspoloživa i preticajna preglednost\n'))
    A(_T('## Raspoloživa preglednost Pr\n'))
    A(_T('Raspoloživa preglednost Pr određena je kao najduža tetiva od oka vozača koju dozvoljavaju prepreka uz kolovoz (horizontalna preglednost) i niveleta (vertikalna preglednost). Rezultati su dati po tragovima, za oba smjera vožnje, a kompletan proračun je u prilogu (Excel i Tabela 4).\n'))
    if par.get("visina_ograde") not in (None, ""):
        A(_TF('Čelična odbojna ograda na otvorenoj trasi (uz ivicu kolovoza i u razdjelnom pojasu) uzeta je sa visinom {0} m: ona zaklanja vizuru samo ako zraka od oka vozača do predmeta na mjestu ograde prolazi ispod njenog vrha. Kota podnožja ograde i kota kolovoza na putanji oka uzete su iz 3D modela trase, pa je uračunat poprečni nagib (oko i predmet su u traci, ne na osovini) i tok nivelete. Na konstantnom podužnom nagibu visina vizure nad kolovozom ne zavisi od nagiba (oko i predmet se spuštaju jednako), pa vizura može preći preko ograde samo ako je podnožje ograde niže od trake ili zbog konkavne krivine nivelete. Zidovi tunela i cut & cover konstrukcija, kao i kosine usjeka iz 3D modela, zaklanjaju cijelom visinom', fm(par['visina_ograde'], 2))
          + (_TF('; betonska ograda ima visinu {0} m', fm(par['visina_betonske'], 2)) if par.get('visina_betonske') not in (None, '') else _T('; betonska ograda zaklanja cijelom visinom'))
          + (_TF(', a vijenac s ogradom na mostu {0} m.', fm(par['visina_ograde_most'], 2)) if par.get('visina_ograde_most') not in (None, '') else _T(', a vijenac s ogradom na mostu zaklanja cijelom visinom.'))
          + _T(' Analize na hrvatskim autoputevima (Stančerić i dr., 2026) pokazuju da su bočne ograde i ograde u razdjelnom pojasu glavni uzrok nedovoljne preglednosti, i da 3D analiza daje vrijednosti u granicama 3 % od 2D proračuna sa ogradom kao punom preprekom.') + "\n")
    rows = []
    for k, R in out["vp"].items():
        Z = AV(out, k); av = Z["avail"]; rr = [r for r in av["rows"] if not r["trunc"]] or av["rows"]
        vs = [r["V"] for r in R["rows"]]
        nb = sum(1 for r in rr if not r["ok"]); lenb = nb * float(par["korak_proracun"])
        rows.append([f"{TRAG[R['tag']]}, {pg.SIDE_NAME[R['side']]}", f"{min(vs):.0f}–{max(vs):.0f}", f"{min(r['Lz'] for r in rr):.0f}–{max(r['Lz'] for r in rr):.0f}",
                     f"{min(r['D'] for r in rr):.0f}–{max(r['D'] for r in rr):.0f}", len(Z["defV"]), len(Z["defH"]) if R["A"]["has_ob"] else "–", f"{lenb:.0f}", "DA" if nb == 0 else "NE"])
    A(tab(_T('Sažetak raspoložive preglednosti u odnosu na zahtijevanu (projektna brzina Vp)')))
    A(table(["Trag", "Vp [km/h]", "Pzp [m]", "Pr [m]", "Vert. nedov. (br. zona)", "Hor. nedov. (br. zona)", _T('Dužina Pr<Pzp [m]'), "Pr ≥ Pzp"], rows))
    MJ = {k: pg.mjere(AV(out, k), par) for k in out["vp"]}
    used = [u for u in pg.UZROCI if any(M["po_uzroku"][u] > 0 for M in MJ.values())]
    A(_T('## Dužina trase sa dovoljnom preglednošću i uzroci nedostataka\n'))
    A(_T('Za svaki trag data je dužina na kojoj je Pr ≥ Pzp i dužina nedovoljne preglednosti razvrstana po uzroku: čelična ograda uz ivicu kolovoza, ograda u razdjelnom pojasu (strana prema drugom kolovozu), betonska ograda, vijenac i ograda mosta, tunel ili cut & cover, kosina usjeka iz 3D modela i niveleta (vertikalna preglednost). Uzrok je prepreka na dodirnoj tački vizure.\n'))
    A(tab(_T('Dužina sa Pr ≥ Pzp i dužina nedovoljne preglednosti po uzroku')))
    A(table(["Trag", _T('Dužina [m]'), _T('Pr ≥ Pzp [m]'), "[%]"] + [_T(u) + " [m]" for u in used],
            [[f"{TRAG[out['vp'][k]['tag']]}, {pg.SIDE_NAME[out['vp'][k]['side']]}", f"{M['duz']:.0f}", f"{M['duz_ok']:.0f}", f"{100 * M['duz_ok'] / max(M['duz'], 1):.1f}"] + [f"{M['po_uzroku'][u]:.0f}" if M['po_uzroku'][u] else "–" for u in used] for k, M in MJ.items()]))
    mr = [(k, m) for k, M in MJ.items() for m in M["rows"]]
    if mr:
        A(_T('## Mjere za otklanjanje nedostataka preglednosti\n'))
        A(_T('Za svaku dionicu sa Pr < Pzp, u tački najvećeg nedostatka, data su tri moguća rješenja (Stančerić i dr., 2025 i 2026): pomjeranje prepreke od putanje oka (proširenje bankine, razdjelnog pojasa ili berme) za ΔHSO, povećanje radijusa krivine uz zadržan položaj prepreke, ili ograničenje brzine na vrijednost za koju je Pr ≥ Pzp. Uz kružnu krivinu potrebni bočni slobodni prostor je HSO = Pzp² / (8·R), pa je:\n'))
        A('$$\\Delta HSO = \\frac{P_{zp}^2 - P_r^2}{8\\,R},\\qquad R_{potr} = R\\left(\\frac{P_{zp}}{P_r}\\right)^2$$\n')
        A(_T('gdje je: Pzp – zahtijevana preglednost [m]; Pr – raspoloživa preglednost [m]; R – najmanji radijus krivine na dužini vizure [m]; ΔHSO – potrebno povećanje bočnog odstojanja prepreke od putanje oka [m]; R~potr~ – radijus pri kojem je Pr = Pzp bez pomjeranja prepreke [m]. V~doz~ je najveća brzina (korak 5 km/h) za koju je Pzp(V, nagib) ≤ Pr na cijeloj dionici. Za nedostatke zbog nivelete mjere u planu nisu primjenjive (potreban je veći radijus vertikalne krivine).\n'))
        A(tab(_T('Mjere za otklanjanje nedostataka preglednosti')))
        A(table(["Trag", _T('Dionica [m]'), _T('Uzrok'), "R [m]", "Pr / Pzp [m]", "ΔHSO [m]", "R potr. [m]", "Vp / V doz [km/h]"],
                [[f"{TRAG[out['vp'][k]['tag']]}, {pg.SIDE_NAME[out['vp'][k]['side']]}", f"{m['s0']:.0f}–{m['s1']:.0f}", _T(m['uzrok']), f"{m['R']:.0f}" if m['R'] else _T("pravac"),
                  f"{m['Pr']:.0f} / {m['Pzp']:.0f}", f"{m['dHSO']:.2f}" if m['dHSO'] is not None else "–", f"{m['Rpotr']:.0f}" if m['Rpotr'] else "–", f"{m['V']:.0f} / {m['Vdoz']:.0f}"] for k, m in mr]))
    A(_T("## Uslov Pr (Pzp) ≥ X~d~ – put usporenja\n"))
    A(_T('Prema tački 3.4.2.1 Priloga 2 Pravilnika jedan od uslova bezbjednosti vožnje je da dužina raspoložive preglednosti Pr, odnosno zahtijevane preglednosti Pzp, bude veća ili jednaka dužini puta usporenja X~d~, tj. **Pr (Pzp) ≥ X~d~**. Dužina puta usporenja pri prelazu sa brzine V~1~ na V~2~ (slika 3-09, a = d = 0,8 m/s²) iznosi X~d~ = 0,1·V~sr~·ΔV, gdje je V~sr~ = (V~1~ + V~2~)/2, ΔV = V~1~ − V~2~ [km/h], X~d~ u [m]. Provjera se vrši na početku svake zone usporenja rezultirajućeg profila V~p~ (u smjeru vožnje), tj. na mjestu na kojem V~p~ počinje opadati.\n'))
    xr = []; xbad = 0; xznak = False
    for k in out["vp"]:
        for z in xd_rows(out, k):
            zn = z.get("znak")
            xr.append([k, f"{z['s0']:.0f}–{z['s1']:.0f}" + (" *" if zn else ""), f"{z['V1']:.0f} → {z['V2']:.0f}", f"{z['Xd']:.0f}", f"{z['Pzp']:.0f}", ("≥ " if z["trunc"] else "") + f"{z['Pr']:.0f}", "DA" if z["ok_pzp"] else ("znak" if zn else "NE"), "DA" if z["ok_pr"] else ("znak" if zn else "NE")])
            if not zn: xbad += (not z["ok_pzp"]) + (not z["ok_pr"])
            else: xznak = True
    if xr:
        A(tab(_T('Provjera uslova Pr (Pzp) ≥ X~d~ na zonama usporenja')))
        A(table(["Trag", _T('Zona usporenja od–do [m]'), "V~1~ → V~2~ [km/h]", "X~d~ [m]", "Pzp [m]", "Pr [m]", "Pzp ≥ X~d~", "Pr ≥ X~d~"], xr))
        if xznak: A(_T('\\* Usporenje propisano saobraćajnom signalizacijom (zone ograničenja brzine, naplatno mjesto), a ne geometrijom trase: vozač ga ne započinje zato što vidi prepreku ili krivinu, nego na osnovu znaka postavljenog na propisanoj udaljenosti, pa se uslov Pr (Pzp) ≥ X~d~ za te zone ne primjenjuje (oznaka „znak”). Najava naplate i ograničenja brzine treba da budu vidljivi najmanje na dužini zaustavne preglednosti.\n'))
        A(_T('Uslov je ispunjen na svim zonama usporenja.\n') if not xbad else _TF('Uslov nije ispunjen na {0} provjera; na tim mjestima treba povećati raspoloživu preglednost ili ublažiti prelaz brzine (npr. većim radijusom ili dužim elementom ispred krivine).\n', xbad))
    else:
        A(_T('U profilu V~p~ nema zona usporenja (V~p~ se ne smanjuje za više od 2 km/h), pa uslov Pr (Pzp) ≥ X~d~ nije potrebno provjeravati.\n'))
    seg("B")
    for k, R in out["vp"].items():
        if k in figs:
            fn[0] += 1; A(_TF('![]({0}){{width=16cm}}\n\n*Slika {1} – Dijagram brzine, zahtijevane, raspoložive i preticajne preglednosti – {2}, {3}*\n', os.path.basename(figs[k]), fn[0], TRAG[R['tag']], pg.SIDE_NAME[R['side']]))
    seg("C")
    A(_T('Mjesta na kojima raspoloživa preglednost nije dovoljna:\n'))
    dr = []
    for k, R in out["vp"].items():
        Z = AV(out, k)
        for lab, lst in (("vertikalna", Z["defV"]), ("horizontalna", Z["defH"] if R["A"]["has_ob"] else [])):
            for z in lst: dr.append([k, lab, f"{z['s0']:.0f}–{z['s1']:.0f}", f"{z['need']:.0f}", f"{z['dmin']:.0f}"])
    A(tab(_T('Zone nedovoljne preglednosti')))
    A(table(["Trag", "Vrsta", _T('Stacionaža od–do [m]'), "Potrebno [m]", _T('Min. raspoloživo [m]')], dr) if dr else _T('Nedovoljna preglednost nije utvrđena ni na jednom mjestu.\n'))
    A(_T('## Preticajna preglednost Pp\n'))
    if o["tip_puta"] == "razdvojeni":
        A(_T('Preticajna preglednost Pp i ostvareni procenat %Pp **nisu računati**, jer se na ovoj saobraćajnici ne primjenjuju. Dionica ima fizički razdvojene kolovoze, a svaki kolovoz ima voznu i preticajnu traku, pa preticanje ne zalazi u traku suprotnog toka. ') +
          (_T('Tabela 4-02 i 4-03 Priloga 2 Pravilnika (Pp = 260–600 m, minimalni %Pp = 20 %) odnose se na dvotračne puteve; na dvotračnim putevima računska brzina se može postići samo uz dovoljno preticajne preglednosti (tačka 3.3.2). ') if par["norma"] == "RS" else _T('Tačka 4.2.5.3 BiH Smjernica (Tabela 30 i minimalni procenat od > 25 % za tehničku grupu A) odnosi se na dvosmjerne puteve sa jednim kolovozom; ')) + _T('i međunarodna praksa (npr. AASHTO/Caltrans HDM, tačka 201.2) preglednost pri preticanju razmatra samo na dvotračnim putevima, a višetračne dionice projektuje prema zaustavnoj preglednosti. Za ovu saobraćajnicu mjerodavna je zahtijevana (zaustavna) preglednost Pzp iz poglavlja 2, a njeno ispunjenje u oba smjera vožnje prikazano je dijagramima raspoložive preglednosti Pr i tabelama u prethodnom poglavlju.\n'))
    else:
        if par["norma"] == "RS":
            A(_T('### Preticajna preglednost prema Pravilniku (Prilog 2, tačke 4.3 i 4.4)\n'))
            A(_T('Potrebne dužine preticajne preglednosti date su u tabeli 4-02 (za dvotračne puteve), a minimalni procenat u tabeli 4-03 (po smjeru vožnje).\n'))
            A(table(["Vri [km/h]"] + [str(int(k)) for k in sorted(map(int, PP_RS))], [["Pp [m]"] + [str(PP_RS[str(k)]) for k in sorted(map(int, PP_RS))]]))
            A(table(["Vr [km/h]", "40–100", "110, 120"], [["min %Pp", "20", "–"]]))
            A(_TF('Ostvareni procenat preticajne preglednosti određuje se po smjeru vožnje izrazom **%Pp = Σlpi / L · 100**, gdje je lpi dužina na kojoj je raspoloživa preglednost Pr ≥ Pp, a L ukupna dužina trase. Raspoloživa preglednost Pr određuje se sa mjesta oka vozača ho = {0} m. Zrake se crtaju **iz lijeve (preticajne) trake**, i za razdvojene osovine i za centralnu osovinu. Potrebna dužina Pp = {1} m za Vr = {2} km/h (tabela 4-02); minimum {3} % (tabela 4-03).\n', fm(par['h_oka'],2), fm(Pp_of(P.Vr, o)), fm(P.Vr), fm(o['min_proc'],0)))
        else:
            A(_T('### Obezbjeđenje preglednosti pri preticanju (BiH Smjernice, tačka 4.2.5.3)\n'))
            A(_T('> Na dvosmjernim putevima sa jednim kolovozom iz tehničke grupe A, potrebno je obezbijediti preglednost pri preticanju na dužini kojom se postiže predviđena dovoljna propusnost puta pri određenoj brzini putovanja. Ukoliko saobraćajnim dimenzionisanjem nije određena potrebna dužina dionica za obezbjeđenje preglednosti pri preticanju, najmanjom dužinom smatra se: > 25 % dužine puta za puteve tehničke grupe A i > 15 % dužine puta za puteve tehničke grupe B i C. U posebno složenim uslovima reljefa moguće je izostaviti navedene najmanje dužine, što mora biti određeno projektnim zadatkom. Na dužim usponima sa dodatnom trakom za spora vozila preticanje nije dozvoljeno pri kretanju nizbrdo.\n'))
            A(_T('Minimalne daljine preglednosti pri preticanju (Tabela 30 Smjernica):\n'))
            A(table(["V [km/h]", "40", "50", "60", "70", "80", "90", "100"], [["min Pp [m]", "–", "330", "380", "450", "520", "600", "680"]]))
            A(_TF('Zrake preglednosti pri preticanju crtaju se **iz lijeve (preticajne) trake**, i za razdvojene kolovoze (osovine) i za centralnu osovinu: oko vozača je {0} m iznad nivelete, visina predmeta {1}, a zraka polazi od ose oka vozača u lijevoj traci. Potrebna dužina Pp očitana je iz Tabele 30 za brzinu {2} (Vr = {3} km/h → Pp = {4} m); ostvareni %Pp je udio dužine trase na kojoj je raspoloživa preglednost ≥ Pp. Minimalni procenat za tehničku grupu {5} iznosi {6} %. Za razdvojene kolovoze analiza je pokazatelj kvaliteta trase (preticanje se vrši u okviru istog kolovoza), a izostavljanje minimalne dužine u posebno složenim uslovima mora biti određeno projektnim zadatkom.\n', fm(par['h_oka'],2), (fm(o['h_predmeta_preticanje'],2) + ' m (zadata)') if o['h_predmeta_preticanje'] is not None else (_T('h2 po Tabeli 29 (zavisi od Vp)') if par['h_auto'] else fm(par['h_prepreke'],2) + ' m'), 'Vr' if o['Pp_po']=='Vr' else 'Vp', fm(P.Vr), fm(Pp_of(P.Vr, o)), o['grupa'], fm(o['min_proc'],0)))
    if pp:
        A(tab(_T('Ostvareni procenat preticajne preglednosti %Pp')))
        A(table(["Trag", "Pp [m]", "Ostvareno %Pp", "Minimum [%]", "Uslov ispunjen", "Broj zona", _T('Najduža zona [m]')],
                [[f"{TRAG[r['tag']]}, {pg.SIDE_NAME[r['side']]}", fm(r["Pp"]), fm(r["pct"], 1), fm(o["min_proc"], 0), ("DA" if r["ok"] else "NE"), len(r["zones"]), fm(max(r["zlen"])) if r["zlen"] else "0"] for r in pp.values()]))
    seg("A")
    for k, R in out["vp"].items():
        A(_TF('### Tabela raspoložive preglednosti – {0}, {1}\n', TRAG[R['tag']], pg.SIDE_NAME[R['side']]))
        va = AV(out, k)["avail"]["rows"]; step = max(1, int(round(o["korak_tabela"] / float(par["korak_proracun"]))))
        pr = {x["i"]: x for x in pp[k]["rows"]} if k in pp else {}
        head = ["s [m]", "Vp [km/h]", _T('Nagib [%]'), "Pzp [m]", "Pr [m]", "Pr ≥ Pzp"] + (["Pp [m]", "Pr (preticanje) [m]", "Preticanje"] if pr else [])
        rr = []
        for v in va[::step]:
            row = [fm(v["s"]), fm(v["V"]), fm(v["g"], 2), fm(v["Lz"]), fm(v["D"]), "DA" if v["ok"] else "NE"]
            if pr and v["i"] in pr: x = pr[v["i"]]; row += [fm(x["Lz"]), fm(x["D"]), "DA" if x["ok"] else "NE"]
            elif pr: row += ["", "", ""]
            rr.append(row)
        A(tab(_TF('Numerički proračun ({0}, {1}) – korak {2} m', TRAG[R['tag']], pg.SIDE_NAME[R['side']], fm(o['korak_tabela']))))
        A(table(head, rr))
    seg("C")
    A(_T('# Model trase\n'))
    A(_T('Prostorni model projektovane trase u razmjeri R 1:1000 je ulazni podatak za optičke analize. Model čine osovine kolovoza, ivice kolovoza (crvene linije debljine 0,3 mm u razmjeri crteža), linije prepreka uz kolovoz i zrake preglednosti, u DXF formatu (otvara se u AutoCAD-u, snima kao DWG po potrebi). Grafički prilozi dati su u Sadržaju grafičkih priloga.\n'))
    A("# Vizuelizacija\n")
    A(_T('Rezultati se vizuelizuju numeričkim modelom: situacioni prikaz zraka preglednosti po tragovima i dijagrami po stacionaži koji prate profil brzina. Prednost numeričkog modela je brza provjera varijantnih rješenja uz ponovni proračun cijele dionice.\n'))
    A(_T('# Sadržaj i uslovi obrade projektne dokumentacije\n'))
    A(_T('Sadržaj elaborata definisan je regulativom i propisima navedenim u Opštem dijelu Projektnog zadatka (tačka 3.11) i ostalim pravilnicima i propisima iz ove oblasti. Pored grafičkih priloga u razmjeri R 1:1000 dat je kompletan numerički proračun u tabelarnoj formi (Word i Excel).\n'))
    seg("B")
    A(_T('## Sadržaj grafičkih priloga\n'))
    A(tab(_T('Sadržaj grafičkih priloga')))
    A(table(["Br.", "Naziv priloga", "Razmjera", "Format", _T('Datoteka')], [[a, b, c, d, e] for a, b, c, d, e in att]))
    seg("C")
    A(_T('## Korištena regulativa\n'))
    if nmne:
        A("\n".join(f"{n_ + 1}. {t_}" for n_, t_ in enumerate(NM.izvori)) + "\n")
    else:
        A(_T('1. Smjernice za projektovanje, građenje, održavanje i nadzor na putevima u BiH – Geometrijski elementi (1-1-3), tačka 4.2.5 Preglednost pri preticanju, Tabela 8.\n2. Pravilnik o uslovima koje sa aspekta bezbjednosti saobraćaja moraju da ispunjavaju putni objekti i drugi elementi javnog puta (Sl. glasnik RS 50/2011), Prilog 1 tač. 6.1.3 i Prilog 2.\n3. Smjernice za projektovanje puteva u Republici Srbiji – Projektni elementi puta (JP Putevi Srbije), Tabela 4.2.4.\n4. Stančerić, I., Majstorović, I., Stepan, Ž., Bezina, Š.: Influence of Roadside Safety Barriers on Available Sight Distance, Transportation Research Procedia 91 (2025) 600–607.\n5. Stančerić, I., Majstorović, I., Stepan, Ž.: Assessing the Impact of Roadside and Median Safety Barriers on Available Sight Distance on Croatian Motorways, Infrastructures 11 (2026) 316.\n'))
    return "".join(x.rstrip("\n") + "\n\n" for x in md)


def make(P, cases, par, out, cfg, outdir, name, files, log=print):
    from . import report
    o = opt_par(cfg); rs = par["norma"] == "RS"
    if not o["Pp_tablica"]: o["Pp_tablica"] = sorted((float(k), float(v)) for k, v in (PP_RS if rs else PP_BIH).items())
    if "min_proc" not in (cfg.get("optika") or {}) and rs: o["min_proc"] = MIN_RS
    if o["tip_puta"] == "auto": o["tip_puta"] = "dvosmjerni" if any(getattr(c, "role", "") == 'osovina' for c in cases) else "razdvojeni"
    log(_TF('Tip puta za preticanje: {0}', o['tip_puta']) + (_T(' – preticajna preglednost se ne računa (razdvojeni kolovozi: vozna i preticajna traka)') if o["tip_puta"] == "razdvojeni" else ""))
    pp = run_pp(P, par, out, o, log) if o["tip_puta"] == "dvosmjerni" else {}
    outs = make_png(P, par, out, pp, o, outdir, name, log)
    if pp:
        xp = os.path.join(outdir, _TF("Optika_preticanje_{0}.xlsx", name)); write_xlsx(xp, P, par, out, pp, o); outs.append(xp)
    figs = {k: os.path.join(outdir, _TF("Optika_dijagram_{0}_{1}.png", name, k)) for k in out["vp"]}
    from . import preglednost_crtez as pgc
    dp = os.path.join(outdir, _TF('Preglednost_preticanje_{0}.dxf', name))
    from . import preglednost_dijagram as pgd
    if pp: pgc.draw(P, cases, par, {k: r["E"] for k, r in pp.items()}, cfg, dp, mode="ocek", log=log, title=_T('PREGLEDNOST PRI PRETICANJU – zrake iz lijeve (preticajne) trake')); outs.append(dp)
    att = attachments(outdir, name, list(files) + outs)
    md = build_md(P, par, out, pp, o, cfg, figs, att, name)
    docx = os.path.join(outdir, _TF("Opticke_analize_{0}.docx", name))
    with tempfile.TemporaryDirectory() as td:
        fd = os.path.join(td, "fig"); os.makedirs(fd)
        for f in figs.values(): shutil.copy(f, fd)
        md = re.sub(r"\]\(([^)/]+\.png)\)", r"](fig/\1)", md)
        mdp = os.path.join(td, "doc.md"); open(mdp, "w", encoding="utf-8").write(md)
        raw = os.path.join(td, "raw.docx"); report.run_pandoc(mdp, raw, td, os.path.join(report.HERE, "data", "ref.docx"))
        report.postprocess(raw, docx, _TF('Optičke analize | {0}', cfg.get('projekat', '')), okvir=report._okvir(cfg, 'optika'))
    log(_TF("Word: {0}", docx)); outs.append(docx)
    tp = cfg.get("template") or {}
    if tp.get("file"):
        from . import template_export
        md2 = build_md(P, par, out, pp, o, cfg, figs, att, name, template_mode=True)
        d2 = os.path.join(outdir, _TF("Opticke_analize_{0}_po_templateu.docx", name))
        with tempfile.TemporaryDirectory() as td:
            fd = os.path.join(td, "fig"); os.makedirs(fd)
            for f in figs.values(): shutil.copy(f, fd)
            md2 = re.sub(r"\]\(([^)/]+\.png)\)", r"](fig/\1)", md2)
            mdp = os.path.join(td, "doc.md"); open(mdp, "w", encoding="utf-8").write(md2)
            raw = os.path.join(td, "raw.docx")
            import subprocess
            from .paths import find_pandoc
            cmd = [find_pandoc(), mdp, "-f", "markdown+pipe_tables+tex_math_dollars+subscript+raw_attribute", "-o", raw, f"--reference-doc={os.path.join(report.HERE, 'data', 'ref.docx')}", "--number-sections", f"--resource-path={td}"]
            rr = subprocess.run(cmd, capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if rr.returncode != 0: raise RuntimeError(_T('Pandoc greška: ') + rr.stderr[:2000])
            t2 = dict(tp); t2["naslov_izvjestaj"] = _T('Optičke analize / Optical Analyses'); t2["naslov_numericki"] = _T('Numerički proračun preglednosti / Numerical Calculation of Sight Distances'); t2["naslov_graficki"] = _T('Grafički prilozi – optičke analize / Graphical Appendices – Optical Analyses')
            if tp.get("folder_sr_optika"): t2["folder_sr"] = tp["folder_sr_optika"]
            if tp.get("folder_en_optika"): t2["folder_en"] = tp["folder_en_optika"]
            template_export.export(raw, t2, d2, log)
        outs.append(d2)
    return outs, pp
