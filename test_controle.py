"""python3 test_controle.py"""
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
    assert c.incredible(96995.81, None) and c.incredible(99.99, 49999) and c.incredible(8812, 360000)
    assert not c.incredible(184.48, 150) and not c.incredible(185, 20, temoin=170) and c.incredible(96995, None, temoin=9000)
    assert c.offre(1_000_000) is None and c.offre(0) is None and c.offre(12.5) == 12.5
    print("ok controle")


if __name__ == "__main__":
    main()
