"""Boundaries shared by the chat adapter and offline smoke check."""

from asyncio import run
from dataclasses import dataclass

from asgiref.sync import sync_to_async
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    TextContent,
    chat_protocol_spec,
)


@dataclass(frozen=True)
class Event:
    owner: str
    chat: str
    msg_id: str
    text: str


def receive(event, acknowledge, handle):
    acknowledge(event.msg_id)
    if not all([event.owner, event.chat, event.msg_id]):
        return "Не удалось подтвердить чат."
    return handle(event)


async def receive_acp(message: ChatMessage, owner: str, chat: str, send, handle):
    """The hosting adapter supplies the verified identity and conversation."""
    if chat_protocol_spec.version != "0.3.0":
        raise RuntimeError("Unexpected ACP version")
    await send(ChatAcknowledgement(acknowledged_msg_id=message.msg_id))
    if not owner or not chat or not owner.strip() or not chat.strip():
        return
    content = message.text().strip()
    if not content:
        return
    event = Event(owner, chat, str(message.msg_id), content)
    reply = await handle(event)
    if reply:
        await send(ChatMessage(content=[TextContent(text=reply)]))


async def receive_rehearsal(message, user, chat, send):
    """The host must resolve the sender to a trusted Django user before dispatch."""
    from .rehearsal import chat_reply

    owner = str(user.pk) if user and user.is_authenticated and user.is_active and user.pk else ""
    await receive_acp(message, owner, chat, send, sync_to_async(chat_reply))


def offline_model():
    return {"suggestion": None, "keeps": [], "changes": [], "ask_back": True}


async def smoke():
    msg = ChatMessage(content=[TextContent(text="start")])
    sent = []

    async def send(value):
        sent.append(type(value).model_validate_json(value.model_dump_json()))

    async def handle(event):
        assert len(sent) == 1 and sent[0].acknowledged_msg_id == msg.msg_id
        assert event.text == "start" and offline_model()["ask_back"]
        return "Ready"

    await receive_acp(msg, "local", "demo", send, handle)
    assert len(sent) == 2 and sent[1].text() == "Ready"
    print(f"OK: offline ACP {chat_protocol_spec.version}, ack, model stub, reply. No network.")


if __name__ == "__main__":
    run(smoke())
