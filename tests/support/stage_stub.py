"""A stand-in for the server's stages."""


class Stages:
    """The stage snapshot and starters a server supplies, with nothing running."""

    def __init__(self):
        self.started = 0

    def __call__(self):
        idle = {"status": "idle", "message": "", "api_rounds": 0}
        return {"analysis_running": False, "generation": 0, "investigation": {**idle, "risk_level": None},
                "response": {**idle, "action": None, "target": None, "proposal_id": None},
                "executor": {**idle, "id": None}, "rollback": {**idle, "id": None, "candidates": []},
                "agent_controls": {}, "mission_failed": False}

    async def start(self):
        self.started += 1
        return True
