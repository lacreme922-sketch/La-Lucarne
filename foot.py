"""Tirs et tirs cadrés : face à face entre deux équipes (données ESPN, non officielles)."""
from html import escape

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
.entete{background:repeating-linear-gradient(90deg,#0f5132 0 40px,#11603a 40px 80px);border-radius:22px;padding:22px;color:#fff;text-align:center;margin-bottom:14px}
.titre{font-size:40px;font-weight:900;font-style:italic;letter-spacing:-1px}
.titre span{color:#ffd23f}
.duel{background:#0b1a14;border:2px solid #ffd23f;border-radius:22px;padding:16px;color:#fff;margin-bottom:12px}
.clubs{display:flex;justify-content:space-between;align-items:center;text-align:center;font-weight:800}
.clubs div{width:40%}
.clubs img{width:64px;display:block;margin:0 auto 6px}
.stat{text-align:center;font-size:13px;color:#b7d3c5;margin-top:14px}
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
                                    "cadres": float(v.get("shotsOnTarget", 0))})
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
              f'<div class="barre"><div style="width:{part}%;background:#ffd23f"></div>'
              f'<div style="width:{100 - part}%;background:#4cc9f0"></div></div>')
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
