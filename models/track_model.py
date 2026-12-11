import math
import os
from kivy.event import EventDispatcher
from kivy.properties import StringProperty, NumericProperty, BooleanProperty
from models.database import get_all_tracks, add_track, is_favorite, init_db

def _safe_int(value, default: int = 0) -> int:
    if value is None or value == "":
        return default
    try:
        parsed = float(value)
        return int(parsed) if math.isfinite(parsed) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_str(value, default: str = "") -> str:
    if value is None:
        return default
    return str(value)


class TrackModel(EventDispatcher):
    video_id = StringProperty("")
    title = StringProperty("Unknown Title")
    artist = StringProperty("Unknown Artist")
    url = StringProperty("")
    album_art = StringProperty("album_art.png")
    local_path = StringProperty("")
    duration = NumericProperty(180) # seconds
    current_time = NumericProperty(0)
    formatted_current_time = StringProperty("00:00")
    formatted_duration = StringProperty("03:00")
    lyrics = StringProperty("")
    synced_lyrics = StringProperty("")
    is_favorite = BooleanProperty(False)
    is_downloaded = BooleanProperty(False)
    is_loading = BooleanProperty(False)
    download_progress = StringProperty("")
    source = StringProperty("youtube")
    source_id = StringProperty("")
    bitrate = NumericProperty(128)
    isrc = StringProperty("")
    media_type = StringProperty("song")  # 'song' or 'podcast'
    album = StringProperty("")
    album_artist = StringProperty("")
    genre = StringProperty("")
    description = StringProperty("")
    view_count = NumericProperty(0)
    like_count = NumericProperty(0)
    channel = StringProperty("")
    channel_id = StringProperty("")
    release_date = StringProperty("")
    chapters = StringProperty("")
    track_number = NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._update_formatted_duration(self.duration)
        self._update_formatted_current_time(self.current_time)

    def on_current_time(self, instance, value):
        self._update_formatted_current_time(value)

    def on_duration(self, instance, value):
        self._update_formatted_duration(value)

    def _update_formatted_current_time(self, seconds):
        sec = max(0, int(seconds or 0))
        m, s = divmod(sec, 60)
        self.formatted_current_time = f"{m:02d}:{s:02d}"

    def _update_formatted_duration(self, seconds):
        sec = max(0, int(seconds or 0))
        m, s = divmod(sec, 60)
        self.formatted_duration = f"{m:02d}:{s:02d}"

    @classmethod
    def from_dict(cls, data: dict):
        """Build TrackModel instance from database or dictionary, auto-resolving cached files."""
        vid = data.get("video_id") or data.get("id") or ""

        # Resolve platform cache directory so Android user_data_dir cache hits accurately
        try:
            from utils.media_utils import get_cache_dir
            cache_dir = get_cache_dir()
        except Exception:
            cache_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "cache")
        cached_mp3 = os.path.join(cache_dir, f"{vid}.mp3") if vid else ""
        cached_art = os.path.join(cache_dir, f"{vid}.jpg") if vid else ""

        local_path = data.get("local_path", "")
        if not local_path or not os.path.exists(local_path):
            if cached_mp3 and os.path.exists(cached_mp3):
                local_path = cached_mp3

        raw_art = str(data.get("artwork") or data.get("album_art") or "").strip()
        if cached_art and os.path.exists(cached_art) and os.path.getsize(cached_art) > 0:
            # Prefer verified cached artwork file over placeholder or remote URL
            if not raw_art or raw_art == "album_art.png" or raw_art.startswith(("http://", "https://")) or not os.path.exists(raw_art):
                art = cached_art
            else:
                art = raw_art
        elif raw_art.startswith(("http://", "https://")):
            # Preserve remote JioSaavn / Spotify / YouTube artwork URLs for async download & display
            art = raw_art
        elif raw_art and os.path.exists(raw_art):
            art = raw_art
        else:
            art = "album_art.png"

        raw_fav = data.get("is_favorite")
        if raw_fav is not None:
            is_fav_val = bool(raw_fav)
        else:
            is_fav_val = is_favorite(vid) if vid else False

        raw_mtype = data.get("media_type")
        if not raw_mtype:
            from utils.media_utils import is_podcast_item
            mtype = "podcast" if is_podcast_item(data) else "song"
        else:
            mtype = str(raw_mtype).lower()

        return cls(
            video_id=_safe_str(vid),
            title=_safe_str(data.get("title"), "Unknown Title") or "Unknown Title",
            artist=_safe_str(data.get("artist"), "Unknown Artist") or "Unknown Artist",
            url=_safe_str(data.get("url")) or (f"https://www.youtube.com/watch?v={vid}" if vid else ""),
            album_art=art,
            local_path=_safe_str(local_path),
            duration=max(0, _safe_int(data.get("duration"), 180)),
            lyrics=_safe_str(data.get("lyrics") or data.get("plainLyrics")),
            synced_lyrics=_safe_str(data.get("synced_lyrics") or data.get("syncedLyrics")),
            is_favorite=is_fav_val,
            is_downloaded=bool(local_path and os.path.exists(local_path)),
            source=_safe_str(data.get("source"), "youtube") or "youtube",
            source_id=_safe_str(data.get("source_id")) or _safe_str(vid),
            bitrate=max(0, _safe_int(data.get("bitrate"), 128)),
            isrc=_safe_str(data.get("isrc")),
            media_type=mtype,
            album=_safe_str(data.get("album")),
            album_artist=_safe_str(data.get("album_artist")),
            genre=_safe_str(data.get("genre")),
            description=_safe_str(data.get("description")),
            view_count=max(0, _safe_int(data.get("view_count"), 0)),
            like_count=max(0, _safe_int(data.get("like_count"), 0)),
            channel=_safe_str(data.get("channel") or data.get("uploader")),
            channel_id=_safe_str(data.get("channel_id") or data.get("uploader_id")),
            release_date=_safe_str(data.get("release_date") or data.get("release_year")),
            chapters=_safe_str(data.get("chapters")),
            track_number=max(0, _safe_int(data.get("track_number"), 0)),
        )

    def to_dict(self):
        """Serializes TrackModel into a dictionary for JSON caching and state storage."""
        return {
            "video_id": self.video_id,
            "title": self.title,
            "artist": self.artist,
            "url": self.url,
            "artwork": self.album_art,
            "album_art": self.album_art,
            "local_path": self.local_path,
            "duration": int(self.duration),
            "lyrics": self.lyrics,
            "synced_lyrics": self.synced_lyrics,
            "is_favorite": self.is_favorite,
            "is_downloaded": self.is_downloaded,
            "source": self.source,
            "source_id": self.source_id,
            "bitrate": int(self.bitrate),
            "isrc": self.isrc,
            "media_type": self.media_type,
            "album": self.album,
            "album_artist": self.album_artist,
            "genre": self.genre,
            "description": self.description,
            "view_count": int(self.view_count),
            "like_count": int(self.like_count),
            "channel": self.channel,
            "channel_id": self.channel_id,
            "release_date": self.release_date,
            "chapters": self.chapters,
            "track_number": int(self.track_number),
        }

