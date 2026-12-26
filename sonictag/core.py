"""Núcleo do SonicTag Studio: leitura/escrita de tags, máscaras e utilitários.

Sem dependência de interface gráfica — tudo aqui é testável isoladamente.

Camada canônica de campos (v1.1): cada campo do editor tem um nome interno
único e um mapeamento para cada formato de arquivo, seguindo as convenções
de fato do MusicBrainz Picard e do Rufin (que usa a biblioteca lofty):

- MP3/WAV: ID3v2 (frames oficiais; TXXX para campos customizados e IDs do
  MusicBrainz, UFID para o MusicBrainz Track ID, POPM + TXXX:FMPS_RATING
  para a avaliação em estrelas, SYLT para letra sincronizada);
- FLAC/Ogg/Opus: Vorbis Comments (chaves maiúsculas; FMPS_RATING para as
  estrelas, como o Rufin grava);
- M4A/MP4: átomos MP4 (átomos livres ----:com.apple.iTunes:... para os
  campos sem átomo oficial, como o Picard faz; ----:com.sonictag:... para
  os campos do projeto);
- WMA: atributos ASF (WM/...), com campos customizados quando não há
  atributo oficial.

Regra de ouro: ao salvar, só os campos alterados desde a leitura são
reescritos. Tag desconhecida — de outro programa, campo exótico, comentário
em outro idioma, foto que não é a capa — nunca é apagada.
"""
from __future__ import annotations

import base64
import csv
import io
import os
import re
import shutil
import struct
import tempfile
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

import mutagen
from mutagen.asf import ASF, ASFByteArrayAttribute, ASFUnicodeAttribute
from mutagen.flac import FLAC, Picture
from mutagen.id3 import (
    APIC, COMM, ID3, POPM, SYLT, TALB, TBPM, TCOM, TCON, TCOP, TDOR, TDRC,
    TENC, TEXT, TIT1, TIT2, TIT3, TKEY, TLAN, TMOO, TPOS, TPUB, TPE1, TPE2,
    TPE3, TIPL, TRCK, TSOP, TSO2, TSOA, TSOT, TSRC, TXXX, TYER, UFID, USLT,
)
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4, MP4Cover
from mutagen.oggflac import OggFLAC
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE

# ---------------------------------------------------------- campos canônicos
# Cada campo: (rótulo, seção, múltiplo, ID3, Vorbis, MP4, ASF)
# - múltiplo: vários valores, exibidos separados por "; " (como o Rufin) e
#   gravados como valores múltiplos de verdade (ID3v2.4 / Vorbis repetido).
# - ID3: frame oficial ("TIT2"), "TXXX:<descrição>", "TIPL:<papel>" ou
#   "UFID". None = tratamento especial (faixa, ano, comentário, letra,
#   estrelas, letra sincronizada).
# - Vorbis: chave principal ou tupla (principal, *apelidos de leitura).
# - MP4: átomo oficial ou átomo livre "----:com.apple.iTunes:<nome>".
# - ASF: atributo WM/... ou campo customizado.
_IT = "----:com.apple.iTunes:"
_ST = "----:com.sonictag:"

