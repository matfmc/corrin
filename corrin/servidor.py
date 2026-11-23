"""Servidor do painel: lê os logs, monta o retrato e o entrega para a página.

    uv run corrin                 painel dos projetos do corrin.toml, em http://127.0.0.1:8765
    uv run corrin --abrir         idem, e abre o navegador
    uv run corrin --demo          rodadas de mentira, para ver o painel sem ir ao SEI
    uv run corrin --porta 9000    outra porta

Só leitura, de ponta a ponta: o servidor só atende GET, só lê arquivos de log e não tem como
falar com os programas que acompanha. Atende apenas este computador (127.0.0.1).

    /               a página
    /api/estado     o retrato em JSON (o que a página desenha)
    /estado.txt     o mesmo retrato em texto puro, para terminal ou para um agente ler
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import webbrowser
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .estado import Estado, em_texto
from .fontes import Fonte, carregar

RAIZ = Path(__file__).resolve().parent.parent
PAGINA = Path(__file__).with_name("pagina.html")


class Painel:
    def __init__(self, fontes: list[Fonte]):
        self.fontes = fontes
        self.estado = Estado([{"projeto": f.projeto, "nome": f.nome, "papel": f.papel, "arte": f.arte,
                               "tipo": f.tipo} for f in fontes])
        self.trava = threading.Lock()

    def ler(self) -> int:
        novos = [ev for f in self.fontes for ev in f.novos()]
        novos.sort(key=lambda ev: ev.get("ts") or "")
        gerais = [(f.projeto, f.config_geral()) for f in self.fontes if f.tipo == "motor"]
        with self.trava:
            for ev in novos:
                self.estado.aplicar(ev)
            for projeto, geral in gerais:
                if geral:
                    self.estado.definir_config(projeto, *geral)
        return len(novos)

    def acompanhar(self, intervalo: float = 0.5) -> None:
        while True:
            try:
                self.ler()
            except Exception as e:   # o painel não cai por causa de um arquivo estranho
                print(f"aviso: leitura dos logs falhou: {e}", file=sys.stderr)
            time.sleep(intervalo)

    def retrato(self) -> dict:
        with self.trava:
            return self.estado.retrato(datetime.now())


def _atendente(painel: Painel):
    class Atendente(BaseHTTPRequestHandler):
        server_version = "Corrin"

        def _responder(self, corpo: bytes, tipo: str, codigo: int = 200) -> None:
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corpo)

        def do_GET(self) -> None:   # noqa: N802 (nome exigido pelo http.server)
            caminho = self.path.split("?", 1)[0]
            if caminho in ("/", "/index.html"):
                self._responder(PAGINA.read_bytes(), "text/html; charset=utf-8")
            elif caminho == "/api/estado":
                self._responder(json.dumps(painel.retrato(), ensure_ascii=False).encode("utf-8"),
                                "application/json; charset=utf-8")
            elif caminho == "/estado.txt":
                self._responder(em_texto(painel.retrato()).encode("utf-8"), "text/plain; charset=utf-8")
            else:
                self._responder(b"nao existe\n", "text/plain; charset=utf-8", HTTPStatus.NOT_FOUND)

        def log_message(self, *args) -> None:   # sem uma linha por pedido no terminal
            pass

    return Atendente


def main(args: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="corrin", description="Painel web local, só de leitura, das coletas do SEI.")
    p.add_argument("--config", type=Path, default=RAIZ / "corrin.toml", help="arquivo com as fontes (padrão: corrin.toml)")
    p.add_argument("--porta", type=int, help="porta em 127.0.0.1 (padrão: a do corrin.toml, ou 8765)")
    p.add_argument("--abrir", action="store_true", help="abre a página no navegador")
    p.add_argument("--demo", action="store_true", help="mostra rodadas simuladas, com dados fictícios")
    op = p.parse_args(args)

    opcoes, fontes = carregar(op.config)
    if op.demo:
        from . import simular
        pasta = RAIZ / "demo"
        for f in fontes:
            f.pasta, f.padrao = pasta / f.projeto, "eventos-*.jsonl"
        simular.preparar(pasta)
        threading.Thread(target=simular.sem_parar, args=(pasta,), daemon=True).start()

    painel = Painel(fontes)
    painel.ler()
    threading.Thread(target=painel.acompanhar, daemon=True).start()

    porta = op.porta or int(opcoes.get("porta", 8765))
    try:
        servidor = ThreadingHTTPServer(("127.0.0.1", porta), _atendente(painel))
    except OSError as e:
        print(f"não consegui abrir a porta {porta}: {e}. O painel já está rodando? Tente --porta.", file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{porta}"
    print(f"Painel no ar: {url}" + ("   (DEMONSTRAÇÃO, dados fictícios)" if op.demo else ""))
    for f in fontes:
        print(f"  lendo {f.nome}: {f.pasta}\\{f.padrao}" + ("" if f.pasta.exists() else "   (pasta ainda não existe)"))
    print(f"  em texto: {url}/estado.txt   ·   Ctrl+C encerra só o painel; as coletas seguem")
    if op.abrir:
        webbrowser.open(url)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\npainel encerrado")
    return 0


if __name__ == "__main__":
    sys.exit(main())
