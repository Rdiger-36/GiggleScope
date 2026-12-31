"""Sign-in through an OpenID Connect provider: authorization code flow with PKCE, state and nonce."""
import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import jwt

import config
from accounts import Refused
from texts import Text

# Only signatures with a public key. With HS256 or none anybody could write a token
ALGORITHMS = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA"]
_meta, _keys, _open, _lock = {}, {}, {}, threading.Lock()


class Unreachable(Exception):
    """The provider does not answer as it should. The text contains no credentials."""


def ready():
    """Is everything set that a sign-in needs?"""
    return bool(config.OIDC_ISSUER and config.OIDC_CLIENT_ID)


def fetch(url, data=None, **headers):
    """JSON from the provider."""
    if not url.startswith(("https://", "http://")):
        raise Unreachable(Text("address from the login service is not valid"))
    req = urllib.request.Request(url, data and urllib.parse.urlencode(data).encode(), {"Accept": "application/json", "User-Agent": "GiggleScope", **headers})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read(1_000_000))
    except urllib.error.HTTPError as e:
        try:
            why = json.loads(e.read(10_000)).get("error", "")
        except (ValueError, AttributeError):
            why = ""
        raise Unreachable(f"HTTP {e.code}{f', {why}' if isinstance(why, str) and why.replace('_', '').isalnum() else ''}") from None
    except (OSError, ValueError) as e:
        raise Unreachable(type(getattr(e, "reason", e)).__name__) from None


def provider(issuer=None):
    """The addresses of the provider, kept for an hour."""
    issuer = issuer or config.OIDC_ISSUER
    if issuer not in _meta or time.time() - _meta[issuer][0] > 3600:
        d = fetch(issuer + "/.well-known/openid-configuration")
        if not isinstance(d, dict) or str(d.get("issuer", "")).rstrip("/") != issuer:
            raise Unreachable(Text("the login service names another issuer"))
        if missing := [k for k in ("authorization_endpoint", "token_endpoint", "jwks_uri") if not d.get(k)]:
            raise Unreachable(Text("missing: {0}", ', '.join(missing)))
        _meta[issuer] = time.time(), d
    return _meta[issuer][1]


def start(back):
    """(address to send the browser to, state). back is the address of the callback."""
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    meta = provider()
    with _lock:
        for k in [k for k, v in _open.items() if time.time() - v["t"] > 600] + list(_open)[:-500]:
            _open.pop(k, None)
        _open[state] = {"t": time.time(), "nonce": nonce, "verifier": verifier, "back": back}
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    q = {"response_type": "code", "client_id": config.OIDC_CLIENT_ID, "redirect_uri": back, "scope": config.OIDC_SCOPES, "state": state, "nonce": nonce,
         "code_challenge": challenge, "code_challenge_method": "S256"}
    url = meta["authorization_endpoint"]
    return url + ("&" if "?" in url else "?") + urllib.parse.urlencode(q), state


def verify(token, meta, nonce):
    """The content of an ID token after checking signature, issuer, audience, time and nonce."""
    keys = _keys.setdefault(meta["jwks_uri"], jwt.PyJWKClient(meta["jwks_uri"], timeout=10))
    try:
        claims = jwt.decode(token, keys.get_signing_key_from_jwt(token).key, algorithms=ALGORITHMS, audience=config.OIDC_CLIENT_ID, issuer=meta["issuer"],
                            leeway=60, options={"require": ["exp", "iat", "sub", "aud", "iss"]})
    except jwt.PyJWTError as e:
        raise Unreachable(Text("token not valid ({0})", type(e).__name__)) from None
    if not secrets.compare_digest(str(claims.get("nonce", "")).encode(), nonce.encode()):
        raise Unreachable(Text("token belongs to another sign-in"))
    if claims.get("azp", config.OIDC_CLIENT_ID) != config.OIDC_CLIENT_ID:
        raise Unreachable(Text("token belongs to another program"))
    return claims


def finish(state, cookie, code):
    """Exchanges the code. Returns (subject, name, groups, second factor used). The cookie ties the answer to the browser that asked."""
    with _lock:
        flow = _open.pop(state, None)
    if not flow or not cookie or not secrets.compare_digest(state.encode(), cookie.encode()) or time.time() - flow["t"] > 600:
        raise Refused(Text("The sign-in has expired. Please try again."))
    meta, secret = provider(), config.secret("OIDC_CLIENT_SECRET")
    data, head = {"grant_type": "authorization_code", "code": code, "redirect_uri": flow["back"], "code_verifier": flow["verifier"]}, {}
    if secret and "client_secret_basic" in meta.get("token_endpoint_auth_methods_supported", ["client_secret_basic"]):
        q = urllib.parse.quote_plus
        head["Authorization"] = "Basic " + base64.b64encode(f"{q(config.OIDC_CLIENT_ID)}:{q(secret)}".encode()).decode()
    else:
        data.update({"client_id": config.OIDC_CLIENT_ID, **({"client_secret": secret} if secret else {})})
    answer = fetch(meta["token_endpoint"], data, **head)
    claims = verify(str(answer.get("id_token", "")), meta, flow["nonce"])
    more = {}
    # Many providers put groups and name only there
    if meta.get("userinfo_endpoint") and answer.get("access_token") and (config.OIDC_GROUPS_CLAIM not in claims or "preferred_username" not in claims):
        more = fetch(meta["userinfo_endpoint"], Authorization=f"Bearer {answer['access_token']}")
        if more.get("sub") != claims["sub"]:
            raise Unreachable(Text("details belong to another account"))
    both = {**more, **claims}
    groups = both.get(config.OIDC_GROUPS_CLAIM) or []
    groups = {str(g) for g in groups} if isinstance(groups, list) else {str(groups)}
    name = str(both.get("name") or both.get("preferred_username") or both.get("email") or both["sub"])
    amr = claims.get("amr")
    return f"{meta['issuer']}|{claims['sub']}", "".join(c for c in name if c.isprintable())[:60] or "?", groups, isinstance(amr, list) and "mfa" in amr
