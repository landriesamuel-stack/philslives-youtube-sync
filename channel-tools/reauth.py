"""One-time OAuth re-consent with full YouTube manage scope.

The sync pipeline token only has youtube.upload. Branding apply needs
https://www.googleapis.com/auth/youtube (videos.update, thumbnails.set,
playlists, channels.update). Run this ONCE on a machine with a browser,
signed in as scripturediscipleshipministry@gmail.com:

    pip install -r requirements.txt
    python3 reauth.py --client-secrets PATH_TO_client_secret.json \
        --out youtube_token_full.json

Then either:
  - run apply locally:  python3 apply.py --apply \
        --i-understand-this-writes-to-youtube --token-file youtube_token_full.json
  - and/or replace the GitHub Actions secret YOUTUBE_TOKEN_JSON with the
    contents of youtube_token_full.json (broader scope still covers uploads).

Never commit the output token (see .gitignore). This script never prints it.
"""
import argparse
import json
import sys

SCOPES = ["https://www.googleapis.com/auth/youtube"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--client-secrets", required=True,
                    help="OAuth client_secret.json for the existing Google Cloud project")
    ap.add_argument("--out", default="youtube_token_full.json")
    args = ap.parse_args()

    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(args.client_secrets, SCOPES)
    print("A browser will open. Sign in as scripturediscipleshipministry@gmail.com")
    print("and approve YouTube manage access.")
    creds = flow.run_local_server(port=0, prompt="consent")
    data = json.loads(creds.to_json())
    if "youtube" not in " ".join(data.get("scopes") or SCOPES):
        sys.exit("Granted scopes do not include full youtube scope; not saving.")
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f)
    print(f"Saved full-scope token to {args.out} (do not commit it).")
    print("Next: python3 apply.py --apply --i-understand-this-writes-to-youtube "
          f"--token-file {args.out}")


if __name__ == "__main__":
    main()
