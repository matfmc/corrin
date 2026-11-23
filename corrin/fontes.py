"""Leitura dos arquivos de log de cada projeto, à medida que crescem.

Cada fonte é uma pasta e um padrão de nome de arquivo. Arquivo `.jsonl` é lido como eventos
do diário (ver `diario.py`); qualquer outro é texto puro, uma linha por evento, e aparece no
painel só como terminal. O painel nunca escreve nesses arquivos nem fala com os programas.
"""
from __future__ import annotations

import json
import re
import time
import tomllib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

RECENTE = 24 * 3600   # ao ligar, só entram arquivos mexidos nas últimas 24 horas
_HORA = re.compile(r"^(\d{2}):(\d{2}):(\d{2})\s+(.*)$")


@dataclass
class Fonte:
    projeto: str
    pasta: Path
    padrao: str = "eventos-*.jsonl"
    nome: str = ""
    papel: str = ""
    arte: str = ""
    tipo: str = "agente"   # "agente" ganha cartão; "motor" ganha a faixa de configuração
    posicoes: dict[Path, int] = field(default_factory=dict)

    def config_geral(self) -> tuple[dict, str] | None:
        """A configuração que o motor publicou em `motor.json`, na pasta de logs dele:
        ({rótulo: valor}, quando foi vista). O motor só publica o que não é segredo."""
        try:
            dados = json.loads((self.pasta / "motor.json").read_text(encoding="utf-8"))
            return dict(dados["config"]), str(dados.get("visto", ""))
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def novos(self, agora: datetime | None = None) -> list[dict]:
        """Eventos das linhas completas que apareceram desde a última leitura."""
        agora = agora or datetime.now()
        eventos: list[dict] = []
        try:
            arquivos = sorted(self.pasta.glob(self.padrao))
        except OSError:
            return eventos
        for arq in arquivos:
            try:
                info = arq.stat()
                if arq not in self.posicoes and time.time() - info.st_mtime > RECENTE:
                    self.posicoes[arq] = info.st_size   # antigo: só o que vier daqui em diante
                    continue
                pos = self.posicoes.get(arq, 0)
                if info.st_size < pos:   # arquivo regravado do zero
                    pos = 0
                if info.st_size == pos:
                    self.posicoes[arq] = pos
                    continue
                with arq.open("rb") as f:
                    f.seek(pos)
                    bloco = f.read()
            except OSError:
                continue
            fim = bloco.rfind(b"\n")
            if fim < 0:   # a linha ainda está sendo escrita
                continue
            self.posicoes[arq] = pos + fim + 1
            texto = bloco[:fim].decode("utf-8", errors="replace")
            for linha in texto.splitlines():
                ev = self._evento(linha.lstrip("﻿").rstrip(), arq, agora)
                if ev:
                    eventos.append(ev)
        return eventos

    def _evento(self, linha: str, arq: Path, agora: datetime) -> dict | None:
        if not linha.strip():
            return None
        if arq.suffix == ".jsonl":
            try:
                ev = json.loads(linha)
                if isinstance(ev, dict) and "texto" in ev:
                    ev.setdefault("projeto", self.projeto)
                    ev["_json"] = True
                    return ev
            except ValueError:
                pass
        # Texto puro: a rodada é o arquivo; a hora vem do começo da linha, se houver.
        ev = {"projeto": self.projeto, "rodada": arq.name, "texto": linha}
        m = _HORA.match(linha)
        if m:
            data = datetime.fromtimestamp(arq.stat().st_mtime).date() if arq.exists() else agora.date()
            ev["ts"] = datetime(data.year, data.month, data.day, int(m[1]), int(m[2]), int(m[3])).isoformat()
            ev["texto"] = m[4]
        baixo = ev["texto"].lower()
        if "erro" in baixo or "falhou" in baixo:
            ev["nivel"] = "erro"
        return ev


def carregar(arquivo: Path) -> tuple[dict, list[Fonte]]:
    """Lê o `corrin.toml`: as opções gerais e as fontes, com as pastas relativas a ele."""
    dados = tomllib.loads(arquivo.read_text(encoding="utf-8"))
    fontes = []
    for f in dados.get("fonte", []):
        pasta = Path(f["pasta"])
        fontes.append(Fonte(
            projeto=f["projeto"], pasta=pasta if pasta.is_absolute() else (arquivo.parent / pasta).resolve(),
            padrao=f.get("padrao", "eventos-*.jsonl"), nome=f.get("nome", f["projeto"].capitalize()),
            papel=f.get("papel", ""), arte=f.get("arte", "").strip("\n"), tipo=f.get("tipo", "agente")))
    return dados, fontes
