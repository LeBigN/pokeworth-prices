#!/usr/bin/env python3
"""Génère prices.json, le fichier de prix lu par l'app PokeWorth.

Ce script est le SEUL endroit qui connaît le fournisseur de prix.
Pour en changer, il suffit de réécrire `fetch_quote()`.

Usage :
    python build_feed.py [--catalog items_pokemon_fr.json] [--out prices.json] [--report]
    (aucune clé d'API : les fichiers de prix publics Cardmarket sont utilisés)

Le fichier précédent est relu pour conserver l'historique (un point par jour pendant 90 jours, puis un par semaine jusqu'à
400 jours). Les points `"est": true` (reconstitués par backfill_history.py) sont conservés tels quels.
Si un item échoue, son dernier prix connu est conservé sans ajouter de point d'historique.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import sys

from blend import blend, smooth
from cardmarket_source import CardmarketSource
import controle
from ebay_sold import EbaySoldSource
from market_sources import EbaySource, TcgplayerSource

HERE = pathlib.Path(__file__).resolve().parent
CATALOG_CANDIDATES = [
    HERE.parent / "PokeWorth" / "Resources" / "items_pokemon_fr.json",   # dans le projet
    HERE / "items_pokemon_fr.json",                                       # copie à côté du script
]
HISTORY_DAYS = 400          # profondeur max : 1 point/jour sur 90 j, puis 1 point/semaine
DAILY_DAYS = 90


_SOURCE = None
_EXTRA = {}          # sources complémentaires : {"tcgplayer": ..., "ebay": ...}


def fetch_quote(item: dict, previous_trend=None) -> dict:
    """Prix d'un produit : Cardmarket (référence) mélangé à TCGplayer et eBay, puis lissé.

    Renvoie {"trend", "low_fr", "avg_30d", "sources"} en euros. Lève une exception si AUCUNE source n'a de prix :
    l'ancien prix est alors conservé. Pour changer de fournisseur, il suffit de réécrire cette fonction.
    """
    prices, extra = {}, {}
    tcg = _EXTRA.get("tcgplayer")
    try:
        cm = _SOURCE.quote(item, tcg.quote_eur(item) if tcg else None, previous_trend)
        prices["cardmarket"] = cm["trend"]
        extra = {"low_fr": cm["low_fr"], "avg_30d": cm["avg_30d"]}
    except LookupError:
        pass
    for name, source in _EXTRA.items():
        if name == "ebay" and prices.get("ebay_sold"):
            continue                       # des ventes réelles existent : les annonces actives ne comptent plus
        try:
            prices[name] = source.quote_eur(item)
        except Exception:  # noqa: BLE001 - une source secondaire ne bloque jamais le prix
            pass
    value, kept = blend(prices)
    if value is None:
        raise LookupError("aucune source n'a de prix pour ce produit")
    sold = getattr(_EXTRA.get("ebay_sold"), "last_stats", {}).get(item["id"])
    if sold and "ebay_sold" in kept:
        extra["n_sales"] = sold["n"]
        extra["low_fr"] = sold["low"]      # plus bas prix réellement payé en France (ventes françaises uniquement)
    return {"trend": smooth(value, previous_trend), "sources": kept, **extra}


def verdict(item: dict, today: str) -> tuple[str | None, dict | None]:
    """(raison de masquage, estimation) d'après les sources du jour. Raison `None` : Cardmarket donne une vraie cote."""
    iid = item["id"]
    ecarte, douteux = _SOURCE.ecartes.get(iid), _SOURCE.douteux.get(iid)
    pid = _SOURCE.matches.get(iid)
    g = _SOURCE.guide.get(pid) or {}
    if pid and not douteux and (g.get("trend") or g.get("avg")):
        return None, None
    tcg = _EXTRA.get("tcgplayer")
    us = tcg.quote_eur(item) if tcg and iid not in getattr(tcg, "ecartes", {}) else None
    estimation = None
    if us:
        estimation = {"value": us, "source": "TCGplayer (marché américain, converti)", "date": today}
    elif pid and not douteux:
        low = controle.offre(g.get("low"))
        if low and low <= controle.OFFRE_MAX:
            estimation = {"value": low, "source": "Offre la plus basse sur Cardmarket", "date": today}
    reason = ecarte or douteux or ("pas de cote sur le marché de référence" if estimation else None)
    return reason, estimation


