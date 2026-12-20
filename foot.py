"""Tirs et tirs cadrés : face à face entre deux équipes (données ESPN, non officielles)."""
from concurrent.futures import ThreadPoolExecutor
from html import escape

import math

import pandas as pd
import requests
import streamlit as st

LIGUES = {
    "Ligue des champions": "uefa.champions",
    "Europa League": "uefa.europa",
    "Conference League": "uefa.europa.conf",
    "EFL Cup (Carabao)": "eng.league_cup",
    "FA Cup": "eng.fa",
    "Coupe de France": "fra.coupe_de_france",
    "Copa del Rey": "esp.copa_del_rey",
    "Coupe d’Italie": "ita.coppa_italia",
    "Coupe d’Allemagne": "ger.dfb_pokal",
    "King’s Cup (Arabie)": "ksa.kings.cup",
    "Saudi Pro League": "ksa.1",
    "Ligue 1": "fra.1",
    "Premier League": "eng.1",
    "Liga": "esp.1",
    "Serie A": "ita.1",
    "Bundesliga": "ger.1",
    "Liga Portugal": "por.1",
    "Eredivisie": "ned.1",
}
BASE = "https://site.api.espn.com/apis"

st.set_page_config(page_title="La Lucarne", page_icon="⚽")
st.markdown("""<style>
.entete{background:linear-gradient(120deg,#6a11cb,#ff2e93 55%,#ff8a00);box-shadow:0 8px 30px #ff2e9366;border-radius:22px;padding:22px;color:#fff;text-align:center;margin-bottom:14px}
.titre{font-size:40px;font-weight:900;font-style:italic;letter-spacing:-1px}
.titre span{color:#39ff88}
.duel{background:linear-gradient(160deg,#1b1045,#082f49);border:2px solid #39ff88;box-shadow:0 0 22px #39ff8855;border-radius:22px;padding:16px;color:#fff;margin-bottom:12px}
.clubs{display:flex;justify-content:space-between;align-items:center;text-align:center;font-weight:800}
.clubs div{width:40%}
.clubs img{width:64px;display:block;margin:0 auto 6px}
.sel{display:flex;justify-content:space-between;align-items:center;background:linear-gradient(90deg,#1b1045,#3b0764);border-left:6px solid #39ff88;border-radius:14px;padding:10px 14px;margin-bottom:8px;color:#fff}
.sel b{font-size:22px;color:#39ff88}
.stat{text-align:center;font-size:13px;color:#cbd5ff;margin-top:14px}
.chiffres{display:flex;justify-content:space-between;font-size:22px;font-weight:900}
.barre{display:flex;height:10px;gap:3px}
.barre div{border-radius:5px}
</style>
<div class="entete"><div class="titre">La <span>Lucarne</span> ⚽</div>Le duel avant le coup d’envoi</div>""", unsafe_allow_html=True)


@st.cache_data(ttl=3600, show_spinner=False)
def lire(url):
    r = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    return r.json()


def equipes(ligue):
    data = lire(f"{BASE}/site/v2/sports/soccer/{ligue}/teams")
    return {t["team"]["displayName"]: str(t["team"]["id"])
            for t in data["sports"][0]["leagues"][0]["teams"]}


@st.cache_data(ttl=86400)
def logos(ligue):
    data = lire(f"{BASE}/site/v2/sports/soccer/{ligue}/teams")
    return {str(t["team"]["id"]): t["team"].get("logos", [{}])[0].get("href", "")
            for t in data["sports"][0]["leagues"][0]["teams"]}


def valeurs(stats):
    return {s["name"]: s.get("value", s.get("displayValue", 0)) for s in stats}


