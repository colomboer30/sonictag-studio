"""Testes da expansão de tags (v1.1): campos avançados, estrelas
compatíveis com o Rufin (FMPS_RATING/POPM), valores múltiplos, campos
do projeto e a regra de ouro — nunca apagar tag desconhecida."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sonictag import core  # noqa: E402
from test_core import make_audio, make_cover  # noqa: E402

AVANCADOS = {
    "subtitle": "Versão Acústica",
    "isrc": "BRXXX2600001",
    "bpm": "128",
    "musical_key": "8A",
    "grouping": "Coletâneas",
    "mood": "Calmo",
    "label": "Gravadora Exemplo",
    "catalog_number": "CAT-001",
    "barcode": "7891234567890",
    "release_type": "album",
    "release_country": "BR",
    "original_date": "1999-05-01",
    "artist_sort": "Exemplo, Artista",
    "album_artist_sort": "Exemplo, Artista do Álbum",
    "album_sort": "Álbum Exemplo (ordenação)",
    "title_sort": "Música de Teste (ordenação)",
    "mb_recording_id": "11111111-2222-3333-4444-555555555555",
    "mb_release_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
    "mb_artist_id": "12345678-1234-1234-1234-123456789abc",
    "mb_release_group_id": "fedcba98-7654-4321-4321-cba987654321",
    "replaygain_track_gain": "-7.50 dB",
    "replaygain_track_peak": "0.987654",
    "replaygain_album_gain": "-8.25 dB",
    "replaygain_album_peak": "0.999000",
    "language": "por",
    "arranger": "Arranjadora Um; Arranjador Dois",
    "producer": "Produtora Exemplo",
    "lyricist": "Letrista Exemplo",
    "conductor": "Maestro Exemplo",
    "publisher": "Editora Exemplo",
    "copyright": "2026 Editora Exemplo",
    "encoded_by": "SonicTag Studio",
    "synced_lyrics": "[00:01.00] Primeira linha\n[00:03.50] Segunda linha",
}
PROJETO = {
    "coletanea_codigo": "[AL26.1]",
    "coletanea_periodo": "2026-T1",
    "oscar_medalhas": "Melhor Música 2026; Top 20",
}


def preencher(track, campos):
    for name, value in campos.items():
        track.set_tag(name, value)


@pytest.mark.parametrize("fmt", ["mp3", "flac", "m4a", "ogg", "wma"])
def test_roundtrip_campos_avancados_e_projeto(tmp_path, fmt):
    path = make_audio(tmp_path, fmt)
    track = core.read_track(path)
    preencher(track, AVANCADOS)
    preencher(track, PROJETO)
    track.set_tag("title", "Música de Teste")
    track.set_tag("artist", "Artista Um; Artista Dois")
    track.set_tag("genre", "Rock; MPB")
    track.set_tag("composer", "Compositora Um; Compositor Dois")
    track.set_tag("track", "3/10")
    track.set_tag("disc", "1/2")
    core.save_track(track, id3_version=4)

    again = core.read_track(path)
    for name, value in {**AVANCADOS, **PROJETO}.items():
        assert again.tags[name] == value, f"{fmt}: {name}"
    assert again.tags["artist"] == "Artista Um; Artista Dois"
    assert again.tags["genre"] == "Rock; MPB"
    assert again.tags["composer"] == "Compositora Um; Compositor Dois"
    assert again.tags["track"] == "3/10"
    assert again.tags["disc"] == "1/2"


def test_valores_multiplos_sao_multiplos_de_verdade(tmp_path):
    # FLAC: chave repetida. MP3 v2.4: vários valores no mesmo frame.
    from mutagen.flac import FLAC
    from mutagen.mp3 import MP3

    flac = make_audio(tmp_path, "flac")
    track = core.read_track(flac)
    track.set_tag("artist", "Um; Dois; Três")
    core.save_track(track)
    assert FLAC(flac).tags["ARTIST"] == ["Um", "Dois", "Três"]

    mp3 = make_audio(tmp_path, "mp3")
    track = core.read_track(mp3)
    track.set_tag("artist", "Um; Dois")
    core.save_track(track, id3_version=4)
    assert list(MP3(mp3).tags["TPE1"].text) == ["Um", "Dois"]


@pytest.mark.parametrize("fmt", ["mp3", "flac", "m4a", "ogg", "wma"])
@pytest.mark.parametrize("stars", [1, 3, 5])
def test_estrelas_ida_e_volta(tmp_path, fmt, stars):
    path = make_audio(tmp_path, fmt)
    track = core.read_track(path)
    track.set_tag("rating", str(stars))
    core.save_track(track, id3_version=4)
    assert core.read_track(path).tags["rating"] == str(stars)
    # Limpar a avaliação remove as tags de estrela.
    track = core.read_track(path)
    track.set_tag("rating", "")
    core.save_track(track, id3_version=4)
    assert core.read_track(path).tags["rating"] == ""


def test_estrelas_formato_rufin_mp3(tmp_path):
    # O Rufin grava FMPS_RATING (0.0–1.0) e POPM no ID3; o SonicTag
    # grava os dois, nos mesmos lugares, para o Rufin ler de volta.
    from mutagen.mp3 import MP3

    path = make_audio(tmp_path, "mp3")
    track = core.read_track(path)
    track.set_tag("rating", "4")
    core.save_track(track, id3_version=4)
    tags = MP3(path).tags
    fmps = [f for f in tags.getall("TXXX") if f.desc == "FMPS_RATING"]
    assert fmps and fmps[0].text[0] == "0.8"
    popm = tags.getall("POPM")
    assert popm and popm[0].rating == 196  # 4 estrelas na escala WMP


def test_estrelas_formato_rufin_flac_e_rating_existente(tmp_path):
    from mutagen.flac import FLAC

    path = make_audio(tmp_path, "flac")
    audio = FLAC(path)
    audio["RATING"] = ["60"]  # escala 0–100 de outro programa
    audio.save()
    track = core.read_track(path)
    assert track.tags["rating"] == "3"  # 60/100 = 3 estrelas
    track.set_tag("rating", "5")
    core.save_track(track)
    tags = FLAC(path).tags
    assert tags["FMPS_RATING"] == ["1.0"]
    assert tags["RATING"] == ["100"]  # escala antiga mantida


def test_preserva_tag_desconhecida_mp3(tmp_path):
    from mutagen.id3 import COMM, TXXX, APIC
    from mutagen.mp3 import MP3

    path = make_audio(tmp_path, "mp3")
    audio = MP3(path)
    if audio.tags is None:
        audio.add_tags()
    audio.tags.add(TXXX(encoding=3, desc="CAMPO_EXOTICO", text="não apague"))
    audio.tags.add(COMM(encoding=3, lang="eng", desc="nota", text="keep me"))
    audio.tags.add(APIC(encoding=3, mime="image/jpeg", type=4,
                        desc="Contracapa", data=make_cover((10, 10, 200))))
    audio.save(v2_version=4)

    track = core.read_track(path)
    track.set_tag("title", "Título Novo")
    track.cover = make_cover()
    track.cover_mime = "image/jpeg"
    track.refresh_dirty()
    core.save_track(track, id3_version=4)

    tags = MP3(path).tags
    exotico = [f for f in tags.getall("TXXX") if f.desc == "CAMPO_EXOTICO"]
    assert exotico and exotico[0].text[0] == "não apague"
    comentarios = {(f.lang, f.desc): f.text[0] for f in tags.getall("COMM")}
    assert comentarios[("eng", "nota")] == "keep me"
    tipos = sorted(f.type for f in tags.getall("APIC"))
    assert tipos == [3, 4]  # capa nova + contracapa preservada
    assert core.read_track(path).tags["title"] == "Título Novo"


def test_preserva_tag_desconhecida_flac_e_m4a(tmp_path):
    from mutagen.flac import FLAC
    from mutagen.mp4 import MP4

    flac = make_audio(tmp_path, "flac")
    audio = FLAC(flac)
    audio["CAMPO_EXOTICO"] = ["não apague"]
    audio["DATE"] = ["2026-12-25"]  # data completa: ano não muda, fica
    audio.save()
    track = core.read_track(flac)
    assert track.tags["year"] == "2026"
    track.set_tag("title", "Novo")
    core.save_track(track)
    tags = FLAC(flac).tags
    assert tags["CAMPO_EXOTICO"] == ["não apague"]
    assert tags["DATE"] == ["2026-12-25"]

    m4a = make_audio(tmp_path, "m4a")
    audio = MP4(m4a)
    if audio.tags is None:
        audio.add_tags()
    audio.tags["----:com.exemplo:CAMPO"] = [b"nao apague"]
    audio.save()
    track = core.read_track(m4a)
    track.set_tag("title", "Novo")
    core.save_track(track)
    assert MP4(m4a).tags["----:com.exemplo:CAMPO"] == [b"nao apague"]


def test_campo_limpo_e_removido_sem_tocar_nos_outros(tmp_path):
    path = make_audio(tmp_path, "flac")
    track = core.read_track(path)
    preencher(track, {"mood": "Calmo", "label": "Gravadora", "title": "X"})
    core.save_track(track)
    track = core.read_track(path)
    track.set_tag("mood", "")
    core.save_track(track)
    again = core.read_track(path)
    assert again.tags["mood"] == ""
    assert again.tags["label"] == "Gravadora"
    assert again.tags["title"] == "X"


def test_conversoes_de_estrelas_e_lrc():
    assert core.fmps_to_stars("0.8") == 4
    assert core.fmps_to_stars("1.0") == 5
    assert core.fmps_to_stars("lixo") == 0
    assert core.popm_to_stars(255) == 5
    assert core.popm_to_stars(196) == 4
    assert core.popm_to_stars(0) == 0
    entradas = core.lrc_to_sylt("[00:01.00] Um\nsem tempo\n[01:02.345] Dois")
    assert entradas == [("Um", 1000), ("Dois", 62345)]
    assert core.sylt_to_lrc(entradas) == "[00:01.00] Um\n[01:02.34] Dois"
