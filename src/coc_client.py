"""Cliente para a API oficial do Clash of Clans com Session compartilhada."""

from __future__ import annotations

import logging
from typing import Iterable

import requests

from src.config import codificar_tag_url, normalizar_tag
from src.http_client import build_http_session

logger = logging.getLogger(__name__)

COC_API_BASE = "https://api.clashofclans.com/v1"


class CoCClient:
    """Encapsula chamadas à API Clash of Clans reutilizando uma única Session."""

    def __init__(
        self,
        token: str,
        clan_tag: str,
        *,
        session: requests.Session | None = None,
        timeout: float = 15.0,
        max_retries: int = 5,
        backoff_factor: float = 2.0,
    ) -> None:
        self.clan_tag = normalizar_tag(clan_tag)
        self.encoded_clan_tag = codificar_tag_url(self.clan_tag)
        self.timeout = timeout
        self._owns_session = session is None
        self.session = session or build_http_session(
            timeout=timeout,
            max_retries=max_retries,
            backoff_factor=backoff_factor,
        )
        self.session.headers["Authorization"] = f"Bearer {token}"

    def __enter__(self) -> CoCClient:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_session:
            self.session.close()

    def _get_json(
        self,
        path: str,
        *,
        allow_not_found: bool = False,
        context_label: str = "",
    ) -> dict | None:
        label = context_label or path
        try:
            response = self.session.get(f"{COC_API_BASE}{path}", timeout=self.timeout)
        except requests.RequestException as exc:
            logger.warning("Erro de rede em %s (%s).", label, exc.__class__.__name__)
            return None

        if response.status_code == 200:
            try:
                payload = response.json()
            except ValueError:
                logger.warning("JSON inválido recebido em %s.", label)
                return None
            return payload if isinstance(payload, dict) else None

        if response.status_code == 404 and allow_not_found:
            logger.info("Recurso não encontrado (404) em %s; seguindo sem dados.", label)
            return None

        logger.warning("Erro HTTP %s ao consultar %s.", response.status_code, label)
        return None

    def get_clan(self) -> dict:
        data = self._get_json(
            f"/clans/{self.encoded_clan_tag}",
            context_label="dados do clã",
        )
        if data is None:
            raise RuntimeError("Não foi possível obter os dados base do clã. Interrompendo pipeline.")
        return data

    def get_current_war(self) -> dict | None:
        return self._get_json(
            f"/clans/{self.encoded_clan_tag}/currentwar",
            context_label="guerra atual",
        )

    def get_league_group(self) -> dict | None:
        return self._get_json(
            f"/clans/{self.encoded_clan_tag}/currentwar/leaguegroup",
            allow_not_found=True,
            context_label="grupo da liga (CWL)",
        )

    def get_cwl_war(self, war_tag: str) -> dict | None:
        encoded = codificar_tag_url(war_tag)
        return self._get_json(
            f"/clanwarleagues/wars/{encoded}",
            allow_not_found=True,
            context_label=f"guerra CWL {normalizar_tag(war_tag)}",
        )

    def get_cwl_wars(self, dados_liga_grupo: dict | None) -> list[dict]:
        if not dados_liga_grupo or dados_liga_grupo.get("state") == "notInWar":
            return []

        war_tags = [
            tag
            for rodada in dados_liga_grupo.get("rounds", [])
            if isinstance(rodada, dict)
            for tag in rodada.get("warTags", [])
            if tag and tag != "#0"
        ]
        guerras: list[dict] = []
        for war_tag in war_tags:
            guerra = self.get_cwl_war(war_tag)
            if guerra is not None:
                guerras.append(guerra)
        return guerras

    def get_capital_raid_seasons(self, limit: int = 1) -> dict | None:
        return self._get_json(
            f"/clans/{self.encoded_clan_tag}/capitalraidseasons?limit={limit}",
            context_label="raids da capital",
        )

    def get_player(self, player_tag: str) -> dict | None:
        tag_norm = normalizar_tag(player_tag)
        encoded = codificar_tag_url(tag_norm)
        return self._get_json(
            f"/players/{encoded}",
            allow_not_found=True,
            context_label=f"perfil do jogador {tag_norm}",
        )

    def get_players(self, player_tags: Iterable[str]) -> dict[str, dict | None]:
        perfis: dict[str, dict | None] = {}
        sucessos = 0
        falhas = 0
        for raw_tag in player_tags:
            tag_norm = normalizar_tag(raw_tag)
            perfil = self.get_player(tag_norm)
            perfis[tag_norm] = perfil
            if perfil is not None:
                sucessos += 1
            else:
                falhas += 1
        logger.info("Perfis individuais coletados: %d sucesso(s), %d falha(s).", sucessos, falhas)
        return perfis
