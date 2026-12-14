#!/usr/bin/env python3
"""Print a RouterOS `/export` with every secret replaced, safe to show on screen.

RouterOS wraps long lines with a trailing backslash, sometimes right after
`key=`, so continuation lines are joined before masking.
"""
import re
import sys

MASK = "<ukryte>"
SENSITIVE_KEYS = (
    "nv2-preshared-key", "wpa-pre-shared-key", "wpa2-pre-shared-key", "pre-shared-key", "passphrase",
    "password", "secret", "private-key", "preshared-key", "auth-key", "community", "key", "psk",
    "radius-mac-format-password", "authentication-password", "encryption-password",
)
# No word-boundary guard on purpose: over-masking (e.g. `monkey=`) is harmless,
# while a guard lets a secret through when a wrap glued the key to the previous word.
SENSITIVE_PATTERN = re.compile(
    r'((?:%s)=)("(?:[^"\\]|\\.)*"|\S+)' % "|".join(re.escape(key) for key in SENSITIVE_KEYS))


def mask_export(text):
    return SENSITIVE_PATTERN.sub(lambda match: match.group(1) + MASK, join_wrapped_lines(text))


def join_wrapped_lines(text):
    return re.sub(r"\\\r?\n\s*", "", text)


if __name__ == "__main__":
    for path in sys.argv[1:]:
        with open(path) as export:
            print(mask_export(export.read()))
