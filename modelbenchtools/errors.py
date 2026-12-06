"""The one error exam raises on purpose: a plain-English message and the exit code to leave with."""


class ExamError(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code
