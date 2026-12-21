# Research and integration guide

| Primary resource | How to use it |
| --- | --- |
| [Microsoft Research — Exploring LLM-based Agents for Root Cause Analysis](https://www.microsoft.com/en-us/research/publication/exploring-llm-based-agents-for-root-cause-analysis/) | Compare a log-only analyst with a tool-assisted reviewer. Score attribution and evidence quality separately. |
| [Microsoft AIOpsLab](https://github.com/microsoft/AIOpsLab) | Choose a localization task in an isolated test environment. Keep injected labels away from inference. Export observations and score predictions after the run. |
| [RCAEval](https://github.com/phamquiluan/RCAEval) | Select an independent benchmark subset. Document service and metric mapping before comparing methods. |
| [OpenTelemetry Demo](https://opentelemetry.io/docs/demo/) | Capture distributed application traces. Export complete OTLP JSON server-span batches for the included adapter. |
| [OTLP specification](https://opentelemetry.io/docs/specs/otlp/) | Check serialization and field mappings before adapting an exporter. |
| [Ollama structured generation](https://docs.ollama.com/api/generate) | Test a locally installed model with the two restricted reviewer roles. Save model tag, token counts and review outcomes. |
| [ResiliX](https://github.com/achyuthsai321-svg/-resilix) | Compare against a related existing project. See adapters.resilix for snapshot conversion. |

## Independent validation workflow

1. Choose one external dataset or lab. Record its revision, workload, fault timing, label provenance and license. Store raw telemetry outside the repository.
2. Convert each incident to the schema in examples/incident.json. Use milliseconds and percentages. If metrics cannot be mapped to the contract, document the exclusions. The supplied OTLP reader only supports the subset described in the README.
3. Create a manifest like examples/manifest.json with paths relative to the manifest, one target service per case and null for controls. Use independent time windows without duplicate incidents.
4. Run `python score_external.py path/to/manifest.json`. Save raw output separately. Inspect missed detections, top-3 errors and control alerts. Compare with the original synthetic benchmark without pooling their denominators.
5. For multi-fault incidents define multi-label metrics before testing. Do not collapse them into the single-target benchmark without disclosure.

RCAEval first-repetition RE1-OB results are included. AIOpsLab execution remains open. The external scorer consumes normalized inputs. It does not provision Kubernetes, install external datasets or automatically translate an arbitrary dataset.


## Release inputs

- [RCAEval Parquet dataset](https://huggingface.co/datasets/phamquiluan/RCAEval) supplies the independently collected service metrics. See the dataset card for provenance and terms.
- [Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct) supplies the optional local model. Weights are excluded.
- [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) orchestrates restricted model decisions.
- [PyTorch Geometric](https://pytorch-geometric.readthedocs.io/) provides GraphSAGE convolution.
