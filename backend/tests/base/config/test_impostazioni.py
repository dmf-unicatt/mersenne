# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Verifica le impostazioni lette dalle variabili d'ambiente e dal file .env."""

import os
import pathlib
import socket
import typing

import pydantic
import pytest

import mersenne_backend.config.impostazioni

ENV_FILE_DEFAULT = pathlib.Path(__file__).parents[4] / ".env"


def scrivi_dotenv(percorso: pathlib.Path, valori: dict[str, str]) -> None:
    """Scrive valori sintetici nel dotenv temporaneo del test."""
    contenuto = "".join(f"{nome}={valore}\n" for nome, valore in valori.items())
    percorso.write_text(contenuto, encoding="utf-8")


def variabili_impostazioni_valide() -> dict[str, str]:
    """Restituisce una configurazione interamente sintetica."""
    return {
        "MERSENNE_ENVIRONMENT": "test",
        "POSTGRES_HOST": "base-db",
        "POSTGRES_PORT": "5432",
        "POSTGRES_USER": "utente-config",
        "POSTGRES_PASSWORD": "password-config",
        "POSTGRES_DB": "gara-config",
        "REDIS_URL": "redis://redis:6379/0",
        "REDIS_PASSWORD": "password-redis-config",
        "TOKEN_SECRET": "segreto-token-config-00000000000000000000000000000000",
        "ADMIN_PASSWORD": "password-admin-config",
        "GIURIA_NUMERO_UTENTI": "0",
        "GIURIA_PASSWORD": "password-giuria-sintetica-lunga",
    }


def test_impostazioni_produzione_rifiutano_credenziali_dimostrative() -> None:
    """Credenziali dimostrative non possono avviare un profilo produttivo."""
    valori = variabili_impostazioni_valide()
    valori["MERSENNE_ENVIRONMENT"] = "production"
    valori["ADMIN_PASSWORD"] = "demo-only-admin-sintetico-000"
    valori["TOKEN_SECRET"] = (
        "demo-only-token-sintetico-00000000000000000000000000000000"
    )

    with pytest.raises(pydantic.ValidationError) as errore:
        mersenne_backend.config.impostazioni.Impostazioni.model_validate(valori)

    assert "demo-only" not in str(errore.value)


@pytest.mark.parametrize("numero_utenti", (0, 1, 12))
def test_numero_account_giuria_richiesto_e_non_negativo(
    numero_utenti: int,
) -> None:
    """La quantità della giuria proviene sempre dalla configurazione."""
    valori = variabili_impostazioni_valide()
    valori["GIURIA_NUMERO_UTENTI"] = str(numero_utenti)

    impostazioni = (
        mersenne_backend.config.impostazioni.Impostazioni.model_validate(valori)
    )

    assert impostazioni.GIURIA_NUMERO_UTENTI == numero_utenti


def test_numero_account_giuria_negativo_non_valido() -> None:
    """Un numero negativo non produce una sequenza ambigua di account."""
    valori = variabili_impostazioni_valide()
    valori["GIURIA_NUMERO_UTENTI"] = "-1"

    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.config.impostazioni.Impostazioni.model_validate(valori)


@pytest.mark.parametrize(
    "campo_password", ("ADMIN_PASSWORD", "GIURIA_PASSWORD")
)
def test_impostazioni_rifiutano_password_e_token_identici(
    campo_password: str,
) -> None:
    """Il segreto dell'installazione differisce da entrambe le password."""
    valori = variabili_impostazioni_valide()
    valori[campo_password] = (
        "segreto-condiviso-sintetico-lungo-000000000000000000000000"
    )
    valori["TOKEN_SECRET"] = valori[campo_password]

    with pytest.raises(pydantic.ValidationError) as errore:
        mersenne_backend.config.impostazioni.Impostazioni.model_validate(valori)

    assert valori[campo_password] not in str(errore.value)


def test_password_secretstr_e_tipo_non_valido() -> None:
    """Il validatore gestisce i tipi di password non testuali."""
    valori: dict[str, object] = dict(variabili_impostazioni_valide())
    valori["ADMIN_PASSWORD"] = pydantic.SecretStr(
        "password-amministrativa-sintetica"
    )
    assert (
        mersenne_backend.config.impostazioni.Impostazioni.model_validate(
            valori
        ).ADMIN_PASSWORD.get_secret_value()
        == "password-amministrativa-sintetica"
    )

    valori["ADMIN_PASSWORD"] = "password-admin-sintetica-validissima"
    valori["GIURIA_PASSWORD"] = pydantic.SecretStr(
        "password-giuria-sintetica-con-secretstr"
    )
    assert (
        mersenne_backend.config.impostazioni.Impostazioni.model_validate(
            valori
        ).GIURIA_PASSWORD.get_secret_value()
        == "password-giuria-sintetica-con-secretstr"
    )
    valori["ADMIN_PASSWORD"] = 42
    valori["GIURIA_PASSWORD"] = 42
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.config.impostazioni.Impostazioni.model_validate(valori)


