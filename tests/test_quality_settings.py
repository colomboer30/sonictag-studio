"""Testes do verificador de qualidade e das configurações (v1.1).

Áudios sintéticos gerados com ffmpeg: ruído rosa (parece música no
espectro) em FLAC de verdade, FLAC feito de fonte limitada (falso
lossless), MP3 320 real e falso, clipping, silêncio, tags com
propaganda, capa pequena e duplicatas.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sonictag import core, quality
from sonictag.settings import AppSettings, load_settings, save_settings

FFMPEG = shutil.which("ffmpeg")
needs_ffmpeg = pytest.mark.skipif(not FFMPEG, reason="ffmpeg ausente")


def run_ffmpeg(*args):
    subprocess.run([FFMPEG, "-v", "error", "-y", *args],
                   check=True, capture_output=True, timeout=60)


@pytest.fixture(scope="module")
def audios(tmp_path_factory):
    """Gera a bateria de arquivos sintéticos uma vez só."""
    if not FFMPEG:
        pytest.skip("ffmpeg ausente")
    folder = tmp_path_factory.mktemp("qualidade")
    base = folder / "base.flac"
    run_ffmpeg("-f", "lavfi",
               "-i", "anoisesrc=color=pink:duration=6:sample_rate=44100:"
                     "amplitude=0.7",
               "-c:a", "flac", str(base))
    files = {"flac_real": base}
    # Falso lossless: fonte cortada em 13 kHz regravada como FLAC.
    files["flac_falso"] = folder / "falso.flac"
    run_ffmpeg("-i", str(base), "-af", "lowpass=f=9000",
               "-c:a", "flac", str(files["flac_falso"]))
    # MP3 320 de verdade e falso 320 (de fonte cortada).
    files["mp3_320"] = folder / "real320.mp3"
    run_ffmpeg("-i", str(base), "-c:a", "libmp3lame", "-b:a", "320k",
               str(files["mp3_320"]))
    files["mp3_falso"] = folder / "falso320.mp3"
    run_ffmpeg("-i", str(base), "-af", "lowpass=f=9000",
               "-c:a", "libmp3lame", "-b:a", "320k",
               str(files["mp3_falso"]))
    # Clipping: volume estourado de propósito.
    files["clipping"] = folder / "estourado.flac"
    run_ffmpeg("-i", str(base), "-af", "volume=14dB",
               "-c:a", "flac", str(files["clipping"]))
    # Silêncio longo no início.
    files["silencio"] = folder / "silencio.flac"
    run_ffmpeg("-f", "lavfi", "-i",
               "anoisesrc=color=pink:duration=4:sample_rate=44100:"
               "amplitude=0.7",
               "-af", "adelay=6000|6000", "-c:a", "flac",
               str(files["silencio"]))
    # Duplicata do FLAC real com outro nome.
    files["duplicata"] = folder / "copia com outro nome.flac"
    shutil.copy(base, files["duplicata"])
    return files


@needs_ffmpeg
def test_flac_de_verdade_aprovado(audios):
    report = quality.analyze_file(audios["flac_real"])
    assert report.spectral_ok
    assert report.cutoff_hz >= 19500
    assert report.verdict == "aprovado", report.detail_text()


@needs_ffmpeg
def test_falso_flac_reprovado(audios):
    report = quality.analyze_file(audios["flac_falso"])
    assert report.cutoff_hz < 16500
    assert report.verdict == "reprovado"
    assert any(i.code == "falso_lossless" for i in report.issues)


@needs_ffmpeg
def test_mp3_320_real_e_falso(audios):
    real = quality.analyze_file(audios["mp3_320"])
    assert real.bitrate_kbps >= 300
    assert real.verdict == "aprovado", real.detail_text()
    falso = quality.analyze_file(audios["mp3_falso"])
    assert falso.bitrate_kbps >= 300
    assert falso.verdict == "reprovado"
    assert any(i.code == "falso_320" for i in falso.issues)


@needs_ffmpeg
def test_clipping_e_silencio(audios):
    estourado = quality.analyze_file(audios["clipping"])
    assert estourado.clipped_fraction > 0.005
    assert any(i.code == "clipping" for i in estourado.issues)
    assert estourado.verdict == "reprovado"
    silencio = quality.analyze_file(audios["silencio"])
    assert silencio.silence_start_s > 3.0
    assert any(i.code == "silencio_inicio" for i in silencio.issues)
    assert silencio.verdict in ("suspeito", "reprovado")


@needs_ffmpeg
def test_duplicatas(audios):
    reports = quality.analyze_many(
        [audios["flac_real"], audios["duplicata"], audios["mp3_320"]])
    by_name = {r.path.name: r for r in reports}
    assert any(i.code == "duplicata"
               for i in by_name["base.flac"].issues)
    assert any(i.code == "duplicata"
               for i in by_name["copia com outro nome.flac"].issues)


@needs_ffmpeg
def test_tags_com_propaganda_e_capa_pequena(audios, tmp_path):
    path = tmp_path / "suspeita.mp3"
    shutil.copy(audios["mp3_320"], path)
    track = core.read_track(path)
    track.set_tag("comment", "Baixe mais em www.musicasgratis-download.com")
    track.set_tag("encoded_by", "YouTube converter")
    from PIL import Image
    import io
    buffer = io.BytesIO()
    Image.new("RGB", (80, 80), (200, 30, 30)).save(buffer, "JPEG")
    track.cover = buffer.getvalue()
    track.cover_mime = "image/jpeg"
    track.refresh_dirty()
    core.save_track(track, id3_version=4)
    report = quality.analyze_file(path)
    codes = {i.code for i in report.issues}
    assert "tag_url" in codes or "tag_propaganda" in codes
    assert "capa_pequena" in codes
    assert report.verdict == "suspeito"


def test_sem_ffmpeg_degrada_com_aviso(audios, monkeypatch):
    monkeypatch.setattr(quality.shutil, "which", lambda _name: None)
    report = quality.analyze_file(audios["flac_real"])
    assert not report.spectral_ok
    assert any(i.code == "sem_ffmpeg" for i in report.issues)
    assert report.verdict == "suspeito"  # avisa, não reprova à toa


def test_fft_e_corte():
    import math
    # Seno de 1 kHz: a energia tem que concentrar na banda de 1 kHz.
    samples = [0.8 * math.sin(2 * math.pi * 1000 * i / 44100)
               for i in range(44100)]
    bands = quality.band_energies_db(samples)
    loudest = max(bands, key=lambda item: item[1])
    assert 500 <= loudest[0] <= 1500
    assert quality.estimate_origin(21000, "FLAC", 900).startswith("fonte completa")
    assert "128" in quality.estimate_origin(15000, "FLAC", 900)


# ------------------------------------------------------------ configurações
class FakeStore:
    def __init__(self):
        self.data = {}

    def value(self, key, default=None, type=None):
        value = self.data.get(key, default)
        if type is not None and value is not None:
            try:
                return type(value)
            except (TypeError, ValueError):
                return default
        return value

    def setValue(self, key, value):
        self.data[key] = value

    def sync(self):
        pass


def test_configuracoes_padrao_e_roundtrip():
    store = FakeStore()
    settings = load_settings(store)
    assert settings.tema == "automatico"
    assert settings.id3_versao == 3
    assert settings.mostrar_aba_projeto is True  # ligada por padrão
    settings.tema = "escuro"
    settings.id3_versao = 4
    settings.player = "mpv"
    settings.pasta_inicial = "/home/estevao/Música"
    settings.mostrar_aba_projeto = False
    settings.verificador_rigor = "rigoroso"
    settings.verificador_silencio_max_s = 5.0
    settings.verificador_capa_min_px = 500
    save_settings(store, settings)
    loaded = load_settings(store)
    assert loaded == settings
    # A chave do tema é a mesma das versões anteriores.
    assert store.data["tema/preferencia"] == "escuro"


def test_configuracoes_invalidas_viram_padrao():
    settings = AppSettings.from_dict({
        "tema": "roxo", "id3_versao": 9, "player": "winamp",
        "verificador_rigor": "paranoico",
        "verificador_silencio_max_s": "muito",
        "verificador_capa_min_px": -50, "desconhecido": 1})
    assert settings.tema == "automatico"
    assert settings.id3_versao == 3
    assert settings.player == "automatico"
    assert settings.verificador_rigor == "equilibrado"
    assert settings.verificador_silencio_max_s == 3.0
    assert settings.verificador_capa_min_px == 0  # clamp, não erro


# ------------------------------------------------------------ interface
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QApplication
    from sonictag.app import MainWindow, QualityReportDialog, SettingsDialog
    HAS_QT = True
except Exception:
    HAS_QT = False


@pytest.mark.skipif(not HAS_QT, reason="PyQt6 indisponível neste ambiente")
def test_dialogos_e_aba_projeto(tmp_path):
    QSettings.setPath(QSettings.Format.NativeFormat,
                      QSettings.Scope.UserScope, str(tmp_path))
    app = QApplication.instance() or QApplication([])
    QSettings("SonicTag", "SonicTag Studio").clear()
    window = MainWindow()
    window.show()
    app.processEvents()
    # Aba Ano Letivo visível por padrão; some ao desligar nas configurações.
    project_index = [window.editor_tabs.tabText(i)
                     for i in range(window.editor_tabs.count())].index("Ano Letivo")
    assert window.editor_tabs.isTabVisible(project_index)
    dialog = SettingsDialog(window, window.app_settings)
    assert dialog.project_check.isChecked()
    dialog.project_check.setChecked(False)
    dialog.theme_combo.setCurrentIndex(2)  # escuro
    values = dialog.values()
    assert values.mostrar_aba_projeto is False
    assert values.tema == "escuro"
    window.app_settings = values
    window._apply_project_tab_visibility()
    assert not window.editor_tabs.isTabVisible(project_index)
    # Relatório do verificador monta com selos.
    report = quality.QualityReport(path=Path("musica.flac"), fmt="FLAC",
                                   bitrate_kbps=900, cutoff_hz=14000)
    report.add("grave", "falso_lossless", "Falso FLAC de teste.")
    report.finish()
    assert report.verdict == "reprovado"
    report_dialog = QualityReportDialog(window, [report])
    assert report_dialog.table.item(0, 1).text() == "REPROVADO"
    window.close()
    app.processEvents()


@pytest.mark.skipif(not HAS_QT, reason="PyQt6 indisponível neste ambiente")
def test_toolbar_botoes_sempre_visiveis(tmp_path):
    """Regressão 26/12/2026: Qualidade/Configurações sumiam no
    overflow da toolbar (hint de ~1726px). Em 1100/900/800/700px
    nenhum botão pode ficar escondido."""
    from PyQt6.QtWidgets import QToolBar
    QSettings.setPath(QSettings.Format.NativeFormat,
                      QSettings.Scope.UserScope, str(tmp_path))
    app = QApplication.instance() or QApplication([])
    QSettings("SonicTag", "SonicTag Studio").clear()
    window = MainWindow()
    window.setMaximumSize(4000, 3000)  # tela offscreen é 800px
    window.show()
    toolbar = window.findChild(QToolBar)
    for width, height in [(1100, 700), (900, 600), (800, 600), (700, 560)]:
        window.resize(width, height)
        app.processEvents()
        window._adapt_toolbar()
        app.processEvents()
        hidden = [a.text() for a in toolbar.actions()
                  if toolbar.widgetForAction(a) is not None
                  and not toolbar.widgetForAction(a).isVisible()]
        assert hidden == [], f"{width}px escondeu {hidden}"
        for action in (window.quality_action, window.settings_action):
            button = toolbar.widgetForAction(action)
            assert button.isVisible()
            assert button.geometry().right() <= width
    # Atalhos mantidos.
    assert window.quality_action.shortcut().toString() == "Ctrl+Shift+Q"
    assert window.settings_action.shortcut().toString() == "Ctrl+,"
    window.close()
    app.processEvents()


@pytest.mark.skipif(not HAS_QT, reason="PyQt6 indisponível neste ambiente")
def test_configuracoes_janela_correta(tmp_path):
    """Configurações: conteúdo rolável, botões sempre visíveis,
    mesmo em janela pequena."""
    QSettings.setPath(QSettings.Format.NativeFormat,
                      QSettings.Scope.UserScope, str(tmp_path))
    app = QApplication.instance() or QApplication([])
    QSettings("SonicTag", "SonicTag Studio").clear()
    window = MainWindow()
    window.show()
    app.processEvents()
    dialog = SettingsDialog(window, window.app_settings)
    dialog.resize(460, 460)
    dialog.show()
    app.processEvents()
    assert dialog.scroll_area.verticalScrollBar().maximum() > 0
    buttons = dialog.buttons.geometry()
    assert buttons.bottom() <= dialog.height()
    assert buttons.top() > 0
    dialog.close()
    window.close()
    app.processEvents()
