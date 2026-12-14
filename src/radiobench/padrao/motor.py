"""Report standards ("padrões de laudo"): one curated JSON per institution and exam, everything else generated.

A standard keeps apart three things:
  * what the model is asked: one short question per section, with option ids and their meaning;
  * how the institution writes it (style): the phrase variants found in its reports for each option;
  * what holds an exam (policy): the "barra" flag of each option, which a policy file can override
    without asking the model again (see `aplicar_politica`).

The model never sees the institution's phrases and is never told the policy. It answers option ids (the
side already folded into the id, e.g. "achado_b_direita"), and the code writes the canonical phrase of
each option, in the institution's order.

Standard library only; no paths, no data. The curated JSON and the reports stay outside this repository.

Curated file (padrao.json), minimal shape:
{
  "id": "...", "versao": 1, "exame": "...",
  "instrucao_modelo": "text placed before the questions",
  "lado": {"valores": {"direita": {...forms}, "esquerda": {...forms}}, "femininos_antes": ["...", ...]},
  "permitir_incerto": true,
  "outros_achados": {"campo": "outros_achados", "barra": true},
  "secoes": [
    {"id": "secao_1", "rotulo": "...", "pergunta": "...", "obrigatoria": true, "multipla": false,
     "opcoes": [
       {"id": "normal", "significado": "...", "frases": ["FRASE NORMAL."], "barra": false},
       {"id": "achado_a", "significado": "...", "frases": ["FRASE A.", "OUTRA GRAFIA DE A."],
        "barra": false, "cronico": true},
       {"id": "achado_b", "significado": "...", "frases": ["FRASE B {lado:adjetivo}."],
        "barra": true, "lado": true}
     ]}
  ]
}
Option fields: "frases" = variants as written by the institution ([] = the option writes no line);
"frase_fixa" = canonical phrase chosen by hand (else the most frequent variant in the reports, ties ->
first listed); "exclusiva" (default true for id "normal") = cannot be combined with other options in a
multiple section. Side placeholders: {lado:<form>}, where <form> is a key under lado.valores.<side>.
"""
from __future__ import annotations

import collections
import copy
import json
import re
import unicodedata
from pathlib import Path

INCERTO = "incerto"


class PadraoError(ValueError):
    pass


# ---------------------------------------------------------------- loading and validation

def carregar(path) -> dict:
    p = json.loads(Path(path).read_text(encoding="utf-8"))
    validar(p)
    return p


def validar(p: dict) -> None:
    for k in ("id", "versao", "secoes"):
        if k not in p:
            raise PadraoError(f"falta o campo {k!r}")
    seen = set()
    for s in p["secoes"]:
        if s["id"] in seen:
            raise PadraoError(f"seção repetida: {s['id']}")
        seen.add(s["id"])
        ids = [o["id"] for o in s["opcoes"]]
        if len(ids) != len(set(ids)):
            raise PadraoError(f"{s['id']}: opção repetida")
        if INCERTO in ids:
            raise PadraoError(f"{s['id']}: 'incerto' é reservado")
        for o in s["opcoes"]:
            for f in o.get("frases", []) + ([o["frase_fixa"]] if o.get("frase_fixa") else []):
                has_side = "{lado:" in f
                if has_side and not o.get("lado"):
                    raise PadraoError(f"{s['id']}.{o['id']}: frase com lado, mas a opção não tem 'lado': true")
                for form in re.findall(r"\{lado:(\w+)\}", f):
                    for side, forms in p.get("lado", {}).get("valores", {}).items():
                        if form not in forms:
                            raise PadraoError(f"{s['id']}.{o['id']}: forma de lado {form!r} não definida para {side}")
            if o.get("lado") and not p.get("lado", {}).get("valores"):
                raise PadraoError("há opção com lado, mas o padrão não define 'lado.valores'")
            if o.get("lado") and not o.get("frases") and not o.get("frase_fixa"):
                raise PadraoError(f"{s['id']}.{o['id']}: opção com lado precisa de frase")


