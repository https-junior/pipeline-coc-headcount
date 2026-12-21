"""Entrypoint fino do pipeline diário Clash of Clans HeadCount."""

from __future__ import annotations

import argparse
import logging

from src.coc_auth import obter_token_dinamico
from src.pipeline import run_modeling, run_pipeline

__all__ = ["obter_token_dinamico", "run_modeling", "run_pipeline"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Pipeline diário Clash of Clans HeadCount (coleta, modelagem e export JSON)."
    )
    parser.add_argument(
        "--only-model",
        action="store_true",
        help="Executa apenas a modelagem analítica e export JSON a partir do Google Sheets.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Executa a modelagem sem gravar no Google Sheets (gera JSON somente se --output-json for informado).",
    )
    parser.add_argument(
        "--skip-model",
        action="store_true",
        help="Pula a etapa de modelagem analítica e export JSON após a coleta bruta.",
    )
    parser.add_argument(
        "--skip-sheets-write",
        action="store_true",
        help="Não grava as abas analíticas no Google Sheets.",
    )
    parser.add_argument(
        "--skip-json",
        action="store_true",
        help="Não exporta o arquivo docs/data/dashboard.json.",
    )
    parser.add_argument(
        "--output-json",
        default=None,
        help="Caminho alternativo para o JSON do dashboard.",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.dry_run:
        write_sheets = False
        write_json = bool(args.output_json)
    else:
        write_sheets = not args.skip_sheets_write
        write_json = not args.skip_json

    run_pipeline(
        only_model=args.only_model,
        skip_model=args.skip_model,
        write_sheets=write_sheets,
        write_json=write_json,
        dashboard_path=args.output_json,
    )


if __name__ == "__main__":
    main()
