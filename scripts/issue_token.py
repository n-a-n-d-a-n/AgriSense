"""Generate a random account token and its verifier in a private operator terminal."""
import hashlib
import secrets
import sys


if __name__ == "__main__":
    if not sys.stdout.isatty():
        raise SystemExit("Use a private interactive terminal. Never log account tokens.")
    token = secrets.token_urlsafe(32)
    print("Private access token (deliver once to the account holder)")
    print(token)
    print("SHA-256 digest (put only this value in the account file)")
    print(hashlib.sha256(token.encode()).hexdigest())