def sides(p: dict) -> list[str]:
    return list(p.get("lado", {}).get("valores", {}))


def is_exclusive(o: dict) -> bool:
    return o.get("exclusiva", o["id"] == "normal")


# ---------------------------------------------------------------- text helpers

def norm(s: str) -> str:
    return " ".join(unicodedata.normalize("NFC", s).split())


def linhas_do_laudo(text: str, ignorar=("descrição",)) -> list[str]:
    """Report lines; a wrapped line (previous without final period, this one lowercase) is joined."""
    raw = [norm(l) for l in text.splitlines()]
    raw = [l for l in raw if l and l.lower() not in ignorar]
    out = []
    for l in raw:
        if out and not out[-1].endswith(".") and l[:1].islower():
            out[-1] += " " + l
        else:
            out.append(l)
    return out


def _with_period(line: str) -> str:
    line = line.rstrip()
    return line if line.endswith(".") else line + "."


def preencher_lado(p: dict, frase: str, side: str | None) -> str:
    if "{lado:" not in frase:
        return frase
    forms = p["lado"]["valores"].get(side or "")
    if forms is None:
        raise PadraoError(f"frase precisa de lado e veio {side!r}: {frase}")
    fem = tuple(p["lado"].get("femininos_antes", ()))

    def repl(m):
        form = m.group(1)
        word = forms[form]
        before = frase[: m.start()].lower().rstrip()
        if form + "_feminino" in forms and any(before.endswith(f) for f in fem):
            word = forms[form + "_feminino"]
        return word
    return re.sub(r"\{lado:(\w+)\}", repl, frase)


def _pattern(p: dict, frase: str) -> re.Pattern:
    """Regex for a phrase variant; captures the side word in group 'lado' when the phrase has one."""
    parts = re.split(r"(\{lado:\w+\})", frase.rstrip().rstrip("."))
    rx = ""
    for part in parts:
        m = re.fullmatch(r"\{lado:(\w+)\}", part)
        if m:
            words = {w for forms in p["lado"]["valores"].values() for k, w in forms.items()
                     if k in (m.group(1), m.group(1) + "_feminino")}
            alt = "|".join(sorted((re.escape(w) for w in words), key=len, reverse=True))
            rx += f"(?P<lado>{alt})"
        else:
            rx += re.escape(part)
    return re.compile("^" + rx + r"\.?$", re.IGNORECASE)


def _side_words(p: dict) -> dict:
    out = {}
    for side, forms in p.get("lado", {}).get("valores", {}).items():
        for w in forms.values():
            out[w.lower()] = side
    return out


# ---------------------------------------------------------------- compile from the service's reports

def compilar(p: dict, laudos: list[list[str]]) -> dict:
    """Count every variant in the reports, pick the canonical phrase per option, list lines no option covers.
    Returns a new standard with "_contagem" per variant, "frase" (canonical) per option and "_cobertura"."""
    c = copy.deepcopy(p)
    matchers = []  # (section, option, variant, regex)
    for s in c["secoes"]:
        for o in s["opcoes"]:
            for f in o.get("frases", []):
                rx = _pattern(c, f)
                matchers.append((s["id"], o["id"], f, rx))
    count = collections.Counter()
    unmatched = collections.Counter()
    lines_total = 0
    for rep in laudos:
        for line in rep:
            lines_total += 1
            hit = next(((sid, oid, f) for sid, oid, f, rx in matchers if rx.match(line)), None)
            if hit:
                count[hit] += 1
            else:
                unmatched[line] += 1
    for s in c["secoes"]:
        for o in s["opcoes"]:
            variants = o.get("frases", [])
            o["_contagem"] = {f: count[(s["id"], o["id"], f)] for f in variants}
            o["_n"] = sum(o["_contagem"].values())
            if o.get("frase_fixa"):
                o["frase"] = o["frase_fixa"]
            elif variants:
                best = max(range(len(variants)), key=lambda i: (o["_contagem"][variants[i]], -i))
                o["frase"] = _with_period(variants[best])
            else:
                o["frase"] = None
    c["_cobertura"] = {"laudos": len(laudos), "linhas": lines_total,
                       "linhas_cobertas": lines_total - sum(unmatched.values()),
                       "linhas_sem_opcao": sum(unmatched.values()),
                       "_linhas_sem_opcao": dict(unmatched.most_common())}
    return c


