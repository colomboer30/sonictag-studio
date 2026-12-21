"""Testes da busca MusicBrainz com respostas simuladas (sem rede).

Regressão de 21/12/2026: álbum deste ano retornou "0 informações" porque
a query era única e exata. A busca agora é em cascata.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sonictag import core  # noqa: E402


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.headers = {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise FakeHTTPError(f"HTTP {self.status_code}")


class FakeHTTPError(Exception):
    pass


class FakeRequests:
    """Substituto do módulo requests: registra chamadas e responde
    conforme o roteiro (função url, params -> payload ou exceção)."""

    HTTPError = FakeHTTPError

    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        outcome = self.handler(url, params or {})
        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, tuple):
            return FakeResponse(outcome[0], outcome[1])
        return FakeResponse(outcome)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(core.time, "sleep", lambda *_: None)


def install(monkeypatch, handler):
    fake = FakeRequests(handler)
    monkeypatch.setitem(sys.modules, "requests", fake)
    return fake


def recording(title="Música", artist="Artista", album="Álbum Novo",
              year="2026", release_id="rel-1"):
    return {"recordings": [{
        "title": title, "score": 100,
        "artist-credit": [{"name": artist, "joinphrase": ""}],
        "releases": [{"id": release_id, "title": album,
                      "date": f"{year}-01-10",
                      "media": [{"track": [{"number": "1"}]}]}],
    }]}


def test_query_completa_vazia_cai_para_fallback(monkeypatch):
    def handler(url, params):
        query = params["query"]
        # A query completa (com release) não acha; sem o álbum, acha.
        if "release:" in query:
            return {"recordings": []}
        return recording()

    fake = install(monkeypatch, handler)
    results = core.search_musicbrainz("Artista", "Música", "Álbum Novo")
    assert len(results) == 1
    assert results[0]["album"] == "Álbum Novo"
    assert len(fake.calls) >= 2
    assert "release:" in fake.calls[0][1]["query"]
    assert "release:" not in fake.calls[1][1]["query"]


def test_titulo_com_feat_relaxa(monkeypatch):
    def handler(url, params):
        if "feat" in params["query"]:
            return {"recordings": []}
        return recording(title="Música")

    fake = install(monkeypatch, handler)
    results = core.search_musicbrainz("Artista", "Música (feat. Outro)",
                                      "Álbum Novo")
    assert results and results[0]["title"] == "Música"
    assert any("feat" not in c[1]["query"] for c in fake.calls)


def test_caracteres_especiais_escapados(monkeypatch):
    fake = install(monkeypatch, lambda url, params: recording())
    core.search_musicbrainz('A (B) "C"', "Música + Nova: Ao/Vivo?",
                            "Álbum [Deluxe]")
    query = fake.calls[0][1]["query"]
    for escaped in (r"\(", r"\)", r'\"', r"\+", r"\:", r"\/", r"\?",
                    r"\[", r"\]"):
        assert escaped in query, query
    # As únicas aspas sem escape são as delimitadoras dos termos exatos.
    assert query.count('"') - query.count(r'\"') == 6


def test_busca_release_retorna_album_ano_capa_e_faixas(monkeypatch):
    def handler(url, params):
        if url.endswith("/release/"):
            return {"releases": [{
                "id": "rel-9", "title": "Álbum Novo", "date": "2026-02-01",
                "score": 100,
                "artist-credit": [{"name": "Artista", "joinphrase": ""}],
                "media": [{"track-count": 2}],
            }]}
        if url.endswith("/release/rel-9"):
            return {"media": [{"tracks": [
                {"number": "1", "title": "Primeira",
                 "artist-credit": [{"name": "Artista", "joinphrase": ""}]},
                {"number": "2", "title": "Segunda",
                 "artist-credit": [{"name": "Artista", "joinphrase": ""}]},
            ]}]}
        return {"recordings": []}

    install(monkeypatch, handler)
    results = core.search_musicbrainz_release("Artista", "Álbum Novo")
    assert len(results) == 1
    result = results[0]
    assert result["kind"] == "release"
    assert result["album"] == "Álbum Novo"
    assert result["year"] == "2026"
    assert result["release_id"] == "rel-9"  # é o que alimenta a capa
    assert [t["title"] for t in result["tracks"]] == ["Primeira", "Segunda"]


def test_prefer_release_busca_album_primeiro(monkeypatch):
    def handler(url, params):
        if url.endswith("/release/"):
            return {"releases": [{
                "id": "rel-9", "title": "Álbum Novo", "date": "2026-02-01",
                "score": 100,
                "artist-credit": [{"name": "Artista", "joinphrase": ""}],
                "media": [{"track-count": 10}],
            }]}
        return {"media": [{"tracks": []}]}

    fake = install(monkeypatch, handler)
    results = core.search_musicbrainz("Artista", "Música", "Álbum Novo",
                                      prefer_release=True)
    assert results and results[0]["kind"] == "release"
    assert fake.calls[0][0].endswith("/release/")


def test_nada_encontrado_retorna_vazio_sem_excecao(monkeypatch):
    install(monkeypatch, lambda url, params: {"recordings": [],
                                              "releases": []})
    assert core.search_musicbrainz("Artista", "Música", "Álbum Novo") == []


def test_erro_http_relaxa_e_erro_de_rede_propaga(monkeypatch):
    def handler(url, params):
        if "release:" in params["query"]:
            return ({"error": "query inválida"}, 400)
        return recording()

    install(monkeypatch, handler)
    assert core.search_musicbrainz("Artista", "Música", "Álbum Novo")

    def offline(url, params):
        return ConnectionError("sem rede")

    install(monkeypatch, offline)
    with pytest.raises(ConnectionError):
        core.search_musicbrainz("Artista", "Música", "Álbum Novo")
