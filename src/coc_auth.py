"""Autenticação dinâmica e revogação segura de chaves no portal Supercell."""

from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import logging

import requests

from src.config import SUPERCELL_KEY_NAME
from src.http_client import build_http_session

logger = logging.getLogger(__name__)

SUPERCELL_PORTAL_BASE = "https://developer.clashofclans.com/api"
IPIFY_URL = "https://api.ipify.org"


@dataclass
class ChaveTemporaria:
    """Representa uma chave temporária criada para a execução atual."""

    token: str
    key_id: str
    session: requests.Session
    key_name: str = SUPERCELL_KEY_NAME


def _safe_json(response: requests.Response, context: str) -> dict:
    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError(f"Resposta JSON inválida em {context} (HTTP {response.status_code}).") from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"Formato de resposta inesperado em {context}.")
    return data


def revogar_chave_dinamica(
    session: requests.Session,
    key_id: str,
    *,
    timeout: float = 15.0,
) -> bool:
    """Revoga uma chave da API pelo seu ID sem mascarar erros no bloco finally."""
    if not key_id:
        logger.warning("ID de chave vazio; revogação ignorada.")
        return False

    try:
        resp = session.post(
            f"{SUPERCELL_PORTAL_BASE}/apikey/revoke",
            json={"id": key_id},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        logger.warning("Erro de rede ao revogar chave temporária (%s).", exc.__class__.__name__)
        return False

    if 200 <= resp.status_code < 300:
        logger.info("Chave temporária revogada com sucesso.")
        return True

    logger.warning("Falha ao revogar chave temporária (HTTP %s).", resp.status_code)
    return False


def obter_token_dinamico(
    email: str,
    password: str,
    *,
    session: requests.Session | None = None,
    ip_session: requests.Session | None = None,
    timeout: float = 15.0,
    key_name: str = SUPERCELL_KEY_NAME,
) -> ChaveTemporaria:
    """Autentica no portal Supercell, limpa chaves antigas e cria uma chave temporária."""
    if not email or not password:
        raise RuntimeError(
            "Credenciais da Supercell ausentes. Defina SUPERCELL_EMAIL e SUPERCELL_PASSWORD."
        )

    owns_portal_session = session is None
    owns_ip_session = ip_session is None

    portal_session = session or build_http_session(
        timeout=timeout,
        allowed_methods=frozenset({"GET", "HEAD", "OPTIONS"}),
    )
    public_ip_session = ip_session or build_http_session(timeout=timeout)

    try:
        logger.info("Autenticando no portal da Supercell...")
        login_resp = portal_session.post(
            f"{SUPERCELL_PORTAL_BASE}/login",
            json={"email": email, "password": password},
            timeout=timeout,
        )
        if login_resp.status_code != 200:
            raise RuntimeError(
                f"Falha no login do portal Supercell (HTTP {login_resp.status_code})."
            )

        ip_resp = public_ip_session.get(IPIFY_URL, timeout=timeout)
        if ip_resp.status_code != 200:
            raise RuntimeError(
                f"Falha ao obter IP público via api.ipify.org (HTTP {ip_resp.status_code})."
            )
        ip_nuvem = ip_resp.text.strip()
        try:
            ipaddress.ip_address(ip_nuvem)
        except ValueError as exc:
            raise RuntimeError("Endereço IP retornado por api.ipify.org é inválido.") from exc
        logger.info("IP público do runner detectado com sucesso.")

        logger.info("Listando chaves existentes do bot...")
        list_resp = portal_session.post(
            f"{SUPERCELL_PORTAL_BASE}/apikey/list",
            timeout=timeout,
        )
        if list_resp.status_code != 200:
            raise RuntimeError(
                f"Falha ao listar chaves em apikey/list (HTTP {list_resp.status_code})."
            )
        chaves_data = _safe_json(list_resp, "apikey/list")
        antigas = [
            chave
            for chave in chaves_data.get("keys", [])
            if isinstance(chave, dict) and chave.get("name") == key_name and chave.get("id")
        ]
        if antigas:
            logger.info("Revogando %d chave(s) antiga(s) do bot...", len(antigas))
            for chave in antigas:
                revogar_chave_dinamica(portal_session, str(chave["id"]), timeout=timeout)

        logger.info("Criando nova chave temporária de acesso...")
        create_resp = portal_session.post(
            f"{SUPERCELL_PORTAL_BASE}/apikey/create",
            json={
                "name": key_name,
                "description": "Gerado dinamicamente pelo pipeline",
                "cidrRanges": [ip_nuvem],
                "scopes": ["clash"],
            },
            timeout=timeout,
        )
        if not (200 <= create_resp.status_code < 300):
            raise RuntimeError(
                f"Falha ao criar chave em apikey/create (HTTP {create_resp.status_code})."
            )

        create_data = _safe_json(create_resp, "apikey/create")
        key_obj = create_data.get("key")
        if not isinstance(key_obj, dict):
            raise RuntimeError("Resposta de apikey/create não contém o objeto 'key'.")

        token = key_obj.get("key")
        key_id = key_obj.get("id")
        if not isinstance(token, str) or not token.strip():
            raise RuntimeError("Resposta de apikey/create não contém um token válido.")
        if not isinstance(key_id, str) or not key_id.strip():
            raise RuntimeError("Resposta de apikey/create não contém um ID de chave válido.")

        return ChaveTemporaria(
            token=token.strip(),
            key_id=key_id.strip(),
            session=portal_session,
            key_name=key_name,
        )
    except Exception:
        if owns_portal_session:
            portal_session.close()
        raise
    finally:
        if owns_ip_session:
            public_ip_session.close()
