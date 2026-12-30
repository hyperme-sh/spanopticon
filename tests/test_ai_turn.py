from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from scripts.test_vm_nightly.ai_turn import check_ai, check_turn


def reply(status, body=None):
    return SimpleNamespace(status_code=status, json=lambda: body)


class ApiContracts(IsolatedAsyncioTestCase):
    async def test_ai_replay(self):
        identifier = str(uuid4())
        result = dict(model="fixture", inference_id=identifier, input_tokens=3, output_tokens=2)
        row = dict(result, id=identifier)
        for copies in (1, 2):
            client = SimpleNamespace(post=AsyncMock(return_value=reply(200, result)),
                                     get=AsyncMock(side_effect=[reply(403), reply(200, {"items": [row] * copies})]))
            check = check_ai(client, tenant="a", other_tenant="b", model="fixture")
            if copies == 1:
                await check
                calls = client.post.await_args_list
                self.assertEqual(calls[0].kwargs["json"]["request_id"], calls[1].kwargs["json"]["request_id"])
            else:
                with self.assertRaises(AssertionError):
                    await check

    @patch("scripts.test_vm_nightly.ai_turn.time", return_value=1893455700)
    async def test_turn_scope_and_expiry(self, clock):
        server = dict(credential="fixture", urls=["turn:relay.invalid"], username="1893456000:fixture")
        result = reply(200, dict(iceServers=[server], expiresAt="2030-01-01T00:00:00+00:00"))
        client = SimpleNamespace(post=AsyncMock(side_effect=[reply(401), result]))
        await check_turn(client, tenant="a", other_tenant="b")
        client.post = AsyncMock(return_value=result)
        with self.assertRaises(AssertionError):
            await check_turn(client, tenant="a", other_tenant="b")

        for now, token_expiry in ((1893456000, None), (1893455600, None), (1893455700, 1893455999)):
            clock.return_value = now
            client.post = AsyncMock(side_effect=[reply(401), result])
            with self.assertRaisesRegex(AssertionError, "lifetime"):
                await check_turn(client, tenant="a", other_tenant="b", token_expires_at=token_expiry)
