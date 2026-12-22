"""Fixtures compartilhadas e fake PostgreSQL em memória para os testes unitários."""

from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timezone
from typing import Any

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


class FakePgTransaction:
    """Context manager transacional em memória com rollback em caso de exceção."""

    def __init__(self, conn: FakePgConn) -> None:
        self.conn = conn
        self._snapshot: dict[str, Any] | None = None

    def __enter__(self) -> FakePgTransaction:
        self._snapshot = {
            "applied_migrations": set(self.conn.applied_migrations),
            "bronze_tables": deepcopy(self.conn.bronze_tables),
            "bronze_keys": {k: set(v) for k, v in self.conn.bronze_keys.items()},
            "gold_tables": deepcopy(self.conn.gold_tables),
            "etl_runs": deepcopy(self.conn.etl_runs),
            "next_run_id": self.conn.next_run_id,
        }
        self.conn.tx_starts += 1
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        if exc_type is None:
            self.conn.tx_commits += 1
        else:
            if self._snapshot is not None:
                self.conn.applied_migrations = self._snapshot["applied_migrations"]
                self.conn.bronze_tables = self._snapshot["bronze_tables"]
                self.conn.bronze_keys = self._snapshot["bronze_keys"]
                self.conn.gold_tables = self._snapshot["gold_tables"]
                self.conn.etl_runs = self._snapshot["etl_runs"]
                self.conn.next_run_id = self._snapshot["next_run_id"]
            self.conn.tx_rollbacks += 1
        return False


class FakePgCursor:
    """Cursor psycopg v3 em memória para migrations, bronze, gold e bronze.etl_runs."""

    def __init__(self, conn: FakePgConn) -> None:
        self.conn = conn
        self.rowcount: int = 0
        self._rows: list[tuple[Any, ...]] = []

    def __enter__(self) -> FakePgCursor:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        return False

    def _check_fail(self, normalized: str) -> None:
        if self.conn.fail_on and self.conn.fail_on in normalized:
            msg = self.conn.fail_on_message or f"Falha simulada em: {self.conn.fail_on}"
            raise RuntimeError(msg)

    def execute(self, sql: str, params: Any = None) -> None:
        normalized = " ".join(sql.split())
        self.conn.executed.append((normalized, params))
        self._rows = []
        self.rowcount = 0
        self._check_fail(normalized)

        if "SELECT version FROM public.schema_migrations" in normalized:
            self._rows = [(v,) for v in sorted(self.conn.applied_migrations)]
            return
        if normalized.startswith("INSERT INTO public.schema_migrations"):
            if params:
                self.conn.applied_migrations.add(str(params[0]))
            self.rowcount = 1
            return
        if normalized.startswith("INSERT INTO bronze.etl_runs") and "RETURNING run_id" in normalized:
            self.conn.next_run_id += 1
            run_id = self.conn.next_run_id
            clan_tag, data_tratada, mode = params
            self.conn.etl_runs[run_id] = {
                "run_id": run_id,
                "clan_tag": clan_tag,
                "data_tratada": data_tratada,
                "mode": mode,
                "status": "RUNNING",
                "rows_bronze": 0,
                "rows_gold": 0,
                "started_at": datetime.now(timezone.utc),
                "finished_at": None,
                "error_message": None,
            }
            self._rows = [(run_id,)]
            self.rowcount = 1
            return
        if normalized.startswith("UPDATE bronze.etl_runs"):
            status, rows_bronze, rows_gold, error_message, data_ref, run_id = params
            run = self.conn.etl_runs.get(int(run_id))
            if run is not None:
                run["status"] = status
                run["rows_bronze"] = rows_bronze
                run["rows_gold"] = rows_gold
                run["error_message"] = error_message
                if data_ref is not None:
                    run["data_tratada"] = data_ref
                run["finished_at"] = datetime.now(timezone.utc)
                self.rowcount = 1
            return
        if normalized.startswith("DELETE FROM gold."):
            table_name = normalized.split("DELETE FROM gold.", 1)[1].split(" ", 1)[0]
            clan_tag = params[0] if params else None
            existing = self.conn.gold_tables.get(table_name, [])
            kept = [row for row in existing if row[0] != clan_tag]
            self.rowcount = len(existing) - len(kept)
            self.conn.gold_tables[table_name] = kept
            return
        if normalized.startswith("SELECT ") and "FROM bronze.raw_member_daily" in normalized:
            clan_tag = params[0] if params else None
            rows = [
                row
                for row in self.conn.bronze_tables["raw_member_daily"]
                if row[0] == clan_tag
            ]
            rows.sort(key=lambda r: (r[1], r[18] if r[18] != "" else r[1].isoformat(), r[3]))
            self._rows = [
                tuple(
                    (r[1].isoformat() if r[18] == "" else r[18]) if idx == 18 else r[idx]
                    for idx in range(2, len(r))
                )
                for r in rows
            ]
            return
        if normalized.startswith("SELECT ") and "FROM bronze.raw_member_snapshot" in normalized:
            clan_tag = params[0] if params else None
            rows = [
                row
                for row in self.conn.bronze_tables["raw_member_snapshot"]
                if row[0] == clan_tag
            ]
            rows.sort(key=lambda r: (r[2], r[1], r[3]))
            self._rows = [tuple(r[1:]) for r in rows]
            return
        if normalized.startswith("SELECT ") and "FROM bronze.raw_clan_meta" in normalized:
            clan_tag = params[0] if params else None
            rows = [
                row
                for row in self.conn.bronze_tables["raw_clan_meta"]
                if row[2] == clan_tag
            ]
            rows.sort(key=lambda r: (r[1], r[0]))
            self._rows = [tuple(r) for r in rows]
            return

    def executemany(self, sql: str, params_seq: Any) -> None:
        normalized = " ".join(sql.split())
        rows = [tuple(r) for r in params_seq]
        self.conn.executemany_calls.append((normalized, rows))
        self._check_fail(normalized)

        if normalized.startswith("INSERT INTO bronze.raw_member_daily"):
            inserted = 0
            for row in rows:
                key = (row[0], row[1], row[3])
                if key not in self.conn.bronze_keys["raw_member_daily"]:
                    self.conn.bronze_keys["raw_member_daily"].add(key)
                    self.conn.bronze_tables["raw_member_daily"].append(row)
                    inserted += 1
            self.rowcount = inserted
            return
        if normalized.startswith("INSERT INTO bronze.raw_member_snapshot"):
            inserted = 0
            for row in rows:
                key = (row[0], row[2], row[3])
                if key not in self.conn.bronze_keys["raw_member_snapshot"]:
                    self.conn.bronze_keys["raw_member_snapshot"].add(key)
                    self.conn.bronze_tables["raw_member_snapshot"].append(row)
                    inserted += 1
            self.rowcount = inserted
            return
        if normalized.startswith("INSERT INTO bronze.raw_clan_meta"):
            inserted = 0
            for row in rows:
                key = (row[2], row[1])
                if key not in self.conn.bronze_keys["raw_clan_meta"]:
                    self.conn.bronze_keys["raw_clan_meta"].add(key)
                    self.conn.bronze_tables["raw_clan_meta"].append(row)
                    inserted += 1
            self.rowcount = inserted
            return
        if normalized.startswith("INSERT INTO gold."):
            table_name = normalized.split("INSERT INTO gold.", 1)[1].split(" ", 1)[0]
            self.conn.gold_tables.setdefault(table_name, []).extend(rows)
            self.rowcount = len(rows)
            return
        self.rowcount = len(rows)

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None


