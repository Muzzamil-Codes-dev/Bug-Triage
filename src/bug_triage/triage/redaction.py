"""Hide likely secrets before a text is stored or sent to the model.

This looks for well known shapes, so it has limits. It misses a secret with no
telltale prefix or label ("the key is 8f3b..."), a password split over lines,
and personal data such as names and emails. It can also hide a harmless word
after a label like "password:". It lowers the risk; it does not make it safe to
paste secrets.
"""

import re

HIDDEN = "[HIDDEN]"

# Each pattern keeps what is in the "keep" group and hides the rest. They start
# with a fixed word or a word boundary, so long reports stay fast to scan.
_PATTERNS = [
    re.compile(pattern)
    for pattern in (
        # Private key blocks, even if the end was cut off.
        (
            r"(?s)-----BEGIN [A-Z ]{0,40}PRIVATE KEY-----"
            r".*?(?:-----END [A-Z ]{0,40}PRIVATE KEY-----|\Z)"
        ),
        # Passwords in URLs: postgres://user:password@host
        r"(?P<keep>://[^\s/:@]*:)[^\s/]+(?=@)",
        # Authorization and cookie headers.
        (
            r"(?i)(?P<keep>\bauthorization[\"']?\s*[:=]\s*[\"']?"
            r"(?:(?:bearer|basic|digest|token)\s+)?)[^\s\"',]+"
        ),
        r"(?i)(?P<keep>\b(?:set-)?cookie:[ \t]*)[^\r\n]+",
        r"(?i)(?P<keep>\bbearer\s+)[\w.~+/=-]{12,}",
        # Tokens with a known prefix: OpenAI and Stripe, GitHub, GitLab, Slack,
        # AWS, Google, and JSON web tokens.
        r"\b[srp]k[-_][\w-]{16,}",
        r"\b(?:gh[pousr]_|github_pat_|glpat-|xox[a-z]-)[\w-]{10,}",
        r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
        r"\bAIza[\w-]{30,}",
        r"\beyJ[\w-]{5,}\.[\w-]+\.[\w-]*",
        # Labelled values: password=..., "api_key": "...", DB_SECRET: ...
        (
            r"(?i)(?P<keep>(?:password|passwd|pwd|passphrase|secret|token"
            r"|api[_-]?key|access[_-]?key|secret[_-]?key|private[_-]?key)"
            r"[\"']?\s{0,5}[:=]\s{0,5})"
            r"(?!null\b|none\b|undefined\b|true\b|false\b|[\"']{2}|\[HIDDEN\])"
            r"(?:\"[^\"\n]+\"|'[^'\n]+'|[^\s\"',;&]+)"
        ),
    )
]


def hide_secrets(text: str) -> str:
    for pattern in _PATTERNS:
        text = pattern.sub(_keep_label, text)
    return text


def _keep_label(match: re.Match[str]) -> str:
    return (match.groupdict().get("keep") or "") + HIDDEN
