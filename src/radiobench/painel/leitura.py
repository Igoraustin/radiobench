"""The page where a radiologist reads an exam again, blind. It runs on this machine only (loopback).

The page shows one exam at a time: the image the model received and the same form the model fills in.
It never shows the original report, any model answer, or why the exam is in the list.
"""
from __future__ import annotations

import html
import json
import secrets
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from radiobench.avaliacao import releitura
from radiobench.entrada import conferir as conf
from radiobench.estudo import Estudo
from radiobench.padrao import motor as P

OUTROS = 3  # rows offered for findings that no option describes

ESTILO = """
body{font:15px/1.45 system-ui,Segoe UI,Arial,sans-serif;margin:0;color:#1c1c1c;background:#f4f4f4}
header{background:#1c1c1c;color:#fff;padding:8px 16px;display:flex;gap:18px;align-items:baseline}
header b{font-size:16px} header span{color:#bbb;font-size:13.5px}
main{display:flex;gap:14px;padding:12px;align-items:flex-start}
#quadro{flex:1 1 60%;background:#000;height:calc(100vh - 150px);min-height:420px;overflow:hidden;position:sticky;top:8px;cursor:grab}
#quadro img{transform-origin:0 0;user-select:none;-webkit-user-drag:none;max-width:none}
#controles{display:flex;gap:14px;align-items:center;flex-wrap:wrap;padding:6px 12px;font-size:13.5px;color:#444}
form{flex:1 1 40%;max-width:520px;background:#fff;padding:12px 16px;border:1px solid #d5d5d5}
fieldset{border:0;border-top:1px solid #e2e2e2;margin:0;padding:10px 0} legend{font-weight:600;padding:0}
label{display:block;padding:2px 0} .linha{display:flex;gap:6px;margin:4px 0} .linha input{flex:1}
button{font:inherit;padding:8px 18px;margin-top:10px;cursor:pointer} .erro{color:#a61b1b;font-weight:600}
.meta{color:#555;font-size:13.5px}
@media (max-width:1000px){main{flex-direction:column;align-items:stretch}
 #quadro{flex:none;height:65vh;position:static} form{max-width:none;flex:none}}
"""

VISOR = """
const q=document.getElementById('quadro'),im=document.getElementById('im');let z=1,x=0,y=0,arr=null;
function aplicar(){im.style.transform=`translate(${x}px,${y}px) scale(${z})`;
 im.style.filter=`brightness(${br.value}%) contrast(${ct.value}%) invert(${inv.checked?1:0})`;}
function caber(){z=Math.min(q.clientWidth/im.naturalWidth,q.clientHeight/im.naturalHeight);
 x=(q.clientWidth-im.naturalWidth*z)/2;y=(q.clientHeight-im.naturalHeight*z)/2;aplicar();}
im.addEventListener('load',caber);if(im.complete&&im.naturalWidth)caber();window.addEventListener('resize',caber);
q.addEventListener('wheel',e=>{e.preventDefault();const r=q.getBoundingClientRect(),px=e.clientX-r.left,py=e.clientY-r.top,
 f=e.deltaY<0?1.2:1/1.2,n=Math.max(0.05,Math.min(8,z*f));x=px-(px-x)*n/z;y=py-(py-y)*n/z;z=n;aplicar();},{passive:false});
q.addEventListener('mousedown',e=>{arr=[e.clientX-x,e.clientY-y];q.style.cursor='grabbing';});
window.addEventListener('mousemove',e=>{if(arr){x=e.clientX-arr[0];y=e.clientY-arr[1];aplicar();}});
window.addEventListener('mouseup',()=>{arr=null;q.style.cursor='grab';});
for(const c of [br,ct,inv])c.addEventListener('input',aplicar);
document.getElementById('um').addEventListener('click',()=>{z=1;x=0;y=0;aplicar();});
document.getElementById('cab').addEventListener('click',()=>{br.value=100;ct.value=100;inv.checked=false;caber();});
"""


