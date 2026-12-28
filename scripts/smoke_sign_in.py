"""Sign in the way a browser does, then ask the API who that is.

    make smoke-sign-in            after `make seed-dev`, on a local stack

Proves the parts a first run needs together: Keycloak's realm, the demo users'
logins, the token's issuer and audience, and the membership in the database.
CI runs it on a clean machine. Exits 1 with the step that failed.
"""

from __future__ import annotations

import base64
import hashlib
import html
import os
import re
import secrets
import sys
from urllib.parse import parse_qs, urlsplit

import httpx

API = os.environ.get("SMOKE_API_URL", "http://localhost:8000")
WEB = os.environ.get("DW_PUBLIC_WEB_URL") or "http://localhost:3000"


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: smoke_sign_in.py <email of a seeded user>")
    email = sys.argv[1]
    realm = (
        f"{os.environ['NEXT_PUBLIC_KEYCLOAK_URL'].rstrip('/')}"
        f"/realms/{os.environ['NEXT_PUBLIC_KEYCLOAK_REALM']}/protocol/openid-connect"
    )
    client_id = os.environ["NEXT_PUBLIC_KEYCLOAK_CLIENT_ID"]
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())

    with httpx.Client(timeout=30) as http:
        page = http.get(
            f"{realm}/auth",
            params={
                "client_id": client_id,
                "redirect_uri": f"{WEB}/",
                "response_type": "code",
                "scope": "openid",
                "code_challenge": challenge.decode().rstrip("="),
                "code_challenge_method": "S256",
            },
        )
        form = re.search(r'<form[^>]+action="([^"]+)"', page.text)
        if form is None:
            sys.exit(f"no sign-in form (HTTP {page.status_code})")
        answer = http.post(
            html.unescape(form[1]),
            data={"username": email, "password": os.environ["DW_DEV_USER_PASSWORD"]},
            # By hand: Keycloak marks them Secure, which a browser sends to
            # http://localhost and httpx does not.
            headers={"Cookie": "; ".join(f"{c.name}={c.value}" for c in http.cookies.jar)},
        )
        code = parse_qs(urlsplit(answer.headers.get("location", "")).query).get("code")
        if not code:
            sys.exit(f"Keycloak refused {email} (HTTP {answer.status_code})")
        token = http.post(
            f"{realm}/token",
            data={
                "grant_type": "authorization_code",
                "client_id": client_id,
                "code": code[0],
                "redirect_uri": f"{WEB}/",
                "code_verifier": verifier,
            },
        )
        token.raise_for_status()
        me = http.get(
            f"{API}/api/v1/auth/bootstrap",
            headers={"Authorization": f"Bearer {token.json()['access_token']}"},
        )
    if me.status_code != 200 or not me.json().get("memberships"):
        sys.exit(f"the API gave {email} no workspace (HTTP {me.status_code}): {me.text[:300]}")
    print(f"{email} signed in: {len(me.json()['memberships'])} workspace(s)")


if __name__ == "__main__":
    main()