# ---------------------------------------------------------------- what the model answers

def ids_de_resposta(p: dict, s: dict) -> list[str]:
    """Answer ids of a section: side folded into the id; 'incerto' when allowed."""
    out = []
    for o in s["opcoes"]:
        if o.get("lado"):
            out += [f"{o['id']}_{side}" for side in sides(p)]
        else:
            out.append(o["id"])
    if p.get("permitir_incerto", True):
        out.append(INCERTO)
    return out


def secoes_do_modelo(p: dict, modo: str = "completo") -> list[dict]:
    """Sections as the model sees them. modo='seguranca' hides chronic options (they are decided elsewhere) and
    drops sections left with only the normal option."""
    if modo not in ("completo", "seguranca"):
        raise PadraoError(f"modo desconhecido: {modo}")
    out = []
    for s in p["secoes"]:
        s2 = copy.deepcopy(s)
        if modo == "seguranca":
            s2["opcoes"] = [o for o in s2["opcoes"] if not o.get("cronico")]
            if all(is_exclusive(o) for o in s2["opcoes"]):
                continue
            for o in s2["opcoes"]:  # an option may mean something narrower once its chronic variants are decided elsewhere
                if o.get("significado_seguranca"):
                    o["significado"] = o["significado_seguranca"]
        out.append(s2)
    return out


def esquema(p: dict, modo: str = "completo") -> dict:
    """JSON Schema for guided decoding: every field only accepts the listed ids."""
    props, req = {}, []
    for s in secoes_do_modelo(p, modo):
        enum = ids_de_resposta(p, s)
        if s.get("multipla"):
            props[s["id"]] = {"type": "array", "items": {"type": "string", "enum": enum}, "uniqueItems": True}
        else:
            props[s["id"]] = {"type": "string", "enum": enum}
        req.append(s["id"])
    oa = p.get("outros_achados")
    if oa:
        sec_ids = [s["id"] for s in p["secoes"]]
        props[oa["campo"]] = {"type": "array", "items": {
            "type": "object", "properties": {"secao": {"type": "string", "enum": sec_ids}, "descricao": {"type": "string"}},
            "required": ["secao", "descricao"], "additionalProperties": False}}
        req.append(oa["campo"])
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": f"{p['id']} v{p['versao']} ({modo})",
            "type": "object", "properties": props, "required": req, "additionalProperties": False}


def prompt(p: dict, modo: str = "completo") -> str:
    """Model prompt: the standard's instruction, one block per section with option ids and meanings, the answer
    format. No example values: small models copy the examples they are shown."""
    intro = p.get("instrucao_modelo_seguranca") if modo == "seguranca" and p.get("instrucao_modelo_seguranca") else p.get("instrucao_modelo", "")
    L = [intro.strip(), ""]
    for s in secoes_do_modelo(p, modo):
        kind = "lista; pode marcar mais de uma" if s.get("multipla") else "marque uma"
        if s.get("multipla") and not s.get("obrigatoria", True):
            kind += "; vazia se não houver"
        L.append(f'"{s["id"]}": {s.get("pergunta") or s["rotulo"]} ({kind})')
        for o in s["opcoes"]:
            if o.get("lado"):
                ids = " ou ".join(f"{o['id']}_{side}" for side in sides(p))
                L.append(f"  - {ids}: {o['significado']}")
            else:
                L.append(f"  - {o['id']}: {o['significado']}")
        if p.get("permitir_incerto", True):
            L.append(f"  - {INCERTO}: não dá para decidir nesta imagem")
        L.append("")
    oa = p.get("outros_achados")
    if oa:
        L.append(f'"{oa["campo"]}": {oa.get("instrucao", "achado relevante que nenhuma opção acima descreve; lista vazia se não houver")}. '
                 'Cada item tem "secao" (id da seção) e "descricao" (frase curta).')
        L.append("")
    fields = []
    for s in secoes_do_modelo(p, modo):
        fields.append(f'"{s["id"]}": ' + ('[<ids>]' if s.get("multipla") else '"<id>"'))
    if oa:
        fields.append(f'"{oa["campo"]}": []')
    L.append("Use só os ids listados, escritos exatamente como estão. Responda só com este JSON, sem texto antes ou depois:")
    L.append("{" + ", ".join(fields) + "}")
    return "\n".join(L).strip() + "\n"


