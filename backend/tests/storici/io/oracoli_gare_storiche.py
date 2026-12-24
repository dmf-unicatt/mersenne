# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Dati indipendenti condivisi dalle regressioni delle gare JSON storiche."""

import hashlib
import json
import typing

import mersenne_backend.io.json

CRONOLOGIA_ATTESA = {
    "2023/disfida": (707, 707, 7290, 100),
    "2024/DMFsfida": (138, 138, 5425.487, 70),
    "2024/disfida": (701, 701, 7284, 100),
    "2025/DreaMsfida": (168, 168, 5404.601, 70),
    "2025/disfida": (744, 744, 7289.564, 100),
    "2025/disfida_femminile": (367, 367, 7200, 100),
    "2025/smartematica": (681, 681, 6084.226, 100),
    "2026/DreaMsfida": (89, 89, 6052.988, 80),
    "2026/disfida": (807, 807, 7250.372, 100),
    "2026/smartematica": (380, 380, 6038.066, 80),
}

OPERAZIONI_ATTESE = {
    "2023/disfida": (
        704,
        "ec29654ff8cd1922c1160e9cd4a0b3320c44174fb5d3cbe7d0666dba012ea51a",
    ),
    "2024/DMFsfida": (
        134,
        "3f25f33f08ca6e5b49c5fddad8d27a23a8e6ffc900258ce8e264985d05b28285",
    ),
    "2024/disfida": (
        698,
        "d219ae6628fde06c8d63a1c5049f4ca308bc2d3e66ff733a0e8d562f2e2ae55d",
    ),
    "2025/DreaMsfida": (
        165,
        "2a43b9d82860124437eecd90050f27e7dbda207c0860c1ca18a13748b1b9be4b",
    ),
    "2025/disfida": (
        740,
        "8d7606f0cbb8ce8a9be23643aadfeedb9255646567cc9149c479f12cd234bc3c",
    ),
    "2025/disfida_femminile": (
        352,
        "f54f017e099b98c9cf0803ee1af0f1e20fecd5a31442d9898e3c1ea6938a3ef9",
    ),
    "2025/smartematica": (
        678,
        "ad570d80f07d3efbb249121849afe225550c9a21ebfabfbd2496dfac4065c3bc",
    ),
    "2026/DreaMsfida": (
        84,
        "7a76e99e2c5b9f83c6a60df09858b914a0b572423603e5891b7f6c9b95970258",
    ),
    "2026/disfida": (
        799,
        "177f04a94c16b30338a7dec65666980fc7104fa05d4ab97e73011bec5a4ec878",
    ),
    "2026/smartematica": (
        373,
        "fe7d0ae70f7cba727c9f2f7a5809424a898c7507cb2b1e0142dd39883e4a95f0",
    ),
}

