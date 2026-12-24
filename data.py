"""Read-only data providers. Demo data is synthetic, never from Meta."""
import datetime as dt
import hashlib
import json
import os
import re
import urllib.parse
import urllib.request
import urllib.error
import time

from validation import DataError, number, objects, entity_list, normalize_report, schema_error, text_or

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

OPENER = urllib.request.build_opener(NoRedirect())

class DemoProvider:
    mode = "demo"
    conversion = "purchase"
    businesses_data = [
        {"id":"demo-b1","name":"Northstar Studio"},
        {"id":"demo-b2","name":"Evergreen Collective"},
    ]
    accounts_data = {
        "demo-b1":[{"id":"demo-a1","name":"Retail Europe","currency":"EUR"},{"id":"demo-a2","name":"Lifestyle Brands","currency":"EUR"}],
        "demo-b2":[{"id":"demo-a3","name":"Growth Campaigns","currency":"USD"}]
    }
    def businesses(self):
        return self.businesses_data
    def accounts(self, business):
        return self.accounts_data.get(business, [])
    def report(self, account, start, end):
        names = ["Winter collection", "Brand awareness", "Retargeting", "New customer offer"]
        campaigns = [{"id":f"{account}-{i}", "name":name, "status":["ACTIVE","ACTIVE","ACTIVE","PAUSED"][i]} for i,name in enumerate(names)]
        rows = []
        for i in range((end-start).days+1):
            day = start + dt.timedelta(days=i)
            for j,campaign in enumerate(campaigns):
                if j == 3 and day.weekday() > 2:
                    continue
                seed = int(hashlib.sha256(f"{account}:{day}:{j}".encode()).hexdigest()[:8],16)
                impressions = 600 + seed % 3200 + 300*j
                clicks = round(impressions * (0.012 + (seed % 22)/1000))
                spend = round(clicks * (0.35 + (seed % 60)/100), 2)
                conversions = round(clicks * (0.025 + (seed % 9)/100))
                rows.append(dict(campaign_id=campaign["id"], date=str(day), spend=spend, impressions=impressions, clicks=clicks, conversions=conversions))
        return campaigns, rows

