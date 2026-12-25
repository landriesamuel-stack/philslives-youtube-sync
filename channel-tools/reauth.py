"""One-time OAuth re-consent with full YouTube manage scope.

The sync pipeline token only has youtube.upload. Branding apply needs
https://www.googleapis.com/auth/youtube (videos.update, thumbnails.set,
playlists, channels.update). Break-glass only, and never on Samuel's PC: Muse runs this off-PC with a
browser sign-in as scripturediscipleshipministry@gmail.com, then puts the
result straight into the GitHub Actions secret YOUTUBE_TOKEN_JSON (broader
scope still covers uploads) and deletes the temporary files.

For browser / Google Cloud Shell usage with zero local PC dependency, pass
--headless (optionally with --redirect-uri). As an alternative fallback, you
can also generate a token via Google OAuth 2.0 Playground
(https://developers.google.com/oauthplayground) if desired.

Never commit the output token (see .gitignore) and never leave it on a PC.
This script never prints it.
"""
import argparse
import json
import sys
from urllib.parse import parse_qs, urlparse

SCOPES = ["https://www.googleapis.com/auth/youtube"]


def _extract_code(raw_input):
    """Extract an OAuth authorization code from a redirected URL or bare code."""
    raw = raw_input.strip()
    if "code=" in raw or raw.startswith(("http://", "https://", "?")):
        parsed = urlparse(raw)
        codes = parse_qs(parsed.query).get("code")
        if codes and codes[0].strip():
            return codes[0].strip()
        sys.exit("No 'code' parameter found in the pasted URL.")
    if not raw:
        sys.exit("Authorization code cannot be empty.")
    return raw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--client-secrets", required=True,
                    help="OAuth client_secret.json for the existing Google Cloud project")
    ap.add_argument("--out", default="youtube_token_full.json")
    ap.add_argument("--headless", action="store_true",
                    help="Manual browser / Cloud Shell flow without starting a local server")
    ap.add_argument("--redirect-uri", default="http://localhost",
                    help="Redirect URI to use with --headless (default: http://localhost)")
    args = ap.parse_args()

    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(args.client_secrets, SCOPES)
    if args.headless:
        flow.redirect_uri = args.redirect_uri
        auth_url, _ = flow.authorization_url(
            access_type="offline",
            prompt="consent",
            include_granted_scopes="true",
        )
        print("Open the following URL in a browser, sign in as "
              "scripturediscipleshipministry@gmail.com,")
        print("and approve YouTube manage access:\n")
        print(auth_url)
        print(f"\nAfter approving, your browser will redirect to {args.redirect_uri} "
              "(it is okay if that page does not load).")
        raw = input("Paste the full redirected URL (or authorization code) here: ")
        code = _extract_code(raw)
        flow.fetch_token(code=code)
        creds = flow.credentials
    else:
        print("A browser will open. Sign in as scripturediscipleshipministry@gmail.com")
        print("and approve YouTube manage access.")
        creds = flow.run_local_server(port=0, prompt="consent")
    data = json.loads(creds.to_json())
    if "youtube" not in " ".join(data.get("scopes") or SCOPES):
        sys.exit("Granted scopes do not include full youtube scope; not saving.")
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f)
    print(f"Saved full-scope token to {args.out} (do not commit it).")
    print("Next: put this file into the YOUTUBE_TOKEN_JSON Actions secret, "
          "then delete the local copy.")


if __name__ == "__main__":
    main()
