"""Rodadas de mentira, com dados fictícios, para ver o painel funcionando sem ir ao SEI.

    uv run corrin --demo

Escreve em `demo/<projeto>/` usando o mesmo `Diario` dos programas de verdade: é também o
exemplo de como um programa novo fala com o painel.
"""
from __future__ import annotations

import random
import shutil
import threading
import time
from pathlib import Path

from .diario import Diario

CAIXA, PADRAO = "Caixa Fictícia", "Auto de Infração"


def _numero(i: int) -> str:
    return f"99999.{i:06d}/2026-00"


def lista_da_caixa(pasta: Path, total: int = 1983, passo: float = 0.7) -> None:
    """Omnius navega e Agamemnon grava: os dois contam a mesma rodada, cada um do seu lado."""
    comuns = dict(tarefa=f"Lista da caixa {CAIXA}", caixa=CAIXA, caixa_padrao=PADRAO, unidade="processos", eco=False)
    omnius = Diario("omnius", pasta / "omnius", etapas=["Entrar no SEI", "Abrir a caixa", "Ler as páginas"], **comuns)
    agamemnon = Diario("agamemnon", pasta / "agamemnon", destino=r"C:\dados-ficticios\agamemnon\caixas\Caixa Fictícia",
                       etapas=["Entrar no SEI", "Abrir a caixa", "Ler a lista de processos",
                               "Conferir o total com o SEI", "Gravar o CSV"], **comuns)
    omnius.inicio("entrando no SEI (https://sei.exemplo)", etapa=0)
    agamemnon.inicio("pedindo a lista ao Omnius", etapa=0)
    time.sleep(passo * 2)
    omnius.diga(f"sessão aberta na caixa {CAIXA}; só a tela de controle de processos será pedida", etapa=1)
    agamemnon.diga(f"sessão aberta na caixa {CAIXA}", etapa=1)
    paginas = -(-total // 100)
    for p in range(1, paginas + 1):
        time.sleep(passo)
        lidos = min(total, p * 100)
        texto = f"página {p} de {paginas}: {lidos - (p - 1) * 100} processos · até {_numero(lidos)}"
        omnius.diga(texto, etapa=2, feitos=lidos, total=total)
        agamemnon.diga(texto, etapa=2, feitos=lidos, total=total)
    omnius.fim(f"{total} processos da caixa lidos em {paginas + 2} requisições", feitos=total, total=total)
    time.sleep(passo)
    agamemnon.diga(f"total confere com o SEI: {total}", etapa=3, nivel="ok")
    time.sleep(passo)
    agamemnon.diga("desde a lista anterior: 3 entraram, 1 saiu", etapa=4)
    agamemnon.fim(f"CSV gravado com {total} processos", etapa=4, feitos=total, total=total)


def fila_de_lacunas(pasta: Path, total: int = 60, passo: float = 1.6) -> None:
    """Um trabalho de outro tipo: fila lenta, com erros e contadores próprios."""
    d = Diario("patroclos", pasta / "patroclos", tarefa="Lacunas do GAIJUL (fila fictícia)", unidade="processos",
               etapas=["Montar a fila", "Extrair e gravar"], sem_sinal_apos=20, eco=False)
    d.inicio(f"{total} processos pendentes", etapa=0, feitos=0, total=total)
    gravados = erros = 0
    for i in range(1, total + 1):
        time.sleep(passo * random.uniform(0.6, 1.5))
        if random.random() < 0.12:
            erros += 1
            d.diga(f"[{i}/{total}] {_numero(i)} registro fora do schema", nivel="erro", etapa=1,
                   feitos=i, total=total, erros=erros, contadores={"campos gravados": gravados})
            continue
        novos = random.randint(0, 3)
        gravados += novos
        d.diga(f"[{i}/{total}] {_numero(i)} gravou {novos} campos", etapa=1, feitos=i, total=total,
               erros=erros, contadores={"campos gravados": gravados})
    d.fim(f"fila concluída: {total} processos, {gravados} campos gravados, {erros} erros",
          feitos=total, total=total, erros=erros)


def sem_parar(pasta: Path) -> None:
    """Repete as rodadas para o painel de demonstração ter sempre algo acontecendo."""
    shutil.rmtree(pasta, ignore_errors=True)

    def repetir(rodada, pausa: float) -> None:
        while True:
            rodada(pasta)
            time.sleep(pausa)

    threading.Thread(target=repetir, args=(fila_de_lacunas, 30), daemon=True).start()
    repetir(lista_da_caixa, 12)
