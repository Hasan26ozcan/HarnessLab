# Running a local model on your GPU

HarnessLab talks to models through any OpenAI-compatible server, so a local model on your own NVIDIA GPU works the same way as a hosted API. This guide covers how to see what your GPU can run, how to serve a model, and how to point the harness at it.

## 1. See what your machine has

```bash
harnesslab doctor
```

With an NVIDIA GPU it prints the GPU name, VRAM, driver and CUDA version, then a rough sizing line such as:

```
[ok  ] gpu: #0 <name>, 12.0 GiB VRAM, driver <version>, CUDA <version>
[ok  ] gpu-sizing: rough max model size, weights only, 25% VRAM headroom: fp16 ~4B, 8-bit ~9B, 4-bit ~16B
```

The sizing line is arithmetic, not a benchmark: parameters times bytes per parameter, with a quarter of VRAM held back for the KV cache, activations and the CUDA context. Treat it as a first filter. Long contexts and several concurrent runs need more of that reserve, so the real ceiling is lower.

Rules of thumb behind it:

| Precision | Bytes per parameter | Notes |
|---|---|---|
| fp16 / bf16 | 2 | Best quality, largest |
| 8-bit | about 1 | Small quality loss |
| 4-bit | about 0.55 | Includes quantization scales; the usual choice on consumer GPUs |

## 2. Pick a model

Choose by these properties, in this order. Model names change quickly, so check the current options rather than trusting a list in a document.

1. **Tool calling.** The model and the server must support OpenAI-style function calling. A model that cannot call tools cannot drive the harness.
2. **Fits in VRAM** at a precision you accept, with room for the context you need (the harness keeps the full conversation, so contexts grow with every step).
3. **Coding ability** for its size, judged on recent public coding benchmarks and, better, on this project's own tasks.

Record the model, its precision, the server and its version in every result you report.

## 3. Serve it

Any of these exposes `POST /v1/chat/completions`:

- **vLLM**: best for throughput and concurrent runs, and the one Week 5 measures against. Start it with tool calling enabled for the model's chat template; its documentation lists the flags.
- **llama.cpp server** or **Ollama**: simpler to install and good for small models and single runs.

Check that the server answers before involving the harness:

```bash
curl http://localhost:8000/v1/models
```

## 4. Run the harness against it

```bash
harnesslab run --task bugfix-001 \
  --model openai --model-name <model-id-as-listed-by-the-server> \
  --base-url http://localhost:8000/v1 \
  --sandbox docker --trace runs/first-real-run.jsonl
```

`--sandbox docker` is required unless you pass `--unsafe-host`; a real model's commands must not run directly on your machine.

If the server needs a key, put it in an environment variable and name it with `--api-key-env`. Keys are never written to traces.

After the first single run works, run every task a few times; repeats matter because a sampled model does not give the same answer twice:

```bash
harnesslab bench --repeats 3 \
  --model openai --model-name <model-id> --base-url http://localhost:8000/v1 \
  --sandbox docker --out runs/first-bench.jsonl --trace-dir runs/traces
```

Add `--stream` to either command to measure time to first token. It makes the harness read the reply as a stream, so the trace records how long each call waited before the first token, and `harnesslab trace <file>` prints the mean TTFT and the decode rate in tokens per second. The server must support `stream_options.include_usage` (current vLLM and llama.cpp servers do); if it does not, the token counts read 0 and the decode rate is not shown. Streaming does not change what the model is asked, only how the reply is read.

The summary separates runs that ended in a model-server error from real failures. If it warns about model errors, fix the server before reading anything into the pass rate.

## 5. What to look at first

- The trace (`runs/first-real-run.jsonl`): did the model call tools at all, were the arguments valid JSON, how many tokens did each step use?
- `stop` in the output: `done`, `max_steps` or `error`. An `error` here is a model-server problem, not a failed task.
- The result line: `PASS` or `FAIL` from the hidden tests.

A first real run that fails is useful data, not a setup failure. Failures at this stage (malformed tool calls, getting stuck, ignoring the prompt) are exactly what Weeks 4-8 measure and diagnose.

## Notes

- A local server on `localhost` is reached directly; HTTP proxy settings are ignored for loopback addresses.
- Docker containers have no network by design, so the model server is reached by the harness on the host, never from inside the sandbox.
- On a machine where the same GPU serves the model and runs other work, expect slower and noisier runs; record that in the results.
