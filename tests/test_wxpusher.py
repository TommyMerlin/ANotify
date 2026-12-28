import json
import unittest
from unittest.mock import patch

import requests

from ANotify import AuthenticationError, DeliveryResult, Nwxpusher, ProviderError, TransportError
from ANotify._http import DEFAULT_TIMEOUT


class WxPusherTests(unittest.TestCase):
    def setUp(self):
        self.spt = "SPT_test-only_1"
        self.client = Nwxpusher.WxPusherNotify(" " + self.spt + " ")
        mock = patch("ANotify.Nwxpusher.requests.post")
        self.post = mock.start()
        self.addCleanup(mock.stop)
        self.respond({"code": 1000, "data": [{"code": 1000, "messageId": 42}]})

    def respond(self, payload, status=200):
        response = requests.Response()
        response.status_code = status
        response._content = json.dumps(payload).encode()
        self.post.return_value = response

    def test_single_recipient(self):
        result = self.client.send_msg("备份", "恢复 ✅")
        self.assertEqual(result, DeliveryResult("wxpusher", True, 200, "42"))
        self.post.assert_called_once_with(
            "https://wxpusher.zjiecode.com/api/send/message/simple-push",
            json={"spt": self.spt, "contentType": 1, "content": "备份\n\n恢复 ✅"},
            timeout=DEFAULT_TIMEOUT,
            allow_redirects=False,
        )

    def test_no_title_keeps_body(self):
        self.respond({"code": 1000, "success": True, "data": [{"code": 1000}]})
        result = self.client.send_msg("", "  status\n")
        self.assertIsNone(result.provider_id)
        self.assertEqual(self.post.call_args[1]["json"]["content"], "  status\n")

    def test_only_numeric_provider_id_in_result(self):
        for fields, expected in [
            ({"messageContentId": 123}, "123"),
            ({"messageContentId": "123", "messageId": 42}, "123"),
            ({"messageContentId": self.spt, "messageId": "42"}, "42"),
            ({"messageContentId": True, "messageId": self.spt}, None),
            ({"messageContentId": "１２３", "messageId": {}}, None),
            ({"messageId": True}, None),
        ]:
            with self.subTest(fields=fields):
                item = {"code": 1000, "spt": self.spt, **fields}
                self.respond({"code": 1000, "data": [item]})
                result = self.client.send_msg("test", "body")
                self.assertEqual(result.provider_id, expected)
                self.assertIsNone(result.raw)
                self.assertNotIn(self.spt, repr(result))

    def test_bad_token(self):
        for spt in (None, 42, "", "SPT_", "other", "SPT_a,SPT_b", "SPT_a b"):
            with self.assertRaises(AuthenticationError):
                Nwxpusher.WxPusherNotify(spt)
        self.post.assert_not_called()

    def test_bad_message(self):
        for title, content in [(None, "body"), ("title", {}), ("title", " \n")]:
            with self.assertRaises(ValueError):
                self.client.send_msg(title, content)
        self.post.assert_not_called()

    def test_http_failures_and_redirect(self):
        for code in (204, 307, 401, 403, 429, 503):
            with self.subTest(status=code):
                self.post.reset_mock()
                self.respond({"error": self.spt}, code)
                error = AuthenticationError if code in (401, 403) else TransportError
                with self.assertRaises(error) as caught:
                    self.client.send_msg("test", "body")
                self.post.assert_called_once()
                self.assertEqual(caught.exception.status_code, code)
                self.assertEqual(caught.exception.channel, "wxpusher")
                self.assertNotIn(self.spt, str(caught.exception))

    def test_network_failure_not_retried(self):
        self.post.side_effect = requests.Timeout(self.spt)
        with self.assertRaises(TransportError) as caught:
            self.client.send_msg("test", "body")
        self.post.assert_called_once()
        self.assertNotIn(self.spt, str(caught.exception))

    def test_non_json(self):
        self.post.return_value._content = b"not json"
        with self.assertRaises(ProviderError):
            self.client.send_msg("test", "body")

    def test_request_and_one_recipient_must_succeed(self):
        ok = {"code": 1000}
        for payload in [
            None,
            [],
            {},
            {"code": 200, "data": [ok]},
            {"code": 1001, "msg": self.spt},
            {"code": 1000, "success": False, "data": [ok]},
            {"code": "1000", "data": [ok]},
            {"code": 1000},
            {"code": 1000, "data": ok},
            {"code": 1000, "data": []},
            {"code": 1000, "data": [ok, ok]},
            {"code": 1000, "data": [None]},
            {"code": 1000, "data": [{"code": 1001}]},
            {"code": 1000, "data": [{"code": 1000, "success": False}]},
        ]:
            self.respond(payload)
            with self.subTest(payload=payload), self.assertRaises(ProviderError) as caught:
                self.client.send_msg("test", "body")
            self.assertEqual(caught.exception.channel, "wxpusher")
            self.assertEqual(caught.exception.status_code, 200)
            self.assertIsNone(caught.exception.response)
            self.assertNotIn(self.spt, str(caught.exception))
