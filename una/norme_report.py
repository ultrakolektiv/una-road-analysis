"""Tekst elaborata za norme iz una.norme (sve osim MNE, za koju postoji detaljan tekst u report.py):
metodologija određivanja brzine i provjere elemenata trase prema izabranoj normi."""
import math
import numpy as np
from .i18n import _T, _TF


def lit_brojevi(NM, n0):
    """Brojevi literature za izvore norme (dodaju se iza osnovne literature, od n0 + 1)."""
    return {s: n0 + 1 + i for i, s in enumerate(NM.izvori)}


def _ref(L):
    return "[" + ", ".join(str(v) for v in L.values()) + "]" if L else ""


def metoda_md(P, NM, cases, maxVr, fm, tbl, newtab, L):
    """Poglavlje 'Metoda određivanja brzine' za izabranu normu."""
    md = []; A = md.append; r = _ref(L)
    A(_TF('\n## Metoda određivanja brzine – {0}\n', NM.kratko))
    A(_TF('Elaborat je urađen prema normi **{0}** {1} ({2}), kategorija puta: **{3}**. Mjerodavna brzina u normi je *{4}*; u tabelama i dijagramima ovog elaborata označena je sa V~p~, a osnovna brzina kategorije sa V~r~ = {5} km/h.\n',
          NM.naziv, r, _T(NM.zemlja), _T(NM.K.get("naziv", NM.kat or "–")), NM.pojam_brzine, fm(P.Vr, 0)))
    if NM.kinematika:
        A(_TF('Profil brzine određuje se po elementima trase: na pravcima i krivinama velikog radijusa brzina je jednaka gornjoj granici {0} km/h, a na krivini manjeg radijusa brzina se dobija iz odnosa brzina – radijus (tabela dolje). Između elemenata brzina se mijenja konstantnim ubrzanjem a = {1} m/s² i usporenjem d = {2} m/s²:\n\n$$v_2 = \\sqrt{{v_1^2 \\pm 2\\,a\\,s}}$$\n\ngdje je: v~1~, v~2~ – brzina na početku i kraju puta s [m/s]; a – ubrzanje, odnosno usporenje [m/s²]; s – pređeni put [m].\n',
              fm(maxVr, 0), fm(P.a, 2), fm(P.d, 2)))
    else:
        A(_TF('Norma ne propisuje kinematski profil brzine: brzina dionice je brzina kategorije ({0} km/h), a krivina čiji je radijus manji od najmanjeg za tu brzinu ima nižu brzinu, koja se dobija iz odnosa brzina – radijus (tabela dolje). Brzina se mijenja na granici elementa.\n', fm(maxVr, 0)))
    A(_T('Odnos brzine i radijusa proizlazi iz ravnoteže sila u krivini:\n\n$$V^2 = 127\\,R\\,\\left(f_t(V) + \\frac{q}{100}\\right)$$\n\ngdje je: V – brzina [km/h]; R – radijus krivine [m]; f~t~(V) – iskoristivi koeficijent bočnog trenja; q – poprečni nagib [%].\n'))
    Vs = [v for v in range(40, int(min(maxVr, 140)) + 1, 10)]
    if Vs and Vs[-1] != int(maxVr) and maxVr <= 150: Vs.append(int(round(maxVr)))
    rows = [["R [m]"] + [fm(NM.R_of_V(v), 0) for v in Vs], ["R~min~ [m]"] + [fm(NM.Rmin(v), 0) for v in Vs],
            ["P~z~ (i = 0 %) [m]"] + [fm(NM.Pz(v, 0.0), 0) for v in Vs]]
    A(newtab(_TF('Odnos brzina – radijus i zaustavna preglednost prema normi {0}', NM.kratko),
             _T('V – brzina; R – radijus pri kojem brzina iz odnosa brzina–radijus iznosi V; R~min~ – najmanji dozvoljeni radijus za brzinu V; P~z~ – zaustavna preglednost na horizontalnoj niveleti.')))
    A(tbl(["V [km/h]"] + [str(v) for v in Vs], rows))
    A(_TF('Brzina za radijus između tabličnih vrijednosti dobija se linearnom interpolacijom (u proračunu se koristi gusta tabela s korakom 2,5 km/h). Podužni nagib {0} na brzinu.\n',
          _T('ne utiče') if NM.vp_G(0) > 500 else _T('utiče')))
    if NM.napomene:
        A(_T('**Napomene uz primjenu norme:**\n'))
        for t in NM.napomene: A("- " + _T(t))
        A("")
    nep = NM.neprovjereno()
    if nep:
        A(_TF('**Upozorenje:** sljedeće grupe vrijednosti norme {0} preuzete su iz sekundarnih izvora i nisu provjerene u originalnom tekstu propisa: {1}. Prije predaje elaborata treba ih potvrditi u originalu.\n',
              NM.kratko, ", ".join(_T(x) for x in nep)))
    return "\n".join(md) + "\n"


