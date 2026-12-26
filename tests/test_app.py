"""Testes headless da interface: dimensionamento da janela e player.

Rodam sem tela (QT_QPA_PLATFORM=offscreen). Se o PyQt6 não puder ser
importado neste ambiente (ex.: falta libEGL), os testes são pulados —
o núcleo continua coberto por test_core.py.
"""
import os
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from PyQt6.QtCore import QEvent, QSettings, Qt
    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import QApplication
    from sonictag.app import (
        THEMES, MainWindow, MusicBrainzDialog, _icon_pixmap, make_icon,
        system_theme_name,
    )
    from sonictag.core import Track
except Exception as exc:  # pragma: no cover - ambiente sem GUI
    pytest.skip(f"PyQt6 indisponível neste ambiente: {exc}",
                allow_module_level=True)


@pytest.fixture(scope="module")
def qapp(tmp_path_factory):
    # Config isolada: tamanho salvo de outra sessão não interfere.
    config_dir = tmp_path_factory.mktemp("config")
    QSettings.setPath(QSettings.Format.NativeFormat,
                      QSettings.Scope.UserScope, str(config_dir))
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture()
def window(qapp):
    QSettings("SonicTag", "SonicTag Studio").clear()
    win = MainWindow()
    win.show()
    qapp.processEvents()
    yield win
    win.close()
    qapp.processEvents()


def test_janela_inicial_respeita_limites(window, qapp):
    """Regressão: a janela nascia maior que a tela (atrás da barra de
    tarefas) porque a altura mínima dos widgets passava de 900px."""
    geo = qapp.primaryScreen().availableGeometry()
    assert window.width() <= 1100
    assert window.height() <= 700
    assert window.width() <= geo.width()
    assert window.height() <= geo.height()
    # Posição também dentro da área útil.
    assert window.x() >= geo.x()
    assert window.y() >= geo.y()
    assert window.x() + window.width() <= geo.x() + geo.width()
    assert window.y() + window.height() <= geo.y() + geo.height()
    # E a janela consegue encolher bem abaixo do tamanho inicial.
    assert window.minimumSizeHint().height() < 500
    assert window.maximumSize().width() <= geo.width()
    assert window.maximumSize().height() <= geo.height()


def test_sem_qtmultimedia_nem_processo_ao_abrir(window):
    # Regressão do travamento do sistema inteiro: nada de backend de
    # áudio dentro do app, e nenhum processo de reprodução ao abrir.
    assert window._proc is None
    assert "PyQt6.QtMultimedia" not in sys.modules


def test_play_arquivo_inexistente_nao_trava(window, tmp_path):
    track = Track(path=tmp_path / "sumiu.mp3")
    window._play_track(track)  # não pode lançar exceção
    assert "não foi encontrado" in window.statusBar().currentMessage()


def test_play_arquivo_invalido_nao_trava(window, qapp, tmp_path):
    path = tmp_path / "quebrado.mp3"
    path.write_bytes(b"isto nao e audio de verdade" * 50)
    track = Track(path=path)
    window._play_track(track)  # não pode lançar exceção nem bloquear
    # Dá tempo para o backend responder (erro assíncrono) sem travar.
    deadline = time.time() + 5
    while time.time() < deadline:
        qapp.processEvents()
        if "Não consegui tocar" in window.statusBar().currentMessage():
            break
        time.sleep(0.05)
    # O processo externo reporta o erro de forma amigável, ou (ambiente
    # sem ffplay/mpv/vlc) o app avisa o que instalar — nunca exceção,
    # nunca travamento.
    message = window.statusBar().currentMessage()
    assert ("Não consegui tocar" in message
            or "Nenhum tocador externo" in message)
    assert window._proc is None


def test_musicbrainz_sem_resultado_explica_e_permite_editar(window):
    # Regressão de 21/12/2026: álbum deste ano veio "0 informações",
    # sem explicação. Agora a janela explica e mantém os termos
    # editáveis para buscar de novo.
    dialog = MusicBrainzDialog(window, "Artista", "Música", "Álbum Novo",
                               prefer_release=True)
    dialog._results([], "")
    message = dialog.status.text()
    assert "ainda não" in message
    assert "MusicBrainz" in message
    assert dialog.artist_edit.isEnabled()
    assert dialog.album_edit.isEnabled()
    assert dialog.search_btn.isEnabled()
    # Erro de rede também vira aviso amigável, não exceção.
    dialog._results([], "Não consegui falar com o MusicBrainz agora.")
    assert "Não consegui falar" in dialog.status.text()
    dialog.close()


def test_tema_claro_escuro_e_automatico(window, qapp):
    # Pedido de 21/12/2026: tema claro acompanhando o sistema, com
    # opção manual. Trocar não pode quebrar os limites da janela.
    geo = qapp.primaryScreen().availableGeometry()
    for preference, expected in (("claro", "claro"), ("escuro", "escuro")):
        window.apply_theme(preference)
        qapp.processEvents()
        assert window.theme_name == expected
        assert THEMES[expected]["bg"] in qapp.styleSheet()
        assert window.width() <= min(1100, geo.width())
        assert window.height() <= min(700, geo.height())
        assert window.minimumSizeHint().height() < 500
        # A escolha fica lembrada para a próxima abertura.
        saved = QSettings("SonicTag", "SonicTag Studio").value(
            "tema/preferencia")
        assert saved == preference
    window.apply_theme("automatico")
    assert window.theme_name == system_theme_name()
    # O seletor na barra de status reflete a preferência.
    assert window.theme_combo.currentText() == "Automático"
    window.theme_combo.setCurrentIndex(1)  # Claro, pelo seletor
    qapp.processEvents()
    assert window.theme_name == "claro"


