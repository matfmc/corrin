"""O caminho inteiro, sem rede: diário -> arquivo -> leitura -> retrato. Dados fictícios."""
import json
from datetime import datetime, timedelta

from corrin.diario import Diario
from corrin.estado import Estado, em_texto
from corrin.fontes import Fonte

T0 = datetime(2026, 11, 23, 10, 0, 0)


def estado_de(eventos, agora):
    e = Estado([{"projeto": "agamemnon", "nome": "Agamemnon", "papel": "", "arte": ""},
                {"projeto": "omnius", "nome": "Omnius", "papel": "", "arte": ""}])
    for ev in eventos:
        e.aplicar({"_json": True, **ev})
    return e.retrato(agora)


def ev(segundos, texto, **campos):
    return {"ts": (T0 + timedelta(seconds=segundos)).isoformat(), "projeto": "agamemnon", "rodada": "r1",
            "texto": texto, **campos}


def test_andamento_velocidade_e_previsao():
    r = estado_de([
        ev(0, "começou", estado="inicio", tarefa="Lista da caixa X", caixa="X", caixa_padrao="Auto de Infração",
           unidade="processos", etapas=["Entrar", "Ler", "Gravar"], etapa=0),
        ev(10, "página 1", etapa=1, feitos=100, total=1000),
        ev(20, "página 2", etapa=1, feitos=300, total=1000),
    ], agora=T0 + timedelta(seconds=25))
    c = r["projetos"][0]
    assert (c["status"], c["pct"], c["feitos_texto"], c["total_texto"]) == ("rodando", 30.0, "300", "1.000")
    assert c["velocidade"] == "20 proc/s" and c["falta"] == "35 s"   # 200 em 10 s, na etapa em andamento
    assert c["caixa_fora_da_padrao"] is True
    assert [e["situacao"] for e in c["etapas"]] == ["feita", "atual", "pendente"]
    assert [l["texto"] for l in c["linhas"]] == ["começou", "página 1", "página 2"]
    assert r["rodando"] == 1 and r["projetos"][1]["status"] == "parado"


def test_fim_erro_e_sem_sinal():
    base = [ev(0, "começou", estado="inicio", etapas=["A", "B"], etapa=0), ev(5, "meio", etapa=1, feitos=1, total=2)]
    ok = estado_de(base + [ev(9, "pronto", estado="fim", nivel="ok", feitos=2, total=2)], T0 + timedelta(hours=1))
    assert ok["projetos"][0]["status"] == "concluido" and ok["projetos"][0]["tempo"] == "9 s"
    faltou = estado_de(base + [ev(9, "pronto", estado="fim", nivel="ok", feitos=1, total=2)], T0 + timedelta(hours=1))
    assert (faltou["projetos"][0]["status"], faltou["projetos"][0]["status_texto"]) == ("parcial", "concluído com pendências")
    assert faltou["projetos"][0]["velocidade"] == "6.7 proc/min" or faltou["projetos"][0]["velocidade"].endswith("/min")
    assert all(e["situacao"] == "feita" for e in ok["projetos"][0]["etapas"])

    falhou = estado_de(base + [ev(9, "quebrou", estado="falhou", nivel="erro")], T0 + timedelta(seconds=10))
    c = falhou["projetos"][0]
    assert (c["status"], c["erros"], c["etapas"][1]["situacao"]) == ("erro", 1, "falhou")
    assert falhou["atencao"] == 1

    calado = estado_de(base, T0 + timedelta(minutes=10))
    assert calado["projetos"][0]["status"] == "sem_sinal"
    assert calado["projetos"][0]["status_texto"].startswith("sem sinal há")
    paciente = estado_de([ev(0, "começou", estado="inicio", sem_sinal_apos=3600)], T0 + timedelta(minutes=10))
    assert paciente["projetos"][0]["status"] == "rodando"


def test_rodada_nova_toma_o_cartao_e_a_antiga_fica_no_historico():
    r = estado_de([
        ev(0, "primeira", estado="inicio", tarefa="T1"), ev(5, "fim", estado="fim"),
        {**ev(60, "segunda", estado="inicio", tarefa="T2"), "rodada": "r2"},
    ], T0 + timedelta(seconds=61))
    assert r["projetos"][0]["tarefa"] == "T2"
    assert [h["tarefa"] for h in r["rodadas"]] == ["T2", "T1"]
    # largada sem avisar o fim e substituída por outra: "interrompida", e não "sem sinal" para sempre
    largada = estado_de([ev(0, "primeira", estado="inicio", tarefa="T1"),
                         {**ev(60, "segunda", estado="inicio", tarefa="T2"), "rodada": "r2"},
                         {**ev(61, "linha que só move a barra", feitos=1, total=2, sem_linha=True), "rodada": "r2"}],
                        T0 + timedelta(minutes=30))
    assert [h["status"] for h in largada["rodadas"]] == ["sem_sinal", "interrompida"]
    assert [l["texto"] for l in largada["projetos"][0]["linhas"]] == ["segunda"]


