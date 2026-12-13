"""Proposals are data. Only the separate, versioned decision endpoint can apply them."""
from app.services import assistant


def propose(session, name, values):
    proposal = assistant.validate_proposal(session.db, session.data, session.context,
                                           session.versions, session.about, name, values)
    if proposal not in session.proposals:
        if len(session.proposals) >= 12:
            raise ValueError("Review the pending batch before adding more changes.")
        session.proposals.append(proposal)
    return {"state": "pending", "index": session.proposals.index(proposal) + 1}