_FIELD_SPECS = {
    # ---- básico (universais) ----
    "title": ("Título", "basico", False, "TIT2", "TITLE", "©nam", "Title"),
    "artist": ("Artista", "basico", True, "TPE1", "ARTIST", "©ART", "Author"),
    "album": ("Álbum", "basico", False, "TALB", "ALBUM", "©alb", "WM/AlbumTitle"),
    "album_artist": ("Artista do álbum", "basico", True, "TPE2",
                     ("ALBUMARTIST", "ALBUM ARTIST"), "aART", "WM/AlbumArtist"),
    "year": ("Ano", "basico", False, None, ("DATE", "YEAR"), "©day", "WM/Year"),
    "track": ("Faixa", "basico", False, "TRCK", "TRACKNUMBER", "trkn",
              "WM/TrackNumber"),
    "disc": ("Disco", "basico", False, "TPOS", "DISCNUMBER", "disk",
             "WM/PartOfSet"),
    "genre": ("Gênero", "basico", True, "TCON", "GENRE", "©gen", "WM/Genre"),
    "composer": ("Compositor", "basico", True, "TCOM", "COMPOSER", "©wrt",
                 "WM/Composer"),
    "rating": ("Avaliação (estrelas)", "basico", False, None, "FMPS_RATING",
               _IT + "FMPS_RATING", "WM/SharedUserRating"),
    "comment": ("Comentário", "basico", False, None, ("COMMENT", "DESCRIPTION"),
                "©cmt", "Description"),
    "lyrics": ("Letra", "basico", False, None, ("LYRICS", "UNSYNCEDLYRICS"),
               "©lyr", "WM/Lyrics"),
    # ---- avançado ----
    "subtitle": ("Subtítulo/versão", "avancado", False, "TIT3", "SUBTITLE",
                 _IT + "SUBTITLE", "WM/SubTitle"),
    "isrc": ("ISRC", "avancado", False, "TSRC", "ISRC", _IT + "ISRC", "WM/ISRC"),
    "bpm": ("BPM", "avancado", False, "TBPM", "BPM", "tmpo",
            "WM/BeatsPerMinute"),
    "musical_key": ("Tonalidade", "avancado", False, "TKEY",
                    ("INITIALKEY", "KEY"), _IT + "initialkey",
                    "WM/InitialKey"),
    "grouping": ("Agrupamento", "avancado", False, "TIT1", "GROUPING", "©grp",
                 "WM/ContentGroupDescription"),
    "mood": ("Humor", "avancado", False, "TMOO", "MOOD", _IT + "MOOD",
             "WM/Mood"),
    "label": ("Gravadora", "avancado", False, "TXXX:LABEL", "LABEL",
              _IT + "LABEL", "WM/Publisher"),
    "catalog_number": ("Nº de catálogo", "avancado", False,
                       "TXXX:CATALOGNUMBER", ("CATALOGNUMBER", "CATALOG"),
                       _IT + "CATALOGNUMBER", "WM/CatalogNumber"),
    "barcode": ("Código de barras", "avancado", False, "TXXX:BARCODE",
                "BARCODE", _IT + "BARCODE", "WM/Barcode"),
    "release_type": ("Tipo de lançamento", "avancado", False,
                     "TXXX:MusicBrainz Album Type",
                     ("RELEASETYPE", "MUSICBRAINZ_ALBUMTYPE"),
                     _IT + "MusicBrainz Album Type",
                     "WM/MusicBrainzAlbumType"),
    "release_country": ("País de lançamento", "avancado", False,
                        "TXXX:MusicBrainz Album Release Country",
                        ("RELEASECOUNTRY", "MUSICBRAINZ_ALBUMRELEASECOUNTRY"),
                        _IT + "MusicBrainz Album Release Country",
                        "WM/MusicBrainzAlbumReleaseCountry"),
    "original_date": ("Data original", "avancado", False, "TDOR",
                      ("ORIGINALDATE", "ORIGINALYEAR"),
                      _IT + "ORIGINALDATE", "WM/OriginalReleaseYear"),
    "artist_sort": ("Artista (ordenação)", "avancado", False, "TSOP",
                    "ARTISTSORT", "soar", "WM/ArtistSortOrder"),
    "album_artist_sort": ("Artista do álbum (ordenação)", "avancado", False,
                          "TSO2", "ALBUMARTISTSORT", "soaa",
                          "WM/AlbumArtistSortOrder"),
    "album_sort": ("Álbum (ordenação)", "avancado", False, "TSOA",
                   "ALBUMSORT", "soal", "WM/AlbumSortOrder"),
    "title_sort": ("Título (ordenação)", "avancado", False, "TSOT",
                   "TITLESORT", "sonm", "WM/TitleSortOrder"),
    "mb_recording_id": ("MusicBrainz Recording ID", "avancado", False, "UFID",
                        "MUSICBRAINZ_TRACKID",
                        _IT + "MusicBrainz Track Id",
                        "WM/MusicBrainzTrackID"),
    "mb_release_id": ("MusicBrainz Release ID", "avancado", False,
                      "TXXX:MusicBrainz Album Id", "MUSICBRAINZ_ALBUMID",
                      _IT + "MusicBrainz Album Id",
                      "WM/MusicBrainzAlbumID"),
    "mb_artist_id": ("MusicBrainz Artist ID", "avancado", False,
                     "TXXX:MusicBrainz Artist Id", "MUSICBRAINZ_ARTISTID",
                     _IT + "MusicBrainz Artist Id",
                     "WM/MusicBrainzArtistID"),
    "mb_release_group_id": ("MusicBrainz Release Group ID", "avancado", False,
                            "TXXX:MusicBrainz Release Group Id",
                            "MUSICBRAINZ_RELEASEGROUPID",
                            _IT + "MusicBrainz Release Group Id",
                            "WM/MusicBrainzReleaseGroupID"),
    "replaygain_track_gain": ("ReplayGain faixa (gain)", "avancado", False,
                              "TXXX:REPLAYGAIN_TRACK_GAIN",
                              "REPLAYGAIN_TRACK_GAIN",
                              _IT + "REPLAYGAIN_TRACK_GAIN",
                              "WM/ReplayGainTrackGain"),
    "replaygain_track_peak": ("ReplayGain faixa (peak)", "avancado", False,
                              "TXXX:REPLAYGAIN_TRACK_PEAK",
                              "REPLAYGAIN_TRACK_PEAK",
                              _IT + "REPLAYGAIN_TRACK_PEAK",
                              "WM/ReplayGainTrackPeak"),
    "replaygain_album_gain": ("ReplayGain álbum (gain)", "avancado", False,
                              "TXXX:REPLAYGAIN_ALBUM_GAIN",
                              "REPLAYGAIN_ALBUM_GAIN",
                              _IT + "REPLAYGAIN_ALBUM_GAIN",
                              "WM/ReplayGainAlbumGain"),
    "replaygain_album_peak": ("ReplayGain álbum (peak)", "avancado", False,
                              "TXXX:REPLAYGAIN_ALBUM_PEAK",
                              "REPLAYGAIN_ALBUM_PEAK",
                              _IT + "REPLAYGAIN_ALBUM_PEAK",
                              "WM/ReplayGainAlbumPeak"),
    "language": ("Idioma", "avancado", False, "TLAN", "LANGUAGE",
                 _IT + "LANGUAGE", "WM/Language"),
    "arranger": ("Arranjador", "avancado", True, "TIPL:arranger", "ARRANGER",
                 _IT + "ARRANGER", "WM/Arranger"),
    "producer": ("Produtor", "avancado", True, "TIPL:producer", "PRODUCER",
                 _IT + "PRODUCER", "WM/Producer"),
    "lyricist": ("Letrista", "avancado", True, "TEXT", "LYRICIST",
                 _IT + "LYRICIST", "WM/Writer"),
    "conductor": ("Maestro/regente", "avancado", False, "TPE3", "CONDUCTOR",
                  _IT + "CONDUCTOR", "WM/Conductor"),
    "publisher": ("Editora", "avancado", False, "TPUB", "PUBLISHER",
                  _IT + "PUBLISHER", "WM/PublisherName"),
    "copyright": ("Copyright", "avancado", False, "TCOP", "COPYRIGHT", "cprt",
                  "Copyright"),
    "encoded_by": ("Codificador", "avancado", False, "TENC",
                   ("ENCODEDBY", "ENCODER"), _IT + "ENCODEDBY", "WM/EncodedBy"),
    "synced_lyrics": ("Letra sincronizada (LRC)", "avancado", False, None,
                      ("SYNCEDLYRICS", "SYNCED_LYRICS"),
                      _IT + "SYNCEDLYRICS", "WM/SyncedLyrics"),
    # ---- Ano Letivo (campos customizados do SonicTag) ----
    "coletanea_codigo": ("Código da coletânea", "projeto", False,
                         "TXXX:SONICTAG_COLETANEA", "SONICTAG_COLETANEA",
                         _ST + "SONICTAG_COLETANEA", "WM/SonicTagColetanea"),
    "coletanea_periodo": ("Trimestre/período", "projeto", False,
                          "TXXX:SONICTAG_PERIODO", "SONICTAG_PERIODO",
                          _ST + "SONICTAG_PERIODO", "WM/SonicTagPeriodo"),
    "oscar_medalhas": ("Medalhas do Prêmio Legítimo", "projeto", False,
                       "TXXX:SONICTAG_OSCAR", "SONICTAG_OSCAR",
                       _ST + "SONICTAG_OSCAR", "WM/SonicTagOscar"),
}