def test_do_diario_ao_retrato(tmp_path, capsys):
    d = Diario("agamemnon", tmp_path, tarefa="Lista", unidade="processos")
    d.inicio("entrando")
    d.diga("página 1", feitos=100, total=200, contadores={"novos": 3})
    d.fim("pronto", feitos=200, total=200)
    assert [l[9:] for l in capsys.readouterr().out.splitlines()] == ["entrando", "página 1", "pronto"]

    fonte = Fonte("agamemnon", tmp_path)
    eventos = fonte.novos()
    assert [e["texto"] for e in eventos] == ["entrando", "página 1", "pronto"]
    assert fonte.novos() == []   # nada novo desde a última leitura

    e = Estado([{"projeto": "agamemnon", "nome": "Agamemnon", "papel": "", "arte": ""}])
    for x in eventos:
        e.aplicar(x)
    c = e.retrato()["projetos"][0]
    assert (c["status"], c["pct"], c["contadores"]) == ("concluido", 100.0, {"novos": "3"})
    assert "CONCLUÍDO" in em_texto(e.retrato()) and "| " in em_texto(e.retrato())


def test_linha_pela_metade_espera_e_texto_puro_vira_terminal(tmp_path):
    arq = tmp_path / "eventos-2026-11-23.jsonl"
    arq.write_bytes(json.dumps({"texto": "inteira", "rodada": "r"}).encode() + b"\n" + b'{"texto": "pela me')
    fonte = Fonte("x", tmp_path)
    assert [e["texto"] for e in fonte.novos()] == ["inteira"]
    with arq.open("ab") as f:
        f.write(b'tade", "rodada": "r"}\n')
    assert [e["texto"] for e in fonte.novos()] == ["pela metade"]

    (tmp_path / "saida.log").write_text("﻿10:15:00 Início: 3 processos\n10:15:02   ERRO sem JSON\n", encoding="utf-8")
    texto = Fonte("patroclos", tmp_path, padrao="*.log").novos()
    assert [(e["texto"], e.get("nivel")) for e in texto] == [("Início: 3 processos", None), ("ERRO sem JSON", "erro")]
    e = Estado([])
    for x in texto:
        e.aplicar(x, agora=T0)
    c = e.retrato(datetime.now() + timedelta(days=2))["projetos"][0]
    assert c["status"] == "parado" and len(c["linhas"]) == 2   # texto puro nunca vira "sem sinal"


