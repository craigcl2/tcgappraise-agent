"""Collection Agent: ask questions about a card collection and TCGplayer prices.

    from collection_agent import Scope, ToolContext, run_agent

    ctx = ToolContext.open(database_url, scope=Scope.for_user(user_id))     # history=True with past prices loaded
    with ctx.session():
        answer = run_agent(ctx, question, model=model)["answer"]
"""
from .loop import DEFAULT_MODEL, run_agent
from .tools.context import ToolContext
from .tools.scope import Scope

__all__ = ["DEFAULT_MODEL", "Scope", "ToolContext", "run_agent"]