class FakePgConn:
    """Fake em memória de psycopg.Connection compatível com src/postgres_loader.py."""

    def __init__(
        self,
        *,
        applied_migrations: set[str] | None = None,
        fail_on: str | None = None,
        fail_on_message: str | None = None,
    ) -> None:
        self.applied_migrations: set[str] = set(applied_migrations or set())
        self.fail_on = fail_on
        self.fail_on_message = fail_on_message
        self.bronze_tables: dict[str, list[tuple[Any, ...]]] = {
            "raw_member_daily": [],
            "raw_member_snapshot": [],
            "raw_clan_meta": [],
        }
        self.bronze_keys: dict[str, set[tuple[Any, ...]]] = {
            "raw_member_daily": set(),
            "raw_member_snapshot": set(),
            "raw_clan_meta": set(),
        }
        self.gold_tables: dict[str, list[tuple[Any, ...]]] = {}
        self.etl_runs: dict[int, dict[str, Any]] = {}
        self.next_run_id: int = 0
        self.executed: list[tuple[str, Any]] = []
        self.executemany_calls: list[tuple[str, list[tuple[Any, ...]]]] = []
        self.tx_starts: int = 0
        self.tx_commits: int = 0
        self.tx_rollbacks: int = 0
        self.closed: bool = False

    def transaction(self) -> FakePgTransaction:
        return FakePgTransaction(self)

    def cursor(self) -> FakePgCursor:
        return FakePgCursor(self)

    def close(self) -> None:
        self.closed = True