# ---------------------------------------------------------------- reading an answer and writing the report

def _split_id(p: dict, s: dict, rid: str):
    if rid == INCERTO:
        return INCERTO, None
    for o in s["opcoes"]:
        if rid == o["id"] and not o.get("lado"):
            return o["id"], None
        if o.get("lado"):
            for side in sides(p):
                if rid == f"{o['id']}_{side}":
                    return o["id"], side
    raise PadraoError(f"{s['id']}: id desconhecido {rid!r}")


def ler_resposta(p: dict, resposta: dict, modo: str = "completo") -> dict:
    """Validate a model answer strictly (no guessing of misspelled ids). Returns
    {"escolhas": {secao: [(opcao, lado)]}, "incertos": [...], "outros": [...], "problemas": [...]}.
    Any problem means the exam is held and gets no pre-report text from this answer."""
    out = {"escolhas": {}, "incertos": [], "outros": [], "problemas": []}
    if not isinstance(resposta, dict):
        out["problemas"].append("resposta não é um objeto JSON")
        return out
    secs = secoes_do_modelo(p, modo)
    known = {s["id"] for s in secs} | ({p["outros_achados"]["campo"]} if p.get("outros_achados") else set())
    for k in resposta:
        if k not in known:
            out["problemas"].append(f"campo desconhecido: {k}")
    for s in secs:
        v = resposta.get(s["id"])
        if v is None:
            out["problemas"].append(f"{s['id']}: sem resposta")
            continue
        if bool(s.get("multipla")) != isinstance(v, list):
            out["problemas"].append(f"{s['id']}: " + ("esperava lista" if s.get("multipla") else "esperava um id, veio lista"))
            continue
        vals = v if isinstance(v, list) else [v]
        if not all(isinstance(rid, str) for rid in vals):
            out["problemas"].append(f"{s['id']}: id que não é texto")
            continue
        if s.get("obrigatoria", True) and not vals:
            out["problemas"].append(f"{s['id']}: vazia")
            continue
        picks = []
        for rid in vals:
            try:
                picks.append(_split_id(p, s, rid))
            except PadraoError as e:
                out["problemas"].append(str(e))
        if any(o == INCERTO for o, _ in picks):
            out["incertos"].append(s["id"])
            picks = [x for x in picks if x[0] != INCERTO]
        by = {o["id"]: o for o in s["opcoes"]}
        if len(picks) > 1 and any(is_exclusive(by[o]) for o, _ in picks):
            out["problemas"].append(f"{s['id']}: opção exclusiva combinada com outra")
        out["escolhas"][s["id"]] = picks
    oa = p.get("outros_achados")
    if oa:
        # The field is required and every item must be exactly {"secao": <section id>, "descricao": <text>}.
        # Anything else is a problem: a missing field, null, an empty object or a bare string can never read as
        # "no other finding".
        campo, items = oa["campo"], resposta.get(oa["campo"])
        if campo not in resposta or items is None:
            out["problemas"].append(f"{campo}: sem resposta")
        elif not isinstance(items, list):
            out["problemas"].append(f"{campo}: esperava lista")
        else:
            sec_ids = {s["id"] for s in p["secoes"]}
            for i in items:
                if (isinstance(i, dict) and set(i) == {"secao", "descricao"}
                        and isinstance(i["secao"], str) and i["secao"] in sec_ids
                        and isinstance(i["descricao"], str) and i["descricao"].strip()):
                    out["outros"].append(i)
                else:
                    out["problemas"].append(f"{campo}: item fora do formato")
                    out["outros"].append({"secao": "?", "descricao": ""})
    return out


