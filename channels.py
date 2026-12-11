"""
Channels Module (WhatsApp / Telegram Adapter)
Plug-in slot for receiving family messages and sending replies back via Intake.
"""

from typing import Any, Dict, Optional

from intake import handle_message
from observability import trace_step


@trace_step("Channel")
def on_incoming_message(
    family_id: str,
    sender_name: str,
    text: str,
    platform: str = "whatsapp",
    vendor_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Normalize an incoming WhatsApp/Telegram message and pass it to Intake."""
    result = handle_message(
        family_id=family_id,
        sender_name=sender_name,
        message_text=text,
        vendor_id=vendor_id,
    )
    return {
        "platform": platform,
        "to": sender_name,
        "route": result["route"],
        "reply": result["reply"],
    }
