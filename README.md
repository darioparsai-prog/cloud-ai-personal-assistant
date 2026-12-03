<div align="center">

# Cloud AI Personal Assistant

**A Telegram bot that runs 24/7 on Google Cloud and organizes my daily life as a student:**
classes, tasks, reminders, weather, trips, fuel, parking, flights, parcels, tickets and invoices.

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Telegram](https://img.shields.io/badge/python--telegram--bot-job--queue-26A5E4?logo=telegram&logoColor=white)
![Gemini](https://img.shields.io/badge/AI-Google%20Gemini-8E75B2?logo=googlegemini&logoColor=white)
![Google Cloud](https://img.shields.io/badge/Hosted%20on-Google%20Cloud-4285F4?logo=googlecloud&logoColor=white)
![Status](https://img.shields.io/badge/status-in%20production-success)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

</div>

---

## Why I built it

Every morning, I was opening five different apps: my school planning, Todoist, the weather, Waze and a fuel price website. So I decided to build one assistant that does all of this for me, in the app I already use the most: Telegram.

This assistant is based on Python code. Everything is connected through Telegram. However, the bot doesn't run on my phone or my computer. Indeed, it is hosted on a Google Cloud virtual machine, so it works 24/7, even when my laptop is off. I have been using it every day for more than a month and a half.

It has two ways of working:

- **Proactive:** it sends me a briefing every morning, warns me before exams, reminds me of my tasks, and alerts me when a parcel moves or a flight price drops.
- **On demand:** I send a command (`/demain`, `/essence`, `/vol`…) or I simply write a sentence ("what do I have tomorrow?", "send an email to Paul"), and the Gemini AI understands what I want.

## Contents

- [Features](#features)
- [Commands](#commands)
- [How it works](#how-it-works)
- [Project structure](#project-structure)
- [Installation](#installation)
- [Deployment on Google Cloud](#deployment-on-google-cloud)
- [Security and reliability](#security-and-reliability)
- [Problems and solutions](#problems-and-solutions)
- [Roadmap](#roadmap)

---

## Features

| Area | What the bot does | Data source |
|---|---|---|
| **Morning briefing** | Every day at 7:30: weather, today's classes, tasks and reminders in one message | Open-Meteo, school planning, Todoist |
| **AI assistant** | I write a normal sentence and Gemini answers or prepares an action. Actions that change something (a reminder, for example) need my confirmation with a button | Google Gemini API |
| **Class planning** | Next class, today / tomorrow / this week, search by subject, exams and important events | School planning PDF (PyMuPDF) |
| **Exam alerts** | Automatic message at 8:00 when an exam is coming | School planning |
| **Tasks** | Tasks for today, tomorrow, this week, this month | Todoist API |
| **Reminders** | Natural language (`demain 9h`, `dans 2h`, `chaque lundi 9h`…), *Done* / *Snooze* buttons, restored after a restart | Local JSON storage |
| **Health reminder** | Daily question, repeated every hour until I confirm (stops at 22:00) | |
| **Weather** | Current weather, min / max and rain risk, for any city | Open-Meteo |
| **Trip** | Waze link ready to launch, with a default destination depending on the day | Waze deep links |
| **Fuel** | Cheapest SP95-E10 stations around me (2 to 50 km) or **on my route**, in France, Belgium and Luxembourg | Nakordoni, OSRM, Nominatim |
| **Parking** | Car parks around me or around a destination, with a Waze button | OpenStreetMap (Overpass) |
| **Flights** | Flight search from Paris with filters (direct, stops, max duration) and **price tracking** (checked every 24 hours) with an alert when the price drops | SerpApi (Google Flights) |
| **Gmail** | The AI reads my latest emails, searches by sender or subject, writes a new email or a reply (Google Contacts finds the address from a name). Nothing is sent before I confirm | Gmail API, Google People API |
| **WhatsApp** | The AI prepares a WhatsApp message to a contact and gives me a link that opens it ready to send | Google Contacts, wa.me links |
| **Parcels** | Add a tracking number and get a message each time the status changes | 17TRACK |
| **Tickets** | I send a PDF or a photo of a ticket, and the bot extracts the date, time, reference, company and route | PyMuPDF, Tesseract (OCR) |
| **Invoices** | On the last day of the month, the bot asks how many hours of private lessons I gave and creates the PDF invoice | ReportLab |

## Commands

The commands are in French, as the bot speaks French.

<details>
<summary><b>Planning and tasks</b></summary>

| Command | Description |
|---|---|
| `/briefing` | Get the morning briefing now |
| `/prochain` | My next class |
| `/aujourd_hui` · `/demain` | Today's / tomorrow's classes |
| `/semaine` · `/semaine_prochaine` | This week's / next week's classes |
| `/examens` | My next exams |
| `/importants` | Next important events (exams, meetings, bank holidays) |
| `/sql` · `/python` · `/data` | Search classes by subject |
| `/taches` | All my tasks |
| `/taches_aujourd_hui` · `/taches_demain` · `/taches_semaine` · `/taches_mois` | Tasks by period |

</details>

<details>
<summary><b>Reminders</b></summary>

| Command | Description |
|---|---|
| `/rappel` | Help and examples |
| `/rappel 18:30 appeler maman` | Reminder today |
| `/rappel demain 9h dentiste` | Reminder tomorrow |
| `/rappel dans 2h sortir le linge` | Reminder in 2 hours |
| `/rappel chaque lundi 9h poubelles` | Every Monday |
| `/rappel en semaine 7h30 réveil` | Monday to Friday |
| `/rappels` | List of my reminders (with a delete button) |
| `/annuler_rappel ID` | Cancel a reminder |

</details>

<details>
<summary><b>Getting around</b></summary>

| Command | Description |
|---|---|
| `/meteo [ville]` | Weather (default city of the day if empty) |
| `/trajet [destination]` | Waze route + *fuel on the route* and *parking at destination* buttons |
| `/essence` | Choose a radius (2, 5, 10 or 50 km), then send my location |
| `/parking [destination]` | Car parks around a place or around me |

</details>

<details>
<summary><b>Flights, parcels, tickets, invoices, AI</b></summary>

| Command | Description |
|---|---|
| `/vol Bangkok 28/12/2026 18/01/2027 escales=1` | Search flights from Paris |
| `/vol_suivre Tokyo 10/01/2027 duree=16h` | Track a flight price (checked every 24 hours) |
| `/vols_suivis` · `/annuler_vol ID` | See / stop my tracked flights |
| `/colis [ajouter] NUMERO [nom]` | Add a parcel |
| `/colis` · `/colis supprimer ID` | See / delete my parcels |
| *Send a PDF or a photo* | Save a ticket or a booking |
| `/billets` · `/annuler_billet ID` | See / delete my tickets |
| `/test_facture` | Test the monthly invoice question |
| `/test_sante` | Test the health reminder |
| *Any text message* | Ask the AI assistant |
| `/llm_reset` | Reset the AI conversation memory |
| `/llm_modeles` | List the available Gemini models |

</details>

## How it works

The project has two layers:

- **`handlers/`** is everything that talks to Telegram (commands, buttons, scheduled jobs). Each module has a `register(app)` function that adds its handlers and returns its entries for the Telegram menu.
- **`*_agent.py`** is the business logic, without any Telegram code (API calls, calculations, text formatting). These functions run in a separate thread, so the bot never freezes during a slow API call.

```mermaid
flowchart LR
    U([Me on Telegram]) <--> T[Telegram Bot API]
    T <--> B[bot.py]

    B --> G{security.py<br/>access control}
    G --> H[handlers/]
    J[JobQueue<br/>briefing, reminders,<br/>parcels, flights, invoice] --> H

    H --> L[llm_agent.py<br/>Google Gemini]
    L --> GM[Gmail · Contacts]
    H --> A[Business agents<br/>*_agent.py]
    L --> A

    A --> API1[Open-Meteo]
    A --> API2[Todoist]
    A --> API3[SerpApi<br/>Google Flights]
    A --> API4[17TRACK]
    A --> API5[Nakordoni · OSRM<br/>Nominatim · Overpass]
    A --> PDF[(Planning PDF)]
    A --> S[(storage.py<br/>JSON files)]
```

**Scheduled jobs (Paris time)**

| Time | Job |
|---|---|
| 7:30 | Morning briefing |
| 8:00 | Exam alerts |
| 11:00 | Health reminder (repeated every hour until 22:00) |
| 20:00 | Invoice question (only on the last day of the month) |
| Every 3 hours | Parcel check |
| Every 24 hours | Price check for tracked flights |

## Project structure

```
.
├── bot.py                 # Entry point: builds the app and plugs in the modules
├── config.py              # Central settings (times, intervals, .env values)
├── security.py            # Access control, secret masking, anti-spam
├── storage.py             # Atomic JSON storage with lock and .bak backup
├── horloge.py             # Paris time everywhere (even on a UTC server)
├── utils.py               # Safe message sending, calls in a thread
│
├── handlers/              # Telegram layer
│   ├── general.py         # /start, /bonjour, /test
│   ├── briefing.py        # Morning briefing + exam alerts
│   ├── simple.py          # "One function, one message" commands
│   ├── llm.py             # Free text -> Gemini AI assistant
│   ├── rappels.py         # Natural language reminders
│   ├── sante.py           # Daily health reminder
│   ├── travel.py          # Trip, fuel, parking, location
│   ├── vols.py            # Flight search and tracking
│   ├── colis.py           # Parcel tracking
│   ├── billets.py         # PDF / photo tickets
│   └── facture.py         # Monthly invoice
│
├── llm_agent.py           # Gemini calls and tools for the AI assistant
├── gmail_agent.py         # Read / send emails, find contacts
├── whatsapp_agent.py      # wa.me links
├── calendar_agent.py      # Queries on the planning
├── pdf_calendar.py        # Reads the planning PDF (positions in the grid)
├── examens_agent.py       # Exam detection
├── todoist_agent.py       # Todoist tasks
├── rappel_agent.py        # Reminder parsing and repetitions
├── weather.py             # Open-Meteo weather
├── travel_agent.py        # Waze links
├── route_agent.py         # OSRM route + geocoding
├── essence_agent.py       # Fuel prices
├── parking_agent.py       # OpenStreetMap car parks
├── flight_agent.py        # SerpApi flights + price analysis
├── colis_agent.py         # 17TRACK
├── billet_agent.py        # Ticket information extraction
├── facture_agent.py       # PDF invoice
│
├── requirements.txt
├── .env.example           # Settings template (copy it to .env)
└── deploy/
    └── assistant-bot.service   # Example systemd service
```

## Installation

**You need:** Python 3.10+, a Telegram bot created with [@BotFather](https://t.me/BotFather), and Tesseract if you want to read tickets from photos.

1. Clone the project:
   ```bash
   git clone https://github.com/darioparsai-prog/cloud-ai-personal-assistant.git
   cd cloud-ai-personal-assistant
   ```
2. Create a virtual environment:
   ```bash
   python -m venv .venv
   source .venv/bin/activate          # Windows: .venv\Scripts\activate
   ```
3. Install the dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Create your settings file and fill it in:
   ```bash
   cp .env.example .env
   ```
5. Put your planning PDF at the root (`planning2026.pdf`) and start the bot:
   ```bash
   python bot.py
   ```

### API keys

| Variable | Required | Where to get it |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Yes | [@BotFather](https://t.me/BotFather) |
| `OWNER_CHAT_ID` | Yes | Your Telegram ID (for example with [@userinfobot](https://t.me/userinfobot)) |
| `TODOIST_API_TOKEN` | Yes | Todoist > Settings > Integrations > Developer |
| `GEMINI_API_KEY` | For the AI assistant | [Google AI Studio](https://aistudio.google.com) |
| `GEMINI_MODEL` | No | Forces a specific Gemini model (otherwise automatic choice with fallback) |
| `SERPAPI_KEY` | For flights | [serpapi.com](https://serpapi.com) |
| `TRACK17_API_KEY` | For parcels | [17track.net](https://api.17track.net) |
| `NAKORDONI_API_KEY` | For fuel | [nakordoni.eu](https://nakordoni.eu) |

**Gmail:** create an OAuth client (Desktop app) in the Google Cloud console, enable the Gmail API and the People API, and put the downloaded `credentials.json` at the root. At the first email request, a Google login opens and `token.json` is created. Both files are secrets: they are in the `.gitignore`.

Weather, routes and car parks use open services (Open-Meteo, OSRM, OpenStreetMap), so no key is needed.

### Personal data

No personal data is written in the code. Everything goes through the `.env` file, which is never committed.

| Variable | Role |
|---|---|
| `SURNOM` | How the AI assistant calls you |
| `VILLE_SEMAINE` · `VILLE_WEEKEND` | Default weather city (Monday to Thursday / Friday to Sunday) |
| `DESTINATION_SEMAINE` · `DESTINATION_WEEKEND` | Default destination for `/trajet` |
| `NOM_TRAITEMENT` | Name shown in the health reminder |
| `FACTURE_NOM` · `FACTURE_ADRESSE` · `FACTURE_VILLE` · `FACTURE_SIRET` | Identity on the invoice |
| `FACTURE_TAUX_HORAIRE` | Hourly rate |
| `FACTURE_DERNIER_NUMERO` | Last invoice number issued before the bot started |

The planning PDF, the logs and the `*_state.json` files (locations, reminders, tickets…) also stay out of Git thanks to the `.gitignore`.

## Deployment on Google Cloud

The bot runs on a **Compute Engine** virtual machine (Linux). It works in *polling* mode: so there is no port to open and no domain name to buy.

```bash
# On the VM
sudo apt update && sudo apt install -y python3-venv git tesseract-ocr tesseract-ocr-fra
git clone https://github.com/darioparsai-prog/cloud-ai-personal-assistant.git ~/assistant
cd ~/assistant && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
nano .env                          # paste the settings

# Run it as a service (automatic restart after a crash or a reboot)
sudo cp deploy/assistant-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now assistant-bot

# Follow the logs
journalctl -u assistant-bot -f
```

## Security and reliability

- **Private bot:** a guard runs before every handler and silently ignores any user who is not in `ALLOWED_IDS`.
- **AI with confirmation:** the AI can read data directly, but any action that changes something (a reminder, an email…) needs my click on *Confirm*.
- **Personal data out of the code:** invoice identity, usual places and treatment are read from `.env`.
- **Hidden secrets:** any token or API key value is replaced by `***` in the logs and error messages.
- **Clean errors:** I receive a short message with a reference, and the full detail goes to `bot.log` (rotated at 1 MB).
- **Anti-spam:** a minimum delay between two calls on commands that use a paid API quota.
- **Safe storage:** atomic writes, one lock per file, a `.bak` copy and automatic recovery if a file is corrupted.
- **No lost reminder:** reminders are rescheduled at startup, missed ones are sent "late", and a failed send is retried up to 5 times.

## Problems and solutions

**The SerpApi quota.** One problem that I had was the number of requests used by the flight API. Indeed, at the beginning, I wanted to refresh the prices very often. However, the free plan gives only 250 searches per month. So I decided to check tracked flights only once a day: this is about 30 searches per month for each flight, and prices don't move much in 24 hours. Also, when filters are used, the bot tries fewer fallback searches.

**The server clock.** The Google Cloud VM runs in UTC. So at first, my 7:30 briefing would have arrived at the wrong time. To fix it, `horloge.py` forces Paris time in the whole process, and every module uses it instead of `datetime.now()`.

**The token in the logs.** The `httpx` library logs every URL, and the Telegram URL contains the bot token. In other words, my secret was written in clear in `bot.log`. So I lowered the level of these logs and added a filter that masks every secret value.

**The fuel API limit.** Nakordoni accepts only 2 requests per second. However, a 50 km search needs 9 requests. So I added a rate limiter shared between threads, and the distance filter is done locally.

**Slow map servers.** Overpass (OpenStreetMap) is sometimes very slow. So the bot asks several servers at the same time, stops waiting after 9 seconds, and keeps results in cache for 15 minutes.

## Roadmap

- [ ] Automatic tests (reminder parsing, invoice hours, flight options)
- [ ] Sync the planning directly from the online school timetable instead of a PDF
- [ ] Choose the fuel type in `/essence` (diesel, SP98…)
- [ ] Automatic deployment on the VM after each `git push` (GitHub Actions)
- [ ] Weekly budget and expense tracker

---

<div align="center">
MIT License · Personal project built for my everyday life
</div>
