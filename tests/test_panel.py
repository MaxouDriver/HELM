"""The panel translates the engine's reasons: none may be forgotten."""

import json
import random
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from engine import (
    BatteryInput,
    BoilerInput,
    Memory,
    Settings,
    Snapshot,
    TempoColor,
    TempoTariff,
    decide,
)

PANEL = Path(__file__).parent.parent / "custom_components" / "helm" / "frontend" / "helm-panel.js"


def _reasons() -> set[str]:
    """Every reason met while walking random days, one step every few minutes."""
    rng = random.Random(1)
    settings = Settings()
    out: set[str] = {"not configured"}
    for _ in range(150):
        now = datetime(2026, 12, 6, rng.randrange(24), tzinfo=ZoneInfo("Europe/Paris"))
        known = rng.randrange(4)
        colors = {(now + timedelta(days=i - 1)).date(): rng.choice(list(TempoColor)) for i in range(known)}
        mem = Memory()
        relay = False
        solar = rng.choice([-3000, -1500, 200, 900, 6000])
        soc = rng.choice([10, 50, 90])
        heating = rng.random() > 0.3
        for _ in range(60):
            now += timedelta(minutes=2)
            snap = Snapshot(
                now=now,
                battery=BatteryInput(soc=soc),
                grid_power=solar + rng.randrange(400) + (1200 if relay and rng.random() > 0.5 else 0),
                boiler=BoilerInput(relay_on=relay, heating=heating if relay else None),
                solar_radiation=rng.choice([400, 400, 400, 100]),
            )
            d = decide(snap, TempoTariff(colors), settings, mem)
            mem, relay = d.memory, bool(d.boiler.on)
            out |= {d.battery.reason, d.boiler.reason}
    return out


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_every_reason_is_translated(tmp_path) -> None:
    reasons = sorted(_reasons())
    module = tmp_path / "panel.mjs"
    module.write_text(PANEL.read_text())
    script = (
        f"import {{ reasonText }} from {json.dumps(module.as_uri())};"
        "let s='';for await (const c of process.stdin) s+=c;"
        "console.log(JSON.stringify(JSON.parse(s).filter((r)=>reasonText(r,'fr')===r)))"
    )
    run = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        input=json.dumps(reasons), capture_output=True, text=True, check=True,
    )
    assert json.loads(run.stdout) == []
    # The walk must reach (nearly) every rule, or the check above proves little.
    assert len({"".join(c for c in r if not c.isdigit()) for r in reasons}) >= 20
