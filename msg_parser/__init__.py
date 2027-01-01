"""Top-level package for msg_parser."""

from .__version__ import __version__
from .msg_parser import Attachment, Message, MsOxMessage, Recipient

__all__ = ["Attachment", "Message", "MsOxMessage", "Recipient", "__version__"]
