"""Multi-agent modules for the Meeting-to-Scope pipeline."""

from app.agents.follow_up_analyst import FollowUpAnalystAgent
from app.agents.product_researcher import ProductResearcherAgent
from app.agents.proposal_writer import ProposalWriterAgent
from app.agents.requirement_analyst import RequirementAnalystAgent
from app.agents.scope_estimator import ScopeEstimatorAgent

__all__ = [
    "FollowUpAnalystAgent",
    "ProductResearcherAgent",
    "ProposalWriterAgent",
    "RequirementAnalystAgent",
    "ScopeEstimatorAgent",
]
