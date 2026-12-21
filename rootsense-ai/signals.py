"""Input contract and deterministic, noisy training fixtures."""
import json
from pathlib import Path
from random import Random
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

BASE = Path(__file__).resolve().parent
GRAPH = json.loads((BASE / "topology.json").read_text())
Name = Annotated[str, Field(pattern=r'^[a-zA-Z0-9_.-]{1,48}$')]
Percent = Annotated[float, Field(ge=0, le=100)]


class Sample(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    ms: float = Field(ge=0, le=600000)
    errors: Percent
    pressure: Percent | None = None
    log: str = Field(default="", max_length=300)
    change_age_s: int | None = Field(default=None, ge=0)
    failed_calls: list[Name] = Field(default_factory=list, max_length=32)


class Window(BaseModel):
    model_config = ConfigDict(extra="forbid")
    graph: dict[Name, list[Name]] = Field(min_length=1, max_length=32)
    frames: list[dict[Name, Sample]] = Field(min_length=2, max_length=120)
    interval_s: int = Field(default=10, ge=1, le=3600)

    @model_validator(mode="after")
    def align(self):
        for key, deps in self.graph.items():
            if len(set(deps)) != len(deps) or set(deps) - self.graph.keys() or key in deps:
                raise ValueError("Invalid dependency list")
        for frame in self.frames:
            if frame.keys() != self.graph.keys():
                raise ValueError("Every frame must cover all services")
            if any(set(row.failed_calls) - set(self.graph[k]) for k, row in frame.items()):
                raise ValueError("Unknown trace edge")
        return self


def upstream(graph, target):
    distance = {target: 0}
    for depth in range(1, len(graph)):
        new = {s: depth for s, deps in graph.items()
               if s not in distance and distance.keys() & set(deps)}
        if not new:
            break
        distance.update(new)
    return distance


MESSAGES = ["pool acquire timeout", "worker exited unexpectedly", "disk queue saturated"]


def scenario(seed, target=None, graph=GRAPH, kind=0, demo=False):
    rng = Random(seed)
    impact = upstream(graph, target) if target else {}
    decoy = rng.choice(list(graph))
    noisy = rng.choice(list(graph)) if rng.random() < .34 else None
    change = demo or rng.random() < .5
    missing = rng.random() < .26 and not demo
    weak = rng.random() < .16 and not demo
    sparse = not demo and seed % 3 == 0
    frames = []
    for i in range(12):
        frame = {}
        for service, deps in graph.items():
            root = service == target
            active = service in impact and i >= 6 + (0 if sparse else min(2, impact[service]))
            burst = service == noisy and 9 <= i <= (10 if seed % 5 == 0 else 9) and not demo
            ms, err, load = rng.randint(24, 91), rng.random() * .7, rng.randint(18, 58)
            log, calls = "", []
            if active or burst:
                ms, err = rng.randint(160, 890), rng.uniform(2, 26)
                load = rng.randint(45, 99)
                if active and seed % 4 == 0 and not demo:
                    ms, err = rng.randint(0, 12), 100
                if root:
                    if weak:
                        ms, err = rng.randint(80, 215), rng.random() * 3
                    if not missing:
                        load = rng.randint(79, 100)
                        log = MESSAGES[kind]
                elif active:
                    log = "upstream timeout" if rng.random() < .7 else ""
                    calls = [d for d in deps if d in impact and rng.random() < .68]
            if sparse:
                calls, log, load = [], "", None
            recent = (root and change) or (service == decoy and not demo)
            frame[service] = Sample(ms=ms, errors=round(err, 2), pressure=load,
                                    log=log, failed_calls=calls,
                                    change_age_s=240+i*10 if recent else None)
        frames.append(frame)
    return Window(graph=graph, frames=frames)
