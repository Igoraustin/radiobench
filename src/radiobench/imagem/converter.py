"""Step 2, second half: turn each exam image into what a model can receive, losing as little as possible.

Three levels, so nothing is thrown away before a model asks for less:
  1. the file as it arrived, in entrada/ (only its hash is recorded);
  2. the pixels with no display window applied, 16 bits, original size  -> saida/imagens/<id>/<vista>.pixels.png
  3. the image a model receives, made by a versioned recipe (window, size, 8 bits) -> <vista>.modelo.png

An 8-bit PNG or JPG has no level 2: its display window was already applied by whoever exported it.
When such a file already is what the recipe asks for, level 3 is the file itself and nothing is copied.

Each exam gets a record, saida/imagens/<id>/exame.json, with sizes, hashes and the few header fields
that later steps use. It never stores names, dates or the patient ID (only a salted hash of the ID).
"""
from __future__ import annotations

import hashlib
import json
import secrets
from pathlib import Path
from typing import Callable

import numpy as np
import pydicom
from PIL import Image

try:  # pydicom 3
    from pydicom.pixels import apply_modality_lut, apply_voi_lut
except ImportError:  # pydicom 2
    from pydicom.pixel_data_handlers.util import apply_modality_lut, apply_voi_lut

Image.MAX_IMAGE_PIXELS = None  # radiographs are large on purpose

VERSAO = 1
RECEITA_PADRAO = {"id": "padrao-v1", "janela": "do_exame", "lado_maximo": 0}
LADO_MINIMO = 1000  # below this the image is flagged as low resolution
DICOM = {".dcm", ".dicom"}


class NaoConverteu(Exception):
    """One image could not be converted. `motivo` is a short code; the exam stays out of the study."""

    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


# ---- arithmetic on pixel arrays (no file involved) ----------------------------------------------------

def corrigir_fotometria(pixels: np.ndarray, fotometria: str) -> np.ndarray:
    """MONOCHROME1 stores white as the lowest value. Flip it so that higher always means brighter."""
    if fotometria.upper() == "MONOCHROME1":
        return pixels.max() + pixels.min() - pixels
    return pixels


def para_16_bits(pixels: np.ndarray) -> tuple[np.ndarray, float]:
    """Pixels as unsigned 16-bit without changing their spacing. Returns the array and the offset removed."""
    deslocamento = float(min(pixels.min(), 0))
    return np.clip(np.rint(pixels - deslocamento), 0, 65535).astype(np.uint16), deslocamento


def limites_por_percentil(pixels: np.ndarray, baixo: float = 0.5, alto: float = 99.5) -> tuple[float, float]:
    lo, hi = np.percentile(pixels, [baixo, alto])
    if hi <= lo:
        lo, hi = float(pixels.min()), float(pixels.max())
    return float(lo), float(hi)


def para_8_bits(pixels: np.ndarray, lo: float | None = None, hi: float | None = None) -> np.ndarray:
    """Stretch [lo, hi] (default: the array's own range) to 0..255. Values outside are clipped."""
    lo = float(pixels.min()) if lo is None else lo
    hi = float(pixels.max()) if hi is None else hi
    if hi <= lo:
        return np.zeros(pixels.shape, dtype=np.uint8)
    return np.rint(np.clip((pixels.astype(np.float64) - lo) / (hi - lo), 0, 1) * 255).astype(np.uint8)


def novo_tamanho(largura: int, altura: int, lado_maximo: int) -> tuple[int, int]:
    """Size after limiting the longer side. Never enlarges; 0 means keep the original size."""
    maior = max(largura, altura)
    if not lado_maximo or maior <= lado_maximo:
        return largura, altura
    f = lado_maximo / maior
    return max(1, round(largura * f)), max(1, round(altura * f))


# ---- files -----------------------------------------------------------------------------------------

def sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _sal(saida: Path) -> str:
    """A random secret of this study, so the patient hash cannot be reversed by trying every ID."""
    caminho = saida / "sal.txt"
    if not caminho.is_file():
        saida.mkdir(parents=True, exist_ok=True)
        caminho.write_text(secrets.token_hex(16), encoding="ascii")
    return caminho.read_text(encoding="ascii").strip()


def _salvar_png(pixels: np.ndarray, caminho: Path) -> None:
    Image.fromarray(pixels).save(caminho, format="PNG")  # no text, time or other metadata is written


def _reduzir(img: Image.Image, lado_maximo: int) -> Image.Image:
    alvo = novo_tamanho(img.width, img.height, lado_maximo)
    return img if alvo == img.size else img.resize(alvo, Image.Resampling.LANCZOS)