def matchs(ligue, equipe, nb, lieu):
    """Derniers matchs terminés : tirs de l'équipe, tirs concédés et tirs des joueurs."""
    events = []
    for slug in (LIGUES.values() if ligue == "toutes" else [ligue]):
        try:
            data = lire(f"{BASE}/site/v2/sports/soccer/{slug}/teams/{equipe}/schedule")
        except Exception:
            if ligue != "toutes":
                raise
            continue
        events += [(e["date"], slug, e) for e in data.get("events", [])]
    finis = []
    for _, slug, e in sorted(events, key=lambda x: x[0], reverse=True):
        c = e["competitions"][0]
        moi = next((x for x in c["competitors"] if str(x["team"]["id"]) == equipe), None)
        if moi and c["status"]["type"]["completed"] and lieu in ("tous", moi["homeAway"]):
            finis.append((slug, e["id"]))
    lignes, joueurs = [], []
    for slug, ev in finis[:nb]:
        s = lire(f"{BASE}/site/v2/sports/soccer/{slug}/summary?event={ev}")
        ligne = {}
        for t in s.get("boxscore", {}).get("teams", []):
            v = valeurs(t.get("statistics", []))
            suffixe = "pour" if str(t["team"]["id"]) == equipe else "contre"
            if "totalShots" in v and "shotsOnTarget" in v:
                ligne[f"tirs_{suffixe}"] = float(v["totalShots"])
                ligne[f"cadres_{suffixe}"] = float(v["shotsOnTarget"])
        if len(ligne) == 4:
            lignes.append(ligne)
        for r in s.get("rosters", []):
            if str(r["team"]["id"]) != equipe:
                continue
            for p in r.get("roster", []):
                if p.get("starter") or p.get("subbedIn"):
                    v = valeurs(p.get("stats", []))
                    joueurs.append({"Joueur": p["athlete"]["displayName"],
                                    "tirs": float(v.get("totalShots", 0)),
                                    "cadres": float(v.get("shotsOnTarget", 0)),
                                    "buts": float(v.get("totalGoals", 0))})
    return pd.DataFrame(lignes), pd.DataFrame(joueurs)


def pression(ligue, equipe):
    coupes = ("eng.league_cup", "eng.fa", "fra.coupe_de_france", "esp.copa_del_rey",
              "ita.coppa_italia", "ger.dfb_pokal", "ksa.kings.cup")
    if ligue in coupes:
        return "🔥 Sous pression : coupe à élimination, il faut se qualifier"
    data = lire(f"{BASE}/v2/sports/soccer/{ligue}/standings")
    table = []
    for e in data["children"][0]["standings"]["entries"]:
        v = valeurs(e["stats"])
        table.append((int(v["rank"]), int(v["points"]), str(e["team"]["id"])))
    table.sort()
    moi = next((t for t in table if t[2] == equipe), None)
    if not moi:
        return "Classement indisponible"
    rang, pts, _ = moi
    if ligue.startswith("uefa."):
        zones = [(8, "la qualification directe (top 8)"), (24, "les barrages (top 24)")]
    else:
        zones = [(1, "la première place"), (4, "le top 4"), (len(table) - 3, "le maintien")]
    alertes = []
    for limite, nom in zones:
        if len(table) <= limite:
            continue
        dedans = rang <= limite
        ecart = pts - table[limite][1] if dedans else table[limite - 1][1] - pts
        if ecart <= 3 and not (limite == 1 and dedans and ecart > 1):
            alertes.append(f"{ecart} pt {'d’avance' if dedans else 'de retard'} sur {nom}")
    etat = "🔥 Sous pression : " + ", ".join(alertes) if alertes else "Pas de pression immédiate"
    return f"{rang}e, {pts} pts. {etat}"


def forme(equipe):
    try:
        return matchs("toutes", equipe[1], nb, "tous")[0]
    except Exception:
        return None


def forme2(equipe):
    try:
        return matchs("toutes", equipe[1], 5, "tous")
    except Exception:
        return None, None


