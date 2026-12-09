<div align="center">

# 🎼 OrquestrIA

### An AI assistant that does not make things up: the AI proposes, Python decides, executes and proves.

[Português](README.md) · **English**

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-E92063?logo=pydantic&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![Flutter](https://img.shields.io/badge/app-Flutter%20(Android%20·%20Windows)-02569B?logo=flutter&logoColor=white)
![Supabase](https://img.shields.io/badge/database-Supabase-3FCF8E?logo=supabase&logoColor=white)
![Railway](https://img.shields.io/badge/server-Railway-0B0D0E?logo=railway&logoColor=white)
[![Tests](https://github.com/BrunoAtae/orquestrIA-v5/actions/workflows/testes.yml/badge.svg)](https://github.com/BrunoAtae/orquestrIA-v5/actions/workflows/testes.yml)
![Status](https://img.shields.io/badge/status-archived%20·%20Dec%202026-lightgrey)
![License](https://img.shields.io/badge/license-MIT-blue)

<img src="docs/img/app/01_inicio.png" alt="App home screen on Windows: today's tasks, calendar, goals and chat" width="900">

<sub>Screenshots generated with sample data (no real data). The app interface is in Brazilian Portuguese.</sub>

</div>

---

## ⏱ In 30 seconds

OrquestrIA handles the day-to-day of someone juggling many fronts: tasks, calendar, goals, bills, shopping,
reminders, music. You ask in plain language ("remind me to pay the power bill Friday at 9am") and it does it.

The difference is **under the hood**. Typical AI assistants sometimes say "done" when nothing happened, or do
things they should not. Here the AI **only translates** the request into an action from a closed list. A
deterministic, tested Python engine decides whether it is allowed, executes it and checks it. Nothing is
marked as done without **proof**.

For big jobs (a report, a spreadsheet analysis, a website) the **Maestro** steps in: it plans, splits the work
among executors and reviews before delivering, always with the user's OK.

---

## 🧪 Demo mode: run it with one command

No Supabase, Railway, Google or AI account needed. All you need is Docker (with Compose v2):

```bash
./demo.sh
```

(or `make demo`, or `docker compose up -d --build --wait` followed by `./demo.sh roteiro`.)

It starts three containers: Postgres 16 with pgvector (the same image as CI) with the same migrations as production,
PostgREST (the API Supabase runs underneath) and the **real** OrquestrIA server. Login, Google and AI are fake; the
engine, the P0/P1/P2 permissions, the evidence contract, quarantine and the database are the real ones. A guided
script talks to the server through the API and checks every guarantee, step by step. Then open the panel at
**http://localhost:8080/demo** (fictional people: `demo-alex` and `demo-renata`). The demo data and UI are in
Portuguese.

Everything about the demo (what is real and what is fake, the script, the API, troubleshooting):
**[`docs/DEMO.md`](docs/DEMO.md)** (in Portuguese).

---

## 📸 Screens

<table>
<tr>
<td width="50%"><img src="docs/img/app/02_agenda_semana.png" alt="Week calendar"><br><b>Week view</b>: Google Calendar, timed tasks and goal deadlines together.</td>
<td width="50%"><img src="docs/img/app/03_agenda_mes.png" alt="Month calendar"><br><b>Month view</b>: "New appointment" books it in Google, with an alarm.</td>
</tr>
<tr>
<td><img src="docs/img/app/04_tarefas.png" alt="Task board"><br><b>Tasks</b>: to do, waiting and done, by dragging the card.</td>
<td><img src="docs/img/app/05_meu_dia.png" alt="My day"><br><b>My day</b>: mood with averages, goals with progress and deadline.</td>
</tr>
<tr>
<td colspan="2" align="center"><img src="docs/img/app/06_conversa.png" alt="Chat with the assistant" width="70%"><br><b>Chat</b>: free text; the Secretary handles it or calls the Maestro.</td>
</tr>
</table>

---

## ✨ What it does

| Area | What you can do |
|---|---|
| **Chat** | Ask in free text; the Secretary understands and acts |
| **Tasks and calendar** | Task board; week and month calendar merged with Google Calendar; appointments with alarms |
| **My day** | Mood from 1 to 5 with 7- and 30-day averages; goals with progress and deadline |
| **Home and money** | Shopping list, bills, finances, birthdays, reminders, notes |
| **Approvals** | Sensitive actions wait for the user's "yes", showing the cost |
| **Activity center** | Everything that was done, in plain language, with details |
| **Maestro** | Big jobs as a team (planner, executors, reviewer), with downloadable files |
| **Connections** | Google (Calendar, Gmail) and Spotify, each person with their own account |
| **Music** | "Play X" finds a song, band, playlist or podcast, even when misspelled |
| **Alerts and PC** | Phone notifications; the PC app runs jobs that can only be done there |

---

## 🧠 What makes it different

| Idea | How it works |
|---|---|
| **The AI only translates** | The model returns an action from a **closed list of 78 types**. Anything else is rejected by Pydantic. |
| **Permissions in code** | Each action has a fixed level: **P0** (read only), **P1** (acts and reports), **P2** (asks for approval). The AI cannot change it. |
| **Contract with proof** | Every action goes through a validated contract and only closes with **verifiable evidence** (e.g. the id of the created event). |
| **No repeats, no losses** | Idempotency key on every request; if the server crashes midway, it resumes without duplicating. |
| **Content is data, not orders** | Text from e-mails, files or messages is quarantined as data; it never becomes an instruction to the AI. |
| **Cost under control** | A single gateway to the AI: picks the model, counts the cost, enforces quota and abuse limits. Rules first, a light model only when needed. |
| **Isolated data** | Each person has their own account, with data kept apart from everyone else's. |

---

## ❓ Questions a reviewer would ask

<details open>
<summary><b>Why doesn't the AI execute anything directly?</b></summary>

Because language models are confidently wrong sometimes. If the AI could call the calendar or email on its own, a
misreading (or a malicious instruction hidden in an email) would become a real action. Here the AI only returns a
JSON with one of the 78 actions in the closed list; Pydantic rejects unknown fields (`extra="forbid"`) and the
Python engine is what checks permissions, executes and records.
</details>

<details>
<summary><b>How does P2 approval work?</b></summary>

Sensitive actions (paying, sending, deleting) wait, showing what will happen and what it costs. An approval:
- **expires in 7 days**; once expired, nothing runs;
- is bound to the **content**: if the request changed after approval was asked, it is void;
- **never runs twice**: the decision is a row with a unique key in the database (`request_id, round, type`);
  a second click only reads the decision that already exists.
</details>

<details>
<summary><b>What is the "proof" of an action?</b></summary>

A request can only reach "done" with **verifiable evidence** attached: the id of the created calendar event, the
message id, the generated file. The contract (Pydantic, immutable) rejects the transition without evidence, so the
system never says "done" without having done it.
</details>

<details>
<summary><b>What if the server crashes in the middle of an action?</b></summary>

Every step with an external effect is written to an **effects journal**: "started" *before* and "confirmed"
*after*. On restart, a confirmed step never runs again. A step that is only "started" is **checked against the
outside world** before any retry (does the event already exist in the calendar?); if it cannot be checked, the
system stops and asks the user instead of risking a duplicate. Requests repeated by the network don't duplicate
either: each input carries an **idempotency key** stored with `insert ... on conflict do nothing`.
</details>

<details>
<summary><b>What if two requests hit at the same instant?</b></summary>

The database decides, not the application. Saving a request uses **optimistic locking**
(`update ... where version = <the one read>`): of several workers, only one moves forward. Request numbers come from
an atomic counter, and the queue uses `for update skip locked`. This is tested against a **real Postgres in CI**,
with 12 connections fired at the same instant
([`test_sql_concorrencia.py`](SECRETARIO_ENGINE/tests/test_sql_concorrencia.py)): exactly one wins. Without the
lock, the same race shows all 12 "winning".
</details>

<details>
<summary><b>How much does it cost to run, and how is that controlled?</b></summary>

Every AI call goes through **a single door** (the gateway), which picks the model, computes the cost in
micro-dollars from the official price table and records it per person (`registro_custo`). A model missing from the
price table is never called. Simple rules resolve what they can without AI; a light model is used only when needed.
The Maestro has a monthly quota per person and the Secretary a guard against abnormal use. The exact quota value has
not yet been computed by script (see "Known limitations" below).
</details>

---

## 🏗 Architecture

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontFamily':'Segoe UI, Helvetica, Arial','fontSize':'14px','lineColor':'#64748b'}}}%%
flowchart TD
    subgraph AP["📱 Devices (screen only)"]
        AND["Android app"]:::app
        WIN["Windows app<br/>also the 'local hands'"]:::app
    end
    subgraph RW["☁️ Python server (Railway)"]
        SEC["Secretary"]:::py
        MAE["Maestro team"]:::py
        MOT["Engine: permissions, approval,<br/>queue, execution, proof, recovery"]:::py
        GW["AI gateway: model, cost, quota"]:::py
    end
    DB["🗄 Supabase<br/>database, auth, memory (pgvector)"]:::db
    IA["🧠 Claude"]:::ia
    INT["🔌 Google · Spotify · push alerts"]:::int

    AND --> SEC
    WIN --> SEC
    SEC -- "hands off hard jobs" --> MAE
    SEC --> MOT
    MAE --> MOT
    SEC --> GW
    MAE --> GW --> IA
    MOT --> DB
    MOT --> INT
    MOT -. "work on the PC" .-> WIN

    classDef app fill:#fce7f3,stroke:#db2777,stroke-width:2px,color:#831843
    classDef py fill:#e0f2fe,stroke:#0284c7,stroke-width:1.5px,color:#0c4a6e
    classDef db fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d
    classDef ia fill:#ede9fe,stroke:#7c3aed,stroke-width:1.5px,color:#3b0764
    classDef int fill:#fef3c7,stroke:#d97706,stroke-width:1.5px,color:#78350f
```

**Stack:** Python 3.12, FastAPI, Pydantic v2 · Flutter (Android and Windows) · Supabase (Postgres, auth, storage,
pgvector) · Railway · Claude (through an in-house gateway) · Google Calendar, Gmail, Spotify, Firebase.

---

## 📊 By the numbers

<sub>Counted by script on 2026-12-06.</sub>

| | |
|---|---|
| Engine tests | **2,136** passing against a real Postgres (37 skipped: mostly Windows-only) |
| Database concurrency tests | **4** scenarios, 12 simultaneous connections each |
| App tests | **168** |
| Action types in the closed list | **78** |
| Python code (excluding tests) | ~**34k** lines |
| Test code | ~**21k** lines |
| App code (Dart) | ~**9k** lines |
| Database migrations | **16** |
| Commits | **264** on `main` of the development repository as of 2026-12-07 (187 excluding PR merge commits) |

---

## 🧭 How it was built

This is my first software project, and **I did not hand-write the code**. I acted as product owner and rules
architect: I defined the problem, the safety principles (the AI only proposes; Python decides, executes and proves),
the permission levels, the priorities and the scope cuts. I tested it in real daily use with my family and ran the
infrastructure (Supabase, Railway, Google, Spotify, Android and Windows apps).

**All code was written by [Claude Code](https://claude.com/claude-code)** (Anthropic), working under those rules.
The instructions the agent followed are in [`CLAUDE.md`](CLAUDE.md) (in Portuguese). Every change went through a
pull request reviewed and approved by me and through the automated test pipeline.

---

## 🏁 Status: archived (Dec 2026)

OrquestrIA was used day to day by my family during the alpha. In December 2026 I switched to an off-the-shelf
commercial assistant that fits my personal use better, and stopped development. The repository stays as a portfolio.

**What I learned:**
- **Specifying well beats typing code.** A written, verifiable rule ("nothing is done without proof") keeps an AI
  agent in line better than any eyeball review.
- **Automated checks pay off early.** On 2026-12-04 a library changed and the server started returning HTTP 500 in
  production; CI went in the next day, and that kind of breakage now shows up before reaching the server.
- **Tests must not touch the real world.** Running the tests on the PC with Google connected once created real
  reminders in the calendar; a global rule now forbids tests from touching real services.
- **Cutting scope is a decision too.** The Telegram channel and the engine running on the PC were dropped in favor
  of the app with a cloud server and one account per person.
- **The user is the best screen test.** A Windows build with the wrong UI was caught only by the person using it;
  the build script was fixed and the screen now shows the build version and commit.

---

## ⚠️ Known limitations

- **Production needs your own accounts.** Real use needs Supabase, Railway and your own keys (AI, Google,
  Spotify). For evaluation there is [demo mode](docs/DEMO.md) (`./demo.sh`), which runs everything locally with no
  account, but with fake login, Google and AI (the assistant understands by rules only and the Maestro is off).
- **No dedicated queue.** The queue is a Postgres table (`for update skip locked`) served by a single server. Fine
  for a family; for many users the next step would be a real queue (Redis or RabbitMQ) and multiple workers.
- **Small real-world usage.** Used daily by a handful of people; no load testing.
- **Migrations applied by hand.** The `SECRETARIO_ENGINE/nuvem/0xx.sql` files are numbered and safe to re-run, but
  are pasted into the Supabase SQL Editor, with no migration tool.
- **No static type checking in CI** (mypy).
- **Legacy code.** The Telegram channel and the "engine on the PC" mode are still in the code, switched off.
- **Open product items** (Maestro quota computed by script, log retention period, Spotify developer-mode user
  limit): see [`docs/TECNICO.md`](docs/TECNICO.md) (in Portuguese).

---

## 📚 Technical documentation

The engineering details are in **[`docs/TECNICO.md`](docs/TECNICO.md)** (in Portuguese): design principles, full
architecture, the processes (simple request, Maestro team, request lifecycle, permissions, autonomy ladder,
crash recovery), AI gateway, memory, the task contract, security, repository layout, how to run, tests,
history and what is left.

---

## 🔒 About the public version

This repository is a clean copy, published as a single commit and generated by
[`scripts/gerar_versao_publica.py`](scripts/gerar_versao_publica.py). The development history (the commits and pull
requests counted above) stays in a private repository, because it contains the real names.

Real names of people, companies and computer folders were replaced with fictional ones (e.g. *Alex*, *Renata*,
*Vitale* and *Brisa*; the company agents became *Company A* and *Company B*). Screenshots use sample data. User data
(in Supabase), `.env`, tokens and credentials stay out of it. [gitleaks](https://github.com/gitleaks/gitleaks) runs
clean on the files and the history; the few false positives (lists of migration file names) are explained in
[`.gitleaksignore`](.gitleaksignore).

---

<div align="center">

Idea, rules and direction by **Massayuki** · code by Claude Code · Portfolio — Applied AI / Data · 2026 · [MIT License](LICENSE)

</div>
