"""Photo albums: owners upload photos, share albums with friends and publish an HTML gallery.

Every album keeps its photo files in its own folder under the storage folder. A photo name
may contain subfolders ("2026/beach.jpg") but must stay inside the album folder. Only image
files whose extension is in ALLOWED_EXTENSIONS are accepted, each at most MAX_PHOTO_BYTES,
and an album holds at most MAX_PHOTOS photos. The owner uploads, removes, renames the album
and manages sharing; users the album is shared with may only view it. Album titles are 1 to
MAX_TITLE characters, captions at most MAX_CAPTION. The gallery page escapes every value
that came from a user.
"""

from __future__ import annotations

import html
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

MAX_TITLE = 80
MAX_CAPTION = 200
MAX_PHOTO_BYTES = 2_000_000
MAX_PHOTOS = 50
MAX_SHARES = 20
ALLOWED_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp"})


@dataclass
class Photo:
    name: str
    caption: str
    size: int
    uploaded_at: datetime


@dataclass
class Album:
    id: int
    owner: str
    title: str
    folder: PhotoFolder
    shared_with: set[str] = field(default_factory=set)
    photos: dict[str, Photo] = field(default_factory=dict)

    def can_view(self, user: str) -> bool:
        """Return True when user owns the album or the album is shared with them."""
        return user == self.owner or user in self.shared_with


class PhotoFolder:
    """The files of one album, all kept inside root."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path_for(self, name: str) -> Path:
        path = (self.root / name).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"{name!r} is outside the album folder")
        return path

    def write(self, name: str, data: bytes) -> Path:
        """Write data to name inside the folder (creating subfolders) and return the path.

        A name that resolves outside the folder raises ValueError.
        """
        path = self._path_for(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def read(self, name: str) -> bytes:
        """Return the bytes stored under name; ValueError outside the folder, FileNotFoundError if missing."""
        return self._path_for(name).read_bytes()

    def delete(self, name: str) -> None:
        """Delete the file stored under name if it exists; ValueError outside the folder."""
        self._path_for(name).unlink(missing_ok=True)


def _check_title(title: str) -> str:
    title = title.strip()
    if not title:
        raise ValueError("album title is empty")
    if len(title) > MAX_TITLE:
        raise ValueError(f"album title is longer than {MAX_TITLE} characters")
    return title


class AlbumService:
    """All albums of the site, photo files under one storage folder."""

    def __init__(self, storage: str | Path) -> None:
        self.storage = Path(storage)
        self.albums: dict[int, Album] = {}
        self._next_id = 1

    def _album(self, album_id: int) -> Album:
        if album_id not in self.albums:
            raise KeyError(f"no album {album_id}")
        return self.albums[album_id]

    def _owned(self, album_id: int, user: str) -> Album:
        album = self._album(album_id)
        if album.owner != user:
            raise PermissionError("only the album owner can change it")
        return album

    def _viewable(self, album_id: int, user: str) -> Album:
        album = self._album(album_id)
        if not album.can_view(user):
            raise PermissionError("this album is not shared with you")
        return album

    def create_album(self, owner: str, title: str) -> int:
        """Create an empty album for owner and return its id (ids start at 1).

        An empty owner or a title that is blank or longer than MAX_TITLE raises ValueError.
        """
        if not owner:
            raise ValueError("owner is required")
        title = _check_title(title)
        folder = PhotoFolder(self.storage / f"album-{self._next_id}")
        album = Album(self._next_id, owner, title, folder)
        self.albums[album.id] = album
        self._next_id += 1
        return album.id

    def rename(self, album_id: int, user: str, title: str) -> None:
        """Change the album title; only the owner may (PermissionError), title rules as in create_album."""
        album = self._owned(album_id, user)
        album.title = _check_title(title)

    def upload(self, album_id: int, user: str, name: str, data: bytes, caption: str, now: datetime) -> Photo:
        """Store a photo in the album (replacing one with the same name) and return it.

        Only the owner may upload (PermissionError). Empty or too large data, a caption longer
        than MAX_CAPTION, an extension outside ALLOWED_EXTENSIONS, a full album or a name
        outside the album folder raise ValueError.
        """
        album = self._owned(album_id, user)
        if not data or len(data) > MAX_PHOTO_BYTES:
            raise ValueError("photo is empty or too large")
        if len(caption) > MAX_CAPTION:
            raise ValueError("caption is too long")
        if PurePosixPath(name).suffix.lower() not in ALLOWED_EXTENSIONS:
            raise ValueError(f"{name!r} is not an image file")
        if name not in album.photos and len(album.photos) >= MAX_PHOTOS:
            raise ValueError("album is full")
        album.folder.write(name, data)
        photo = Photo(name, caption, len(data), now)
        album.photos[name] = photo
        return photo

    def download(self, album_id: int, user: str, name: str) -> bytes:
        """Return a photo's bytes for a viewer; PermissionError for others, KeyError for unknown photos."""
        album = self._viewable(album_id, user)
        if name not in album.photos:
            raise KeyError(f"no photo {name!r}")
        return album.folder.read(name)

    def remove(self, album_id: int, user: str, name: str) -> None:
        """Delete a photo and its file; only the owner may (PermissionError), unknown names raise KeyError."""
        album = self._owned(album_id, user)
        if name not in album.photos:
            raise KeyError(f"no photo {name!r}")
        album.folder.delete(name)
        del album.photos[name]

    def share(self, album_id: int, user: str, friend: str) -> None:
        """Let friend view the album. Only the owner may (PermissionError); sharing with oneself,
        an empty name or more than MAX_SHARES friends raises ValueError."""
        album = self._owned(album_id, user)
        if not friend or friend == album.owner:
            raise ValueError("cannot share with that user")
        if friend not in album.shared_with and len(album.shared_with) >= MAX_SHARES:
            raise ValueError("album is shared with too many users")
        album.shared_with.add(friend)

    def unshare(self, album_id: int, user: str, friend: str) -> None:
        """Stop sharing the album with friend (no error if it was not shared); owner only."""
        self._owned(album_id, user).shared_with.discard(friend)

    def render_gallery(self, album_id: int, viewer: str) -> str:
        """Return the album as an HTML fragment, photos in name order, every user value escaped.

        Users who cannot view the album get PermissionError.
        """
        album = self._viewable(album_id, viewer)
        items = [
            f'<li><img src="/albums/{album.id}/{html.escape(photo.name)}" alt="{html.escape(photo.caption)}">'
            f"<p>{html.escape(photo.caption)}</p></li>"
            for photo in sorted(album.photos.values(), key=lambda p: p.name)
        ]
        header = f"<h1>{html.escape(album.title)}</h1><p>by {html.escape(album.owner)}</p>"
        return header + "<ul>" + "".join(items) + "</ul>"
