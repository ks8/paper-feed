# paper-feed

A personalized research paper feed that fetches new papers daily from arXiv and Hugging Face, scores them against your interest profile using semantic similarity, and serves a ranked, filterable web UI at `http://localhost:8000`.

## How it works

1. **Fetch** — pulls new papers each morning from arXiv RSS (configurable categories) and the Hugging Face Daily Papers API
2. **Score** — embeds each paper's title and abstract alongside your interest profile using a local sentence-transformers model, then ranks by cosine similarity
3. **Serve** — displays a ranked feed in the browser with filters for source, date, and relevance score; supports marking papers as read or starred

Papers from both sources are deduplicated by arXiv ID, so the same paper appearing in multiple places is stored once.

## Setup

**Requirements:** Python 3.9+, macOS (for the LaunchAgent auto-start)

```bash
git clone git@github.com:ks8/paper-feed.git
cd paper-feed
bash setup.sh
```

`setup.sh` creates a virtual environment, installs dependencies, and registers a macOS LaunchAgent so the server starts automatically on login.

Then copy the config template and edit it:

```bash
cp config.example.yaml config.yaml
```

`config.yaml` is gitignored — your API keys and interest profile stay local.

## Configuration

The most important section is `profile` in `config.yaml`:

```yaml
profile:
  interests: |
    Write a few paragraphs about what you actually care about.
    Be specific — name subfields, methods, and applications.
    Use multiple paragraphs for distinct topic areas.

  liked_examples:
    - "A paper title you know is relevant"
    - "Another example paper"
```

The interest text is split into paragraphs, each embedded separately and averaged — this avoids token-length limits and improves coverage across diverse topics.

### arXiv categories

Edit `sources.arxiv.categories` in `config.yaml`. Full taxonomy: https://arxiv.org/category_taxonomy

### Claude enrichment (optional)

Set `enrichment.claude_enabled: true` and provide an Anthropic API key to generate a short "why this is relevant to you" explanation for the top-ranked papers each day.

```yaml
enrichment:
  claude_enabled: true
  claude_api_key: "sk-ant-..."  # or export RSS_CLAUDE_API_KEY=sk-ant-...
  enrich_top_n: 5
```

## Running

```bash
bash run.sh
open http://localhost:8000
```

To trigger an immediate fetch instead of waiting for the scheduled time:

```bash
curl -X POST http://localhost:8000/api/fetch/trigger
```

After setup, the LaunchAgent starts the server automatically on login. To manage it manually:

```bash
launchctl list | grep rss-papers          # check status
launchctl unload ~/Library/LaunchAgents/com.user.rss-papers.plist  # stop
launchctl load   ~/Library/LaunchAgents/com.user.rss-papers.plist  # start
```

## Scoring backends

The scoring layer is pluggable — swap models by changing one line in `config.yaml`:

| Tier | `scoring.embedder` | Model | Notes |
|------|--------------------|-------|-------|
| Default | `local` | `all-MiniLM-L6-v2` | ~80MB, free, runs on CPU |
| Better local | `local` | `BAAI/bge-large-en-v1.5` | ~1.3GB, significantly better quality |
| API | `voyage` | `voyage-3` | Voyage AI, optimized for scientific text |

Cross-encoder reranking (a second scoring pass on top candidates) can be enabled with `scoring.reranker_enabled: true`.

When the scoring config changes, all existing papers are automatically re-scored on the next startup.
