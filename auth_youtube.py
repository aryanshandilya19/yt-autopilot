import json
from pathlib import Path
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def main():
    secrets_file = Path("client_secrets.json")
    if not secrets_file.exists():
        raise FileNotFoundError(
            "client_secrets.json not found in this folder. Download your Desktop app OAuth JSON "
            "from Google Cloud Console and rename it to client_secrets.json."
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(secrets_file), SCOPES)
    creds = flow.run_local_server(
        port=0,
        access_type="offline",
        prompt="consent",
    )

    if not creds.refresh_token:
        raise RuntimeError(
            "Google did not return a refresh token. Go to myaccount.google.com/permissions, "
            "remove this app's prior access, and re-run python auth_youtube.py."
        )

    print("\n=== COPY THESE 3 VALUES INTO .env AND GITHUB SECRETS ===")
    print(f"YOUTUBE_CLIENT_ID={creds.client_id}")
    print(f"YOUTUBE_CLIENT_SECRET={creds.client_secret}")
    print(f"YOUTUBE_REFRESH_TOKEN={creds.refresh_token}")
    print("========================================================\n")

    Path("token.json").write_text(
        json.dumps(
            {
                "client_id": creds.client_id,
                "client_secret": creds.client_secret,
                "refresh_token": creds.refresh_token,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print("Saved locally to token.json (already gitignored).")


if __name__ == "__main__":
    main()
