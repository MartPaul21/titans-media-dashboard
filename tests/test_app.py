import os
import datetime as dt
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app, aggregate, sessions, attempts, connection_sets, active_connections, cleanup
from connections import Connection
import time
from data import MetaProvider

class DashboardTests(unittest.TestCase):
    def setUp(self):
        sessions.clear()
        connection_sets.clear()
        active_connections.clear()
        attempts.clear()
        self.client=TestClient(app)
    def login(self):
        res=self.client.post("/api/login",json={"username":"demo","password":"demo-dashboard"})
        self.assertEqual(res.status_code,200)
        self.assertIn("HttpOnly",res.headers["set-cookie"])
        self.assertIn("SameSite=strict",res.headers["set-cookie"])
    def query(self, **kw):
        today=dt.date.today()
        return dict(business="demo-b1",account="demo-a1",start=str(today-dt.timedelta(days=6)),end=str(today),**kw)
    def test_auth_required(self):
        for path in ["/api/session","/api/businesses","/api/accounts?business=demo-b1","/api/report"]:
            res=self.client.get(path,params=self.query() if path=="/api/report" else None)
            self.assertEqual(res.status_code,401)
        self.assertEqual(self.client.post("/api/login",json={"username":"demo","password":"wrong"}).status_code,401)
    def test_login_logout(self):
        self.login()
        self.assertEqual(self.client.get("/api/session").json()["mode"],"demo")
        self.assertEqual(self.client.post("/api/logout").status_code,200)
        self.assertEqual(self.client.get("/api/businesses").status_code,401)
    def test_report_and_filter(self):
        self.login()
        businesses=self.client.get("/api/businesses").json()
        self.assertEqual(len(businesses),2)
        self.assertEqual(len(self.client.get("/api/accounts",params={"business":"demo-b1"}).json()),2)
        res=self.client.get("/api/report",params=self.query())
        self.assertEqual(res.status_code,200)
        body=res.json()
        self.assertEqual(len(body["daily"]),7)
        self.assertEqual(body["currency"],"EUR")
        self.assertTrue(body["has_data"])
        self.assertAlmostEqual(body["kpis"]["spend"],sum(c["spend"] for c in body["table"]),places=2)
        self.assertAlmostEqual(body["kpis"]["ctr"],100*body["kpis"]["clicks"]/body["kpis"]["impressions"],places=4)
        one=body["campaigns"][0]["id"]
        result=self.client.get("/api/report",params=self.query(campaign=one)).json()
        self.assertEqual(len(result["table"]),1)
        self.assertEqual(result["table"][0]["id"],one)
    def test_access_and_dates(self):
        self.login()
        q=self.query();q["account"]="demo-a3"
        self.assertEqual(self.client.get("/api/report",params=q).status_code,404)
        q=self.query();q["start"]="2020-01-01"
        self.assertEqual(self.client.get("/api/report",params=q).status_code,400)
        self.assertEqual(self.client.get("/api/report",params=self.query(campaign="unknown")).status_code,404)
    def test_cross_origin(self):
        self.assertEqual(self.client.post("/api/login",json={"username":"demo","password":"demo-dashboard"},headers={"Origin":"https://untrusted.invalid"}).status_code,403)
    def test_missing_and_zero(self):
        data=aggregate([dict(spend=10,impressions=100,clicks=0,conversions=None)])
        self.assertEqual(data["ctr"],0)
        self.assertIsNone(data["cpc"])
        self.assertIsNone(data["cpa"])
        self.assertIsNone(aggregate([])["spend"])
    def test_weighted_ratios(self):
        result=aggregate([dict(spend=10,impressions=100,clicks=10,conversions=1),dict(spend=20,impressions=900,clicks=10,conversions=2)])
        self.assertEqual(result["ctr"],2)
        self.assertEqual(result["cpc"],1.5)
        self.assertEqual(result["cpa"],10)
    def test_meta_adapter_with_mock_responses(self):
        with patch.dict(os.environ,{"META_ACCESS_TOKEN":"fake-token","META_API_VERSION":"v27.0","META_CONVERSION_ACTION":"purchase"}):
            provider=MetaProvider()
        with patch.object(provider,"get",side_effect=[
            [{"id":"c1","name":"Sale","effective_status":"ACTIVE"}],
            [{"campaign_id":"c1","date_start":"2025-01-01","spend":"12.50","impressions":"1000","clicks":"25","actions":[{"action_type":"purchase","value":"3"},{"action_type":"omni_purchase","value":"3"}]}]
        ]) as mock_get:
            campaigns,rows=provider.report("act_123",dt.date(2025,1,1),dt.date(2025,1,1))
            self.assertEqual(campaigns[0]["status"],"ACTIVE")
            self.assertEqual(rows[0]["conversions"],3)
            self.assertEqual(rows[0]["spend"],12.5)
            self.assertEqual(mock_get.call_args.kwargs["level"],"campaign")
    def test_data_error_is_visible(self):
        from data import DataError
        self.login()
        with patch("app.provider.businesses",side_effect=DataError("Insufficient permissions.")):
            response=self.client.get("/api/businesses")
            self.assertEqual(response.status_code,502)
            self.assertEqual(response.json()["detail"],"Insufficient permissions.")
    def test_previous_period_and_signals(self):
        self.login()
        response=self.client.get("/api/report",params=self.query(mode="demo",compare=True))
        self.assertEqual(response.status_code,200)
        body=response.json()
        self.assertEqual(len(body["previous"]["daily"]),7)
        self.assertEqual(dt.date.fromisoformat(body["previous"]["end"]),dt.date.fromisoformat(body["start"])-dt.timedelta(days=1))
        self.assertTrue(body["insights"])
    def test_live_disabled_without_configuration(self):
        self.login()
        self.assertFalse(self.client.get("/api/session").json()["live_available"])
        self.assertEqual(self.client.get("/api/businesses?mode=live").status_code,400)
    def test_direct_account_group(self):
        with patch.dict(os.environ,{"META_ACCESS_TOKEN":"fake-token","META_API_VERSION":"v27.0"}):
            provider=MetaProvider()
        with patch.object(provider,"get",side_effect=[[],[{"id":"act_x","name":"Account","currency":"EUR"}]]) as m:
            self.assertEqual(provider.businesses()[0]["id"],"direct-accounts")
            self.assertEqual(provider.accounts("direct-accounts")[0]["id"],"act_x")
            self.assertEqual(m.call_args.args[0],"me/adaccounts")
    def test_live_demo_isolation_and_empty_live(self):
        from data import DemoProvider
        self.login()
        with patch("app.MODE","live"),patch("app.provider") as live:
            live.businesses.return_value=[{"id":"direct-accounts","name":"Direct"}]
            live.accounts.return_value=[{"id":"act_test","name":"Test","currency":"EUR"}]
            live.report.return_value=([],[])
            live.conversion="purchase"
            sid=self.client.cookies.get("session")
            record=Connection("Test",live)
            connection_sets[sid][record.id]=record
            active_connections[sid]=record.id
            demo=self.client.get("/api/businesses?mode=demo")
            self.assertEqual(demo.json()[0]["id"],DemoProvider.businesses_data[0]["id"])
            live.businesses.assert_not_called()
            q=self.query();q.update(mode="live",business="direct-accounts",account="act_test")
            result=self.client.get("/api/report",params=q)
            self.assertEqual(result.status_code,200)
            body=result.json()
            self.assertEqual(body["mode"],"live")
            self.assertFalse(body["has_data"])
            self.assertIsNone(body["kpis"]["spend"])
            self.assertEqual(body["table"],[])
            q["account"]="demo-a1"
            self.assertEqual(self.client.get("/api/report",params=q).status_code,404)
    def test_prior_error_does_not_replace_current_report(self):
        from data import DataError
        self.login()
        from app import provider
        q=self.query(compare=True)
        today=dt.date.today()
        good=provider.report("demo-a1",today-dt.timedelta(days=6),today)
        with patch.object(provider,"report",side_effect=[good,DataError("Previous period unavailable.")]):
            body=self.client.get("/api/report",params=q).json()
            self.assertTrue(body["has_data"])
            self.assertIsNone(body["previous"])
            self.assertIn("unavailable",body["comparison_error"])
    def _conn_input(self, token="test-token-not-a-real-credential", name="Test connection"):
        return {"name":name,"token":token,"version":"v27.0","conversion":"purchase"}
    def _meta_info(self, **kw):
        info={"user":"Fictional user","permissions":["ads_read","business_management"],"business_count":0,"account_count":1,"expires_at":int(time.time()+7200),"data_access_expires_at":None,"checked_at":time.time()}
        info.update(kw)
        return info
    def test_connections_require_auth(self):
        for method,path in [("GET","/api/connections"),("POST","/api/connections/test"),("POST","/api/connections")]:
            kwargs={"json":self._conn_input()} if method=="POST" else {}
            self.assertEqual(self.client.request(method,path,**kwargs).status_code,401)
    def test_default_demo_password_cannot_add_real_token(self):
        self.login()
        self.assertEqual(self.client.post("/api/connections",json=self._conn_input()).status_code,403)
    def test_test_only_save_and_remove(self):
        self.login()
        token="test-token-never-returned"
        with patch("app.PASSWORD","secure-test-password-2026"),patch.object(MetaProvider,"inspect",return_value=self._meta_info()):
            test=self.client.post("/api/connections/test",json=self._conn_input(token))
            self.assertEqual(test.status_code,200)
            self.assertNotIn(token,test.text)
            self.assertEqual(self.client.get("/api/connections").json()["items"],[])
            result=self.client.post("/api/connections",json=self._conn_input(token))
            self.assertEqual(result.status_code,200)
            self.assertNotIn(token,result.text)
            item=result.json()
            self.assertEqual(item["state"],"expiring")
            self.assertEqual(self.client.get("/api/session").json()["active_connection"],item["id"])
            self.assertNotIn(token,self.client.get("/api/connections").text)
            self.assertEqual(self.client.delete("/api/connections/"+item["id"]).status_code,200)
            self.assertFalse(self.client.get("/api/session").json()["live_available"])
    def test_multiple_connections_and_selection_isolation(self):
        self.login()
        with patch("app.PASSWORD","secure-test-password-2026"),patch.object(MetaProvider,"inspect",return_value=self._meta_info()):
            a=self.client.post("/api/connections",json=self._conn_input(name="A")).json()
            b=self.client.post("/api/connections",json=self._conn_input(name="B",token="second-token-testing")).json()
            self.assertNotEqual(a["id"],b["id"])
            self.assertEqual(self.client.get("/api/connections").json()["active"],b["id"])
            self.assertEqual(self.client.post("/api/connections/"+a["id"]+"/activate").status_code,200)
            self.assertEqual(self.client.get("/api/connections").json()["active"],a["id"])
        other=TestClient(app)
        self.assertEqual(other.post("/api/login",json={"username":"demo","password":"demo-dashboard"}).status_code,200)
        self.assertEqual(other.get("/api/connections").json()["items"],[])
        self.assertEqual(other.delete("/api/connections/"+a["id"]).status_code,404)
        self.assertEqual(other.get("/api/businesses",params={"mode":"live","connection_id":a["id"]}).status_code,400)
    def test_replace_failure_preserves_existing_token(self):
        from data import DataError
        self.login()
        with patch("app.PASSWORD","secure-test-password-2026"),patch.object(MetaProvider,"inspect",return_value=self._meta_info()):
            conn=self.client.post("/api/connections",json=self._conn_input()).json()
            cid=conn["id"]
            with patch.object(MetaProvider,"inspect",side_effect=DataError("Invalid token","invalid")):
                r=self.client.put("/api/connections/"+cid,json=self._conn_input(token="bad-token-testing",name="Changed"))
                self.assertEqual(r.status_code,502)
            self.assertEqual(self.client.get("/api/connections").json()["items"][0]["name"],"Test connection")
            r=self.client.put("/api/connections/"+cid,json=self._conn_input(token="new-token-testing",name="Changed"))
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.json()["name"],"Changed")
            self.assertEqual(r.json()["id"],cid)
    def test_logout_and_expiry_clear_connections(self):
        self.login()
        sid=self.client.cookies.get("session")
        with patch("app.PASSWORD","secure-test-password-2026"),patch.object(MetaProvider,"inspect",return_value=self._meta_info()):
            self.client.post("/api/connections",json=self._conn_input())
        self.assertTrue(connection_sets[sid])
        self.client.post("/api/logout")
        self.assertNotIn(sid,connection_sets)
        self.login()
        sid=self.client.cookies.get("session")
        sessions[sid]=time.time()-1
        cleanup()
        self.assertNotIn(sid,connection_sets)
    def test_validation_does_not_echo_secret(self):
        self.login()
        token="sensitive-test-token"
        malformed=self._conn_input(token)
        malformed["version"]="wrong"
        result=self.client.post("/api/connections",json=malformed)
        self.assertEqual(result.status_code,422)
        self.assertNotIn(token,result.text)
    def test_inspection_and_unknown_expiry(self):
        from data import DataError
        p=MetaProvider("fake-token-test","v27.0","purchase")
        with patch.object(p,"_json",side_effect=[{"name":"Fictional user"},DataError("Cannot debug token")]),patch.object(p,"get",side_effect=[[{"permission":"ads_read","status":"granted"},{"permission":"business_management","status":"granted"}],[],[{"id":"act_1"}]]):
            result=p.inspect()
        self.assertIsNone(result["expires_at"])
        self.assertEqual(result["account_count"],1)
    def test_inspection_rejects_missing_permissions(self):
        from data import DataError
        p=MetaProvider("fake-token-test","v27.0","purchase")
        with patch.object(p,"_json",return_value={"name":"Test"}),patch.object(p,"get",return_value=[{"permission":"ads_read","status":"granted"}]):
            with self.assertRaises(DataError):
                p.inspect()
    def test_ui_assets(self):
        self.assertEqual(self.client.get("/").status_code,200)
        self.assertEqual(self.client.get("/static/app.js").status_code,200)
        self.assertEqual(self.client.get("/static/style.css").status_code,200)
        self.assertEqual(self.client.get("/static/.env").status_code,404)

if __name__=="__main__":
    unittest.main()
