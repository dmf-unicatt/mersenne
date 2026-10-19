# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica la configurazione della connessione al database."""

import pytest

import mersenne_backend.persistenza.database


def test_configurazione_database_rifiuta_protocollo_non_supportato() -> None:
    """La configurazione rifiuta un protocollo database sconosciuto."""
    with pytest.raises(ValueError, match="protocollo sqlite"):
        mersenne_backend.persistenza.database.configurazione_database(
            "mysql://localhost/database"
        )
