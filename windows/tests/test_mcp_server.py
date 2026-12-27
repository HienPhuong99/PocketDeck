"""The AI server must drive a phone end to end and refuse bad input."""
from __future__ import annotations

import asyncio
import base64
from pathlib import Path

from pocketdeck.mcp_server import TOOLS, Phone, handle
from tools.fake_android import FakeAndroidDevice


def test_ai_sees_and_controls_the_phone(tmp_path: Path) -> None:
    async def run() -> None:
        fake = FakeAndroidDevice(password="654321", width=180, height=390, storage_dir=tmp_path)
        phone = Phone(f"127.0.0.1:{await fake.start()}", "654321")

        async def call(name: str, **args) -> dict:
            msg = {"id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}
            return (await handle(phone, msg))["result"]

        assert await handle(phone, {"method": "notifications/initialized"}) is None
        assert (await handle(phone, {"id": 1, "method": "tools/list"}))["result"]["tools"] == TOOLS
        picture = (await call("screenshot"))["content"][0]
        assert base64.b64decode(picture["data"])[:2] == b"\xff\xd8"
        seen = (await call("read_screen"))["content"][0]["text"].splitlines()
        assert seen == ['0.500,0.250 button: "Gửi \\"thư\\""', '0.500,0.400 password field: ""']
        await call("tap", x=0.5, y=0.25)
        await call("type_text", text="Tiếng Việt")
        await call("press_key", key="back")
        assert (await call("tap", x=540, y=0.2))["isError"]
        assert (await call("press_key", key="power_off"))["isError"]
        assert [c["action"] for c in fake.received_controls] == ["read_screen", "touch_down", "touch_up", "text", "key"]
        assert fake.received_controls[3]["text"] == "Tiếng Việt"
        await phone.session.close("done")
        await fake.stop()

    asyncio.run(run())
