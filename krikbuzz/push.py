"""Optional Web Push. Keep private keys outside the repository on the data volume."""
import asyncio
import base64
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from .store import Problem, encode


class Push:
    def __init__(self, store, folder):
        self.store = store
        self.subject = os.getenv("VAPID_SUBJECT")
        self.public = None
        if self.subject:
            from cryptography.hazmat.primitives import serialization as ser
            from cryptography.hazmat.primitives.asymmetric import ec
            import pywebpush
            self.library = pywebpush
            self.file = Path(folder) / "vapid.pem"
            with store.transaction():
                if not self.file.exists():
                    key = ec.generate_private_key(ec.SECP256R1())
                    self.file.touch(mode=0o600)
                    self.file.write_bytes(key.private_bytes(ser.Encoding.PEM,ser.PrivateFormat.PKCS8,
                                                            ser.NoEncryption()))
                key = ser.load_pem_private_key(self.file.read_bytes(),password=None)
            raw = key.public_key().public_bytes(ser.Encoding.X962,ser.PublicFormat.UncompressedPoint)
            self.public = base64.urlsafe_b64encode(raw).decode().rstrip("=")
            self.limit = asyncio.Semaphore(8)

    def register(self, data, remove=False):
        if not self.public:
            raise Problem(503,"Push is disabled on this server.")
        endpoint = data.get("endpoint")
        if not isinstance(endpoint,str) or len(endpoint)>2048:
            raise Problem(400,"Invalid subscription.")
        try:
            url = urlsplit(endpoint)
            valid = url.scheme == "https" and url.port in (None,443) and not url.username and (
                url.hostname in {"fcm.googleapis.com","updates.push.services.mozilla.com",
                                 "web.push.apple.com","push.services.mozilla.com"} or
                (url.hostname or "").endswith((".notify.windows.com",".push.apple.com")))
        except ValueError:
            valid = False
        if not valid:
            raise Problem(400, "Unsupported push service.")
        if remove:
            self.store.db.execute("DELETE FROM subscriptions WHERE endpoint=?",(endpoint,))
        else:
            keys = data.get("keys")
            if not isinstance(keys,dict) or not all(isinstance(keys.get(k),str) for k in ("p256dh","auth")):
                raise Problem(400,"Missing subscription keys.")
            self.store.db.execute("INSERT OR REPLACE INTO subscriptions VALUES(?,?)",
                                  (endpoint,encode(dict(endpoint=endpoint,keys=keys))))

    async def deliver(self, sub, content):
        async with self.limit:
            try:
                await asyncio.to_thread(self.library.webpush,subscription_info=sub,data=content,
                                        vapid_private_key=str(self.file),vapid_claims={"sub":self.subject},
                                        ttl=45,timeout=5)
            except self.library.WebPushException as error:
                if error.response is not None and error.response.status_code in (404,410):
                    self.register(sub,True)

    async def wicket(self, ball):
        if not self.public:
            return
        score = ball["score"]
        content = encode(dict(title=f'Wicket! {score["team"]} {score["runs"]}/{score["wickets"]}',
                              body=f'{ball["bowler"]} bowls {ball["batter"]} at {ball["display"]}.'))
        rows = self.store.db.execute("SELECT data FROM subscriptions").fetchall()
        await asyncio.gather(*(self.deliver(json.loads(r[0]),content) for r in rows),return_exceptions=True)