ALL_FIELDS = list(_FIELD_SPECS)
# Compatibilidade: FIELDS sempre foi "todos os campos editáveis".
FIELDS = ALL_FIELDS
BASIC_FIELDS = [n for n, s in _FIELD_SPECS.items() if s[1] == "basico"]
ADVANCED_FIELDS = [n for n, s in _FIELD_SPECS.items() if s[1] == "avancado"]
PROJECT_FIELDS = [n for n, s in _FIELD_SPECS.items() if s[1] == "projeto"]
FIELD_LABELS = {name: spec[0] for name, spec in _FIELD_SPECS.items()}
FIELD_SECTIONS = {name: spec[1] for name, spec in _FIELD_SPECS.items()}
MULTI_FIELDS = {name for name, spec in _FIELD_SPECS.items() if spec[2]}
EXTENSIONS = {".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".mp4", ".wav", ".wma"}


def split_multi(value: str) -> list[str]:
    """'A; B' -> ['A', 'B'] (separador do Rufin). Valor único fica intacto."""
    return [part.strip() for part in (value or "").split(";") if part.strip()]


def join_multi(values) -> str:
    return "; ".join(str(v).strip() for v in values if str(v).strip())


class SaveError(Exception):
    """Erro ao salvar um arquivo (mensagem pronta para mostrar ao usuário)."""


@dataclass
class Track:
    path: Path
    tags: dict = field(default_factory=lambda: {f: "" for f in ALL_FIELDS})
    cover: bytes | None = None
    cover_mime: str = "image/jpeg"
    duration: float = 0.0
    bitrate: int = 0
    dirty: bool = False
    _saved_tags: dict = field(default_factory=dict, repr=False)
    _saved_cover: bytes | None = field(default=None, repr=False)

    def __post_init__(self):
        # Garante todas as chaves canônicas, mesmo vindo de código antigo.
        for name in ALL_FIELDS:
            self.tags.setdefault(name, "")

    @property
    def fmt(self) -> str:
        return self.path.suffix.lower().lstrip(".").upper()

    def snapshot(self):
        return (dict(self.tags), self.cover, self.cover_mime, str(self.path))

    def restore(self, snap):
        self.tags, self.cover, self.cover_mime, p = snap
        self.tags = dict(self.tags)
        for name in ALL_FIELDS:
            self.tags.setdefault(name, "")
        self.path = Path(p)
        self.refresh_dirty()

    def mark_saved(self):
        self._saved_tags = dict(self.tags)
        self._saved_cover = self.cover
        self.dirty = False

    def refresh_dirty(self):
        self.dirty = self.tags != self._saved_tags or self.cover != self._saved_cover

    def set_tag(self, name: str, value: str):
        self.tags[name] = value
        self.refresh_dirty()

    def changed_fields(self) -> set:
        """Campos alterados desde a leitura/último salvamento.

        Sem foto do estado salvo (Track montada à mão), tudo conta como
        alterado. É o que permite preservar tags desconhecidas: campo
        não alterado nem é tocado no arquivo.
        """
        if not self._saved_tags:
            return {n for n in ALL_FIELDS if self.tags.get(n)}
        return {n for n in ALL_FIELDS
                if self.tags.get(n, "") != self._saved_tags.get(n, "")}

    def duration_str(self) -> str:
        s = int(round(self.duration))
        return f"{s // 60}:{s % 60:02d}" if s else ""


# ---------------------------------------------------------------- leitura

def _first(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return str(value[0]) if value else ""
    return str(value)


def _values(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if str(v).strip()]
    return [str(value)] if str(value).strip() else []


def _field_value(name: str, values) -> str:
    """Junta valores lidos no formato de exibição do campo."""
    vals = _values(values)
    if name in MULTI_FIELDS:
        return join_multi(vals)
    return vals[0] if vals else ""


# --- estrelas: FMPS_RATING (0.0–1.0, Rufin) <-> 0–5; POPM (0–255) idem.
_POPM_WRITE = [0, 1, 64, 128, 196, 255]  # escala do Windows Media Player


def stars_to_fmps(stars: int) -> str:
    return f"{stars / 5:.1f}"


def fmps_to_stars(value) -> int:
    try:
        number = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return 0
    if number <= 0:
        return 0
    if number > 1:  # alguém gravou 0–5, 0–10 ou 0–100 no FMPS_RATING
        return rating_number_to_stars(number)
    return max(0, min(5, round(number * 5)))


def rating_number_to_stars(number: float) -> int:
    """RATING genérico: 0–5, 0–10 ou 0–100, conforme a escala do valor."""
    if number <= 0:
        return 0
    if number <= 5:
        return max(0, min(5, round(number)))
    if number <= 10:
        return max(0, min(5, round(number / 2)))
    return max(0, min(5, round(number / 20)))


def popm_to_stars(rating: int) -> int:
    # Limiares nos pontos médios da escala WMP; também acerta a escala
    # linear do Rufin (51/102/153/204/255) quando o FMPS_RATING existe
    # (ele tem prioridade na leitura).
    if rating <= 0:
        return 0
    if rating <= 32:
        return 1
    if rating <= 96:
        return 2
    if rating <= 162:
        return 3
    if rating <= 225:
        return 4
    return 5


def _rating_str(stars: int) -> str:
    return str(stars) if stars else ""


def _parse_stars(value: str) -> int:
    try:
        return max(0, min(5, int(float(str(value).strip() or 0))))
    except (TypeError, ValueError):
        return 0


# --- letra sincronizada: LRC <-> SYLT
_LRC_LINE = re.compile(r"\[(\d+):(\d{2})(?:[.:](\d{1,3}))?\]\s?(.*)")


def lrc_to_sylt(text: str):
    """'[00:12.50] verso' -> [(verso, 12500), ...] para o frame SYLT."""
    entries = []
    for line in (text or "").splitlines():
        match = _LRC_LINE.match(line.strip())
        if not match:
            continue
        minutes, seconds = int(match.group(1)), int(match.group(2))
        frac = (match.group(3) or "0").ljust(3, "0")[:3]
        stamp = (minutes * 60 + seconds) * 1000 + int(frac)
        entries.append((match.group(4), stamp))
    return entries


def sylt_to_lrc(entries) -> str:
    lines = []
    for text, stamp in entries or []:
        stamp = int(stamp)
        minutes, rest = divmod(stamp, 60000)
        seconds, millis = divmod(rest, 1000)
        lines.append(f"[{minutes:02d}:{seconds:02d}.{millis // 10:02d}] {text}")
    return "\n".join(lines)


def _spec_id3(name: str):
    return _FIELD_SPECS[name][3]


def _read_id3(audio, track: Track):
    tags = audio.tags
    if tags is None:
        return
    for name in ALL_FIELDS:
        spec = _spec_id3(name)
        if spec is None or name in ("track", "disc"):
            continue
        if spec.startswith("TXXX:"):
            desc = spec[5:].lower()
            for frame in tags.getall("TXXX"):
                if (frame.desc or "").lower() == desc:
                    track.tags[name] = _field_value(name, frame.text)
                    break
        elif spec.startswith("TIPL:"):
            role = spec[5:].lower()
            people = []
            for frame in tags.getall("TIPL") + tags.getall("IPLS"):
                people += [person for r, person in frame.people
                           if r.lower() == role]
            track.tags[name] = _field_value(name, people)
        elif spec == "UFID":
            for frame in tags.getall("UFID"):
                if "musicbrainz" in (frame.owner or "").lower():
                    track.tags[name] = frame.data.decode("utf-8", "replace")
                    break
        else:
            frame = tags.get(spec)
            if frame is not None:
                track.tags[name] = _field_value(
                    name, getattr(frame, "text", []))
    # faixa/disco/ano/comentário/letra/estrelas: tratamento especial
    for name, frame_id in (("track", "TRCK"), ("disc", "TPOS")):
        frame = tags.get(frame_id)
        if frame is not None:
            track.tags[name] = _first(frame.text)
    for frame_id in ("TDRC", "TYER"):
        frame = tags.get(frame_id)
        if frame is not None and _first(frame.text):
            track.tags["year"] = _first(frame.text)[:4]
            break
    if not track.tags["original_date"]:
        frame = tags.get("TORY")  # nome do TDOR no ID3v2.3
        if frame is not None:
            track.tags["original_date"] = _first(frame.text)
    comm = [f for f in tags.getall("COMM") if not (f.desc or "")]
    if comm:
        track.tags["comment"] = _first(comm[0].text)
    uslt = tags.getall("USLT")
    if uslt:
        track.tags["lyrics"] = _first(uslt[0].text)
    sylt = tags.getall("SYLT")
    if sylt:
        track.tags["synced_lyrics"] = sylt_to_lrc(sylt[0].text)
    stars = 0
    for frame in tags.getall("TXXX"):
        if (frame.desc or "").lower() == "fmps_rating":
            stars = fmps_to_stars(_first(frame.text))
            break
    if not stars:
        popms = tags.getall("POPM")
        if popms:
            stars = popm_to_stars(max(f.rating for f in popms))
    track.tags["rating"] = _rating_str(stars)
    apic = tags.getall("APIC")
    front = [f for f in apic if f.type == 3] or apic
    if front:
        track.cover = bytes(front[0].data)
        track.cover_mime = front[0].mime or "image/jpeg"


def _vorbis_keys(name: str) -> tuple:
    spec = _FIELD_SPECS[name][4]
    return spec if isinstance(spec, tuple) else (spec,)


def _read_vorbis(audio, track: Track):
    if audio.tags is None:
        return
    lowered = {}
    for key, value in audio.tags.items():
        lowered.setdefault(key.lower(), value)
    for name in ALL_FIELDS:
        if name in ("track", "disc", "rating"):
            continue
        for key in _vorbis_keys(name):
            if key.lower() in lowered:
                value = _field_value(name, lowered[key.lower()])
                if name == "year":
                    value = value[:4]
                track.tags[name] = value
                break
    for name, num_key, total_keys in (
            ("track", "tracknumber", ("tracktotal", "totaltracks")),
            ("disc", "discnumber", ("disctotal", "totaldiscs"))):
        number = _first(lowered.get(num_key))
        if number and "/" not in number:
            for total_key in total_keys:
                total = _first(lowered.get(total_key))
                if total:
                    number = f"{number}/{total}"
                    break
        track.tags[name] = number
    stars = fmps_to_stars(_first(lowered.get("fmps_rating")))
    if not stars and "rating" in lowered:
        try:
            stars = rating_number_to_stars(float(_first(lowered["rating"])))
        except ValueError:
            stars = 0
    track.tags["rating"] = _rating_str(stars)
    pictures = getattr(audio, "pictures", None)
    if pictures:
        front = [p for p in pictures if p.type == 3] or pictures
        track.cover = bytes(front[0].data)
        track.cover_mime = front[0].mime or "image/jpeg"
        return
    encoded = _first(lowered.get("metadata_block_picture"))
    if encoded:
        try:
            pic = Picture(base64.b64decode(encoded))
            track.cover = bytes(pic.data)
            track.cover_mime = pic.mime or "image/jpeg"
        except Exception:
            pass


def _mp4_text(value) -> list[str]:
    result = []
    for item in _values(value):
        result.append(item)
    # Átomos livres vêm como bytes no mutagen.
    raw = value if isinstance(value, (list, tuple)) else [value]
    decoded = []
    for item in raw:
        if isinstance(item, bytes):
            decoded.append(item.decode("utf-8", "replace"))
        elif item is not None:
            decoded.append(str(item))
    return [d for d in decoded if d.strip()] or result


def _read_mp4(audio, track: Track):
    if audio.tags is None:
        return
    for name in ALL_FIELDS:
        if name in ("track", "disc", "rating", "bpm"):
            continue
        key = _FIELD_SPECS[name][5]
        if key in audio.tags:
            value = _field_value(name, _mp4_text(audio.tags[key]))
            if name == "year":
                value = value[:4]
            track.tags[name] = value
    for name, key in (("track", "trkn"), ("disc", "disk")):
        pair = audio.tags.get(key)
        if pair:
            n, total = pair[0]
            track.tags[name] = f"{n}/{total}" if total else str(n)
    tmpo = audio.tags.get("tmpo")
    if tmpo:
        track.tags["bpm"] = str(tmpo[0])
    stars = fmps_to_stars(_first(_mp4_text(
        audio.tags.get(_IT + "FMPS_RATING"))))
    if not stars:
        rate = audio.tags.get("rate")
        if rate:
            stars = rating_number_to_stars(float(rate[0]))
    track.tags["rating"] = _rating_str(stars)
    covr = audio.tags.get("covr")
    if covr:
        track.cover = bytes(covr[0])
        track.cover_mime = (
            "image/png" if covr[0].imageformat == MP4Cover.FORMAT_PNG else "image/jpeg"
        )


def _read_asf(audio, track: Track):
    if audio.tags is None:
        return
    for name in ALL_FIELDS:
        if name == "rating":
            continue
        key = _FIELD_SPECS[name][6]
        values = [str(attr.value) for attr in audio.tags.get(key, [])]
        if values:
            value = _field_value(name, values)
            if name == "year":
                value = value[:4]
            track.tags[name] = value
    # WM/SharedUserRating: 0–99 (escala do Windows Media Player).
    rating = audio.tags.get("WM/SharedUserRating")
    if rating:
        try:
            number = float(rating[0].value)
            stars = (0 if number <= 0 else 1 if number <= 12 else
                     2 if number <= 37 else 3 if number <= 62 else
                     4 if number <= 87 else 5)
            track.tags["rating"] = _rating_str(stars)
        except (TypeError, ValueError):
            pass
    pics = audio.tags.get("WM/Picture")
    if pics:
        raw = bytes(pics[0].value)
        try:
            # Formato: 1 byte tipo, 4 bytes tamanho, mime UTF-16LE + \0,
            # descrição UTF-16LE + \0, dados da imagem.
            offset = 5
            end = raw.index(b"\x00\x00", offset)
            mime = raw[offset:end].decode("utf-16-le", "replace")
            offset = end + 2
            end = raw.index(b"\x00\x00", offset)
            offset = end + 2
            track.cover = raw[offset:]
            track.cover_mime = mime or "image/jpeg"
        except Exception:
            pass


def read_track(path: Path) -> Track:
    """Lê tags e capa de um arquivo. Levanta ValueError se não reconhecer."""
    path = Path(path)
    audio = mutagen.File(path)
    if audio is None:
        raise ValueError(f"Formato não reconhecido: {path.name}")
    track = Track(path=path)
    if audio.info is not None:
        track.duration = float(getattr(audio.info, "length", 0) or 0)
        track.bitrate = int(getattr(audio.info, "bitrate", 0) or 0)
    if isinstance(audio, (MP3, WAVE)):
        _read_id3(audio, track)
    elif isinstance(audio, (FLAC, OggVorbis, OggOpus, OggFLAC)):
        _read_vorbis(audio, track)
    elif isinstance(audio, MP4):
        _read_mp4(audio, track)
    elif isinstance(audio, ASF):
        _read_asf(audio, track)
    else:  # genérico: tenta ID3 e depois Vorbis
        try:
            _read_id3(audio, track)
        except Exception:
            _read_vorbis(audio, track)
    track.mark_saved()
    return track


def scan_folder(folder: Path, recursive: bool = True):
    """Gera caminhos de áudio da pasta (ordenados), sem ler as tags."""
    folder = Path(folder)
    pattern = "**/*" if recursive else "*"
    for path in sorted(folder.glob(pattern)):
        if path.is_file() and path.suffix.lower() in EXTENSIONS:
            yield path


# ---------------------------------------------------------------- escrita
# Só campos alterados são reescritos (ver Track.changed_fields). Campo
# alterado para "" é removido do arquivo; todo o resto fica como estava.

_ID3_CLASSES = {
    "TIT1": TIT1, "TIT2": TIT2, "TIT3": TIT3, "TPE1": TPE1, "TPE2": TPE2,
    "TPE3": TPE3, "TSOP": TSOP, "TSO2": TSO2, "TSOA": TSOA, "TSOT": TSOT,
    "TALB": TALB, "TRCK": TRCK, "TPOS": TPOS, "TCON": TCON, "TCOM": TCOM,
    "TEXT": TEXT, "TMOO": TMOO, "TBPM": TBPM, "TKEY": TKEY, "TSRC": TSRC,
    "TPUB": TPUB, "TCOP": TCOP, "TENC": TENC, "TLAN": TLAN, "TDOR": TDOR,
}


def _id3_del_txxx(tags, desc: str):
    for frame in list(tags.getall("TXXX")):
        if (frame.desc or "").lower() == desc.lower():
            del tags[frame.HashKey]


def _write_id3_field(tags, name: str, value: str):
    spec = _spec_id3(name)
    values = split_multi(value) if name in MULTI_FIELDS else (
        [value] if value else [])
    if name == "year":
        # Só o ano é canônico aqui; data completa existente é preservada
        # quando o ano não muda (campo não alterado nem chega aqui).
        tags.delall("TDRC")
        tags.delall("TYER")
        if value:
            tags.add(TYER(encoding=3, text=value[:4]))
        return
    if name == "comment":
        for frame in list(tags.getall("COMM")):
            if not (frame.desc or ""):
                del tags[frame.HashKey]
        if value:
            tags.add(COMM(encoding=3, lang="por", desc="", text=value))
        return
    if name == "lyrics":
        for frame in list(tags.getall("USLT")):
            if not (frame.desc or ""):
                del tags[frame.HashKey]
        if value:
            tags.add(USLT(encoding=3, lang="por", desc="", text=value))
        return
    if name == "synced_lyrics":
        tags.delall("SYLT")
        entries = lrc_to_sylt(value)
        if entries:
            tags.add(SYLT(encoding=3, lang="por", format=2, type=1,
                          desc="", text=entries))
        return
    if name == "rating":
        stars = _parse_stars(value)
        _id3_del_txxx(tags, "FMPS_RATING")
        tags.delall("POPM")
        if stars:
            tags.add(TXXX(encoding=3, desc="FMPS_RATING",
                          text=stars_to_fmps(stars)))
            tags.add(POPM(email="SonicTag Studio",
                          rating=_POPM_WRITE[stars], count=0))
        return
    if spec is None:
        return
    if spec.startswith("TXXX:"):
        desc = spec[5:]
        _id3_del_txxx(tags, desc)
        if values:
            tags.add(TXXX(encoding=3, desc=desc, text=values))
    elif spec.startswith("TIPL:"):
        role = spec[5:]
        # Mantém os outros papéis do TIPL/IPLS; troca só este.
        people = []
        for frame in tags.getall("TIPL") + tags.getall("IPLS"):
            people += [[r, p] for r, p in frame.people
                       if r.lower() != role.lower()]
        tags.delall("TIPL")
        tags.delall("IPLS")
        people += [[role, person] for person in values]
        if people:
            tags.add(TIPL(encoding=3, people=people))
    elif spec == "UFID":
        for frame in list(tags.getall("UFID")):
            if "musicbrainz" in (frame.owner or "").lower():
                del tags[frame.HashKey]
        if value:
            tags.add(UFID(owner="http://musicbrainz.org",
                          data=value.encode("utf-8")))
    else:
        tags.delall(spec)
        if name == "original_date":
            tags.delall("TORY")
        if values:
            tags.add(_ID3_CLASSES[spec](encoding=3, text=values))


def _write_id3(audio, track: Track, id3_version: int):
    if audio.tags is None:
        audio.add_tags()
    tags = audio.tags
    for name in sorted(track.changed_fields()):
        _write_id3_field(tags, name, track.tags.get(name, ""))
    if track.cover != track._saved_cover:
        # Troca só a capa frontal; outras imagens (contracapa etc.) ficam.
        for frame in list(tags.getall("APIC")):
            if frame.type == 3:
                del tags[frame.HashKey]
        if track.cover:
            tags.add(APIC(encoding=3, mime=track.cover_mime, type=3,
                          desc="Capa", data=track.cover))
    audio.save(v2_version=id3_version)


def _make_picture(track: Track) -> Picture:
    pic = Picture()
    pic.type = 3
    pic.mime = track.cover_mime
    pic.desc = "Capa"
    pic.data = track.cover
    try:
        from PIL import Image
        with Image.open(io.BytesIO(track.cover)) as img:
            pic.width, pic.height = img.size
            pic.depth = 24
    except Exception:
        pass
    return pic


def _vorbis_del(audio, key: str):
    for existing in list(audio.tags.keys()):
        if existing.lower() == key.lower():
            del audio.tags[existing]


def _write_vorbis(audio, track: Track):
    if audio.tags is None:
        audio.add_tags()
    changed = track.changed_fields()
    for name in sorted(changed):
        value = track.tags.get(name, "")
        if name in ("track", "disc"):
            num_key = "tracknumber" if name == "track" else "discnumber"
            total_keys = (("tracktotal", "totaltracks") if name == "track"
                          else ("disctotal", "totaldiscs"))
            _vorbis_del(audio, num_key)
            for total_key in total_keys:
                _vorbis_del(audio, total_key)
            pair = _parse_pair(value)
            if pair:
                audio.tags[num_key] = [str(pair[0])]
                if pair[1]:
                    audio.tags[total_keys[0]] = [str(pair[1])]
            elif value:
                audio.tags[num_key] = [value]
            continue
        if name == "rating":
            stars = _parse_stars(value)
            # RATING genérico só é atualizado se já existia no arquivo,
            # mantendo a escala que ele já usava (0–5, 0–10 ou 0–100).
            old_rating = None
            for key in list(audio.tags.keys()):
                if key.lower() == "rating":
                    old_rating = _first(audio.tags[key])
                    del audio.tags[key]
            _vorbis_del(audio, "FMPS_RATING")
            if stars:
                audio.tags["FMPS_RATING"] = [stars_to_fmps(stars)]
                if old_rating is not None:
                    try:
                        old_number = float(old_rating)
                    except ValueError:
                        old_number = 100
                    scale = 1 if old_number <= 5 else 2 if old_number <= 10 else 20
                    audio.tags["RATING"] = [str(stars * scale)]
            continue
        keys = _vorbis_keys(name)
        for key in keys:
            _vorbis_del(audio, key)
        if value:
            values = split_multi(value) if name in MULTI_FIELDS else [value]
            audio.tags[keys[0]] = values
    if track.cover != track._saved_cover:
        if isinstance(audio, FLAC):
            others = [p for p in audio.pictures if p.type != 3]
            audio.clear_pictures()
            for pic in others:
                audio.add_picture(pic)
            if track.cover:
                audio.add_picture(_make_picture(track))
        else:  # OGG/Opus: capa via metadata_block_picture
            _vorbis_del(audio, "metadata_block_picture")
            if track.cover:
                encoded = base64.b64encode(
                    _make_picture(track).write()).decode("ascii")
                audio.tags["metadata_block_picture"] = [encoded]
    audio.save()


def _parse_pair(value: str):
    match = re.match(r"\s*(\d+)\s*(?:/\s*(\d+))?", value or "")
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2) or 0))


