import datetime as dt
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app, aggregate, sessions, attempts, connection_sets, active_connections
from data import MetaProvider
from connections import Connection
from validation import DataError, normalize_report, number, warning_summary

START = dt.date(2026,1,1)
END = dt.date(2026,1,2)
CAMPAIGNS = [{"id":"c1","name":"Example campaign","effective_status":"ACTIVE"}]
BASE = {"campaign_id":"c1","date_start":str(START),"spend":"100.50","impressions":"10000","clicks":"200","actions":[{"action_type":"purchase","value":"10"}]}

class SchemaTests(unittest.TestCase):
    def normalize(self, rows):
        return normalize_report(CAMPAIGNS,rows,START,END,"purchase")[1]
    def test_numeric_strings_and_reordered_extra_fields(self):
        row=dict(reversed(list(dict(BASE,reach="8000",frequency="1.2").items())))
        result=self.normalize([row]); self.assertEqual(warning_summary(result),[])
        self.assertEqual(aggregate(result)["ctr"],2); self.assertEqual(aggregate(result)["spend"],100.5)
        self.assertNotIn("reach",result[0])
    def test_missing_renamed_metrics_do_not_become_zero(self):
        row=dict(BASE);row["cost"]=row.pop("spend");row.pop("clicks")
        normalized=self.normalize([row]);result=aggregate(normalized)
        for k in ("spend","clicks","ctr","cpc","cpa"): self.assertIsNone(result[k])
        self.assertEqual(result["impressions"],10000)
        self.assertEqual(warning_summary(normalized),[{"field":"clicks","reason":"missing","count":1},{"field":"spend","reason":"missing","count":1}])
    def test_invalid_numeric_values(self):
        for value in (True,False,-5,"-5","NaN","Infinity",float("inf"),"1e1000",10**1000,[],{},"bad"):
            with self.subTest(value=type(value).__name__):
                self.assertIsNone(number(value)); row=self.normalize([dict(BASE,clicks=value)])[0]
                self.assertIsNone(row["clicks"]);self.assertIn(("clicks","invalid"),row["_validation_issues"])
    def test_zero_and_fractional_conversions_are_retained(self):
        rows=self.normalize([dict(BASE,clicks="0",actions=[{"action_type":"purchase","value":"0.5"}])]);data=aggregate(rows)
        self.assertEqual(data["clicks"],0);self.assertEqual(data["ctr"],0);self.assertIsNone(data["cpc"]);self.assertEqual(data["conversions"],0.5)
        self.assertEqual(warning_summary(rows),[])
    def test_action_missing_and_invalid_shape(self):
        for actions,reason in [(None,"missing"),([],"action_not_reported"),([{"action_type":"lead","value":"4"}],"action_not_reported"),({},"invalid"),(["bad"],"invalid"),([{"action_type":None}],"invalid"),([{"action_type":"purchase","value":"NaN"}],"invalid")]:
            with self.subTest(reason=reason):
                row=self.normalize([dict(BASE,actions=actions)])[0];self.assertIsNone(row["conversions"]);self.assertIn(("conversions",reason),row["_validation_issues"])
    def test_selected_action_zero_is_not_missing(self):
        rows=self.normalize([dict(BASE,actions=[{"action_type":"purchase","value":"0"},{"action_type":"omni_purchase","value":"5"}])]);self.assertEqual(rows[0]["conversions"],0);self.assertEqual(warning_summary(rows),[])
    def test_critical_fields_missing_or_invalid(self):
        for field in ("campaign_id","date_start"):
            with self.subTest(field=field):
                row=dict(BASE);row.pop(field)
                with self.assertRaisesRegex(DataError,field): self.normalize([row])
        for day in ("2026-02-30","2026-01-03","20260101",42):
            with self.assertRaisesRegex(DataError,"date_start"): self.normalize([dict(BASE,date_start=day)])
    def test_duplicate_rows_and_campaigns_blocked(self):
        with self.assertRaisesRegex(DataError,"Duplicate campaign/day"): self.normalize([BASE,BASE])
        with self.assertRaisesRegex(DataError,"Duplicate campaign identifier"): normalize_report(CAMPAIGNS*2,[BASE],START,END,"purchase")
    def test_invalid_response_envelope_and_items(self):
        p=MetaProvider("test-token-fake","v27.0","purchase")
        for response in ([],{"data":{}},{"data":[None]},{"data":[],"paging":[]},{"data":[],"paging":{"next":"x","cursors":[]}}):
            with patch.object(p,"_json",return_value=response):
                with self.assertRaises(DataError): p.get("act_test/insights")
    def test_account_metadata_fallback_and_invalid_id(self):
        p=MetaProvider("test-token-fake","v27.0","purchase")
        with patch.object(p,"get",return_value=[{"id":"act_test","name":None,"currency":None}]):
            self.assertEqual(p.accounts("direct-accounts"),[{"id":"act_test","name":"act_test","currency":""}])
        with patch.object(p,"get",return_value=[{"name":"No id"}]):
            with self.assertRaisesRegex(DataError,"id"): p.accounts("direct-accounts")
    def test_warning_counts_and_incomplete_totals(self):
        rows=self.normalize([dict(BASE,clicks=None),dict(BASE,date_start=str(END),clicks="bad")]);self.assertEqual(len(warning_summary(rows)),2);self.assertIsNone(aggregate(rows)["clicks"])
        rows=self.normalize([dict(BASE,clicks=None),dict(BASE,date_start=str(END),clicks=None)]);self.assertEqual(warning_summary(rows),[{"field":"clicks","reason":"missing","count":2}]);self.assertEqual(aggregate(rows)["spend"],201)

