# Copyright (C) 2026 degli autori di mersenne
#
# Questo file fa parte di mersenne.
#
# SPDX-License-Identifier: MIT
"""Configurazione dell'applicazione tramite variabili d'ambiente."""

import os
import pathlib
import socket
import typing
import urllib.parse

import pydantic
import pydantic_settings

import mersenne_backend.sicurezza.password


def _hostname_valido(nome_host: str) -> bool:
    """Controlla un hostname senza risolverlo tramite DNS."""
    if not nome_host or len(nome_host) > 253:
        return False
    etichette = nome_host.split(".")
    for etichetta in etichette:
        if not 1 <= len(etichetta) <= 63:
            return False
        if not etichetta[0].isascii() or not etichetta[0].isalnum():
            return False
        if not etichetta[-1].isascii() or not etichetta[-1].isalnum():
            return False
        if any(
            not carattere.isascii()
            or not (carattere.isalnum() or carattere == "-")
            for carattere in etichetta
        ):
            return False
    return True


def _determina_env_file(radice: pathlib.Path | None = None) -> str | None:
    """Seleziona un solo dotenv esplicito o specifico dell'host."""
    in_docker = os.getenv("IN_DOCKER", "false") == "true"
    if in_docker:
        return None

    env_file = os.getenv("ENV_FILE")
    if env_file is not None:
        if not env_file:
            raise ValueError("ENV_FILE deve indicare un percorso non vuoto")
        return env_file

    directory_progetto = radice or pathlib.Path(__file__).resolve().parents[4]
    nome_host = socket.gethostname()
    if not _hostname_valido(nome_host):
        raise ValueError("Hostname non valido per la configurazione locale")

    nome_breve = nome_host.split(".", 1)[0]
    nomi_specifici = tuple(dict.fromkeys((nome_host, nome_breve)))
    for nome_specifico in nomi_specifici:
        percorso_specifico = directory_progetto / f".env.{nome_specifico}"
        if percorso_specifico.is_symlink():
            raise ValueError(
                "Il file dotenv specifico della macchina non può essere un link"
            )
        if percorso_specifico.exists():
            if not percorso_specifico.is_file():
                raise ValueError(
                    "Il percorso dotenv specifico della macchina non è un file"
                )
            return str(percorso_specifico)

    return str(directory_progetto / ".env")


