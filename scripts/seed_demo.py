"""Create isolated practice logins. This targets only the local practice database."""
from pathlib import Path
import secrets
from krikbuzz.store import Store, password_hash

if __name__ == "__main__":
    path = Path("data/practice.sqlite")
    store = Store(path,warmup=45)
    with store.transaction():
        for role in ("fan","admin"):
            password = secrets.token_urlsafe(18)
            email = role+"@krikbuzz.test"
            store.db.execute("""INSERT INTO users(email,name,password,role) VALUES (?,?,?,?)
                              ON CONFLICT(email) DO UPDATE SET password=excluded.password""",
                             (email,"Practice "+role,password_hash(password),role))
            store.db.execute("DELETE FROM sessions WHERE user_id=(SELECT id FROM users WHERE email=?)",(email,))
            print(email,password)
    store.db.close()
    print("Local practice accounts ready. Start the server with DB_PATH=data/practice.sqlite")
