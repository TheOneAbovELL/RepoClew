# Model providers

RepoWeave works without any model. A model can word explanations better and connect more. It gets what RepoWeave found and selected, never a whole repository.

## For people who use RepoWeave

**Settings, AI providers.** Choose a provider, enter your key, press *Save and look for models*, choose a model. Then switch AI on in the overview of each repository for which you want it. Nothing is sent before both are done.

| Provider | Key | Good to know |
| --- | --- | --- |
| Groq | yes | Offers a free plan with small limits. Requests are kept below 4,500 tokens to fit |
| OpenAI, Anthropic | yes | Charge by use |
| Google Gemini | yes | Limits and prices depend on account and model. Read how free requests are used before sending private code |
| OpenRouter | yes | Passes requests on to other companies |
| Ollama | no | Runs on a computer of yours; nothing leaves it. `http://localhost:11434/v1` |
| Another server | if it wants one | Anything that speaks the chat-completions protocol: vLLM, LM Studio and others |

Prices, free plans and what a provider does with your text are its own matter and can change at any time. RepoWeave promises nothing about them.

- **Limits:** *Most tokens in 24 hours* makes RepoWeave stop by itself. It counts what the provider reports, so one request can go slightly over. To be sure never to pay, use an account without a means of payment.
- **Several providers:** the first one answers. Another one takes over only if you tick *Use it when the one before it fails*, because it would see your code too.
- **When a provider fails,** the answer comes from static analysis, and a line says why. After "too many requests" RepoWeave waits as long as the provider asks.
- **Keys** are encrypted with the secret key of the server. They are never shown again, never written to logs, and never sent to the browser.

## For operators

One provider for everybody on the server:

```
REPOWEAVE_AI_PROVIDER=groq
REPOWEAVE_AI_API_KEY=...
REPOWEAVE_AI_MODEL=...
```

`REPOWEAVE_AI_PROVIDER` is `groq`, `openai`, `anthropic`, `gemini`, `openrouter`, `ollama` or `none`. People who set up their own provider use only that one.

`REPOWEAVE_AI_USER_PROVIDERS` decides what people may add: `off`, `known` (the companies above at their fixed addresses) or `any` (also Ollama and other servers). The default `auto` is `any` in development and `known` in production. Do not choose `any` on a server that strangers can use: the address is called by the server, so they could reach machines inside your network.

Keys on the machine such as `OPENAI_API_KEY` are ignored on purpose.

## For contributors

| File | Holds |
| --- | --- |
| `backend/codescope/ai/vendors.py` | The list: name, address, limits, where keys are made |
| `backend/codescope/ai/providers.py` | Two protocols: `OpenAICompatibleProvider` and `AnthropicProvider` |
| `backend/codescope/ai/routing.py` | Order, short waits, pauses, fallback, daily limit |
| `backend/codescope/api/providers.py` | The routes behind the settings page |

**A provider that speaks the chat-completions protocol** needs one entry in `VENDORS`. Set `check` to an address that fails with a wrong key and costs nothing.

**Another protocol** needs a class with `structured`, `stream`, `models`, `name`, `label`, `model` and `budget`, and a branch in `routing.client_for`. Raise `AIUnavailable` with one of these kinds, and never let another exception out:

| Kind | Meaning | What follows |
| --- | --- | --- |
| `key`, `credit`, `model` | The account or the choice is wrong | Shown in the settings, next provider if allowed |
| `limit` | Too many requests; `wait` in seconds | Up to 5 seconds are waited for, longer means a pause |
| `size` | Too much text | Next provider if allowed |
| `refused`, `format` | No usable answer | Next provider if allowed |
| `down` | Not reachable | One more try, then the next |

Tests use a local stand-in (`backend/tests/test_providers.py`). They must never call a real provider.

**Tried for real:** Groq with `openai/gpt-oss-120b`, 42 questions about public projects on 25 December 2026, on a free account. The other providers and the Anthropic protocol are tested against stand-ins only.