def decisao(p: dict, lida: dict) -> dict:
    """Triage from a read answer: held when any problem, uncertain section, barring option or other finding."""
    motivos = list(lida["problemas"])
    motivos += [f"{s}: incerto" for s in lida["incertos"]]
    for sid, picks in lida["escolhas"].items():
        by = {o["id"]: o for o in next(s for s in p["secoes"] if s["id"] == sid)["opcoes"]}
        motivos += [f"{sid}: {o}" + (f" ({side})" if side else "") for o, side in picks if by[o].get("barra")]
    if lida["outros"] and p.get("outros_achados", {}).get("barra", True):
        motivos += [f"outro achado: {i.get('secao', '?')}" for i in lida["outros"]]
    return {"retido": bool(motivos), "motivos": motivos}


def montar_laudo(p: dict, escolhas: dict) -> dict:
    """Write the report from {secao: [(opcao, lado)]} with canonical phrases, in the standard's order.
    Sections missing from `escolhas` (e.g. chronic lines decided elsewhere) fall back to the normal option.
    Returns {"texto": str, "avisos": [...]}; uncertain sections are not given here (the caller holds the exam)."""
    linhas, avisos = [], []
    for s in p["secoes"]:
        by = {o["id"]: o for o in s["opcoes"]}
        picks = escolhas.get(s["id"])
        if picks is None:
            normal = next((o for o in s["opcoes"] if o["id"] == "normal"), None)
            picks = [("normal", None)] if normal and s.get("obrigatoria", True) else []
        for oid, side in picks:
            o = by[oid]
            frase = o.get("frase") or o.get("frase_fixa") or (o.get("frases") or [None])[0]
            if not frase:
                continue  # option that writes no line
            linhas.append(_with_period(preencher_lado(p, frase, side)))
    return {"texto": "\n".join(linhas), "avisos": avisos}


def combinar(p: dict, escolhas: dict, cronicos: dict) -> dict:
    """Merge the chronic-line step into the safety answer. Chronic picks can only ADD: they replace an exclusive
    'normal' pick or join a multiple section; they never remove or replace a non-normal (e.g. barring) pick.
    Only options flagged 'cronico' are accepted from `cronicos`."""
    out = {k: list(v) for k, v in escolhas.items()}
    for s in p["secoes"]:
        add = cronicos.get(s["id"]) or []
        if not add:
            continue
        by = {o["id"]: o for o in s["opcoes"]}
        for oid, _ in add:
            if oid not in by or not by[oid].get("cronico"):
                raise PadraoError(f"{s['id']}: {oid!r} não é opção crônica")
        cur = out.get(s["id"])
        if cur is None:
            cur = [("normal", None)] if "normal" in by and s.get("obrigatoria", True) else []
        if s.get("multipla"):
            out[s["id"]] = [x for x in cur if not is_exclusive(by[x[0]])] + [x for x in add if x not in cur]
        elif all(is_exclusive(by[o]) for o, _ in cur):
            out[s["id"]] = add[:1]
        else:
            out[s["id"]] = cur
    return out


# ---------------------------------------------------------------- round trip on the service's own reports

def laudo_para_escolhas(p: dict, linhas: list[str]) -> tuple[dict, list[str]]:
    """Map an existing report to choices (used to test the standard against the reports it came from)."""
    escolhas, sobra = {}, []
    for line in linhas:
        hit = None
        for s in p["secoes"]:
            for o in s["opcoes"]:
                for f in o.get("frases", []):
                    rx = _pattern(p, f)
                    m = rx.match(line)
                    if m:
                        side = None
                        if "lado" in m.groupdict() and m.group("lado"):
                            side = _side_words(p).get(m.group("lado").lower())
                        hit = (s["id"], o["id"], side)
                        break
                if hit:
                    break
            if hit:
                break
        if hit:
            escolhas.setdefault(hit[0], []).append((hit[1], hit[2]))
        else:
            sobra.append(line)
    return escolhas, sobra


