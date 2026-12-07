from collections.abc import Callable


class NotificationChannel:

    def __init__(self, provider: Callable[[str, str], bool]):
        self.provider = provider

    def send(self, recipient: str, message: str) -> bool:
        return self.provider(recipient, message)


class SMSChannel(NotificationChannel):
    pass


class EmailChannel(NotificationChannel):
    pass


class PushChannel(NotificationChannel):
    pass