def imagem_do_exame(estudo: Estudo, exame: str) -> Path | None:
    """The image a model receives for this exam (the study's view), from the record `conferir` wrote."""
    resumo = conf.ler(estudo.saida) or {}
    ficha = estudo.saida / "imagens" / exame / "exame.json"
    try:
        dados = json.loads(ficha.read_text(encoding="utf-8"))
        nivel3 = next(i for i in dados["imagens"] if i["incidencia"] == resumo.get("incidencia"))["nivel3"]
    except (OSError, json.JSONDecodeError, KeyError, StopIteration):
        return None
    caminho = (ficha.parent / nivel3["arquivo"]) if nivel3.get("copia") else (estudo.pasta / nivel3["arquivo"])
    return caminho if caminho.is_file() else None


def resposta_do_formulario(padrao: dict, campos: dict[str, list[str]]) -> dict:
    """The form fields as the same answer object a model gives. Nothing is corrected here: the strict
    reader of the standard decides whether it is valid."""
    resposta: dict = {}
    for s in P.secoes_do_modelo(padrao):
        marcados = campos.get(f"s:{s['id']}", [])
        if s.get("multipla"):
            resposta[s["id"]] = marcados
        elif marcados:
            resposta[s["id"]] = marcados[0]
    oa = padrao.get("outros_achados")
    if oa:
        resposta[oa["campo"]] = [{"secao": (campos.get(f"os:{i}") or [""])[0], "descricao": (campos.get(f"od:{i}") or [""])[0].strip()}
                                 for i in range(OUTROS) if (campos.get(f"od:{i}") or [""])[0].strip()]
    return resposta


def _opcoes(padrao: dict, s: dict) -> list[tuple[str, str]]:
    """(id sent, text shown) for a section: every option, one per side when it has sides, then `incerto`."""
    saida = []
    for o in s["opcoes"]:
        if o.get("lado"):
            saida += [(f"{o['id']}_{lado}", f"{o['significado']} · {lado}") for lado in P.sides(padrao)]
        else:
            saida.append((o["id"], o["significado"]))
    if padrao.get("permitir_incerto", True):
        saida.append((P.INCERTO, "não dá para decidir nesta imagem"))
    return saida


def pagina_do_exame(padrao: dict, exame: str, posicao: int, total: int, lidos: int, ficha: str,
                    marcado: dict | None = None, problemas: list[str] | None = None) -> str:
    """One exam: image on the left, form on the right. `marcado` keeps what the reader had chosen when the
    form came back with a problem."""
    e, marcado = html.escape, marcado or {}
    partes = []
    if problemas:
        partes.append("<p class=erro>Não gravei: " + e("; ".join(problemas)) + ". Corrija e grave de novo.</p>")
    for s in P.secoes_do_modelo(padrao):
        escolhido = marcado.get(s["id"])
        escolhidos = escolhido if isinstance(escolhido, list) else [escolhido]
        tipo = "checkbox" if s.get("multipla") else "radio"
        dica = " (pode marcar mais de uma)" if s.get("multipla") else ""
        linhas = "".join(f'<label><input type={tipo} name="s:{e(s["id"])}" value="{e(v)}"{" checked" if v in escolhidos else ""}> {e(t)}</label>'
                         for v, t in _opcoes(padrao, s))
        partes.append(f"<fieldset><legend>{e(s.get('pergunta') or s['rotulo'])}{dica}</legend>{linhas}</fieldset>")
    oa = padrao.get("outros_achados")
    if oa:
        ja = marcado.get(oa["campo"]) or []
        linhas = ""
        for i in range(OUTROS):
            item = ja[i] if i < len(ja) else {}
            sel = "".join(f'<option value="{e(s["id"])}"{" selected" if s["id"] == item.get("secao") else ""}>{e(s["rotulo"])}</option>'
                          for s in padrao["secoes"])
            linhas += (f'<div class=linha><select name="os:{i}">{sel}</select>'
                       f'<input name="od:{i}" value="{e(item.get("descricao", ""))}" placeholder="descreva em poucas palavras"></div>')
        partes.append(f"<fieldset><legend>Outro achado que nenhuma opção acima descreve</legend>{linhas}"
                      "<p class=meta>Deixe em branco se não houver.</p></fieldset>")
    corpo = f"""<header><b>Releitura cega</b><span>caso {posicao} de {total} · {lidos} lidos · exame {e(exame)}</span></header>
<div id=controles><span>Roda do mouse: zoom. Arrastar: mover.</span>
<label>Brilho <input type=range id=br min=30 max=250 value=100></label>
<label>Contraste <input type=range id=ct min=30 max=300 value=100></label>
<label><input type=checkbox id=inv> Inverter</label>
<button type=button id=um style="margin:0;padding:3px 10px">Tamanho real</button>
<button type=button id=cab style="margin:0;padding:3px 10px">Recomeçar</button></div>
<main><div id=quadro><img id=im src="/imagem?e={e(exame)}" alt="imagem do exame"></div>
<form method=post action="/gravar"><input type=hidden name=exame value="{e(exame)}"><input type=hidden name=ficha value="{e(ficha)}">
<p class=meta>Leia como leria no dia a dia. Você não vê o laudo original nem a resposta de nenhum modelo.</p>
{''.join(partes)}<button type=submit>Gravar e ir para o próximo</button></form></main><script>{VISOR}</script>"""
    return _moldura(corpo)