def provjere(P, NM, cases):
    """Provjere elemenata trase prema normi, po slučaju (smjeru vožnje)."""
    out = {}
    for c in cases:
        ax = c.axis; H = []; V_ = []
        els = [e for e in ax.elems if e["s1"] > c.SA and e["s0"] < c.SB and e["L"] > 0.5]
        for k, e in enumerate(els):
            if e["typ"] != "KRUZNI_LUK": continue
            a = max(e["s0"], c.SA); b = min(e["s1"], c.SB); m = (c.S >= a - 1e-9) & (c.S <= b + 1e-9)
            if not m.any(): continue
            R = abs(e["R0"]); Vel = float(c.V[m].min()); Vd = float(c.VMX[m].min())
            Vc = Vel if NM.kinematika else Vd                                  # brzina za provjeru: brzina elementa (profil) ili brzina kategorije
            Rmn = NM.Rmin(float(NM.K.get("Vmin", Vd)) if NM.kod == "IT" else Vd)
            qa = abs(ax.cross((a + b) / 2)); qr = NM.q_potr(R, Vc)
            cl = [x for x in (els[k - 1] if k > 0 else None, els[k + 1] if k + 1 < len(els) else None) if x is not None and x["typ"] == "PRIJELAZNICA"]
            Am = NM.A_min(R, Vc); AM = NM.A_max(R, Vc)
            As = [x["A"] for x in cl if x.get("A")]
            okA = None if Am is None or not As else all(Am - 1e-6 <= x and (AM is None or x <= AM + 1e-6) for x in As)
            H.append(dict(no=e.get("kno", e["no"]), R=R, s0=e["s0"], s1=e["s1"], V=Vel, Vc=Vc, Rmin=Rmn, okR=R >= Rmn - 1e-6, qa=qa, qr=qr,
                          okq=None if qr is None else qa >= round(qr, 1) - 0.05, A=As, Amin=Am, Amax=AM, okA=okA))
        for i, p in enumerate(ax.pis):
            s_pi, z_pi, Rv, g_out, TZ, TK = p
            if Rv <= 0 or not (c.SA <= s_pi <= c.SB) or TK <= TZ: continue
            g_in = ax.pis[i - 1][3] if i > 0 else g_out
            konv = (g_out - g_in) < 0
            j = int(np.argmin(np.abs(c.S - s_pi))); Vh = float(c.V[j]) if NM.kinematika else float(c.VMX[j])
            Rq = NM.Rv_konv(Vh) if konv else NM.Rv_konk(Vh)
            V_.append(dict(s=s_pi, Rv=abs(Rv), konv=konv, V=Vh, Rq=Rq, ok=None if Rq is None else abs(Rv) >= Rq - 1e-6))
        gm = float(np.abs(c.G).max()); im = NM.i_max(float(c.VMX.max()))
        U = [dict(kind=u["kind"], R=u["R"], V=float(c.V[(c.S >= max(u["s0"], c.SA) - 1e-9) & (c.S <= min(u["s1"], c.SB) + 1e-9)].min()) if u["kind"] == "K" else float(c.VMX.max()), L=u["s1"] - u["s0"])
             for u in c.units if ((c.S >= max(u["s0"], c.SA) - 1e-9) & (c.S <= min(u["s1"], c.SB) + 1e-9)).any()]
        out[c.key] = dict(H=H, V=V_, gmax=gm, imax=im, okI=None if im is None else gm <= im + 1e-6, K=NM.konzistentnost(U))
    return out