def _write_mp4(audio, track: Track):
    if audio.tags is None:
        audio.add_tags()
    for name in sorted(track.changed_fields()):
        value = track.tags.get(name, "")
        if name in ("track", "disc"):
            key = "trkn" if name == "track" else "disk"
            pair = _parse_pair(value)
            if pair:
                audio.tags[key] = [pair]
            elif key in audio.tags:
                del audio.tags[key]
            continue
        if name == "bpm":
            digits = re.search(r"\d+", value or "")
            if digits:
                audio.tags["tmpo"] = [int(digits.group())]
            elif "tmpo" in audio.tags:
                del audio.tags["tmpo"]
            continue
        if name == "rating":
            stars = _parse_stars(value)
            key = _IT + "FMPS_RATING"
            if stars:
                audio.tags[key] = [stars_to_fmps(stars).encode("utf-8")]
                audio.tags["rate"] = [str(stars * 20)]
            else:
                for k in (key, "rate"):
                    if k in audio.tags:
                        del audio.tags[k]
            continue
        key = _FIELD_SPECS[name][5]
        if value:
            values = split_multi(value) if name in MULTI_FIELDS else [value]
            if key.startswith("----:"):
                audio.tags[key] = [v.encode("utf-8") for v in values]
            else:
                audio.tags[key] = values
        elif key in audio.tags:
            del audio.tags[key]
    if track.cover != track._saved_cover:
        if track.cover:
            fmt = (MP4Cover.FORMAT_PNG if track.cover_mime == "image/png"
                   else MP4Cover.FORMAT_JPEG)
            audio.tags["covr"] = [MP4Cover(track.cover, imageformat=fmt)]
        elif "covr" in audio.tags:
            del audio.tags["covr"]
    audio.save()


