# AI Knowledge Radar --- Project Overview

## 1. Product Vision

Build an application that helps people keep up with the fast-moving
Generative AI ecosystem without having to constantly browse multiple
websites, papers, repositories, and communities.

The product should act like a **personal AI research and technology
analyst**: discover useful developments, filter out noise, explain what
matters in simple language, and let users explore further when they are
interested.

The central promise:

> Know what is happening in AI, understand why it matters, and go deeper
> only when you want to.

## 2. The Problem

Generative AI evolves rapidly. New developments appear every day across:

-   Research papers and technical publications
-   Frameworks, libraries, and developer tools
-   New concepts and engineering approaches, such as RAG, agentic
    systems, MCP, and harness engineering
-   Model releases, product announcements, and platform updates
-   GitHub repositories and open-source projects
-   Engineering blogs, Hacker News, and community discussions

It is difficult for an individual developer or AI enthusiast to monitor
all these sources. Even when information is discovered, it may be too
technical, too long, or lack context about its practical importance.

The application aims to solve three connected problems:

1.  **Discovery:** Find relevant new developments from multiple sources.
2.  **Knowledge compression:** Explain each development in a quick,
    understandable format.
3.  **Exploration:** Provide a structured path from a short overview to
    a technical deep dive and the original source.

## 3. Target Experience

The experience should be lightweight and easy to consume every day. A
user should be able to open the app, scan the most important
developments, understand a few of them quickly, and choose what deserves
more attention.

### Content depth

Each discovery should support progressive levels of detail:

1.  **30-second summary** --- What is it, in plain language?
2.  **Quick explanation** --- What problem does it solve, how does it
    work, and why does it matter?
3.  **Deep dive** --- Technical details, architecture, examples,
    trade-offs, and practical implications.
4.  **Original sources** --- Links to the paper, documentation,
    repository, announcement, or discussion.

The short summary should be useful on its own. The deeper layers should
be available without forcing every user to read a long article.

## 4. Interface Direction

The initial direction is a **feed-based discovery interface**, rather
than a traditional chronological blog.

It can borrow useful interaction patterns from Reddit and modern content
feeds:

-   A home feed of curated AI discoveries
-   Scannable cards with title, source, category, and a short summary
-   A clear indication of why the development matters
-   A way to open the full explanation or deep dive
-   Links to the original source

Example discovery card:

### Harness Engineering

**30-second summary:**\
A way of engineering AI agents by treating their prompts, tools,
context, workflows, and evaluations as parts of a managed software
system---not as isolated prompt experiments.

**Why it matters:**\
It can make agent-based applications more reliable, testable, and
maintainable.

**Category:** Agent Engineering

**Actions:** Read the explanation · Deep dive · View source

This is an example of the desired content format, not a claim that every
discovery will fit the same template.

## 5. Version 1 --- Initial MVP

The first version should validate the core experience: can the
application consistently discover worthwhile AI developments and explain
them clearly?

### Initial sources

Start with a small set of sources:

1.  **GitHub Trending** --- relevant AI repositories and developer
    tools.
2.  **OpenAI blog** --- product, research, and engineering
    announcements.
3.  **Anthropic blog** --- model, research, and engineering
    announcements.
4.  **Hacker News** --- relevant AI engineering discussions and
    launches.

Keep the source list intentionally small. Add research-paper indexes,
Reddit, and other sources only after the basic pipeline works well.

### V1 functionality

-   Collect new items from the selected sources.
-   Extract the available title, URL, publication time, source, and
    useful content.
-   Remove duplicate items.
-   Generate a structured explanation for each item.
-   Store the original item and generated explanation.
-   Display discoveries in a simple feed.
-   Let users open a deeper explanation and the original source.
-   Rank items using a basic relevance and recency score.

### Suggested summary structure

For each item, generate:

-   Title
-   30-second summary
-   What problem or need it addresses
-   How it works / what changed
-   Why it matters
-   Who should care
-   Category (for example: Agents, RAG, Models, Research, Developer
    Tools)
-   Deep-dive explanation
-   Original source links

The system should avoid inventing details. Summaries should be grounded
in the collected source material, and uncertainty or missing information
should be made clear.

## 6. Initial Technical Architecture

A straightforward architecture is sufficient for V1.

``` text
                 Scheduled Job
                      |
                      v
              Source Collectors
          /          |           \
      GitHub      Company Blogs   Hacker News
          \          |           /
                      v
              Content Extraction
                      |
                      v
              Deduplication
                      |
                      v
             AI Explanation Layer
                      |
                      v
                 MongoDB
                      |
                      v
                 FastAPI
                      |
                      v
               React Frontend
                 Discovery Feed
```

