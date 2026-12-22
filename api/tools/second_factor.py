"""Replaces the authenticator after a lost phone. Run on the server only:

    docker exec -it <api container> python -m tools.second_factor reset

Nothing changes until a code from the new phone is typed. The output holds secrets: close the window afterwards.
"""

import sys
from datetime import UTC, datetime

import segno

from kwart import credentials as cred
from kwart.db import open_db
from kwart.sign_in import active_user, replace_second_factor


def reset() -> int:
    with open_db() as db:
        user = active_user(db)
        if user is None:
            print("There is no account yet.")
            return 1
        secret = cred.new_totp_secret()
        segno.make(cred.totp_uri(secret, user.email), error="m", micro=False).terminal(compact=True)
        print("Scan this with your authenticator app, or type this key:", " ".join(secret[i:i + 4] for i in range(0, 32, 4)))
        db.rollback()   # no open transaction while waiting for the code
        for _ in range(5):
            try:
                code = "".join(input("Code from the app: ").split())
            except (EOFError, KeyboardInterrupt):
                break
            step = cred.totp_step(secret, code, datetime.now(UTC).timestamp(), 0)
            if step:
                codes = replace_second_factor(db, secret, step)
                db.commit()
                print("\nDone. The old phone and the old recovery codes no longer work, and every session has ended.")
                print("New recovery codes, shown only now:\n")
                print("\n".join(f"  {c}" for c in codes))
                return 0
            print("That code is not right.")
    print("Nothing was changed.")
    return 1


if __name__ == "__main__":
    if sys.argv[1:] != ["reset"]:
        sys.exit("Usage: python -m tools.second_factor reset")
    sys.exit(reset())