def probas(a, b):
    """Probabilités estimées à partir des tirs cadrés (loi de Poisson, estimation simple)."""
    la = 0.32 * (a["cadres_pour"].mean() + b["cadres_contre"].mean()) / 2 * 1.1
    lb = 0.32 * (b["cadres_pour"].mean() + a["cadres_contre"].mean()) / 2 * 0.95
    pa = [math.exp(-la) * la ** k / math.factorial(k) for k in range(9)]
    pb = [math.exp(-lb) * lb ** k / math.factorial(k) for k in range(9)]
    r = dict.fromkeys(["1", "N", "2", "+1,5", "+2,5"], 0.0)
    for i in range(9):
        for j in range(9):
            p = pa[i] * pb[j]
            r["1" if i > j else "N" if i == j else "2"] += p
            r["+1,5"] += p * (i + j >= 2)
            r["+2,5"] += p * (i + j >= 3)
    t = r["1"] + r["N"] + r["2"]
    r = {k: v / t for k, v in r.items()}
    return {"Victoire domicile": r["1"], "Match nul": r["N"], "Victoire extérieur": r["2"],
            "Domicile ou nul": r["1"] + r["N"], "Extérieur ou nul": r["2"] + r["N"],
            "Plus de 1,5 buts": r["+1,5"], "Plus de 2,5 buts": r["+2,5"], "Moins de 2,5 buts": 1 - r["+2,5"]}, la, lb


def charger(comps):
    jour = pd.Timestamp.now(tz="Europe/Paris").strftime("%Y%m%d")
    liste = []
    for comp in comps:
        try:
            events = lire(f"{BASE}/site/v2/sports/soccer/{LIGUES[comp]}/scoreboard?dates={jour}").get("events", [])
        except Exception:
            continue
        for e in events:
            c = e["competitions"][0]["competitors"]
            dom = next(x for x in c if x["homeAway"] == "home")["team"]
            ext = next(x for x in c if x["homeAway"] == "away")["team"]
            liste.append((comp, (dom["displayName"], str(dom["id"])), (ext["displayName"], str(ext["id"]))))
    with ThreadPoolExecutor(max_workers=4) as pool:
        formes = list(pool.map(forme2, [x for _, d, e in liste for x in (d, e)]))
    res = []
    for i, (comp, d, e) in enumerate(liste):
        (a, ja), (b, jb) = formes[2 * i], formes[2 * i + 1]
        if a is not None and b is not None and len(a) >= 3 and len(b) >= 3:
            p, la, lb = probas(a, b)
            res.append({"comp": comp, "dom": d[0], "ext": e[0], "p": p, "la": la, "lb": lb, "a": a, "b": b, "ja": ja, "jb": jb})
    return res


def carte_pari(titre, pari, p, detail):
    st.markdown(f'<div class="duel"><div class="stat">{escape(titre)}</div><div class="chiffres"><span>{escape(pari)}</span><span>{p:.0%}</span></div>'
                f'<div class="barre"><div style="width:{p:.0%};background:#39ff88"></div></div><div class="stat">{escape(detail)}</div></div>',
                unsafe_allow_html=True)


