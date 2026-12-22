"""Recognise credentials and personal data in text. Precision over recall.

Generalises the secret scan of the knowledge-base skill. That scan is run by hand
over a small folder, so it can afford to match any `token: something`; this one runs
over every file written, where the word "token" is ordinary code. So a match here
needs a shape that ordinary text does not have: an issuer's own prefix, a checksum,
or a labelled value that looks random.

A finding carries the KIND of secret and never its value.

Minimum Python is 3.7 (`from __future__ import annotations`).
"""

from __future__ import annotations

import math
import re

MAX_TEXT = 1_000_000

# (kind, pattern, hosts of the issuer: sending a key there is its ordinary use)
_TOKENS = [
    ("AWS access key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b", ("amazonaws.com",)),
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})", ("github.com",)),
    ("Anthropic API key", r"\bsk-ant-[A-Za-z0-9_-]{24,}", ("anthropic.com",)),
    ("OpenAI-style API key", r"\bsk-(?:(?:proj|svcacct|admin)-(?=[\w-]{0,200}\d)(?=[\w-]{0,200}[A-Z])[\w-]{24,}|(?!ant-)(?:[a-z]+-)?[A-Za-z0-9_]{24,})", ("openai.com", "openrouter.ai", "deepseek.com")),
    ("Stripe live key", r"\b[sr]k_live_[A-Za-z0-9]{20,}", ("stripe.com",)),
    ("Slack token", r"\bxox[abeoprs]-[A-Za-z0-9-]{20,}", ("slack.com",)),
    ("Google API key", r"\bAIza[A-Za-z0-9_-]{35}", ("googleapis.com", "google.com")),
    ("GitLab token", r"\bglpat-[A-Za-z0-9_-]{20,}", ("gitlab.com",)),
    ("npm token", r"\bnpm_[A-Za-z0-9]{36}\b", ("npmjs.org",)),
    ("PyPI token", r"\bpypi-[A-Za-z0-9_-]{50,}", ("pypi.org",)),
    ("Hugging Face token", r"\bhf_[A-Za-z0-9]{34}\b", ("huggingface.co",)),
    ("private key", r"-----BEGIN (?:[A-Z]+ ){0,3}PRIVATE KEY-----(?:\s|\\n){0,4}[A-Za-z0-9+/=]{40,}", ()),
]
TOKENS = [(kind, re.compile(pattern), hosts) for kind, pattern, hosts in _TOKENS]

_LABELLED = re.compile(
    r"(?:api[_-]?key|secret|access[_-]?key|(?:auth|access|refresh|bearer)[_-]?token|passw(?:or)?d|private[_-]?key)"
    r"[A-Za-z0-9_]{0,20}[\"']?\s{0,3}(?::|=>?)\s{0,3}[\"']?([A-Za-z0-9+/_=-]{24,200})(?![A-Za-z0-9+/_=(.\[-])", re.I)
_URL_PASSWORD = re.compile(
    r"\b[a-z][a-z0-9+.-]{1,30}://([^\s:/@\"'`<>]{0,100}):([^\s/@\"'`<>]{6,200})@([^\s/:\"'`<>?]{1,200})", re.I)

_PLACEHOLDER = re.compile(
    r"example|sample|dummy|fake|placeholder|change_?me|your|redacted|xxxx|0000|\*\*\*|\.\.\.|test|123456|abcdef"
    r"|password|\$|\{|<|%", re.I)


def _is_placeholder(value: str) -> bool:
    return bool(_PLACEHOLDER.search(value)) or len(set(value)) < 6


def _looks_random(value: str) -> bool:
    """Letters of both cases and digits scattered through it: a key, not an identifier."""
    if len(re.findall(r"\d+", value)) < 3 or not re.search("[a-z]", value) or not re.search("[A-Z]", value):
        return False
    shares = [value.count(c) / len(value) for c in set(value)]
    return -sum(p * math.log2(p) for p in shares) >= 3.8


def is_local_host(host: str) -> bool:
    """A single-label name is a compose service or a LAN alias, not a hosted machine."""
    h = host.strip("[]").lower()
    return (h in ("", "0.0.0.0", "::1", "::") or h.startswith("127.") or ("." not in h and ":" not in h)
            or h.endswith((".localhost", ".local", ".test")) or h == "host.docker.internal")


def _issued_by(hosts: tuple, issuer: tuple) -> bool:
    return bool(hosts) and all(any(h == i or h.endswith("." + i) for i in issuer) for h in hosts)


def _luhn(digits: str) -> bool:
    total = 0
    for n, d in enumerate(reversed(digits)):
        v = int(d) * (2 if n % 2 else 1)
        total += v - 9 if v > 9 else v
    return total % 10 == 0


# Published test numbers, which belong in code.
_TEST_CARDS = ("4242", "4000", "4111111111111111", "4012888888881881", "5555555555554444", "5105105105105100",
               "2223003122003222", "5200828282828210", "378282246310005", "371449635398431", "6011111111111117",
               "6011000990139424", "4532015112830366", "5425233430109903")
_CARD = re.compile(r"(?<![\w.-])(?:[2-6]\d{3}([ -])\d{4}\1\d{4}\1\d{4}|[2-6]\d{15}|3[47]\d{13})(?![\w-])")
_CARD_WORD = re.compile(r"\b(?:credit|debit|card|visa|mastercard|amex|tarjeta)", re.I)
_IBAN = re.compile(r"\b([A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?)\b")
_IBAN_LENGTH = {"ES": 24, "DE": 22, "FR": 27, "IT": 27, "GB": 22, "PT": 25, "NL": 18, "BE": 16, "IE": 22,
                "AT": 20, "CH": 21, "PL": 28, "SE": 24, "DK": 18, "FI": 18, "NO": 15, "LU": 20}