class MetaProvider:
    mode = "live"
    def __init__(self, token=None, version=None, conversion=None):
        self.token = token if token is not None else os.environ.get("META_ACCESS_TOKEN","")
        self.version = version if version is not None else os.environ.get("META_API_VERSION","")
        self.conversion = conversion if conversion is not None else os.environ.get("META_CONVERSION_ACTION","purchase")
        if not self.token or not re.fullmatch(r"v\d+\.\d+",self.version):
            raise DataError("Live mode requires META_ACCESS_TOKEN and a valid META_API_VERSION.")
    def _json(self, path, params, authorization=None):
        if not re.fullmatch(r"[a-zA-Z0-9_/]+",path):
            raise DataError("Invalid Meta resource.")
        url = f"https://graph.facebook.com/{self.version}/{path}?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(url, headers={"Authorization":f"Bearer {authorization or self.token}", "Accept":"application/json"})
        try:
            with OPENER.open(request,timeout=20) as response:
                data=json.load(response)
        except urllib.error.HTTPError as error:
            try: code=json.load(error).get("error",{}).get("code")
            except Exception: code=None
            if code==190:
                raise DataError("Meta access token is expired or invalid. Replace it in Connections.","invalid") from None
            if code in (10,200) or error.code==403:
                raise DataError("Insufficient Meta permissions for this resource.","permission") from None
            if code in (4,17,32,613) or error.code==429:
                raise DataError("Meta request limit reached. Try again later.","rate_limit") from None
            raise DataError("Meta returned an API error. Check configuration and resource access.") from None
        except (OSError,ValueError):
            raise DataError("Meta is temporarily unavailable or returned invalid data.","unavailable") from None
        if not isinstance(data,dict) or "error" in data:
            raise DataError("Unexpected Meta API response.")
        return data

    def inspect(self):
        profile=self._json("me",{"fields":"id,name"})
        permissions=self.get("me/permissions")
        granted=sorted({p.get("permission") for p in objects(permissions,"permissions") if p.get("status")=="granted" and isinstance(p.get("permission"),str)})
        missing=sorted({"ads_read","business_management"}-set(granted))
        if missing:
            raise DataError("Missing required permissions: "+", ".join(missing)+".","permission")
        businesses=entity_list(self.get("me/businesses",fields="id,name"),"businesses")
        accounts=entity_list(self.get("me/adaccounts",fields="id,name,currency"),"ad accounts",account=True)
        expiry=None
        data_expiry=None
        try:
            # Debug may be unavailable to a user token for some apps. Never assume an expiry.
            app_access=os.environ.get("META_DEBUG_ACCESS_TOKEN","") or self.token
            meta=self._json("debug_token",{"input_token":self.token},authorization=app_access).get("data",{})
            if not isinstance(meta,dict):
                meta={}
            if meta.get("is_valid") is False:
                raise DataError("Meta token is no longer valid.","invalid")
            if meta.get("is_valid") is True:
                expiry=meta.get("expires_at") if isinstance(meta.get("expires_at"),int) and meta["expires_at"]>0 else None
                data_expiry=meta.get("data_access_expires_at") if isinstance(meta.get("data_access_expires_at"),int) and meta["data_access_expires_at"]>0 else None
        except DataError as exc:
            if str(exc)=="Meta token is no longer valid.": raise
        deadlines=[v for v in (expiry,data_expiry) if v is not None]
        if deadlines and min(deadlines)<=time.time():
            raise DataError("Meta token or data access has expired.","invalid")
        return {"user":text_or(profile.get("name"),"Unknown user"),"permissions":granted,
                "business_count":len(businesses),"account_count":len(accounts),
                "expires_at":expiry,"data_access_expires_at":data_expiry,"checked_at":time.time()}

    def get(self, path, **params):
        result = []
        params["limit"] = 100
        for _ in range(50):
            data=self._json(path,params)
            if not isinstance(data,dict) or "error" in data:
                raise schema_error("Expected a Meta response object.")
            result.extend(objects(data.get("data"),"response data"))
            paging = data.get("paging",{})
            if not isinstance(paging,dict):
                raise schema_error("Invalid paging object.")
            if not paging.get("next"):
                return result
            cursors = paging.get("cursors",{})
            cursor = cursors.get("after") if isinstance(cursors,dict) else None
            if not isinstance(cursor,str) or not cursor or cursor == params.get("after"):
                raise DataError("Meta pagination could not be completed.")
            params["after"] = cursor
        raise DataError("More than 50 API pages; narrow the reporting scope.")
    def businesses(self):
        return entity_list(self.get("me/businesses", fields="id,name"),"businesses") + [{"id":"direct-accounts","name":"Directly accessible ad accounts"}]
    def accounts(self, business):
        if business == "direct-accounts":
            return entity_list(self.get("me/adaccounts", fields="id,name,currency"),"ad accounts",account=True)
        owned = self.get(f"{business}/owned_ad_accounts", fields="id,name,currency")
        clients = self.get(f"{business}/client_ad_accounts", fields="id,name,currency")
        return list({a["id"]:a for a in entity_list(owned,"owned accounts",account=True)+entity_list(clients,"client accounts",account=True)}.values())
    def report(self, account, start, end):
        campaigns = self.get(f"{account}/campaigns",fields="id,name,effective_status")
        raw = self.get(f"{account}/insights", level="campaign", time_increment=1,
            time_range=json.dumps({"since":str(start),"until":str(end)}),
            fields="campaign_id,campaign_name,date_start,spend,impressions,clicks,actions")
        return normalize_report(campaigns,raw,start,end,self.conversion)
