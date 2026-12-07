from abc import ABC, abstractmethod
from collections.abc import Callable


class NotificationChannel(ABC):

    def __init__(self, provider: Callable[[str, str], bool]):
        self.provider = provider

    @abstractmethod
    def send(self, recipient: str, message: str) -> bool:
        pass


class SMSChannel(NotificationChannel):

    def send(self, recipient: str, message: str) -> bool:
        return self.provider(recipient, message)


class EmailChannel(NotificationChannel):

    def send(self, recipient: str, message: str) -> bool:
        return self.provider(recipient, message)


class PushChannel(NotificationChannel):

    def send(self, recipient: str, message: str) -> bool:
        return self.provider(recipient, message)