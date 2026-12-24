---
slug: bishon-v2-2-deployment-engineering
title: "Bishon V2.2: Deployment Engineering for a Lightweight Local Knowledge Base"
date: 2026-08-08
series: Artificial Intelligence
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/163594417
  date: 2026-08-08
translated: 2026-12-24
---

Project: [GitHub - dliting/Bishon](https://github.com/dliting/Bishon)

Bishon V2.0, released last month, replaced the multi-container microservice stack of traditional RAG solutions with a single-process architecture, proving out the lightweight route of "one command to run a complete knowledge base". But between "it runs" and "deployable, easy to operate" there has always been an engineering gap.

Bishon V2.2, released today, aims squarely at closing that gap: while keeping the single-process, low-dependency nature, it completes a full set of capabilities around the three scenarios of deployment, upgrades, and operations.

## 1. A Full-Scenario Deployment Pipeline, Ready Out of the Box

V2.0 supported bare-metal source runs only — developer-friendly, but some distance from standardized deployment. V2.2 builds three complete deployment systems: Docker online, Docker offline, and bare metal:

- A single `bash deploy.sh` walks the whole flow; an interactive wizard guides the choice of deployment mode, configuration persists automatically, and a non-interactive mode supports CI and batch deployment.
- The release package splits by component: the source package is only about 2 MB, with the Python environment, the models, and the image packaged separately. Later code updates transfer and upgrade the source package alone, with no need to re-upload tens of GB of full dependencies each time.
- The script system was rebuilt end to end and organized in layers — shared utilities, Docker-specific, bare-metal-specific — with a single entry-point script at the root, so the intent of every operation is obvious at a glance.

## 2. Networking and GPU: Solving the Typical Pain Points of Local Deployment

Two steps are the most failure-prone in local deployment — container network interconnectivity and making the GPU actually take effect. V2.2 solves both outright.

**Networking**, a new `--network host` mode lets the container share the host's network stack. When configuring a same-machine Ollama / vLLM deployment, `.env` can simply point at localhost — no more manually looking up the Docker bridge IP — and the network configuration persists, taking effect automatically after every restart.

**GPU**, the classic silent GPU failure inside Docker containers on WSL2 is fixed: missing driver files made CUDA initialization fail inside the container with no visible error, and every GPU capability quietly fell back to the CPU. The V2.2 launch scripts auto-mount the driver directories in a WSL environment, settling a problem that has long plagued the community with one line of configuration. The health-check endpoint also gains a GPU runtime probe that detects CUDA availability in real time, so provisioned hardware stops going to waste.

## 3. Incremental Upgrades: Data and Config Zero-Touch

V2.0 had no standardized upgrade path — updating code often meant reconfiguring. V2.2 adopts an overlay incremental upgrade:

- An upgrade overwrites code files only; knowledge-base data, configuration files, and runtime logs are preserved throughout and never touched by the upgrade scripts.
- Two modes are supported — a code-only upgrade and an upgrade with Python dependencies — with an automatic backup before the upgrade and a list of changes after it, so every operation is traceable.

## 4. Full-Chain Observability and Detail Polish

The V2.2 health-check endpoint is fully upgraded to cover every core component: LLM, embedding, reranking, OCR, the vector index, the database, and the GPU, with the live status of each capability queryable in real time.

Beyond that, the release carries a long tail of detail fixes: environment-variable load ordering corrected, probes now send auth headers to stay compatible with more cloud APIs, OCR auto-detects GPU availability and degrades, built release packages ship with SHA256 integrity checks, model downloads default to mirrors in China, and images can be pushed to multiple container registries with one command.

## 5. Upgrade Notes

Upgrading from V2.0 to V2.2 takes three steps: rebuild the Docker image once, install with the new release package, and switch to host networking if needed. Existing knowledge-base data and configuration files are preserved intact — no re-ingestion required.