def _numero(valor) -> float | None:
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _converter_dicom(origem: Path, destino: Path, vista: str, receita: dict, sal: str) -> tuple[dict, dict]:
    """Returns the image record and the patient-level fields found in the header."""
    ds = pydicom.dcmread(str(origem))
    if "PixelData" not in ds:
        raise NaoConverteu("sem_pixels")
    if int(getattr(ds, "SamplesPerPixel", 1)) != 1:
        raise NaoConverteu("colorida")
    try:
        bruto = ds.pixel_array
    except Exception as e:  # compressed transfer syntax with no decoder installed, or damaged data
        raise NaoConverteu("comprimida" if "handler" in str(e).lower() or "decod" in str(e).lower()
                           else "pixels_ilegiveis") from e
    avisos = []
    if bruto.ndim == 3:
        bruto = bruto[0]
        avisos.append("arquivo com vários quadros: só o primeiro foi usado")
    fotometria = str(getattr(ds, "PhotometricInterpretation", "MONOCHROME2"))
    valores = np.asarray(apply_modality_lut(bruto, ds), dtype=np.float64)
    if valores.max() == valores.min():
        raise NaoConverteu("em_branco")

    nivel2, deslocamento = para_16_bits(corrigir_fotometria(valores, fotometria))
    arq2 = destino / f"{vista.lower()}.pixels.png"
    _salvar_png(nivel2, arq2)

    tem_janela = "VOILUTSequence" in ds or ("WindowCenter" in ds and "WindowWidth" in ds)
    if receita["janela"] == "do_exame" and tem_janela:
        exibicao = np.asarray(apply_voi_lut(np.asarray(apply_modality_lut(bruto, ds)), ds), dtype=np.float64)
        oito, janela = para_8_bits(exibicao), "do_exame"
    else:
        oito, janela = para_8_bits(valores, *limites_por_percentil(valores)), "percentis"
        if receita["janela"] == "do_exame":
            avisos.append("o DICOM não informa a janela: usei os percentis 0,5 e 99,5")
    if fotometria.upper() == "MONOCHROME1":
        oito = 255 - oito
    img3 = _reduzir(Image.fromarray(oito), receita["lado_maximo"])
    arq3 = destino / f"{vista.lower()}.modelo.png"
    img3.save(arq3, format="PNG")

    altura, largura = valores.shape
    espaco = getattr(ds, "ImagerPixelSpacing", None) or getattr(ds, "PixelSpacing", None)
    registro = {
        "incidencia": vista,
        "origem": {"arquivo": origem.name, "sha256": sha256(origem), "formato": "dicom"},
        "largura": int(largura), "altura": int(altura),
        "bits": int(getattr(ds, "BitsStored", 0)) or None,
        "fotometria": fotometria,
        "pixel_mm": [float(x) for x in espaco] if espaco else None,
        "equipamento": " ".join(str(getattr(ds, c, "") or "").strip()
                                for c in ("Manufacturer", "ManufacturerModelName")).strip() or None,
        "janela": janela,
        "nivel2": {"arquivo": arq2.name, "sha256": sha256(arq2), "deslocamento": deslocamento},
        "nivel3": {"arquivo": arq3.name, "sha256": sha256(arq3), "largura": img3.width, "altura": img3.height,
                   "copia": True},
        "avisos": avisos,
    }
    pid = str(getattr(ds, "PatientID", "") or "").strip()
    idade = str(getattr(ds, "PatientAge", "") or "").strip()
    paciente = {
        "paciente": hashlib.sha256(f"{sal}|{pid}".encode("utf-8")).hexdigest()[:16] if pid else None,
        "idade_anos": int(idade[:3]) if len(idade) == 4 and idade[:3].isdigit() and idade[3] == "Y" else None,
        "sexo": str(getattr(ds, "PatientSex", "") or "").strip() or None,
    }
    return registro, paciente


def _converter_foto(origem: Path, destino: Path, vista: str, receita: dict, pasta_estudo: Path) -> dict:
    avisos = []
    with Image.open(origem) as img:
        img.load()
        formato, modo = (img.format or "").lower(), img.mode
        registro = {
            "incidencia": vista,
            "origem": {"arquivo": origem.name, "sha256": sha256(origem), "formato": formato or origem.suffix.lstrip(".")},
            "largura": img.width, "altura": img.height,
            "bits": 16 if modo.startswith("I") else 8,
            "fotometria": None, "pixel_mm": None, "equipamento": None,
            "janela": "ja_aplicada", "nivel2": None,
        }
        if formato == "jpeg":
            avisos.append("JPG tem compressão com perda: prefira DICOM ou PNG")
        if modo.startswith("I") or modo == "F":  # 16-bit PNG: still quantitative
            valores = np.asarray(img, dtype=np.float64)
            if valores.max() == valores.min():
                raise NaoConverteu("em_branco")
            arq2 = destino / f"{vista.lower()}.pixels.png"
            nivel2, deslocamento = para_16_bits(valores)
            _salvar_png(nivel2, arq2)
            registro["nivel2"] = {"arquivo": arq2.name, "sha256": sha256(arq2), "deslocamento": deslocamento}
            registro["janela"] = "percentis"
            img3 = Image.fromarray(para_8_bits(valores, *limites_por_percentil(valores)))
        else:
            if modo != "L":
                avisos.append(f"imagem em modo {modo}: convertida para tons de cinza")
            img3 = img.convert("L")
            extremos = img3.getextrema()
            if extremos[0] == extremos[1]:
                raise NaoConverteu("em_branco")
        img3 = _reduzir(img3, receita["lado_maximo"])
        usar_original = formato == "png" and modo == "L" and img3.size == img.size
        if usar_original:  # already exactly what the recipe asks for: nothing is copied
            registro["nivel3"] = {"arquivo": origem.relative_to(pasta_estudo).as_posix(),
                                  "sha256": registro["origem"]["sha256"],
                                  "largura": img.width, "altura": img.height, "copia": False}
        else:
            arq3 = destino / f"{vista.lower()}.modelo.png"
            img3.save(arq3, format="PNG")
            registro["nivel3"] = {"arquivo": arq3.name, "sha256": sha256(arq3), "largura": img3.width,
                                  "altura": img3.height, "copia": True}
    registro["avisos"] = avisos
    return registro