### Suggested technology choices

  Layer           Initial choice
  --------------- -------------------------------------------------------
  Backend API     Python + FastAPI
  Frontend        React
  Database        MongoDB
  Collection      Source-specific APIs / feeds / lightweight collectors
  AI processing   LLM-based structured generation
  Scheduling      A simple scheduled job initially
  Deployment      Keep deployment simple until the MVP is validated

These are initial implementation choices and can change if the project
requirements justify it.

### Basic data entities

**Raw item**

-   Unique ID
-   Source name and source type
-   Title
-   URL
-   Extracted content or source description
-   Publication timestamp
-   Collection timestamp
-   Content hash or deduplication key
-   Processing status

**Processed discovery**

-   Raw item ID
-   Generated title
-   30-second summary
-   Explanation
-   Why it matters
-   Who should care
-   Category / tags
-   Deep-dive content
-   Relevance score
-   Processing model / prompt version
-   Generated timestamp

Keep raw source data separate from generated content so that summaries
can be regenerated and audited later.

## 7. Ranking and Curation

For V1, use a transparent, simple ranking method rather than building a
complex recommendation engine.

Potential ranking signals:

-   Source quality / source weight
-   Recency
-   Relevance to Generative AI and AI engineering
-   Engagement or popularity, when available
-   Duplicate or near-duplicate detection

The objective is not to show the largest number of items. It is to
surface a small number of developments that are genuinely worth a user's
attention.

## 8. Notifications and Delivery

The product should primarily be an application with a feed.
Notifications should bring users back to useful content, not become
another noisy information stream.

Potential delivery channels:

-   **In-app feed:** Main experience and source of truth.
-   **Push notifications:** Useful for selected high-value discoveries,
    once a mobile or PWA experience exists.
-   **WhatsApp:** Could deliver a compact daily briefing, subject to
    user opt-in and platform/API constraints.
-   **Email:** Better suited to a daily or weekly digest than frequent
    individual alerts.

Do not build every delivery channel in V1. First make the feed and
summaries valuable. Then test which notification format users actually
prefer.

## 9. Longer-Term Roadmap

Engineering-facing version plan, feature specs, dependencies, and
contribution guide live under [`docs/`](./docs/README.md) — especially
[`docs/roadmap.md`](./docs/roadmap.md) and
[`docs/features/`](./docs/features/README.md).

Summary of the expanded roadmap (includes original ideas plus Instagram
intake, minimal app, auth, UGC posts, chatbot, and scaling):

| Version | Theme |
|---|---|
| V1 | Discovery core (collect → explain → ranked feed) |
| V2 | Accounts, authentication/authorization, personalization |
| V3 | Minimal app (PWA-first) + opt-in push |
| V4 | Instagram reel paste, user posts, later IG inbound “Shared from reel” |
| V5 | Research sources, chatbot, ask paper/concept (RAG) |
| V6 | Trends, personal companion, digests / distribution |
| V7 | Scaling, workers, caching, SLOs, cost/abuse controls |

### Original themes (still valid — remapped)

-   **Personalization** → V2
-   **Research / broader sources** → V5
-   **Trend intelligence** → V6
-   **Personal AI knowledge companion** → V6 (chat foundations in V5)

## 10. How to Measure Whether V1 Works

The MVP should be evaluated on usefulness, not just the number of
collected articles.

Useful initial metrics:

-   Number of relevant discoveries collected
-   Duplicate rate
-   Summary quality and factual accuracy
-   Feed opens and discovery-card opens
-   Deep-dive clicks
-   Original-source clicks
-   Saves / bookmarks, if implemented
-   User feedback on whether an item was useful

The most important validation question:

> Can a user spend a few minutes in the app and come away understanding
> the AI developments that are actually worth knowing about?

## 11. Explicitly Out of Scope for V1

To keep the first release achievable, avoid starting with:

-   Every possible AI news source
-   Complex personalization or recommendation models
-   Full research-paper ingestion and analysis
-   Trend prediction and topic-growth analytics
-   Multi-channel notifications
-   Social features, comments, voting, or user-generated posts
-   A complex multi-agent architecture

These can be considered after the core discovery and explanation
workflow is reliable.

## 12. Product Principle

The product should not become another feed that overwhelms people with
more content.

Its value is in **signal over noise, clarity over jargon, and useful
context over raw links**.

A successful first version should help someone answer three questions
every day:

1.  What is new in AI?
2.  Why does it matter?
3.  Is it worth my time to learn more?
