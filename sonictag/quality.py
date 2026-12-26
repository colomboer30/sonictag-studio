"""Verificador de qualidade de arquivos de música.

Para conferir faixas vindas de amigos antes de entrarem no acervo, no
padrão do dono do projeto: só origem boa (CD ripado ou compra oficial).
Conversor que pega áudio já comprimido e regrava como "320" ou FLAC não
cria qualidade — mas deixa uma assinatura: as frequências altas somem
num corte seco, porque a fonte não as tinha. É isso que a análise
espectral procura, junto de clipping, silêncio, tags com propaganda e
duplicatas.

Sem interface gráfica e sem numpy: a decodificação é feita pelo ffmpeg
num processo isolado (se ele faltar, a análise degrada com aviso, sem
quebrar) e a FFT é calculada em Python puro sobre janelas amostradas.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
import shutil
import struct
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import core

LOSSLESS = {"FLAC", "WAV", "WAVE", "ALAC"}
# Rigor -> (corte abaixo do qual lossless é reprovado, corte suspeito,
# fração de amostras clipadas que reprova)
_RIGOR = {
    "rigoroso": (17500, 19500, 0.001),
    "equilibrado": (16500, 18500, 0.005),
    "tolerante": (15000, 17500, 0.02),
}

_URL_RE = re.compile(r"(https?://|www\.)[^\s]+", re.IGNORECASE)
_DOMAIN_RE = re.compile(
    r"\b[a-z0-9-]+\.(com|net|org|info|xyz|top|club|site|online|io|me|br)\b",
    re.IGNORECASE)
_SPAM_WORDS = (
    "download", "baixar", "torrent", "ripado por", "ripped by", "rip by",
    "encoded by", "free mp3", "mp3 gratis", "mp3 grátis", "youtube",
    "conversor", "converter", "y2mate", "savefrom", "snappea",
)
_TAG_FIELDS_CHECK = (
    "comment", "encoded_by", "publisher", "copyright", "composer",
    "artist", "album", "title", "genre", "label", "grouping",
)


@dataclass
class Issue:
    severity: str          # "grave" | "atencao" | "info"
    code: str
    message: str


@dataclass
class QualityReport:
    path: Path
    verdict: str = "aprovado"      # aprovado | suspeito | reprovado
    issues: list = field(default_factory=list)
    fmt: str = ""
    bitrate_kbps: int = 0
    sample_rate: int = 0
    channels: int = 0
    duration: float = 0.0
    cutoff_hz: int | None = None
    estimated_origin: str = ""
    peak_db: float | None = None
    clipped_fraction: float = 0.0
    silence_start_s: float = 0.0
    silence_end_s: float = 0.0
    cover_size: tuple | None = None
    audio_hash: str = ""
    fingerprint: tuple = ()
    spectral_ok: bool = False

    def add(self, severity, code, message):
        self.issues.append(Issue(severity, code, message))

    def finish(self):
        if any(i.severity == "grave" for i in self.issues):
            self.verdict = "reprovado"
        elif any(i.severity == "atencao" for i in self.issues):
            self.verdict = "suspeito"
        else:
            self.verdict = "aprovado"
        return self

    @property
    def summary(self) -> str:
        graves = [i.message for i in self.issues if i.severity == "grave"]
        atencao = [i.message for i in self.issues if i.severity == "atencao"]
        chosen = graves or atencao
        if chosen:
            extra = f" (+{len(chosen) - 1} outra(s))" if len(chosen) > 1 else ""
            return chosen[0] + extra
        return "Nenhum problema encontrado."

    def detail_text(self) -> str:
        lines = [f"{self.path.name} — {self.verdict.upper()}"]
        info = [self.fmt or "?"]
        if self.bitrate_kbps:
            info.append(f"{self.bitrate_kbps} kbps")
        if self.sample_rate:
            info.append(f"{self.sample_rate / 1000:.1f} kHz".replace(".0", ""))
        if self.channels:
            info.append(f"{self.channels} canal(is)")
        if self.duration:
            minutes, seconds = divmod(int(round(self.duration)), 60)
            info.append(f"{minutes}:{seconds:02d}")
        lines.append(" · ".join(info))
        if self.cutoff_hz:
            lines.append(f"Corte de frequências altas: ~{self.cutoff_hz / 1000:.1f} kHz")
        if self.estimated_origin:
            lines.append(f"Origem provável: {self.estimated_origin}")
        if self.cover_size:
            lines.append(f"Capa: {self.cover_size[0]}×{self.cover_size[1]} px")
        for issue in self.issues:
            mark = {"grave": "[grave]", "atencao": "[atenção]",
                    "info": "[info]"}[issue.severity]
            lines.append(f"{mark} {issue.message}")
        return "\n".join(lines)


@dataclass
class QualityOptions:
    rigor: str = "equilibrado"
    silencio_max_s: float = 3.0
    capa_min_px: int = 300

    @classmethod
    def from_settings(cls, settings) -> "QualityOptions":
        return cls(
            rigor=getattr(settings, "verificador_rigor", "equilibrado"),
            silencio_max_s=float(
                getattr(settings, "verificador_silencio_max_s", 3.0)),
            capa_min_px=int(
                getattr(settings, "verificador_capa_min_px", 300)))


# --------------------------------------------------------------- espectro
def _fft(values):
    """FFT radix-2 iterativa (len precisa ser potência de 2)."""
    n = len(values)
    j = 0
    a = list(values)
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            a[i], a[j] = a[j], a[i]
    length = 2
    while length <= n:
        angle = -2 * math.pi / length
        wlen = complex(math.cos(angle), math.sin(angle))
        for i in range(0, n, length):
            w = 1 + 0j
            half = length // 2
            for k in range(half):
                u = a[i + k]
                v = a[i + k + half] * w
                a[i + k] = u + v
                a[i + k + half] = u - v
                w *= wlen
        length *= 2
    return a



def band_energies_db(samples, sample_rate=44100, window=8192,
                     band_hz=500):
    """Energia média por banda de `band_hz`, em dB relativos à referência
    (mediana das bandas de 2–6 kHz). Retorna lista [(freq_inicial, dB)]."""
    if len(samples) < window:
        samples = list(samples) + [0.0] * (window - len(samples))
    # Até 12 janelas espalhadas pela faixa (evita analisar só a intro).
    starts = []
    total = len(samples) - window
    count = min(12, max(1, total // sample_rate + 1))
    for i in range(count):
        starts.append(int(total * i / max(1, count - 1)) if count > 1 else 0)
    hann = [0.5 - 0.5 * math.cos(2 * math.pi * i / (window - 1))
            for i in range(window)]
    spectrum = [0.0] * (window // 2)
    used = 0
    for start in starts:
        chunk = samples[start:start + window]
        if max((abs(v) for v in chunk), default=0) < 1e-4:
            continue  # janela de silêncio não diz nada do espectro
        frame = [complex(chunk[i] * hann[i], 0) for i in range(window)]
        result = _fft(frame)
        for i in range(window // 2):
            spectrum[i] += (result[i].real ** 2 + result[i].imag ** 2)
        used += 1
    if not used:
        return []
    bin_hz = sample_rate / window
    bands = []
    freq = 0
    while freq < sample_rate // 2:
        lo = int(freq / bin_hz)
        hi = max(lo + 1, int((freq + band_hz) / bin_hz))
        chunk = spectrum[lo:hi]
        mean = sum(chunk) / len(chunk)
        bands.append([freq, 10 * math.log10(mean + 1e-20)])
        freq += band_hz
    reference_values = sorted(db for f, db in bands if 2000 <= f < 6000)
    reference = reference_values[len(reference_values) // 2] \
        if reference_values else 0.0
    return [(f, db - reference) for f, db in bands]


def estimate_cutoff_hz(bands) -> int | None:
    """Estima onde as frequências altas cortam.

    Música de verdade decai devagar nas frequências altas; fonte já
    comprimida desvia dessa curva e despenca. Então: ajusta a reta de
    decaimento natural nas bandas de 4–10 kHz e procura, acima de
    10 kHz, o primeiro ponto em que a energia fica bem abaixo do
    previsto (e continua abaixo). Sem desvio, o corte é a última banda
    audível (perto do limite de Nyquist numa fonte completa).
    """
    if not bands:
        return None
    audible = [f for f, db in bands if db > -45]
    last_audible = min(22050, (max(audible) + 500)) if audible else 0
    base = [(f / 1000, db) for f, db in bands if 4000 <= f < 10000]
    if len(base) >= 4:
        n = len(base)
        mean_x = sum(x for x, _y in base) / n
        mean_y = sum(y for _x, y in base) / n
        denom = sum((x - mean_x) ** 2 for x, _y in base) or 1.0
        slope = sum((x - mean_x) * (y - mean_y) for x, y in base) / denom
        slope = max(-2.0, min(0.5, slope))
        intercept = mean_y - slope * mean_x
        for i, (freq, db) in enumerate(bands):
            if freq < 10000:
                continue
            predicted = intercept + slope * (freq / 1000)
            if db < predicted - 7:
                following = bands[i:i + 4]
                if all(d < intercept + slope * (f / 1000) - 7
                       for f, d in following):
                    return freq
    return last_audible or None


def estimate_origin(cutoff_hz, fmt, bitrate_kbps) -> str:
    if cutoff_hz is None:
        return ""
    if cutoff_hz >= 19500:
        return "fonte completa (CD/oficial)"
    if cutoff_hz >= 18000:
        return "fonte boa (~256–320 kbps)"
    if cutoff_hz >= 16500:
        return "fonte intermediária (~192 kbps)"
    if cutoff_hz >= 15000:
        return "fonte limitada (~128–160 kbps)"
    if cutoff_hz >= 13000:
        return "fonte fraca (~96–128 kbps)"
    return "fonte muito limitada (≤96 kbps)"


# --------------------------------------------------------------- decodificar
def _probe(path: Path, report: QualityReport, options=None):
    """Formato/bitrate/sample rate via mutagen e, se houver, ffprobe."""
    try:
        track = core.read_track(path)
        report.duration = track.duration
        report.bitrate_kbps = round(track.bitrate / 1000) if track.bitrate else 0
        report.fmt = track.fmt
        _check_tags(track, report, options)
        return track
    except Exception as exc:
        report.add("grave", "ilegivel",
                   f"Não consegui ler o arquivo como música: {exc}")
        return None


def _ffprobe_info(path: Path, report: QualityReport):
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "a:0",
             "-show_entries",
             "stream=codec_name,sample_rate,channels,bit_rate",
             "-show_entries", "format=duration,bit_rate",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=30)
        data = json.loads(out.stdout or "{}")
    except Exception:
        return
    stream = (data.get("streams") or [{}])[0]
    fmt = data.get("format") or {}
    codec = (stream.get("codec_name") or "").upper()
    if codec:
        report.fmt = {"MP3": "MP3", "FLAC": "FLAC", "VORBIS": "OGG",
                      "OPUS": "OPUS", "AAC": "M4A", "WMAV2": "WMA",
                      "PCM_S16LE": "WAV"}.get(codec, codec)
    try:
        report.sample_rate = int(stream.get("sample_rate") or 0)
        report.channels = int(stream.get("channels") or 0)
        bit_rate = int(stream.get("bit_rate") or fmt.get("bit_rate") or 0)
        if bit_rate:
            report.bitrate_kbps = round(bit_rate / 1000)
        if not report.duration:
            report.duration = float(fmt.get("duration") or 0)
    except (TypeError, ValueError):
        pass


def _decode_pcm(path: Path, max_seconds=900):
    """Decodifica para mono 44,1 kHz s16le via ffmpeg isolado.

    Retorna (amostras_float, bytes_pcm) ou (None, b"") se não der.
    """
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None, b""
    try:
        proc = subprocess.run(
            [ffmpeg, "-v", "error", "-i", str(path), "-t", str(max_seconds),
             "-ac", "1", "-ar", "44100", "-f", "s16le", "-"],
            capture_output=True, timeout=180)
    except Exception:
        return None, b""
    raw = proc.stdout or b""
    if proc.returncode != 0 or len(raw) < 4096:
        return None, b""
    count = len(raw) // 2
    values = struct.unpack(f"<{count}h", raw[:count * 2])
    return [v / 32768.0 for v in values], raw


# --------------------------------------------------------------- checagens
def _check_tags(track, report: QualityReport, options=None):
    options = options or QualityOptions()
    for name in _TAG_FIELDS_CHECK:
        value = (track.tags.get(name) or "").strip()
        if not value:
            continue
        label = core.FIELD_LABELS.get(name, name)
        if _URL_RE.search(value) or _DOMAIN_RE.search(value):
            report.add("atencao", "tag_url",
                       f"Tag {label} contém endereço de site: “{value[:80]}” "
                       "— típico de arquivo baixado de site de download.")
            continue
        lowered = value.lower()
        for word in _SPAM_WORDS:
            if word in lowered:
                report.add(
                    "atencao", "tag_propaganda",
                    f"Tag {label} parece propaganda/origem duvidosa: "
                    f"“{value[:80]}”.")
                break
    if track.cover:
        try:
            from PIL import Image
            with Image.open(io.BytesIO(track.cover)) as img:
                report.cover_size = img.size
            menor = min(report.cover_size)
            if options.capa_min_px and menor < options.capa_min_px:
                report.add(
                    "atencao", "capa_pequena",
                    f"Capa com resolução baixa ({report.cover_size[0]}×"
                    f"{report.cover_size[1]} px; mínimo desejado "
                    f"{options.capa_min_px} px).")
        except Exception:
            report.add("atencao", "capa_invalida",
                       "A capa embutida não é uma imagem válida.")
    else:
        report.add("info", "sem_capa", "Sem capa embutida.")


def _check_waveform(samples, report: QualityReport, options):
    sample_rate = 44100
    total = len(samples)
    if not total:
        return
    peak = max(abs(v) for v in samples)
    report.peak_db = 20 * math.log10(peak) if peak > 0 else -120.0
    clipped = sum(1 for v in samples if abs(v) >= 0.999)
    report.clipped_fraction = clipped / total
    _reprova, _suspeito, clip_limite = _RIGOR.get(
        options.rigor, _RIGOR["equilibrado"])
    if report.clipped_fraction > clip_limite:
        report.add(
            "grave", "clipping",
            f"Volume estourado (clipping): {report.clipped_fraction * 100:.2f}% "
            "das amostras no teto de 0 dB — distorção gravada no arquivo.")
    elif report.clipped_fraction > clip_limite / 10:
        report.add(
            "atencao", "clipping_leve",
            f"Picos no teto de 0 dB ({report.clipped_fraction * 100:.3f}% "
            "das amostras); pode haver distorção leve.")
    if peak < 0.01:
        report.add("grave", "silencio_total",
                   "O arquivo é praticamente silêncio.")
        return
    # Silêncio nas pontas: blocos de 50 ms abaixo de -50 dB.
    block = sample_rate // 20
    def _quiet(chunk):
        return max((abs(v) for v in chunk), default=0) < 0.0032
    start_blocks = 0
    while (start_blocks + 1) * block <= total and _quiet(
            samples[start_blocks * block:(start_blocks + 1) * block]):
        start_blocks += 1
    end_blocks = 0
    while (end_blocks + 1) * block <= total and _quiet(
            samples[total - (end_blocks + 1) * block:
                    total - end_blocks * block]):
        end_blocks += 1
    report.silence_start_s = start_blocks * block / sample_rate
    report.silence_end_s = end_blocks * block / sample_rate
    if report.silence_start_s > options.silencio_max_s:
        report.add("atencao", "silencio_inicio",
                   f"Silêncio de {report.silence_start_s:.1f}s no início.")
    if report.silence_end_s > options.silencio_max_s:
        report.add("atencao", "silencio_fim",
                   f"Silêncio de {report.silence_end_s:.1f}s no fim.")
    # Fim abrupto: último trecho ainda alto, sem fade.
    tail = samples[-sample_rate // 10:]
    if tail and report.silence_end_s < 0.1:
        tail_peak = max(abs(v) for v in tail)
        if tail_peak > 0.5 and abs(samples[-1]) > 0.2:
            report.add("atencao", "fim_abrupto",
                       "A música termina de repente, ainda em volume alto "
                       "(possível corte).")
    # Impressão digital p/ duplicata reencodada: por trecho de 0,5 s,
    # volume (RMS), cruzamentos por zero e energia de frequências altas
    # (diferença entre amostras vizinhas). Reencodar preserva os três;
    # músicas diferentes, mesmo com volume parecido, não.
    step = sample_rate // 2
    fingerprint = []
    for i in range(0, total - step, step):
        chunk = samples[i:i + step]
        rms = math.sqrt(sum(v * v for v in chunk) / len(chunk))
        crossings = sum(1 for a, b in zip(chunk, chunk[1:])
                        if (a < 0) != (b < 0)) / len(chunk)
        diff_rms = math.sqrt(
            sum((b - a) ** 2 for a, b in zip(chunk, chunk[1:]))
            / max(1, len(chunk) - 1))
        hf_ratio = diff_rms / (rms + 1e-9)
        fingerprint.append((
            round(20 * math.log10(rms + 1e-9)),
            round(crossings * 100),
            round(hf_ratio * 20),
        ))
    report.fingerprint = tuple(fingerprint)


def _check_spectrum(samples, report: QualityReport, options):
    bands = band_energies_db(samples)
    cutoff = estimate_cutoff_hz(bands)
    if cutoff is None:
        report.add("info", "sem_espectro",
                   "Não deu para analisar o espectro (faixa curta ou muda).")
        return
    report.spectral_ok = True
    report.cutoff_hz = cutoff
    report.estimated_origin = estimate_origin(
        cutoff, report.fmt, report.bitrate_kbps)
    reprova_abaixo, suspeito_abaixo, _clip = _RIGOR.get(
        options.rigor, _RIGOR["equilibrado"])
    fmt = (report.fmt or "").upper()
    if fmt in LOSSLESS:
        if cutoff < reprova_abaixo:
            report.add(
                "grave", "falso_lossless",
                f"Falso {fmt}: as frequências cortam em ~{cutoff / 1000:.1f} "
                "kHz, assinatura de fonte já comprimida regravada sem "
                "perda. Não é qualidade de CD.")
        elif cutoff < suspeito_abaixo:
            report.add(
                "atencao", "lossless_suspeito",
                f"{fmt} com corte em ~{cutoff / 1000:.1f} kHz — abaixo do "
                "esperado para fonte de CD; confira a origem.")
    elif fmt == "MP3" and report.bitrate_kbps >= 256:
        if cutoff < reprova_abaixo - 500:
            report.add(
                "grave", "falso_320",
                f"Falso {report.bitrate_kbps} kbps: corte em "
                f"~{cutoff / 1000:.1f} kHz indica fonte bem mais fraca "
                "convertida para cima (o truque dos conversores).")
        elif cutoff < suspeito_abaixo - 500:
            report.add(
                "atencao", "mp3_suspeito",
                f"MP3 {report.bitrate_kbps} kbps com corte em "
                f"~{cutoff / 1000:.1f} kHz — suspeito para essa taxa.")
    elif report.bitrate_kbps and report.bitrate_kbps <= 160:
        report.add("info", "bitrate_baixo",
                   f"Bitrate baixo ({report.bitrate_kbps} kbps) para o "
                   "padrão do acervo.")


def analyze_file(path, options: QualityOptions | None = None,
                 track=None) -> QualityReport:
    options = options or QualityOptions()
    path = Path(path)
    report = QualityReport(path=path, fmt=path.suffix.lower().lstrip(".").upper())
    if not path.exists():
        report.add("grave", "inexistente", "O arquivo não existe mais.")
        return report.finish()
    if track is not None:
        report.duration = track.duration
        report.bitrate_kbps = round(track.bitrate / 1000) if track.bitrate else 0
        report.fmt = track.fmt
        _check_tags(track, report, options)
    else:
        _probe(path, report, options)
    _ffprobe_info(path, report)
    if not shutil.which("ffmpeg"):
        report.add(
            "atencao", "sem_ffmpeg",
            "ffmpeg não encontrado: análise espectral indisponível "
            "(instale com sudo apt install ffmpeg). Só formato e tags "
            "foram conferidos.")
        return report.finish()
    samples, raw = _decode_pcm(path)
    if samples is None:
        report.add("grave", "nao_decodifica",
                   "O ffmpeg não conseguiu decodificar o áudio — arquivo "
                   "danificado ou formato disfarçado.")
        return report.finish()
    report.audio_hash = hashlib.sha256(raw).hexdigest()
    if not report.duration:
        report.duration = len(samples) / 44100
    _check_waveform(samples, report, options)
    _check_spectrum(samples, report, options)
    return report.finish()


def _fingerprint_similarity(a: tuple, b: tuple) -> float:
    if not a or not b or abs(len(a) - len(b)) > 2:
        return 0.0
    size = min(len(a), len(b))
    if size < 4:
        return 0.0
    def _segment_close(x, y):
        if isinstance(x, tuple) and isinstance(y, tuple):
            return (abs(x[0] - y[0]) <= 2 and abs(x[1] - y[1]) <= 2
                    and abs(x[2] - y[2]) <= 2)
        return abs(x - y) <= 2
    close = sum(1 for i in range(size) if _segment_close(a[i], b[i]))
    return close / size


def analyze_many(paths, options: QualityOptions | None = None,
                 tracks_by_path=None, progress=None):
    """Analisa vários arquivos e marca duplicatas entre eles."""
    options = options or QualityOptions()
    tracks_by_path = tracks_by_path or {}
    reports = []
    paths = [Path(p) for p in paths]
    for index, path in enumerate(paths, 1):
        track = tracks_by_path.get(str(path)) or tracks_by_path.get(path)
        reports.append(analyze_file(path, options, track=track))
        if progress:
            progress(index, len(paths))
    # Duplicatas: mesmo áudio decodificado (hash idêntico) ou impressão
    # digital praticamente igual com duração próxima (reencodada).
    for i, report in enumerate(reports):
        for other in reports[:i]:
            same_hash = (report.audio_hash and
                         report.audio_hash == other.audio_hash)
            similar = (
                abs(report.duration - other.duration) <= 1.0 and
                _fingerprint_similarity(report.fingerprint,
                                        other.fingerprint) >= 0.95)
            if same_hash or similar:
                kind = "mesmo áudio" if same_hash else "áudio praticamente igual"
                report.add("atencao", "duplicata",
                           f"Duplicata de “{other.path.name}” ({kind}, "
                           "nomes diferentes).")
                other.add("atencao", "duplicata",
                          f"Duplicata de “{report.path.name}” ({kind}, "
                          "nomes diferentes).")
                break
    for report in reports:
        report.finish()
    return reports
