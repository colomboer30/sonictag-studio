"""Configurações do SonicTag Studio (persistidas via QSettings).

Sem dependência de interface: o dataclass é testável isoladamente e a
leitura/escrita aceita qualquer objeto com value()/setValue() no estilo
do QSettings.
"""
from __future__ import annotations

from dataclasses import dataclass, fields

THEMES = ("automatico", "claro", "escuro")
PLAYERS = ("automatico", "ffplay", "mpv", "vlc")
RIGORS = ("rigoroso", "equilibrado", "tolerante")


@dataclass
class AppSettings:
    tema: str = "automatico"
    id3_versao: int = 3                 # 3 = v2.3 (compatível), 4 = v2.4
    pasta_inicial: str = ""             # vazio = última/padrão do sistema
    lembrar_ultima_pasta: bool = True
    ultima_pasta: str = ""
    player: str = "automatico"          # automatico/ffplay/mpv/vlc
    idioma: str = "pt-BR"               # único idioma por enquanto
    # Aba "Ano Letivo" (projeto pessoal do criador: coletâneas e
    # Prêmio Legítimo).
    # Ligada por padrão para não esconder nada de quem já usa; quem só
    # quer um editor de tags comum pode desligar nas Configurações.
    mostrar_aba_projeto: bool = True
    # Verificador de qualidade
    verificador_rigor: str = "equilibrado"
    verificador_silencio_max_s: float = 3.0
    verificador_capa_min_px: int = 300

    def normalized(self) -> "AppSettings":
        if self.tema not in THEMES:
            self.tema = "automatico"
        self.id3_versao = 4 if int(self.id3_versao or 3) == 4 else 3
        if self.player not in PLAYERS:
            self.player = "automatico"
        if self.verificador_rigor not in RIGORS:
            self.verificador_rigor = "equilibrado"
        try:
            self.verificador_silencio_max_s = min(
                30.0, max(0.5, float(self.verificador_silencio_max_s)))
        except (TypeError, ValueError):
            self.verificador_silencio_max_s = 3.0
        try:
            self.verificador_capa_min_px = min(
                3000, max(0, int(self.verificador_capa_min_px)))
        except (TypeError, ValueError):
            self.verificador_capa_min_px = 300
        self.lembrar_ultima_pasta = bool(self.lembrar_ultima_pasta)
        self.mostrar_aba_projeto = bool(self.mostrar_aba_projeto)
        self.idioma = "pt-BR"
        return self

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def from_dict(cls, data: dict | None) -> "AppSettings":
        data = data or {}
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known}).normalized()


# Chaves no QSettings. A do tema é a mesma usada desde a v1.0
# ("tema/preferencia"), para não perder a escolha de quem já usa o app.
_KEYS = {
    "tema": "tema/preferencia",
    "id3_versao": "geral/id3_versao",
    "pasta_inicial": "geral/pasta_inicial",
    "lembrar_ultima_pasta": "geral/lembrar_ultima_pasta",
    "ultima_pasta": "geral/ultima_pasta",
    "player": "geral/player_externo",
    "idioma": "geral/idioma",
    "mostrar_aba_projeto": "geral/mostrar_aba_projeto",
    "verificador_rigor": "verificador/rigor",
    "verificador_silencio_max_s": "verificador/silencio_max_s",
    "verificador_capa_min_px": "verificador/capa_min_px",
}
_TYPES = {
    "id3_versao": int, "lembrar_ultima_pasta": bool,
    "mostrar_aba_projeto": bool,
    "verificador_silencio_max_s": float, "verificador_capa_min_px": int,
}


def load_settings(store) -> AppSettings:
    """Lê de um QSettings (ou compatível). Valor inválido vira padrão."""
    defaults = AppSettings()
    data = {}
    for name, key in _KEYS.items():
        try:
            value = store.value(key, getattr(defaults, name),
                                type=_TYPES.get(name, str))
        except Exception:
            try:
                value = store.value(key, getattr(defaults, name))
            except Exception:
                value = getattr(defaults, name)
        data[name] = value
    return AppSettings.from_dict(data)


def save_settings(store, settings: AppSettings) -> None:
    settings.normalized()
    for name, key in _KEYS.items():
        store.setValue(key, getattr(settings, name))
    sync = getattr(store, "sync", None)
    if callable(sync):
        sync()
