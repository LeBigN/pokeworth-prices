"""Contrôles des prix scellés (23/12/2026) : un prix d'un AUTRE produit ou non crédible n'est jamais publié.

Rien n'est inventé : une valeur écartée devient « masque » (raison) et, si une indication existe, « estimation » (source, date),
dans des clés ajoutées à prices.json que les anciennes versions de l'app ignorent.
"""
from __future__ import annotations

import collections
import re

OFFRE_MAX = 500          # euros : au-delà, une offre isolée ne vaut pas même une estimation
OFFRE_FICTIVE = 100_000  # « prix le plus bas » de remplissage (1 000 000, 360 000…)
ECART_MAX = 5.0          # rapport tendance / offre la plus basse au-delà duquel l'une des deux est fausse
ECART_AUTRE_PRODUIT = 2.0
CHER_SANS_OFFRE = 5000   # euros : une tendance plus haute sans aucune offre n'est pas crédible
COTE_FICTIVE = 0.05     # euros : cote de remplissage de Cardmarket (displays EX à 0,02 €), jamais le prix d'un produit scellé

# Fiches partagées par plusieurs produits du catalogue : seuls ceux-ci la désignent bien (relu à la main le 23/12/2026).
# Tout autre partage, présent ou futur, est refusé.
PARTAGE_OK = {
    "coffret-me025-coffret-ex-heros-transcendants-mega-aligatueur-ex", "coffret-me025-coffret-ex-heros-transcendants-mega-roitiflam-ex",
    "tripack-ev10-tp-kangourex", "display-ev09-display-36-boosters", "coffret-ev085-coffret-collection-poster",
    "coffret-ev085-cof-poster", "coffret-ev085-collection-super-premium", "coffret-ev085-cof-super-premium-evolutions-prismatiques",
    "tripack-ev085-tp-nymphali", "tripack-ev08-tp-maraiste", "tripack-ev07-tp-forgelina", "tripack-ev02-tp-vrombi",
    "tin-ev065-mini-noctunoir", "tin-ev045-pokebox-dracaufeu", "tin-eb125-mini-israri-dracaufeu", "tin-eb105-mini-magicarpe",
    "tin-cel25-tin-obscur-nymphali-v", "tin-eb045-mini-reshiram", "display-eb03-display-36-boosters-epee-et-bouclier-tenebres-embrasees",
    "tripack-sl10-tp-typhlosion", "tripack-sl09-tp-deoxys", "etb-sl05-etb-couchant", "tripack-xy09-tp-noctali",
    "display-pl03-display-36-boosters", "etb-xy08-etb-mega-mewtwo-x", "etb-xy12-etb-tortank", "other-hgss02-booster-suicune",
    "other-hgss02-booster-entei", "other-hgss03-booster", "other-hgss03-booster-variante", "tripack-xy12-tp-roussil",
    "blister-sl03-duo-booster-duopack", "tripack-sl03-tp-cosmog", "tripack-sl07-tp-tokorico",
    "coffret-sl07.5-cof-super-premium-majeste-des-dragons", "tripack-sl08-tp-altaria", "etb-eb05-etb-mille-poings",
    "etb-eb05-etb-poing-rapide", "blister-eb11-b2-klappblister-allemand", "coffret-eb125-cof-lugia-coin-unown-v-lugia-v-special-collection",
    "coffret-eb125-cof-special-unown-v-lugia-v", "other-ev05-spec", "other-ev05-spec-build-battle", "bundle-ev06-bdl",
    "other-ev07-spec", "other-ev10-spec", "bundle-ev105w-bdl",
    # 24/12/2026 : fiches jumelles, même produit d'après la photo ou le titre exact.
    "blister-me05-1-booster-ramoloss", "tripack-ev03-tripack", "tripack-ev03-tp-hooaks",
    "tin-eb105-poke-ball-tin-pokemon-go-poke-ball-hyper-ball", "other-eb105-sc-poke-ball-tin",
    "coffret-eb045-collection-folle-aventure-avec-pin-s-destinees-radieuses-polthegeist-d", "coffret-eb045-cof-polteageist-mad-party",
    "tripack-sl10-tripack-soleil-et-lune-alliance-infaillible", "tripack-sl10-tp-jungko",
    "tripack-sl09-tripack-soleil-et-lune-duo-de-choc", "tripack-sl09-tp-ultra-necrozma",
    "tripack-xy09-tripack-xy-rupture-turbo", "tripack-xy09-tp-nephrom",
    "other-me03-duopack-2-boosters-equilibre-parfait", "blister-cs-duopack-mars-2026-mystherbe-ortide-et-rafflesia",
    "other-ev105b-display-de-mini-boites-ecarlate-et-violet-foudre-noire", "tin-ev105b-md-unova",
    "etb-xy12-coffret-dresseur-d-elite", "etb-xy12-etb-dracaufeu",
    "coffret-cs-cof-premium-arceus-vstar", "coffret-eb11-cof-arceus-vstar",
    "coffret-cel25-cof-dracaufeu-v-de-peter", "coffret-cel25-cof-dracaufeu-v-de-peter-lance-s",
    "blister-cs-duopack-octobre-2026-ectoplasma-mimiqui-et-marshadow", "blister-me05-2-boosters-ectoplasma",
    "blister-eb03-bb-bonus-pack",
}


