#!/usr/bin/env python3
"""Wine Cellar Plus regression tests; no live keys, network or HA required."""
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.update(DB_TYPE="sqlite", WINE_CELLAR_PLUS="1", AUTO_IMAGES="0", AUTO_PRICES="0")
sys.path.insert(0, str(pathlib.Path(__file__).parent / "wine_cellar" / "app"))
import server as s
import plus_lookup as lookup


class PlusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        os.environ["SQLITE_PATH"] = str(pathlib.Path(self.temp.name) / "cellar.db")
        s.db = s.DB()
        s.db.init_schema()
        s.seed_fridge()
        self.places = s.places_state(False)["places"]
        self.display, self.shelf = (p["id"] for p in self.places[:2])
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(lambda: s.db.conn.close())

    def wine(self, name="Test Alpha", vintage=2020, qty=1, place=None, **kw):
        return s.create_wine(dict(producer="Test Estate", wine=name, vintage=vintage, size="750 ml",
                                  color="Red", quantity=qty, placeId=place, **kw))

    def test_seed_and_soft_capacity(self):
        self.assertEqual([x["name"] for x in self.places], ["Displayhylla","Hylla 2","Hylla 3","Hylla 4","Hylla 5"])
        self.assertEqual([(x["capacity"], x["hardLimit"]) for x in self.places], [(6,True)]+[(20,False)]*4)
        self.assertEqual(s.app_settings()[0]["currency"], "SEK")
        self.assertTrue(s.places_on())
        s.seed_fridge()
        self.assertEqual(len(s.places_state(False)["places"]), 5)
        self.wine(qty=23,place=self.shelf)
        self.assertEqual(s._place_count(self.shelf),23)

    def test_hard_cap_atomic_create_adjust_move(self):
        a=self.wine(qty=6,place=self.display)
        before=s.list_wines()
        with self.assertRaises(s.ApiError): self.wine("Overfill",qty=1,place=self.display)
        self.assertEqual(s.list_wines(),before)
        with self.assertRaises(s.ApiError): s.adjust_wine(a["id"],{"delta":1,"placeId":self.display})
        self.assertEqual(s.get_wine(a["id"])["quantity"],6)
        b=self.wine("Beta",qty=2,place=self.shelf)
        with self.assertRaises(s.ApiError): s.move_stock(b["id"],{"from":self.shelf,"to":self.display,"qty":1})
        self.assertEqual(s._place_count(self.shelf),2)
        with self.assertRaises(s.ApiError): s.bulk_move({"wineIds":[b["id"]],"from":"any","to":self.display})
        self.assertEqual(s._place_count(self.shelf),2)
        with self.assertRaises(s.ApiError): s.update_place(self.display,{"capacity":5})
        with self.assertRaises(s.ApiError): s.delete_place(self.shelf,{"moveTo":self.display})
        self.assertEqual(s._place_count(self.shelf),2)

    def test_swap_full_display(self):
        a=self.wine(qty=6,place=self.display)
        b=self.wine("Beta",qty=2,place=self.shelf)
        s.swap_stock(dict(wineA=a["id"],wineB=b["id"],placeA=self.display,placeB=self.shelf))
        self.assertEqual(s._place_count(self.display),6)
        self.assertEqual(s._place_count(self.shelf),2)
        self.assertEqual(s._stock_row(a["id"],self.display)["qty"],5)
        self.assertEqual(s._stock_row(b["id"],self.display)["qty"],1)
        self.assertEqual(s.get_wine(a["id"])["quantity"],6)
        self.assertEqual(s.get_wine(b["id"])["quantity"],2)
        moves=[c for c in s.list_checkins(20) if c["kind"]=="move"]
        self.assertEqual(len(moves),2)
        self.assertTrue(all(c["delta"]==0 for c in moves))
        snapshot=s.list_wines()
        with self.assertRaises(s.ApiError):
            s.swap_stock(dict(wineA=a["id"],wineB=b["id"],placeA=self.display,placeB=self.shelf,qty=3))
        self.assertEqual(s.list_wines(),snapshot)

    def test_catalog_ambiguity_and_source(self):
        products=[dict(producer="Test Estate",name="Alpha",vintage=year,volume=size,article="149201",varietal="Syrah",
                       sourceUrl="https://example.com/product/alpha",price=159)
                  for year,size in [(2019,750),(2020,750),(2020,1500)]]
        with self.assertRaises(s.ApiError): s.import_catalog({"products":products})
        s.import_catalog({"authorized":True,"products":products,"asOf":"2026-12-30"})
        result=s.wine_lookup({"query":"https://www.systembolaget.se/produkt/vin/alpha-149201/","vintage":2020,"volume":750})
        self.assertEqual(len(result["candidates"]),3)
        self.assertEqual((result["candidates"][0]["vintage"],result["candidates"][0]["volume"]),(2020,750))
        self.assertTrue(result["requiresConfirmation"])
        self.assertFalse(s.list_wines())
        c=result["candidates"][0]
        self.assertEqual(c["catalogPrice"],159)
        w=self.wine(lookup=c)
        self.assertEqual(w["lookup"]["sourceUrl"],"https://example.com/product/alpha")
        self.assertEqual(w["price"],0)

    def test_unknown_vintage_and_restore(self):
        a=self.wine(vintage="Unknown",place=self.display)
        b=self.wine(vintage="NV")
        self.assertEqual(a["vintage"],"Unknown")
        self.assertEqual(b["vintage"],"NV")
        doc=s.export_json()
        s.restore_backup(doc,"replace")
        self.assertEqual([w["vintage"] for w in s.list_wines()],["Unknown","NV"])
        self.assertEqual(s.places_state(False)["places"][0]["capacity"],6)
        invalid=json.loads(doc)
        invalid["wines"][0]["stock"][0]["qty"]=7
        with self.assertRaises(s.ApiError):s.restore_backup(json.dumps(invalid).encode(),"replace")
        self.assertEqual(s._place_count(self.display),1)

    def test_web_citations_and_blocked_sources(self):
        def row(url):return dict(producer="Test Estate",name="Alpha",vintage=2020,volume=750,sourceUrl=url)
        response={"status":"completed","output":[
            {"type":"web_search_call","action":{"sources":[{"url":"https://example.com/wine"},{"url":"https://www.systembolaget.se/produkt/vin/test-123401/"}]}},
            {"type":"message","content":[{"type":"output_text","text":json.dumps({"candidates":[row("https://example.com/wine"),row("https://invented.example/wine"),row("https://www.systembolaget.se/produkt/vin/test-123401/")]})}]}]}
        lookup._cache.clear()
        with patch.object(lookup,"KEY","test"),patch.object(lookup,"WEB_ENABLED",True),patch.object(lookup,"_responses",return_value=response) as req:
            d=s.wine_lookup({"query":"Test Estate Alpha","web":True})
        self.assertEqual(len(d["candidates"]),1)
        self.assertEqual(d["candidates"][0]["sourceUrl"],"https://example.com/wine")
        self.assertFalse(req.call_args.args[0]["store"])
        self.assertIn("systembolaget.se",req.call_args.args[0]["tools"][0]["filters"]["blocked_domains"])

    def test_mqtt(self):
        a=self.wine(qty=2,place=self.display)
        b=self.wine(vintage=2021,qty=1,place=self.shelf)
        s.meta_set("ha_sensors",'{"enabled":true}')
        with patch.object(s,"_publish") as pub:
            s.ha_sensors_publish(True)
            msgs={k:v for k,v,_ in pub.call_args.args[0]}
            self.assertTrue(all("wine_cellar_plus" in k for k in msgs))
            topic="wine_cellar_plus/wine/"+str(a["id"])
            payload=json.loads(msgs[topic])
            self.assertEqual(payload["quantity"],2)
            self.assertEqual(payload["locations"],[{"name":"Displayhylla","quantity":2}])
            self.assertEqual(payload["vintage"],2020)
            s.adjust_wine(b["id"],{"delta":-1})
            s.ha_sensors_publish()
            msgs={k:v for k,v,_ in pub.call_args.args[0]}
            self.assertEqual(msgs["homeassistant/sensor/wine_cellar_plus/wine_"+str(b["id"])+"/config"],b"")
            s.ha_sensors_remove()
            self.assertEqual(s._wine_sensor_ids(),set())

if __name__=="__main__":
    unittest.main(verbosity=2)