SETUP_ATTESO = {
    "2023/disfida": (
        7200,
        6000,
        37,
        0,
        21,
        (20, 15, 10, 8, 6, 5, 4, 3, 2, 1),
        (100, 60, 40, 30, 20, 10),
        20,
        210,
        4,
        1,
        1,
    ),
    "2024/DMFsfida": (
        5400,
        4200,
        12,
        0,
        16,
        (20, 15, 10, 8, 6, 5, 4, 3, 2, 1),
        (100, 60, 40, 30, 20, 10),
        40,
        160,
        3,
        1,
        1,
    ),
    "2024/disfida": (
        7200,
        6000,
        34,
        0,
        21,
        (5, 3, 2),
        (100, 60, 40, 30, 20, 10),
        40,
        210,
        2,
        1,
        1,
    ),
    "2025/DreaMsfida": (
        5400,
        4200,
        11,
        0,
        16,
        (20, 15, 10, 8, 6, 5, 4, 3, 2, 1),
        (100, 60, 40, 30, 20, 10),
        20,
        160,
        2,
        1,
        1,
    ),
    "2025/disfida": (
        7200,
        6000,
        36,
        0,
        21,
        (5, 3, 2),
        (50, 40, 30, 20, 10),
        20,
        210,
        3,
        1,
        1,
    ),
    "2025/disfida_femminile": (
        7200,
        6000,
        19,
        0,
        21,
        (20, 15, 10, 8, 6, 5, 4, 3, 2, 1),
        (100, 60, 40, 30, 20, 10),
        20,
        210,
        3,
        1,
        1,
    ),
    "2025/smartematica": (
        6000,
        6000,
        19,
        0,
        26,
        (20, 15, 10, 8, 6, 5, 4, 3, 2, 1),
        (100, 60, 40, 30, 20, 10),
        20,
        260,
        3,
        1,
        1,
    ),
    "2026/DreaMsfida": (
        6000,
        4800,
        7,
        0,
        21,
        (5, 3, 2),
        (50, 30, 20),
        20,
        None,
        2,
        1,
        1,
    ),
    "2026/disfida": (
        7200,
        6000,
        38,
        0,
        21,
        (5, 3, 2),
        (50, 40, 30, 20, 10),
        20,
        None,
        3,
        1,
        1,
    ),
    "2026/smartematica": (
        6000,
        4800,
        16,
        0,
        24,
        (20, 15, 10, 8, 6, 5, 4, 3, 2, 1),
        (100, 60, 40, 30, 20, 10),
        20,
        None,
        4,
        1,
        1,
    ),
}

GARE_JSON_JOURNAL_ATTESE = (
    ("2023/disfida", 707, 707, 0, 0, 100),
    ("2024/DMFsfida", 138, 137, 1, 0, 70),
    ("2024/disfida", 701, 701, 0, 0, 100),
    ("2025/DreaMsfida", 168, 168, 0, 0, 70),
    ("2025/disfida", 744, 743, 1, 0, 100),
    ("2025/disfida_femminile", 367, 355, 6, 3, 100),
    ("2025/smartematica", 681, 681, 0, 0, 100),
    ("2026/DreaMsfida", 89, 87, 2, 0, 80),
    ("2026/disfida", 807, 802, 1, 2, 100),
    ("2026/smartematica", 380, 376, 2, 1, 80),
)

GARE_STORICHE = tuple(
    (base, base.rsplit("/", maxsplit=1)[-1])
    for base, *_ in GARE_JSON_JOURNAL_ATTESE
)


def _digest_operazioni(documento: object) -> tuple[int, str]:
    """Calcola il digest indipendente delle operazioni rappresentate."""
    documento = typing.cast(
        "mersenne_backend.io.json.DocumentoJsonNativo", documento
    )
    numeri_squadre = {
        squadra.riferimento: squadra.num for squadra in documento.squadre
    }
    numeri_problemi = {
        problema.riferimento: problema.num for problema in documento.problemi
    }
    operazioni: list[list[object]] = []
    for elemento in documento.cronologia:
        evento = elemento.evento
        if isinstance(evento, mersenne_backend.io.json.EventoConsegna):
            operazioni.append(
                [
                    "Consegna",
                    numeri_squadre[evento.squadra],
                    numeri_problemi[evento.problema],
                    int(evento.corretta),
                    evento.tempo_gara.total_seconds(),
                ]
            )
        elif isinstance(evento, mersenne_backend.io.json.EventoJolly):
            operazioni.append(
                [
                    "Jolly",
                    numeri_squadre[evento.squadra],
                    numeri_problemi[evento.problema],
                    None,
                    evento.tempo_gara.total_seconds(),
                ]
            )
        elif isinstance(evento, mersenne_backend.io.json.EventoBonusManuale):
            operazioni.append(
                [
                    "Bonus",
                    numeri_squadre[evento.squadra],
                    None,
                    evento.punti,
                    evento.tempo_gara.total_seconds(),
                ]
            )
    contenuto = json.dumps(
        operazioni, separators=(",", ":"), ensure_ascii=False
    ).encode()
    return len(operazioni), hashlib.sha256(contenuto).hexdigest()
