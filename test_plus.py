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

    def test_local_lookup_and_persistent_cache(self):
        self.wine("Alpha", place=self.display)
        lookup._cache.clear()
        response={"status":"completed","output":[
            {"type":"web_search_call","action":{"sources":[{"url":"https://example.com/beta"}]}},
            {"type":"message","content":[{"type":"output_text","text":json.dumps({"candidates":[dict(producer="Other Estate",name="Beta", vintage=2021,volume=750,sourceUrl="https://example.com/beta")]})}]}]}
        with patch.object(lookup,"KEY","test"),patch.object(lookup,"WEB_ENABLED",True),patch.object(lookup,"_responses",return_value=response) as req:
            d=s.wine_lookup({"query":"Test Estate Alpha","web":True})
            self.assertEqual(d["searchMode"],"local")
            self.assertEqual(len(d["candidates"]),1)
            req.assert_not_called()
            self.assertEqual(s.wine_lookup({"query":"Other Estate Beta","web":True})["searchMode"],"web")
            args=req.call_args.args[0]
            self.assertEqual(args["max_tool_calls"],3)
            self.assertEqual(args["tools"][0]["search_context_size"],"low")
            lookup._cache.clear()
            self.assertEqual(s.wine_lookup({"query":"other estate beta","web":True})["searchMode"],"cache")
            req.assert_called_once()

    def test_product_image_confirmation_and_binding(self):
        w=self.wine(qty=2,place=self.display)
        other=self.wine("Other")
        valid={"type":"image_result","image_url":"https://example.com/bottle.png","source_website_url":"https://example.com/wine","caption":"Bottle"}
        response={"status":"completed","output":[{"type":"web_search_call","results":[valid,valid,
            dict(valid,source_website_url="https://www.systembolaget.se/product"),
            dict(valid,image_url="file:///tmp/secret")]}]}
        lookup._cache.clear()
        with patch.object(lookup,"KEY","test"),patch.object(lookup,"WEB_ENABLED",True),patch.object(lookup,"_responses",return_value=response) as req:
            result=s.suggest_product_images(w["id"])
            self.assertEqual(req.call_args.args[0]["max_tool_calls"],1)
            self.assertEqual(req.call_args.args[0]["tools"][0]["search_content_types"],["image","text"])
            self.assertEqual(req.call_args.args[0]["tools"][0]["image_settings"]["max_results"],10)
            self.assertEqual(req.call_args.kwargs["accept_partial"],True)
        self.assertEqual(len(result["images"]),1)
        self.assertEqual(result["diagnostics"]["rawImages"],4)
        self.assertEqual(result["diagnostics"]["blockedLinks"],1)
        self.assertEqual(result["diagnostics"]["invalidLinks"],1)
        self.assertEqual(result["diagnostics"]["duplicates"],1)
        item=result["images"][0]
        self.assertNotIn("imageUrl",item)
        token=item["token"]
        with self.assertRaises(s.ApiError): s.choose_product_image(w["id"],{"token":token})
        with self.assertRaises(s.ApiError): s.product_image_candidate(other["id"],token)
        data=b"\x89PNG\r\n\x1a\n"+"test bytes".encode()
        with patch.object(s.plus_images,"download",return_value=(data,"image/png")) as get:
            s.product_image_candidate(w["id"],token)
            out=s.choose_product_image(w["id"],{"token":token,"authorized":True})
            self.assertEqual(out["quantity"],2)
            self.assertEqual(out["imgSource"],"web")
            self.assertEqual(out["imgUrl"],"https://example.com/wine")
            get.assert_called_once()
        s.update_wine(w["id"],{"vintage":2021})
        with self.assertRaises(s.ApiError): s.product_image_candidate(w["id"],token)

    def test_broader_image_query_and_thumbnail_fallback(self):
        w=s.create_wine(dict(producer="Dezzani",wine="Dezzani La Vecchia Via",vintage=2004,size="750 ml",color="Red",quantity=1))
        long_url="https://example.com/image.jpg?signature="+"a"*900
        thumbnail="https://example.com/thumbnail.jpg"
        response={"status":"incomplete","output":[{"type":"web_search_call",
            "action":{"sources":[{"url":"https://example.com/wine"},{"url":"https://www.vivino.com/wine"}]},
            "results":[{"type":"image_result","image_url":long_url,"thumbnail_url":thumbnail,"source_website_url":"https://example.com/wine","caption":"Same wine, 2016"}]}]}
        lookup._cache.clear()
        with patch.object(lookup,"KEY","test"),patch.object(lookup,"WEB_ENABLED",True),patch.object(lookup,"_responses",return_value=response) as req:
            d=s.suggest_product_images(w["id"])
            query=json.loads(req.call_args.args[0]["input"])
            self.assertEqual(query["wine"],"La Vecchia Via")
            self.assertEqual(query["preferred_vintage"],2004)
            self.assertIn("another vintage is welcome",req.call_args.args[0]["instructions"])
            self.assertEqual(d["sourcePages"],["https://example.com/wine"])
            self.assertEqual(d["diagnostics"]["status"],"incomplete")
            self.assertEqual(len(d["images"]),1)
            self.assertTrue(s.suggest_product_images(w["id"])["cached"])
            req.assert_called_once()
        raw=b"\xff\xd8\xfftest"
        with patch.object(s.plus_images,"download",side_effect=[s.plus_images.ImageError("Original unavailable"),(raw,"image/jpeg")]) as get:
            token=d["images"][0]["token"]
            out=s.choose_product_image(w["id"],{"token":token,"authorized":True})
            self.assertEqual([x.args[0] for x in get.call_args_list],[long_url,thumbnail])
            self.assertEqual(out["vintage"],2004)
            self.assertEqual(out["quantity"],1)

    def test_brave_image_provider_and_original_only(self):
        w = self.wine("Alpha", vintage=2004, place=self.display)
        source = "https://example.com/wine"
        original = "https://example.com/bottle.jpg"
        valid = {"type":"image_result", "title":"Test Estate Alpha (2020)", "url":source,
                 "properties":{"url":original}, "thumbnail":{"src":"https://imgs.search.brave.com/test"}}
        response = {"type":"images", "results":[valid, valid,
            dict(valid, url="https://vivino.com/wine"),
            dict(valid, properties={"url":"http://example.com/no.jpg"}),
            dict(valid, properties={}),
        ]}
        lookup._calls.clear()
        with patch.object(lookup,"BRAVE_IMAGE_KEY","test-brave-key"), patch.object(lookup,"KEY","test"), \
                patch.object(lookup,"WEB_ENABLED",True), patch.object(lookup,"_brave_images",return_value=response) as req, \
                patch.object(lookup,"_responses") as openai:
            self.assertEqual(lookup.image_provider(),"brave")
            d=s.suggest_product_images(w["id"])
            self.assertEqual(d["provider"],"brave")
            self.assertFalse(d["cached"])
            self.assertEqual(len(d["images"]),1)
            self.assertEqual(d["diagnostics"]["rawImages"],5)
            self.assertEqual(d["diagnostics"]["duplicates"],1)
            self.assertEqual(d["diagnostics"]["blockedLinks"],1)
            self.assertNotIn("2004",req.call_args.args[0])
            self.assertIn("Test Estate Alpha",req.call_args.args[0])
            self.assertNotIn("test-brave-key",json.dumps(d))
            openai.assert_not_called()
        token=d["images"][0]["token"]
        data=b"\xff\xd8\xfftest"
        with patch.object(s.plus_images,"download",return_value=(data,"image/jpeg")) as download:
            out=s.choose_product_image(w["id"],{"token":token,"authorized":True})
            download.assert_called_once_with(original)
            self.assertEqual(out["vintage"],2004)
            self.assertNotEqual(out.get("imgUrl"),source)
            self.assertEqual(out["imgSource"],"web")

    def test_auto_image_search_skips_existing_reused_and_removed(self):
        raw=b"\xff\xd8\xfftest"
        existing=self.wine("Alpha",vintage=2004)
        other=self.wine("Alpha",vintage=2010)
        removed=self.wine("Beta")
        s.save_image(existing["id"],raw,"upload")
        s.save_image(removed["id"],None,"removed")
        with patch.object(lookup,"image_search") as paid:
            self.assertTrue(s.suggest_product_images(existing["id"],automatic=True)["existingWine"]["img"])
            self.assertTrue(s.suggest_product_images(other["id"],automatic=True)["existingWine"]["img"])
            self.assertFalse(s.suggest_product_images(removed["id"],automatic=True)["existingWine"]["img"])
            paid.assert_not_called()

    def test_auto_image_search_skips_free_match_and_brave_error_no_fallback(self):
        w=self.wine("Alpha")
        def found(wid):
            s.save_image(wid,b"\xff\xd8\xfftest","web")
            return True
        with patch.object(s,"AUTO_IMAGES",True),patch.object(s,"find_picture",side_effect=found),patch.object(lookup,"image_search") as paid:
            self.assertTrue(s.suggest_product_images(w["id"],automatic=True)["existingWine"]["img"])
            paid.assert_not_called()
        with patch.object(lookup,"BRAVE_IMAGE_KEY","test"),patch.object(lookup,"KEY","test"),patch.object(lookup,"WEB_ENABLED",True), \
                patch.object(lookup,"_brave_images",side_effect=lookup.LookupError("Unavailable")),patch.object(lookup,"_responses") as openai:
            with self.assertRaises(s.ApiError):
                s.suggest_product_images(w["id"])
            openai.assert_not_called()

    def test_brave_http_uses_fixed_endpoint_and_no_redirects(self):
        from urllib.parse import urlparse, parse_qs
        from unittest.mock import MagicMock
        reply=MagicMock()
        reply.__enter__.return_value.read.return_value=b'{"type":"images","results":[]}'
        with patch.object(lookup,"BRAVE_IMAGE_KEY","abc"), patch.object(lookup.urllib.request,"build_opener") as opener:
            opener.return_value.open.return_value=reply
            self.assertEqual(lookup._brave_images("Luigi Righetti Villa Righetti wine bottle")["results"],[])
            req=opener.return_value.open.call_args.args[0]
            parsed=urlparse(req.full_url)
            self.assertEqual(parsed.netloc,"api.search.brave.com")
            self.assertEqual(parsed.path,"/res/v1/images/search")
            self.assertEqual(parse_qs(parsed.query)["count"],["30"])
            self.assertEqual(req.get_header("X-subscription-token"),"abc")
            self.assertIsNone(opener.call_args.args[0].redirect_request(req,None,302,"",{},"https://other.example"))

    def test_free_image_year_preference_and_reuse(self):
        original=self.wine("Alpha",vintage=2004,place=self.display)
        older=self.wine("Alpha",vintage=1999,place=self.shelf)
        different=self.wine("Beta",vintage=1999,place=self.shelf)
        row=s.get_wine(original["id"])
        common=dict(brands="Test Estate",categories_tags=["en:wines"],quantity="750 ml",image_front_url="https://example.com/wine.png")
        wrong_year=dict(common,product_name="Test Estate Alpha 2016")
        exact_year=dict(common,product_name="Test Estate Alpha 2004")
        wrong_size=dict(common,product_name="Test Estate Alpha 2004",quantity="3 l")
        self.assertEqual(s.pick_product(row,[wrong_year])[1],wrong_year)
        self.assertEqual(s.pick_product(row,[wrong_year,exact_year])[1],exact_year)
        self.assertIsNone(s.pick_product(row,[wrong_size]))
        self.assertIsNone(s.pick_product(row,[dict(common,product_name="Test Estate Alpha bag-in-box",quantity="")]))
        data=b"\x89PNG\r\n\x1a\ntest"
        s.save_image(original["id"],data,"upload")
        with patch.object(s,"off_search",return_value=None) as free:
            self.assertTrue(s.find_picture(older["id"]))
            free.assert_not_called()
            self.assertEqual(s.get_image(older["id"])[0],data)
            self.assertEqual(s.get_wine(older["id"])["vintage"],1999)
            self.assertFalse(s.find_picture(different["id"]))
            free.assert_called_once()
        wrong_format=s.create_wine(dict(producer="Test Estate",wine="Alpha",vintage=2000,size="1500 ml",color="Red",quantity=1))
        self.assertFalse(s.reuse_product_picture(s.get_wine(wrong_format["id"])))

    def test_no_images_diagnostics(self):
        d=lookup.image_results({"status":"completed","output":[{"type":"web_search_call","action":{"sources":[{"url":"https://example.com/wine"}]}}]})
        self.assertEqual(d["images"],[])
        self.assertEqual(d["diagnostics"]["webCalls"],1)
        self.assertEqual(d["diagnostics"]["rawImages"],0)
        self.assertEqual(d["sourcePages"],["https://example.com/wine"])

    def test_image_private_addresses_and_redirect(self):
        def record(ip): return (2,1,6,"",(ip,443))
        for records in [[record("127.0.0.1")],[record("93.184.216.34"),record("192.168.1.1")]]:
            with patch.object(s.plus_images.socket,"getaddrinfo",return_value=records):
                with self.assertRaises(s.plus_images.ImageError): s.plus_images.public_addresses("example.com")
        with patch.object(s.plus_images,"public_addresses",return_value=["93.184.216.34"]),patch.object(s.plus_images.http.client,"HTTPSConnection") as conn:
            conn.return_value.getresponse.return_value.status=302
            with self.assertRaises(s.plus_images.ImageError): s.plus_images.download("https://example.com/pic.jpg")
            conn.return_value.close.assert_called_once()

    def test_open_unplaced_and_placed_and_summary(self):
        a=self.wine(qty=3,place=self.display,varietal="80% Grenache, 10% Syrah, 10% Mourvèdre")
        s.adjust_wine(a["id"],{"delta":1,"kind":"add"})
        b=s.create_wine(dict(producer="Test Estate",wine="White",vintage=2022,size="750 ml",color="White",style="Sparkling",quantity=2,varietal="Syrah",placeId=self.shelf))
        self.assertEqual(s.cellar_numbers()["red"],4)
        self.assertEqual(s.cellar_numbers()["sparkling"],2)
        self.assertEqual(s.cellar_numbers()["white"],2)
        s.adjust_wine(a["id"],{"delta":-1,"kind":"drink","unplaced":True})
        self.assertEqual(s._place_count(self.display),3)
        with self.assertRaises(s.ApiError): s.adjust_wine(a["id"],{"delta":-1,"kind":"drink","unplaced":True})
        s.adjust_wine(a["id"],{"delta":-1,"kind":"drink","placeId":self.display})
        self.assertEqual(s._place_count(self.display),2)
        self.assertEqual(s.cellar_numbers()["byGrape"],[{"name":"Syrah","bottles":4},{"name":"Grenache","bottles":2},{"name":"Mourvèdre","bottles":2}])

    def test_vintage_assessment_and_alert(self):
        def candidate(year):
            return dict(producer="Test Estate",name="Alpha",vintage=year,volume=750,color="Red",sourceUrl="https://example.com/wine",
                        drinkWindow={"from":2025,"until":2029,"sourceUrl":"https://example.com/window","vintage":year,"windowText":"2025–2029"},
                        criticScores=[{"source":"Example Critic","score":92,"scale":100,"scoreText":"92/100","vintage":year,"url":"https://example.com/score"},
                                      {"source":"Another Critic","score":18,"scale":20,"scoreText":"18/20","vintage":year,"url":"https://example.com/score"},
                                      {"source":"Community Site","score":4,"scale":5,"kind":"community","scoreText":"4/5","vintage":year,"url":"https://example.com/score"},
                                      {"source":"Invented","score":99,"scale":100,"scoreText":"99/100","vintage":year,"url":"https://invented.example/score"},
                                      {"source":"Score mismatch","score":98,"scale":100,"scoreText":"88/100","vintage":year,"url":"https://example.com/score"},
                                      {"source":"Wrong year","score":99,"scale":100,"scoreText":"99/100","vintage":year-1,"url":"https://example.com/score"},
                                      {"source":"Another Critic","score":18,"scale":20,"scoreText":"18/20","vintage":year,"url":"https://example.com/window"},
                                      {"source":"Wrong bottle size","score":19,"scale":20,"scoreText":"19/20","vintage":year,"volume":375,"url":"https://example.com/window"}])
        response={"status":"completed","output":[
            {"type":"web_search_call","action":{"sources":[{"url":"https://example.com/wine"},{"url":"https://example.com/window"},{"url":"https://example.com/score"}]}},
            {"type":"message","content":[{"type":"output_text","text":json.dumps({"candidates":[candidate(2023),candidate(2022)]})}]}]}
        lookup._cache.clear()
        with patch.object(lookup,"KEY","test"),patch.object(lookup,"WEB_ENABLED",True),patch.object(lookup,"_responses",return_value=response):
            w=self.wine("Alpha",vintage=2023,qty=2,place=self.display)
            found=s.suggest_assessment(w["id"])["suggestions"]
            self.assertEqual(len(found),1)
            c=found[0]
            self.assertEqual(c["drinkWindow"]["until"],2029)
            self.assertEqual(len(c["criticScores"]),3)
            with self.assertRaises(s.ApiError): s.apply_assessment(w["id"],{"token":c["token"]})
            out=s.apply_assessment(w["id"],{"token":c["token"],"confirmed":True})
            self.assertEqual((out["begin"],out["end"],out["quantity"]),(2025,2029,2))
            self.assertEqual(out["windowSource"],"https://example.com/window")
            self.assertEqual(out["criticScore"],{"score":91,"source":"","count":2,"converted":True})
            s.apply_assessment(w["id"],{"token":c["token"],"confirmed":True})
            self.assertEqual(len(s.list_reviews(w["id"])["reviews"]),3)
            self.assertEqual(s.list_reviews(w["id"])["summary"]["community"]["avg100"],80)
            self.assertEqual(s.list_reviews(w["id"])["summary"]["critic"]["avg100"],91)
            s.update_wine(w["id"],{"begin":2026,"end":2030,"windowSource":"https://www.wine-searcher.com/find/example/2023#t3"})
            self.assertEqual(s.apply_assessment(w["id"],{"token":c["token"],"confirmed":True})["end"],2030)
            self.assertEqual(s.drink_groups(2029),([],[]))
            soon,past=s.drink_groups(2030)
            self.assertEqual(s._bottles(soon),2)
            self.assertIn("Test Estate",s.drink_digest_text(soon,past))
            self.assertEqual(s._bottles(s.drink_groups(2031)[1]),2)
            with self.assertRaises(s.ApiError): s.update_wine(w["id"],{"vintage":2024})
            s.update_wine(w["id"],{"vintage":2024,"confirmIdentityChange":True})
            with self.assertRaises(s.ApiError): s.apply_assessment(w["id"],{"token":c["token"],"confirmed":True})

    def test_assessment_registration_restore_and_manual_source(self):
        candidate=dict(producer="Test Estate",name="Alpha",vintage=2023,volume=750,color="Red",source="catalog",sourceUrl="https://example.com/wine",
                       drinkWindow={"from":2025,"until":2029,"sourceUrl":"https://example.com/wine"},
                       criticScores=[{"source":"Test Critic","score":91,"scale":100,"url":"https://example.com/wine"}])
        w=self.wine("Alpha",vintage=2023,lookup=candidate,begin=2025,end=2029,windowSource="https://example.com/wine")
        self.assertEqual(w["criticScore"],{"score":91,"source":"Test Critic","count":1,"converted":False})
        self.assertEqual(w["windowSource"],"https://example.com/wine")
        other=self.wine("Alpha",vintage=2022,lookup=candidate)
        self.assertIsNone(other["criticScore"])
        s.restore_backup(s.export_json(),"replace")
        w2=next(x for x in s.list_wines() if x["id"]==w["id"])
        self.assertEqual(w2["windowSource"],"https://example.com/wine")
        self.assertEqual(w2["criticScore"],w["criticScore"])
        with self.assertRaises(s.ApiError): s.update_wine(w["id"],{"windowSource":"javascript:alert(1)"})
        with self.assertRaises(s.ApiError): s.update_wine(w["id"],{"begin":2031})
        self.assertEqual(s.update_wine(w["id"],{"end":2030})["windowSource"],"")

    def test_ha_estimate_only_sends_wine_and_never_ratings(self):
        from unittest.mock import MagicMock
        w=self.wine("Alpha",vintage=2020,qty=2,place=self.display,notes="Private notes")
        s._window_ai_calls.clear()
        fake={"service_response":{"data":{"from":2022,"until":2029,"reason":"Typical ageing; storage unknown","criticScores":[{"score":99}]}}}
        reply=MagicMock()
        reply.__enter__.return_value.read.return_value=json.dumps(fake).encode()
        with patch.object(s,"HA_TOKEN","test-secret"),patch.object(s,"WINDOW_AI_ENTITY","ai_task.google_ai_task"),patch.object(s.urllib.request,"build_opener") as opener:
            opener.return_value.open.return_value=reply
            out=s.estimate_drinking_window(w["id"])
            self.assertEqual((out["begin"],out["end"],out["quantity"]),(2022,2029,2))
            self.assertEqual(out["windowEstimate"]["entity"],"ai_task.google_ai_task")
            self.assertEqual(out["windowEstimate"]["kind"],"estimated")
            self.assertEqual(out["windowSource"],"")
            self.assertIsNone(out["criticScore"])
            req=opener.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url,s.HA_API+"/services/ai_task/generate_data?return_response")
            self.assertEqual(req.get_header("Authorization"),"Bearer test-secret")
            body=json.loads(req.data)
            self.assertEqual(body["entity_id"],"ai_task.google_ai_task")
            self.assertEqual(set(body["structure"]),{"from","until","reason"})
            self.assertNotIn("Private notes",body["instructions"])
            self.assertNotIn("test-secret",json.dumps(body))
            self.assertEqual(s.estimate_drinking_window(w["id"])["windowEstimate"],out["windowEstimate"])
            opener.return_value.open.assert_called_once()
        self.assertIn("AI-estimated window",s.drink_digest_text(*s.drink_groups(2029)))
        s.restore_backup(s.export_json(),"replace")
        self.assertEqual(s.wine_json(s.get_wine(w["id"]))["windowEstimate"],out["windowEstimate"])
        s.update_wine(w["id"],{"notes":"new note"})
        self.assertEqual(s.wine_json(s.get_wine(w["id"]))["windowEstimate"],out["windowEstimate"])
        self.assertIsNone(s.update_wine(w["id"],{"end":2030})["windowEstimate"])

    def test_estimate_rejects_bad_years_and_protects_manual_or_changed_wine(self):
        w=self.wine("Alpha",vintage=2020)
        s._window_ai_calls.clear()
        with patch.object(s,"HA_TOKEN","test"),patch.object(s,"WINDOW_AI_ENTITY","ai_task.google_ai_task"):
            for bad in [{"from":2019,"until":2025,"reason":"invalid"},{"from":2022.5,"until":2028,"reason":"invalid"},
                        {"from":0,"until":0,"reason":"uncertain"},{"from":2025,"until":2020,"reason":"reversed"}]:
                with patch.object(s,"_ha_window_task",return_value=bad):
                    with self.assertRaises(s.ApiError): s.estimate_drinking_window(w["id"])
            self.assertIsNone(s.wine_json(s.get_wine(w["id"]))["end"])
            def concurrent(ctx):
                s.update_wine(w["id"],{"begin":2023,"end":2028})
                return {"from":2022,"until":2029,"reason":"estimate"}
            with patch.object(s,"_ha_window_task",side_effect=concurrent):
                out=s.estimate_drinking_window(w["id"])
                self.assertEqual(out["end"],2028)
                self.assertIsNone(out["windowEstimate"])
            other=self.wine("Beta",vintage=2020)
            def changed(ctx):
                s.update_wine(other["id"],{"vintage":2021})
                return {"from":2022,"until":2029,"reason":"estimate"}
            with patch.object(s,"_ha_window_task",side_effect=changed):
                with self.assertRaises(s.ApiError): s.estimate_drinking_window(other["id"])
            self.assertIsNone(s.wine_json(s.get_wine(other["id"]))["begin"])
            with patch.object(s,"_ha_window_task") as task:
                s.estimate_drinking_window(w["id"])
                task.assert_not_called()

    def test_sourced_window_replaces_estimate_and_identity_clears_it(self):
        w=self.wine("Alpha",vintage=2020)
        s._window_ai_calls.clear()
        with patch.object(s,"HA_TOKEN","test"),patch.object(s,"WINDOW_AI_ENTITY","ai_task.google_ai_task"),patch.object(s,"_ha_window_task",return_value={"from":2022,"until":2029,"reason":"Estimate"}):
            s.estimate_drinking_window(w["id"])
            other=self.wine("Beta",vintage=2020)
            s.estimate_drinking_window(other["id"])
        c=lookup.normalize({"producer":"Test Estate","name":"Alpha","vintage":2020,"volume":750,"color":"Red","sourceUrl":"https://example.com/wine","drinkWindow":{"from":2023,"until":2031,"sourceUrl":"https://example.com/window"}},"web")
        with patch.object(lookup,"web_available",return_value=True),patch.object(lookup,"web_search",return_value=[c]):
            a=s.suggest_assessment(w["id"])["suggestions"][0]
            out=s.apply_assessment(w["id"],{"token":a["token"],"confirmed":True})
            self.assertEqual(out["end"],2031)
            self.assertIsNone(out["windowEstimate"])
            self.assertEqual(out["windowSource"],"https://example.com/window")
        changed=s.update_wine(other["id"],{"vintage":2021})
        self.assertIsNone(changed["end"])
        self.assertIsNone(changed["windowEstimate"])

    def auto_candidate(self, year=2023, score=92, window=(2025,2029), name="Alpha"):
        c = dict(producer="Test Estate",name=name,vintage=year,volume=750,color="Red",sourceUrl="https://example.com/wine",
                 criticScores=[{"source":"Example Critic","score":score,"scale":100,"scoreText":str(score)+"/100","vintage":year,"url":"https://example.com/score"}] if score is not None else [])
        if window:
            c["drinkWindow"] = {"from":window[0],"until":window[1],"sourceUrl":"https://example.com/window",
                                "vintage":year,"windowText":f"{window[0]}–{window[1]}"}
        return lookup.normalize(c,"web",{"https://example.com/wine","https://example.com/window","https://example.com/score"})

    def test_auto_assessment_published_first_and_preserves_stock(self):
        w=self.wine("Alpha",vintage=2023,qty=3,place=self.display)
        before=s.get_wine(w["id"])
        with patch.object(lookup,"web_available",return_value=True),patch.object(lookup,"web_search",return_value=[self.auto_candidate()]) as search,patch.object(s,"window_ai_available",return_value=True),patch.object(s,"estimate_drinking_window") as estimate:
            self.assertEqual(s.auto_assessment(w["id"],s.assessment_context(before),True,True),("done",""))
            search.assert_called_once()
            self.assertEqual(search.call_args.kwargs,{"assessment":True})
            estimate.assert_not_called()
            self.assertIsNone(s.schedule_auto_assessment(w["id"],{"autoAssessment":True}))
        out=s.wine_json(s.get_wine(w["id"]))
        self.assertEqual((out["begin"],out["end"],out["criticScore"]["score"],out["quantity"]),(2025,2029,92,3))
        self.assertEqual(out["windowSource"],"https://example.com/window")
        self.assertEqual(out["stock"],w["stock"])
        self.assertIsNone(out["windowEstimate"])

    def test_auto_assessment_fallback_and_no_invented_scores(self):
        w=self.wine("Alpha",vintage=2023)
        s._window_ai_calls.clear()
        with patch.object(lookup,"web_available",return_value=True),patch.object(lookup,"web_search",return_value=[self.auto_candidate(year=2022,score=99),self.auto_candidate(score=None,window=None)]),patch.object(s,"HA_TOKEN","test"),patch.object(s,"WINDOW_AI_ENTITY","ai_task.google_ai_task"),patch.object(s,"_ha_window_task",return_value={"from":2025,"until":2030,"reason":"Estimate for this style"}) as estimate:
            self.assertEqual(s.auto_assessment(w["id"],s.assessment_context(s.get_wine(w["id"])),True,True),("done",""))
            estimate.assert_called_once()
        out=s.wine_json(s.get_wine(w["id"]))
        self.assertEqual((out["begin"],out["end"]),(2025,2030))
        self.assertEqual(out["windowEstimate"]["kind"],"estimated")
        self.assertIsNone(out["criticScore"])
        self.assertEqual(s.list_reviews(w["id"])["reviews"],[])

    def test_auto_assessment_protects_manual_fields_and_conflicts(self):
        w=self.wine("Alpha",vintage=2023,begin=2026,end=2032)
        s.add_review(w["id"],{"kind":"critic","source":"Example Critic","score":88,"scale":100})
        with patch.object(lookup,"web_available",return_value=True),patch.object(lookup,"web_search") as search,patch.object(s,"window_ai_available",return_value=True),patch.object(s,"estimate_drinking_window") as estimate:
            self.assertEqual(s.auto_assessment(w["id"],s.assessment_context(s.get_wine(w["id"])),True,True),("done",""))
            search.assert_not_called()
            estimate.assert_not_called()
        c1=self.auto_candidate()
        c2=self.auto_candidate(score=94,window=(2026,2030))
        result=s.combine_assessments([c1,c2,self.auto_candidate(year=2022)],s.get_wine(w["id"]))
        self.assertEqual(result,{"drinkWindow":None,"criticScores":[]})
        self.assertEqual(s.wine_json(s.get_wine(w["id"]))["criticScore"]["score"],88)

    def test_auto_assessment_discard_after_identity_change(self):
        w=self.wine("Alpha",vintage=2023)
        def search(*args,**kwargs):
            s.update_wine(w["id"],{"vintage":2024})
            return [self.auto_candidate()]
        with patch.object(lookup,"web_available",return_value=True),patch.object(lookup,"web_search",side_effect=search),patch.object(s,"window_ai_available",return_value=True),patch.object(s,"estimate_drinking_window") as estimate:
            self.assertEqual(s.auto_assessment(w["id"],s.assessment_context(s.get_wine(w["id"])),True,True),("changed",""))
            estimate.assert_not_called()
        out=s.wine_json(s.get_wine(w["id"]))
        self.assertIsNone(out["end"])
        self.assertIsNone(out["criticScore"])

    def test_auto_assessment_queue_opt_out_unknown_and_dedup(self):
        w=self.wine("Alpha",vintage=2023)
        other=self.wine("Beta",vintage="Unknown")
        s._auto_assessment_jobs.clear()
        s._auto_assessment_pending.clear()
        with patch.object(lookup,"web_available",return_value=True),patch.object(s,"window_ai_available",return_value=True):
            self.assertIsNone(s.schedule_auto_assessment(w["id"],{"autoAssessment":False}))
            self.assertIsNone(s.schedule_auto_assessment(other["id"],{"autoAssessment":True}))
            token=s.schedule_auto_assessment(w["id"],{"autoAssessment":True})
            self.assertTrue(token)
            self.assertEqual(s.schedule_auto_assessment(w["id"],{"autoAssessment":True}),token)
            self.assertEqual(s.assessment_job(w["id"],token)["state"],"pending")
            with self.assertRaises(s.ApiError):s.assessment_job(other["id"],token)
            item=s._auto_assessment_queue.get_nowait()
            s._auto_assessment_queue.task_done()
            self.assertEqual(item[:2],(token,w["id"]))
            self.assertEqual(item[3:],(True,True))
        s._auto_assessment_jobs.clear()
        s._auto_assessment_pending.clear()

    def test_auto_web_window_requires_exact_published_interval(self):
        raw={"producer":"Test Estate","name":"Alpha","vintage":2023,"sourceUrl":"https://example.com/wine",
             "drinkWindow":{"from":2025,"until":2029,"sourceUrl":"https://example.com/wine"}}
        urls={"https://example.com/wine"}
        self.assertIsNone(lookup.normalize(raw,"web",urls)["drinkWindow"])
        raw["drinkWindow"].update(vintage=2022,windowText="2025–2029")
        self.assertIsNone(lookup.normalize(raw,"web",urls)["drinkWindow"])
        raw["drinkWindow"].update(vintage=2023,windowText="2025–2039")
        self.assertIsNone(lookup.normalize(raw,"web",urls)["drinkWindow"])
        raw["drinkWindow"]["windowText"]="2025–2029"
        self.assertEqual(lookup.normalize(raw,"web",urls)["drinkWindow"]["until"],2029)

    def test_upgrade_v014_preserves_wine_image_reviews_and_stock(self):
        w=self.wine("Alpha",vintage=2023,qty=3,place=self.display)
        raw=b"\xff\xd8\xfftest"
        s.save_image(w["id"],raw,"upload")
        s.add_review(w["id"],{"kind":"critic","source":"Existing Critic","score":18,"scale":20})
        s.db.run("ALTER TABLE wc_wines DROP COLUMN window_estimate_json")
        s.db.init_schema()
        upgraded=s.wine_json(s.get_wine(w["id"]))
        self.assertEqual(upgraded["quantity"],3)
        self.assertEqual(upgraded["stock"][0]["qty"],3)
        self.assertEqual(upgraded["criticScore"]["score"],90)
        self.assertTrue(upgraded["criticScore"]["converted"])
        self.assertIsNone(upgraded["windowEstimate"])
        self.assertEqual(s.get_image(w["id"])[0],raw)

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
            self.assertEqual(json.loads(msgs["wine_cellar_plus/state"])["red"],3)
            self.assertIn("by_grape",json.loads(msgs["wine_cellar_plus/list/bottles"]))
            self.assertIn("homeassistant/sensor/wine_cellar_plus/red/config",msgs)
            s.adjust_wine(b["id"],{"delta":-1})
            s.ha_sensors_publish()
            msgs={k:v for k,v,_ in pub.call_args.args[0]}
            self.assertEqual(msgs["homeassistant/sensor/wine_cellar_plus/wine_"+str(b["id"])+"/config"],b"")
            s.ha_sensors_remove()
            self.assertEqual(s._wine_sensor_ids(),set())

if __name__=="__main__":
    unittest.main(verbosity=2)
