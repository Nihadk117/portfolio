export const architecture = [
  {label: 'Portfolio', description: 'Astro compiles the portfolio for GitHub Pages. The chat panel sends questions to the backend.'},
  {label: 'API', description: 'FastAPI runs in a Docker container on Render. LangGraph coordinates the model and MCP tools.'},
  {label: 'Evidence', description: 'PostgreSQL and pgvector on Supabase store source passages and their embeddings.'},
  {label: 'Gemma', description: 'Cloudflare Workers AI runs Gemma to generate answers using the retrieved passages.'},
  {label: 'Traces', description: 'Langfuse records retrieval, model calls, latency, token usage, and estimated inference cost.'},
  {label: 'GitHub Actions', description: 'Actions runs tests, releases the application, and refreshes the evidence snapshot.'},
];

export const skills = [
  {icon: '{ }', title: 'Application engineering', description: 'Build browser interfaces, Python APIs, and offline desktop workflows.',
   tools: ['Python', 'FastAPI', 'TypeScript', 'Next.js', 'SQLite'], link: '/projects/vk-automobiles/', linkLabel: 'See the inventory and billing project'},
  {icon: '\u2197', title: 'AI and retrieval', description: 'Retrieve public evidence, orchestrate tool calls, and validate citations.',
   tools: ['LangGraph', 'MCP', 'RAG', 'pgvector', 'Gemma'], link: '/projects/assistant/#architecture', linkLabel: 'See the assistant architecture'},
  {icon: '\u2197', title: 'Deployment and observability', description: 'Build and release containers, sync evidence, and trace live requests.',
   tools: ['Docker', 'GitHub Actions', 'GitHub Pages', 'Render', 'Supabase', 'Cloudflare Workers AI', 'Langfuse'], link: '/projects/assistant/#deployment', linkLabel: 'See how the assistant is hosted'},
];
