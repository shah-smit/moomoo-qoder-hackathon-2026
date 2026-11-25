from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    risk: dict
    strategy: dict
    universe: dict
    sources: dict
    config_hash: str

    @property
    def members(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for eco, spec in self.universe["ecosystems"].items():
            for sym, cls in spec["members"].items():
                out.setdefault(sym, {"ecosystem": eco, "classification": cls})
        for sym, spec in self.event_trades.items():
            out.setdefault(sym, {"ecosystem": spec["ecosystem"], "classification": spec["classification"]})
        return out

    @property
    def event_trades(self) -> dict[str, dict]:
        return {s: e for s, e in (self.universe.get("event_trades") or {}).items() if e.get("enabled")}

    @property
    def tradable(self) -> list[str]:
        return sorted(s for s in self.members if s not in self.event_trades)

    @property
    def benchmarks(self) -> list[str]:
        return list(self.universe["benchmarks"])

    def cluster_of(self, ecosystem: str) -> str:
        for cluster, ecos in self.universe["clusters"].items():
            if ecosystem in ecos:
                return cluster
        return ecosystem


def load_config(config_dir: str | Path | None = None) -> Config:
    base = Path(config_dir or os.getenv("AP_CONFIG_DIR", ROOT / "config"))
    blobs, parsed = [], {}
    for name in ("risk_limits", "strategy", "universe", "sources"):
        raw = (base / f"{name}.yaml").read_bytes()
        blobs.append(raw)
        parsed[name] = yaml.safe_load(raw)
    digest = hashlib.sha256(b"\0".join(blobs)).hexdigest()
    if parsed["risk_limits"]["account"].get("paper_only") is not True:
        raise SystemExit("Refusing to start: account.paper_only must be true.")
    return Config(
        risk=parsed["risk_limits"],
        strategy=parsed["strategy"],
        universe=parsed["universe"],
        sources=parsed["sources"]["sources"],
        config_hash=digest,
    )
