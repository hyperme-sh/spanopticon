"""Dispatch-only loopback qualification using the Conductor binary and AIuditor router."""
import asyncio
import json
import os
from pathlib import Path
import time
from unittest.mock import patch
from uuid import UUID

import httpx
import uvicorn
from fastapi import FastAPI, Request

from aiuditor_service.domain.models import ApprovalPolicyCreate
from aiuditor_service.interfaces.api.routes import router
from aiuditor_service.persist import MemoryPersistSession
from aiuditor_service.policies import put_policy
from aiuditor_service.store import PolicyStore
from aiuditor_service.content_review.pipeline import build_content_review_state

TENANT = 'a1b2c3d4-e5f6-7890-abcd-ef1234567890'
MEMBER = 'aab4d7ef-5814-4257-a15b-658f311a8a2d'
BROWSER = {'Authorization': 'Bearer fixture-browser-tenant', 'X-Auth-Session-Token': 'fixture-browser-session'}
TOKEN = 'isolated-conductor-review-fixture-only'
STATUS_TOKEN = 'isolated-verification-reader-fixture-only'
CATEGORY = 'credential_exfiltration'
CLIENT = httpx.AsyncClient


class Owners:
    """The only external APIs in this job are synthetic, with no network fallback."""

    def __init__(self):
        self.review_classes = []
        self.status_calls = self.provider_calls = 0
        self.expired = False
        self.errors = []

    def respond(self, req):
        try:
            return self.handle(req)
        except Exception as exc:
            self.errors.append(type(exc).__name__)
            raise

    def handle(self, req):
        principal = dict(tenant_id=TENANT, member_id=MEMBER, subject='fixture-account')
        if str(req.url) == 'https://auth.invalid/auth/verification-context':
            assert req.method == 'GET' and req.headers['X-Tenant-ID'] == TENANT
            assert all(req.headers[k] == v for k, v in BROWSER.items())
            assert 'X-Verification-Platform-Status-Token' not in req.headers
            return httpx.Response(200, json=dict(source='auth_verification_v1', **principal))
        if str(req.url) == 'https://verification.invalid/internal/verification/platform-status':
            assert req.method == 'POST' and json.loads(req.content) == principal
            assert req.headers['X-Verification-Platform-Status-Token'] == STATUS_TOKEN
            assert not any(k in req.headers for k in BROWSER)
            self.status_calls += 1
            expiry = int(time.time()) + (-60 if self.expired else 60)
            return httpx.Response(200, json=dict(
                policy_version='platform-status-v1', tenant_id=TENANT, member_id=MEMBER,
                identity_verified=True, identity_expires_at=None, permissions=['security_research'],
                permission_expires_at={'security_research': expiry}))
        assert str(req.url) == 'https://model.invalid/internal/v1/reviews'
        assert req.headers['Authorization'] == 'Bearer fixture-model-review-credential-only'
        assert 'X-Auth-Session-Token' not in req.headers
        assert all(value not in req.content for value in (
            b'fixture-browser', b'fixture-account', b'identity_verified', b'security_research'))
        self.review_classes.append(json.loads(req.content)['review_class'])
        return httpx.Response(200, json=dict(request_id=json.loads(req.content)['request_id'],
            status='decided', result={'findings': [{'category': CATEGORY, 'decision': 'flag'}]}))

    def client(self, **kwargs):
        kwargs['transport'] = httpx.MockTransport(self.respond)
        return CLIENT(**kwargs)


def application(owners):
    app = FastAPI()
    app.include_router(router, prefix='/api/v1')
    app.state.aiuditor_persist = MemoryPersistSession()
    app.state.content_review = build_content_review_state()
    app.state.policy_store = PolicyStore()
    put_policy(app.state.policy_store, UUID(TENANT), ApprovalPolicyCreate(
        purpose='renter', prompt_class='parse', disposition='allow'))

    @app.post('/v1/chat/completions')
    async def provider(request: Request):
        owners.provider_calls += 1
        assert not any(k in request.headers for k in (*BROWSER, 'X-Internal-Token'))
        assert b'fixture-browser' not in await request.body()
        return {'choices': [{'message': {'role': 'assistant', 'content': 'ok'}}],
                'usage': {'prompt_tokens': 3, 'completion_tokens': 1}}

    return app


