# Travel Planner RAG

A multi-agent travel planner built with **LangGraph**, **FastAPI** and the **Model Context Protocol (MCP)**. You describe a trip in plain language. A supervisor agent decides which specialists it needs (flights, hotels, weather, budget), they gather live data from external APIs, and an itinerary agent combines the results into a draft plan. The draft **waits for your approval**: you can accept it or ask for changes before the final plan is produced. You can then download the plan as a PDF.

The planner answers from live retrieved data (Tavily web search, AviationStack, OpenWeather) instead of only the model's built-in knowledge. That is the "RAG" in the name.

---

## Features

- **Supervisor agent**: reads the request, pulls out trip constraints (origin, destination, duration, budget, travel style, preferences) and sends the request only to the specialists it needs.
- **Input guardrail**: blocks requests that are not about travel, or that ask for harmful content, before any tools run.
- **Specialist agents**
  - ✈️ **Flight agent**: airport and airline data through the AviationStack MCP server
  - 🏨 **Hotel agent**: live accommodation search through the Tavily MCP server
  - 🌤️ **Weather agent**: current conditions and a short forecast through a custom OpenWeather MCP server
  - 💰 **Budget agent**: checks whether the trip fits the stated budget
  - 🗺️ **Itinerary agent**: combines everything into one day-by-day plan
- **Human-in-the-loop review**: the graph pauses with LangGraph's `interrupt()` so you can approve the draft or reject it with feedback.
- **Persistent conversations**: graph state is saved to PostgreSQL with `langgraph-checkpoint-postgres`, so a paused run can resume by its `thread_id`.
- **Web UI**: a FastAPI + Jinja2 frontend that shows the execution plan, the draft review step, and a PDF export (html2pdf.js).
- **Docker support**: a ready-to-use `Dockerfile`.

---

## Architecture

```mermaid
flowchart TD
    A([User request]) --> S[Supervisor + guardrail]
    S -- blocked --> G[Guardrail response] --> Z([End])
    S -- allowed --> F[Flight agent]
    S --> H[Hotel agent]
    S --> W[Weather agent]
    S --> B[Budget agent]
    F --> I[Itinerary agent]
    H --> I
    W --> I
    B --> I
    I --> R{{Human approval<br/>interrupt}}
    R -- approve / feedback --> X[Final agent]
    X --> Z

    F -. MCP stdio .-> AV[(AviationStack MCP)]
    H -. MCP HTTP .-> TV[(Tavily MCP)]
    W -. MCP stdio .-> OW[(Custom OpenWeather MCP)]
```

The specialists run **one after another in a fixed order** (flight → hotel → weather → budget → itinerary). Any agent the supervisor did not select is skipped. Every run ends in the itinerary agent and then the human-approval step.

---

## Project structure

```
TravelPlannerRAG/
├── app.py                        # FastAPI app: UI route, REST API, health check
├── backend.py                    # LangGraph state, agents, routing, Postgres checkpointer
├── mcp_client.py                 # MultiServerMCPClient setup + async tool helpers
├── custom_weather_mcp_server.py  # FastMCP server wrapping the OpenWeather API
├── tools/
│   ├── flight_tool.py            # Direct AviationStack helper (city/country → IATA parsing)
│   └── tavily_tool.py            # Direct Tavily search helper
├── templates/index.html          # Frontend page
├── static/                       # script.js, style.css
├── test.py                       # Command-line runner for a single query
├── requirements.txt
├── Dockerfile
└── LICENSE
```

---

## Prerequisites

- Python **3.11+**
- [**uv**](https://docs.astral.sh/uv/): the AviationStack MCP server starts with `uvx aviationstack-mcp`
- A **PostgreSQL** database (local or hosted, for example on Render)
- API keys for:
  - [OpenAI](https://platform.openai.com/): the agents use `gpt-4o-mini`
  - [Tavily](https://tavily.com/)
  - [AviationStack](https://aviationstack.com/)
  - [OpenWeather](https://openweathermap.org/api)

---

## Getting started

### 1. Clone and install

```bash
git clone https://github.com/jishnuvs78/TravelPlannerRAG.git
cd TravelPlannerRAG

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

Make sure `uvx --version` works in the same terminal.

### 2. Configure environment variables

Create a `.env` file in the project root:

```env
OPENAI_API_KEY=your_openai_key
TAVILY_API_KEY=your_tavily_key
AVIATION_STACK_API_KEY=your_aviationstack_key
OPENWEATHER_API_KEY=your_openweather_key

# PostgreSQL connection string. sslmode=require is added automatically if missing
DATABASE_URL=postgresql://user:password@host:5432/dbname

# Optional: default departure airport for the direct flight helper
DEFAULT_ORIGIN_IATA=BER
```

> `AVIATIONSTACK_API_KEY` (without the underscore) also works. `.env` is already in `.gitignore`.

The checkpoint tables are created automatically on first start (`PostgresSaver.setup()`).

### 3. Run the app

```bash
python app.py
# or
uvicorn app:app --reload
```

Open **http://127.0.0.1:8000**.

### Run with Docker

```bash
docker build -t tripmate-ai .
docker run --env-file .env -p 8000:8000 tripmate-ai
```

> The `python:3.11-slim` image does not include `uv`. To use the flight agent inside the container, add `RUN pip install uv` to the Dockerfile.

### Quick test from the terminal

```bash
python test.py
```

This starts one planning run for a query you type and prints the draft answer.

---

## API

| Method | Endpoint              | Description                                  |
|--------|-----------------------|----------------------------------------------|
| GET    | `/`                   | Web UI                                       |
| POST   | `/api/travel`         | Start a planning run (pauses for approval)   |
| POST   | `/api/travel/approve` | Approve the draft or send revision feedback  |
| GET    | `/health`             | Health check                                 |

**Start a plan**

```bash
curl -X POST http://127.0.0.1:8000/api/travel \
  -H "Content-Type: application/json" \
  -d '{"message": "Plan a 5-day trip from Berlin to Tokyo under 2000 EUR, I love food and temples"}'
```

The response includes a `thread_id`, the draft `itinerary`, `requires_approval: true`, and the output of each agent (`flight_results`, `hotel_results`, `weather_results`, `budget_results`), plus `selected_agents` and `trip_constraints`.

**Approve or revise**

```bash
curl -X POST http://127.0.0.1:8000/api/travel/approve \
  -H "Content-Type: application/json" \
  -d '{"thread_id": "user_abc123", "approved": false, "feedback": "Add a day trip to Nikko"}'
```

If you reject the draft (`approved: false`), you must include `feedback`.

---

## Checking the MCP servers

`mcp_client.py` has a `get_all_tools()` helper that connects to each MCP server on its own and lists its tools. Use it to find out which key or server is broken:

```bash
python -c "import asyncio, mcp_client; asyncio.run(mcp_client.get_all_tools())"
```

---

## Tech stack

LangGraph · LangChain · OpenAI `gpt-4o-mini` · Model Context Protocol (`mcp`, `langchain-mcp-adapters`) · Tavily · AviationStack · OpenWeather · FastAPI · Uvicorn · Jinja2 · PostgreSQL (psycopg) · html2pdf.js · Docker

---

## License

Released under the [MIT License](LICENSE). © 2026 Jishnu Sarmah