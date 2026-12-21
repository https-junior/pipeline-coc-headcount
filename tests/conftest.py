"""Fixtures compartilhadas e fakes de Google Sheets para os testes unitários."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import gspread
import pytest


@pytest.fixture
def sample_clan_payload() -> dict[str, Any]:
    return {
        "tag": "#2C8UR0G0L",
        "name": "Clã Teste",
        "clanLevel": 15,
        "clanPoints": 32100,
        "clanCapitalPoints": 1850,
        "warWinStreak": 4,
        "warLeague": {"id": 48000010, "name": "Crystal League III"},
        "members": 3,
        "memberList": [
            {
                "name": "Alpha",
                "tag": "#aaa111",
                "role": "leader",
                "expLevel": 210,
                "townHallLevel": 16,
                "leagueTier": {"id": 105000025, "name": "Titan League 25"},
                "trophies": 4200,
                "clanRank": 1,
                "donations": 1500,
                "donationsReceived": 500,
            },
            {
                "name": "Bravo",
                "tag": "#BBB222",
                "role": "coLeader",
                "expLevel": 180,
                "townHallLevel": 14,
                "league": {"id": 29000015, "name": "Master League I"},
                "trophies": 2800,
                "clanRank": 2,
                "donations": 200,
                "donationsReceived": 0,
            },
            {
                "name": "Charlie",
                "tag": "#CCC333",
                "role": "member",
                "expLevel": 120,
                "townHallLevel": 11,
                "trophies": 0,
                "clanRank": 3,
                "donations": 0,
                "donationsReceived": 0,
            },
        ],
    }


@pytest.fixture
def sample_current_war_payload() -> dict[str, Any]:
    return {
        "state": "inWar",
        "endTime": "20261222T180000.000Z",
        "attacksPerMember": 2,
        "clan": {
            "tag": "#2C8UR0G0L",
            "members": [
                {
                    "tag": "#AAA111",
                    "attacks": [
                        {"stars": 3, "destructionPercentage": 100},
                        {"stars": 2, "destructionPercentage": 85},
                    ],
                },
                {
                    "tag": "#BBB222",
                    "attacks": [],
                },
            ],
        },
    }


@pytest.fixture
def sample_league_group_payload() -> dict[str, Any]:
    return {
        "state": "inWar",
        "season": "2026-12",
        "rounds": [
            {"warTags": ["#W1", "#OTHER1"]},
            {"warTags": ["#W2", "#0"]},
            {"warTags": ["#W3"]},
        ],
    }


@pytest.fixture
def sample_cwl_wars_payload() -> list[dict[str, Any]]:
    return [
        # Rodada 1: warEnded (nosso clã em "clan")
        {
            "state": "warEnded",
            "clan": {
                "tag": "#2C8UR0G0L",
                "members": [
                    {
                        "tag": "#AAA111",
                        "attacks": [{"stars": 3, "destructionPercentage": 100}],
                    },
                    {
                        "tag": "#BBB222",
                        "attacks": [],
                    },
                ],
            },
            "opponent": {"tag": "#OPP1", "members": []},
        },
        # Rodada 2: inWar (nosso clã em "opponent")
        {
            "state": "inWar",
            "clan": {"tag": "#OPP2", "members": []},
            "opponent": {
                "tag": "#2C8UR0G0L",
                "members": [
                    {
                        "tag": "#AAA111",
                        "attacks": [{"stars": 2, "destructionPercentage": 78}],
                    },
                ],
            },
        },
        # Rodada 3: preparation (NÃO deve contar ataques nem dias escalado)
        {
            "state": "preparation",
            "clan": {
                "tag": "#2C8UR0G0L",
                "members": [
                    {"tag": "#AAA111", "attacks": []},
                    {"tag": "#CCC333", "attacks": []},
                ],
            },
            "opponent": {"tag": "#OPP3", "members": []},
        },
        # Guerra de outros clãs (ignorada)
        {
            "state": "inWar",
            "clan": {"tag": "#X1", "members": [{"tag": "#AAA111", "attacks": [{"stars": 3, "destructionPercentage": 100}]}]},
            "opponent": {"tag": "#X2", "members": []},
        },
    ]


@pytest.fixture
def sample_capital_payload() -> dict[str, Any]:
    return {
        "items": [
            {
                "state": "ended",
                "startTime": "20261218T070000.000Z",
                "members": [
                    {
                        "tag": "#AAA111",
                        "attacks": 6,
                        "attackLimit": 5,
                        "bonusAttackLimit": 1,
                        "capitalResourcesLooted": 14500,
                    },
                    {
                        "tag": "#CCC333",
                        "attacks": 2,
                        "attackLimit": 5,
                        "bonusAttackLimit": 0,
                        "capitalResourcesLooted": 3200,
                    },
                ],
            }
        ]
    }


@pytest.fixture
def sample_players_payload() -> dict[str, dict[str, Any] | None]:
    return {
        "#AAA111": {
            "tag": "#AAA111",
            "warPreference": "in",
            "warStars": 950,
            "clanCapitalContributions": 420000,
            "achievements": [
                {"name": "Gold Grab", "value": 1000000},
                {"name": "Games Champion", "value": 84500},
            ],
        },
        "#BBB222": None,  # Falha simulada individual em /players/{tag}
        "#CCC333": {
            "tag": "#CCC333",
            "warPreference": "out",
            "warStars": 120,
            "clanCapitalContributions": 15000,
            "achievements": [
                {"name": "Other Achievement", "value": 10},
            ],
        },
    }


class FakeWorksheet:
    """Fake em memória de gspread.Worksheet que registra tipos exatos e value_input_option."""

    def __init__(self, title: str, rows: list[list[Any]] | None = None, sheet_id: int = 0) -> None:
        self.title = title
        self.id = sheet_id
        self.rows: list[list[Any]] = deepcopy(rows) if rows else []
        self.append_calls: list[tuple[list[list[Any]], str | None]] = []
        self.update_calls: list[tuple[list[list[Any]], str | None, str | None]] = []
        self.clear_calls: int = 0
        self.resize_calls: list[tuple[int | None, int | None]] = []

    def row_values(self, row: int) -> list[str]:
        idx = row - 1
        if idx < 0 or idx >= len(self.rows):
            return []
        return [str(cell) for cell in self.rows[idx]]

    def col_values(self, col: int) -> list[str]:
        idx = col - 1
        resultado: list[str] = []
        for row in self.rows:
            if idx < len(row):
                resultado.append(str(row[idx]))
            else:
                resultado.append("")
        return resultado

    def append_rows(self, values: list[list[Any]], value_input_option: str | None = None) -> None:
        self.append_calls.append((deepcopy(values), value_input_option))
        self.rows.extend(deepcopy(values))

    def get_all_values(self, value_render_option: str | None = None) -> list[list[Any]]:
        return deepcopy(self.rows)

    def clear(self) -> None:
        self.clear_calls += 1
        self.rows = []

    def resize(self, rows: int | None = None, cols: int | None = None) -> None:
        self.resize_calls.append((rows, cols))

    def update(
        self,
        values: list[list[Any]],
        range_name: str | None = None,
        value_input_option: str | None = None,
    ) -> None:
        self.update_calls.append((deepcopy(values), range_name, value_input_option))
        self.rows = deepcopy(values)


class FakeSpreadsheet:
    def __init__(
        self,
        worksheets: dict[str, FakeWorksheet] | None = None,
        basic_filters: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self.worksheets: dict[str, FakeWorksheet] = dict(worksheets or {})
        for idx, ws in enumerate(self.worksheets.values()):
            if ws.id == 0 and idx > 0:
                ws.id = idx
        self.basic_filters: dict[str, dict[str, Any]] = dict(basic_filters or {})
        self.added_titles: list[tuple[str, int, int]] = []
        self.batch_update_calls: list[dict[str, Any]] = []

    def worksheet(self, title: str) -> FakeWorksheet:
        if title not in self.worksheets:
            raise gspread.WorksheetNotFound(title)
        return self.worksheets[title]

    def add_worksheet(self, title: str, rows: int, cols: int) -> FakeWorksheet:
        ws = FakeWorksheet(title, sheet_id=len(self.worksheets) + 1)
        self.worksheets[title] = ws
        self.added_titles.append((title, rows, cols))
        return ws

    def fetch_sheet_metadata(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        sheets_meta: list[dict[str, Any]] = []
        for title, ws in self.worksheets.items():
            entry: dict[str, Any] = {
                "properties": {"sheetId": ws.id, "title": title}
            }
            if title in self.basic_filters:
                entry["basicFilter"] = deepcopy(self.basic_filters[title])
            sheets_meta.append(entry)
        return {"sheets": sheets_meta}

    def batch_update(self, body: dict[str, Any]) -> dict[str, Any]:
        self.batch_update_calls.append(deepcopy(body))
        for req in body.get("requests") or []:
            if "clearBasicFilter" in req:
                target_id = req["clearBasicFilter"].get("sheetId")
                for title, ws in self.worksheets.items():
                    if ws.id == target_id:
                        self.basic_filters.pop(title, None)
        return {}


class FakeGspreadClient:
    def __init__(self, spreadsheets: dict[str, FakeSpreadsheet]) -> None:
        self.spreadsheets = spreadsheets
        self.opened_by_key: list[str] = []
        self.opened_by_name: list[str] = []

    def open_by_key(self, key: str) -> FakeSpreadsheet:
        self.opened_by_key.append(key)
        return self.spreadsheets[key]

    def open(self, title: str) -> FakeSpreadsheet:
        self.opened_by_name.append(title)
        raise AssertionError("open() por nome não deve ser usado; utilize open_by_key().")