def _cores_do_icone(icon, mode):
    pixmap = icon.pixmap(48, 48, mode)
    image = pixmap.toImage()
    cores = set()
    for x in range(image.width()):
        for y in range(image.height()):
            cor = image.pixelColor(x, y)
            if cor.alpha() > 200:
                cores.add(cor.name())
    return cores


def test_icones_desenhados_mudam_de_cor_com_o_tema(window):
    # Sem emoji: ações da toolbar têm texto limpo e ícone desenhado,
    # cuja cor muda no hover/ativo (âmbar) e acompanha o tema.
    textos = [a.text() for a in window.findChildren(type(window.save_action))]
    assert "Salvar" in textos and "Abrir" in textos
    assert "Qualidade" in textos and "Config." in textos
    assert all(all(ord(c) < 0x2100 for c in t) for t in textos)
    assert not window.save_action.icon().isNull()
    for tema in ("escuro", "claro"):
        icon = make_icon("pasta", THEMES[tema])
        normal = _cores_do_icone(icon, QIcon.Mode.Normal)
        ativo = _cores_do_icone(icon, QIcon.Mode.Active)
        assert THEMES[tema]["icon"] in normal
        assert THEMES[tema]["icon_accent"] in ativo
        assert normal != ativo
    # Botão de tocar: só ícone (sem texto), alterna tocar/pausar.
    assert window.play_btn.text() == ""
    assert not window.play_btn.icon().isNull()
    window._set_play_icon(True)
    assert window._playing is True
    window._set_play_icon(False)
    assert window._playing is False
    # Todos os desenhos geram pixmap com conteúdo visível.
    for nome in ("pasta", "salvar", "desfazer", "refazer", "etiqueta",
                 "lapis", "numerar", "ajustes", "globo", "exportar",
                 "subir", "descer", "tocar", "pausar", "anterior",
                 "proxima", "mais", "lixeira", "expandir", "confere",
                 "sol", "lua", "automatico"):
        pixmap = _icon_pixmap(nome, "#e8a83e")
        assert not pixmap.isNull(), nome
        assert _cores_do_icone(
            make_icon(nome, THEMES["escuro"]), QIcon.Mode.Normal), nome


def test_icone_do_botao_fica_ambar_no_hover(window):
    window.apply_theme("claro")
    assert THEMES["claro"]["icon"] in _cores_do_icone(
        window.up_btn.icon(), QIcon.Mode.Normal)
    window.eventFilter(window.up_btn, QEvent(QEvent.Type.Enter))
    assert THEMES["claro"]["icon_accent"] in _cores_do_icone(
        window.up_btn.icon(), QIcon.Mode.Normal)
    window.eventFilter(window.up_btn, QEvent(QEvent.Type.Leave))
    assert THEMES["claro"]["icon"] in _cores_do_icone(
        window.up_btn.icon(), QIcon.Mode.Normal)


def test_editor_expandido_abas_campos_e_estrelas(window, qapp, tmp_path):
    # v1.1: editor em abas Básico/Avançado/Ano Letivo, com todos os campos
    # canônicos e seletor de estrelas desenhado (sem emoji).
    from sonictag.core import ALL_FIELDS

    abas = [window.editor_tabs.tabText(i)
            for i in range(window.editor_tabs.count())]
    assert abas == ["Básico", "Avançado", "Ano Letivo"]
    # Todo campo de linha está no editor; letra/letra sincronizada e
    # estrelas têm widgets próprios.
    esperados = set(ALL_FIELDS) - {"lyrics", "synced_lyrics", "rating"}
    assert set(window.field_edits) == esperados
    assert len(window.star_buttons) == 5
    assert all(b.text() == "" for b in window.star_buttons)

    # Selecionar uma faixa sincroniza campos e estrelas; clicar numa
    # estrela marca a faixa como alterada, clicar de novo limpa.
    track = Track(path=tmp_path / "musica.mp3")
    track.set_tag("title", "Teste")
    track.set_tag("rating", "4")
    track.set_tag("coletanea_codigo", "[AL26.1] A Forja")
    track.mark_saved()
    window.tracks = [track]
    window.table.setRowCount(0)
    window._refresh_table(keep_selection=False)
    window.table.selectRow(0)
    qapp.processEvents()
    assert window.field_edits["title"].text() == "Teste"
    assert window.field_edits["coletanea_codigo"].text() == "[AL26.1] A Forja"
    assert window._rating_value == 4
    assert window.rating_label.text() == "4 de 5"
    window._rating_clicked(4)  # mesma estrela: limpa
    assert track.tags["rating"] == ""
    assert track.dirty
    window._rating_clicked(5)
    assert track.tags["rating"] == "5"
    # Janela continua cabendo na tela com o editor expandido.
    assert window.minimumSizeHint().height() < 500
    track.mark_saved()  # senão o fechamento pede confirmação e trava