class ReportValidationTests(unittest.TestCase):
    def setUp(self):
        sessions.clear();attempts.clear();connection_sets.clear();active_connections.clear()
        self.client=TestClient(app); self.assertEqual(self.client.post("/api/login",json={"username":"demo","password":"demo-dashboard"}).status_code,200)
        self.p=MetaProvider("test-token-not-a-credential","v27.0","purchase")
        sid=self.client.cookies.get("session"); conn=Connection("Test",self.p);connection_sets[sid][conn.id]=conn;active_connections[sid]=conn.id
        self.query={"business":"direct-accounts","account":"act_test","start":str(START),"end":str(END),"mode":"live","connection_id":conn.id}
    def get_report(self, rows, prior=None, **query):
        responses=[[],[{"id":"act_test","name":"Test","currency":"EUR"}],CAMPAIGNS,rows]
        if prior is not None: responses.extend([CAMPAIGNS,prior])
        with patch.object(self.p,"get",side_effect=responses):
            return self.client.get("/api/report",params=dict(self.query,**query))
    def test_partial_live_report_has_warnings_no_fallback(self):
        response=self.get_report([dict(BASE,spend=None)]);self.assertEqual(response.status_code,200);body=response.json()
        self.assertEqual(body["mode"],"live");self.assertIsNone(body["kpis"]["spend"]);self.assertEqual(body["kpis"]["ctr"],2)
        self.assertEqual(body["validation_warnings"],[{"field":"spend","reason":"missing","count":1}]);self.assertNotIn("test-token-not-a-credential",response.text)
    def test_critical_live_report_returns_controlled_error(self):
        row=dict(BASE);row.pop("campaign_id");response=self.get_report([row]);self.assertEqual(response.status_code,502);self.assertIn("campaign_id",response.json()["detail"]);self.assertNotIn("KeyError",response.text);self.assertNotIn("test-token-not-a-credential",response.text)
    def test_prior_validation_warning_is_separate(self):
        prior=[dict(BASE,date_start="2025-12-30",clicks=None)];response=self.get_report([BASE],prior,compare=True);self.assertEqual(response.status_code,200);body=response.json();self.assertEqual(body["validation_warnings"],[]);self.assertEqual(body["previous"]["validation_warnings"],[{"field":"clicks","reason":"missing","count":1}]);self.assertEqual(body["kpis"]["clicks"],200)
    def test_critical_prior_does_not_hide_current(self):
        response=self.get_report([BASE],[dict(BASE,date_start="broken")],compare=True);self.assertEqual(response.status_code,200);body=response.json();self.assertIsNone(body["previous"]);self.assertIn("date_start",body["comparison_error"]);self.assertEqual(body["kpis"]["clicks"],200)
    def test_campaign_filter_scopes_warning(self):
        row=dict(BASE,campaign_id="c2",clicks=None);response=self.get_report([BASE,row],campaign="c1");self.assertEqual(response.status_code,200);self.assertEqual(response.json()["validation_warnings"],[])
    def test_empty_live_is_not_demo(self):
        response=self.get_report([]);self.assertEqual(response.status_code,200);body=response.json();self.assertEqual(body["mode"],"live");self.assertFalse(body["has_data"]);self.assertIsNone(body["kpis"]["spend"]);self.assertEqual(body["validation_warnings"],[])
    def test_demo_has_no_quality_warning(self):
        response=self.client.get("/api/report",params=dict(self.query,mode="demo",business="demo-b1",account="demo-a1"));self.assertEqual(response.status_code,200);self.assertEqual(response.json()["validation_warnings"],[])
