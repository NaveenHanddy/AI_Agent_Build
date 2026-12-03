from ninja.errors import HttpError


class ApiError(HttpError):
    """An HttpError with an explicit error code, e.g. ApiError(401, "invalid_credentials", "...")."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(status_code, message)
        self.code = code
