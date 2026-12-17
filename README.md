# Abdul Nihad’s engineering portfolio

An Astro portfolio and a Python recruiter assistant grounded in one public source catalog. The assistant uses LangGraph, two read-only MCP tools, hybrid retrieval and Google Gemma 4 on Cloudflare Workers AI. Each turn produces structured operational events and optional Langfuse traces.

[Portfolio address](https://nihadk117.github.io/portfolio/) · [Setup, learning walkthrough and operations](docs/OPERATE.md)

The production static site is generated with `npm run build`. The original HTML is retained as a legacy snapshot. The deployment workflow serves the generated `dist` directory.

## How it runs

Recruiter questions flow from Astro on GitHub Pages to FastAPI on Render. LangGraph coordinates Gemma on Cloudflare Workers AI and read-only MCP tools that search PostgreSQL with pgvector on Supabase. Langfuse records retrieval, model usage, latency, and estimated inference cost.

GitHub Actions builds and tests the site, deploys the backend, checks the running revision and a cited answer, and publishes Pages. The separate evidence sync imports public GitHub documentation into Supabase. Render Free can sleep while idle. Provider allowances and deployment settings are described in the [operating guide](docs/OPERATE.md).

## Local verification

Use Node 24 and Python 3.12. After setup in the operating guide, run the production build with npm run build, the browser suite with npm run test:browser, and the backend tests with python -m pytest.
