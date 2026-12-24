"""Train a GraphSAGE node classifier and an XGBoost comparator on synthetic graphs."""
import json
import os
from pathlib import Path
from random import Random

import networkx as nx
import numpy as np
import torch
from torch_geometric.data import Batch, Data
from torch_geometric.nn import SAGEConv
from xgboost import XGBClassifier

from engine import alerts, features, FEATURES
from signals import GRAPH, scenario
from evaluate import HOLDOUT


def sample(seed, graph, target):
    w = scenario(seed, target, graph, seed%3)
    data = features(w, alerts(w))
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


def score(batch, predictions):
    out = np.asarray(predictions).copy()
    out[~batch.mask.numpy()] = -np.inf
    out = out.reshape(-1,len(HOLDOUT))
    targets = batch.y.view(-1,len(HOLDOUT)).argmax(1).numpy()
    result = {}
    for k in (1,3):
        result[f"top{k}"] = sum(int(t in np.argsort(-line)[:k] and np.isfinite(line[t]))
                               for t,line in zip(targets,out))
    return result


def main():
    torch.manual_seed(7)
    torch.set_num_threads(2)
    rng = Random(104)
    train = Batch.from_data_list([sample(i,GRAPH,rng.choice(list(GRAPH))) for i in range(450)])
    test = Batch.from_data_list([sample(10001+i,HOLDOUT,list(HOLDOUT)[(i*3+i//8)%8])
                                 for i in range(160)])
    mean, std = train.x.mean(0), train.x.std(0).clamp_min(.01)
    for batch in (train,test):
        batch.x = (batch.x-mean)/std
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
    results = {"GraphSAGE":score(test,model(test).detach().numpy()),
               "XGBoost":score(test,tree.predict_proba(test.x.numpy())[:,1])}
    print(results,flush=True)
    Path("docs/models.json").write_text(json.dumps(results,indent=2))
    import mlflow
    os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE","true")
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI",Path("mlruns").resolve().as_uri()))
    mlflow.set_experiment("RootSense")
    with mlflow.start_run(run_name="service-localization") as run:
        mlflow.log_params({"seed":7,"windows":450,"held_out":160,"epochs":70})
        mlflow.log_metrics({f"{key}_{m}":n/160 for key,d in results.items() for m,n in d.items()})
        mlflow.log_artifact("docs/models.json")
        print(run.info.run_id)


if __name__ == "__main__":
    main()
