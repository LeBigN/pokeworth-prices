"""python3 test_controle.py"""
import json
import pathlib

import controle as c


def item(iid, titre="Display 36 boosters"):
    return {"id": iid, "titre": titre}


def main():
    demi = item("display-x-demi", "Demi-display 18 boosters")
    assert c.mauvais_produit(demi, "X Booster Box") and not c.mauvais_produit(demi, "X Booster Box (18 Boosters)")
    assert c.mauvais_produit(item("display-x"), "X Booster Box (18 Boosters)")
    assert c.mauvais_produit(item("blister-x", "Booster sous blister"), "Manaphy Coin (Blisters)")
    assert c.mauvais_produit(item("etb-x-c10", "Case de 10 ETB"), "X Elite Trainer Box")
    gardees, ecartees = c.filtrer([item("tin-a", "Mini Tin A"), item("tin-b", "Mini Tin B"), item("seul")],
                                  {"tin-a": 1, "tin-b": 1, "seul": 2}, {1: {"name": "A Tin"}, 2: {"name": "X Booster Box"}})
    assert gardees == {"seul": 2} and set(ecartees) == {"tin-a", "tin-b"}
    assert c.incredible(0.02, None) and c.incredible(0.02, 2.5, temoin=0.03) and not c.incredible(0.34, 0.3)
    assert c.incredible(96995.81, None) and c.incredible(99.99, 49999) and c.incredible(8812, 360000)
    assert c.autre_produit(1.15, 672) and c.autre_produit(185.52, 42.26) and not c.autre_produit(100, 130) and not c.autre_produit(None, 5)
    assert not c.incredible(184.48, 150) and not c.incredible(185, 20, temoin=170) and c.incredible(96995, None, temoin=9000)
    # 29/12/2026 : coffret Méga-Dracaufeu X-ex, 181,98 € la veille ; une offre isolée absurde ne le masque plus
    assert c.incredible(183, 9) and not c.incredible(183, 9, veille=181.98) and c.incredible(900, 100, veille=181.98) and c.incredible(.02, 9, veille=.02)
    assert c.tenir({"trend": 181.98}, "tendance et offres incompatibles", False) and not c.tenir({"trend": 181.98}, "fiche partagée", True)
    assert not c.tenir({"trend": 181.98}, None, False) and not c.tenir({}, "x", False) and not c.tenir({"trend": 5, "masque": "x"}, "x", False)
    assert c.offre_credible(188.14, 15) is None and c.offre_credible(188.14, 134.9) == 134.9 and c.offre_credible(12, 2) == 2
    assert c.offre(1_000_000) is None and c.offre(0) is None and c.offre(12.5) == 12.5
    # Une fiche jumelle mal orthographiée serait ignorée en silence.
    ici = pathlib.Path(__file__).resolve().parent
    catalogue = {i["id"] for i in json.loads((ici / "items_pokemon_fr.json").read_text("utf-8"))["items"]}
    assert c.PARTAGE_OK <= catalogue, c.PARTAGE_OK - catalogue
    print("ok controle")


if __name__ == "__main__":
    main()
