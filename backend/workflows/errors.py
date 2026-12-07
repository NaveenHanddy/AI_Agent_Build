class WorkflowError(Exception):
    """A workflow action that can't be done; `message` is shown to the user."""

    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
