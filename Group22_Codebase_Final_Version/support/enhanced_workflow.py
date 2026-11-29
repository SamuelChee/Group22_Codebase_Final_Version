"""Bounded graph topology shared by Enhanced chat and development evaluation."""
import asyncio
from typing import Awaitable, Callable, Literal, TypedDict

from langgraph.errors import NodeCancelledError
from langgraph.graph import END, START, StateGraph

from support import answer_contract as contract
from support import enhanced_tracing

VERSION = 'enhanced_langgraph_v1'
SERVICE_VERSION = 'enhanced_langgraph_services_v1'


class TurnState(TypedDict, total=False):
    bundle: contract.EvidenceBundle
    output: contract.UnvalidatedOutput
    result: contract.GenerationResult
    halt: bool


Node = Callable[[TurnState], Awaitable[TurnState]]


def after_retrieval(state: TurnState) -> Literal['generate', '__end__']:
    return END if state.get('halt') else 'generate'


def after_generation(state: TurnState) -> Literal['validate', '__end__']:
    return END if state.get('halt') else 'validate'


def build(retrieve_node: Node, generate_node: Node, validate_node: Node, *,
          check_services_node: Node | None = None):
    def instrument(name: str, node: Node):
        async def wrapped(state: TurnState) -> TurnState:
            with enhanced_tracing.span(name, dict(state),
                                       run_type='retriever' if name == 'retrieve' else 'chain') as current:
                result = await node(state)
                current.output(dict(result))
                generated = result.get('result')
                if generated and generated.error_code:
                    current.fail(generated.error_code)
                return result
        return wrapped

    graph = StateGraph(TurnState)
    graph.add_node('retrieve', instrument('retrieve', retrieve_node))
    graph.add_node('generate', instrument('generate', generate_node))
    graph.add_node('validate', instrument('validate', validate_node))
    if check_services_node is not None:
        graph.add_node('check_services', instrument('check_services', check_services_node))
        graph.add_edge(START, 'check_services')
        graph.add_edge('check_services', 'retrieve')
    else:
        graph.add_edge(START, 'retrieve')
    graph.add_conditional_edges('retrieve', after_retrieval)
    graph.add_conditional_edges('generate', after_generation)
    graph.add_edge('validate', END)
    return graph.compile()


async def execute(retrieve_node: Node, generate_node: Node, validate_node: Node, *,
                  check_services_node: Node | None = None):
    graph = build(retrieve_node, generate_node, validate_node, check_services_node=check_services_node)
    try:
        return await graph.ainvoke({}, config={'recursion_limit': 6, 'callbacks': []})
    except NodeCancelledError as exc:
        # Preserve interruption semantics instead of turning cancellation into a response.
        raise asyncio.CancelledError from exc
