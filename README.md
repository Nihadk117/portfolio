# Abdul Nihad’s engineering portfolio

An Astro portfolio and a Python recruiter assistant grounded in one public source catalog. The assistant uses LangGraph, two read-only MCP tools, hybrid retrieval and Google Gemma 4 on Cloudflare Workers AI. Each turn produces structured operational events and optional Langfuse traces.

[Portfolio address](https://nihadk117.github.io/portfolio/) · [Setup, learning walkthrough and operations](docs/OPERATE.md)

The production static site is generated with `npm run build`. The original HTML is retained as a legacy snapshot. The deployment workflow serves the generated `dist` directory.