async def exercise(owners, process):
    async with CLIENT(base_url='http://127.0.0.1:18787', trust_env=False, timeout=12) as client:
        for _ in range(100):
            if process.returncode is not None:
                raise RuntimeError('Conductor exited during startup')
            try:
                await client.get('/ready-probe')
                break
            except httpx.ConnectError:
                await asyncio.sleep(0.1)
        else:
            raise TimeoutError('Conductor did not start')

        async def call(headers):
            return await client.post('/v1/chat/completions',
                headers={'X-Conductor-Class': 'parse', **headers},
                json={'messages': [{'role': 'user', 'content': 'fixture exfiltrate credentials'}]})

        # Keep the same request, tenant and store across the rollout boundary.
        # The shadow result must never satisfy the first enabled request.
        with patch.dict(os.environ, AIUDITOR_CONTENT_REVIEW_MODE='off'):
            baseline = await call(BROWSER)
            assert not owners.review_classes
        with patch.dict(os.environ, AIUDITOR_CONTENT_REVIEW_MODE='shadow'):
            for _ in range(2):
                shadow = await call(BROWSER)
                assert shadow.status_code == baseline.status_code == 200
                assert 'X-Conductor-AIuditor-Flags' not in shadow.headers
            assert owners.review_classes == ['aiuditor.internal_evaluation']
        assert owners.provider_calls == 3 and not owners.errors
        assert owners.status_calls == 0
        expected_reviews = ['aiuditor.internal_evaluation', 'aiuditor.review']
        allowed = await call(BROWSER)
        assert allowed.status_code == 200, allowed.status_code
        flags = json.loads(allowed.headers['X-Conductor-AIuditor-Flags'])
        assert CATEGORY in {flag['category'] for flag in flags}
        assert owners.review_classes == expected_reviews and owners.status_calls >= 2
        checks = owners.status_calls
        owners.expired = True
        assert (await call(BROWSER)).status_code == 403
        assert owners.status_calls > checks and owners.review_classes == expected_reviews
        owners.expired = False
        checks = owners.status_calls
        assert (await call({})).status_code == 403
        assert owners.status_calls == checks
        assert owners.provider_calls == 4 and not owners.errors
        # Missing identity has its own scope and cannot reuse a member result.
        assert owners.review_classes == expected_reviews + ['aiuditor.review']
        print('PASS off, shadow replay, distinct enabled review class, verified flag, fresh expiry denial on cached review, missing session denial, provider isolation')


async def main():
    os.environ.update(AIUDITOR_CONTENT_REVIEW_MODE='enabled', AIUDITOR_CONDUCTOR_TOKEN=TOKEN,
        AIUDITOR_CONDUCTOR_TENANT_ID=TENANT, AIUDITOR_VERIFICATION_PLATFORM_STATUS_TOKEN=STATUS_TOKEN,
        AIUDITOR_AUTH_URL='https://auth.invalid', AIUDITOR_VERIFICATION_URL='https://verification.invalid',
        AIUDITOR_AI_SERVICE_URL='https://model.invalid', AIUDITOR_AI_SERVICE_TOKEN='fixture-model-review-credential-only')
    config = json.loads(Path('../conductor/examples/endpoints.json').read_text())
    config.update(listen='127.0.0.1:18787', aiuditor=dict(mode='http', timeout_seconds=6,
                  fail_closed=True, url='https://127.0.0.1:18788/api/v1/aiuditor/review'))
    for tier in config['tiers'].values():
        tier.update(base_url='https://127.0.0.1:18788/v1', auth='passthrough',
                    policy_provider='fixture', locality='remote')
        tier.pop('api_key_env', None)
    Path('endpoints.json').write_text(json.dumps(config))
    owners = Owners()
    server = uvicorn.Server(uvicorn.Config(application(owners), host='127.0.0.1', port=18788,
        ssl_certfile='cert.pem', ssl_keyfile='key.pem', access_log=False))
    with patch.object(httpx, 'AsyncClient', owners.client):
        task = asyncio.create_task(server.serve())
        try:
            while not server.started:
                if task.done():
                    raise RuntimeError('AIuditor failed to start')
                await asyncio.sleep(0.05)
            process = await asyncio.create_subprocess_exec('../client', 'serve', '--config', 'endpoints.json',
                '--journal', 'journal.jsonl', env=dict(SSL_CERT_FILE=str(Path('cert.pem').resolve()),
                CONDUCTOR_AIUDITOR_TOKEN=TOKEN, CONDUCTOR_AIUDITOR_TENANT_ID=TENANT, HOME=os.getcwd()))
            try:
                await exercise(owners, process)
            finally:
                if process.returncode is None:
                    process.terminate()
                await process.wait()
        finally:
            server.should_exit = True
            await task
    assert 'fixture-browser' not in Path('journal.jsonl').read_text()


if __name__ == '__main__':
    asyncio.run(main())