# --- Le reste est indépendant du fournisseur -------------------------------------------------

def iso(moment: dt.datetime) -> str:
    return moment.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def load_json(path: pathlib.Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def merge_history(history: list, now: dt.datetime, trend, low=None) -> list:
    """Historique par item : un point/jour (le dernier de la journée l'emporte) pendant 90 jours,
    puis un point/semaine jusqu'à HISTORY_DAYS. Chaque point : date, trend (prix moyen), low_fr (prix minimum)."""
    points = {parse(h["date"]).date().isoformat(): h for h in history}
    if trend is not None:
        entry = {"date": iso(now), "trend": trend}
        if low:
            entry["low_fr"] = low
        points[now.date().isoformat()] = entry
    today = now.date()
    cutoff = (today - dt.timedelta(days=HISTORY_DAYS)).isoformat()
    daily_cutoff = (today - dt.timedelta(days=DAILY_DAYS)).isoformat()
    kept, weeks = [], set()
    for day in sorted(points, reverse=True):          # du plus récent au plus ancien
        if day < cutoff:
            break
        if day >= daily_cutoff:
            kept.append(points[day])
            continue
        week = dt.date.fromisoformat(day).isocalendar()[:2]
        if week not in weeks:                         # le plus récent de chaque semaine
            weeks.add(week)
            kept.append(points[day])
    return list(reversed(kept))


def clip_before_release(history: list, release: str | None) -> list:
    """Aucun point avant la date de sortie officielle du produit (`date_sortie`, AAAA-MM-JJ) : un prix n'existe pas
    avant la mise en vente. Sans date connue, l'historique est conservé tel quel."""
    if not release:
        return history
    return [h for h in history if h["date"][:10] >= release[:10]]


def average_30d(history: list, now: dt.datetime):
    """Moyenne des relevés RÉELS des 30 derniers jours (le price guide Cardmarket ne la fournit pas pour les produits
    scellés). `None` s'il y a moins de 3 relevés : une moyenne sur si peu de points n'a pas de sens."""
    cutoff = now - dt.timedelta(days=30)
    values = [h["trend"] for h in history if not h.get("est") and h.get("trend") and parse(h["date"]) >= cutoff]
    return round(sum(values) / len(values), 2) if len(values) >= 3 else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--catalog", help="chemin de items_pokemon_fr.json")
    parser.add_argument("--out", default=str(HERE / "prices.json"))
    parser.add_argument("--report", action="store_true", help="affiche les produits non associés et quitte")
    parser.add_argument("--products-file", help="(test) liste de produits Cardmarket locale")
    parser.add_argument("--guide-file", help="(test) price guide Cardmarket local")
    parser.add_argument("--no-extra", action="store_true", help="Cardmarket seul (sans TCGplayer ni eBay)")
    args = parser.parse_args()

    catalog_path = pathlib.Path(args.catalog) if args.catalog else next(
        (p for p in CATALOG_CANDIDATES if p.exists()), None
    )
    if catalog_path is None or not catalog_path.exists():
        sys.exit("Catalogue introuvable : passez --catalog chemin/vers/items_pokemon_fr.json")

    catalog = load_json(catalog_path)
    items = catalog["items"]
    # 19/11/2026 : produits renommés (`aliases` : ancien id -> nouvel id) : leur historique passe sous le nouvel id au lieu d'être perdu.
    renamed: dict[str, list[str]] = {}
    for old_id, new_id in (catalog.get("aliases") or {}).items():
        renamed.setdefault(new_id, []).append(old_id)
    global _SOURCE
    _SOURCE = CardmarketSource(items, args.products_file, args.guide_file)
    if args.report:
        print(_SOURCE.report(items))
        return
    if not args.no_extra and not args.products_file:
        try:
            _EXTRA["tcgplayer"] = TcgplayerSource(items, map_file=HERE / "tcgplayer_map.json")
        except Exception as error:  # noqa: BLE001
            print(f"! TCGplayer ignoré : {error}", file=sys.stderr)
        sold = EbaySoldSource.from_env()
        if sold:
            _EXTRA["ebay_sold"] = sold
        ebay = EbaySource.from_env()
        if ebay:
            _EXTRA["ebay"] = ebay
    print("Sources actives :", ", ".join(["cardmarket", *_EXTRA]))
    out = pathlib.Path(args.out)
    previous = {}
    if out.exists():
        previous = {p["id"]: p for p in load_json(out).get("prices", [])}

    now = dt.datetime.now(dt.timezone.utc)
    prices, failures = [], 0

    for item in items:
        old = previous.get(item["id"], {})
        carried = [h for a in renamed.get(item["id"], []) for h in previous.get(a, {}).get("history", [])]
        if carried:
            old = {**{k: v for a in renamed[item["id"]] for k, v in previous.get(a, {}).items()}, **old,
                   "history": carried + old.get("history", [])}     # les points du nouvel id l'emportent le même jour
        iid, pid = item["id"], _SOURCE.matches.get(item["id"])
        hidden = old.get("history_masque", [])
        previous_trend = old.get("trend")
        # Fiche changée (ou demi-display jusqu'ici au prix du display) : ni lissage ni courbe repris de l'autre produit.
        # Anciens relevés sans fiche connue : un écart de plus du double avec la cote du jour trahit l'autre produit.
        brut = (_SOURCE.guide.get(pid) or {}).get("trend")
        other_product = old.get("cm") != pid if "cm" in old else controle.est_demi(item) or controle.autre_produit(previous_trend, brut)
        if other_product:
            hidden, old, previous_trend = hidden + old.get("history", []), {}, None
        elif old.get("masque"):
            old, hidden = {**old, "history": hidden + old.get("history", [])}, []
        try:
            quote = fetch_quote(item, previous_trend)
            fresh = True
        except Exception as error:  # noqa: BLE001 - on garde l'ancien prix quoi qu'il arrive
            print(f"! {item['id']} : {error}", file=sys.stderr)
            failures += 1
            quote = {key: old.get(key) for key in ("trend", "low_fr", "avg_30d")}
            fresh = False

        reason, estimate = verdict(item, now.date().isoformat())
        # Pas de prix fiable aujourd'hui : le dernier prix réel publié reste, à la date de son relevé (dernier point de `history`), sans limite de
        # durée. Seul un prix d'un autre produit (fiche écartée) est retiré.
        if controle.tenir(old, reason, iid in _SOURCE.ecartes):
            quote, fresh = {key: old.get(key) for key in ("trend", "low_fr", "avg_30d", "sources")}, False
            reason = estimate = None
        history = merge_history(old.get("history", []), now, quote.get("trend") if fresh else None, quote.get("low_fr") if fresh else None)
        history = clip_before_release(history, item.get("date_sortie"))
        if reason:
            quote, history, hidden = {}, [], hidden + history
        entry = {
            "id": item["id"],
            "trend": quote.get("trend"),
            "low_fr": quote.get("low_fr"),
            "avg_30d": quote.get("avg_30d") or average_30d(history, now),
            "sources": quote.get("sources") or old.get("sources"),
            "n_sales": quote.get("n_sales") if fresh else old.get("n_sales"),
            "history": history,
        }
        entry["cm"] = pid      # fiche Cardmarket retenue (null : aucune)
        if reason:
            entry.update(masque=reason, sources=None, avg_30d=None)
        if estimate:
            entry["estimation"] = estimate
        if hidden:
            entry["history_masque"] = hidden      # conservé, jamais affiché
        prices.append(entry)

    if failures == len(items):
        sys.exit("Aucun prix récupéré : prices.json n'est pas modifié.")

    before, after = (sum(1 for p in rows if p.get("trend")) for rows in (previous.values(), prices))
    if after < 0.85 * before:       # une source cassée ne vide pas l'app : le fichier en ligne reste, le relevé échoue
        sys.exit(f"Refusé : {after} cotes contre {before} publiées.")
    feed = {"version": 1, "updated_at": iso(now), "currency": "EUR", "prices": prices}
    out.write_text(json.dumps(feed, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{len(items) - failures}/{len(items)} prix mis à jour -> {out}")


if __name__ == "__main__":
    main()