def _write_asf(audio, track: Track):
    if audio.tags is None:
        audio.add_tags()
    for name in sorted(track.changed_fields()):
        value = track.tags.get(name, "")
        if name == "rating":
            stars = _parse_stars(value)
            key = "WM/SharedUserRating"
            if key in audio.tags:
                del audio.tags[key]
            if stars:
                # Escala 0–99 do Windows Media Player.
                audio.tags[key] = [ASFUnicodeAttribute(
                    str({1: 1, 2: 25, 3: 50, 4: 75, 5: 99}[stars]))]
            continue
        key = _FIELD_SPECS[name][6]
        if key in audio.tags:
            del audio.tags[key]
        if value:
            values = split_multi(value) if name in MULTI_FIELDS else [value]
            audio.tags[key] = [ASFUnicodeAttribute(v) for v in values]
    if track.cover != track._saved_cover:
        if "WM/Picture" in audio.tags:
            del audio.tags["WM/Picture"]
        if track.cover:
            header = struct.pack("<BI", 3, len(track.cover))
            raw = (header + track.cover_mime.encode("utf-16-le") + b"\x00\x00"
                   + "Capa".encode("utf-16-le") + b"\x00\x00" + track.cover)
            audio.tags["WM/Picture"] = [ASFByteArrayAttribute(raw)]
    audio.save()


