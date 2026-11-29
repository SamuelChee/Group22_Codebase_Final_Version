# T02 environment and configuration record

## Status

The local embedding setup, isolated application startup and tool-boundary checks below succeeded. The user reports that the DeepSeek chat health check passed; the implementation agent did not run or independently observe that check. Local chat generation remains unverified. No evaluation or held-out data was accessed.

## User decisions

- Use DeepSeek `deepseek-flash` for development, evaluation, and the demo for now. This overrides the revised plan's local-demo default.
- Keep local chat configuration available by changing environment settings.
- Use Ollama `qwen3-embedding:0.6b` independently of the chat provider, at `http://localhost:11434`.
- Use an explicit environment-controlled mode; retain SQLite-controlled mode for existing workflows.
- Use model-suggested structured intent validated by the application, with no tool definitions or provider-native function calling.
- Defer the real versioned index manifest until approved index-building work. Do not create a manifest for an index that has not been built.
- The user confirmed that an external API is permitted. No API credentials, project content, or other sensitive material were sent to an external provider during this task.

The original Ollama selection above used `localhost`. In a later user-approved configuration change, the project's local Ollama settings and the isolated corpus database were updated to `http://127.0.0.1:11434`; the external chat endpoint and credentials were not targeted. See the [loopback command record](T04-loopback-command-log.txt).

## Configuration and evidence

- At the final repository-state check, the base commit was `50d85a55cc76fb4b49e117c0acf09cb8f4e92673`; the T02 changes were uncommitted.
- The project virtual environment reported Python 3.12.0. The dependency lock SHA-256 was `1A24E2B24CF4AEF5A47E1916B9353E8992F5EEBEDEF9C0AAF260CD372C036B71`.
- Ollama 0.40.14 was installed from the identified `Ollama.Ollama` Windows package. Its local endpoint responded with HTTP 200.
- Ollama reported the requested embedding model digest as `ac6da0dfba84a81fdbfbaf330198c33cd77c4cdfc53e8bc50eb581914a15621d`. Both a direct local request and the application's embedding client returned a finite, nonzero 1,024-dimensional vector for synthetic input.
- An ignored local `.env` was created from [.env.example](../.env.example), initially with `CHAT_BASE_URL` and `CHAT_API_KEY` blank. The user subsequently reported adding both locally; their values were not printed or recorded. Two early tool-boundary test runs started MCP subprocesses whose dotenv loader could parse the file; synthetic chat credentials and endpoint were already set in their environment, and those tests made no external API request. Later tests explicitly disabled dotenv loading. Environment mode ignores saved SQLite model settings and the Models workspace disables model edits; SQLite mode preserves the previous behavior.
- The collection name currently includes embedding provider and model independently of the chat provider. This is not a versioned manifest or a guarantee that a mutable model tag still resolves to the recorded digest; the manifest and verification are deferred.

## Checks and limitations

- Final full test suite: 57 tests passed in 80.413 seconds with dotenv loading disabled and provider settings isolated from real credentials. One unauthorized-ticket test deliberately triggered and caught a server-side `PermissionError`.
- Compilation: `compileall` succeeded.
- Isolated Streamlit smoke: loopback health and root returned HTTP 200; the temporary process was stopped and its endpoint subsequently stopped responding. A UI regression separately exercised environment-controlled settings. This does not establish a successful live-model response.
- DeepSeek health: the user reported that the Models workspace health test passed with a nonempty answer. This is a user-reported result, not an agent-observed protocol trace or evidence that the structured intent and drafting formats work with the live provider.
- Synthetic tests cover application-controlled routing, rejection of provider tool calls in normal and streamed replies, model drafting and labeled manual fallback, and user-confirmed ticket submission through the UI. The application passes no tool definitions to the model. This does not establish real-provider reliability or factual correctness of generated drafts.
- Local chat-model generation, DeepSeek structured-intent and drafting behavior, final-provider reliability, real-data behavior, and index-version activation remain unverified. No external API call was made by the implementation agent.

Exact commands and outcomes are in the [T02 command record](T02-command-log.txt). The full test output is retained in the session workspace.
