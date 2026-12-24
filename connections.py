"""Session-local connection records. Never serialize or persist provider credentials."""
import time
import secrets
from dataclasses import dataclass, field
from data import MetaProvider

@dataclass
class Connection:
    name: str
    provider: MetaProvider = field(repr=False)
    id: str = field(default_factory=lambda:secrets.token_urlsafe(16))
    info: dict = field(default_factory=dict)
    state: str = "unchecked"
    error: str = ""
    last_sync: float | None = None
    configured: bool = False

    def public(self):
        state=self.state
        deadlines=[self.info[k] for k in ("expires_at","data_access_expires_at") if self.info.get(k)]
        if deadlines and state in ("connected","unchecked"):
            remaining=min(deadlines)-time.time()
            if remaining<=0: state="expired"
            elif remaining<=86400: state="expiring"
        return dict(id=self.id,name=self.name,version=self.provider.version,conversion=self.provider.conversion,
                    state=state,error=self.error,last_sync=self.last_sync,configured=self.configured,**self.info)
