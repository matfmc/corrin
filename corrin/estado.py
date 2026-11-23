"""O que o painel mostra, calculado a partir dos eventos.

O servidor aplica cada evento aqui e entrega o retrato pronto, já com os textos em português.
A página só desenha esse retrato, e `/estado.txt` é o mesmo retrato em texto: quem lê um vê
exatamente o que o outro mostra.

Há dois tipos de projeto. O **agente** (Agamemnon, Patroclos) é quem tem um trabalho a fazer e
ganha um cartão. O **motor** (Omnius) é quem navega no SEI a serviço dos agentes: não ganha
cartão de andamento, e sim uma faixa com a configuração em vigor. O que o motor faz para um
agente aparece dentro do cartão desse agente; só uma rodada direta do motor, sem agente,
aparece na faixa dele.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

LINHAS = 1500         # linhas de terminal guardadas por rodada
HISTORICO = 60        # rodadas guardadas para a lista do dia
SEM_SINAL = 180       # segundos de silêncio até avisar, se a rodada não disser outro valor

JANELA_DO_RITMO = 30   # segundos: o ritmo mostrado é o dos últimos 30 s, enquanto a rodada anda
DIRETA_RECENTE = 1800  # a rodada direta do motor sai da faixa dele depois de 30 minutos parada

ROTULOS = {"rodando": "rodando", "concluido": "concluído", "parcial": "concluído com pendências",
           "erro": "parou com erro", "sem_sinal": "sem sinal", "parado": "parado", "interrompida": "interrompida"}
_CAMPOS = ("tarefa", "caixa", "caixa_padrao", "unidade", "feitos", "total", "erros", "etapas",
           "etapa", "destino", "sem_sinal_apos", "estado", "chamador", "rodada_chamador")


def milhar(n) -> str:
    return f"{n:,}".replace(",", ".") if isinstance(n, int) else str(n)


def duracao(segundos: float) -> str:
    s = max(0, int(segundos))
    if s >= 3600:
        return f"{s // 3600}h{s % 3600 // 60:02d}"
    return f"{s // 60} min {s % 60:02d} s" if s >= 60 else f"{s} s"


def _hora(texto: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(texto) if texto else None
    except ValueError:
        return None


@dataclass
class Rodada:
    projeto: str
    id: str
    inicio: datetime
    ultimo: datetime
    estruturada: bool = False   # veio algum evento em JSON (e não só linhas de texto)
    campos: dict = field(default_factory=dict)
    contadores: dict = field(default_factory=dict)
    config: dict = field(default_factory=dict)
    canais: dict = field(default_factory=dict)   # canal (a sessão) -> o que ele faz agora
    acumulados: deque = field(default_factory=lambda: deque(maxlen=4000))   # (hora, {nome: total})
    linhas: deque = field(default_factory=lambda: deque(maxlen=LINHAS))
    erros_vistos: int = 0
    primeiro_ponto: tuple[datetime, float] | None = None   # (hora, feitos) do primeiro andamento
    ultimo_ponto: tuple[datetime, float] | None = None
    etapa_do_ponto: object = None

    def aplicar(self, ev: dict, seq: int, quando: datetime) -> None:
        self.ultimo = max(self.ultimo, quando)
        self.estruturada = self.estruturada or bool(ev.get("_json"))
        for campo in _CAMPOS:
            if ev.get(campo) is not None:
                self.campos[campo] = ev[campo]
        if isinstance(ev.get("contadores"), dict):
            self.contadores.update(ev["contadores"])
        if isinstance(ev.get("config"), dict):
            self.config.update({str(k): str(v) for k, v in ev["config"].items()})
        nivel = ev.get("nivel") if ev.get("nivel") in ("ok", "aviso", "erro") else "info"
        if nivel == "erro":
            self.erros_vistos += 1
        if isinstance(ev.get("feitos"), (int, float)):
            ponto = (quando, float(ev["feitos"]))
            # A velocidade é a da etapa em andamento: ao mudar de etapa, a conta recomeça.
            if self.primeiro_ponto is None or ev.get("etapa") != self.etapa_do_ponto:
                self.primeiro_ponto, self.etapa_do_ponto = ponto, ev.get("etapa")
            self.ultimo_ponto = ponto
        if isinstance(ev.get("acumulados"), dict):
            self.acumulados.append((quando, {str(k): float(v) for k, v in ev["acumulados"].items()
                                             if isinstance(v, (int, float))}))
        texto = str(ev.get("texto") or "").rstrip()
        if ev.get("canal") is not None and texto:
            self.canais[str(ev["canal"])] = {"canal": str(ev["canal"]), "hora": f"{quando:%H:%M:%S}", "texto": texto}
        # `eco_do_motor`: o agente só repetiu o que o motor já contou; valem os números, não a linha.
        if texto and not ev.get("eco_do_motor") and not ev.get("sem_linha"):
            self.linhas.append({"seq": seq, "hora": f"{quando:%H:%M:%S}", "texto": texto, "nivel": nivel,
                                "origem": ""})

    # -- leitura ---------------------------------------------------------------

    @property
    def chamador(self) -> str:
        return str(self.campos.get("chamador") or "")

    def status(self, agora: datetime) -> str:
        estado = self.campos.get("estado")
        if estado == "fim":
            feitos, total = self.campos.get("feitos"), self.campos.get("total")
            faltou = isinstance(feitos, (int, float)) and isinstance(total, (int, float)) and feitos < total
            return "parcial" if faltou else "concluido"
        if estado == "falhou":
            return "erro"
        silencio = (agora - self.ultimo).total_seconds()
        if silencio <= float(self.campos.get("sem_sinal_apos") or SEM_SINAL):
            return "rodando"
        # Só quem avisou que começou pode ser cobrado por não avisar que terminou.
        return "sem_sinal" if self.estruturada else "parado"

    def velocidade(self) -> float | None:
        """Itens por segundo, entre o primeiro e o último andamento."""
        if not self.primeiro_ponto or not self.ultimo_ponto:
            return None
        (t0, f0), (t1, f1) = self.primeiro_ponto, self.ultimo_ponto
        tempo = (t1 - t0).total_seconds()
        return (f1 - f0) / tempo if tempo > 0 and f1 > f0 else None

    def ritmos(self, agora: datetime, rodando: bool) -> list[dict]:
        """O ritmo de cada total acumulado: nos últimos segundos, se a rodada anda; a média
        da rodada, se já parou. [{"rotulo": "documentos/s", "valor": "12,3"}]"""
        if len(self.acumulados) < 2:
            return []
        fim_t, fim = self.acumulados[-1]
        if rodando:
            # Se ninguém avisou nada nos últimos segundos, o ritmo de agora é zero, e não o de antes.
            fim_t = max(fim_t, agora)
            inicio_t, inicio = next(((t, v) for t, v in self.acumulados
                                     if (fim_t - t).total_seconds() <= JANELA_DO_RITMO), self.acumulados[-1])
            if (fim_t - inicio_t).total_seconds() < 5:   # janela curta demais: usa o que houver antes
                inicio_t, inicio = self.acumulados[max(0, len(self.acumulados) - 200)]
        else:
            inicio_t, inicio = self.acumulados[0]
        tempo = (fim_t - inicio_t).total_seconds()
        if tempo <= 0:
            return []
        saida = []
        for nome, total in fim.items():
            por_s = max(0.0, total - inicio.get(nome, 0.0)) / tempo
            valor = f"{por_s:.1f}" if por_s < 100 else f"{por_s:.0f}"
            saida.append({"rotulo": f"{nome}/s", "valor": valor.replace(".", ",")})
        return saida

    def retrato(self, agora: datetime) -> dict:
        c, status = self.campos, self.status(agora)
        unidade = c.get("unidade") or "itens"
        feitos, total = c.get("feitos"), c.get("total")
        erros = c["erros"] if isinstance(c.get("erros"), int) else self.erros_vistos
        vel = self.velocidade()
        fim = self.ultimo if status != "rodando" else agora
        velocidade = falta = None
        if status != "rodando":
            # Rodada parada: vale a média da rodada inteira, e não o ritmo da última etapa.
            total_s = (self.ultimo - self.inicio).total_seconds()
            vel = feitos / total_s if isinstance(feitos, (int, float)) and feitos and total_s > 0 else None
        if vel:
            velocidade = f"{vel:.0f} {unidade[:4]}/s" if vel >= 1 else f"{vel * 60:.1f} {unidade[:4]}/min"
            if status == "rodando" and isinstance(total, (int, float)) and total > (feitos or 0):
                falta = duracao((total - feitos) / vel)
        silencio = (agora - self.ultimo).total_seconds()
        rotulo = ROTULOS[status] + (f" há {duracao(silencio)}" if status == "sem_sinal" else "")

        etapas = []
        nomes = c.get("etapas") if isinstance(c.get("etapas"), list) else []
        atual = c.get("etapa") if isinstance(c.get("etapa"), int) else -1
        for i, nome in enumerate(nomes):
            if status in ("concluido", "parcial") or i < atual:
                situacao = "feita"
            elif i == atual:
                situacao = "falhou" if status == "erro" else "atual"
            else:
                situacao = "pendente"
            etapas.append({"nome": str(nome), "situacao": situacao})

        tem_total = isinstance(total, (int, float)) and total > 0 and isinstance(feitos, (int, float))
        return {
            "rodada": self.id, "status": status, "status_texto": rotulo,
            "tarefa": c.get("tarefa") or "", "caixa": c.get("caixa"),
            "caixa_fora_da_padrao": bool(c.get("caixa") and c.get("caixa_padrao") and c["caixa"] != c["caixa_padrao"]),
            "caixa_padrao": c.get("caixa_padrao"), "unidade": unidade,
            "feitos": feitos, "total": total,
            "feitos_texto": milhar(feitos) if feitos is not None else None,
            "total_texto": milhar(total) if total is not None else None,
            "pct": round(100 * feitos / total, 1) if tem_total else None,
            "erros": erros, "velocidade": velocidade, "falta": falta,
            "tempo": duracao((fim - self.inicio).total_seconds()),
            "inicio": f"{self.inicio:%H:%M}", "ultimo": f"{self.ultimo:%H:%M:%S}",
            "etapas": etapas, "contadores": {str(k): milhar(v) for k, v in self.contadores.items()},
            "destino": c.get("destino"), "linhas": list(self.linhas),
            "ritmos": self.ritmos(agora, status == "rodando"),
            # Uma linha por sessão, só enquanto a rodada anda: depois, o que vale é o resultado.
            "sessoes": (sorted(self.canais.values(), key=lambda s: (len(s["canal"]), s["canal"]))
                        if status == "rodando" else []),
        }


_SEM_RODADA = {"status": "parado", "status_texto": "parado", "tarefa": "", "linhas": [], "etapas": [],
               "contadores": {}, "sessoes": [], "ritmos": []}


class Estado:
    """Todas as rodadas conhecidas, por projeto. Quem chama cuida da trava entre threads."""

    def __init__(self, projetos: list[dict]):
        # projetos: [{"projeto", "nome", "papel", "arte", "tipo"}], na ordem em que aparecem
        self.projetos = {p["projeto"]: {"tipo": "agente", **p} for p in projetos}
        self.rodadas: dict[tuple[str, str], Rodada] = {}
        self.config_geral: dict[str, dict] = {}   # motor -> {"visto": texto, "itens": {rótulo: valor}}
        self.seq = 0

    def definir_config(self, projeto: str, itens: dict, visto: str = "") -> None:
        """A configuração geral de um motor, como ele mesmo a publicou (sem segredos)."""
        self.config_geral[projeto] = {"visto": visto, "itens": {str(k): str(v) for k, v in itens.items()}}

    def aplicar(self, ev: dict, agora: datetime | None = None) -> None:
        projeto = str(ev.get("projeto") or "")
        if not projeto:
            return
        if projeto not in self.projetos:   # programa novo, que o painel ainda não conhecia
            self.projetos[projeto] = {"projeto": projeto, "nome": projeto.capitalize(), "papel": "", "arte": "",
                                      "tipo": "agente"}
        quando = _hora(ev.get("ts")) or agora or datetime.now()
        chave = (projeto, str(ev.get("rodada") or "sem-rodada"))
        rodada = self.rodadas.get(chave)
        if rodada is None:
            rodada = self.rodadas[chave] = Rodada(projeto=projeto, id=chave[1], inicio=quando, ultimo=quando)
            if len(self.rodadas) > HISTORICO:
                mais_antiga = min(self.rodadas, key=lambda k: self.rodadas[k].ultimo)
                del self.rodadas[mais_antiga]
        self.seq += 1
        rodada.aplicar(ev, self.seq, quando)
        # O motor trabalhando para um agente é sinal de vida da rodada do agente: numa rodada
        # longa o agente só espera, e não pode aparecer como "sem sinal" enquanto o motor anda.
        if ev.get("chamador") and ev.get("rodada_chamador"):
            do_agente = self.rodadas.get((str(ev["chamador"]), str(ev["rodada_chamador"])))
            if do_agente is not None:
                do_agente.ultimo = max(do_agente.ultimo, quando)

    # -- retrato ---------------------------------------------------------------

    def _nome(self, projeto: str) -> str:
        return self.projetos.get(projeto, {}).get("nome") or projeto.capitalize()

    def _base(self, chave: str) -> dict:
        info = self.projetos[chave]
        return {"projeto": chave, "nome": info.get("nome") or chave, "papel": info.get("papel") or "",
                "arte": info.get("arte") or ""}

    def _itens(self, motor: str, rodada: Rodada) -> list[dict]:
        """O que uma rodada usou do motor: a caixa, sempre, e o que foi diferente do geral."""
        geral = self.config_geral.get(motor, {}).get("itens", {})
        itens = []
        for rotulo, valor in rodada.config.items():
            difere = geral.get(rotulo) != valor
            if difere or rotulo == "Caixa":
                itens.append({"rotulo": rotulo, "valor": valor, "difere": difere and rotulo in geral})
        if not rodada.config and rodada.campos.get("caixa"):
            itens.append({"rotulo": "Caixa", "valor": str(rodada.campos["caixa"]), "difere": False})
        return itens

    def _motor_do_cartao(self, agente: str, rodada_id: str, agora: datetime) -> dict | None:
        """O que o motor fez (ou está fazendo) a serviço desta rodada do agente."""
        suas = [r for r in self.rodadas.values()
                if self.projetos[r.projeto]["tipo"] == "motor" and r.chamador == agente
                and r.campos.get("rodada_chamador") == rodada_id]
        if not suas:
            return None
        r = max(suas, key=lambda r: r.ultimo)
        ret = r.retrato(agora)
        andamento = {k: ret[k] for k in ("feitos", "total", "feitos_texto", "total_texto", "pct", "velocidade",
                                         "falta", "unidade")}
        linhas = [{**l, "origem": self._nome(r.projeto)} for s in suas for l in s.linhas]
        return {"nome": self._nome(r.projeto), "status": ret["status"], "status_texto": ret["status_texto"],
                "contadores": ret["contadores"], "erros": sum(s.retrato(agora)["erros"] for s in suas),
                "itens": self._itens(r.projeto, r), "andamento": andamento, "linhas": linhas,
                "sessoes": ret["sessoes"], "ritmos": ret["ritmos"]}

    def retrato(self, agora: datetime | None = None) -> dict:
        agora = agora or datetime.now()
        cartoes, motores = [], []
        for chave, info in self.projetos.items():
            suas = [r for r in self.rodadas.values() if r.projeto == chave]
            if info["tipo"] != "motor":
                cartao = self._base(chave)
                if suas:
                    ultima = max(suas, key=lambda r: r.ultimo)
                    cartao.update(ultima.retrato(agora))
                    cartao["motor"] = self._motor_do_cartao(chave, ultima.id, agora)
                    # Enquanto o agente só espera o motor, o andamento que vale é o do motor.
                    if cartao["feitos"] is None and cartao["motor"] and cartao["motor"]["andamento"]["feitos"] is not None:
                        cartao.update(cartao["motor"]["andamento"])
                    if cartao["motor"]:
                        # O terminal do agente mostra tudo: as linhas dele e as do motor, na ordem em
                        # que aconteceram. Os erros do motor contam como erros da rodada.
                        juntas = sorted(cartao["linhas"] + cartao["motor"].pop("linhas"), key=lambda l: l["seq"])
                        cartao["linhas"] = juntas[-LINHAS:]
                        cartao["erros"] = (cartao["erros"] or 0) + cartao["motor"]["erros"]
                        cartao["sessoes"] = cartao["sessoes"] or cartao["motor"]["sessoes"]
                        cartao["ritmos"] = cartao["ritmos"] or cartao["motor"]["ritmos"]
                else:
                    cartao.update(_SEM_RODADA, motor=None)
                cartoes.append(cartao)
                continue

            geral = self.config_geral.get(chave, {})
            motor = self._base(chave)
            motor["config_geral"] = [{"rotulo": k, "valor": v} for k, v in geral.get("itens", {}).items()]
            motor["visto"] = geral.get("visto", "")
            por_agente: dict[str, Rodada] = {}
            for r in suas:
                if r.chamador and (r.chamador not in por_agente or r.ultimo > por_agente[r.chamador].ultimo):
                    por_agente[r.chamador] = r
            motor["por_agente"] = [
                {"agente": self._nome(a), "quando": f"{r.ultimo:%d/%m %H:%M}", "tarefa": r.campos.get("tarefa") or "",
                 "status": r.status(agora), "itens": self._itens(chave, r)}
                for a, r in sorted(por_agente.items(), key=lambda par: par[1].ultimo, reverse=True)]
            diretas = [r for r in suas if not r.chamador]
            ultima_direta = max(diretas, key=lambda r: r.ultimo) if diretas else None
            recente = ultima_direta is not None and (ultima_direta.status(agora) == "rodando"
                                                     or (agora - ultima_direta.ultimo).total_seconds() <= DIRETA_RECENTE)
            motor["direta"] = ultima_direta.retrato(agora) if recente else None
            em_uso = [self._nome(r.chamador) if r.chamador else "direto" for r in suas if r.status(agora) == "rodando"]
            motor["status"] = "rodando" if em_uso else "parado"
            motor["status_texto"] = ("em uso: " + ", ".join(dict.fromkeys(em_uso))) if em_uso else "parado"
            motores.append(motor)

        historico = []
        for r in sorted(self.rodadas.values(), key=lambda r: r.inicio, reverse=True):
            do_motor = self.projetos[r.projeto]["tipo"] == "motor"
            if do_motor and r.chamador:
                continue   # já está contada na rodada do agente que chamou
            ret = r.retrato(agora)
            do_seu_motor = None if do_motor else self._motor_do_cartao(r.projeto, r.id, agora)
            if do_seu_motor:
                ret["erros"] = (ret["erros"] or 0) + do_seu_motor["erros"]
                if ret["feitos"] is None and do_seu_motor["andamento"]["feitos"] is not None:
                    ret.update(do_seu_motor["andamento"])
            # Sem aviso de fim, mas o mesmo projeto já começou outra rodada depois: não travou, foi largada.
            if ret["status"] == "sem_sinal" and any(o.projeto == r.projeto and o.inicio > r.inicio for o in self.rodadas.values()):
                ret["status"], ret["status_texto"] = "interrompida", ROTULOS["interrompida"]
            andamento = (f"{ret['feitos_texto']} de {ret['total_texto']}"
                         if ret["total"] is not None and ret["feitos"] is not None else ret["feitos_texto"] or "")
            historico.append({"projeto": self._nome(r.projeto) + (" (direto)" if do_motor else ""),
                              "tarefa": ret["tarefa"] or "(sem nome)", "inicio": f"{r.inicio:%d/%m %H:%M}",
                              "tempo": ret["tempo"], "status": ret["status"], "status_texto": ret["status_texto"],
                              "andamento": andamento, "erros": ret["erros"]})

        acompanhados = cartoes + [m["direta"] for m in motores if m["direta"]]
        return {"agora": f"{agora:%d/%m/%Y %H:%M:%S}", "seq": self.seq,
                "rodando": sum(1 for c in acompanhados if c["status"] == "rodando"),
                "atencao": sum(1 for c in acompanhados if c["status"] in ("erro", "sem_sinal")),
                "projetos": cartoes, "motores": motores, "rodadas": historico}


def _rodada_em_texto(c: dict, linhas: int) -> list[str]:
    saida = []
    if c.get("caixa"):
        saida.append(f"   caixa: {c['caixa']}" + (f"  (FORA DA PADRÃO: {c['caixa_padrao']})" if c.get("caixa_fora_da_padrao") else ""))
    if c.get("feitos") is not None:
        partes = [f"{c['feitos_texto']}" + (f" de {c['total_texto']}" if c.get("total") is not None else "") + f" {c['unidade']}"]
        if c.get("pct") is not None:
            partes.append(f"{c['pct']}%")
        partes += [x for x in (c.get("velocidade"), f"faltam {c['falta']}" if c.get("falta") else None) if x]
        saida.append("   andamento: " + " · ".join(partes))
    if c.get("ritmos"):
        saida.append("   ritmo: " + " · ".join(f"{r['valor']} {r['rotulo']}" for r in c["ritmos"]))
    if c.get("rodada"):
        saida.append(f"   tempo: {c['tempo']} · erros: {c['erros']} · último sinal: {c['ultimo']}")
    if c.get("etapas"):
        marca = {"feita": "[x]", "atual": "[>]", "pendente": "[ ]", "falhou": "[!]"}
        saida.append("   etapas: " + "  ".join(f"{marca[e['situacao']]} {e['nome']}" for e in c["etapas"]))
    if c.get("contadores"):
        saida.append("   contadores: " + " · ".join(f"{k}: {v}" for k, v in c["contadores"].items()))
    m = c.get("motor")
    if m:
        extras = ([f"{k}: {v}" for k, v in m["contadores"].items()] + ([f"erros: {m['erros']}"] if m["erros"] else [])
                  + [f"{i['rotulo']}: {i['valor']}" for i in m["itens"]])
        saida.append(f"   motor: {m['nome']} · {m['status_texto']}" + (" · nesta chamada" if m["contadores"] else "")
                     + ("".join(" · " + x for x in extras)))
    for s in c.get("sessoes") or []:
        saida.append(f"   > {s['hora']} {s['texto']}")
    if c.get("destino"):
        saida.append(f"   salvando em: {c['destino']}")
    for l in c.get("linhas", [])[-linhas:]:
        saida.append(f"   | {l['hora']} {'[' + l['nivel'].upper() + '] ' if l['nivel'] in ('erro', 'aviso') else ''}"
                     f"{l['origem'] + ' › ' if l.get('origem') else ''}{l['texto']}")
    return saida


def em_texto(retrato: dict, linhas: int = 12) -> str:
    """O mesmo retrato da página, em texto puro (para ler num terminal ou por um agente)."""
    saida = [f"PAINEL DO SEI · {retrato['agora']} · {retrato['rodando']} rodando · {retrato['atencao']} pedindo atenção", ""]
    for c in retrato["projetos"]:
        saida.append(f"== {c['nome']} · {c['status_texto'].upper()}" + (f" · {c['tarefa']}" if c["tarefa"] else ""))
        saida += _rodada_em_texto(c, linhas) + [""]
    for m in retrato["motores"]:
        saida.append(f"-- MOTOR {m['nome']} · {m['status_texto']}")
        if m["config_geral"]:
            saida.append(f"   configuração geral" + (f" (vista em {m['visto']})" if m["visto"] else "") + ":")
            saida += [f"      {i['rotulo']}: {i['valor']}" for i in m["config_geral"]]
        else:
            saida.append("   configuração geral: ainda não publicada pelo motor")
        for a in m["por_agente"]:
            usados = " · ".join(f"{i['rotulo']}: {i['valor']}" + (" (diferente do geral)" if i["difere"] else "")
                                for i in a["itens"]) or "igual ao geral"
            saida.append(f"   usado por {a['agente']} em {a['quando']}: {usados}")
        if m["direta"]:
            d = m["direta"]
            saida.append(f"   rodada direta: {d['status_texto'].upper()}" + (f" · {d['tarefa']}" if d["tarefa"] else ""))
            saida += _rodada_em_texto(d, 3)
        saida.append("")
    if retrato["rodadas"]:
        saida.append("RODADAS RECENTES")
        for r in retrato["rodadas"][:15]:
            saida.append(f"   {r['inicio']} · {r['projeto']} · {r['tarefa']} · {r['status_texto']} · {r['andamento']} · {r['tempo']}"
                         + (f" · {r['erros']} erro{'s' if r['erros'] != 1 else ''}" if r["erros"] else ""))
    return "\n".join(saida) + "\n"