def pagina_final(lidos: int, total: int) -> str:
    return _moldura(f"<header><b>Releitura cega</b><span>{lidos} de {total} lidos</span></header>"
                    "<main><div style='background:#fff;padding:24px;border:1px solid #d5d5d5'><h2>Lista terminada.</h2>"
                    "<p>Todas as leituras estão gravadas. Pode fechar esta página e parar o comando com Ctrl+C.</p>"
                    "<p>Para ver o resultado: <code>radiobench painel</code>.</p></div></main>")


def _moldura(corpo: str) -> str:
    return (f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><title>RadioBench · releitura</title>'
            f"<style>{ESTILO}</style></head><body>{corpo}</body></html>")


def servir(estudo: Estudo, padrao: dict, porta: int):
    """The reading server, bound to loopback. Returns the server; the caller runs `serve_forever()`."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    ficha = secrets.token_urlsafe(16)  # a form posted from anywhere but this page is refused

    class Pagina(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _enviar(self, corpo: bytes, tipo: str = "text/html; charset=utf-8", status: int = 200):
            self.send_response(status)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corpo)

        def _caso(self, exame: str | None, marcado=None, problemas=None):
            lista = releitura.ler_lista(estudo) or []
            seguinte, lidos, total = releitura.proximo(estudo)
            exame = exame if exame in lista else seguinte
            if exame is None:
                return self._enviar(pagina_final(lidos, total).encode("utf-8"))
            self._enviar(pagina_do_exame(padrao, exame, lista.index(exame) + 1, total, lidos, ficha, marcado, problemas).encode("utf-8"))

        def do_GET(self):
            url = urlparse(self.path)
            pedido = (parse_qs(url.query).get("e") or [None])[0]
            if url.path == "/imagem":
                caminho = imagem_do_exame(estudo, pedido) if pedido in (releitura.ler_lista(estudo) or []) else None
                if caminho is None:
                    return self._enviar(b"", "text/plain", 404)
                tipo = "image/jpeg" if caminho.suffix.lower() in (".jpg", ".jpeg") else "image/png"
                return self._enviar(caminho.read_bytes(), tipo)
            if url.path != "/":
                return self._enviar(b"", "text/plain", 404)
            self._caso(pedido)

        def do_POST(self):
            campos = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"), keep_blank_values=True)
            if urlparse(self.path).path != "/gravar" or (campos.get("ficha") or [""])[0] != ficha:
                return self._enviar(b"", "text/plain", 403)
            exame = (campos.get("exame") or [""])[0]
            resposta = resposta_do_formulario(padrao, campos)
            problemas = releitura.gravar_leitura(estudo, padrao, exame, resposta)
            if problemas:
                return self._caso(exame, resposta, problemas)
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()

    return ThreadingHTTPServer(("127.0.0.1", porta), Pagina)
