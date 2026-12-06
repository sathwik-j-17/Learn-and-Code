# End goal — what “done” looks like

This document aligns everyone on the **final product destination**. Versioned delivery lives in [roadmap.md](./roadmap.md). MVP scope lives in [sow-mvp.md](./sow-mvp.md).

## 1. One-sentence end goal

AI Knowledge Radar becomes a **personal AI research & technology companion**: it watches the Generative AI ecosystem for you, filters noise, explains what matters in plain language, lets you go deeper (papers, reels, concepts), and delivers a finite daily signal — in a web/app feed, not another overwhelming newsletter pile.

## 2. The promise (never dilute)

> Know what is happening in AI, understand why it matters, and go deeper only when you want to.

Success is **signal over noise**, not “more content.”

## 3. Who it is for (end state)

| Persona | What they get |
|---|---|
| AI / ML engineers | Models, repos, agents, RAG, infra — practical “why it matters” |
| Applied builders / founders | Product and tooling shifts without drowning in papers |
| Researchers / serious learners | Paper intake + ask-paper/concept + learning paths |
| Community contributors | Paste reels / share finds; moderated into the commons |

Not primarily: general consumer entertainment social network.

## 4. Final product surfaces (target UX)

When the roadmap is complete, a user experiences **one product** with these surfaces:

### 4.1 Discovery feed (core)

- Finite, ranked cards (not infinite doom-scroll)
- Each card: title, source, category, 30-second summary, why it matters
- Progressive depth: explanation → deep dive → original source
- Badges for origin: lab blog, HN, GitHub, Research, Instagram reel, Community post, **Shared from reel**

### 4.2 Minimal app

- Installable PWA (and optional native shell later)
- Same feed habit on mobile; opt-in push only for high-value items

### 4.3 Personal library

- Bookmarks, read state, followed topics/projects/researchers
- Personalized ranking without black-box spam

### 4.4 Intake & community

- Paste Instagram reel / AI video link → grounded summary
- Share a news URL as a post (moderated)
- Brand Instagram account inbound → feed items labeled **Shared from reel**

### 4.5 Conversational layer

- Chat over Radar’s knowledge (cited)
- Ask about a specific paper (arXiv / URL)
- Ask about a concept → definition + related discoveries

### 4.6 Intelligence & delivery

- Trends: what is accelerating this week
- Personal daily/weekly briefing
- Optional email (and experimental WhatsApp) digests
- Learning paths from beginner → advanced

## 5. End-state system picture

```text
                    ┌─────────────────────────────┐
                    │  Minimal app / Web client   │
                    │  Feed · Detail · Chat · Me  │
                    └──────────────┬──────────────┘
                                   │
                    ┌──────────────▼──────────────┐
                    │         API + Auth          │
                    └──────────────┬──────────────┘
           ┌───────────────────────┼───────────────────────┐
           ▼                       ▼                       ▼
    Collectors & Intake      Explain / RAG / Chat     Rank & Trends
    (labs, HN, GH,           (LLM + embeddings)       (finite feed,
     papers, reels,                                   briefings)
     user posts, IG in)
           │                       │                       │
           └───────────────────────┴───────────────────────┘
                                   │
                    ┌──────────────▼──────────────┐
                    │  Data: raw · discoveries ·  │
                    │  users · chunks · jobs      │
                    └─────────────────────────────┘
```

Workers, cache, and multi-instance API exist so growth does not break the habit loop (see [features/v7-scaling-platform.md](./features/v7-scaling-platform.md)).

## 6. What a “perfect day” looks like for a user

1. Morning: optional briefing push/email — **5 items**, matched to their topics.
2. Open app: scan feed in 3 minutes; open 1–2 deep dives.
3. Midday: paste a reel a colleague sent; get a Radar card back.
4. Evening: ask chat “how did agent evals move this week?” — answers cite cards they can open.
5. Leave knowing what mattered; not feeling behind.

## 7. Explicit non-goals (even at end state)

- Becoming a full social network (followers, endless comments, virality mechanics)
- Replacing primary sources (always link out)
- Guaranteeing perfect factuality on every frontier claim (show uncertainty)
- Covering every AI source on the internet
- Notification spam

## 8. How we know we reached the end goal

Qualitative:

- Users say they “keep up with AI” in minutes, not hours
- They trust summaries enough to decide whether to deep-dive
- Community intake does not destroy signal quality

Quantitative (directional):

- High card → deep-dive → source click quality (not raw volume)
- Low duplicate / spam rate in public feed
- Chat citation rate and “useful” feedback
- Retention on weekly active scanners (habit), not vanity DAU alone

## 9. Alignment rule

If a proposed feature increases noise, weakens grounding, or turns the first screen into a dashboard of widgets, it conflicts with the end goal — challenge it in the PR, even if it is “cool.”