DEFAULT_TRACKS_SEED = [
    {
        "video_id": "zxbDTgRivGI",
        "title": "Angreji Beat",
        "artist": "Yo Yo Honey Singh, Gippy Grewal",
        "url": "https://www.youtube.com/watch?v=zxbDTgRivGI",
        "duration": 210,
        "artwork": "album_art.png"
    },
    {
        "video_id": "AEt0xGoLxNk",
        "title": "Dope Shope",
        "artist": "Yo Yo Honey Singh, Deep Money",
        "url": "https://www.youtube.com/watch?v=AEt0xGoLxNk",
        "duration": 189,
        "artwork": "album_art2.png"
    },
    {
        "video_id": "0tnbKiLiPt0",
        "title": "Brown Rang",
        "artist": "Yo Yo Honey Singh",
        "url": "https://www.youtube.com/watch?v=0tnbKiLiPt0",
        "duration": 179,
        "artwork": "album_art.png"
    },
]

class PlaylistModel(EventDispatcher):
    def __init__(self, auto_load: bool = True, **kwargs):
        super().__init__(**kwargs)
        self.tracks = []
        if auto_load:
            self.load_from_db()

    def load_from_db(self):
        """Load songs from SQLite database, strictly filtering out podcasts."""
        init_db()
        db_tracks = get_all_tracks(media_type="song")
        existing_vids = {t["video_id"] for t in db_tracks} if db_tracks else set()
        seeded_any = False
        for item in DEFAULT_TRACKS_SEED:
            if item["video_id"] not in existing_vids:
                add_track(
                    video_id=item["video_id"],
                    title=item["title"],
                    artist=item["artist"],
                    url=item["url"],
                    duration=item["duration"],
                    artwork=item["artwork"],
                    media_type="song"
                )
                seeded_any = True

        if seeded_any or not db_tracks:
            db_tracks = get_all_tracks(media_type="song")

        self.tracks = [TrackModel.from_dict(t) for t in db_tracks if t.get("media_type") != "podcast"]

    def add_track(self, track: TrackModel):
        """Append track if not already in playlist."""
        if track not in self.tracks:
            self.tracks.append(track)
            add_track(
                video_id=track.video_id,
                title=track.title,
                artist=track.artist,
                url=track.url,
                duration=track.duration,
                artwork=track.album_art,
                local_path=track.local_path
            )

    def cache_track(self, track: TrackModel) -> None:
        """Cache a track in memory when its DB row is already persisted.

        Playlist screens populate rows through a JOIN on ``tracks``, so the
        record exists on disk already and a second synchronous write-through
        would only add UI-thread latency (OI-032).
        """
        if all(t.video_id != track.video_id for t in self.tracks):
            self.tracks.append(track)

    def find_track(self, video_id: str):
        """Find a track in playlist by video_id."""
        for t in self.tracks:
            if t.video_id == video_id:
                return t
        return None

    def get_track_by_video_id(self, video_id: str):
        """Alias for find_track."""
        return self.find_track(video_id)
