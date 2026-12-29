import os
import random
import time
from pathlib import Path
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

RETRIABLE_STATUS_CODES = {500, 502, 503, 504}


def _get_youtube_service():
    client_id = os.environ["YOUTUBE_CLIENT_ID"].strip()
    client_secret = os.environ["YOUTUBE_CLIENT_SECRET"].strip()
    refresh_token = os.environ["YOUTUBE_REFRESH_TOKEN"].strip()

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    return build("youtube", "v3", credentials=creds)


def _clean_text(s: str, max_len: int) -> str:
    return s.replace("<", "").replace(">", "").strip()[:max_len]


def upload_video(
    video_path: Path,
    title: str,
    description: str,
    tags: list[str],
    category_id: str = "27",
    privacy_status: str = "unlisted",
    contains_synthetic_media: bool = True,
    video_format: str = "short",
    thumb_path: Path | None = None,
) -> str:
    youtube = _get_youtube_service()

    safe_tags, total_len = [], 0
    for tag in tags or []:
        t = _clean_text(str(tag), 60)
        if len(t) < 2:
            continue
        extra = len(t) + (2 if " " in t else 0) + 1
        if total_len + extra > 420:
            break
        safe_tags.append(t)
        total_len += extra

    body = {
        "snippet": {
            "title": _clean_text(title, 100),
            "description": _clean_text(description, 4900),
            "tags": safe_tags,
            "categoryId": str(category_id),
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": bool(contains_synthetic_media),
        },
        "paidProductPlacementDetails": {
            "hasPaidProductPlacement": False,
        },
    }

    media = MediaFileUpload(
        str(video_path),
        chunksize=5 * 1024 * 1024,
        resumable=True,
        mimetype="video/mp4",
    )
    req = youtube.videos().insert(
        part="snippet,status,paidProductPlacementDetails",
        body=body,
        media_body=media,
    )

    response, retries = None, 0
    while response is None:
        try:
            _, response = req.next_chunk()
        except HttpError as err:
            if err.resp.status in RETRIABLE_STATUS_CODES and retries < 5:
                retries += 1
                wait = (2 ** retries) + random.random()
                print(f"[YOUTUBE] Transient HTTP {err.resp.status}; retrying in {wait:.1f}s...")
                time.sleep(wait)
            else:
                raise

    video_id = response["id"]
    url = (
        f"https://www.youtube.com/watch?v={video_id}"
        if video_format == "longform"
        else f"https://youtube.com/shorts/{video_id}"
    )
    print(f"[YOUTUBE] Uploaded: {url}")

    if thumb_path and thumb_path.exists():
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumb_path), mimetype="image/jpeg"),
            ).execute()
            print(f"[YOUTUBE] Custom thumbnail attached to {video_id}")
        except HttpError as e:
            print(f"[YOUTUBE] Thumbnail skipped (verify phone number in YouTube Studio if 403): {e}")

    return video_id
