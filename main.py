"""Entrypoint fino do pipeline diário Clash of Clans HeadCount."""

import logging

from src.coc_auth import obter_token_dinamico
from src.pipeline import run_pipeline

__all__ = ["obter_token_dinamico", "run_pipeline"]


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    run_pipeline()
