"""Testes do núcleo com arquivos de áudio sintéticos gerados pelo ffmpeg."""
import io
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sonictag import core  # noqa: E402

FORMATS = {
    "mp3": ["-codec:a", "libmp3lame", "-b:a", "64k"],
    "flac": ["-codec:a", "flac"],
    "ogg": ["-codec:a", "libvorbis", "-b:a", "64k"],
    "opus": ["-codec:a", "libopus", "-b:a", "64k"],
    "m4a": ["-codec:a", "aac", "-b:a", "64k"],
    "wav": ["-codec:a", "pcm_s16le"],
    "wma": ["-codec:a", "wmav2", "-b:a", "64k"],
}


def make_audio(dest: Path, fmt: str) -> Path:
    path = dest / f"teste.{fmt}"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
         "-i", "sine=frequency=440:duration=1", *FORMATS[fmt], str(path)],
        check=True)
    return path


def make_cover(color=(200, 30, 30), size=(300, 300)) -> bytes:
    img = Image.new("RGB", size, color)
    out = io.BytesIO()
    img.save(out, "JPEG")
    return out.getvalue()


@pytest.mark.parametrize("fmt", sorted(FORMATS))
def test_roundtrip_tags_e_capa(tmp_path, fmt):
    path = make_audio(tmp_path, fmt)
    track = core.read_track(path)
    track.set_tag("title", "Música de Teste")
    track.set_tag("artist", "Artista Exemplo")
    track.set_tag("album", "Álbum Exemplo")
    track.set_tag("album_artist", "Artista Exemplo")
    track.set_tag("year", "2026")
    track.set_tag("track", "3/10")
    track.set_tag("genre", "Rock")
    track.set_tag("composer", "Compositora")
    track.set_tag("comment", "um comentário")
    track.cover = make_cover()
    track.cover_mime = "image/jpeg"
    track.refresh_dirty()
    assert track.dirty
    core.save_track(track, id3_version=3)
    assert not track.dirty

    again = core.read_track(path)
    assert again.tags["title"] == "Música de Teste"
    assert again.tags["artist"] == "Artista Exemplo"
    assert again.tags["album"] == "Álbum Exemplo"
    assert again.tags["year"] == "2026"
    assert again.tags["genre"] == "Rock"
    assert again.cover is not None and len(again.cover) > 500
    assert again.duration > 0


def test_remover_capa_e_tags(tmp_path):
    path = make_audio(tmp_path, "mp3")
    track = core.read_track(path)
    track.set_tag("title", "X")
    track.cover = make_cover()
    track.refresh_dirty()
    core.save_track(track)
    track = core.read_track(path)
    track.set_tag("title", "")
    track.cover = None
    track.refresh_dirty()
    core.save_track(track)
    again = core.read_track(path)
    assert again.tags["title"] == ""
    assert again.cover is None


def test_id3_v24(tmp_path):
    path = make_audio(tmp_path, "mp3")
    track = core.read_track(path)
    track.set_tag("title", "Versão Quatro")
    core.save_track(track, id3_version=4)
    assert core.read_track(path).tags["title"] == "Versão Quatro"


def test_salvamento_atomico_preserva_original_em_erro(tmp_path):
    path = make_audio(tmp_path, "flac")
    original = path.read_bytes()
    track = core.read_track(path)
    track.set_tag("title", "Novo")
    track.cover = b"isto nao e uma imagem"
    track.refresh_dirty()
    # capa inválida não deve corromper: ou salva ou levanta SaveError
    try:
        core.save_track(track)
    except core.SaveError:
        assert path.read_bytes() == original
    # nenhum temporário esquecido na pasta
    assert not list(tmp_path.glob(".sonictag-*"))


def test_mascara_nome_para_tags():
    tags = core.tags_from_filename(
        "03 - Legião Urbana - Tempo Perdido.mp3",
        "%track% - %artist% - %title%")
    assert tags == {"track": "3", "artist": "Legião Urbana",
                    "title": "Tempo Perdido"}
    assert core.tags_from_filename("sem padrao.mp3",
                                   "%artist% - %title%") is None


def test_mascara_tags_para_nome(tmp_path):
    path = make_audio(tmp_path, "mp3")
    track = core.read_track(path)
    track.set_tag("track", "3")
    track.set_tag("artist", "AC/DC")
    track.set_tag("title", "Back In Black")
    name = core.filename_from_tags(track, "%track% - %artist% - %title%")
    assert name == "03 - AC-DC - Back In Black.mp3"


def test_renomear_com_colisao(tmp_path):
    tracks = []
    for i in range(2):
        path = tmp_path / f"musica{i}.mp3"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", "sine=frequency=440:duration=1",
             "-codec:a", "libmp3lame", str(path)], check=True)
        track = core.read_track(path)
        track.set_tag("title", "Mesmo Título")
        tracks.append(track)
    plan = core.plan_renames(tracks, "%title%")
    assert plan[0][2] is None
    assert plan[1][2] is not None  # colisão detectada
    done, errors = core.apply_renames(plan)
    assert done == 1 and not errors
    assert (tmp_path / "Mesmo Título.mp3").exists()


def test_auto_numeracao_e_ordem(tmp_path):
    tracks = []
    for i in range(3):
        path = make_audio(tmp_path, "flac").rename(tmp_path / f"f{i}.flac")
        tracks.append(core.read_track(path))
    for i, track in enumerate(reversed(tracks), 1):
        track.set_tag("track", str(i))
        core.save_track(track)
    assert core.read_track(tracks[2].path).tags["track"] == "1"
    assert core.read_track(tracks[0].path).tags["track"] == "3"


def test_utilitarios():
    assert core.transform_case("tempo perdido", "maiusculas") == "TEMPO PERDIDO"
    assert core.transform_case("TEMPO PERDIDO", "minusculas") == "tempo perdido"
    assert core.transform_case("faroeste caboclo", "titulo") == "Faroeste Caboclo"
    assert core.transform_case("coração de estudante", "titulo") == \
        "Coração de Estudante"
    assert core.fix_mojibake("MÃºsica") == "Música"
    assert core.fix_mojibake("Música") == "Música"


def test_redimensionar_capa():
    data, mime = core.resize_cover(make_cover(size=(1200, 800)), 600)
    assert mime == "image/jpeg"
    with Image.open(io.BytesIO(data)) as img:
        assert max(img.size) == 600


def test_exportar(tmp_path):
    path = make_audio(tmp_path, "mp3")
    track = core.read_track(path)
    track.set_tag("title", "Faixa Um")
    track.set_tag("artist", "Alguém")
    m3u = tmp_path / "lista.m3u8"
    csv_path = tmp_path / "lista.csv"
    core.export_m3u8([track], m3u)
    core.export_csv([track], csv_path)
    assert "Alguém - Faixa Um" in m3u.read_text(encoding="utf-8")
    assert "Faixa Um" in csv_path.read_text(encoding="utf-8-sig")


def test_scan_recursivo(tmp_path):
    sub = tmp_path / "sub"
    sub.mkdir()
    make_audio(tmp_path, "mp3")
    make_audio(sub, "flac")
    (tmp_path / "leia.txt").write_text("oi")
    found = list(core.scan_folder(tmp_path, recursive=True))
    assert len(found) == 2