def provjere_md(P, NM, cases, fm, tbl, newtab, L):
    PR = provjere(P, NM, cases); md = []; A = md.append; r = _ref(L)
    da = lambda x: "–" if x is None else (_T("da") if x else "NE")
    A(_TF('\n## Provjera elemenata trase prema normi {0}\n', NM.kratko))
    A(_TF('Elementi trase provjereni su prema normi {0} {1}: najmanji radijus, poprečni nagib na krivini, parametar prijelaznice, radijusi vertikalnih krivina, najveći podužni nagib i (gdje ga norma propisuje) kriterij konzistentnosti. Brzina za provjeru je {2}.\n',
          NM.kratko, r, _T('brzina elementa iz profila V~p~') if NM.kinematika else _T('brzina kategorije (na krivini s nižom brzinom – ta brzina)')))
    nH = nV = 0
    for c in cases:
        p = PR[c.key]
        if p["H"]:
            A(newtab(_TF('Kružni lukovi – {0}: {1}', c.key, c.label)))
            A(tbl([_T('Luk br.'), "R [m]", "V~p~ [km/h]", "V za provjeru", "R~min~ [m]", "R ≥ R~min~", "q prim. [%]", "q potr. [%]", "q ≥ q~potr~", "A [m]", "A~min~ [m]", "A~max~ [m]", "A u granicama"],
                  [[h["no"], fm(h["R"], 1), fm(h["V"], 1), fm(h["Vc"], 1), fm(h["Rmin"], 0), da(h["okR"]), fm(h["qa"], 1), "–" if h["qr"] is None else fm(h["qr"], 2), da(h["okq"]),
                    " / ".join(fm(x, 0) for x in h["A"]) or "–", "–" if h["Amin"] is None else fm(h["Amin"], 0), "–" if h["Amax"] is None else fm(h["Amax"], 0), da(h["okA"])] for h in p["H"]]))
            nH += sum(1 for h in p["H"] if h["okR"] is False or h["okq"] is False or h["okA"] is False)
        if p["V"]:
            A(newtab(_TF('Vertikalne krivine – {0}: {1}', c.key, c.label)))
            A(tbl([_T('Prelomna tačka st. [m]'), _T('Vrsta'), "R~v~ [m]", "V [km/h]", "R~v,min~ [m]", "R~v~ ≥ R~v,min~"],
                  [[fm(v["s"], 1), _T("konveksna") if v["konv"] else _T("konkavna"), fm(v["Rv"], 0), fm(v["V"], 1), "–" if v["Rq"] is None else fm(v["Rq"], 0), da(v["ok"])] for v in p["V"]]))
            nV += sum(1 for v in p["V"] if v["ok"] is False)
    A(newtab(_T('Najveći podužni nagib i konzistentnost')))
    A(tbl([_T('Slučaj'), _T('max |i| [%]'), _T('i~max~ norme [%]'), _T('Uslov'), _T('Konzistentnost (kriterij norme)')],
          [[c.key, fm(PR[c.key]["gmax"], 2), "–" if PR[c.key]["imax"] is None else fm(PR[c.key]["imax"], 1), da(PR[c.key]["okI"]),
            ("; ".join(k["opis"] + ("" if k["ok"] else " – NE") for k in PR[c.key]["K"] if not k["ok"]) or (_T("zadovoljeno") if PR[c.key]["K"] else "–"))] for c in cases]))
    A(_TF('**Zaključak provjere:** kružni lukovi s neispunjenim uslovom: {0}; vertikalne krivine s neispunjenim uslovom: {1}. Kolone s oznakom „–” znače da norma tu vrijednost ne propisuje ili da je nema u dostupnim izvorima.\n', nH, nV))
    return "\n".join(md) + "\n"


def optika_pz_md(NM, par, fm, table, L):
    """Opis zahtijevane zaustavne preglednosti i visina u elaboratu optičkih analiza (norme osim MNE)."""
    md = []; A = md.append; r = _ref(L)
    A(_TF('Zahtijevana zaustavna preglednost P~zp~ određuje se prema normi **{0}** {1} u svakom presjeku trase, za brzinu V~p~ iz profila brzine i podužni nagib i u smjeru vožnje (+ uspon). Oko vozača je {2} m iznad kolovoza, a predmet (prepreka) {3} m{4}.\n',
          NM.kratko, r, fm(par["h_oka"], 2), fm(NM.h_pred(100.0), 2),
          _T(', oko je 1,50 m od lijeve ivice vozne trake') if NM.oko[0] == "od_lijeve_ivice" else _T(', oko je na sredini vozne trake')))
    gs = [-6, -4, -2, 0, 2, 4, 6]
    A(table(["V [km/h]"] + [f"i = {g:+d} %" for g in gs], [[fm(v, 0)] + [fm(NM.Pz(v, g) + par.get("dodatak_L", 0.0), 0) for g in gs] for v in range(40, 141, 10)]))
    for t in NM.napomene: A("- " + _T(t))
    return "\n".join(md) + "\n"