def test_produzione_accetta_credenziali_sintetiche_valide() -> None:
    """Una configurazione produttiva con valori distinti viene accettata."""
    valori = variabili_impostazioni_valide()
    valori["MERSENNE_ENVIRONMENT"] = "production"
    valori["ADMIN_PASSWORD"] = "password-amministrativa-produttiva-sintetica"
    valori["TOKEN_SECRET"] = (
        "segreto-token-produttivo-sintetico-00000000000000000000"
    )

    assert (
        mersenne_backend.config.impostazioni.Impostazioni.model_validate(
            valori
        ).MERSENNE_ENVIRONMENT
        == "production"
    )


def test_configurazione_specifica_non_accetta_il_profilo_sviluppo() -> None:
    """Una configurazione marcata specifica deve dichiarare production."""
    valori = variabili_impostazioni_valide()
    valori["MERSENNE_MACHINE_CONFIG"] = "node-test"
    valori["MERSENNE_ENVIRONMENT"] = "development"

    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.config.impostazioni.Impostazioni.model_validate(valori)


def pulisci_variabili_impostazioni(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rimuove dall'ambiente di test i campi impostazione ereditati."""
    for campo in mersenne_backend.config.impostazioni.Impostazioni.model_fields:
        monkeypatch.delenv(campo, raising=False)


def crea_impostazioni(
    env_file: str | None = None,
) -> mersenne_backend.config.impostazioni.Impostazioni:
    """Crea un'istanza di Impostazioni per i test presenti in questo file.

    I test sovrascrivono il percorso dotenv configurato al momento
    dell'importazione, così ogni caso usa solo la propria fixture temporanea.
    """
    percorso = (
        mersenne_backend.config.impostazioni._determina_env_file()
        if env_file is None
        else env_file
    )
    return mersenne_backend.config.impostazioni.Impostazioni(_env_file=percorso)


def test_determina_env_file_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Usa il file base quando non esistono candidati specifici."""
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.delenv("ENV_FILE", raising=False)
    monkeypatch.setattr(socket, "gethostname", lambda: "config-test-host")
    assert mersenne_backend.config.impostazioni._determina_env_file(
        ENV_FILE_DEFAULT.parent
    ) == str(ENV_FILE_DEFAULT.parent / ".env")


def test_env_file_esplicito_seleziona_solo_il_percorso_indicato(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """ENV_FILE seleziona direttamente il percorso indicato."""
    percorso_esplicito = tmp_path / "dotenv-sintetico.env"
    percorso_esplicito.touch()
    monkeypatch.setenv("ENV_FILE", str(percorso_esplicito))
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.setattr(socket, "gethostname", lambda: "node-a.example.test")

    percorso_selezionato = (
        mersenne_backend.config.impostazioni._determina_env_file(tmp_path)
    )

    assert percorso_selezionato == str(percorso_esplicito)


def test_env_file_esplicito_non_fa_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """Un percorso esplicito mancante resta selezionato senza fallback."""
    pulisci_variabili_impostazioni(monkeypatch)
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.setattr(socket, "gethostname", lambda: "node-a")
    scrivi_dotenv(tmp_path / ".env", variabili_impostazioni_valide())
    monkeypatch.setenv("ENV_FILE", str(tmp_path / "assente.env"))

    with pytest.raises(pydantic.ValidationError) as errore:
        crea_impostazioni()

    campi_mancanti = {
        errore_campo["loc"][0] for errore_campo in errore.value.errors()
    }
    assert {
        "MERSENNE_ENVIRONMENT",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_DB",
        "REDIS_URL",
        "REDIS_PASSWORD",
        "TOKEN_SECRET",
        "ADMIN_PASSWORD",
        "GIURIA_NUMERO_UTENTI",
        "GIURIA_PASSWORD",
    } <= campi_mancanti


def test_determina_env_file_in_docker(monkeypatch: pytest.MonkeyPatch) -> None:
    """Dentro Docker non viene selezionato un dotenv host."""
    monkeypatch.setenv("IN_DOCKER", "true")
    monkeypatch.setenv("ENV_FILE", "/dev/null")
    assert mersenne_backend.config.impostazioni._determina_env_file() is None


def test_host_specifico_sostituisce_integralmente_il_base(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """I campi mancanti nel file host non vengono recuperati dal base."""
    pulisci_variabili_impostazioni(monkeypatch)
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.delenv("ENV_FILE", raising=False)
    monkeypatch.setattr(socket, "gethostname", lambda: "server-gara")
    scrivi_dotenv(tmp_path / ".env", variabili_impostazioni_valide())
    scrivi_dotenv(
        tmp_path / ".env.server-gara",
        {"POSTGRES_HOST": "produzione", "POSTGRES_USER": "utente-produzione"},
    )
    with pytest.raises(pydantic.ValidationError) as errore:
        crea_impostazioni(
            mersenne_backend.config.impostazioni._determina_env_file(tmp_path)
        )
    assert "ADMIN_PASSWORD" in str(errore.value)


def test_file_specifico_completo_e_ambiente_esplicito(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """Carica il file specifico completo e lascia prevalere l'ambiente."""
    pulisci_variabili_impostazioni(monkeypatch)
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.delenv("ENV_FILE", raising=False)
    monkeypatch.setattr(socket, "gethostname", lambda: "server-gara")
    (tmp_path / ".env").write_text(
        "contenuto-base-malformato senza uguale\n", encoding="utf-8"
    )
    valori = variabili_impostazioni_valide()
    valori["POSTGRES_HOST"] = "produzione"
    scrivi_dotenv(tmp_path / ".env.server-gara", valori)
    monkeypatch.setenv("POSTGRES_DB", "ambiente")
    settings = mersenne_backend.config.impostazioni.Impostazioni(
        _env_file=mersenne_backend.config.impostazioni._determina_env_file(
            tmp_path
        )
    )
    assert settings.POSTGRES_HOST == "produzione"
    assert settings.POSTGRES_DB == "ambiente"


@pytest.mark.parametrize(
    ("hostname", "file_specifici", "atteso"),
    [
        (
            "node-a.example.test",
            [".env.node-a.example.test"],
            ".env.node-a.example.test",
        ),
        ("node-a.example.test", [".env.node-a"], ".env.node-a"),
        (
            "node-a.example.test",
            [".env.node-a", ".env.node-a.example.test"],
            ".env.node-a.example.test",
        ),
        (
            "node-a.example.test",
            [".env.node-a2", ".env.other-node-a", ".env.node-b.example.test"],
            ".env",
        ),
        ("node-a", [".env.node-a"], ".env.node-a"),
    ],
)
def test_seleziona_un_solo_file_specifico_esatto(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
    hostname: str,
    file_specifici: list[str],
    atteso: str,
) -> None:
    """Seleziona un solo file: FQDN esatto, poi nome breve, poi base."""
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.delenv("ENV_FILE", raising=False)
    monkeypatch.setattr(socket, "gethostname", lambda: hostname)

    base = tmp_path / ".env"
    base.touch()
    for nome in file_specifici:
        (tmp_path / nome).touch()

    percorso_selezionato = (
        mersenne_backend.config.impostazioni._determina_env_file(tmp_path)
    )

    assert percorso_selezionato == str(tmp_path / atteso)


def test_file_specifico_vuoto_non_fa_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """Un file specifico vuoto non rilegge il file base."""
    pulisci_variabili_impostazioni(monkeypatch)
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.delenv("ENV_FILE", raising=False)
    monkeypatch.setattr(socket, "gethostname", lambda: "server-gara")
    scrivi_dotenv(tmp_path / ".env", variabili_impostazioni_valide())
    (tmp_path / ".env.server-gara").touch()
    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.config.impostazioni.Impostazioni(
            _env_file=mersenne_backend.config.impostazioni._determina_env_file(
                tmp_path
            )
        )


def test_file_specifico_malformato_non_mostra_valori(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """Rifiuta file selezionati malformati senza esporre input sintetici."""
    pulisci_variabili_impostazioni(monkeypatch)
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.delenv("ENV_FILE", raising=False)
    monkeypatch.setattr(socket, "gethostname", lambda: "host")
    file_specifico = tmp_path / ".env.host"
    file_specifico.write_text(
        "POSTGRES_PORT=segreto-sintetico\n", encoding="utf-8"
    )
    with pytest.raises(pydantic.ValidationError) as errore:
        mersenne_backend.config.impostazioni.Impostazioni(
            _env_file=file_specifico
        )
    assert "segreto-sintetico" not in str(errore.value)


@pytest.mark.parametrize(
    "nome_host",
    [
        "",
        "../server",
        "server/gara",
        "server..gara",
        "-server",
        "server-",
        "server.",
    ],
)
def test_hostname_non_valido_viene_rifiutato(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path, nome_host: str
) -> None:
    """Rifiuta hostname non validi senza costruire un percorso di selezione."""
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.delenv("ENV_FILE", raising=False)
    monkeypatch.setattr(socket, "gethostname", lambda: nome_host)
    with pytest.raises(ValueError, match="Hostname non valido"):
        mersenne_backend.config.impostazioni._determina_env_file(tmp_path)


def test_env_specifico_non_regolare_o_symlink_viene_rifiutato(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """Rifiuta directory e link simbolici come file specifici."""
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.delenv("ENV_FILE", raising=False)
    monkeypatch.setattr(socket, "gethostname", lambda: "server")
    (tmp_path / ".env.server").mkdir()
    with pytest.raises(ValueError, match="non è un file"):
        mersenne_backend.config.impostazioni._determina_env_file(tmp_path)
    (tmp_path / ".env.server").rmdir()
    link = tmp_path / ".env.server"
    link.symlink_to(tmp_path / "inesistente")
    with pytest.raises(ValueError, match="non può essere un link"):
        mersenne_backend.config.impostazioni._determina_env_file(tmp_path)


def test_dotenv_malformato_o_con_campo_sconosciuto_viene_rifiutato(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """Non ignora campi non previsti nel dotenv selezionato."""
    pulisci_variabili_impostazioni(monkeypatch)
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.setattr(socket, "gethostname", lambda: "desktop")
    env_base = tmp_path / ".env"
    valori = variabili_impostazioni_valide()
    valori["CAMPO_NON_PREVISTO"] = "valore-sintetico"
    scrivi_dotenv(env_base, valori)
    monkeypatch.setenv("ENV_FILE", str(env_base))

    with pytest.raises(pydantic.ValidationError) as errore:
        crea_impostazioni()
    assert "valore-sintetico" not in str(errore.value)


def test_errore_di_validazione_non_mostra_valori_sensibili_sintetici(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """Nasconde un valore invalido di configurazione dai messaggi."""
    pulisci_variabili_impostazioni(monkeypatch)
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.setattr(socket, "gethostname", lambda: "desktop")
    env_base = tmp_path / ".env"
    valori = variabili_impostazioni_valide()
    valori["POSTGRES_PORT"] = "segreto-sintetico-config"
    scrivi_dotenv(env_base, valori)
    monkeypatch.setenv("ENV_FILE", str(env_base))

    with pytest.raises(pydantic.ValidationError) as errore:
        crea_impostazioni()
    assert "segreto-sintetico-config" not in str(errore.value)


@pytest.mark.parametrize(
    "nome_host",
    [
        "",
        "../server-gara",
        "server/gara",
        "server..gara",
        "-server",
        "server-",
        "server.",
    ],
)
def test_hostname_non_valido_non_seleziona_un_file(
    monkeypatch: pytest.MonkeyPatch, nome_host: str
) -> None:
    """Rifiuta host malformati prima di costruire percorsi dotenv."""
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.delenv("ENV_FILE", raising=False)
    monkeypatch.setattr(socket, "gethostname", lambda: nome_host)

    with pytest.raises(ValueError, match="Hostname non valido"):
        mersenne_backend.config.impostazioni._determina_env_file()


def test_env_file_vuoto_viene_rifiutato(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rifiuta un riferimento ENV_FILE esplicitamente vuoto."""
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.setattr(socket, "gethostname", lambda: "desktop")
    monkeypatch.setenv("ENV_FILE", "")

    with pytest.raises(ValueError, match="ENV_FILE deve indicare"):
        mersenne_backend.config.impostazioni._determina_env_file()


def test_file_specifico_vuoto_non_ripristina_valore_base(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    """Un valore vuoto host-specifico resta esplicito e viene rifiutato."""
    pulisci_variabili_impostazioni(monkeypatch)
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.setattr(socket, "gethostname", lambda: "server-gara")
    env_base = tmp_path / ".env"
    scrivi_dotenv(env_base, variabili_impostazioni_valide())
    scrivi_dotenv(tmp_path / ".env.server-gara", {"POSTGRES_USER": ""})
    monkeypatch.delenv("ENV_FILE", raising=False)

    with pytest.raises(pydantic.ValidationError):
        mersenne_backend.config.impostazioni.Impostazioni(
            _env_file=mersenne_backend.config.impostazioni._determina_env_file(
                tmp_path
            )
        )


def test_url_database_richiede_la_configurazione_postgres() -> None:
    """Senza le variabili PostgreSQL l'URL del database è rifiutato."""
    impostazioni = (
        mersenne_backend.config.impostazioni.Impostazioni.model_construct(
            POSTGRES_USER=None, POSTGRES_PASSWORD=None, POSTGRES_DB=None
        )
    )

    with pytest.raises(
        ValueError, match="Configurazione del database mancante"
    ):
        _ = impostazioni.url_database


def test_url_database_usa_host_porta_e_codifica_le_credenziali() -> None:
    """Costruisce un URL PostgreSQL configurabile e correttamente codificato."""
    impostazioni = (
        mersenne_backend.config.impostazioni.Impostazioni.model_construct(
            POSTGRES_HOST="127.0.0.1",
            POSTGRES_PORT=55432,
            POSTGRES_USER="utente@example",
            POSTGRES_PASSWORD="p@ss:word/?",
            POSTGRES_DB="gara/test",
        )
    )

    assert impostazioni.url_database == (
        "postgres://utente%40example:p%40ss%3Aword%2F%3F"
        "@127.0.0.1:55432/gara%2Ftest"
    )


def test_url_database_supporta_un_host_ipv6() -> None:
    """Racchiude fra parentesi quadre un host IPv6 nell'URL."""
    impostazioni = (
        mersenne_backend.config.impostazioni.Impostazioni.model_construct(
            POSTGRES_HOST="::1",
            POSTGRES_PORT=5432,
            POSTGRES_USER="utente",
            POSTGRES_PASSWORD="password",
            POSTGRES_DB="gara",
        )
    )

    assert impostazioni.url_database == (
        "postgres://utente:password@[::1]:5432/gara"
    )


@pytest.mark.skipif(
    os.getenv("IN_DOCKER", "false") == "true",
    reason="Il file .env di default non esiste dentro a Docker",
)
def test_default_env_esiste() -> None:
    """Verifica che il file .env di default esista (eccetto dentro a Docker)."""
    assert ENV_FILE_DEFAULT.exists()


@pytest.mark.skipif(
    not ENV_FILE_DEFAULT.exists(), reason="Il file .env di default non esiste"
)
def test_default_env_file_contiene_tutti_i_campi() -> None:
    """Verifica che il file .env di default contenga tutti i campi necessari."""
    campi_presenti: list[str] = []
    with ENV_FILE_DEFAULT.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            campo, _ = line.split("=", 1)
            campi_presenti.append(campo)
    campi_necessari = set(
        mersenne_backend.config.impostazioni.Impostazioni.model_fields.keys()
    ) - {"MERSENNE_MACHINE_CONFIG"}
    assert set(campi_presenti) == campi_necessari, (
        "Il file .env non contiene tutti i campi necessari della classe "
        "Impostazioni. La differenza simmetrica è: "
        + str(set(campi_presenti) ^ campi_necessari)
    )


@pytest.mark.skipif(
    not ENV_FILE_DEFAULT.exists(), reason="Il file .env di default non esiste"
)
def test_default_env_file_costruisce_impostazioni_correttamente(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifica che il file .env di default costruisca le impostazioni."""
    pulisci_variabili_impostazioni(monkeypatch)
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.setenv("ENV_FILE", str(ENV_FILE_DEFAULT))
    impostazioni = crea_impostazioni()
    for (
        campo
    ) in mersenne_backend.config.impostazioni.Impostazioni.model_fields.keys():
        assert hasattr(impostazioni, campo)


@pytest.mark.parametrize(
    "in_docker, sovrascrivi_env_file",
    [
        (None, False),
        (None, True),
        ("false", False),
        ("false", True),
        ("true", False),
        ("true", True),
    ],
)
def test_impostazioni_variabili_ambiente(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
    in_docker: str | None,
    sovrascrivi_env_file: bool,
) -> None:
    """Verifica che le variabili d'ambiente abbiano la precedenza."""
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.delenv("ENV_FILE", raising=False)

    errato: dict[str, typing.Any] = {}
    corretto: dict[str, typing.Any] = {}
    for (
        campo,
        attributi,
    ) in mersenne_backend.config.impostazioni.Impostazioni.model_fields.items():
        if campo == "MERSENNE_MACHINE_CONFIG":
            continue
        if campo == "MERSENNE_ENVIRONMENT":
            errato[campo] = "development"
            corretto[campo] = "test"
        elif campo == "ADMIN_PASSWORD":
            errato[campo] = "password-errata-lunga"
            corretto[campo] = "password-corretta-lunga"
        elif campo == "TOKEN_SECRET":
            errato[campo] = (
                "segreto-token-errato-00000000000000000000000000000000"
            )
            corretto[campo] = (
                "segreto-token-corretto-00000000000000000000000000000000"
            )
        elif campo == "GIURIA_PASSWORD":
            errato[campo] = "password-giuria-errata-lunga"
            corretto[campo] = "password-giuria-corretta-lunga"
        elif attributi.annotation in (str, pydantic.SecretStr):
            errato[campo] = "errato"
            corretto[campo] = "corretto"
        elif attributi.annotation is int:
            errato[campo] = 1
            corretto[campo] = 5432
        else:
            raise ValueError(f"Tipo {attributi.annotation} non supportato")

    if in_docker is not None:
        monkeypatch.setenv("IN_DOCKER", in_docker)
    if sovrascrivi_env_file:
        env_file = tmp_path / ".env"
        contenuto = ""
        for campo, valore in errato.items():
            contenuto += f"{campo}={valore}\n"
        env_file.write_text(contenuto)
        monkeypatch.setenv("ENV_FILE", str(env_file))

    for campo, valore in corretto.items():
        monkeypatch.setenv(campo, str(valore))

    impostazioni = crea_impostazioni()
    for campo, valore in corretto.items():
        ricevuto = getattr(impostazioni, campo)
        if isinstance(ricevuto, pydantic.SecretStr):
            ricevuto = ricevuto.get_secret_value()
        assert ricevuto == valore


@pytest.mark.parametrize(
    "in_docker, sovrascrivi_env, mancante_o_vuoto",
    [
        ("false", None, "mancante"),
        ("false", None, "vuoto"),
        ("false", "file", "mancante"),
        ("false", "file", "vuoto"),
        ("false", "ambiente", "mancante"),
        ("false", "ambiente", "vuoto"),
        ("true", None, "mancante"),
        ("true", None, "vuoto"),
        ("true", "file", "mancante"),
        ("true", "file", "vuoto"),
        ("true", "ambiente", "mancante"),
        ("true", "ambiente", "vuoto"),
    ],
)
def test_impostazioni_campo_mancante(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
    in_docker: str | None,
    sovrascrivi_env: str,
    mancante_o_vuoto: str,
) -> None:
    """Verifica che campi mancanti o vuoti causino un errore di validazione."""
    monkeypatch.delenv("IN_DOCKER", raising=False)
    monkeypatch.delenv("ENV_FILE", raising=False)

    campi = set(
        mersenne_backend.config.impostazioni.Impostazioni.model_fields.keys()
    )
    for campo in campi:
        monkeypatch.delenv(campo, raising=False)

    if in_docker is not None:
        monkeypatch.setenv("IN_DOCKER", in_docker)
    if sovrascrivi_env == "file":
        env_file = tmp_path / ".env"
        if mancante_o_vuoto == "vuoto":
            for campo in campi:
                env_file.write_text(f"{campo}=\n")
        else:
            assert mancante_o_vuoto == "mancante"
        monkeypatch.setenv("ENV_FILE", str(env_file))
    elif sovrascrivi_env == "ambiente":
        if mancante_o_vuoto == "vuoto":
            for campo in campi:
                monkeypatch.setenv(campo, "")
        else:
            assert mancante_o_vuoto == "mancante"
        monkeypatch.setenv("ENV_FILE", "/dev/null")
    else:
        assert sovrascrivi_env is None

    atteso_errore = True
    if (
        in_docker != "true"
        and sovrascrivi_env is None
        and ENV_FILE_DEFAULT.exists()
    ):
        # Se il file .env di default esiste e non lo stiamo né ignorando per
        # via di docker, né sovrascrivendolo con un altro file .env e né
        # sovascrivendolo con le variabili d'ambiente, allora ci aspettiamo
        # che le impostazioni vengano lette correttamente dal file .env di
        # default, e quindi il la creazione dell'istanza di Impostazioni
        # in realtà avrà successo anziché fallire con un errore di validazione.
        atteso_errore = False

    if atteso_errore:
        with pytest.raises(pydantic.ValidationError):
            crea_impostazioni()
    else:
        crea_impostazioni()