def ida_e_volta(p: dict, laudos: list[list[str]]) -> dict:
    """For each report: map to choices, write it back with canonical phrases, compare. 'identico' = same lines
    in the same order after standardization; 'mudou_grafia' = only synonym variants were replaced."""
    res = collections.Counter()
    exemplos = collections.Counter()
    for rep in laudos:
        esc, sobra = laudo_para_escolhas(p, rep)
        if sobra:
            res["com_linha_sem_opcao"] += 1
            continue
        got = montar_laudo(p, {k: v for k, v in esc.items()} | {s["id"]: [] for s in p["secoes"] if s["id"] not in esc and not s.get("obrigatoria", True)})["texto"].split("\n")
        want = [_with_period(l) for l in rep]
        if got == want:
            res["identico"] += 1
        elif len(got) == len(want):
            res["mudou_grafia"] += 1
            for g, w in zip(got, want):
                if g != w:
                    exemplos[(w, g)] += 1
        else:
            res["mudou_linhas"] += 1
    return {"contagem": dict(res), "trocas_de_grafia": [{"de": w, "para": g, "n": n} for (w, g), n in exemplos.most_common()]}


# ---------------------------------------------------------------- strict reading of the raw model text

def extrair_json(texto: str) -> tuple[dict | None, list[str]]:
    """The JSON object inside a model answer (text before or after it, such as a code fence, is ignored).
    A key written twice is a problem: silently keeping the last value could replace a finding by "normal"."""
    m = re.search(r"\{.*\}", texto or "", re.S)
    if not m:
        return None, ["sem JSON na resposta"]
    repetidas: list[str] = []

    def pares(itens):
        chaves = [k for k, _ in itens]
        repetidas.extend(sorted({k for k in chaves if chaves.count(k) > 1}))
        return dict(itens)
    try:
        obj = json.loads(m.group(0), object_pairs_hook=pares)
    except json.JSONDecodeError as e:
        return None, [f"JSON inválido: {e.msg}"]
    if not isinstance(obj, dict):
        return None, ["resposta não é um objeto JSON"]
    return obj, [f"chave repetida: {k}" for k in repetidas]


def ler_texto(p: dict, texto: str, modo: str = "completo") -> dict:
    """`ler_resposta` straight from the raw model text. Never raises: every defect becomes a problem."""
    obj, problemas = extrair_json(texto)
    if obj is None:
        return {"escolhas": {}, "incertos": [], "outros": [], "problemas": problemas}
    lida = ler_resposta(p, obj, modo)
    lida["problemas"] = problemas + lida["problemas"]
    return lida


# ---------------------------------------------------------------- policy: what holds an exam

def politica_de(p: dict) -> dict:
    """The policy written in the standard itself: {"barra": {"secao.opcao": bool}, "outros_achados": bool}."""
    return {"barra": {f"{s['id']}.{o['id']}": bool(o.get("barra")) for s in p["secoes"] for o in s["opcoes"]},
            "outros_achados": bool(p.get("outros_achados", {}).get("barra", True))}


def aplicar_politica(p: dict, politica: dict | None) -> dict:
    """A copy of the standard with another policy. Only `barra` flags change: the prompt, the ids and the
    phrases stay the same, so stored model answers can be judged again without calling any model."""
    if not politica:
        return p
    c = copy.deepcopy(p)
    conhecidas = politica_de(c)["barra"]
    for chave, valor in (politica.get("barra") or {}).items():
        if chave not in conhecidas:
            raise PadraoError(f"a política cita uma opção que o padrão não tem: {chave}")
        sid, oid = chave.split(".", 1)
        next(o for s in c["secoes"] if s["id"] == sid for o in s["opcoes"] if o["id"] == oid)["barra"] = bool(valor)
    if "outros_achados" in politica and c.get("outros_achados"):
        c["outros_achados"]["barra"] = bool(politica["outros_achados"])
    return c