def test_motor_nao_ganha_cartao_e_o_trabalho_aparece_no_agente():
    e = Estado([{"projeto": "omnius", "nome": "Omnius", "papel": "", "arte": "", "tipo": "motor"},
                {"projeto": "agamemnon", "nome": "Agamemnon", "papel": "", "arte": ""}])
    e.definir_config("omnius", {"Caixa": "Auto de Infração", "Pausa entre requisições": "0,2 s"}, "23/11 10:00")
    do_agente = dict(chamador="agamemnon", rodada_chamador="r1")
    for x in (
        ev(0, "pedindo ao motor", estado="inicio", tarefa="Lista da caixa X"),
        {**ev(1, "entrando", estado="inicio", config={"Caixa": "X", "Pausa entre requisições": "0,2 s"}, **do_agente),
         "projeto": "omnius", "rodada": "m1"},
        {**ev(5, "página 1", feitos=100, total=200, contadores={"requisições": 3}, **do_agente),
         "projeto": "omnius", "rodada": "m1"},
        {**ev(2, "coleta antiga, direta", estado="inicio", tarefa="Árvore de 5 processos"), "projeto": "omnius", "rodada": "m0"},
    ):
        e.aplicar({"_json": True, **x})
    r = e.retrato(T0 + timedelta(seconds=6))

    assert [c["projeto"] for c in r["projetos"]] == ["agamemnon"]
    motor_no_cartao = r["projetos"][0]["motor"]
    assert motor_no_cartao["nome"] == "Omnius" and motor_no_cartao["contadores"] == {"requisições": "3"}
    assert motor_no_cartao["itens"] == [{"rotulo": "Caixa", "valor": "X", "difere": True}]
    # o terminal do agente mostra também o que o motor disse, na ordem, e o andamento do motor
    assert [(l["origem"], l["texto"]) for l in r["projetos"][0]["linhas"]] == [
        ("", "pedindo ao motor"), ("Omnius", "entrando"), ("Omnius", "página 1")]
    assert (r["projetos"][0]["feitos"], r["projetos"][0]["pct"]) == (100, 50.0)
    # o motor andando mantém a rodada do agente viva, mesmo com o agente calado há muito tempo
    e.aplicar({"_json": True, **ev(3000, "ainda baixando", **do_agente), "projeto": "omnius", "rodada": "m1"})
    assert e.retrato(T0 + timedelta(seconds=3010))["projetos"][0]["status"] == "rodando"
    # cada sessão do motor tem a sua linha no cartão do agente, com o último que disse
    for canal, texto in ((2, "sessão 2 · doc A"), (1, "sessão 1 · doc B"), (2, "sessão 2 · doc C")):
        e.aplicar({"_json": True, **ev(5, texto, canal=canal, **do_agente), "projeto": "omnius", "rodada": "m1"})
    sessoes = e.retrato(T0 + timedelta(seconds=6))["projetos"][0]["sessoes"]
    assert [(s["canal"], s["texto"]) for s in sessoes] == [("1", "sessão 1 · doc B"), ("2", "sessão 2 · doc C")]

    m = r["motores"][0]
    assert m["status_texto"] == "em uso: Agamemnon, direto"
    assert m["config_geral"][0] == {"rotulo": "Caixa", "valor": "Auto de Infração"}
    assert m["por_agente"][0]["agente"] == "Agamemnon" and m["por_agente"][0]["itens"][0]["difere"] is True
    assert m["direta"]["tarefa"] == "Árvore de 5 processos"
    # no histórico, o trabalho do motor para o agente não aparece duas vezes
    assert [h["projeto"] for h in r["rodadas"]] == ["Omnius (direto)", "Agamemnon"]
    assert r["rodando"] == 2
    texto = em_texto(r)
    assert "-- MOTOR Omnius" in texto and "motor: Omnius" in texto and "(diferente do geral)" in texto


def test_ritmo_pelos_ultimos_segundos_e_media_no_fim():
    base = [ev(0, "começou", estado="inicio", acumulados={"documentos": 0, "MB": 0})]
    # 1 documento/s no primeiro minuto, depois 10/s nos últimos 20 s
    andando = base + [ev(60, "a", acumulados={"documentos": 60, "MB": 6}), ev(80, "b", acumulados={"documentos": 260, "MB": 46})]
    c = estado_de(andando, T0 + timedelta(seconds=80))["projetos"][0]
    assert c["ritmos"] == [{"rotulo": "documentos/s", "valor": "10,0"}, {"rotulo": "MB/s", "valor": "2,0"}]
    # ninguém avisou nada há 40 s: o ritmo de agora é zero
    assert estado_de(andando, T0 + timedelta(seconds=120))["projetos"][0]["ritmos"][0]["valor"] == "0,0"
    # terminada, vale a média da rodada: 260 documentos em 80 s
    fim = estado_de(andando + [ev(80, "fim", estado="fim")], T0 + timedelta(hours=1))["projetos"][0]
    assert fim["ritmos"][0] == {"rotulo": "documentos/s", "valor": "3,2"}
    assert "ritmo: 3,2 documentos/s" in em_texto(estado_de(andando + [ev(80, "fim", estado="fim")], T0 + timedelta(hours=1)))


def test_linha_de_andamento_cabe_numa_linha_e_o_diario_herda_o_chamador(tmp_path, monkeypatch):
    from corrin.diario import linha_de_andamento
    linha = linha_de_andamento("10:00:00", "página 12 de 20", 1200, 2000, largura=60)
    assert linha.startswith("10:00:00 [████████████░░░░░░░░]  60% página 12")
    assert len(linha_de_andamento("10:00:00", "x" * 500, 1, 2, largura=40)) == 40

    agente = Diario("agamemnon", tmp_path / "a", eco=False)
    for chave, valor in agente.para_filho().items():
        monkeypatch.setenv(chave, valor)
    motor = Diario("omnius", tmp_path / "m", eco=False)
    motor.andamento("página 1", feitos=1, total=2)
    gravado = json.loads(next((tmp_path / "m").glob("*.jsonl")).read_text(encoding="utf-8"))
    assert (gravado["chamador"], gravado["rodada_chamador"]) == ("agamemnon", agente.rodada)