_EXAMPLE_IBANS = ("GB82WEST12345698765432", "DE89370400440532013000", "ES9121000418450200051332",
                  "FR1420041010050500013M02606", "GB29NWBK60161331926819", "NL91ABNA0417164300")
_SSN = re.compile(r"(?:\bssn\b|social security)[^\n]{0,30}?(?<!\d)(?!000|666|9)(\d{3})-(?!00)\d{2}-(?!0000)\d{4}(?!\d)", re.I)
_DNI = re.compile(r"\b(?:dni|nif)\b[^\n]{0,20}?(?<!\d)(\d{8})-?([A-Z])\b", re.I)


def _personal(text: str) -> list[str]:
    kinds = []
    for m in _CARD.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if digits.startswith(_TEST_CARDS) or not _luhn(digits) or len(set(digits)) < 5:
            continue
        # Bare digits are as likely to be an id; they need a word saying what they are.
        if m.group(1) or _CARD_WORD.search(text[max(0, m.start() - 60):m.start()]):
            kinds.append("payment card number")
            break
    for m in _IBAN.finditer(text):
        iban = m.group(1).replace(" ", "")
        if _IBAN_LENGTH.get(iban[:2]) != len(iban) or iban in _EXAMPLE_IBANS:
            continue
        if int("".join(str(int(c, 36)) for c in iban[4:] + iban[:4])) % 97 == 1:
            kinds.append("bank account number (IBAN)")
            break
    for m in _SSN.finditer(text):
        if m.group(1) not in ("123", "078", "111"):  # the ones used in documentation
            kinds.append("US social security number")
            break
    for m in _DNI.finditer(text):
        if m.group(1) != "12345678" and "TRWAGMYFPDXBNJZSQVHLCKE"[int(m.group(1)) % 23] == m.group(2).upper():
            kinds.append("Spanish national ID (DNI)")
            break
    return kinds


def scan(text: str, known: str = "", url_passwords: bool = True, hosts: tuple = ()) -> list[str]:
    """Kinds of secret or personal data in `text`.

    known: text already on disk; a value present there is not news.
    hosts: where the text is going; an issuer's own key going to that issuer is ignored.
    """
    text = text[:MAX_TEXT]
    kinds: list[str] = []
    for kind, pattern, issuer in TOKENS:
        if _issued_by(hosts, issuer):
            continue
        if any(not _is_placeholder(m.group(0)) and m.group(0) not in known for m in pattern.finditer(text)):
            kinds.append(kind)
    if not kinds:
        for m in _LABELLED.finditer(text):
            value = m.group(1)
            if _looks_random(value) and not _is_placeholder(value) and value not in known \
                    and not any(p.match(value) for _, p, _ in TOKENS):  # judged above
                kinds.append("credential")
                break
    if url_passwords:
        for m in _URL_PASSWORD.finditer(text):
            user, password, host = m.groups()
            if not is_local_host(host) and not _is_placeholder(password + " " + host) and m.group(0) not in known \
                    and password.lower() not in (user.lower(), "secret", "passwd", "postgres"):
                kinds.append("URL containing a password")
                break
    already = _personal(known) if known else []
    return kinds + [k for k in _personal(text) if k not in already]


def redact(text: str) -> str:
    """For anything the guard displays: no credential survives into a prompt."""
    for _, pattern, _ in TOKENS:
        text = pattern.sub("[redacted]", text)
    for pattern in (_LABELLED, _CARD, _IBAN, _SSN, _DNI):
        text = pattern.sub("[redacted]", text)
    # To the last @ of the word: a password may hold a raw @ or / of its own.
    text = re.sub(r"://([^\s\"'`]+)", lambda m: "://[redacted]@" + m.group(1).rsplit("@", 1)[1] if "@" in m.group(1) else m.group(0), text)
    return _SECRET_OPTION.sub(r"\1[redacted]", text)


# The options through which command-line tools take a password. Case matters: -P is a port.
_SECRET_OPTION = re.compile(
    r"((?:^|\s)(?:--?(?:password|passwd|pass|token|api-key|apikey|secret|user|auth)(?:=|\s+)|-[au]\s+|-p(?=\S))"
    r"|\b(?:password|passwd|token|api[_-]?key|secret)=)"
    r"(?:\"[^\"]*\"|'[^']*'|\S+)")


_SENSITIVE_FILE = re.compile(
    r"^(?:\.env(?:\.(?!example|sample|template|dist|defaults|test)[\w.-]+)?|id_(?:rsa|dsa|ecdsa|ed25519)|.*\.key|.*key.*\.pem"
    r"|.*\.(?:p12|pfx|jks|keystore)|\.netrc|\.pgpass|\.npmrc|\.pypirc|credentials(?:\.json)?|service[-_]account.*\.json)$", re.I)


# Kept apart from the list above because committing a secrets.yml is often right (encrypted, or
# full of references), while a directory of credentials is only ever sent whole by mistake.
_SENSITIVE_PLACE = re.compile(
    r"(?:^|/)(?:\.(?:aws|ssh|gnupg|kube)(?=(?:/[.*]*)?$)|\.kube/config$|\.aws/config$|secrets?\.ya?ml$)", re.I)


def sensitive_to_send(path: str) -> str:
    """The name to show for a file or directory that normally holds credentials, or ''."""
    path = path.replace("\\", "/")
    m = _SENSITIVE_PLACE.search(path)
    return m.group(0).lstrip("/") if m else path.rstrip("/").rsplit("/", 1)[-1] if is_sensitive_file(path) else ""


def is_sensitive_file(path: str) -> bool:
    return bool(_SENSITIVE_FILE.match(path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]))
