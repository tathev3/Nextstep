import json
import os
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.request import Request as UpstreamRequest, urlopen

from fastapi import HTTPException, Request
from pydantic import BaseModel, ValidationError


class Identity(BaseModel):
    id: int
    name: str
    email: str
    role: Literal["employer", "seeker"]
    company_name: str | None


def current_user(request: Request) -> Identity:
    token = request.cookies.get("nextstep_session")
    if not token or not token.isascii() or not token.replace("-", "").replace("_", "").isalnum() or len(token) != 43:
        raise HTTPException(401, "Please log in to continue.")

    accounts_url = os.environ["ACCOUNTS_URL"].rstrip("/")
    upstream = UpstreamRequest(
        f"{accounts_url}/auth/me",
        headers={"Cookie": f"nextstep_session={token}"},
    )
    try:
        with urlopen(upstream, timeout=3) as response:
            return Identity.model_validate(json.load(response))
    except HTTPError as error:
        if error.code == 401:
            raise HTTPException(401, "Please log in to continue.") from error
        raise HTTPException(503, "Account service is unavailable.") from error
    except (URLError, TimeoutError, ValidationError, ValueError) as error:
        raise HTTPException(503, "Account service is unavailable.") from error