def save_track(track: Track, id3_version: int = 3) -> None:
    """Salva de forma atômica: escreve numa cópia temporária e substitui.

    Se algo falhar, o arquivo original fica intacto. Só os campos
    alterados são reescritos; tags desconhecidas são preservadas.
    """
    path = track.path
    if not path.exists():
        raise SaveError(f"O arquivo não existe mais: {path.name}")
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent), prefix=".sonictag-", suffix=path.suffix)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        shutil.copy2(path, tmp)
        audio = mutagen.File(tmp)
        if audio is None:
            raise SaveError(f"Formato não reconhecido: {path.name}")
        if isinstance(audio, (MP3, WAVE)):
            _write_id3(audio, track, id3_version)
        elif isinstance(audio, (FLAC, OggVorbis, OggOpus, OggFLAC)):
            _write_vorbis(audio, track)
        elif isinstance(audio, MP4):
            _write_mp4(audio, track)
        elif isinstance(audio, ASF):
            _write_asf(audio, track)
        else:
            raise SaveError(
                f"Escrita não suportada para {path.suffix.upper()} ({path.name}). "
                "O arquivo não foi alterado.")
        os.replace(tmp, path)
    except SaveError:
        tmp.unlink(missing_ok=True)
        raise
    except Exception as exc:  # mutagen pode levantar vários tipos
        tmp.unlink(missing_ok=True)
        raise SaveError(
            f"Não foi possível salvar {path.name}: {exc}. "
            "O arquivo original não foi alterado.") from exc
    track.mark_saved()


# ---------------------------------------------------------------- máscaras

_MASK_FIELDS = FIELDS + ["filename"]


