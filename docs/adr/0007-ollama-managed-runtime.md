# ADR-0007: Ollama as the default local runtime, managed in the background

Status: accepted

**Decision.** Use Ollama's API by default (OpenAI-compatible endpoints such as llama.cpp server and LM Studio are
also supported). If Ollama is installed but not running, the program starts `ollama serve` hidden on loopback and
stops it on exit. Models are downloaded only on a user click. The program does not install Ollama itself.
**Why.** Cross-platform GPU support (NVIDIA, AMD, Apple), quantized models, simple pulls, MIT licence. Bundling a
llama.cpp binary per GPU vendor is a possible future option.
**Measured.** A 35B MoE model (Q6_K, 51 GB) on a 16 GB GPU ran 74 % on CPU; long answers took 1–4 min. Model
recommendations are therefore by VRAM tier and must be confirmed with `voltwrench eval`.