page = st.pills("Rubrique", ["⚔️ Duel", "🔥 Sélections du jour", "💰 Montantes"], default="⚔️ Duel") or "⚔️ Duel"
if page == "💰 Montantes":
    mode = st.pills("Choix", ["Montante cote 2+", "Cote 1,5 par match", "Analyse d'un match"], default="Montante cote 2+") or "Montante cote 2+"
    comps = st.multiselect("Compétitions", list(LIGUES), default=list(LIGUES)[:4], key="mc")
    st.caption("Les cotes sont estimées par le modèle (1 divisé par la probabilité) : compare avec celles de ton bookmaker.")
    if st.button("Analyser les matchs du jour", type="primary"):
        with st.spinner("Analyse en cours…"):
            jeux = charger(comps)
        if not jeux:
            st.info("Aucun match exploitable aujourd'hui dans ces compétitions.")
            st.stop()
        if mode == "Analyse d'un match":
            for g in jeux:
                p = g["p"]
                st.markdown(f"#### {g['dom']} - {g['ext']}")
                st.caption(g["comp"])
                c1, c2, c3 = st.columns(3)
                c1.metric("Victoire " + g["dom"][:10], f"{p['Victoire domicile']:.0%}")
                c2.metric("Nul", f"{p['Match nul']:.0%}")
                c3.metric("Victoire " + g["ext"][:10], f"{p['Victoire extérieur']:.0%}")
                st.write(f"**Tirs cadrés attendus** : {g['dom']} {g['a']['cadres_pour'].mean():.1f}, {g['ext']} {g['b']['cadres_pour'].mean():.1f}")
                for nom, j in ((g["dom"], g["ja"]), (g["ext"], g["jb"])):
                    if j is None or j.empty:
                        continue
                    t = j.assign(but=j["buts"] >= 1).groupby("Joueur").agg(Matchs=("tirs", "size"), But=("but", "mean"), Cadrés=("cadres", "mean"))
                    t = t[t["Matchs"] >= 2].sort_values(["But", "Cadrés"], ascending=False).head(3)
                    for joueur, r in t.iterrows():
                        carte_pari(f"Buteur probable · {nom}", joueur, r["But"], f"A marqué dans {r['But']:.0%} de ses {int(r['Matchs'])} derniers matchs · {r['Cadrés']:.1f} tir cadré par match")
        else:
            picks = []
            for g in jeux:
                options = [(p, k) for k, p in g["p"].items() if mode == "Montante cote 2+" or 1 / p >= 1.5]
                if mode == "Montante cote 2+":
                    options = [(p, k) for p, k in options if p >= 0.5]
                if options:
                    p, k = max(options)
                    picks.append((p, k, g))
            picks.sort(key=lambda x: -x[0])
            total, cote, gardes = 1.0, 1.0, []
            for p, k, g in picks:
                gardes.append((p, k, g))
                total *= p
                cote *= 1 / p
                if mode == "Montante cote 2+" and cote >= 2:
                    break
            for p, k, g in gardes:
                carte_pari(f"{g['dom']} - {g['ext']} · {g['comp']}", k, p, f"Cote estimée {1 / p:.2f}")
            if gardes:
                st.write(f"**Combiné de {len(gardes)} pari(s)** : cote estimée {cote:.2f}, chances estimées {total:.0%}.")
            else:
                st.info("Aucun pari ne correspond à ces critères aujourd'hui.")
        st.warning("Estimation simple basée sur les tirs cadrés récents : elle ignore les blessés, les suspensions et les enjeux. Ne mise que ce que tu peux perdre.")
    st.stop()