def _mask_regex(mask: str) -> re.Pattern:
    parts = re.split(r"(%[a-z_]+%)", mask)
    pattern = ""
    for part in parts:
        match = re.fullmatch(r"%([a-z_]+)%", part)
        if match and match.group(1) in _MASK_FIELDS:
            pattern += f"(?P<{match.group(1)}>.+?)"
        else:
            pattern += re.escape(part)
    return re.compile("^" + pattern + "$", re.IGNORECASE)


def tags_from_filename(filename: str, mask: str) -> dict | None:
    """Extrai tags do nome do arquivo usando máscara tipo %artist% - %title%."""
    stem = Path(filename).stem
    match = _mask_regex(mask).match(stem)
    if not match:
        return None
    result = {}
    for name, value in match.groupdict().items():
        if name in FIELDS and value is not None:
            value = value.strip()
            if name in ("track", "disc"):
                value = value.lstrip("0") or value
            result[name] = value
    return result


_INVALID_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def sanitize_filename(name: str) -> str:
    name = _INVALID_CHARS.sub("-", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name or "sem nome"


def filename_from_tags(track: Track, mask: str) -> str:
    """Gera o novo nome (com extensão) a partir das tags e da máscara."""
    def repl(match):
        name = match.group(1)
        if name == "filename":
            return track.path.stem
        value = track.tags.get(name, "")
        if name in ("track", "disc") and value.isdigit():
            value = value.zfill(2)
        return value

    stem = re.sub(r"%([a-z_]+)%", repl, mask)
    stem = re.sub(r"\s*-\s*(?=-|$)", "", stem)  # remove separadores órfãos
    stem = re.sub(r"^\s*-\s*", "", stem)
    return sanitize_filename(stem) + track.path.suffix.lower()


def plan_renames(tracks, mask: str):
    """Monta o plano de renomeação detectando colisões.

    Retorna lista de (track, novo_nome, problema_ou_None).
    """
    plan = []
    seen: dict[str, int] = {}
    for track in tracks:
        new_name = filename_from_tags(track, mask)
        problem = None
        key = str(track.path.parent / new_name).lower()
        if new_name == track.path.name:
            problem = "já está com esse nome"
        elif key in seen:
            problem = "colide com outro arquivo da lista"
        elif (track.path.parent / new_name).exists():
            problem = "já existe um arquivo com esse nome"
        seen[key] = seen.get(key, 0) + 1
        plan.append((track, new_name, problem))
    return plan


def apply_renames(plan):
    """Executa renomeações sem problema. Retorna (feitas, erros)."""
    done, errors = 0, []
    for track, new_name, problem in plan:
        if problem:
            continue
        target = track.path.parent / new_name
        try:
            os.rename(track.path, target)
            track.path = target
            done += 1
        except OSError as exc:
            errors.append(f"{track.path.name}: {exc}")
    return done, errors


# ---------------------------------------------------------------- utilitários

def transform_case(value: str, mode: str) -> str:
    if mode == "maiusculas":
        return value.upper()
    if mode == "minusculas":
        return value.lower()
    if mode == "titulo":
        small = {"de", "da", "do", "das", "dos", "e", "em", "a", "o", "ao", "à"}
        words = value.lower().split(" ")
        return " ".join(
            w if (i and w in small) else w[:1].upper() + w[1:]
            for i, w in enumerate(words))
    if mode == "frase":
        lowered = value.lower()
        return lowered[:1].upper() + lowered[1:]
    return value


_MOJIBAKE_HINTS = ("Ã", "Â", "â€", "�")


def fix_mojibake(value: str) -> str:
    """Corrige texto UTF-8 lido como Latin-1/Windows-1252 (ex.: 'MÃºsica')."""
    if not any(hint in value for hint in _MOJIBAKE_HINTS):
        return value
    for encoding in ("latin-1", "cp1252"):
        try:
            fixed = value.encode(encoding).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        if fixed != value:
            return fixed
    return value


def resize_cover(data: bytes, max_size: int, quality: int = 90):
    """Redimensiona a capa mantendo proporção. Retorna (bytes, mime)."""
    from PIL import Image
    with Image.open(io.BytesIO(data)) as img:
        img = img.convert("RGB")
        img.thumbnail((max_size, max_size), Image.LANCZOS)
        out = io.BytesIO()
        img.save(out, "JPEG", quality=quality)
        return out.getvalue(), "image/jpeg"


def cover_info(data: bytes) -> str:
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as img:
            return f"{img.width}×{img.height} · {len(data) // 1024} KB"
    except Exception:
        return f"{len(data) // 1024} KB"


# ---------------------------------------------------------------- exportação

def export_m3u8(tracks, dest: Path):
    lines = ["#EXTM3U"]
    for track in tracks:
        title = track.tags["title"] or track.path.stem
        artist = track.tags["artist"]
        label = f"{artist} - {title}" if artist else title
        lines.append(f"#EXTINF:{int(round(track.duration))},{label}")
        lines.append(str(track.path))
    Path(dest).write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_csv(tracks, dest: Path):
    with open(dest, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow(["Arquivo"] + [FIELD_LABELS[f] for f in FIELDS]
                        + ["Duração", "Formato"])
        for track in tracks:
            writer.writerow(
                [str(track.path)] + [track.tags[f] for f in FIELDS]
                + [track.duration_str(), track.fmt])


# ---------------------------------------------------------------- MusicBrainz

USER_AGENT = "SonicTagStudio/1.1 (app de tags para Linux)"
_MB_BASE = "https://musicbrainz.org/ws/2"
# O MusicBrainz pede no máximo 1 requisição por segundo por cliente.
_MB_INTERVAL = 1.05
_LUCENE_SPECIALS = '+-!(){}[]^"~*?:\\/&|'


def escape_lucene(text: str) -> str:
    """Escapa caracteres especiais do Lucene (aspas, parênteses etc.)
    para o termo não quebrar nem mudar o sentido da query."""
    return "".join("\\" + ch if ch in _LUCENE_SPECIALS else ch
                   for ch in (text or "").strip())


def _simplify_title(title: str) -> str:
    """Remove participações do título: 'Música (feat. X)' -> 'Música'.
    É a divergência mais comum entre a tag local e o MusicBrainz."""
    text = re.sub(r"\s*[\(\[][^\)\]]*\b(feat|ft|featuring|part)\b[^\)\]]*[\)\]]",
                  "", title or "", flags=re.IGNORECASE)
    text = re.sub(r"\s+\b(feat|ft|featuring)\b\.?\s+.*$", "", text,
                  flags=re.IGNORECASE)
    return text.strip(" -–—")


def _mb_get(path: str, params: dict):
    import requests
    response = requests.get(
        f"{_MB_BASE}/{path}", params={**params, "fmt": "json"},
        headers={"User-Agent": USER_AGENT}, timeout=20)
    response.raise_for_status()
    return response.json()


def _artist_name(credits) -> str:
    return "".join(c.get("name", "") + c.get("joinphrase", "")
                   for c in (credits or []))


def _parse_recordings(data: dict) -> list[dict]:
    results = []
    for rec in data.get("recordings", []):
        releases = rec.get("releases") or []
        release = releases[0] if releases else {}
        media = (release.get("media") or [{}])[0]
        results.append({
            "kind": "recording",
            "title": rec.get("title", ""),
            "artist": _artist_name(rec.get("artist-credit")),
            "album": release.get("title", ""),
            "year": (release.get("date") or "")[:4],
            "track": str((media.get("track") or [{}])[0].get("number", "")),
            "release_id": release.get("id", ""),
            "recording_id": rec.get("id", ""),
            "score": rec.get("score", 0),
            "tracks": [],
        })
    return results


def _parse_releases(data: dict) -> list[dict]:
    results = []
    for rel in data.get("releases", []):
        track_count = sum(m.get("track-count") or 0
                          for m in (rel.get("media") or []))
        results.append({
            "kind": "release",
            "title": "",
            "artist": _artist_name(rel.get("artist-credit")),
            "album": rel.get("title", ""),
            "year": (rel.get("date") or "")[:4],
            "track": "",
            "track_count": track_count,
            "release_id": rel.get("id", ""),
            "score": rel.get("score", 0),
            "tracks": [],
        })
    return results


def fetch_release_tracks(release_id: str) -> list[dict]:
    """Lista de faixas de um álbum: [{'number': '1', 'title': ...}, ...].
    Retorna [] se não der para buscar (nunca levanta exceção)."""
    if not release_id:
        return []
    try:
        data = _mb_get(f"release/{release_id}",
                       {"inc": "recordings+artist-credits"})
    except Exception:
        return []
    tracks = []
    for medium in data.get("media") or []:
        for track in medium.get("tracks") or []:
            recording = track.get("recording") or {}
            tracks.append({
                "number": str(track.get("number", "")),
                "title": track.get("title") or recording.get("title", ""),
                "artist": _artist_name(track.get("artist-credit")
                                       or recording.get("artist-credit")),
            })
    return tracks


def _run_attempts(attempts):
    """Executa tentativas (endpoint, query, parser) em cascata e devolve o
    primeiro resultado não vazio. Erro HTTP (query recusada, limite de
    taxa) relaxa para a próxima tentativa; erro de rede propaga na hora
    para a interface avisar sem ficar tentando à toa."""
    import requests
    seen, last_error = set(), None
    for endpoint, query, parser in attempts:
        if not query or (endpoint, query) in seen:
            continue
        if seen:
            time.sleep(_MB_INTERVAL)
        seen.add((endpoint, query))
        try:
            results = parser(_mb_get(endpoint, {"query": query,
                                                "limit": 10}))
        except requests.HTTPError as exc:
            last_error = exc
            continue
        if results:
            return results
    if last_error is not None:
        raise last_error
    return []


def _exact(field: str, value: str) -> str:
    return f'{field}:"{escape_lucene(value)}"' if value.strip() else ""


def _loose(field: str, value: str) -> str:
    return f"{field}:{escape_lucene(value)}" if value.strip() else ""


def _join(*parts: str) -> str:
    return " AND ".join(p for p in parts if p)


def search_musicbrainz_release(artist: str, album: str, limit: int = 10):
    """Busca o álbum (release) por artista+álbum, relaxando aos poucos.
    Retorna dicts com álbum, ano, release_id (para a capa) e, no primeiro
    resultado, a lista de faixas quando disponível."""
    artist, album = (artist or "").strip(), (album or "").strip()
    if not album and not artist:
        return []
    attempts = [
        ("release/", _join(_exact("release", album),
                           _exact("artist", artist)), _parse_releases),
        ("release/", _join(_loose("release", album),
                           _loose("artist", artist)), _parse_releases),
        ("release/", _exact("release", album), _parse_releases),
        ("release/", _loose("release", album), _parse_releases),
    ]
    results = _run_attempts(attempts)[:limit]
    if results and results[0].get("release_id"):
        time.sleep(_MB_INTERVAL)
        results[0]["tracks"] = fetch_release_tracks(results[0]["release_id"])
    return results


def search_musicbrainz(artist: str, title: str, album: str = "",
                       limit: int = 10, prefer_release: bool = False):
    """Busca no MusicBrainz em cascata, do mais exato ao mais relaxado.

    Antes era uma query única e exata (recording+artist+release): qualquer
    divergência — título com 'feat.', grafia, álbum recém-lançado ainda não
    cadastrado — zerava o resultado. Agora: query completa; sem álbum;
    título simplificado; sem aspas exatas; e, por fim, busca do álbum
    (release) por artista+álbum. Com prefer_release (várias faixas de um
    mesmo álbum selecionadas), a busca de álbum vem primeiro.
    """
    artist = (artist or "").strip()
    title = (title or "").strip()
    album = (album or "").strip()
    simple = _simplify_title(title)
    if not (artist or title or album):
        return []

    if prefer_release and artist and album:
        results = search_musicbrainz_release(artist, album, limit)
        if results:
            return results

    attempts = [
        # 1. Completa e exata.
        ("recording/", _join(_exact("recording", title),
                             _exact("artist", artist),
                             _exact("release", album)), _parse_recordings),
        # 2. Sem o álbum (pode ainda não estar cadastrado).
        ("recording/", _join(_exact("recording", title),
                             _exact("artist", artist)), _parse_recordings),
        # 3. Título sem participação (feat.).
        ("recording/", _join(_exact("recording", simple),
                             _exact("artist", artist)), _parse_recordings),
        # 4. Sem aspas exatas: palavras soltas.
        ("recording/", _join(_loose("recording", simple),
                             _loose("artist", artist)), _parse_recordings),
        # 5. Só o título simplificado.
        ("recording/", _exact("recording", simple), _parse_recordings),
        # 6. Artista + álbum, sem aspas.
        ("recording/", _join(_loose("artist", artist),
                             _loose("release", album)), _parse_recordings),
    ]
    results = _run_attempts(attempts)
    if results:
        return results[:limit]

    # 7. Último recurso: o álbum inteiro (release) por artista+álbum.
    if album:
        return search_musicbrainz_release(artist, album, limit)
    return []


def fetch_cover_art(release_id: str):
    """Busca a capa frontal no Cover Art Archive. Retorna (bytes, mime) ou None."""
    import requests
    if not release_id:
        return None
    response = requests.get(
        f"https://coverartarchive.org/release/{release_id}/front-500",
        headers={"User-Agent": USER_AGENT}, timeout=20)
    if response.status_code != 200:
        return None
    mime = response.headers.get("Content-Type", "image/jpeg").split(";")[0]
    return response.content, mime