class Impostazioni(pydantic_settings.BaseSettings):
    """Impostazioni dell'applicazione lette dalle variabili d'ambiente.

    Tutti i campi devono essere definiti e non vuoti, riempiti o da variabili
    d'ambiente o da file .env. La notazione '= pydantic.Field(default=...)' che
    è presente in tutti i campi non imposta davvero un default, ma è un modo
    di aggirare il supporto limitato di type checker come ty, che altrimenti
    segnelarebbero un errore ogni volta che che viene istanziata la classe
    Impostazioni senza passare esplicitamente un valore per ogni campo.
    In realtà, se un campo è definito ma non è presente nelle variabili
    d'ambiente o nel file .env, o se è presente ma è vuoto, pydantic solleverà
    un errore di validazione.
    Riferimenti per la notazione '= pydantic.Field(default=...)':
    - https://github.com/astral-sh/ty/issues/1070
    - https://github.com/astral-sh/ty/issues/2130
    - https://github.com/pydantic/pydantic-settings/issues/201
    """

    model_config = pydantic_settings.SettingsConfigDict(
        # In esecuzione locale viene selezionato un solo dotenv specifico
        # dell'host o, se assente, il file .env di base.
        # Invece, quando siamo dentro Docker non vogliamo caricare nessun file
        # .env perché le variabili d'ambiente sono già esplicitamente passate
        # al container tramite il file compose.yml.
        env_file=_determina_env_file(),
        # Un valore vuoto resta esplicito e viene sottoposto alla validazione;
        # non deve far riemergere il valore di un file dotenv meno prioritario.
        env_ignore_empty=False,
        # Gli errori non devono ripetere i valori di configurazione.
        hide_input_in_errors=True,
        # Se una configurazione letta da un file .env è definita ma non è tra
        # i campi definiti nella classe Impostazioni, solleva un errore.
        extra="forbid",
    )

    MERSENNE_ENVIRONMENT: typing.Literal[
        "development", "test", "production"
    ] = pydantic.Field(default=...)
    MERSENNE_MACHINE_CONFIG: typing.Annotated[
        str | None, pydantic.StringConstraints(min_length=1)
    ] = None
    POSTGRES_HOST: str = pydantic.Field(default="postgres", min_length=1)
    POSTGRES_PORT: int = pydantic.Field(default=5432, ge=1, le=65535)
    POSTGRES_USER: str = pydantic.Field(default=..., min_length=1)
    POSTGRES_PASSWORD: str = pydantic.Field(default=..., min_length=1)
    POSTGRES_DB: str = pydantic.Field(default=..., min_length=1)
    REDIS_URL: typing.Annotated[
        str,
        pydantic.StringConstraints(min_length=1),
        pydantic.Field(description="URL di Redis per funzionalità future."),
    ] = pydantic.Field(default=...)
    REDIS_PASSWORD: str = pydantic.Field(default=..., min_length=1)
    TOKEN_SECRET: pydantic.SecretStr = pydantic.Field(
        default=..., min_length=43, max_length=256
    )
    ADMIN_PASSWORD: pydantic.SecretStr = pydantic.Field(
        default=...,
        min_length=mersenne_backend.sicurezza.password.LUNGHEZZA_MINIMA_PASSWORD,
        max_length=mersenne_backend.sicurezza.password.LUNGHEZZA_MASSIMA_PASSWORD,
    )
    GIURIA_NUMERO_UTENTI: int = pydantic.Field(default=..., ge=0)
    GIURIA_PASSWORD: pydantic.SecretStr = pydantic.Field(
        default=...,
        min_length=mersenne_backend.sicurezza.password.LUNGHEZZA_MINIMA_PASSWORD,
        max_length=mersenne_backend.sicurezza.password.LUNGHEZZA_MASSIMA_PASSWORD,
    )

    @pydantic.field_validator(
        "ADMIN_PASSWORD", "GIURIA_PASSWORD", mode="before"
    )
    @classmethod
    def normalizza_password_configurata(cls, valore: object) -> object:
        """Normalizza le password configurate nella forma Unicode canonica."""
        if isinstance(valore, pydantic.SecretStr):
            testo = valore.get_secret_value()
        elif isinstance(valore, str):
            testo = valore
        else:
            return valore
        password_normalizzata = (
            mersenne_backend.sicurezza.password.normalizza_password(testo)
        )
        return pydantic.SecretStr(password_normalizzata)

    @pydantic.model_validator(mode="after")
    def valida_segreti_e_profilo(self) -> typing.Self:
        """Rifiuta credenziali dimostrative o riutilizzate in produzione."""
        if self.MERSENNE_ENVIRONMENT == "production":
            credenziali = (
                self.POSTGRES_PASSWORD,
                self.REDIS_PASSWORD,
                self.ADMIN_PASSWORD.get_secret_value(),
                self.TOKEN_SECRET.get_secret_value(),
                self.GIURIA_PASSWORD.get_secret_value(),
            )
            if any(valore.startswith("demo-only-") for valore in credenziali):
                raise ValueError(
                    "Le credenziali dimostrative non sono ammesse in produzione"
                )
        if self.TOKEN_SECRET.get_secret_value() in (
            self.ADMIN_PASSWORD.get_secret_value(),
            self.GIURIA_PASSWORD.get_secret_value(),
        ):
            raise ValueError(
                "Il segreto dei token deve differire dalle password configurate"
            )
        if (
            self.MERSENNE_MACHINE_CONFIG is not None
            and self.MERSENNE_ENVIRONMENT not in ("test", "production")
        ):
            raise ValueError(
                "Una configurazione specifica deve dichiarare production"
            )
        return self

    @property
    def url_database(self) -> str:
        """Restituisce l'URL configurato, costruendo quello PostgreSQL."""
        variabili_postgres = (
            self.POSTGRES_HOST,
            self.POSTGRES_USER,
            self.POSTGRES_PASSWORD,
            self.POSTGRES_DB,
        )
        if not all(variabili_postgres):
            raise ValueError("Configurazione del database mancante")
        utente = urllib.parse.quote(self.POSTGRES_USER, safe="")
        password = urllib.parse.quote(self.POSTGRES_PASSWORD, safe="")
        database = urllib.parse.quote(self.POSTGRES_DB, safe="")
        host = self.POSTGRES_HOST
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        return f"postgres://{utente}:{password}@{host}:{self.POSTGRES_PORT}/{database}"


impostazioni = Impostazioni()
