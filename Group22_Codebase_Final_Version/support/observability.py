"""Opt-in LangSmith tracing for local inference and MCP-backed tools.

Langfuse support was removed; LangSmith is the single tracing provider.
"""
import os
from contextlib import contextmanager

PROVIDERS = ('none', 'langsmith')


@contextmanager
def tracing(employee_id):
    from langsmith import tracing_context
    provider = (os.getenv('OBSERVABILITY_PROVIDER') or 'none').strip().lower()
    if provider not in PROVIDERS:
        raise ValueError('OBSERVABILITY_PROVIDER must be none or langsmith. '
                         'Langfuse support was removed in favour of LangSmith.')
    enabled = provider == 'langsmith'
    if enabled and not os.getenv('LANGSMITH_API_KEY'):
        raise ValueError('LangSmith requires LANGSMITH_API_KEY.')
    config = {'recursion_limit': 18, 'run_name': 'contoso-employee-support',
              'metadata': {'employee_id': employee_id, 'company': 'Contoso Ltd'}}
    with tracing_context(enabled=enabled, project_name=os.getenv('LANGSMITH_PROJECT', 'contoso-it-support')):
        yield config
