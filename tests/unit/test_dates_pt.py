"""Datas relativas em português resolvidas por código (referência: segunda-feira, 07/12/2026, 17h)."""

from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from struturaai.core.tasks import dates

NOW = datetime(2026, 12, 7, 17, 0, tzinfo=ZoneInfo("America/Sao_Paulo"))


@pytest.mark.parametrize(("text", "day", "at", "rest"), [
    ("ligar para o Deivis amanhã às 14h", date(2026, 12, 8), time(14), "ligar para o Deivis"),
    ("enviar proposta até sexta", date(2026, 12, 11), None, "enviar proposta"),
    ("pagar boleto dia 5", date(2027, 1, 5), None, "pagar boleto"),
    ("orçamento para o dia 20", date(2026, 12, 20), None, "orçamento"),
    ("depois de amanhã de manhã", date(2026, 12, 9), time(9), ""),
    ("daqui 3 dias", date(2026, 12, 10), None, ""),
    ("em 2 horas tomar remédio", date(2026, 12, 7), time(19), "tomar remédio"),
    ("almoço meio-dia", date(2026, 12, 8), time(12), "almoço"),
    ("15/03 às 10:30", date(2027, 3, 15), time(10, 30), ""),
    ("3 de março de 2027", date(2027, 3, 3), None, ""),
    ("próxima segunda", date(2026, 12, 14), None, ""),
    ("segunda que vem", date(2026, 12, 14), None, ""),
    ("quinta da semana que vem", date(2026, 12, 17), None, ""),
    ("semana que vem", date(2026, 12, 14), None, ""),
    ("fim do mês entregar vídeo", date(2026, 12, 31), None, "entregar vídeo"),
    ("falar com Ana na quarta", date(2026, 12, 9), None, "falar com Ana"),
    ("às 8 da noite", date(2026, 12, 7), time(20), ""),
    ("às 16h", date(2026, 12, 8), time(16), ""),
    ("sábado", date(2026, 12, 12), None, ""),
])
def test_data_e_hora(text, day, at, rest):
    p = dates.parse(text, NOW)
    assert (p.day, p.at, p.rest) == (day, at, rest)


@pytest.mark.parametrize("text", ["revisar a segunda versão do contrato", "comprar 2 pastas", "ligar para o João"])
def test_sem_data(text):
    p = dates.parse(text, NOW)
    assert not p.found and p.rest == text


@pytest.mark.parametrize(("text", "day", "rrule"), [
    ("relatório toda segunda às 9h", date(2026, 12, 14), "FREQ=WEEKLY;BYDAY=MO"),
    ("academia segundas e quartas às 7h", date(2026, 12, 9), "FREQ=WEEKLY;BYDAY=MO,WE"),
    ("aluguel todo dia 10", date(2026, 12, 10), "FREQ=MONTHLY;BYMONTHDAY=10"),
    ("backup diariamente", date(2026, 12, 7), "FREQ=DAILY"),
])
def test_repeticoes(text, day, rrule):
    p = dates.parse(text, NOW)
    assert (p.day, p.rrule) == (day, rrule)


def test_intervalo_e_campo_iso():
    p = dates.parse("reunião sexta-feira das 14h às 16h", NOW)
    assert (p.day, p.at, p.end) == (date(2026, 12, 11), time(14), time(16))
    p = dates.parse_day("2027-02-01 08:15", NOW)
    assert (p.day, p.at) == (date(2027, 2, 1), time(8, 15))
    assert not dates.parse_day("2027-02-30", NOW).found


def test_dia_da_semana_de_hoje_com_horario_passado_vai_para_a_semana_que_vem():
    assert dates.parse("reunião segunda às 9h", NOW).day == date(2026, 12, 14)
    assert dates.parse("reunião segunda às 18h", NOW).day == date(2026, 12, 7)
    assert dates.parse("reunião nesta segunda às 9h", NOW).day == date(2026, 12, 7)


@pytest.mark.parametrize(("text", "day", "at"), [
    ("daqui a 3 dias às 10h", date(2026, 12, 10), time(10)),
    ("daqui a 2 semanas", date(2026, 12, 21), None),
    ("daqui a 2 horas", date(2026, 12, 7), time(19)),
])
def test_daqui_a_nao_vira_horario(text, day, at):
    p = dates.parse(text, NOW)
    assert (p.day, p.at) == (day, at)
