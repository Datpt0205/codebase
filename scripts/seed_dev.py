"""Demo tenants and users in a local database, so a first sign-in works.

`make seed-dev` runs this, then `keycloak_dev_users.py` gives each user a
login. Refuses outside the `local` profile.
"""

from __future__ import annotations

import asyncio
import os
import sys

from dw_platform.testing import seed_test_env


def main() -> None:
    if os.environ.get("DW_API_PROFILE", "local") != "local":
        sys.exit("refusing: demo users are for the local profile only")
    url = os.environ.get("DW_DATABASE_URL")
    if not url:
        sys.exit("DW_DATABASE_URL is not set (copy .env.example to .env)")
    print(asyncio.run(seed_test_env(url)))


if __name__ == "__main__":
    main()
