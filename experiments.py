"""Train a GraphSAGE node classifier and an XGBoost comparator on synthetic graphs."""
import json
import sys
from time import perf_counter_ns
import os
from pathlib import Path
from random import Random

import networkx as nx
import numpy as np
import torch
from torch_geometric.data import Batch, Data
from torch_geometric.nn import SAGEConv
from xgboost import XGBClassifier

from engine import alerts, features, FEATURES, rank
from signals import GRAPH, scenario
from evaluate import HOLDOUT


def sample(seed, graph, target):
    w = scenario(seed, target, graph, seed%3)
    return encode(graph, target, features(w, alerts(w)))


def encode(graph, target, data):
    nodes = list(graph)
    edges = [(nodes.index(a), nodes.index(b)) for a,b in nx.DiGraph(graph).edges()]
    x = [data[n][0] if n in data else [0]*len(FEATURES) for n in nodes]
    return Data(x=torch.tensor(x,dtype=torch.float32),
                y=torch.tensor([float(n==target) for n in nodes]),
                mask=torch.tensor([n in data for n in nodes]),
                edge_index=torch.tensor(edges,dtype=torch.long).T.contiguous())


class Net(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.first = SAGEConv(len(FEATURES),24)
        self.last = SAGEConv(24,1)

    def forward(self,data):
        hidden = self.first(data.x,data.edge_index).relu()
        return self.last(hidden,data.edge_index).flatten()


@torch.inference_mode()
def compare(model, tree, mean, std):
    names = list(HOLDOUT)
    times = {name: [] for name in ("boosted", "GraphSAGE", "XGBoost")}
    scores = {name: dict(top1=0, top3=0) for name in times}
    model.eval()
    for i in range(160):
        target = names[(i*3+i//8)%8]
        window = scenario(10001+i, target, HOLDOUT, i%3)
        data = features(window, alerts(window))
        for name in times:
            start = perf_counter_ns()
            if name == "boosted":
                order = [node for node, _ in rank(data)]
            else:
                graph = encode(HOLDOUT, None, data)
                graph.x = (graph.x - mean)/std
                values = (model(graph).numpy() if name == "GraphSAGE"
                          else tree.predict_proba(graph.x.numpy())[:, 1])
                by_node = dict(zip(names, values))
                order = sorted(data, key=lambda n: (-by_node[n], data[n][0][4]-data[n][0][3], n))
            times[name].append((perf_counter_ns()-start)/1e6)
            for k in (1, 3):
                scores[name][f"top{k}"] += int(target in order[:k])
    for name in times:
        scores[name]["p95_ms"] = round(float(np.percentile(times[name], 95)), 4)
    return scores


def main():
    torch.manual_seed(7)
    torch.set_num_threads(2)
    rng = Random(104)
    train = Batch.from_data_list([sample(i,GRAPH,rng.choice(list(GRAPH))) for i in range(450)])
    mean, std = train.x.mean(0), train.x.std(0).clamp_min(.01)
    train.x = (train.x-mean)/std
    model = Net()
    optimizer = torch.optim.Adam(model.parameters(),lr=.015)
    for epoch in range(70):
        optimizer.zero_grad()
        logits = model(train)[train.mask]
        loss = torch.nn.functional.binary_cross_entropy_with_logits(logits,train.y[train.mask])
        loss.backward()
        optimizer.step()
    tree = XGBClassifier(n_estimators=55,max_depth=2,n_jobs=2,random_state=7)
    tree.fit(train.x[train.mask].numpy(),train.y[train.mask].numpy())
    results = compare(model, tree, mean, std)
    print(results,flush=True)
    Path("docs/models.json").write_text(json.dumps(results,indent=2))
    if "--no-track" in sys.argv:
        return
    import mlflow
    os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE","true")
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI",Path("mlruns").resolve().as_uri()))
    mlflow.set_experiment("RootSense")
    with mlflow.start_run(run_name="service-localization") as run:
        mlflow.log_params({"seed":7,"windows":450,"held_out":160,"epochs":70})
        mlflow.log_metrics({f"{key}_{m}":(n if m=="p95_ms" else n/160) for key,d in results.items() for m,n in d.items()})
        mlflow.log_artifact("docs/models.json")
        print(run.info.run_id)


if __name__ == "__main__":
    main()