def assinatura(arquivos: list[Path], receita: dict) -> str:
    """Changes when the converter, the recipe or any source file changes. Reads no file content."""
    partes = [f"v{VERSAO}", json.dumps(receita, sort_keys=True)]
    partes += [f"{p.name}|{p.stat().st_size}|{p.stat().st_mtime_ns}" for p in sorted(arquivos)]
    return hashlib.sha256("\n".join(partes).encode("utf-8")).hexdigest()


def converter_exame(pasta_estudo: Path, exame: str, imagens: dict[str, Path], receita: dict | None = None) -> tuple[dict, bool]:
    """Convert the images of one exam ({view: file}). Returns (record, was_it_converted_now).

    An exam already converted from the same files with the same recipe is not converted again.
    Raises NaoConverteu when any of its images cannot be converted.
    """
    receita = receita or RECEITA_PADRAO
    saida = pasta_estudo / "saida"
    destino = saida / "imagens" / exame
    ficha_path = destino / "exame.json"
    sig = assinatura(list(imagens.values()), receita)
    if ficha_path.is_file():
        try:
            ficha = json.loads(ficha_path.read_text(encoding="utf-8"))
            prontos = all((destino / i[n]["arquivo"]).is_file() for i in ficha["imagens"]
                          for n in ("nivel2", "nivel3") if i[n] and i[n].get("copia", True))
            if ficha.get("assinatura") == sig and prontos:
                return ficha, False
        except (json.JSONDecodeError, KeyError, TypeError):
            pass
    destino.mkdir(parents=True, exist_ok=True)
    registros, paciente = [], {"paciente": None, "idade_anos": None, "sexo": None}
    for vista, origem in sorted(imagens.items()):
        if origem.suffix.lower() in DICOM:
            registro, dados = _converter_dicom(origem, destino, vista, receita, _sal(saida))
            paciente = {k: paciente[k] if paciente[k] is not None else v for k, v in dados.items()}
        else:
            registro = _converter_foto(origem, destino, vista, receita, pasta_estudo)
        if min(registro["largura"], registro["altura"]) < LADO_MINIMO:
            registro["avisos"].append(f"baixa resolução: menor lado abaixo de {LADO_MINIMO} pixels")
        registros.append(registro)
    ficha = {"exame": exame, "conversor": VERSAO, "receita": receita, "assinatura": sig, **paciente,
             "imagens": registros}
    ficha_path.write_text(json.dumps(ficha, ensure_ascii=False, indent=2), encoding="utf-8")
    return ficha, True


def converter_todos(pasta_estudo: Path, exames: dict[str, dict[str, Path]], *, receita: dict | None = None,
                    ao_avancar: Callable[[int, int], None] | None = None) -> dict:
    """Convert every exam. Returns counts, the exams that failed ({id: reason}) and the warnings ({text: [ids]})."""
    falhas: dict[str, str] = {}
    avisos: dict[str, list[str]] = {}
    novos = prontos = imagens = 0
    for n, (exame, arquivos) in enumerate(sorted(exames.items()), 1):
        try:
            ficha, convertido = converter_exame(pasta_estudo, exame, arquivos, receita)
        except NaoConverteu as e:
            falhas[exame] = e.motivo
        except Exception:
            falhas[exame] = "erro_inesperado"
        else:
            novos += convertido
            prontos += not convertido
            imagens += len(ficha["imagens"])
            for registro in ficha["imagens"]:
                for aviso in registro["avisos"]:
                    avisos.setdefault(aviso, []).append(exame)
        if ao_avancar:
            ao_avancar(n, len(exames))
    return {"exames_novos": novos, "exames_ja_prontos": prontos, "imagens": imagens, "falhas": falhas, "avisos": avisos}


def espaco_usado(pasta_estudo: Path) -> int:
    pasta = pasta_estudo / "saida" / "imagens"
    return sum(p.stat().st_size for p in pasta.rglob("*") if p.is_file()) if pasta.is_dir() else 0