def est_demi(item: dict) -> bool:
    return bool(re.search(r"demi|18 boosters", item["titre"], re.I))


def est_case(item: dict) -> bool:
    return bool(re.search(r"^case|carton", item["titre"], re.I)) or item["id"].endswith("-c10")


def mauvais_produit(item: dict, nom: str) -> str | None:
    """Raison si le produit de la source (nom anglais) n'est manifestement pas celui du catalogue."""
    mots = nom.lower().split()
    if "coin" in mots and "coin" not in item["id"]:
        return "fiche d'une pièce, pas du produit"
    moitie = "(18 boosters)" in nom.lower() or "half" in mots
    if est_demi(item) != moitie:
        return "demi-display et display confondus"
    if est_case(item) != ("case" in mots):
        return "carton et unité confondus"
    return None


def filtrer(items: list[dict], correspondances: dict, produits: dict) -> tuple[dict, dict]:
    """(correspondances gardées, {id: raison} écartées)."""
    gardees, ecartees, par_fiche = {}, {}, collections.defaultdict(list)
    for item in items:
        pid = correspondances.get(item["id"])
        if pid is None:
            continue
        raison = mauvais_produit(item, produits.get(pid, {}).get("name", ""))
        if raison:
            ecartees[item["id"]] = raison
        else:
            par_fiche[pid].append(item["id"])
    for pid, ids in par_fiche.items():
        for iid in ids:
            if len(ids) > 1 and iid not in PARTAGE_OK:
                ecartees[iid] = "fiche partagée avec un autre produit"
            else:
                gardees[iid] = pid
    return gardees, ecartees


def offre(low) -> float | None:
    return round(float(low), 2) if low and 0 < low < OFFRE_FICTIVE else None


def offre_credible(trend: float, low) -> float | None:
    """Une offre plus de cinq fois sous une cote confirmée (15 € pour un coffret à 188 €) n'est pas son prix le plus bas."""
    low = offre(low)
    return None if low and trend > 50 and trend / low > ECART_MAX else low


def autre_produit(ancien, brut) -> bool:
    """Mesuré le 24/12/2026 : sur 1 001 fiches inchangées, écart de 28 % au plus entre l'ancien prix publié et la cote du jour (une exception, fausse)."""
    return bool(ancien and brut) and max(ancien, brut) / min(ancien, brut) > ECART_AUTRE_PRODUIT


def tenir(ancien: dict, raison: str | None, ecarte: bool) -> bool:
    """Vrai si le dernier prix publié (même fiche, jamais masqué) est gardé faute de prix fiable aujourd'hui."""
    return bool(raison and not ecarte and ancien.get("trend") and not ancien.get("masque"))


def incredible(trend: float, low, temoin: float | None = None, veille: float | None = None) -> str | None:
    """`temoin` : prix d'un second marché ; `veille` : dernier prix publié du même produit. À moins d'un facteur 2 de la tendance, l'un des deux la
    confirme : une offre isolée absurde ne fait pas disparaître un prix qui n'a pas bougé (29/12/2026)."""
    if trend <= COTE_FICTIVE:
        return "tendance et offres incompatibles"
    if any(t and max(trend, t) / min(trend, t) <= 2 for t in (temoin, veille)):
        return None
    low = offre(low)
    if low and max(trend, low) > 50 and max(trend, low) / min(trend, low) > ECART_MAX:
        return "tendance et offres incompatibles"
    if not low and trend > CHER_SANS_OFFRE:
        return "valeur très élevée sans offre qui la confirme"
    return None