if page == "🔥 Sélections du jour":
    choix = st.multiselect("Compétitions", list(LIGUES), default=list(LIGUES)[:4])
    pct = st.slider("Taux de réussite minimum (%)", 50, 100, 80, 10)
    nb = st.pills("Derniers matchs", [5, 10], default=5) or 5
    if st.button("Générer les sélections", type="primary"):
        jour = pd.Timestamp.now(tz="Europe/Paris").strftime("%Y%m%d")
        trouve = False
        for comp in choix:
            try:
                events = lire(f"{BASE}/site/v2/sports/soccer/{LIGUES[comp]}/scoreboard?dates={jour}").get("events", [])
            except Exception:
                st.warning(f"{comp} : ESPN n’a pas répondu.")
                continue
            for e in events:
                clubs = [(c["team"]["displayName"], str(c["team"]["id"]))
                         for c in e["competitions"][0]["competitors"]]
                trouve = True
                with st.spinner(e["name"]), ThreadPoolExecutor(max_workers=2) as pool:
                    formes = list(pool.map(forme, clubs))
                st.markdown(f"#### {e['name']}")
                st.caption(comp)
                for (nom, _), d in zip(clubs, formes):
                    if d is None or len(d) < nb - 1:
                        st.write(f"{nom} : pas assez de stats.")
                        continue
                    k = -(-pct * len(d) // 100)
                    for libelle, col in [("tirs", "tirs_pour"), ("tirs cadrés", "cadres_pour")]:
                        ligne = int(d[col].sort_values(ascending=False).iloc[k - 1])
                        if ligne < 1:
                            continue
                        ok = int((d[col] >= ligne).sum())
                        st.markdown(f'<div class="sel"><span>{escape(nom)}<br><small>{ok} matchs sur {len(d)}</small></span>'
                                    f'<b>{ligne}+ {libelle}</b></div>', unsafe_allow_html=True)
        if not trouve:
            st.info("Aucun match aujourd’hui dans ces compétitions.")
        st.caption("Des taux passés, pas des chances de gagner : l’adversaire et la composition comptent.")
    st.stop()

ligue = LIGUES[st.selectbox("Compétition", list(LIGUES))]
try:
    liste = equipes(ligue)
except Exception as e:
    st.error(f"ESPN n'a pas répondu : {e}")
    st.stop()

nom_a = st.selectbox("Équipe à domicile", sorted(liste), index=None)
nom_b = st.selectbox("Équipe à l'extérieur", sorted(liste), index=None)
source = st.pills("Stats sur", ["Toutes compétitions", "Celle choisie"],
                  default="Toutes compétitions") or "Toutes compétitions"
nb = st.pills("Derniers matchs", [5, 10], default=5) or 5
filtre = st.toggle("Domicile seulement pour l'une, extérieur pour l'autre")

if not nom_a or not nom_b or nom_a == nom_b:
    st.info("Choisis deux équipes différentes.")
    st.stop()

try:
    with st.spinner("Analyse des matchs…"):
        stats_sur = "toutes" if source == "Toutes compétitions" else ligue
        a, ja = matchs(stats_sur, liste[nom_a], nb, "home" if filtre else "tous")
        b, jb = matchs(stats_sur, liste[nom_b], nb, "away" if filtre else "tous")
except Exception as e:
    st.error(f"Données indisponibles : {e}")
    st.stop()

st.subheader("Enjeu")
for nom in (nom_a, nom_b):
    try:
        st.write(f"**{nom}** : {pression(ligue, liste[nom])}")
    except Exception:
        st.write(f"**{nom}** : classement indisponible")

if a.empty or b.empty:
    st.warning("ESPN n’a pas de stats de tirs pour ces matchs.")
    st.stop()

images = logos(ligue)
carte = '<div class="duel"><div class="clubs">'
carte += f'<div><img src="{escape(images.get(liste[nom_a], ""))}">{escape(nom_a)}</div>VS'
carte += f'<div><img src="{escape(images.get(liste[nom_b], ""))}">{escape(nom_b)}</div></div>'
for libelle, cle in [("Tirs tentés", "tirs_pour"), ("Tirs cadrés", "cadres_pour"),
                     ("Tirs concédés", "tirs_contre"), ("Tirs cadrés concédés", "cadres_contre")]:
    x, y = a[cle].mean(), b[cle].mean()
    part = 100 * x / (x + y) if x + y else 50
    carte += (f'<div class="stat">{libelle}</div><div class="chiffres"><span>{x:.1f}</span><span>{y:.1f}</span></div>'
              f'<div class="barre"><div style="width:{part}%;background:#39ff88"></div>'
              f'<div style="width:{100 - part}%;background:#ff2e93"></div></div>')
st.markdown(carte + "</div>", unsafe_allow_html=True)

st.subheader("Estimation pour ce match")
for nom, moi, autre in [(nom_a, a, b), (nom_b, b, a)]:
    st.write(f"**{nom}**")
    c1, c2 = st.columns(2)
    c1.metric("Tirs", f"{(moi['tirs_pour'].mean() + autre['tirs_contre'].mean()) / 2:.1f}")
    c2.metric("Tirs cadrés", f"{(moi['cadres_pour'].mean() + autre['cadres_contre'].mean()) / 2:.1f}")
st.caption(f"Moyenne entre ce qu'une équipe tente et ce que l'autre concède, sur {len(a)} et {len(b)} matchs. "
           "C'est une estimation simple, pas une prédiction fiable.")

st.subheader("Tirs par joueur")
mini = st.pills("Au moins … tirs cadrés", [1, 2, 3], default=1) or 1
for nom, j in [(nom_a, ja), (nom_b, jb)]:
    st.write(f"**{nom}**")
    if j.empty:
        st.write("Pas de stats joueurs.")
        continue
    t = j.assign(ok=j["cadres"] >= mini).groupby("Joueur").agg(
        Matchs=("tirs", "size"), Tirs=("tirs", "mean"), Cadrés=("cadres", "mean"), Taux=("ok", "mean"))
    t["Taux"] = (t["Taux"] * 100).round()
    st.dataframe(t.sort_values(["Taux", "Cadrés"], ascending=False).round(1).rename(columns={"Taux": "Taux %"}))
