# Shared status values used by the progress table and the service bootstraps.
# Keep the values in one place so every service reports states the UI understands.


class Status:
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    SUCCESS = "success"
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"
