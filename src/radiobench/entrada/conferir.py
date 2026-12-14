"""Step 2: check the input folder and say, exam by exam, what is missing.

    entrada/exames/<id>/   pa.dcm (or .png), perfil.dcm (optional), laudo.txt
    entrada/laudos.csv     optional, instead of the laudo.txt files: columns id and laudo

This module reads headers and file names only. It never prints or stores report text or the value of an
identifying header field: only the name of the field.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pydicom

from radiobench.tela import ErroDeUso

DICOM = {".dcm", ".dicom"}
FOTO = {".png", ".jpg", ".jpeg"}
# Header fields that identify a person or a place. Any of them filled in refuses the exam.
IDENTIFICADORES = [
    "PatientName", "PatientBirthDate", "PatientAddress", "PatientTelephoneNumbers", "OtherPatientIDs",
    "OtherPatientNames", "PatientMotherBirthName", "ReferringPhysicianName", "PerformingPhysicianName",
    "OperatorsName", "InstitutionName", "InstitutionAddress", "StationName", "AccessionNumber",
]
NOMES_NEUTROS = {"", "ANONIMO", "ANÔNIMO", "ANONYMOUS", "ANONYMIZED", "ANON", "DEIDENTIFIED", "REMOVED"}
PERFIL = {"LL", "RL", "LATERAL", "LAT", "LLL", "RLL"}


def forma(codigo: str) -> str:
    """The shape of a code: letters become A and digits 9, so EX01-0042 and EX07-1234 share AA99-9999."""
    return re.sub(r"[^\W\d_]", "A", re.sub(r"\d", "9", codigo))

MOTIVOS = {
    "sem_imagem": ("não tem imagem", "coloque o DICOM (ou PNG) na pasta do exame"),
    "sem_incidencia": ("não tem a incidência do estudo", "coloque a imagem certa na pasta, com o nome pa.dcm ou pa.png"),
    "sem_laudo": ("não tem laudo", "coloque um laudo.txt na pasta do exame, ou uma linha no laudos.csv"),
    "laudo_vazio": ("o laudo está vazio", "confira o laudo.txt do exame"),
    "ilegivel": ("tem arquivo de imagem que não abre", "exporte o exame de novo"),
    # found while converting the images
    "comprimida": ("a imagem do DICOM está comprimida num formato que esta instalação não abre",
                   "instale os decodificadores com `pip install pylibjpeg pylibjpeg-libjpeg pylibjpeg-openjpeg` "
                   "e confira de novo"),
    "sem_pixels": ("o DICOM não tem imagem dentro", "exporte o exame de novo"),
    "pixels_ilegiveis": ("a imagem dentro do DICOM não pôde ser lida", "exporte o exame de novo"),
    "colorida": ("a imagem é colorida, e o RadioBench espera radiografia em tons de cinza",
                 "confira se o arquivo é mesmo a radiografia"),
    "em_branco": ("a imagem está toda de uma cor só", "confira o exame; se estiver certo, ele fica fora"),
    "erro_inesperado": ("a conversão da imagem falhou por um motivo não previsto",
                        "avise quem mantém o RadioBench, informando só o código do exame"),
}
BLOQUEIOS = {
    "identificador": ("o cabeçalho do DICOM tem campo que identifica o paciente ou o local",
                      "anonimize o exame de novo, ou tire a pasta dele da entrada"),
    "texto_gravado": ("o DICOM avisa que há texto gravado em cima da imagem",
                      "confira a imagem; se houver nome ou registro escrito nela, tire o exame da entrada"),
}


@dataclass
class ExameConferido:
    id: str
    incidencias: list[str] = field(default_factory=list)
    arquivos: dict[str, str] = field(default_factory=dict)  # view -> file name of the image used for it
    tem_laudo: bool = False
    fora: list[str] = field(default_factory=list)       # reasons the exam stays out of the study
    bloqueios: list[str] = field(default_factory=list)  # data-safety reasons that stop the whole study
    campos: list[str] = field(default_factory=list)     # names (never values) of the identifying fields found
    avisos: list[str] = field(default_factory=list)

    @property
    def usavel(self) -> bool:
        return not self.fora and not self.bloqueios


@dataclass
class Conferencia:
    incidencia: str
    exames: list[ExameConferido]
    laudos_sem_exame: list[str]
    linhas_csv_estranhas: int = 0

    @property
    def usaveis(self) -> list[ExameConferido]:
        return [e for e in self.exames if e.usavel]

    @property
    def bloqueados(self) -> list[ExameConferido]:
        return [e for e in self.exames if e.bloqueios]

    @property
    def fora(self) -> list[ExameConferido]:
        return [e for e in self.exames if e.fora and not e.bloqueios]

    @property
    def pode_seguir(self) -> bool:
        return bool(self.usaveis) and not self.bloqueados


def impressao_digital(entrada: Path) -> str:
    """Changes whenever a file is added, removed, resized or rewritten under entrada/. Cheap: it reads no
    file content (two uncompressed DICOMs of the same detector have the same size, so the time counts too)."""
    h = hashlib.sha256()
    if entrada.is_dir():
        for p in sorted(entrada.rglob("*")):
            if p.is_file():
                h.update(f"{p.relative_to(entrada).as_posix()}|{p.stat().st_size}|{p.stat().st_mtime_ns}\n".encode("utf-8"))
    return h.hexdigest()


def _incidencia_do_nome(nome: str) -> str | None:
    n = nome.lower()
    if n.startswith("pa"):
        return "PA"
    if n.startswith(("perfil", "lat", "ll")):
        return "PERFIL"
    if n.startswith("ap"):
        return "AP"
    return None


def _ler_laudos_csv(caminho: Path) -> dict[str, str]:
    try:
        texto = caminho.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        texto = caminho.read_text(encoding="cp1252")
    primeira = texto.splitlines()[0] if texto.strip() else ""
    separador = max(";,\t", key=primeira.count)
    linhas = list(csv.DictReader(io.StringIO(texto, newline=""), delimiter=separador))
    colunas = {c.strip().lower(): c for c in (linhas[0].keys() if linhas else []) if c}
    col_id = next((colunas[c] for c in ("id", "exame", "exame_id") if c in colunas), None)
    col_laudo = next((colunas[c] for c in ("laudo", "texto") if c in colunas), None)
    if not col_id or not col_laudo:
        raise ErroDeUso("o arquivo laudos.csv precisa ter uma coluna `id` e uma coluna `laudo`.",
                        "abra o laudos.csv e confira a primeira linha: ela tem que ser `id;laudo` ou `id,laudo`.")
    return {str(l[col_id]).strip(): (l[col_laudo] or "") for l in linhas if l.get(col_id)}


def _conferir_dicom(caminho: Path, exame: ExameConferido) -> str | None:
    """Add blocking findings to `exame` and return the view, or None when the file cannot be read."""
    try:
        ds = pydicom.dcmread(str(caminho), stop_before_pixels=True)
    except Exception:
        return None
    for campo in IDENTIFICADORES:
        valor = str(getattr(ds, campo, "") or "").strip()
        if campo == "PatientName" and valor.upper().replace("^", "") in NOMES_NEUTROS | {exame.id.upper()}:
            continue
        if valor and campo not in exame.campos:
            exame.campos.append(campo)
    if exame.campos and "identificador" not in exame.bloqueios:
        exame.bloqueios.append("identificador")
    if str(getattr(ds, "BurnedInAnnotation", "")).upper() == "YES" and "texto_gravado" not in exame.bloqueios:
        exame.bloqueios.append("texto_gravado")
    vista = str(getattr(ds, "ViewPosition", "") or "").upper()
    if vista in ("PA", "AP"):
        return vista
    if vista in PERFIL:
        return "PERFIL"
    return _incidencia_do_nome(caminho.stem) or "?"


def conferir(entrada: Path, incidencia: str = "PA") -> Conferencia:
    pasta = entrada / "exames"
    if not pasta.is_dir() or not any(p.is_dir() for p in pasta.iterdir()):
        raise ErroDeUso(f"não achei nenhum exame em {pasta}.",
                        "crie uma pasta por exame dentro de `entrada/exames/`, com a imagem e o laudo. "
                        "O passo a passo está em COMO_COLOCAR_EXAMES.md.")
    csv_path = entrada / "laudos.csv"
    laudos_csv = _ler_laudos_csv(csv_path) if csv_path.is_file() else {}
    exames = []
    for d in sorted(p for p in pasta.iterdir() if p.is_dir()):
        e = ExameConferido(id=d.name)
        imagens = [f for f in sorted(d.iterdir()) if f.suffix.lower() in DICOM | FOTO]
        for f in imagens:
            if f.suffix.lower() in DICOM:
                vista = _conferir_dicom(f, e)
                if vista is None:
                    if "ilegivel" not in e.fora:
                        e.fora.append("ilegivel")
                    continue
            else:
                vista = _incidencia_do_nome(f.stem) or "?"
            if vista not in e.incidencias:
                e.incidencias.append(vista)
                if vista != "?":
                    e.arquivos[vista] = f.name
        if not imagens:
            e.fora.append("sem_imagem")
        elif incidencia not in e.incidencias and "ilegivel" not in e.fora:
            e.fora.append("sem_incidencia")
            if "?" in e.incidencias:
                e.avisos.append("incidência não identificada: dê à imagem o nome pa.dcm, ap.dcm ou perfil.dcm")
        laudo = d / "laudo.txt"
        texto = laudo.read_text(encoding="utf-8", errors="replace") if laudo.is_file() else laudos_csv.get(d.name)
        if texto is None:
            e.fora.append("sem_laudo")
        elif not texto.strip():
            e.fora.append("laudo_vazio")
        else:
            e.tem_laudo = True
        exames.append(e)
    ids = {e.id for e in exames}
    # An id of laudos.csv with no exam folder is printed only when it has the shape of the folder names.
    # In a badly formed file that column can hold a piece of a report, and report text is never printed.
    formas = {forma(i) for i in ids}
    sobram = [i for i in laudos_csv if i not in ids]
    return Conferencia(incidencia, exames, sorted(i for i in sobram if forma(i) in formas),
                       sum(forma(i) not in formas for i in sobram))


def ler_laudos(entrada: Path) -> dict[str, str]:
    """Report text of every exam folder that has one ({exam id: text}). The caller must never print it."""
    csv_path = entrada / "laudos.csv"
    do_csv = _ler_laudos_csv(csv_path) if csv_path.is_file() else {}
    laudos = {}
    pasta = entrada / "exames"
    for d in sorted(p for p in pasta.iterdir() if p.is_dir()) if pasta.is_dir() else []:
        arquivo = d / "laudo.txt"
        texto = arquivo.read_text(encoding="utf-8", errors="replace") if arquivo.is_file() else do_csv.get(d.name)
        if texto and texto.strip():
            laudos[d.name] = texto
    return laudos


def _lista(ids: list[str], maximo: int = 8) -> str:
    return ", ".join(ids[:maximo]) + (f" e mais {len(ids) - maximo}" if len(ids) > maximo else "")


def texto(conf: Conferencia, nome_estudo: str, imagens: dict | None = None) -> str:
    """The report shown on the terminal: counts, then what is wrong and how to fix it."""
    n = len(conf.exames)
    com_perfil = sum("PERFIL" in e.incidencias for e in conf.exames)
    linhas = [
        f"CONFERÊNCIA    estudo {nome_estudo}",
        "",
        "EXAMES",
        f"  Exames encontrados        {n}",
        f"  Com imagem {conf.incidencia:<14} {sum(conf.incidencia in e.incidencias for e in conf.exames)}",
        f"  Com perfil                {com_perfil}",
        f"  Com laudo                 {sum(e.tem_laudo for e in conf.exames)}",
        f"  Prontos para o estudo     {len(conf.usaveis)}",
    ]
    if imagens:
        mb = f"{imagens['espaco_bytes'] / 1e6:,.0f}".replace(",", ".")
        linhas.append(f"  Imagens preparadas        {imagens['imagens']}  ({imagens['exames_novos']} exame(s) preparados "
                      f"agora, {imagens['exames_ja_prontos']} já estavam prontos; {mb} MB em saida/imagens)")
    if conf.bloqueados:
        linhas += ["", "PARE: há exame com identificação. O estudo não roda enquanto isso não for resolvido."]
        for codigo, (motivo, fazer) in BLOQUEIOS.items():
            achados = [e for e in conf.bloqueados if codigo in e.bloqueios]
            if achados:
                linhas.append(f"  {len(achados)} exame(s): {motivo}.")
                linhas.append(f"     Quais: {_lista([e.id for e in achados])}")
                if codigo == "identificador":
                    campos = sorted({c for e in achados for c in e.campos})
                    linhas.append(f"     Campos preenchidos: {', '.join(campos)}")
                linhas.append(f"     O que fazer: {fazer}.")
    if conf.fora:
        linhas += ["", f"FICAM FORA do estudo ({len(conf.fora)} exame(s)), até serem corrigidos:"]
        for codigo, (motivo, fazer) in MOTIVOS.items():
            achados = [e.id for e in conf.fora if codigo in e.fora]
            if achados:
                linhas.append(f"  {len(achados)} exame(s): {motivo}. Quais: {_lista(achados)}")
                if codigo == "sem_incidencia":
                    tem = sorted({i for e in conf.fora if codigo in e.fora for i in e.incidencias if i != "?"})
                    if tem:
                        linhas.append(f"     Esses exames só têm: {', '.join(tem)}. Se o exame foi feito assim, ele fica "
                                      f"fora de um estudo de {conf.incidencia}.")
                linhas.append(f"     O que fazer: {fazer}.")
    avisos = sorted({a for e in conf.exames for a in e.avisos})
    for aviso, quais in sorted((imagens or {}).get("avisos", {}).items()):
        avisos.append(f"{len(quais)} exame(s): {aviso}. Quais: {_lista(quais)}")
    if conf.laudos_sem_exame:
        avisos.append(f"{len(conf.laudos_sem_exame)} laudo(s) no laudos.csv sem pasta de exame: "
                      f"{_lista(conf.laudos_sem_exame)}")
    if conf.linhas_csv_estranhas:
        avisos.append(f"{conf.linhas_csv_estranhas} linha(s) do laudos.csv têm na coluna `id` algo que não parece um código "
                      "de exame. Confira se o arquivo está bem formado (texto com aspas, uma linha por exame)")
    if avisos:
        linhas += ["", "AVISOS:"] + [f"  {a}" for a in avisos]
    return "\n".join(linhas)


def gravar(saida: Path, conf: Conferencia | None, *, estudo_hash: str, entrada: Path, imagens: dict | None = None,
           modelos: list[dict] | None = None, pode_seguir: bool = False, padrao: str | None = None) -> Path:
    """Save the result so the status screen does not check everything again. IDs and codes only."""
    saida.mkdir(parents=True, exist_ok=True)
    caminho = saida / "conferencia.json"
    exames = conf.exames if conf else []
    caminho.write_text(json.dumps({
        "estudo_hash": estudo_hash,
        "entrada": impressao_digital(entrada),
        "incidencia": conf.incidencia if conf else None,
        "exames": len(exames),
        "com_laudo": sum(e.tem_laudo for e in exames),
        "prontos": len(conf.usaveis) if conf else 0,
        "fora": len(conf.fora) if conf else 0,
        "bloqueados": len(conf.bloqueados) if conf else 0,
        "exames_ok": bool(conf and conf.pode_seguir),
        "modelos": modelos or [],
        "modelos_ok": sum(m["estado"] == "ok" for m in (modelos or [])),
        "padrao": padrao,
        "pode_seguir": pode_seguir,
        "laudos_sem_exame": conf.laudos_sem_exame if conf else [],
        "linhas_csv_estranhas": conf.linhas_csv_estranhas if conf else 0,
        "imagens": imagens,
        "detalhe": [asdict(e) for e in exames],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return caminho


def ler(saida: Path) -> dict | None:
    caminho = saida / "conferencia.json"
    if not caminho.is_file():
        return None
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
