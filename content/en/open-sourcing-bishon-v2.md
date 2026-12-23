---
slug: open-sourcing-bishon-v2
title: "Open-Sourcing a Lightweight Local Knowledge Base: Bishon V2"
date: 2026-07-27
series: Artificial Intelligence
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/163248327
  date: 2026-07-27
translated: 2026-12-23
---

Project: [GitHub - dliting/Bishon](https://github.com/dliting/Bishon)

I recently open-sourced Bishon V2, a knowledge-base Q&A system I built earlier for internal use — completed with an architecture upgrade and rounded-out capabilities before release. It is fully compatible with the QAnything-style API, built on a deliberately lightweight tech stack: no complex microservices or cloud dependencies required, you can stand up a complete local RAG knowledge base on your own machine, with data privacy and deployability both in hand.

## Why it exists

In practice, the knowledge-base needs of individuals and small teams have long sat in an awkward middle zone. Mainstream open-source RAG solutions overwhelmingly adopt heavy microservice architectures — vector database, relational database, full-text search engine, inference services, the works — with high deployment and operations barriers — an ordinary laptop can barely run them smoothly. They are also strongly opinionated: adding a document format or swapping a component engine means cross-service surgery, at high customization cost. Meanwhile, plenty of internal documents and research materials carry explicit locality requirements that rule out cloud SaaS products outright.

That is the gap Bishon targets. It does not chase distributed scaling to millions of documents, and it has no multi-tenant machinery; it focuses on doing the local knowledge-base job for individuals and small teams. The core goals: low operations cost, high modularity, fully controllable data, and low migration cost — so users spend their energy on the content, not on standing up and babysitting a complex tech stack.

## Core technical features

### 1. All-format document parsing with built-in OCR

Supports PDF, Word (docx), PPT, TXT, CSV, Excel, EML, Markdown, common image formats, plus direct fetching of any web URL into the library. PaddleOCR 3.x is built in, performing text recognition of images and scans inside the service process — no separate OCR microservice to deploy, no cross-process call overhead. All loaders are pluggable: a new format only needs its parsing logic added.

### 2. Two-stage retrieval: vector search + reranking

Vector retrieval runs on FAISS, and a Qwen3-Reranker reranking model is built in, loaded locally through transformers — no extra inference service such as Triton to deploy. The two-stage combination keeps retrieval precision while drastically cutting deployment dependencies. Reranking can be toggled with an environment variable, and all three core components — FAISS, OCR, reranking — can be independently configured for GPU acceleration to fit the hardware at hand.

### 3. QAnything-aligned API for low-cost migration

The core interfaces keep QAnything's naming conventions and request structure, covering the full set of core capabilities: knowledge-base creation, file upload, document Q&A, file management, status queries. Existing systems built on top of QAnything — client scripts, automation tools, business systems — migrate by changing the endpoint address alone, at minimal switching cost. On top of this, SSE streaming Q&A and web-link ingestion are added as extensions.

### 4. A fully decoupled model layer speaking the standard OpenAI protocol

Both the LLM and Embedding layers are implemented against the standard OpenAI-compatible protocol, with no vendor or model lock-in. It works with locally running Ollama or vLLM, or with any cloud API — switching is just a matter of editing the address and model names in the environment variables. Knowledge-base data and model services are completely decoupled: model upgrades or solution swaps never touch the ingested documents or indexes.

### 5. Full source tracing and a web management console

A built-in web console supports multiple isolated knowledge bases, batch upload and management, and live view of processing status. Every Q&A result carries links to the source document and fragment position; a click opens the original file in the browser, making it easy to check answers against the original context — results are traceable and verifiable.

### 6. SSE streaming interaction

The Q&A endpoint supports SSE streaming output, tokens arriving as they are generated — noticeably cutting the perceived wait on long answers, with an interaction feel close to mainstream chat products.

## Architecture and the thinking behind the choices

The whole system is a cohesive, modular, single-service architecture: core capabilities converge in one FastAPI service, extensibility is preserved through clean layering and interface abstraction, and the only external dependency is a standalone model service.

Overall architecture:

```text
Knowledge-base service (FastAPI, port 8777)
├── FAISS          — vector retrieval engine, file-persisted
├── SQLite + FTS5  — metadata storage + full-text search
├── PaddleOCR 3.x  — built-in image/scanned-text recognition
└── Qwen3-Reranker — built-in reranking
        │
        │ standard HTTP protocol (configurable)
        ▼
External model services (deployed separately, reusable)
├── LLM service (Ollama / vLLM / OpenAI-compatible)
└── Embedding service (Ollama / OpenAI-compatible)
```

The key choices, and why:

- **FAISS + SQLite for storage**: for single-machine workloads of ten thousand to a hundred thousand documents, FAISS retrieval performance is more than sufficient, and it has only file dependencies and zero operations cost; SQLite in WAL mode handles a decent level of concurrent reads, its built-in FTS5 extension provides full-text search, and single-file storage makes backup and migration trivially easy. This combination covers the performance needs of the vast majority of individuals and small teams at minimal operations cost.
- **In-process integration of capability components + interface abstraction**: OCR and reranking are integrated directly into the service process, eliminating cross-service network overhead and simplifying deployment considerably; at the same time every component sits behind a standard interface abstraction, so swapping in a cloud API or another open-source engine is just implementing that interface, with no change to upper-layer business logic.
- **Model layer externalized and standardized**: keeping LLM and Embedding as external dependencies both controls the project's footprint and gives users maximal freedom of model choice — fully local private deployment or a hybrid with cloud APIs can be adapted equally well.

## Target scenarios and reference configurations

**Who it is for**

- **Individual researchers / developers**: manage technical docs, research papers, and notes locally; all data stays on your machine; search and Q&A in one interface.
- **Small teams of 3–10**: shared project documents, meeting notes, internal wikis — everyone can deploy independently against a shared model endpoint, or run a single instance behind a reverse proxy for the whole team.
- **Mid-size teams of 10–50**: deploy as a department-level knowledge base on a single workstation; if concurrency needs grow, targeted upgrades are possible via the reserved extension points.

The project deliberately does not target multi-tenant SaaS, ultra-high-concurrency production traffic, or million-scale document libraries — those enterprise scenarios are better served by heavyweight solutions like QAnything, RAGFlow, or Dify. Bishon's position is lightweight, easy to customize, and low-ops, with better cost-effectiveness in the scenarios it fits.

**Reference configuration**

Reference figures for a single workstation with reranking off and OCR in CPU mode:

| Scale | Documents | Text chunks | RAM | Disk | Notes |
|---|---|---|---|---|---|
| Personal | 100–1,000 | < 50 K | 8 GB | 20 GB | Default config; runs smoothly on an ordinary laptop |
| Small team | 1,000–10,000 | 50 K–500 K | 16 GB | 100 GB | Reranking can be enabled; CPU FAISS has ample performance |
| Mid-size team | 10,000–50,000 | 500 K–2 M | 32 GB | 500 GB | Recommended: FAISS-GPU and GPU-accelerated reranking |

## Quick start

**Requirements**

- Python 3.11+
- An OpenAI-compatible LLM service (Ollama / vLLM / OpenAI, etc.)
- An OpenAI-compatible Embedding service
- (Optional) NVIDIA GPU + CUDA for component acceleration

**Steps**

```bash
# 1. create the Python environment
conda create -n bishon python=3.11 -y
conda activate bishon

# 2. install dependencies
pip install -r requirements.txt

# 3. copy and edit the configuration
cp .env.example .env
# configure LLM and Embedding endpoints, model names, keys, etc. in .env

# 4. build the frontend (if the repo has no dist directory)
cd front_end && npm ci && npm run build && cd ..

# 5. start the service
./start.sh   # Linux / WSL
start.bat    # Windows
```

After startup, visit `http://localhost:8777/bishon/` for the web UI, and `http://localhost:8777/api/docs` for the full API documentation.

## Modular extension points

The codebase is layered and modular, with clear extension points for targeted customization:

- **Storage**: implement the standard interfaces to swap the vector store (Milvus / Qdrant / pgvector) or the metadata database (PostgreSQL / MySQL) with no upper-layer changes;
- **Capabilities**: adding document loaders, adding LLM providers, replacing the OCR / reranking engines — each has a defined integration point and interface spec;
- **Deployment**: add a reverse proxy, or shard indexes per user behind a load balancer for horizontal scale;
- **Features**: API-key auth, OIDC, and similar can be wired in quickly at the FastAPI layer.

## Roadmap

- **v2.1**: optional Docker / docker-compose deployment; launch an MkDocs official documentation site.
- **v2.2**: multimodal ingestion such as audio/video transcription; official pluggable storage backends.

## Closing

Bishon was born from real usage needs and has always iterated around the goals of "easy to use, easy to maintain, easy to modify". If you need a lightweight, data-controllable local knowledge base compatible with mainstream interfaces — or want a clean code foundation to build on — give Bishon a try. Stars are welcome, and so are Issues and PRs with questions and ideas.
